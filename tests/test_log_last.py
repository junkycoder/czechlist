#!/usr/bin/env python3
"""
Test `cz log` (--tail / append) a `cz last` + hygienických varování (W-FILE-SIZE,
W-LOG-LINE).

Pointa: agent nemá kvůli poslednímu kolu číst megabajtový soubor (`log --tail`),
nemá anchorovat edit na dvojznačný řetězec „## Log" v próze (`log "<řádek>"`),
a audit předchůdce dostane jedním příkazem (`last`). Hygienu souboru hlídá
lint_warnings průběžně, ne až po havárii.

Spuštění:  python3 tests/test_log_last.py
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


DOC = """<!-- lcl:v1 -->
# Projekt s Logem

## Meta
- lang: cs
- round: 3
- next-id: T-004
- lock: none

## Modul A
> **Popis:** …i próza smí říkat ## Log a nesmí to vadit.

- [x] `T-001` První hotová
  - proof: pytest → ok
- [x] `T-002` Druhá hotová
  - proof: `abc1234`
- [ ] `T-003` Otevřená
  - depends-on: —

## Log
- R1 · agent-a · 2026-07-20 · done T-001
- sync · 2026-07-21 · mimo kolo · doplněno zadání
- R2 · agent-b · 2026-07-22 · done T-002
"""


class _Args:
    def __init__(self, line=None, tail=None):
        self.line, self.tail = line, tail


def run(cmd, text, **kw):
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "CHECKLIST.md")
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            cmd(path, _Args(**kw))
        with open(path, encoding="utf-8") as f:
            return buf.getvalue(), f.read()


# ---- log --tail: čte in-file ## Log, bere i ne-R řádky, řeže od konce ----
out, _ = run(CZ.cmd_log, DOC, tail=2)
ok("tail počty", "posledních 2 z 3" in out)
ok("tail od konce", "done T-002" in out and "done T-001" not in out)
ok("tail bere sync řádky", "sync · 2026-07-21" in run(CZ.cmd_log, DOC, tail=3)[0])

# ---- log append: strukturní operace, řádek skončí na konci ## Log ----
out, after = run(CZ.cmd_log, DOC, line="R3 · agent-c · 2026-07-23 · done T-003")
ok("append OK", "cz: OK (log append)" in out)
ok("append na konec", after.rstrip().endswith("- R3 · agent-c · 2026-07-23 · done T-003"))
ok("append doplní odrážku", "\n- R3 · agent-c" in after)

# ---- log bez ## Log: čtení spadne na sidecar, append řekne proč ne ----
# (schválně NE split("## Log") — ten by utnul na zmínce v próze; přesně ta
#  dvojznačnost, kvůli které log append existuje)
NO_LOG = DOC.split("\n## Log\n")[0] + "\n"
out, _ = run(CZ.cmd_log, NO_LOG)
ok("bez logu hlásí prázdno", "žádné log řádky" in out)

# ---- last: z Logu odzadu — poslední uzavřená je T-002 (ne T-003 z appendu výše) ----
out, _ = run(CZ.cmd_last, DOC)
ok("last najde T-002", "poslední uzavřená: T-002 [x]" in out)
ok("last ukáže proof", "`abc1234`" in out)
ok("last cituje log řádek", "R2 · agent-b" in out)

# ---- last bez Logu: fallback na pořadí souboru ----
out, _ = run(CZ.cmd_last, NO_LOG)
ok("last fallback", "T-002" in out and "bez Logu" in out)

# ---- hygiena: W-FILE-SIZE a W-LOG-LINE ----
ok("malý soubor bez varování", R.lint_warnings(DOC) == [])
fat_line = "- R9 · agent · " + "x" * 1200
ok("W-LOG-LINE", any("W-LOG-LINE" in w
                     for w in R.lint_warnings(DOC + fat_line + "\n")))
big = DOC + "<!-- " + "v" * (260 * 1024) + " -->\n"
ok("W-FILE-SIZE", any("W-FILE-SIZE" in w for w in R.lint_warnings(big)))


if fails:
    print("✘ test_log_last:")
    for f in fails:
        print(f"   - {f}")
    sys.exit(1)
print("✔ test_log_last: OK")
