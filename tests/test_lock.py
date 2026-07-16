#!/usr/bin/env python3
"""
Test zámku kola (runner.take_lock / release_lock / lock_holder / validate).

Pointa: zámek bere TEN, KDO KOLO POUŠTÍ, ne agent — agent nepozná, že je sám,
a než dočte a vybere úkol, soubor by minuty tvrdil `lock: none`. Cizí živý
zámek kolo nepustí (fail cheap, před voláním agenta). Zámek stárne, jinak by
mrtvý agent zabetonoval projekt.

POCTIVĚ: není to mutex — je to „zapiš a ověř". Test tvrdí přesně tolik: dva
souběžní se shodnou na JEDNOM vítězi a poražený couvne.

Spuštění:  python3 tests/test_lock.py
"""
import datetime as dt
import importlib.util, os, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("R", os.path.join(HERE, "..", "runner.py"))
R = importlib.util.module_from_spec(spec); spec.loader.exec_module(R)

fails = []


def eq(label, got, want):
    if got != want:
        fails.append(f"{label}: čekáno {want!r}, dostal {got!r}")


def ok(label, cond):
    if not cond:
        fails.append(label)


def doc(lock="none", state=" ", round_=5):
    return (f"## Meta\n- round: {round_}\n- next-id: T-099\n- lock: {lock}\n\n"
            f"## Sekce A\n- [{state}] `T-050` úkol\n"
            + ("  - proof: hotovo\n" if state == "x" else "")
            + ("  - owner: #031\n  - since: 2026-07-16T10:00:00Z\n" if state == "~" else "")
            + "\n## Deník\n")


def tmp(text):
    fd, p = tempfile.mkstemp(suffix=".md"); os.close(fd)
    R.atomic_write(p, text)
    return p


# ---- čtení zámku ----
eq("none → volno", R.lock_holder(doc()), None)
eq("prázdno → volno", R.lock_holder(doc(lock="")), None)
eq("kolo", R.lock_holder(doc(lock="R11@#031 since: 2026-07-16T10:00:00Z")),
   ("R11", "#031", "2026-07-16T10:00:00Z"))
eq("položka", R.lock_holder(doc(lock="T-050@#031")), ("T-050", "#031", ""))

# §3.7: identita je model+nastavení, tedy MEZERY. Když je regex nepustí, zámek
# se do souboru zapíše, ale nepřečte → `cz lock` hlásí volno, a přitom zamčeno.
eq("identita s mezerami",
   R.lock_holder(doc(lock="R11@Agent #031 Fable 5 since: 2026-07-16T10:00:00Z")),
   ("R11", "Agent #031 Fable 5", "2026-07-16T10:00:00Z"))
eq("identita se závorkou a mezerami",
   R.lock_holder(doc(lock="T-050@Agent #013 Opus 4.8 (effort: high)")),
   ("T-050", "Agent #013 Opus 4.8 (effort: high)", ""))

# ---- stárnutí ----
now = dt.datetime(2026, 7, 16, 12, 0, tzinfo=dt.timezone.utc)
ok("čerstvý nestárne", not R.lock_is_stale(("R11", "#031", "2026-07-16T11:45:00Z"), now))
ok("starý vyprší", R.lock_is_stale(("R11", "#031", "2026-07-16T10:00:00Z"), now))
ok("bez since nestárne", not R.lock_is_stale(("R11", "#031", ""), now))

# ---- braní zámku ----
p = tmp(doc())
got, msg = R.take_lock(p, "R11", "#031")
ok("volno → vezmu", got)
eq("po vzetí drží já", R.lock_holder(R.read(p))[:2], ("R11", "#031"))
ok("vzetí razítkuje since", bool(R.lock_holder(R.read(p))[2]))

# CIZÍ ŽIVÝ ZÁMEK = kolo se nepustí. Tohle je celý smysl.
got2, msg2 = R.take_lock(p, "R11", "#099")
ok("cizí živý zámek → couvám", not got2)
ok("zpráva řekne kdo drží", "#031" in msg2)
eq("cizí pokus zámek NEPŘEPSAL", R.lock_holder(R.read(p))[1], "#031")

# vlastní zámek smím vzít znovu (idempotence — restart kola)
got3, _ = R.take_lock(p, "R11", "#031")
ok("vlastní zámek → projde", got3)

# ---- uvolnění ----
R.release_lock(p, "#099")
eq("cizí uvolnění NEPROJDE", R.lock_holder(R.read(p))[1], "#031")
R.release_lock(p, "#031")
eq("vlastní uvolnění → volno", R.lock_holder(R.read(p)), None)

# ---- vypršelý zámek jde přebrat (jinak mrtvý agent zabetonuje projekt) ----
old = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=R.STALE_LOCK_MINUTES + 5)
       ).isoformat(timespec="seconds").replace("+00:00", "Z")
p2 = tmp(doc(lock=f"R11@#031 since: {old}"))
got4, _ = R.take_lock(p2, "R12", "#099")
ok("vypršelý zámek přeberu", got4)
eq("po přebrání drží nový", R.lock_holder(R.read(p2))[:2], ("R12", "#099"))

# ---- Meta bez pole lock: doplní se, ne spadne ----
p3 = tmp("## Meta\n- round: 5\n- next-id: T-099\n\n## Sekce A\n- [ ] `T-050` x\n\n## Deník\n")
got5, _ = R.take_lock(p3, "R6", "#031")
ok("Meta bez lock: → doplním", got5 and R.lock_holder(R.read(p3))[1] == "#031")

# ---- validace: zámek nesmí po kole viset ----
before = doc(lock="R11@#031 since: 2026-07-16T10:00:00Z", round_=5)
after_ok = doc(lock="none", state="x", round_=6)
eq("uklizený zámek projde", R.validate(before, after_ok), [])

after_round = doc(lock="R11@#031 since: 2026-07-16T10:00:00Z", state="x", round_=6)
ok("visící zámek kola → chyba",
   any("zůstal na kole" in e for e in R.validate(before, after_round)))

after_done = doc(lock="T-050@#031", state="x", round_=6)
ok("zámek na hotové položce → chyba (RUNNER.md to slibuje)",
   any("už není [~]" in e for e in R.validate(before, after_done)))

after_wip = doc(lock="T-050@#031", state="~", round_=6)
eq("zámek na [~] projde (pracuje se)", R.validate(before, after_wip), [])

# ---- lint: rozlišuje lež od běžícího kola ----
ok("lint: zámek na hotové = lež",
   any("už není [~]" in e for e in R.lint(doc(lock="T-050@#031", state="x"))))
eq("lint: běžící kolo NENÍ chyba", R.lint(doc(lock="R11@#031", state=" ")), [])
ok("lint: zámek na neexistující ID",
   any("neexistující" in e for e in R.lint(doc(lock="T-777@#031"))))

for f in (p, p2, p3):
    os.path.exists(f) and os.remove(f)

if fails:
    print(f"✘ test_lock: {len(fails)} selhání:")
    for f in fails:
        print(f"   - {f}")
    sys.exit(1)
print("✔ test_lock: OK (braní, cizí zámek couvá, stárnutí, uvolnění, validace, lint)")
