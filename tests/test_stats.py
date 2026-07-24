#!/usr/bin/env python3
"""
Test `cz stats` — stav checklistu jedním pohledem + co hoří na call.

Pointa: stats je čistě read-only souhrn. Musí spočítat položky a postup,
ukázat frontu splnitelných úkolů a hlavně vytáhnout „co hoří": spory [D],
otázky [Q], hlášení z ## Nahlášené, blokace [!], verify [?], thrash ze
sidecar logu. Když nic nehoří, řekne to explicitně.

Spuštění:  python3 tests/test_stats.py
"""
import contextlib, importlib.util, io, json, os, sys, tempfile
from importlib.machinery import SourceFileLoader

HERE = os.path.dirname(os.path.abspath(__file__))
# cz je bezpřípony skript → loader musíme určit ručně (spec_from_file_location by ho nepoznal)
loader = SourceFileLoader("cz", os.path.join(HERE, "..", "cz"))
spec = importlib.util.spec_from_loader("cz", loader)
CZ = importlib.util.module_from_spec(spec); loader.exec_module(CZ)

fails = []


def ok(label, cond):
    if not cond:
        fails.append(label)


HOT = """<!-- lcl:v1 -->
# Testovací projekt

## Meta
- lang: cs
- version: 0.3.0
- round: 7
- next-id: T-010
- lock: none

## Nahlášené
- Login občas vrací 500 po refresh tokenu

## Vyřešeno

## Modul A
> **Popis:** testovací sekce.

- [x] `T-001` Hotová věc
  - proof: pytest -k a → 2 passed
- [ ] `T-002` Volná věc
  - depends-on: —
- [ ] `T-003` Závislá věc
  - depends-on: T-002
- [!] `T-004` Blokovaná věc
  - blocker: čeká na lab
- [Q] `T-005` Otázková věc
  - questions:
    - jaký limit?
- [D] `T-006` Sporná věc
  - dispute: koliduje s INV-1
- [?] `T-007` K ověření
  - verify: klikni v UI a zkontroluj toast
- [-] `T-008` Zrušená věc

## Deník
Člověk Test: založeno.
"""

CLEAN = """<!-- lcl:v1 -->
# Čistý projekt

## Meta
- lang: cs
- version: 0.1.0
- round: 2
- next-id: T-003
- lock: none

## Nahlášené

## Modul A
> **Popis:** testovací sekce.

- [x] `T-001` Hotová věc
  - proof: ok
- [ ] `T-002` Volná věc
  - depends-on: —

## Deník
Člověk Test: založeno.
"""


class _Args:
    def __init__(self, json=False):
        self.json = json


def run_stats(text, log="", subs=None, as_json=False):
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "CHECKLIST.md")
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        if log:
            with open(path + ".log", "w", encoding="utf-8") as f:
                f.write(log)
        if subs:
            os.mkdir(os.path.join(tmp, "czechlist"))
            for name, body in subs.items():
                with open(os.path.join(tmp, "czechlist", name), "w", encoding="utf-8") as f:
                    f.write(body)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            CZ.cmd_stats(path, _Args(json=as_json))
        return buf.getvalue()


# ---- horký soubor: všechno hoří ----
out = run_stats(HOT, log="- R5 · agent-a · t · REOPEN T-001\n"
                         "- R6 · agent-b · t · REOPEN T-001\n"
                         "- R7 · agent-c · t · REOPEN T-001\n")
ok("hlavička s kolem", "kolo 7" in out)
ok("verze checklistu", "checklist v0.3.0" in out)
ok("počet položek", "položky:  8" in out)
ok("postup nepočítá [-]", "1/7 hotovo" in out)
ok("fronta jen splnitelné", "splnitelných hned 1" in out and "T-002" in out)
ok("další na řadě", "další na řadě: T-002" in out)
ok("hoří: spor", "[D] T-006" in out and "koliduje s INV-1" in out)
ok("hoří: otázka (pod-odrážka)", "[Q] T-005" in out and "jaký limit?" in out)
ok("hoří: nahlášené", "nahlášené: Login občas vrací 500" in out)
ok("hoří: blokace", "[!] T-004" in out and "čeká na lab" in out)
ok("hoří: verify", "[?] T-007" in out and "toast" in out)
ok("hoří: thrash ze sidecar logu", "thrash: T-001 reopenutý 3×" in out)
ok("spor dřív než otázka (naléhavost)", out.find("[D] T-006") < out.find("[Q] T-005"))

# ---- čistý soubor: nic nehoří ----
out = run_stats(CLEAN)
ok("čistý: nic nehoří", "nic nehoří" in out)
ok("čistý: bez 🔥", "🔥" not in out)

# ---- sekce v rozpadu ----
out = run_stats(HOT)
ok("rozpad po sekcích", "· Modul A" in out)

# ---- subchecklisty [>↑]: počty i ohně z dětí ----
SUB_PARENT = HOT.replace("- [ ] `T-002` Volná věc",
                         "- [>↑] `T-002` Deštník do souboru")
SUB_BODY = """<!-- lcl:v1 -->
# T-002 — subchecklist

## Meta
- round: 1
- next-id: T-002.3

## Děti
- [x] `T-002.1` hotové dítě
  - proof: ok
- [Q] `T-002.2` tázavé dítě
  - questions: kolik přesně?
"""
out = run_stats(SUB_PARENT, subs={"T-002-destnik.md": SUB_BODY})
ok("subchecklist v součtu (8+2=10)", "položky:  10" in out)
ok("subchecklist vypsán", "↑ T-002 — czechlist/T-002-destnik.md" in out)
ok("oheň z dítěte s původem", "[Q] T-002.2 (czechlist/T-002-destnik.md)" in out)
ok("otázka dítěte v ohních", "kolik přesně?" in out)

# ---- --json: stejná data strojově ----
d = json.loads(run_stats(SUB_PARENT, subs={"T-002-destnik.md": SUB_BODY}, as_json=True))
ok("json: total", d["total"] == 10)
ok("json: subchecklists", len(d["subchecklists"]) == 1 and d["subchecklists"][0]["id"] == "T-002")
ok("json: sections", any(s["name"] == "Modul A" for s in d["sections"]))
ok("json: fires mají kind", {f["kind"] for f in d["fires"]} >= {"dispute", "question", "reported"})
ok("json: lock null", d["lock"] is None)

# ---- vypršelý zámek hoří ----
stale = HOT.replace("- lock: none",
                    "- lock: R8@agent-x since: 2020-01-01T00:00:00Z")
out = run_stats(stale)
ok("vypršelý zámek v hlavičce", "VYPRŠELÝ" in out)
ok("vypršelý zámek hoří", "cz lock release" in out)


if fails:
    print("✘ test_stats:")
    for f in fails:
        print(f"   - {f}")
    sys.exit(1)
print("✔ test_stats: OK")
