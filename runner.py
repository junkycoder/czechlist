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
__version__ = "0.11.0"

STALE_LOCK_MINUTES = 30
# Jediný zdroj pravdy pro tvar ID položky: rodič `T-135`, dítě `T-135.1`, vnouče
# `T-135.1.2` (§ 3.5 SPEC-linked-umbrella.md — dítě smí být samo deštníkem).
# Kdo párování ID drží zvlášť jako holé `T-\d+`, tomu tečkovaný suffix zmizí a
# blok položky přestane matchovat vůbec (T-202: `T-135.2 depends-on: T-135.1`
# se nenašlo vůbec, takže `next_actionable` vrátilo falešný deadlock). Proto
# se ID_PATTERN používá VŠUDE, kde se v souboru hledá/parsuje ID položky.
ID_PATTERN = r"T-\d+(?:\.\d+)*"
ID_RE = re.compile(rf"`({ID_PATTERN})`")

# --- stavové markery -------------------------------------------------------- #
# Stav NENÍ obecně jeden znak: `[>↑]` (linked umbrella, viz docs/design/SPEC-linked-umbrella.md)
# je dvouznakový. Kdo si stav bere přes `\[.\]`, tiše ho přeskočí — proto se všude
# používá STATE_ALT, ne tečka ani jednoznaková třída.
UMBRELLA_LINKED = ">↑"          # [>↑] — děti jsou v czechlist/<id>.md
# POZOR NA POŘADÍ: dvouznakový `>↑` MUSÍ být v alternaci první. Kdyby byl druhý,
# jednoznakové `>` by ho sežralo a zbylé `↑]` by položku tiše vyhodilo z parsování.
STATE_ALT = r">↑|[ x~?!QD>\-]"
STATE_RE = re.compile(rf"^\s*- \[({STATE_ALT})\]\s", re.M)
# stavy, které NEJSOU hotové a drží smyčku otevřenou ([>]/[>↑] = umbrella čeká na děti):
OPEN_STATES = {" ", "~", "!", "Q", "D", ">", UMBRELLA_LINKED}

# stavy, které VSTUPUJÍ DO POŘADÍ PRÁCE (T-322). `[>↑]` tu MUSÍ být: pořadí položek
# v souboru je zdroj pravdy o prioritách a krok 3 promptu říká, že u prvního `[>↑]` se
# otevře `czechlist/<ID>*.md` a vezme se první `[ ]` v něm. Když se filtrovalo jen na
# `" "`, deštník do pořadí nevstupoval a `next` ukázal na položku ZA ním — R252 tak vzala
# P3 úklid, přestože deštník nad ním měl čtyři nehotové děti.
# `[>]` (inline rozpad) tu NENÍ a nemá být: jeho děti leží v témže souboru jako `[ ]`,
# takže do pořadí vstupují samy a rodič by je zdvojil.
WORKABLE_STATES = {" ", UMBRELLA_LINKED}

# --- linked umbrella: rozlišení cesty (SPEC § 3 + Addendum A.2) ------------- #
UMBRELLA_DIR = "czechlist"           # sourozenec kořenového CHECKLIST.md (§ 3.4)
UMBRELLA_SEP = "-"                   # oddělovač slugu v názvu souboru (Addendum A.2)
UMBRELLA_MAX_DEPTH = 8               # § 5.4 — konfigurovatelný strop rekurze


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
LOCK_VAL_RE = re.compile(rf"^(R\d+|{ID_PATTERN})@(.+?)(?:[ \t]+since:[ \t]*(\S+))?$")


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
#  Regál archivovaných položek (R-10) — hotová položka opouští živý soubor I S ID
# --------------------------------------------------------------------------- #
# Změřeno v mBlue 1. 8. 2026: 258 hotových položek drží ~71 KB = 35 % živého souboru,
# a kolo je NIKDY nečte — `cz next` je přeskakuje, kolový balíček je nenabízí. Platí se
# za ně při každém `grep`u, každém `cz check` a v každé velikostní ráčně; `cz slim` se na
# nich vyčerpal (uvolňoval už jen 1 307 B) a strop se musel dočasně zvednout.
#
# `cz slim` je krátí na stub, ale stub v souboru ZŮSTÁVÁ. R-10 jde o krok dál: blok
# odchází CELÝ, verbatim, do regálu vedle checklistu, a nástroj si ho tam najde. Tím
# přestává platit rovnice „ID v projektu = řádek v živém souboru", na které stálo
# všechno ostatní — proto tenhle jeden pohled (`read_overlay`) a proto ho používají
# VŠECHNY read-only analýzy: depends-on, stats, audit předchůdce, rollup deštníků.
#
# ⚠️ ZAPISOVAT se smí výhradně do živého textu. Overlay je POHLED, ne soubor; kdo do něj
# zapíše, zapsal do konkatenace dvou souborů a přišel o oba.
ARCHIVE_ITEMS_SUFFIX = "_ARCHIVE.md"
_ARCHIVE_META_RE = re.compile(r"(?m)^- archive-items:[ \t]*(\S.*)$")


def archive_items_path(path: str, text: str | None = None) -> str:
    """Cesta k regálu pro daný checklist: `archive-items:` z `## Meta`, jinak konvence
    `<jméno>_ARCHIVE.md` VEDLE checklistu.

    Konvence musí být odvozená ze jména souboru, ne pevná: subchecklist v `czechlist/`
    má vlastní regál. Kdyby ho neměl, archivace dítěte deštníku by sáhla do regálu
    kořene a rollup rodiče by se ptal špatného souboru."""
    d = os.path.dirname(os.path.abspath(path)) or "."
    if text is None:
        try:
            text = read(path)
        except OSError:
            text = ""
    m = _ARCHIVE_META_RE.search(text)
    if m:
        return os.path.join(d, m.group(1).strip())
    stem = os.path.splitext(os.path.basename(path))[0]
    return os.path.join(d, stem + ARCHIVE_ITEMS_SUFFIX)


def archive_text(path: str | None, text: str | None = None) -> str:
    """Obsah regálu, nebo prázdno. Regál je NEPOVINNÝ — projekt, který ho nemá, se
    chová přesně jako před R-10, takže se nic nemusí migrovat naráz."""
    if not path:
        return ""
    try:
        return read(archive_items_path(path, text))
    except OSError:
        return ""


def read_overlay(path: str | None, text: str | None = None) -> str:
    """Živý soubor + regál jako JEDEN text. Pro read-only analýzy, které se ptají
    „jaké položky projekt má", ne „co je v souboru"."""
    if text is None:
        text = read(path) if path else ""
    a = archive_text(path, text)
    return text.rstrip("\n") + "\n\n" + a if a.strip() else text


def archived_items(path: str | None, text: str | None = None) -> list[tuple[str, str, list[str]]]:
    return parse_items(archive_text(path, text))


def archived_ids(path: str | None, text: str | None = None) -> set[str]:
    return {i for (_s, i, _d) in archived_items(path, text)}


def archived_done_ids(path: str | None, text: str | None = None) -> set[str]:
    """Jen `[x]`. Zrušená `[-]` závislost NEODEMYKÁ — přesně jako v živém souboru."""
    return {i for (s, i, _d) in archived_items(path, text) if s == "x"}


# --------------------------------------------------------------------------- #
#  Parsování položek (stav, ID, závislosti) + fail-fast stopka
# --------------------------------------------------------------------------- #
# `depends-on` je POLE, ne slovo v próze (T-390). Musí stát na vlastním řádku jako
# `  - depends-on: …`; text „`depends-on: T-282.7`" uvnitř `why:`/`notes:` se ignoruje.
#
# PROČ TO NENÍ KOSMETIKA: staré `re.search(r"depends-on:…")` bralo PRVNÍ výskyt kdekoli
# v bloku. Položka, která o závislostech jen mluví, si tím vyrobila cizí `depends-on` —
# a protože nesplněná závislost položku tiše vyřadí z `actionable_frontier`, `cz next` ji
# nikdy nenabídne. Vypadá to jako „na to ještě nedošlo", ne jako chyba. Doloženo na
# `T-390` samotné: `depends-on: —`, ale parser z její `why:` přečetl
# ['T-282.7', 'T-282.7', 'T-282'] a položka o rozbitých závislostech byla kvůli rozbité
# závislosti mimo frontu. Ve všech 247 `depends-on` v mBlue je pole zapsané takhle.
_DEP_FIELD_RE = re.compile(r"(?m)^[ \t]*- depends-on:[ \t]*(.*)$")


def parse_items(text: str) -> list[tuple[str, str, list[str]]]:
    """Vrátí [(state, id, depends_on_ids), ...]."""
    items = []
    for block in re.split(r"(?=^\s*- \[)", text, flags=re.M):
        m = re.match(rf"^\s*- \[({STATE_ALT})\]\s+`({ID_PATTERN})`", block)
        if not m:
            continue
        state, id_ = m.group(1), m.group(2)
        dm = _DEP_FIELD_RE.search(block)
        deps = re.findall(ID_PATTERN, dm.group(1)) if dm else []
        items.append((state, id_, deps))
    return items


def parent_of(text: str) -> dict[str, str]:
    """id dítěte -> id rodiče (z pole parent:)."""
    out = {}
    for block in re.split(r"(?=^\s*- \[)", text, flags=re.M):
        m = re.match(rf"^\s*- \[(?:{STATE_ALT})\]\s+`({ID_PATTERN})`", block)
        if not m:
            continue
        pm = re.search(rf"parent:[ \t]*({ID_PATTERN})", block)
        if pm:
            out[m.group(1)] = pm.group(1)
    return out


def closable_umbrellas(text: str, path: str | None = None) -> list[str]:
    """[>] rodiče, jejichž všechny děti jsou [x] → dozrály ke sbalení v konsolidaci.

    Schválně JEN inline `[>]`: děti `[>↑]` leží v jiném souboru a SPEC § 5.5 zakazuje
    načítat ho kvůli tomuhle předem (líné načítání). Rollup `[>↑]` je věc drill-downu.

    Stavy dětí se s `path` berou z OVERLAY (R-10): hotové dítě už v živém souboru být
    nemusí, a kdyby se hledalo jen tam, rodič by nedozrál nikdy."""
    items = parse_items(text)
    scope = read_overlay(path, text) if path else text
    state_by = {i: s for (s, i, _) in parse_items(scope)}
    kids: dict[str, list[str]] = {}
    for child, par in parent_of(scope).items():
        kids.setdefault(par, []).append(child)
    out = []
    for (s, i, _) in items:
        if s == ">" and kids.get(i) and all(state_by.get(k) == "x" for k in kids[i]):
            out.append(i)
    return out


def done_ids(text: str, path: str | None = None) -> set[str]:
    """Hotová ID. S `path` i ta, která už z živého souboru odešla do regálu (R-10) —
    bez toho by `depends-on: T-123` na archivovanou položku vypadalo jako nesplněná
    závislost a `cz next` by následníka nikdy nepustil."""
    return ({i for (s, i, _) in parse_items(text) if s == "x"}
            | (archived_done_ids(path) if path else set()))


def next_actionable(text: str, path: str | None = None) -> str | None:
    """První položka v pořadí souboru, která je na řadě (`[ ]` nebo `[>↑]`) a má VŠECHNY
    závislosti ve stavu [x]. Jinak None.

    Deštník se vrací jako ON SÁM — tahle funkce je čistě textová (nesahá na disk, § 5.5
    líné načítání). Rozbalení na konkrétní dítě dělá `next_actionable_deep`, která zná
    cestu k souboru. Kdo chce „položku, na které se pracuje", má volat ji (T-322).
    """
    done = done_ids(text, path)
    for (s, i, deps) in parse_items(text):
        if s in WORKABLE_STATES and all(d in done for d in deps):
            return i
    return None


def actionable_frontier(text: str, path: str | None = None) -> list[str]:
    """VŠECHNY položky na řadě (`[ ]` i `[>↑]`) se splněnými depends-on — ne jen první
    jako next_actionable. Šířka fronty = kolik úkolů by teoreticky šlo posouvat souběžně.
    Runner sám z toho nic nespouští — je to podklad pro Paralelizéra (viz níže).

    **Deštník se počítá JAKO JEDEN úkol**, ne jako jeho děti (T-322): pravidlo „jedno kolo =
    jedno dítě" jeho děti serializuje, takže jsou to jeden pracovní proud, ne N souběžných.
    Díky tomu taky nemusí sahat na disk a zůstává čistě textová.
    """
    done = done_ids(text, path)
    return [i for (s, i, deps) in parse_items(text)
            if s in WORKABLE_STATES and all(d in done for d in deps)]


def next_actionable_deep(text: str, path: str | None = None,
                         _seen: frozenset | None = None,
                         _depth: int = 0) -> tuple[str | None, str | None, list[str]]:
    """Konkrétní položka, na které se má pracovat — `(id, soubor, hlášky)`. (T-322)

    Když je první položka v pořadí `[>↑]`, otevře `czechlist/<ID>*.md` a vezme první
    položku na řadě V NĚM (rekurzivně, protože dítě smí být samo deštníkem, § 3.5).
    Vrací i CESTU, ať kolo neluští, kde ta položka leží.

    NIKDY nespadne na tom, co `cz check` hlásí jako nálezy u deštníků: chybějící cíl
    (`W-UMBRELLA-MISSING`), víc souborů na jedno id (`E-UMBRELLA-AMBIGUOUS`), kruhový
    odkaz (`E-UMBRELLA-CYCLE`) ani prázdný subchecklist deštník jen **přeskočí** a důvod
    přidá do hlášek. Bez `path` (jen text) se deštník vrátí jako on sám — rozbalit ho
    není z čeho.
    """
    seen = _seen or frozenset()
    notes: list[str] = []
    done = done_ids(text, path)
    root = umbrella_root(path) if path else None
    for (s, i, deps) in parse_items(text):
        if s not in WORKABLE_STATES or not all(d in done for d in deps):
            continue
        if s == " ":
            return i, path, notes
        # [>↑] — zkus rozbalit na dítě; když to nejde, deštník přeskoč s hláškou
        if root is None:
            return i, path, notes
        cid, cfile, cnotes = _descend_umbrella(i, root, seen, _depth)
        notes += cnotes
        if cid:
            return cid, cfile, notes
    return None, None, notes


def _descend_umbrella(i: str, root: str | None, seen: frozenset,
                      depth: int) -> tuple[str | None, str | None, list[str]]:
    """Rozbal JEDEN deštník na první splnitelnou položku v jeho subchecklistu.

    Vyříznuto z `next_actionable_deep` (T-393), aby totéž rozbalení mohl použít i ten,
    kdo deštník nevybíral pořadím, ale dostal ho jmenovitě (`cz next --batch`). Kdyby se
    to psalo podruhé, rozejdou se `--packet` a `--batch` znovu — přesně to byla vada.

    NIKDY nespadne: chybějící cíl, nejednoznačnost, cyklus, nečitelný nebo prázdný
    subchecklist → `(None, None, [důvod])`.
    """
    notes: list[str] = []
    if root is None:
        return None, None, notes
    if depth >= UMBRELLA_MAX_DEPTH:
        notes.append(f"{i}: strop zanoření deštníků ({UMBRELLA_MAX_DEPTH}) — přeskakuji")
        return None, None, notes
    cands = umbrella_candidates(i, root)
    if not cands:
        notes.append(f"{i}: subchecklist czechlist/{i}*.md ještě neexistuje "
                     "(W-UMBRELLA-MISSING) — přeskakuji")
        return None, None, notes
    if len(cands) > 1:
        notes.append(f"{i}: na id vychází víc souborů ({', '.join(cands)}) "
                     "(E-UMBRELLA-AMBIGUOUS) — přeskakuji")
        return None, None, notes
    target = os.path.join(root, UMBRELLA_DIR, cands[0])
    if os.path.realpath(target) in seen:
        notes.append(f"{i}: kruhový odkaz na {cands[0]} (E-UMBRELLA-CYCLE) — přeskakuji")
        return None, None, notes
    try:
        sub_text = read(target)
    except OSError as e:                                       # pragma: no cover
        notes.append(f"{i}: {cands[0]} se nedá přečíst ({e}) — přeskakuji")
        return None, None, notes
    cid, cfile, cnotes = next_actionable_deep(
        sub_text, target, seen | {os.path.realpath(target)}, depth + 1)
    notes += cnotes
    if not cid:
        notes.append(f"{i}: v {cands[0]} není žádná splnitelná položka — přeskakuji")
    return cid, cfile, notes


def umbrella_child_on_deck(id_: str, path: str | None) -> tuple[str | None, str | None,
                                                                list[str]]:
    """První splnitelné DÍTĚ konkrétního deštníku — `(id, soubor, hlášky)`. (T-393)

    Pro dva volající, kteří deštník nevybírají pořadím souboru:
    `cz next --batch` (dostane jmenovitý seznam ID) a `cz stats` (potřebuje vědět, jestli
    je deštník ve frontě vůbec pracovatelný). `None` znamená „tenhle deštník teď nemá co
    nabídnout" a důvod je v hláškách — nikdy to není chyba.
    """
    return _descend_umbrella(id_, umbrella_root(path) if path else None, frozenset(), 0)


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
            for i in re.findall(ID_PATTERN, line):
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
    split = [i for i in sa if sa[i] in (">", UMBRELLA_LINKED) and sb.get(i) != sa[i]]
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
            if not re.search(rf"split-into:[ \t]*{ID_PATTERN}", block):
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


# --------------------------------------------------------------------------- #
#  Linked umbrella [>↑] — rozlišení cesty, existence cíle, cykly
#  (docs/design/SPEC-linked-umbrella.md § 3, § 5 a Addendum A)
# --------------------------------------------------------------------------- #
def umbrella_items(text: str) -> list[tuple[str | None, str]]:
    """[(id|None, začátek řádku)] pro položky se stavem [>↑].

    Id se bere z backticků obecně (`[^`]+`), ne přes ID_RE — dítě `T-019.1` smí být
    samo deštníkem (§ 3.5: strom napříč soubory), a hlavně: položka BEZ id se sem
    musí dostat taky, jinak by E-UMBRELLA-NO-ID nikdy nenastal.
    """
    out: list[tuple[str | None, str]] = []
    for block in re.split(r"(?=^\s*- \[)", text, flags=re.M):
        m = re.match(rf"^\s*- \[{UMBRELLA_LINKED}\]\s*(.*)", block)
        if not m:
            continue
        head = m.group(1).strip()
        im = re.match(r"`([^`]+)`", head)
        out.append((im.group(1) if im else None, head[:60]))
    return out


def umbrella_root(path: str) -> str:
    """Kořen projektu pro rozlišení cesty (§ 3.4): adresář kořenového CHECKLIST.md.

    Když se lintuje SÁM subchecklist (`cz -f czechlist/T-019-….md check`), leží soubor
    už uvnitř `czechlist/` — kořen je o patro výš, jinak by se hledalo v neexistujícím
    `czechlist/czechlist/`. Soubory jsou v `czechlist/` ploché (§ 3.3), takže stačí
    jedno patro.
    """
    d = os.path.dirname(os.path.abspath(path)) or "."
    return (os.path.dirname(d) or ".") if os.path.basename(d) == UMBRELLA_DIR else d


def umbrella_candidates(id_: str, root: str) -> list[str]:
    """Soubory, které pro `id` přicházejí v úvahu — § 3.2 + Addendum A.2.

    Pořadí vzorů: `czechlist/<id>.md`, teprve pak `czechlist/<id>-*.md`. Přesná shoda
    vyhrává, takže existence slugované varianty vedle ní není spor (A.2 „první, který
    odpovídá"); nejednoznačnost může vzniknout jen mezi slugovanými.

    POZOR (A.2): vzor `<id>-*` NESMÍ chytit děti. Drží to jediná věc — oddělovač dětí
    je TEČKA (`T-019.1`), kdežto slug se lepí POMLČKOU (`T-019-neco`). Kdyby se ID dětí
    kdy přepsala na pomlčku, tenhle výběr se rozbije TIŠE (deštník ukáže na dítě).
    Hlídá to test/czechlist/test_umbrella.py.
    """
    czdir = os.path.join(root, UMBRELLA_DIR)
    try:
        names = sorted(os.listdir(czdir))
    except OSError:
        return []
    # Regál subchecklistu (R-10) je `<jméno>_ARCHIVE.md`, tedy sourozenec v TÉMŽE
    # adresáři a se stejným prefixem — `czechlist/T-019-uzivatele_ARCHIVE.md` vzoru
    # `T-019-*` vyhovuje. Bez tohohle vyloučení by první archivace dítěte deštníku
    # udělala z `T-019` E-UMBRELLA-AMBIGUOUS a rodič by přestal jít rozbalit.
    names = [n for n in names if not n.endswith(ARCHIVE_ITEMS_SUFFIX)]
    exact = id_ + ".md"
    if exact in names:
        return [exact]
    pref = id_ + UMBRELLA_SEP
    return [n for n in names if n.startswith(pref) and n.endswith(".md")]


def umbrella_target(id_: str, root: str) -> str | None:
    """Cesta k cílovému souboru, nebo None (chybí / je nejednoznačný)."""
    cands = umbrella_candidates(id_, root)
    return os.path.join(root, UMBRELLA_DIR, cands[0]) if len(cands) == 1 else None


def _umbrella_link_errors(text: str, path: str | None) -> list[str]:
    """§ 5.2 + A.3 — blokující nálezy u [>↑]. Bez `path` jen textové (NO-ID)."""
    errs: list[str] = []
    root = umbrella_root(path) if path else None
    for id_, head in umbrella_items(text):
        if not id_:
            errs.append(f"E-UMBRELLA-NO-ID: [>↑] bez id → {head}")
            continue
        if root is None:
            continue
        cands = umbrella_candidates(id_, root)
        if len(cands) > 1:
            errs.append(f"E-UMBRELLA-AMBIGUOUS: {id_} — víc souborů odpovídá vzoru: "
                        f"{', '.join(cands)}")
    return errs


def _umbrella_link_warnings(text: str, path: str | None) -> list[str]:
    """§ 5.3 — chybějící cíl je VAROVÁNÍ, ne chyba: kořen se zpracuje dál."""
    if not path:
        return []
    root = umbrella_root(path)
    out = []
    for id_, _head in umbrella_items(text):
        if id_ and not umbrella_candidates(id_, root):
            out.append(f"W-UMBRELLA-MISSING: {id_} — {UMBRELLA_DIR}/{id_}.md "
                       f"(ani {id_}-*.md) neexistuje")
    return out


def _umbrella_cycle_errors(path: str) -> list[str]:
    """§ 5.4 — graf odkazů mezi soubory musí být acyklický.

    DFS po skutečně rozlišených cílech. Načítá se jen to, co je na cestě (§ 5.5 mluví
    o líném načítání pro report; cyklus jinak než průchodem zjistit nejde).
    """
    root = umbrella_root(path)
    errs: list[str] = []
    done: set[str] = set()          # už kompletně prošlé (nemá smysl znovu)

    def walk(p: str, stack: list[str]) -> None:
        real = os.path.realpath(p)
        if real in stack:           # zpětná hrana = cyklus
            loop = stack[stack.index(real):] + [real]
            errs.append("E-UMBRELLA-CYCLE: " +
                        " → ".join(os.path.relpath(x, root) for x in loop))
            return
        if real in done:
            return
        if len(stack) >= UMBRELLA_MAX_DEPTH:
            errs.append(f"E-UMBRELLA-CYCLE: překročena hloubka {UMBRELLA_MAX_DEPTH} "
                        f"u {os.path.relpath(real, root)}")
            return
        try:
            body = read(p)
        except OSError:
            return
        for id_, _head in umbrella_items(body):
            if not id_:
                continue
            tgt = umbrella_target(id_, root)
            if tgt:
                walk(tgt, stack + [real])
        done.add(real)

    walk(path, [])
    return sorted(set(errs))


def _umbrella_errors(text: str, path: str | None = None) -> list[str]:
    """umbrella se kontroluje CELÁ: [x] rodič nesmí mít neuzavřené dítě.

    S `path` se kontroluje nad OVERLAY (R-10) — jinak by stačilo archivovat dítě a
    kontrola by o něm přestala vědět, tedy tiše přestala platit."""
    errs: list[str] = []
    scope = read_overlay(path, text) if path else text
    state_by = {i: s for (s, i, _) in parse_items(scope)}
    kids: dict[str, list[str]] = {}
    for child, par in parent_of(scope).items():
        kids.setdefault(par, []).append(child)
    for parent, children in kids.items():
        if state_by.get(parent) == "x":
            open_kids = [k for k in children if state_by.get(k) not in ("x", "-")]
            if open_kids:
                errs.append(f"umbrella {parent} [x], ale děti nejsou hotové: {open_kids}")
    return errs


def _archive_errors(text: str, path: str | None) -> list[str]:
    """Regál (R-10) je přesun, ne kopie ani skládka. Tři věty, každá za jednu škodu,
    která by jinak byla TICHÁ:

    - **`E-ARCHIVE-DUP`** — ID nesmí žít v obou souborech naráz. Dvojník znamená, že
      `cz stats` počítá položku dvakrát a `cz done` mění tu kopii, kterou nikdo nečte.
    - **`E-ARCHIVE-OPEN`** — do regálu patří jen `[x]`/`[-]`. Otevřená položka odložená
      do regálu zmizí z fronty, a přitom `cz check` mlčí: nikdo ji nehledá.
    - **povinná pole** — `[x]` bez proofu se archivací nesmí „uklidit". Kontrola drží
      dál, jen se ptá regálu.
    """
    if not path:
        return []
    a = archive_text(path, text)
    if not a.strip():
        return []
    errs: list[str] = []
    live = {i for (_s, i, _d) in parse_items(text)}
    arch = [(s, i) for (s, i, _d) in parse_items(a)]
    both = sorted({i for (_s, i) in arch if i in live})
    if both:
        errs.append(f"E-ARCHIVE-DUP: ID je v živém souboru i v regálu: {both[:10]}"
                    + (f" (… a dalších {len(both) - 10})" if len(both) > 10 else ""))
    ids = [i for (_s, i) in arch]
    adup = sorted({i for i in ids if ids.count(i) > 1})
    if adup:
        errs.append(f"E-ARCHIVE-DUP: duplicitní ID uvnitř regálu: {adup[:10]}")
    open_ = sorted({i for (s, i) in arch if s not in ("x", "-")})
    if open_:
        errs.append(f"E-ARCHIVE-OPEN: v regálu leží nehotová položka: {open_[:10]} "
                    f"— do regálu smí jen [x] a [-]")
    errs += [f"regál: {e}" for e in _item_field_errors(a)]
    return errs


# --------------------------------------------------------------------------- #
#  lint — statická kontrola JEDNOHO souboru (pro CI / PR / cz check)
# --------------------------------------------------------------------------- #
def lint(text: str, path: str | None = None) -> list[str]:
    """Blokující nálezy. `path` je volitelný — teprve s ním jdou kontroly, které
    sahají na disk (rozlišení cíle [>↑], cykly mezi soubory). Bez něj zůstává lint
    čistě textový (zpětná kompatibilita: `lint(text)` funguje dál)."""
    errs = _item_field_errors(text) + _umbrella_errors(text, path) + _lock_errors(text)
    errs += _umbrella_link_errors(text, path)
    errs += _archive_errors(text, path)
    if path and umbrella_items(text):
        errs += _umbrella_cycle_errors(path)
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


FILE_WARN_BYTES = 256 * 1024      # nad tímhle soubor nejde načíst nástroji s limitem
LOG_LINE_WARN_BYTES = 1024        # „terse" = 1 KRÁTKÝ řádek/kolo

# Tvrdý strop na JEDEN řádek logu (R-4). Měřeno v mBlue 31. 7. 2026: 390 řádků / 340 KB,
# medián 380 znaků, nejdelší 9 628 — při pravidle „jeden řádek na kolo". Ani jeden z nich
# nenapsal runner (`append_log` má strukturovaný krátký tvar); všechny píše `cz log` nebo
# ruka. Čte to prakticky jen audit dalšího kola, kterému stačí poslední tři řádky — a
# právě ty tři jsou dnes 6,9 KB, tedy víc než půlka celého kolového balíčku (R-1).
# Detail patří do commit message kola: tam už stejně je a git ho indexuje.
LOG_LINE_MAX_CHARS = 200


FILE_MAX_KB_DEFAULT = 60          # nové projekty ze šablony; existující si nastaví ráčnu

# PROVOZNÍ REZERVA RÁČNY. Bez ní se dá skončit na nule volna jedním legitimním sledem
# příkazů: `cz slim` → `cz sync --arm-size` → `cz slim`. Referenční nasazení tak dojelo
# na 38 B volna a `cz add` byl zablokovaný ÚPLNĚ — tedy krok 6 kola („přidej nové
# položky, které z práce vyplynuly") nešel provést.
#
# Nejhorší na tom je, že selhání je TICHÉ: kolo prostě přestane zakládat nálezy a nikdo
# si toho nemusí několik kol všimnout. Ráčna má růst škrtit, ne zavírat dveře — proto
# strop nesedne na dnešek, ale nechá pod sebou místo na běžný provoz. Nahoru se sama
# pořád nepohne a `cz slim` ji dál sráží.
RATCHET_HEADROOM_BYTES = 8 * 1024
RATCHET_HEADROOM_PCT = 5


def ratchet_kb(nbytes: int) -> int:
    """Na kolik nastavit `max-kb` pro soubor o `nbytes` — včetně provozní rezervy."""
    headroom = max(RATCHET_HEADROOM_BYTES, nbytes * RATCHET_HEADROOM_PCT // 100)
    return max(FILE_MAX_KB_DEFAULT, -(-(nbytes + headroom) // 1024))


def file_size_errors(text: str, max_kb: int | None,
                     before: str | None = None) -> list[str]:
    """E-FILE-SIZE (R-2). `max_kb=None` → strop není nastavený, nic se nehlásí.

    Dvojí režim, a ten rozdíl je celá pointa:

    - **statická kontrola** (`before=None`, tj. `cz check`) — soubor nad stropem je CHYBA
      a check končí nenulově. Přesně to zadání chce: `W-FILE-SIZE` svítilo v mBlue
      56 kol po sobě a `cz check` u něj končil exit 0, takže nikoho nezastavilo.

    - **kontrola ZÁPISU** (`before` = dnešní podoba souboru) — hlídá se PŘÍRŮSTEK, ne
      absolutní velikost. Zápis, který soubor nad stropem ještě zvětší, se odmítne;
      zápis, který ho zmenší nebo nechá stejný, projde VŽDYCKY.

    Kdyby se i u zápisu hlídala absolutní velikost, nástroj by si zabetonoval vlastní
    únikovou cestu: mBlue má dnes 261 KB, takže by přestalo fungovat `cz done`, `cz ask`,
    `cz add` — a hlavně `cz slim`, tedy jediný příkaz, který tu velikost umí srazit.
    Takhle se pila zastaví hned (soubor nad stropem už nesmí růst) a cesta ven zůstane
    průchozí."""
    if not max_kb:
        return []
    n = len(text.encode("utf-8"))
    if n <= max_kb * 1024:
        return []
    if before is not None and n <= len(before.encode("utf-8")):
        return []
    over = f"soubor má {n // 1024} KB (> {max_kb} KB, `max-kb` v ## Meta)"
    if before is None:
        return [f"E-FILE-SIZE: {over} — čtecí nástroje ho nenačtou celý; "
                f"zeštíhli ho (`cz slim`), nebo velké úkoly rozpadni do [>↑]"]
    return [f"E-FILE-SIZE: {over} a tenhle zápis by ho ještě zvětšil "
            f"(+{n - len(before.encode('utf-8'))} B) — zmenšující zápis projde vždycky, "
            f"rostoucí až po `cz slim`"]


def _hygiene_warnings(text: str) -> list[str]:
    """Soubor dusící sám sebe: velikost a kilobajtové řádky ## Log. Varovat průběžně —
    řez (Log/Archiv ven, velké úkoly do [>↑]) je levný teď, drahý po roce (viz R63)."""
    out = []
    nbytes = len(text.encode("utf-8"))
    if nbytes > FILE_WARN_BYTES:
        out.append(f"W-FILE-SIZE: soubor má {nbytes // 1024} KB (> {FILE_WARN_BYTES // 1024} KB) "
                   f"— nástroje s limitem ho nenačtou celý; řež ## Log/## Archiv, velké úkoly do [>↑]")
    longs = [l for l in log_lines(text) if len(l.encode("utf-8")) > LOG_LINE_WARN_BYTES]
    if longs:
        out.append(f"W-LOG-LINE: {len(longs)}× řádek ## Log přes {LOG_LINE_WARN_BYTES} B "
                   f"— terse = 1 krátký řádek/kolo; detail patří do commitu, ne do Logu")
    return out


ARTIFACT_RE = re.compile(r"(?m)^[ \t]*- artifact:[ \t]*(\S.*)$")
_COMMIT_PROOF_RE = re.compile(r"`[^`\n]*[0-9a-f]{7,40}[^`\n]*`")


def _artifact_warnings(text: str, path: str | None) -> list[str]:
    """Proof, jehož artefakt žije MIMO git, tiše stárne (mBlue: schéma Atelonu i hotový
    ETL skript zmizely při úklidu disku a [x] zůstal formálně platný, fakticky
    neověřitelný — přišlo se na to o 50 kol později). Konvence: pole `artifact:`
    říká, kde artefakt fyzicky žije; tady se hlídá, že tam pořád je."""
    if not path:
        return []
    root = umbrella_root(path)
    out = []
    for block in re.split(r"(?=^\s*- \[)", text, flags=re.M):
        m = re.match(rf"^\s*- \[(?:{STATE_ALT})\]\s+`({ID_PATTERN})`", block)
        am = ARTIFACT_RE.search(block) if m else None
        if not am:
            continue
        p = am.group(1).strip().strip("`").split()[0].strip("`")
        if not (os.path.exists(os.path.join(root, os.path.expanduser(p)))
                or os.path.exists(os.path.expanduser(p))):
            out.append(f"W-ARTIFACT-MISSING: {m.group(1)} — artefakt „{p}\" neexistuje "
                       f"(proof mimo git zestárl; obnov ho, nebo položku reopeni)")
    return out


def _collapse_warnings(text: str) -> list[str]:
    """Sbalení [x] do <details> smí jen s commit-proofem: commit přežije, kdežto
    sbalená analýza/měření je nenávratně pryč (mBlue R63). Ostatní krať na místě."""
    out = []
    for dm in re.finditer(r"<details[^>]*>(.*?)</details>", text, re.S):
        for block in re.split(r"(?=^\s*- \[)", dm.group(1), flags=re.M):
            m = re.match(rf"^\s*- \[x\]\s+`({ID_PATTERN})`", block)
            if m and not _COMMIT_PROOF_RE.search(block):
                out.append(f"W-COLLAPSE-NO-COMMIT: {m.group(1)} sbalený v <details> bez "
                           f"commit-proofu — sbalením se důkaz ztrácí; rozbal, nebo doplň commit")
    return out


def _log_dual_warnings(text: str, path: str | None) -> list[str]:
    """## Log v souboru + <basename>_LOG.md vedle sebe = dva logy, z nichž jeden lže
    tichým vynecháním (mBlue: CHECKLIST_LOG.md se přestal dohánět u R37). Vyber jeden."""
    if not path or not re.search(r"(?m)^##\s+Log\s*$", text):
        return []
    d = os.path.dirname(os.path.abspath(path)) or "."
    twin = os.path.join(d, os.path.splitext(os.path.basename(path))[0] + "_LOG.md")
    if os.path.exists(twin):
        return [f"W-LOG-DUAL: ## Log v souboru i {os.path.basename(twin)} vedle sebe — "
                f"dva logy, jeden lže tichým vynecháním; vyber jeden a druhý smaž/archivuj"]
    return []


_PARENT_META_RE = re.compile(r"(?m)^- parent:[ \t]*(" + ID_PATTERN + r")[ \t]*$")


def _known_item_ids(text: str, path: str | None) -> set[str]:
    """ID, na která smí `depends-on` v tomhle souboru ukázat: položky živého souboru
    + jeho regálu. U SUBCHECKLISTU (`## Meta` má `parent:`) k tomu ještě kořen a jeho
    regál — dítě běžně čeká na kořenovou položku (`T-344.4` → `T-334`) a to je legální.

    Nahoru (dítě → kořen) je to JEDEN soubor a jen při `cz check`. Dolů (kořen → děti)
    se nesestupuje vůbec, viz `_dep_resolution_warnings`."""
    ids = {i for (_s, i, _d) in parse_items(text)} | archived_ids(path, text)
    if not path or not _PARENT_META_RE.search(text):
        return ids
    root_file = os.path.join(umbrella_root(path), "CHECKLIST.md")
    if not os.path.exists(root_file):
        return ids
    try:
        rt = read(root_file)
    except OSError:
        return ids
    return ids | {i for (_s, i, _d) in parse_items(rt)} | archived_ids(root_file, rt)


def _dep_resolution_warnings(text: str, path: str | None) -> list[str]:
    """W-DEP-UNRESOLVED (T-390) — `depends-on` na ID, které v dosahu souboru NEEXISTUJE.

    **Proč je to varování, a ne kosmetika:** nesplněná závislost položku tiše vyřadí
    z `actionable_frontier`, takže `cz next` ji nikdy nenabídne. Navenek to vypadá jako
    „na to ještě nedošlo", ne jako chyba — a proto to nikdo nehledá. Doloženo v mBlue:
    `T-291` čeká na `T-282.7`, které je `[x]` v `czechlist/T-282-vyber-entit-v-navigaci.md`
    už od R241, a od té doby stálo mimo frontu, aniž by cokoli cvaklo.

    **Mezisouborové `depends-on` se ZÁMĚRNĚ nezavádí** (zamčeno testem
    `test_umbrella_next.test_child_deps_are_evaluated_inside_its_own_file`, T-322;
    SPEC § 5.5 líné načítání). Sestup kořene do subchecklistů by musel číst
    `czechlist/**/*.md` při KAŽDÉM `cz next`, a hlavně by nefungoval: cesta k dítěti
    vede přes marker `[>↑]` rodiče, takže osiřelý subchecklist (rodič zrušen/ztracen)
    zůstane mimo dosah tak jako tak, a blind glob by do `done_ids` natáhl i příkladová
    ID ze `czechlist/SPEC-linked-umbrella.md`. Proto se to hlásí a závislost se píše jinak.
    """
    known = _known_item_ids(text, path)
    root = umbrella_root(path) if path else None
    out = []
    for (_s, id_, deps) in parse_items(text):
        missing = [d for d in dict.fromkeys(deps) if d not in known]
        if not missing:
            continue
        hints = []
        for d in missing:
            # Levná nápověda BEZ čtení: ID s tečkou má prefix, na který může existovat
            # subchecklist. Jen glob přes jména souborů, žádný sestup dovnitř.
            head = d.split(".")[0]
            if root and "." in d and umbrella_candidates(head, root):
                hints.append(f"{d} (žije v {UMBRELLA_DIR}/{head}-*.md — "
                             f"přes hranici souboru se NEROZŘEŠÍ)")
            else:
                hints.append(d)
        out.append(f"W-DEP-UNRESOLVED: {id_} — depends-on: {', '.join(hints)}; "
                   f"takové ID není ani v souboru, ani v regálu, takže závislost už nikdy "
                   f"nebude [x] a položka se NIKDY neobjeví ve frontě (`cz next`). "
                   f"Přepiš závislost na ID v dosahu, nebo ji zruš a důvod napiš do notes")
    return out


_ANCHOR_LINK_RE = re.compile(r"\]\(([A-Za-z0-9_./-]+\.md)#([^)\s]+)\)")
_HEADING_ID_RE = re.compile(r"(?m)^#{1,6}[ \t]+`?(" + ID_PATTERN + r")`?\b")


def _archive_anchor_warnings(text: str, path: str | None) -> list[str]:
    """W-ANCHOR-BROKEN (T-391) — odkaz `[…](ARCHIV.md#kotva)` na kotvu, která tam není.

    Dlouhá próza žije v archivech a v checklistu po ní zbyl JEN tenhle odkaz, takže
    rozbitá kotva znamená, že se k zadání nikdo nedostane. Selže to tiše: soubor
    existuje, prohlížeč jen skočí na začátek. Doloženo `T-331`, jejíž `proof:` mířil na
    `#t-331-proof` — nadpis s tím suffixem nikdy nevznikl.

    **Kotva se rozřešuje podle KONVENCE projektu, ne podle GitHub sluggeru:** odkazuje se
    `#<id>` a v archivu stojí `### <ID>` nebo `### <ID> — název`. Kdyby se počítal plný
    slug, byl by „rozbitý" i nadpis s názvem, tedy 438 odkazů ze 439 — varování, které
    křičí na všechno, nepřečte nikdo. Rozhoduje ID v nadpisu.
    """
    if not path:
        return []
    base = os.path.dirname(os.path.abspath(path)) or "."
    ids_by_file: dict[str, set[str] | None] = {}
    out = []
    for tgt, anchor in dict.fromkeys(_ANCHOR_LINK_RE.findall(text)):
        if tgt not in ids_by_file:
            full = os.path.join(base, tgt)
            try:
                ids_by_file[tgt] = {m.lower() for m in _HEADING_ID_RE.findall(read(full))}
            except OSError:
                ids_by_file[tgt] = None
        known = ids_by_file[tgt]
        if known is None:
            out.append(f"W-ANCHOR-BROKEN: odkaz na {tgt}#{anchor} — soubor {tgt} neexistuje")
        elif anchor.lower() not in known:
            out.append(f"W-ANCHOR-BROKEN: {tgt}#{anchor} — v {tgt} žádný nadpis s tímhle ID "
                       f"není; odkaz vypadá živě, ale skočí na začátek souboru "
                       f"(kotva se píše `#<id>`, tj. `#t-331`, ne `#t-331-proof`)")
    return out


_SUBCHECKLIST_FILE_RE = re.compile(rf"^({ID_PATTERN})(?:-.*)?\.md$")
_UMBRELLA_MARKER_ID_RE = re.compile(rf"(?m)^\s*- \[{UMBRELLA_LINKED}\]\s*`({ID_PATTERN})`")


def _orphan_subchecklist_warnings(text: str, path: str | None) -> list[str]:
    """W-SUBCHECKLIST-ORPHAN (T-392) — soubor v `czechlist/`, jehož rodič v checklistu NENÍ.

    Opačný směr než `W-UMBRELLA-MISSING`: ta hlásí marker bez souboru, tahle soubor bez
    markeru. Selže to úplně tiše, protože **jediná cesta k dětem vede přes marker `[>↑]`
    rodiče** — bez něj `cz next` nesestoupí, `cz stats` subchecklist nepočítá a jeho
    otevřené děti nikdo neuvidí ve frontě. Soubor přitom dál existuje a vypadá živě.

    Doloženo v mBlue: `T-282` (53 KB, 7 dětí, dvě doslovná rozhodnutí Dana) zmizel
    z `CHECKLIST.md` splicem v `50d7ce4` (R244) a **52 kol** to nikdo nezaznamenal;
    `cz check --since` to nechytí, protože ID zmizelo dřív a od té doby je stav
    konzistentní sám se sebou. Je to týž druh vady, jaký `0fce302` opravovalo u hlavičky
    sekce — splice, který sežral řádek, ne obsah.

    **Cena je nulová, dokud je čisto** (§ 5.5 líné načítání): napřed jen `listdir` a dvě
    množinová porovnání proti živému souboru a regálu. Teprve když nějaký kandidát na
    sirotka zbude, dočte se `czechlist/*.md` — kvůli vnořeným deštníkům, které smí na
    kořenové ID ukázat z jiného subchecklistu. Ve zdravém projektu k tomu nedojde.
    """
    if not path or _PARENT_META_RE.search(text):
        return []                       # subchecklist kořen nekontroluje
    root = umbrella_root(path)
    czdir = os.path.join(root, UMBRELLA_DIR)
    try:
        names = sorted(os.listdir(czdir))
    except OSError:
        return []
    known = {i for (_s, i, _d) in parse_items(text)} | archived_ids(path, text)
    cands = {}
    for name in names:
        m = _SUBCHECKLIST_FILE_RE.match(name)
        # ID s tečkou je dítě CIZÍHO subchecklistu — kořen o něm vědět nemá (§ 5.5).
        if not m or "." in m.group(1) or m.group(1) in known:
            continue
        cands[m.group(1)] = name
    if not cands:
        return []
    for name in names:                  # až teď se čte: vnořený deštník smí ukazovat z jiného souboru
        if not name.endswith(".md"):
            continue
        try:
            markers = _UMBRELLA_MARKER_ID_RE.findall(read(os.path.join(czdir, name)))
        except OSError:
            continue
        for id_ in markers:
            if cands.get(id_) not in (None, name):   # sám na sebe se neukotví (E-UMBRELLA-CYCLE)
                del cands[id_]
    base = os.path.basename(path)
    return [f"W-SUBCHECKLIST-ORPHAN: {UMBRELLA_DIR}/{cands[i]} — ID {i} není ani v {base}, "
            f"ani v regálu, ani v jiném subchecklistu, takže ten soubor NEMÁ RODIČE. "
            f"K dětem se chodí jen přes marker `[>↑]` rodiče: `cz next` do souboru "
            f"nesestoupí, `cz stats` ho nepočítá a jeho otevřené položky nikdo neuvidí ve "
            f"frontě. Vrať položku {i} do checklistu (staré znění najdeš přes "
            f"`git log -S'`{i}`' -- {base}`), nebo soubor smaž, je-li opuštěný schválně"
            for i in sorted(cands)]


def lint_warnings(text: str, path: str | None = None) -> list[str]:
    """Neblokující nálezy (W-*). Drží se stranou od lint(), aby `cz check` a zápis
    kvůli varování nespadly — SPEC § 5.3 chce u chybějícího cíle varování, ne chybu."""
    return (_umbrella_link_warnings(text, path) + _hygiene_warnings(text)
            + _artifact_warnings(text, path) + _collapse_warnings(text)
            + _log_dual_warnings(text, path) + _dep_resolution_warnings(text, path)
            + _archive_anchor_warnings(text, path) + _orphan_subchecklist_warnings(text, path))


# --------------------------------------------------------------------------- #
#  Validace po kole — runner odmítne nekonzistentní zápis
# --------------------------------------------------------------------------- #
def validate(before: str, after: str, path: str | None = None) -> list[str]:
    errs: list[str] = []
    errs += _item_field_errors(after)
    errs += _umbrella_errors(after, path)
    errs += _umbrella_link_errors(after, path)
    errs += _archive_errors(after, path)

    # 2) ID jsou neměnná (žádné nesmí zmizet)
    #    R-10: archivace je PŘESUN. ID, které odešlo do regálu, nezmizelo — a naopak,
    #    kdyby zmizelo z obou, tahle věta ho pořád chytí. Bez `path` (čistě textová
    #    validace) platí přísnější starý tvar.
    #    ⚠️ Odečítá se `item_ids(regál)`, NE `archived_ids(regál)`. `item_ids` bere
    #    každé backtickované ID kdekoli v textu — tedy i pouhou ZMÍNKU. Když se s
    #    archivovaným blokem odstěhuje zmínka o `T-315.4` z cizího `notes-agent`,
    #    `archived_ids` (které parsuje jen hlavičky položek) o ní neví a validace
    #    ohlásí ztracené ID, které se nikam neztratilo. Chyceno `cz check --since`
    #    na ostré migraci mBlue, ne v testu.
    lost = set(item_ids(before)) - set(item_ids(after)) - set(item_ids(archive_text(path)))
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
        m = re.match(rf"^\s*- \[(?:{STATE_ALT})\]\s+`({ID_PATTERN})`", block)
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
        m = re.match(rf"^\s*- \[(?:{STATE_ALT})\]\s+`({ID_PATTERN})`", block)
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
            errs = validate(text, new_text, path)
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
        body = read(a.checklist)
        errs = lint(body, a.checklist)
        for w in lint_warnings(body, a.checklist):
            print(f"⚠ {w}")            # W-* neshazují check (SPEC § 5.3)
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
