#!/usr/bin/env python3
"""
Test `cz check --since <ref>` — validace KOLA pro ruční spawn.

Pointa: `validate()` (round +1, neměnná ID, append-only deník, nevisící zámek)
uměl runner jen uvnitř `loop()`. Kdo pouští kola ručním spawnem agenta — což je
reálný režim, ne okrajový — skrz `loop()` nejde, takže mu byla celá tahle síť
nedostupná. V czechlist-app to reálně prošlo: R14 udělalo práci, ale nezvýšilo
`round`; deník tvrdil R14, Meta 13, a nechytil to nikdo.

Předchozí stav bereme z gitu, kde stejně je — žádný nový zdroj pravdy.

Spuštění:  python3 tests/test_round_check.py
"""
import os, subprocess, sys, tempfile, shutil

HERE = os.path.dirname(os.path.abspath(__file__))
CZ = os.path.join(HERE, "..", "cz")

fails = []


def ok(label, cond):
    if not cond:
        fails.append(label)


def doc(round_=5, lock="none", extra_item="", diary="Agent #001: R5 hotovo."):
    return (f"## Meta\n- round: {round_}\n- next-id: T-099\n- lock: {lock}\n\n"
            f"## Sekce A\n- [ ] `T-050` úkol\n{extra_item}\n"
            f"## Deník\n{diary}\n")


def git(d, *args):
    return subprocess.run(["git", "-C", d] + list(args), capture_output=True, text=True)


def run_cz(d, *args):
    return subprocess.run([sys.executable, CZ, "-f", os.path.join(d, "CHECKLIST.md")] + list(args),
                          capture_output=True, text=True)


d = tempfile.mkdtemp()
try:
    git(d, "init", "-q")
    subprocess.run(["git", "-C", d, "config", "user.email", "t@t"], capture_output=True)
    subprocess.run(["git", "-C", d, "config", "user.name", "T"], capture_output=True)
    p = os.path.join(d, "CHECKLIST.md")

    # commit = stav PŘED kolem
    open(p, "w").write(doc(round_=5))
    git(d, "add", "CHECKLIST.md")
    git(d, "commit", "-qm", "před kolem")

    # ---- poctivé kolo: round +1 ----
    open(p, "w").write(doc(round_=6, diary="Agent #001: R5 hotovo.\nAgent #002: R6 hotovo."))
    r = run_cz(d, "check", "--since", "HEAD")
    ok("poctivé kolo projde", r.returncode == 0)
    ok("zpráva zmíní, že šlo o kolo", "kolo" in r.stdout)

    # ---- PŘESNĚ CHYBA Z R14: práce hotová, round nezvýšen ----
    open(p, "w").write(doc(round_=5, diary="Agent #001: R5 hotovo.\nAgent #002: R6 hotovo."))
    r = run_cz(d, "check", "--since", "HEAD")
    ok("R14 chyba: nezvýšený round NEPROJDE", r.returncode == 1)
    ok("R14 chyba: řekne co je špatně", "round se nezvýšil" in r.stdout)

    # ---- bez --since to projde: statický lint o kole nic neví (proto ta díra) ----
    r = run_cz(d, "check")
    ok("bez --since nezvýšený round PROJDE (lint kolo neřeší)", r.returncode == 0)

    # ---- zmizelé ID ----
    open(p, "w").write("## Meta\n- round: 6\n- next-id: T-099\n- lock: none\n\n"
                       "## Sekce A\n- [ ] `T-777` jiná\n\n## Deník\nAgent #001: R5 hotovo.\n")
    r = run_cz(d, "check", "--since", "HEAD")
    ok("zmizelé ID neprojde", r.returncode == 1 and "zmizela ID" in r.stdout)

    # ---- přepsaný deník (append-only) ----
    open(p, "w").write(doc(round_=6, diary="Agent #002: přepsal jsem předchůdce."))
    r = run_cz(d, "check", "--since", "HEAD")
    ok("přepsaný deník neprojde", r.returncode == 1 and "append-only" in r.stdout)

    # ---- visící zámek po kole ----
    open(p, "w").write(doc(round_=6, lock="R6@Agent #002 Opus 4.8 (effort: high)",
                           diary="Agent #001: R5 hotovo.\nAgent #002: R6 hotovo."))
    r = run_cz(d, "check", "--since", "HEAD")
    ok("visící zámek kola neprojde", r.returncode == 1 and "zůstal na kole" in r.stdout)

    # ---- špatný ref = srozumitelná chyba, ne traceback ----
    open(p, "w").write(doc(round_=6, diary="Agent #001: R5 hotovo.\nAgent #002: R6 hotovo."))
    r = run_cz(d, "check", "--since", "neexistuje-takova-vetev")
    ok("neznámý ref → čitelná chyba", r.returncode != 0 and "Traceback" not in r.stderr)

finally:
    shutil.rmtree(d, ignore_errors=True)

if fails:
    print(f"✘ test_round_check: {len(fails)} selhání:")
    for f in fails:
        print(f"   - {f}")
    sys.exit(1)
print("✔ test_round_check: OK (chytá chybu z R14, zmizelé ID, přepsaný deník, visící zámek)")
