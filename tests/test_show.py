#!/usr/bin/env python3
"""
Test `cz show <ID>` (aliasy `about` / `info`) — všechno, co nástroj o JEDNÉ položce ví.

Pointa: odpověď na „co je T-314?" dnes stojí grep přes čtyři soubory (blok je v
CHECKLIST.md NEBO v subchecklistu, dlouhý důkaz v archivu, historie v `## Log` i
v sidecaru i v gitu). Test hlídá právě ty spoje, které se ručně nejsnáz přehlédnou:

- `depends-on` přes hranici souboru se rozřeší (dítě deštníku čeká na položku z kořene),
- obrácený směr („kdo čeká na tohle") se sesbírá i ze subchecklistů,
- položka, která v checklistu UŽ NENÍ, nekončí mlčením — archiv a log se prohledají,
- `show` je read-only: soubor po něm musí být bajtově stejný.

Spuštění:  python3 tests/test_show.py
"""
import contextlib, importlib.util, io, json, os, sys, tempfile
from importlib.machinery import SourceFileLoader

HERE = os.path.dirname(os.path.abspath(__file__))
loader = SourceFileLoader("cz", os.path.join(HERE, "..", "cz"))
spec = importlib.util.spec_from_loader("cz", loader)
CZ = importlib.util.module_from_spec(spec); loader.exec_module(CZ)
R = CZ.R

fails = []


def ok(label, cond):
    if not cond:
        fails.append(label)


DOC = """<!-- lcl:v1 -->
# Zkušební projekt

## Meta
- lang: cs
- round: 12
- version: 0.3.1
- next-id: T-020
- lock: none

## Log
- R11 · agent-a · 2026-07-22 · REOPEN T-014 · proof neseděl
- R12 · agent-b · 2026-07-23 · done T-014

## Nahlášené
- Login občas 500 po tokenu, souvisí s T-014

## A. Auth
> INV-1: žádný endpoint bez rate-limitu.

- [x] `T-006` Zavést Redis counter
  - proof: pytest -k redis → 2 passed

- [x] `T-014` Rate-limit /login
  - why: brute-force
  - depends-on: T-006
  - kontext: [CHECKLIST_DONE.md](CHECKLIST_DONE.md#t-014)
  - proof: pytest -k rl → 3 passed

- [ ] `T-018` Audit log přihlášení
  - depends-on: T-014

- [>↑] `T-024` Přestavba menu

## B. Ostatní

- [>] `T-030` Velký úkol
  - split-into: T-031, T-032

- [ ] `T-031` Část 1
  - parent: T-030

- [ ] `T-032` Část 2
  - parent: T-030
"""

SUB = """# T-024 — Přestavba menu

Subchecklist k `T-024` v [`../CHECKLIST.md`](../CHECKLIST.md).

## Meta
- parent: T-024
- next-id: T-024.3
- lock: none

---

- [x] `T-024.1` Migrace položek
  - proof: `53dc4ff`

- [ ] `T-024.2` Filtry
  - depends-on: T-024.1, T-014
"""

ARCHIVE = """# Archiv — CHECKLIST_DONE.md

### T-014 — Rate-limit /login

_2026-07-30:_

Plný důkaz: 3 testy, limit 5/min na IP, backoff 2^n se stropem 60 s.

### T-002 — Dávno sbalená položka

_2026-06-01:_

Blok už v checklistu není, žije jen tady.
"""


class _Args:
    def __init__(self, id, full=False, json=False):
        self.id, self.full, self.json = id, full, json


def run(id_, **kw):
    """Vrátí (stdout, soubor po běhu) — druhé kvůli kontrole, že show nic nemění."""
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "CHECKLIST.md")
        os.makedirs(os.path.join(tmp, R.UMBRELLA_DIR))
        for p, t in ((path, DOC),
                     (os.path.join(tmp, R.UMBRELLA_DIR, "T-024-prestavba-menu.md"), SUB),
                     (os.path.join(tmp, "CHECKLIST_DONE.md"), ARCHIVE),
                     (path + ".log", "- R11 · agent-a · REOPEN T-014 · sidecar\n"),
                     (os.path.join(tmp, "INBOX.md"),
                      "- [ ] 2026-08-01 · Člověk Dan · mrknout na T-014, zdá se pomalé\n")):
            with open(p, "w", encoding="utf-8") as f:
                f.write(t)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            CZ.cmd_show(path, _Args(id_, **kw))
        with open(path, encoding="utf-8") as f:
            return buf.getvalue(), f.read()


# ---- hlavička: stav slovem, název, kde to leží ----
out, after = run("T-014")
ok("hlavička se stavem", "cz show T-014 — [x] hotovo · „Rate-limit /login\"" in out)
ok("kde", "CHECKLIST.md" in out and "sekce „A. Auth\"" in out)
ok("kolo a verze", "kolo 12" in out and "v0.3.1" in out)
ok("blok verbatim", "  - proof: pytest -k rl → 3 passed" in out)
ok("show NIC nemění", after == DOC)

# ---- oba směry závislostí; zpětný i ze subchecklistu ----
ok("depends-on rozřešen", "T-006 · [x] · Zavést Redis counter" in out)
ok("blokuje T-018", "T-018 · [ ] · Audit log přihlášení" in out)
ok("blokuje i přes hranici souboru",
   "T-024.2" in out and "czechlist/T-024-prestavba-menu.md" in out)

# ---- archiv: `kontext:` se vloží inline a NEopakuje se podruhé pod „archiv" ----
ok("kontext inline", "backoff 2^n se stropem 60 s" in out)
ok("archiv se nezdvojuje", out.count("backoff 2^n se stropem 60 s") == 1)

# ---- historie: ## Log i sidecar, REOPEN spočítaný, nahlášené a inbox ----
ok("log z ## Log", "R12 · agent-b" in out)
ok("log ze sidecaru", "sidecar" in out)
ok("REOPEN spočítán", "1× REOPEN" in out)
ok("nahlášené", "Login občas 500" in out)
ok("inbox", "mrknout na T-014" in out)

# ---- rodina: inline rozpad (split-into + parent:) i deštník do souboru ----
ok("děti inline rozpadu", all(x in run("T-030")[0] for x in ("T-031", "T-032")))
sub_out = run("T-024")[0]
ok("subchecklist", "czechlist/T-024-prestavba-menu.md" in sub_out)
ok("subchecklist se stavy", "2 položky" in sub_out and "1× hotovo" in sub_out)

# ---- dítě v subchecklistu: najde se, a jeho závislost na položce z KOŘENE se rozřeší ----
# (bez rejstříku přes celý strom by tu vylezlo „není v tomhle souboru" — což je nepravda)
kid = run("T-024.2")[0]
ok("dítě se najde v subchecklistu", "czechlist/T-024-prestavba-menu.md" in kid)
ok("dep přes hranici souboru", "T-014 · [x] · Rate-limit /login" in kid)
ok("dítě zná rodiče", "rodič" in kid and "T-024" in kid)
ok("služební sekce se nehlásí", "sekce „Meta\"" not in kid)

# ---- ID tolerantně: `314`, `t-14` i `T-014` míří na tutéž položku ----
for raw in ("t-014", "T-14", "14", "`T-014`"):
    ok(f"ID `{raw}`", "cz show T-014 — [x] hotovo" in run(raw)[0])

# ---- položka, která v checklistu UŽ NENÍ: stopy se přesto najdou ----
gone = run("T-002")[0]
ok("chybějící řekne, že chybí", "v žádném checklistu NENÍ" in gone)
ok("chybějící najde archiv", "žije jen tady" in gone)
ok("chybějící nehlásí „nic\"", "nejspíš nikdy neexistovalo" not in gone)

never = run("T-999")[0]
ok("neexistující to řekne rovnou", "nejspíš nikdy neexistovalo" in never)
ok("neexistující poradí next-id", "T-020" in never)

# ---- --json: tatáž data strojově ----
d = json.loads(run("T-014", json=True)[0])
ok("json found", d["found"] and d["id"] == "T-014" and d["state"] == "x")
ok("json deps", d["deps"] == [{"id": "T-006", "state": "x",
                               "title": "Zavést Redis counter", "file": None}])
ok("json blocks", {b["id"] for b in d["blocks"]} == {"T-018", "T-024.2"})
ok("json reopens", d["reopens"] == 1)

# ---- --full: dlouhý archivní blok se bez něj zkrátí, s ním ne ----
long_arch = ARCHIVE + "\n### T-006 — Redis\n\n_2026-05-01:_\n\n" \
            + "\n".join(f"řádek {n}" for n in range(CZ._SHOW_CLIP + 20)) + "\n"
_orig, ARCHIVE = ARCHIVE, long_arch
ok("bez --full se archiv zkrátí", "celé s `--full`" in run("T-006")[0])
ok("s --full je celý", "řádek 55" in run("T-006", full=True)[0])
ARCHIVE = _orig

# ---- regál (R-10): co odvezl `cz archive`, nesmí `show` prohlásit za neexistující ----
# Švy mezi dvěma větvemi nástroje: `archive` uklízí hotové položky VERBATIM do regálu (ne pod
# kotvu `### <ID>`, jak to dělá `done` s dlouhým důkazem), takže hledání archivu přes kotvy
# ho mine. Bez tohohle testu `show` na všechno uklizené odpoví „nejspíš nikdy neexistovalo".
SHELF_DOC = """<!-- lcl:v1 -->
# Regálový projekt

## Meta
- lang: cs
- round: 3
- version: 0.1.0
- next-id: T-042
- lock: none

## A. Jádro
- [ ] `T-041` Navázat na hotovou věc
  - why: čeká na položku, která je už v regálu
  - depends-on: T-040
  - proof:
"""

SHELF = """<!-- lcl:archive:v1 -->
# Regál hotových položek — regálový projekt

## A. Jádro

- [x] `T-040` Hotová a odvezená položka
  - why: byla hotová, tak šla z živého souboru pryč
  - depends-on: —
  - proof: ověřeno commitem abc1234
"""


def run_shelf(id_, **kw):
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "CHECKLIST.md")
        for p, t in ((path, SHELF_DOC), (os.path.join(tmp, "CHECKLIST_ARCHIVE.md"), SHELF)):
            with open(p, "w", encoding="utf-8") as f:
                f.write(t)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            CZ.cmd_show(path, _Args(id_, **kw))
        return buf.getvalue()


shelved = run_shelf("T-040")
ok("regál: položka se najde", "cz show T-040 — [x] hotovo · „Hotová a odvezená položka\"" in shelved)
ok("regál: řekne, kde leží", "CHECKLIST_ARCHIVE.md" in shelved and "regál" in shelved)
ok("regál: blok verbatim", "  - proof: ověřeno commitem abc1234" in shelved)
ok("regál: nehlásí „nic\"", "nejspíš nikdy neexistovalo" not in shelved)
ok("regál: není subchecklist", "subchecklist deštníku" not in shelved)

waiting = run_shelf("T-041")
ok("regál: depends-on na archivovanou se rozřeší",
   "T-040 · [x] · Hotová a odvezená položka" in waiting and "CHECKLIST_ARCHIVE.md" in waiting)

ds = json.loads(run_shelf("T-040", json=True))
ok("regál: json found + archived", ds["found"] and ds["archived"] and ds["state"] == "x")
ok("regál: json se nelintuje", ds["lint"] == [])
dl = json.loads(run_shelf("T-041", json=True))
ok("živá položka archived=False", dl["found"] and dl["archived"] is False)
ok("regál: cizí ID pořád odpoví po pravdě",
   "nejspíš nikdy neexistovalo" in run_shelf("T-777"))


if fails:
    print("✘ test_show:")
    for f in fails:
        print(f"   - {f}")
    sys.exit(1)
print("✔ test_show: OK")
