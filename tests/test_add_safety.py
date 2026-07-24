#!/usr/bin/env python3
"""
Test bezpečnosti `cz add` vůči běžícímu kolu.

Pointa: živý zámek kola = add odmítne (jen --force přebije; vypršelý zámek
neblokuje), a rezervace ID jede „zapiš a ověř" smyčkou — když se soubor změní
pod rukama, add si přečte nový stav a zkusí to celé znovu, místo tichého
zdvojení ID nebo ztraceného zápisu.

Spuštění:  python3 tests/test_add_safety.py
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
# Projekt

## Meta
- lang: cs
- round: 3
- next-id: T-010
- lock: {lock}

## Modul A
> **Popis:** testovací sekce.

- [ ] `T-009` Stávající
  - depends-on: —
"""


class _Args:
    def __init__(self, name="Nová věc", section="Modul A", why=None, dep=None, force=False):
        self.name, self.section, self.why, self.dep, self.force = name, section, why, dep, force


def run_add(lock="none", force=False, sabotage=None):
    """Vrátí (stdout, obsah souboru, SystemExit|None). `sabotage(path)` se zavolá
    uprostřed prvního pokusu (z monkeypatchnutého lint) — simuluje souběžný zápis."""
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "CHECKLIST.md")
        with open(path, "w", encoding="utf-8") as f:
            f.write(DOC.format(lock=lock))
        orig_lint, calls = R.lint, {"n": 0}

        def lint_hook(text, p=None):
            calls["n"] += 1
            if sabotage and calls["n"] == 1:
                sabotage(path)
            return orig_lint(text, p)

        R.lint = lint_hook
        buf, err = io.StringIO(), None
        try:
            with contextlib.redirect_stdout(buf):
                CZ.cmd_add(path, _Args(force=force))
        except SystemExit as e:
            err = e
        finally:
            R.lint = orig_lint
        with open(path, encoding="utf-8") as f:
            return buf.getvalue(), f.read(), err


# ---- bez zámku: projde, vezme next-id ----
out, after, err = run_add()
ok("bez zámku projde", err is None and "OK (add T-010)" in out)
ok("next-id posunut", "- next-id: T-011" in after)

# ---- živý zámek: odmítne, nic nezapíše ----
out, after, err = run_add(lock="R4@agent-x since: 2999-01-01T00:00:00Z")
ok("živý zámek blokuje", err is not None)
ok("živý zámek: nic nezapsáno", "`T-010`" not in after and "- next-id: T-010" in after)

# ---- živý zámek + --force: projde ----
_, after, err = run_add(lock="R4@agent-x since: 2999-01-01T00:00:00Z", force=True)
ok("--force přebije", err is None and "`T-010`" in after)

# ---- vypršelý zámek: neblokuje ----
_, after, err = run_add(lock="R4@agent-x since: 2020-01-01T00:00:00Z")
ok("vypršelý zámek neblokuje", err is None and "`T-010`" in after)

# ---- souběžný zápis pod rukama: retry, oba zápisy přežijí ----
def concurrent_write(path):
    with open(path, encoding="utf-8") as f:
        text = f.read()
    text = text.replace("- [ ] `T-009` Stávající",
                        "- [x] `T-009` Stávající\n  - proof: souběžné kolo")
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


out, after, err = run_add(sabotage=concurrent_write)
ok("po souběhu projde", err is None and "OK (add T-010)" in out)
ok("cizí zápis přežil", "proof: souběžné kolo" in after)
ok("náš zápis přežil", "`T-010` Nová věc" in after)


if fails:
    print("✘ test_add_safety:")
    for f in fails:
        print(f"   - {f}")
    sys.exit(1)
print("✔ test_add_safety: OK")
