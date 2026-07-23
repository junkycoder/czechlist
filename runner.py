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
__version__ = "0.5.0"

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
#  Zámek kola — bere ho TEN, KDO KOLO POUŠTÍ, ne agent
#
#  Proč launcher: agent nepozná, že je sám. Než dočte a vybere úkol (krok 3),
#  uběhnou minuty, po které soubor tvrdí `lock: none` — a druhé kolo si v tom
#  okně přečte totéž, zauditovaje totéž a sáhne po téže položce. Launcher je
#  jediný serializační bod, který o souběhu ví. Je to týž důvod, proč číslo
#  kola přiděluje launcher a ne agent.
#
#  POCTIVĚ: tohle NENÍ mutex. Zámek zapsaný do souboru, který chrání, si nejde
#  vzít atomicky — dva souběžní přečtou `none` a oba zapíšou. Proto „zapiš a
#  ověř": po zápisu čteme zpět a kdo tam nevidí sebe, couvne. Dva se tím
#  spolehlivě shodnou na jednom vítězi, ale je to dohoda vymáhaná zápisem.
#  Skutečnou pojistkou zůstává, že zámek po STALE_LOCK_MINUTES vyprší.
# --------------------------------------------------------------------------- #
LOCK_RE = re.compile(r"(?m)^- lock:[ \t]*(.*)$")
# `R11@Agent #031 Fable 5 since: 2026-07-16T16:50:00Z` | `T-050@#031` | `none`
# Agent SMÍ mít mezery — dle §3.7 je identita model+nastavení („Opus 4.8
# (effort: high)"), ne přezdívka. Proto `(.+?)`: nenasytně se roztáhne až
# k ` since:`, takže jméno zůstane celé a razítko se neukousne do něj.
LOCK_VAL_RE = re.compile(r"^(R\d+|T-\d+)@(.+?)(?:[ \t]+since:[ \t]*(\S+))?$")


def lock_holder(text: str) -> tuple[str, str, str] | None:
    """Vrátí (cíl, agent, since) živého zámku, nebo None když je volno."""
    m = LOCK_RE.search(text)
    if not m:
        return None
    val = m.group(1).strip()
    if not val or val == "none":
        return None
    v = LOCK_VAL_RE.match(val)
    if not v:
        return None
    return (v.group(1), v.group(2), v.group(3) or "")


def lock_is_stale(holder: tuple[str, str, str] | None, now: dt.datetime | None = None) -> bool:
    """Zámek bez `since:` NENÍ stárnoucí (neumíme ho datovat → nechme ho být)."""
    if not holder or not holder[2]:
        return False
    now = now or dt.datetime.now(dt.timezone.utc)
    try:
        t = dt.datetime.fromisoformat(holder[2].replace("Z", "+00:00"))
    except ValueError:
        return False
    return (now - t).total_seconds() > STALE_LOCK_MINUTES * 60


def set_lock(text: str, value: str) -> str:
    """Přepíše `- lock:` v Meta. `value` je 'none' nebo 'R11@#031 since: …'."""
    if LOCK_RE.search(text):
        return LOCK_RE.sub(lambda _: f"- lock: {value}", text, count=1)
    # Meta bez pole `lock:` — doplň ho za `- round:`, ať má soubor kam zamykat
    return re.sub(r"(?m)^(- round:.*)$", rf"\1\n- lock: {value}", text, count=1)


def take_lock(path: str, target: str, agent: str) -> tuple[bool, str]:
    """Vezmi zámek pro `target` (R11 nebo T-050) jménem `agent`.
    Vrací (uspěl, zpráva). Kdo drží cizí ŽIVÝ zámek, ten vyhrává — my couvneme."""
    text = read(path)
    holder = lock_holder(text)
    if holder and holder[1] != agent and not lock_is_stale(holder):
        return False, (f"zámek drží {holder[1]} na {holder[0]}"
                       + (f" od {holder[2]}" if holder[2] else "") + " → kolo nepouštím")
    if holder and lock_is_stale(holder):
        print(f"⚠ zámek {holder[0]}@{holder[1]} je starší než {STALE_LOCK_MINUTES} min → přebírám")
    stamp = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    atomic_write(path, set_lock(text, f"{target}@{agent} since: {stamp}"))
    # zapiš a ověř: kdo se po zápisu nevidí, prohrál souběh a couvá
    won = lock_holder(read(path))
    if not won or won[1] != agent:
        return False, f"souběh: zámek mezitím vzal {won[1] if won else '?'} → couvám"
    return True, f"zámek {target}@{agent}"


def release_lock(path: str, agent: str) -> None:
    """Uvolni zámek, ale JEN když je náš (cizí kolo nerozbíjej)."""
    text = read(path)
    holder = lock_holder(text)
    if holder and holder[1] != agent:
        return
    atomic_write(path, set_lock(text, "none"))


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


def actionable_frontier(text: str) -> list[str]:
    """VŠECHNY [ ] se splněnými depends-on (ne jen první jako next_actionable).
    Šířka fronty = kolik úkolů by teoreticky šlo posouvat souběžně. Runner sám
    z toho nic nespouští — je to podklad pro Paralelizéra (viz níže)."""
    done = done_ids(text)
    return [i for (s, i, deps) in parse_items(text)
            if s == " " and all(d in done for d in deps)]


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


def _lock_errors(text: str) -> list[str]:
    """Zámek na položce, která už není `[~]`, je lež v souboru — kdykoli, i za
    běhu kola. Zámek KOLA (`R11@…`) se tu nehlásí: ten jen znamená, že se pracuje."""
    h = lock_holder(text)
    if not h or not h[0].startswith("T-"):
        return []
    state_by = {i: s for (s, i, _d) in parse_items(text)}
    if h[0] not in state_by:
        return [f"lock ukazuje na neexistující položku {h[0]}"]
    if state_by[h[0]] != "~":
        return [f"lock visí na {h[0]}, která už není [~] → patří 'lock: none'"]
    return []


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
    errs = _item_field_errors(text) + _umbrella_errors(text) + _lock_errors(text)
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

    # 5) zámek nesmí po kole viset. Kolo skončilo → `lock: none`; jinak stojí
    #    další kolo 30 minut, než vyprší — stopka, kterou nikdo nezadal.
    errs += _lock_errors(after)
    h = lock_holder(after)
    if h and h[0].startswith("R"):
        errs.append(f"lock zůstal na kole {h[0]} → kolo skončilo, patří 'lock: none'")

    return errs


# --------------------------------------------------------------------------- #
#  Role a fázový rozvrh — runner přiřazuje roli kola DETERMINISTICKY
#  (žádná náhoda; vzorec je předpověditelný). Kadence se mění s fází projektu.
# --------------------------------------------------------------------------- #
ROLES = ("stavitel", "cistic", "radic", "synchronizator", "udrzbar", "paralelizer")

# kadence periodických rolí podle fáze: {fáze: {role: každých N kol}}
# mladý projekt = častější sync/úklid; zralý = řidší (frontier se mění pomaleji).
# Paralelizér je záměrná VÝJIMKA z toho vzorce: nejhustší v `active`, ne v
# bootstrapu — paralelizace se řídí ŠÍŘKOU fronty, ne mládím projektu. V bootstrapu
# je položek málo (není co míjet), ve zralém je fronta úzká; v aktivní fázi je
# nejširší, takže je co paralelizovat.
PHASE_CADENCE = {
    "bootstrap": {"synchronizator": 4, "cistic": 3, "radic": 6, "paralelizer": 9},
    "active":    {"synchronizator": 8, "cistic": 5, "radic": 7, "paralelizer": 4},
    "mature":    {"synchronizator": 12, "cistic": 8, "radic": 10, "paralelizer": 9},
}
# priorita při kolizi kadence (jedno kolo = jedna role); Stavitel je default.
# Paralelizér je poslední: jen plánuje/značí, nikdy neukradne kolo důležitější roli.
ROLE_PRIORITY = ("udrzbar", "synchronizator", "cistic", "radic", "paralelizer")


# --------------------------------------------------------------------------- #
#  Model-tier politika — KTERÝ model na kterou roli (doporučení, ne příkaz)
#
#  Runner je model-agnostický: `call_agent` je jediný bod závislý na modelu, takže
#  runner model NEPŘEPÍNÁ — jen DOPORUČÍ tier. Routování je věc leada (launcheru):
#  lead je líný (drahý model drží, jen když s ním owner mluví), ale kolo pustí na
#  tom, co runner doporučí. Filozofie: nejdražší mozek jen tam, kde je fakt potřeba;
#  bulk grunt práce levně; kde je čas (noční běh), šetři ještě víc (`economy`).
#
#  Tier je stabilní abstrakce; mapa tier→model je JEDINÝ knob — přeřaď modely tady
#  a logika se nemění (kdybys řadil Fable nad Opus, přehodíš dva řádky). Identita
#  agenta stejně nese reálný model (§3.7), takže co levný model utáhl a co ne je
#  vidět v historii — a podle toho jde politiku ladit.
# --------------------------------------------------------------------------- #
MODEL_TIER = {
    "top":    "Opus 4.8",    # lead + epic — nejvíc kapacity, vyvolává se vzácně
    "strong": "Fable 5",     # speciální (údržbové) role — chytré, ale efektivní/rychlé
    "base":   "Sonnet 5",    # běžné kolo (Stavitel) — výchozí dělník
    "cheap":  "Haiku 4.5",   # úsporný fallback pro noční/bezobslužné běhy
    "local":  "lokální runtime (Ollama)",  # mechanická práce zdarma na vlastním stroji
}
# Pozn.: `local` je tier PER-ÚKOL, ne per-role — vybírá ho launcher pro položky
# označené `local-ok:` (Paralelizér doložil, že jdou delegovat lokálně). model_for_role
# ho proto nevrací; kdo umí lokálně, řekne to položka. Viz `local_ok_items` a SPEC §3.7.
# role → tier. Stavitel je `base` (v úsporném režimu klesá na `cheap`); údržbové
# role jsou `strong` — je jich málo a chceš je ostré, tak se NEekonomizují. Lead a
# úkoly typu `epic` řeší launcher zvlášť (tier `top`) — nejsou to kola runneru.
ROLE_TIER = {
    "stavitel":       "base",
    "cistic":         "strong",
    "radic":          "strong",
    "synchronizator": "strong",
    "udrzbar":        "strong",
    "paralelizer":    "strong",
}


def model_for_role(role: str, economy: bool = False) -> str:
    """Doporučený model pro roli. `economy=True` (noční / bezobslužný běh, kde je
    čas a záleží na tokenech) srazí jen běžné kolo o tier níž (base→cheap); údržbové
    role zůstávají `strong` (jsou vzácné, chceš je ostré). Lead/epic řeší launcher."""
    tier = ROLE_TIER.get(role, "base")
    if economy and tier == "base":
        tier = "cheap"
    return MODEL_TIER[tier]


def project_phase(text: str) -> str:
    """Fáze projektu — řídí hustotu údržbových rolí. Meta `- phase:` má přednost."""
    m = re.search(r"(?m)^- phase:\s*(bootstrap|active|mature)\b", text)
    if m:
        return m.group(1)
    items = parse_items(text)
    n = len(items)
    if get_round(text) <= 3 or n == 0:
        return "bootstrap"
    done = sum(1 for (s, _i, _d) in items if s == "x")
    if done / n >= 0.7 and get_round(text) >= 12:
        return "mature"
    return "active"


def reported_open(text: str) -> bool:
    """Má ## Nahlášené nevyřízené hlášení? (řádek '- ' pod hlavičkou sekce)"""
    m = re.search(r"(?m)^##\s+Nahlášené\s*$", text)
    if not m:
        return False
    rest = text[m.end():]
    nm = re.search(r"(?m)^##\s+\S", rest)
    body = rest[:nm.start()] if nm else rest
    return any(l.strip().startswith("- ") for l in body.splitlines())


# --------------------------------------------------------------------------- #
#  Paralelizér — najde a označí souběžně spustitelné úkoly (pole `parallel-with:`)
#
#  LCL jede DEFAULTNĚ serialově (jedno kolo = jeden úkol) a to je bezpečné: zámek
#  kola serializuje. Některé [ ] jsou ale prokazatelně nezávislé (disjunktní
#  moduly/soubory, žádný depends-on ani sdílený stav) a smějí běžet vedle sebe.
#  Paralelizér je NAJDE a OZNAČÍ; skutečné souběžné spouštění N proudů je věc
#  launcheru/leada (viz SPEC §7) — runner sám zůstává jednoproudý. Značka nese
#  stopu (důvod + R<n>) jako povýšený invariant a храповик ji smí zúžit/sundat.
# --------------------------------------------------------------------------- #
PARALLEL_RE = re.compile(r"parallel-with:[ \t]*(\S.*)")  # nutně NEPRÁZDNÁ hodnota


def marked_parallel(text: str) -> set[str]:
    """ID položek, které už nesou neprázdný `parallel-with:` (označil je Paralelizér)."""
    out: set[str] = set()
    for block in re.split(r"(?=^\s*- \[)", text, flags=re.M):
        m = re.match(r"^\s*- \[[ x~?!QD>\-]\]\s+`(T-\d+)`", block)
        if m and PARALLEL_RE.search(block):
            out.add(m.group(1))
    return out


LOCAL_OK_RE = re.compile(r"local-ok:[ \t]*(\S.*)")  # nutně NEPRÁZDNÁ hodnota (proof)


def local_ok_items(text: str) -> set[str]:
    """ID položek s neprázdným `local-ok:` — Paralelizér doložil, že je lze delegovat
    na lokální runtime (mechanická práce: dlouhé průchody, překlady, formátování).
    Launcher je pak pustí lokálně (Ollama…) místo placeného modelu. Viz SPEC §3.7."""
    out: set[str] = set()
    for block in re.split(r"(?=^\s*- \[)", text, flags=re.M):
        m = re.match(r"^\s*- \[[ x~?!QD>\-]\]\s+`(T-\d+)`", block)
        if m and LOCAL_OK_RE.search(block):
            out.add(m.group(1))
    return out


def parallel_frontier(text: str) -> list[str]:
    """Souběžně splnitelné [ ], které Paralelizér ZATÍM neoznačil. Prázdné = nic
    k práci: jediná splnitelná položka se nemá s čím míjet, serializace je správná."""
    front = actionable_frontier(text)
    if len(front) < 2:
        return []
    marked = marked_parallel(text)
    return [i for i in front if i not in marked]


def parallel_worth_it(text: str) -> bool:
    """Má vůbec smysl pouštět Paralelizéra? ≥2 souběžně splnitelné [ ] a aspoň
    jedna ještě neoznačená. Když ne, role se přeskočí a kolo dělá Stavitel."""
    return bool(parallel_frontier(text))


def parallel_hint(text: str) -> str:
    """Lehká nápověda pro Paralelizéra: které [ ] jsou zrovna souběžně splnitelné
    a ještě neoznačené. NENÍ rozhodnutí — disjunktnost (moduly/soubory/stav) si
    agent prověří sám, přesně jako Synchronizátor prověřuje svou nápovědu."""
    front = parallel_frontier(text)
    if len(front) < 2:
        return ""
    return ("souběžně splnitelné a zatím neoznačené [ ]: " + ", ".join(front)
            + " — prověř, které jsou vzájemně nezávislé (disjunktní moduly/soubory, "
              "žádný depends-on ani sdílený stav mezi nimi)")


def role_for_round(text: str, round_no: int, phase: str | None = None,
                   cadence: dict | None = None) -> str:
    """Deterministicky vybere roli pro kolo. Eventové role přebíjejí rozvrh."""
    phase = phase or project_phase(text)
    cad = cadence if cadence is not None else PHASE_CADENCE.get(phase, PHASE_CADENCE["active"])
    # eventové role (přebíjejí periodický rozvrh)
    if reported_open(text):
        return "udrzbar"           # most k lidem: čeká nevyřízené hlášení
    if closable_umbrellas(text):
        return "cistic"            # dozrál hotový podstrom ke sbalení
    # periodické role dle kadence; při kolizi rozhoduje priorita
    for role in ROLE_PRIORITY:
        n = cad.get(role)
        if n and round_no % n == 0:
            if role == "paralelizer" and not parallel_worth_it(text):
                continue           # úzká fronta / vše označené → nech běžet Stavitele
            return role
    return "stavitel"


_SKIP_DIRS = {"__pycache__", "node_modules", "vendor", "dist", "build",
              "target", "venv", ".venv", ".git"}


def codebase_hint(root: str, text: str) -> str:
    """Lehká nápověda pro Synchronizátora: co v codebase je a checklist možná
    nezachytil. NENÍ plný audit — pár faktů, zbytek si agent prověří sám."""
    hints = []
    try:
        tops = [n for n in sorted(os.listdir(root))
                if os.path.isdir(os.path.join(root, n))
                and not n.startswith(".") and n not in _SKIP_DIRS]
        miss = [d + "/" for d in tops if not re.search(rf"\b{re.escape(d)}\b", text)]
        if miss:
            hints.append("top-level moduly možná nezachycené: " + ", ".join(miss))
    except OSError:
        pass
    if os.path.isdir(os.path.join(root, ".git")):
        try:
            last = subprocess.run(["git", "-C", root, "log", "-i", "-E",
                                   "--grep=lcl:|czechlist", "-1", "--format=%H"],
                                  capture_output=True, text=True).stdout.strip()
            if last:
                c = subprocess.run(["git", "-C", root, "rev-list", "--count",
                                    f"{last}..HEAD"], capture_output=True, text=True).stdout.strip()
                if c.isdigit() and int(c) > 0:
                    hints.append(f"{c} commitů od posledního lcl kola (kód se hnul)")
        except OSError:
            pass
    return "; ".join(hints)


# --------------------------------------------------------------------------- #
#  Prompt pro agenta (viz docs/AGENT_PROMPT.md pro plné znění)
# --------------------------------------------------------------------------- #
# Roli-specifický režim kola. Stavitel = běžné kolo (6 kroků), bez extra módu.
_ROLE_MODE = {
    "cistic": (">>> ÚDRŽBOVÉ KOLO — ČISTIČ <<< Neposouvej feature. Ukliď OBSAH: slouč "
               "duplicity (→ [-] 'merged into'), povyš zralé checky na invarianty, sbal "
               "hotové podstromy ({closable}) do rodiče [x] (s integračním důkazem) a děti "
               "do ## Archiv, prořež mrtvé položky na [-]."),
    "radic": (">>> ÚDRŽBOVÉ KOLO — ŘADIČ <<< Neposouvej feature, NEMĚŇ obsah ani stavy. Jen "
              "přerovnej aktivní položky uvnitř sekcí, aby pořadí = priorita: závislosti a "
              "odblokovávače nahoru, vyšší prio: napřed, stárnoucí bublají. Sekce nepřehazuj."),
    "synchronizator": (">>> SYNCHRONIZAČNÍ KOLO <<< Neposouvej feature. Srovnej checklist s "
                       "AKTUÁLNÍ codebase (prověř `ls`/`git log`/`grep`). {hint}Drobnost "
                       "(nepokrytý modul/oblast) → přidej [ ] položku (why: objeveno "
                       "Synchronizátorem). Větší/riskantní drift (checklist odkazuje zmizelý/"
                       "přejmenovaný kód, breaking) → řádek do ## Nahlášené pro člověka. Nemaž "
                       "cizí práci — jen přidávej/znač (ráčna). Zapiš do deníku, cos srovnal."),
    "udrzbar": (">>> ÚDRŽBÁŘSKÉ KOLO <<< Neposouvej feature. Jsi lead pod člověkem: přejmi "
                "hlášení z ## Nahlášené (oprav rovnou, nebo rozbij na položky s notes: a prio:), "
                "po vyřízení přesuň shrnutí do ## Vyřešeno s version. Do ## Deníku reflektuj "
                "rozpor mezi původním plánem a realitou."),
    "paralelizer": (">>> PARALELIZAČNÍ KOLO <<< Neposouvej feature, NEMĚŇ stavy ani cizí "
                    "obsah. LCL jede defaultně serialově a to je bezpečné; ty najdi [ ] úkoly, "
                    "které jde bez rizika řešit SOUBĚŽNĚ (vedle sebe nebo vedle běžné feature), "
                    "a označ je polem `parallel-with:`. {hint}Bezpečně souběžné = disjunktní "
                    "moduly/soubory a žádný depends-on ani sdílený stav mezi nimi; disjunktnost "
                    "prověř sám (co který úkol reálně mění). Značky: `any` (vůči čemukoli, "
                    "izolovaný modul), `T-0xx, T-0yy` (vůči konkrétním), nebo typ/sekce "
                    "(`docs`, `tests`). Ke značce VŽDY stopa `(důvod, R<n>)` jako u invariantu "
                    "— храповик, pozdější audit ji smí zúžit nebo sundat, když souběh reálně "
                    "koliduje. KDYŽ SI NEJSI JISTÝ, NEOZNAČUJ: falešné `parallel-with: any` je "
                    "horší než serializace (dva agenti sáhnou na totéž). Kde souběhu brání jen "
                    "zapletení, smíš strukturu POUPRAVIT tak, aby souběh šel: vytáhnout sdílený "
                    "předpoklad do explicitního depends-on (pak jsou sourozenci nezávislí), nebo "
                    "klobouk rozbíječe a oddělit nezávislou část. Riskantní přestavbu nedělej "
                    "naslepo — řádek do ## Nahlášené. Nemaž cizí práci. "
                    "LOKÁLNÍ DELEGACE: kde je úkol mechanický (dlouhý průchod, překlad z EN, "
                    "formátování), ověř a dolož, že ho zvládne lokální runtime (Ollama…), a "
                    "označ ho `local-ok: <proof>` — launcher ho pak pustí lokálně zdarma místo "
                    "placeného modelu. NA KONCI: dej do ## Nahlášené jedno DOPORUČENÍ, co by "
                    "budoucí souběh nejvíc odemklo (např. rozdělit T-040, sdílený util blokuje "
                    "3 sourozence) — návrh ke schválení leadem/ownerem, ne příkaz. "
                    "Zapiš do deníku, cos označil/umožnil/doporučil."),
}


def build_prompt(text: str, agent_name: str, role: str = "stavitel",
                 root: str = ".") -> str:
    here = os.path.dirname(os.path.abspath(__file__))
    instructions = "Postupuj podle 6 kroků smyčky. Vrať CELÝ upravený soubor."
    for cand in (os.path.join(here, "docs", "AGENT_PROMPT.md"),
                 os.path.join(here, "AGENT_PROMPT.md")):
        try:
            instructions = read(cand)
            break
        except OSError:
            continue
    brief = _ROLE_MODE.get(role, "")
    if role == "cistic":
        brief = brief.format(closable=", ".join(closable_umbrellas(text)) or "žádný zrovna")
    elif role == "synchronizator":
        h = codebase_hint(root, text)
        brief = brief.format(hint=(f"Nápověda runneru: {h}. " if h else ""))
    elif role == "paralelizer":
        h = parallel_hint(text)
        brief = brief.format(hint=(f"Nápověda runneru: {h}. " if h else ""))
    mode = f"\n{brief}\n" if brief else ""
    return (
        f"{instructions}\n{mode}\n"
        f"Tvá role v tomto kole: {role.upper()}\n"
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
         consolidate_every: int = 0, phase_override: str | None = None,
         economy: bool = False) -> None:
    guard = guard or LoopGuard()
    root = os.path.dirname(os.path.abspath(path)) or "."
    for i in range(max_rounds):
        text = read(path)

        # FAIL FAST / FAIL CHEAP: rozhodni PŘED voláním agenta (nula nákladů)
        stop, reason = guard.check(text, read_log(path))
        if stop:
            print(reason)
            return

        text = reclaim_stale_locks(text)
        agent_name = f"agent-{chr(ord('a') + i % 26)}"
        next_round = get_round(text) + 1

        # ZÁMEK BERU TEĎ — před promptem i před voláním agenta. Agent tak čte
        # soubor, který už je zamčený na jeho jméno, a nikdo mu do něj nesáhne
        # od první vteřiny. Cizí živý zámek = konec (fail cheap, nula tokenů).
        ok, msg = take_lock(path, f"R{next_round}", agent_name)
        if not ok:
            print(f"⛔ {msg}")
            return
        text = read(path)  # znovu: v souboru je teď náš zámek, agent ho musí vidět

        try:
            # role kola dle fázového rozvrhu (deterministicky). --consolidate-every
            # zůstává jako override kadence Čističe.
            phase = phase_override or project_phase(text)
            cadence = dict(PHASE_CADENCE.get(phase, PHASE_CADENCE["active"]))
            if consolidate_every:
                cadence["cistic"] = consolidate_every
            role = role_for_round(text, next_round, phase, cadence)
            prompt = build_prompt(text, agent_name, role=role, root=root)
            new_text = call_agent(prompt)
            errs = validate(text, new_text)
            if errs:
                print(f"✘ Kolo {next_round} odmítnuto:")
                for e in errs:
                    print(f"   - {e}")
                print("   Soubor neuložen. Oprav agenta / zásah člověka.")
                return
            atomic_write(path, new_text)
        finally:
            # Ať kolo dopadne jakkoli (i výjimkou z agenta), zámek po sobě uklidím.
            # Jinak projekt stojí 30 minut, než vyprší — stopka, kterou nikdo nezadal.
            release_lock(path, agent_name)

        append_log(path, get_round(new_text), agent_name, text, new_text)  # sidecar log
        git_commit(path, get_round(new_text))
        print(f"✔ Kolo {get_round(new_text)} zapsáno ({agent_name}, role {role}, "
              f"fáze {phase}, doporučený model {model_for_role(role, economy)}).")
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
                   help="override kadence Čističe: každých N kol (0 = dle fáze / dozrálý podstrom)")
    p.add_argument("--phase", choices=["auto", "bootstrap", "active", "mature"], default="auto",
                   help="fáze projektu (auto = odvodí z round+položek; řídí kadenci rolí)")
    p.add_argument("--economy", action="store_true",
                   help="úsporný režim (noční/bezobslužný běh): sráží běžné kolo o tier "
                        "níž (Stavitel base→cheap); údržbové role a lead/epic beze změny")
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
    loop(a.checklist, backend, a.rounds, guard, consolidate_every=a.consolidate_every,
         phase_override=None if a.phase == "auto" else a.phase, economy=a.economy)


if __name__ == "__main__":
    main()
