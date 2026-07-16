#!/usr/bin/env python3
"""
Living Checklist Loop — referenční, model-agnostický runner.

Filozofie: runner nemá vlastní paměť. Jediný stav je v CHECKLIST.md (+ git).
Jedno spuštění kola = přečti soubor -> sestav prompt -> zavolej agenta ->
zvaliduj -> atomicky zapiš -> commit.

Závislost na konkrétním modelu je izolovaná do jediné funkce `call_agent`.
Cokoli typu (str) -> (str) funguje: API, lokální LLM, CLI agent, nebo člověk.

Použití:
    python 04_runner.py CHECKLIST.md --rounds 5
    python 04_runner.py CHECKLIST.md --rounds 5 --agent cmd --cmd "moje-cli --stdin"
    # fail fast, fail cheap — stopne dřív, než utratí kolo:
    python 04_runner.py CHECKLIST.md --rounds 20 --stall 2 --max-reopens 2 --qd-patience 2

Bez --agent se použije `human` backend: runner vytiskne prompt, ty vlepíš
upravený soubor do editoru. Slouží k odzkoušení smyčky bez jakéhokoli modelu.
"""
from __future__ import annotations
import argparse
import datetime as dt
import os
import re
import subprocess
import sys
import tempfile

# Verze nástroje czechlist (runner + cz). Jediný zdroj pravdy pro `cz update`,
# které podle ní pozná, jestli je v upstreamu novější vydání. Drž v souladu s git tagem vX.Y.Z.
__version__ = "0.2.0"

STALE_LOCK_MINUTES = 30
ID_RE = re.compile(r"`(T-\d+)`")
STATE_RE = re.compile(r"^\s*- \[([ x~?!QD>\-])\]\s", re.M)
# stavy, které NEJSOU hotové a drží smyčku otevřenou ([>] = umbrella čeká na děti):
OPEN_STATES = {" ", "~", "!", "Q", "D", ">"}


# --------------------------------------------------------------------------- #
#  Čtení / atomický zápis / git
# --------------------------------------------------------------------------- #
def read(path: str) -> str:
    with open(path, encoding="utf-8") as f:
        return f.read()


def atomic_write(path: str, text: str) -> None:
    d = os.path.dirname(os.path.abspath(path)) or "."
    fd, tmp = tempfile.mkstemp(dir=d, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, path)  # atomický na stejném svazku
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def git_commit(path: str, round_no: int) -> None:
    d = os.path.dirname(os.path.abspath(path)) or "."
    if not os.path.isdir(os.path.join(d, ".git")):
        return  # git je volitelný
    try:
        files = [os.path.basename(path), os.path.basename(path) + ".log"]
        subprocess.run(["git", "-C", d, "add", *files], check=True)
        subprocess.run(
            ["git", "-C", d, "commit", "-m", f"lcl: round {round_no}"], check=True
        )
    except subprocess.CalledProcessError:
        pass  # nic k commitu / commit selhal -> neblokuj smyčku


# --------------------------------------------------------------------------- #
#  Parsování stavu souboru
# --------------------------------------------------------------------------- #
def get_round(text: str) -> int:
    m = re.search(r"^- round:\s*(\d+)", text, re.M)
    return int(m.group(1)) if m else 0


def open_items(text: str) -> list[str]:
    """Stavy, které znamenají 'ještě není hotovo' (vč. otázek a sporů)."""
    return [s for s in STATE_RE.findall(text) if s in OPEN_STATES]


def all_done(text: str) -> bool:
    return len(open_items(text)) == 0


def item_ids(text: str) -> list[str]:
    return ID_RE.findall(text)


def log_lines(text: str) -> list[str]:
    if "## Log" not in text:
        return []
    tail = text.split("## Log", 1)[1]
    # Deník je za Logem; ber jen strojové řádky logu (začínají "- R")
    if "## Deník" in tail:
        tail = tail.split("## Deník", 1)[0]
    return [l for l in tail.splitlines() if l.strip().startswith("- R")]


DENIK_HDR = re.compile(r"(?m)^##\s+Deník\s*$")


def diary_lines(text: str) -> list[str]:
    """Poznámky z ## Deníku (formát 'Autor: text'). Header/komentáře/prázdné se ignorují.
    Header se hledá řádkově (ne substring), aby „## Deník" v komentáři neplet."""
    ms = list(DENIK_HDR.finditer(text))
    if not ms:
        return []
    out = []
    for l in text[ms[-1].end():].splitlines():
        s = l.strip()
        if not s or s.startswith("<!--") or s.startswith("#") or s.endswith("-->"):
            continue
        out.append(s)
    return out


def reclaim_stale_locks(text: str) -> str:
    """Claim (`[~]`) starší než STALE_LOCK_MINUTES smí být uvolněn na `[ ]`."""
    now = dt.datetime.now(dt.timezone.utc)

    def maybe_release(block: str) -> str:
        since = re.search(r"since:\s*([0-9T:\-]+Z)", block)
        if not since:
            return block
        try:
            t = dt.datetime.fromisoformat(since.group(1).replace("Z", "+00:00"))
        except ValueError:
            return block
        if (now - t).total_seconds() > STALE_LOCK_MINUTES * 60:
            return block.replace("- [~]", "- [ ]", 1)
        return block

    # hrubé, ale postačuje: pracuj po řádcích s [~]
    out = []
    for line in text.splitlines(keepends=True):
        if line.lstrip().startswith("- [~]"):
            out.append(line)  # since bývá na dalším řádku; zjednodušeno níže
        else:
            out.append(line)
    return "".join(out)  # ponecháno konzervativně; plné uvolnění řeší validace/člověk


# --------------------------------------------------------------------------- #
#  Parsování položek (stav, ID, závislosti) + fail-fast stopka
# --------------------------------------------------------------------------- #
def parse_items(text: str) -> list[tuple[str, str, list[str]]]:
    """Vrátí [(state, id, depends_on_ids), ...]."""
    items = []
    for block in re.split(r"(?=^\s*- \[)", text, flags=re.M):
        m = re.match(r"^\s*- \[([ x~?!QD>\-])\]\s+`(T-\d+)`", block)
        if not m:
            continue
        state, id_ = m.group(1), m.group(2)
        dm = re.search(r"depends-on:[ \t]*(.*)", block)
        deps = re.findall(r"T-\d+", dm.group(1)) if dm else []
        items.append((state, id_, deps))
    return items


def parent_of(text: str) -> dict[str, str]:
    """id dítěte -> id rodiče (z pole parent:)."""
    out = {}
    for block in re.split(r"(?=^\s*- \[)", text, flags=re.M):
        m = re.match(r"^\s*- \[[ x~?!QD>\-]\]\s+`(T-\d+)`", block)
        if not m:
            continue
        pm = re.search(r"parent:[ \t]*(T-\d+)", block)
        if pm:
            out[m.group(1)] = pm.group(1)
    return out


def closable_umbrellas(text: str) -> list[str]:
    """[>] rodiče, jejichž všechny děti jsou [x] → dozrály ke sbalení v konsolidaci."""
    items = parse_items(text)
    state_by = {i: s for (s, i, _) in items}
    kids: dict[str, list[str]] = {}
    for child, par in parent_of(text).items():
        kids.setdefault(par, []).append(child)
    out = []
    for (s, i, _) in items:
        if s == ">" and kids.get(i) and all(state_by.get(k) == "x" for k in kids[i]):
            out.append(i)
    return out


def done_ids(text: str) -> set[str]:
    return {i for (s, i, _) in parse_items(text) if s == "x"}


def next_actionable(text: str) -> str | None:
    """První [ ] úkol se VŠEMI závislostmi ve stavu [x]. Jinak None."""
    done = done_ids(text)
    for (s, i, deps) in parse_items(text):
        if s == " " and all(d in done for d in deps):
            return i
    return None


def state_signature(text: str) -> frozenset:
    """Otisk stavů všech položek (bez logu). Když se mezi koly nezmění = stagnace."""
    return frozenset((i, s) for (s, i, _) in parse_items(text))


def qd_ids(text: str) -> set[str]:
    return {i for (s, i, _) in parse_items(text) if s in ("Q", "D")}


def reopen_counts(log_text: str) -> dict[str, int]:
    """Počet REOPENů na ID — čte se ze SIDECAR logu (mimo checklist)."""
    counts: dict[str, int] = {}
    for line in log_text.splitlines():
        if line.strip().startswith("- R") and "REOPEN" in line:
            for i in re.findall(r"T-\d+", line):
                counts[i] = counts.get(i, 0) + 1
    return counts


# --------------------------------------------------------------------------- #
#  Strojový Log — SIDECAR soubor vedle checklistu (NENÍ v checklistu)
# --------------------------------------------------------------------------- #
def log_path_for(checklist_path: str) -> str:
    return checklist_path + ".log"


def read_log(checklist_path: str) -> str:
    try:
        with open(log_path_for(checklist_path), encoding="utf-8") as f:
            return f.read()
    except OSError:
        return ""


def summarize_round(before: str, after: str) -> str:
    """Strojově odvozené shrnutí změn mezi koly (do sidecar logu)."""
    sb = {i: s for (s, i, _) in parse_items(before)}
    sa = {i: s for (s, i, _) in parse_items(after)}
    # reopen = položka opustila [x] zpět do práce; archivace [x]→[-] NENÍ reopen
    reopened = [i for i in sa if sb.get(i) == "x" and sa[i] not in ("x", "-")]
    done = [i for i in sa if sa[i] == "x" and sb.get(i) != "x"]
    split = [i for i in sa if sa[i] == ">" and sb.get(i) != ">"]
    added = [i for i in sa if i not in sb]
    parts = []
    if reopened: parts.append("REOPEN " + ",".join(reopened))
    if done:     parts.append("done " + ",".join(done))
    if split:    parts.append("split " + ",".join(split))
    if added:    parts.append("added " + ",".join(added))
    return " · ".join(parts) or "beze změny stavů"


def append_log(checklist_path: str, round_no: int, agent: str,
               before: str, after: str) -> None:
    line = (f"- R{round_no} · {agent} · "
            f"{dt.datetime.now(dt.timezone.utc).isoformat()} · "
            f"{summarize_round(before, after)}\n")
    with open(log_path_for(checklist_path), "a", encoding="utf-8") as f:
        f.write(line)


def _human_needed(text: str) -> list[str]:
    return [f"{s}:{i}" for (s, i, _) in parse_items(text) if s in ("Q", "D", "!", "?")]


class LoopGuard:
    """Fail fast, fail cheap. check() se volá PŘED agentem, takže stop nic nestojí."""

    def __init__(self, stall: int = 2, max_reopens: int = 2, qd_patience: int = 2):
        self.stall = stall
        self.max_reopens = max_reopens
        self.qd_patience = qd_patience
        self.prev_sig: frozenset | None = None
        self.stall_count = 0
        self.qd_age: dict[str, int] = {}

    def check(self, text: str, log_text: str = "") -> tuple[bool, str]:
        # 1) hotovo — úspěšný konec
        if all_done(text):
            return True, "✔ hotovo: žádné otevřené položky"

        # 2) deadlock — nic k práci: žádný splnitelný [ ] ANI hotový podstrom ke
        #    sbalení (closable [>]). Jinak (vše [!]/[Q]/[D]/[~]/[?]) → hned na člověka
        if next_actionable(text) is None and not closable_umbrellas(text):
            return True, ("⛔ deadlock: žádný splnitelný [ ] úkol. "
                          f"Čeká na člověka: {', '.join(_human_needed(text)) or '—'}")

        # 3) stagnace — stavy položek se mezi koly nehnuly
        sig = state_signature(text)
        self.stall_count = self.stall_count + 1 if sig == self.prev_sig else 0
        self.prev_sig = sig
        if self.stall_count >= self.stall:
            return True, f"⛔ stagnace: {self.stall} kol beze změny stavu"

        # 4) thrash — položka se reopenuje pořád dokola (čteno ze sidecar logu)
        for i, n in reopen_counts(log_text).items():
            if n > self.max_reopens:
                return True, f"⛔ thrash: {i} reopenutý {n}× → potřebuje člověka"

        # 5) trpělivost s otázkou/sporem — nezodpovězená [Q]/[D] eskaluje
        live = qd_ids(text)
        for i in live:
            self.qd_age[i] = self.qd_age.get(i, 0) + 1
        for i in list(self.qd_age):
            if i not in live:
                del self.qd_age[i]  # zodpovězeno → reset
            elif self.qd_age[i] > self.qd_patience:
                return True, f"⛔ {i} bez odpovědi > {self.qd_patience} kol → eskalace na člověka"

        return False, ""


# --------------------------------------------------------------------------- #
#  Validace — sdílené kontroly (pro validate i lint)
# --------------------------------------------------------------------------- #
def _item_field_errors(text: str) -> list[str]:
    """Každý stav musí mít své povinné pole. Statické, na jednom souboru."""
    errs: list[str] = []
    # POZOR: [ \t]* (ne \s*), aby regex nepřeskočil newline na další pole
    for block in re.split(r"(?=^\s*- \[)", text, flags=re.M):
        if re.match(r"^\s*- \[x\]", block):
            m = re.search(r"proof:[ \t]*(.*)", block)
            has_proof = bool(m and m.group(1).strip())
            # Důkaz smí žít i v gitu: commit-hash `a1b2c3d` v bloku platí jako proof.
            # Tak dozrálý projekt sbaluje hotové [x] do <details> (proof = ten commit),
            # aniž by opakoval `proof:` pole. Strikce drží — [x] pořád MUSÍ mít důkaz,
            # jen ho uznáme i v této formě. Hash smí nést i kontext v témž backtick-spanu:
            # `45face3 (mblue_docs)` i `aec6010+f08ea45+...`. (ID `T-015`/`#194` se nechytí
            # — nejsou 7+ hex znaků v řadě.)
            has_commit = bool(re.search(r"`[^`\n]*[0-9a-f]{7,40}[^`\n]*`", block))
            if not (has_proof or has_commit):
                errs.append(f"[x] bez proof: {block.strip().splitlines()[0][:60]}")
        if re.match(r"^\s*- \[\?\]", block):
            if not re.search(r"verify:[ \t]*(\S.*)", block):
                errs.append("[?] bez verify")
        if re.match(r"^\s*- \[!\]", block):
            if not re.search(r"blocker:[ \t]*(\S.*)", block):
                errs.append("[!] bez blocker")
        if re.match(r"^\s*- \[Q\]", block):
            same_line = re.search(r"questions:[ \t]*(\S.*)", block)
            # odrážka `-` NEBO číslovaný seznam `1.` / `1)` — obojí je legitimní otázka
            sub_bullet = re.search(r"questions:[ \t]*\n\s+(?:-|\d+[.)])\s+\S", block)
            if not (same_line or sub_bullet):
                errs.append("[Q] bez questions")
        if re.match(r"^\s*- \[D\]", block):
            if not re.search(r"dispute:[ \t]*(\S.*)", block):
                errs.append("[D] bez dispute")
        if re.match(r"^\s*- \[>\]", block):
            if not re.search(r"split-into:[ \t]*T-\d+", block):
                errs.append("[>] bez split-into (rozpad musí uvést děti)")
    return errs


def _umbrella_errors(text: str) -> list[str]:
    """umbrella se kontroluje CELÁ: [x] rodič nesmí mít neuzavřené dítě."""
    errs: list[str] = []
    state_by = {i: s for (s, i, _) in parse_items(text)}
    kids: dict[str, list[str]] = {}
    for child, par in parent_of(text).items():
        kids.setdefault(par, []).append(child)
    for parent, children in kids.items():
        if state_by.get(parent) == "x":
            open_kids = [k for k in children if state_by.get(k) not in ("x", "-")]
            if open_kids:
                errs.append(f"umbrella {parent} [x], ale děti nejsou hotové: {open_kids}")
    return errs


# --------------------------------------------------------------------------- #
#  lint — statická kontrola JEDNOHO souboru (pro CI / PR / cz check)
# --------------------------------------------------------------------------- #
def lint(text: str) -> list[str]:
    errs = _item_field_errors(text) + _umbrella_errors(text)
    # duplicitní ID
    ids = [i for (_, i, _) in parse_items(text)]
    dupes = sorted({i for i in ids if ids.count(i) > 1})
    if dupes:
        errs.append(f"duplicitní ID: {dupes}")
    # formát deníku: 'Autor: text'
    for l in diary_lines(text):
        if ":" not in l:
            errs.append(f"deník: řádek bez 'Autor:' → {l[:50]}")
    # Deník musí být poslední sekcí (pokud existuje)
    ms = list(DENIK_HDR.finditer(text))
    if ms and re.search(r"(?m)^##\s+\S", text[ms[-1].end():]):
        errs.append("## Deník není poslední sekce (za ním je další ##)")
    return errs


# --------------------------------------------------------------------------- #
#  Validace po kole — runner odmítne nekonzistentní zápis
# --------------------------------------------------------------------------- #
def validate(before: str, after: str) -> list[str]:
    errs: list[str] = []
    errs += _item_field_errors(after)
    errs += _umbrella_errors(after)

    # 2) ID jsou neměnná (žádné nesmí zmizet)
    lost = set(item_ids(before)) - set(item_ids(after))
    if lost:
        errs.append(f"zmizela ID: {sorted(lost)}")

    # 3) Deník je append-only (nepřepisuj cizí zápisy). Růst nevynucujeme.
    #    Strojový Log v souboru NENÍ — píše ho runner do sidecar souboru (viz níže).
    db, da = diary_lines(before), diary_lines(after)
    if da[: len(db)] != db:
        errs.append("## Deník není append-only (přepsané cizí řádky)")

    # 4) round se zvýšil o 1
    if get_round(after) != get_round(before) + 1:
        errs.append("round se nezvýšil přesně o 1")

    return errs


# --------------------------------------------------------------------------- #
#  Prompt pro agenta (viz docs/AGENT_PROMPT.md pro plné znění)
# --------------------------------------------------------------------------- #
def build_prompt(text: str, agent_name: str, consolidate: bool = False) -> str:
    here = os.path.dirname(os.path.abspath(__file__))
    instructions = "Postupuj podle 6 kroků smyčky. Vrať CELÝ upravený soubor."
    for cand in (os.path.join(here, "docs", "AGENT_PROMPT.md"),
                 os.path.join(here, "AGENT_PROMPT.md")):
        try:
            instructions = read(cand)
            break
        except OSError:
            continue
    mode = ""
    if consolidate:
        closable = closable_umbrellas(text)
        mode = ("\n>>> KONSOLIDAČNÍ KOLO <<< Neposouvej feature. Ukliď: slouč "
                "duplicity (→ [-] 'merged into'), povyš zralé checky na invarianty, "
                "sbal hotové podstromy (" + (", ".join(closable) or "žádný zrovna") +
                ") do rodiče [x] a děti do ## Archiv, prořež mrtvé položky.\n")
    return (
        f"{instructions}\n{mode}\n"
        f"Tvé jméno v tomto kole: {agent_name}\n"
        f"Aktuální čas (UTC): {dt.datetime.now(dt.timezone.utc).isoformat()}\n\n"
        f"=== ZAČÁTEK CHECKLIST.md ===\n{text}\n=== KONEC CHECKLIST.md ===\n"
        f"Vrať POUZE celý nový obsah souboru, nic víc."
    )


# --------------------------------------------------------------------------- #
#  Agent backendy — jediné místo závislé na modelu
# --------------------------------------------------------------------------- #
def agent_human(prompt: str) -> str:
    """Odzkoušení bez modelu: ukaž prompt, přečti nový soubor ze stdin (EOF = Ctrl-D)."""
    print(prompt)
    print("\n--- Vlož CELÝ nový obsah souboru a ukonči Ctrl-D ---")
    return sys.stdin.read()


def agent_cmd(cmd: str):
    """Zabal libovolné CLI: prompt jde na stdin, nový soubor čekáme na stdout."""
    def _call(prompt: str) -> str:
        r = subprocess.run(cmd, shell=True, input=prompt,
                           capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"agent cmd selhal: {r.stderr[:500]}")
        return r.stdout
    return _call


# Příklad API backendu (zakomentováno — dolep si vlastní SDK):
# def agent_api(prompt: str) -> str:
#     resp = my_llm_client.complete(prompt)   # cokoli, co vrátí text
#     return resp.text


# --------------------------------------------------------------------------- #
#  Smyčka
# --------------------------------------------------------------------------- #
def loop(path: str, call_agent, max_rounds: int, guard: "LoopGuard | None" = None,
         consolidate_every: int = 0) -> None:
    guard = guard or LoopGuard()
    for i in range(max_rounds):
        text = read(path)

        # FAIL FAST / FAIL CHEAP: rozhodni PŘED voláním agenta (nula nákladů)
        stop, reason = guard.check(text, read_log(path))
        if stop:
            print(reason)
            return

        text = reclaim_stale_locks(text)
        agent_name = f"agent-{chr(ord('a') + i % 26)}"
        # konsolidační kolo: periodicky, nebo když dozrál hotový podstrom ke sbalení
        next_round = get_round(text) + 1
        do_consolidate = bool(
            (consolidate_every and next_round % consolidate_every == 0)
            or closable_umbrellas(text)
        )
        prompt = build_prompt(text, agent_name, consolidate=do_consolidate)
        new_text = call_agent(prompt)
        errs = validate(text, new_text)
        if errs:
            print(f"✘ Kolo {get_round(text)+1} odmítnuto:")
            for e in errs:
                print(f"   - {e}")
            print("   Soubor neuložen. Oprav agenta / zásah člověka.")
            return
        atomic_write(path, new_text)
        append_log(path, get_round(new_text), agent_name, text, new_text)  # sidecar log
        git_commit(path, get_round(new_text))
        print(f"✔ Kolo {get_round(new_text)} zapsáno ({agent_name}).")
    print(f"⛔ rozpočet: dosažen limit {max_rounds} kol.")


def main() -> None:
    p = argparse.ArgumentParser(description="Living Checklist Loop runner")
    p.add_argument("checklist", help="cesta k CHECKLIST.md")
    p.add_argument("--rounds", type=int, default=1, help="rozpočet: max počet kol")
    p.add_argument("--agent", choices=["human", "cmd"], default="human")
    p.add_argument("--cmd", default="", help="příkaz pro --agent cmd (stdin->stdout)")
    p.add_argument("--stall", type=int, default=2,
                   help="stop po N kolech beze změny stavu (fail fast)")
    p.add_argument("--max-reopens", type=int, default=2,
                   help="stop, když se položka reopenuje víc než N× (thrash)")
    p.add_argument("--qd-patience", type=int, default=2,
                   help="stop, když [Q]/[D] zůstane nezodpovězená víc než N kol")
    p.add_argument("--consolidate-every", type=int, default=0,
                   help="každých N kol udělej konsolidační kolo (0 = jen když dozraje podstrom)")
    p.add_argument("--check", action="store_true",
                   help="jen statická validace souboru (pro CI/PR); nic nespouští")
    a = p.parse_args()

    # --check: lint jednoho souboru, exit 1 při chybě (vhodné do CI)
    if a.check:
        errs = lint(read(a.checklist))
        if errs:
            print(f"✘ {a.checklist}: {len(errs)} chyb formátu/konvence:")
            for e in errs:
                print(f"   - {e}")
            raise SystemExit(1)
        print(f"✔ {a.checklist}: OK (formát i konvence sedí)")
        raise SystemExit(0)

    if a.agent == "cmd":
        if not a.cmd:
            p.error("--agent cmd vyžaduje --cmd")
        backend = agent_cmd(a.cmd)
    else:
        backend = agent_human

    guard = LoopGuard(stall=a.stall, max_reopens=a.max_reopens,
                      qd_patience=a.qd_patience)
    loop(a.checklist, backend, a.rounds, guard, consolidate_every=a.consolidate_every)


if __name__ == "__main__":
    main()
