#!/usr/bin/env python3
"""
Test auto-založení kostrových sekcí (report/resolve/diary) + kotev @cz.

Pointa: vrostlý dialekt (mBlue: jen Meta + Sekce A–G + Log) kostrové sekce
nikdy neměl a report/resolve/diary padaly. Teď si chybějící sekci založí samy —
append-only, na konvenčním místě (Nahlášené za Konvence/Meta, Vyřešeno za
Nahlášené, Deník na úplný konec), s kotvou <!-- @cz:slug --> pro programové
edity. Deník nesmí porušit pravidlo „poslední sekce".

Spuštění:  python3 tests/test_sections.py
"""
import contextlib, importlib.util, io, os, sys, tempfile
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


GROWN = """<!-- lcl:v1 -->
# Vrostlý projekt (dialekt bez kostrových sekcí)

## Meta
- lang: cs
- round: 9
- next-id: T-020
- lock: none

## Sekce A — Akutní
> **Popis:** …v próze se smí psát Deník i ## Log a nesmí to mást.

- [x] `T-010` Hotové
  - proof: ok

## Log
- R9 · agent · 2026-07-24 · done T-010
"""


class _Args:
    def __init__(self, **kw):
        self.__dict__.update(kw)
        self.as_ = kw.get("as_")


def run(cmd, doc, **kw):
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "CHECKLIST.md")
        with open(path, "w", encoding="utf-8") as f:
            f.write(doc)
        buf, err = io.StringIO(), None
        try:
            with contextlib.redirect_stdout(buf):
                cmd(path, _Args(**kw))
        except SystemExit as e:
            err = e
        with open(path, encoding="utf-8") as f:
            return buf.getvalue(), f.read(), err


# ---- report: založí ## Nahlášené za Meta (před Sekci A), s kotvou ----
out, after, err = run(CZ.cmd_report, GROWN, text="Login vrací 500")
ok("report projde", err is None and "OK (report" in out)
ok("report ohlásí založení", "zakládám" in out)
ok("kotva + sekce", "<!-- @cz:nahlasene -->\n## Nahlášené" in after)
ok("hlášení zapsáno", "- Login vrací 500" in after)
ok("Nahlášené před Sekcí A", after.index("## Nahlášené") < after.index("## Sekce A"))
ok("výsledek validní", R.lint(after) == [])

# ---- resolve: založí ## Vyřešeno (za Nahlášené, když existuje) ----
out, mid, _ = run(CZ.cmd_report, GROWN, text="x")
out, after, err = run(CZ.cmd_resolve, mid, text="x", version="0.7.0", note=None)
ok("resolve projde", err is None)
ok("Vyřešeno za Nahlášené", after.index("## Nahlášené") < after.index("## Vyřešeno")
   < after.index("## Sekce A"))
ok("kotva vyreseno", "<!-- @cz:vyreseno -->" in after)

# ---- diary: založí ## Deník na ÚPLNÝ konec (pravidlo poslední sekce drží) ----
out, after, err = run(CZ.cmd_diary, GROWN, text="poznámka", as_="Člověk Test")
ok("diary projde", err is None)
ok("Deník na konci", after.rstrip().endswith("Člověk Test: poznámka"))
ok("Deník poslední sekce", R.lint(after) == [])
ok("kotva denik", "<!-- @cz:denik -->" in after)

# ---- existující sekce se nezakládá znovu ----
out, after, err = run(CZ.cmd_diary, after.replace("- round: 9", "- round: 9"),
                      text="druhá", as_="Člověk Test")  # after už Deník má
ok("podruhé se nezakládá", "zakládám" not in out)
ok("append-only deník", after.count("<!-- @cz:denik -->") == 1)

# ---- ensure_section nezná cizí sekce ----
_, _, err = run(CZ.cmd_add, GROWN, name="x", section="Neexistuje", why=None, dep=None, force=False)
ok("cizí sekce pořád chybová", err is not None)


if fails:
    print("✘ test_sections:")
    for f in fails:
        print(f"   - {f}")
    sys.exit(1)
print("✔ test_sections: OK")
