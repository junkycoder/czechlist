#!/usr/bin/env python3
"""
Test `cz update` — aktualizace NÁSTROJE czechlist z upstreamu.

Pointa: update umí porovnat semver, vybrat jen soubory, které v repu opravdu leží,
stažené Python soubory před zápisem zkompiluje (nerozbije nástroj) a zachová práva
(spustitelnost cz). Síť je zmockovaná — test nesahá na GitHub.

Spuštění:  python3 tests/test_update.py
"""
import importlib.util, os, stat, sys, tempfile, types
from importlib.machinery import SourceFileLoader

HERE = os.path.dirname(os.path.abspath(__file__))
# cz je bezpřípony skript → loader musíme určit ručně (spec_from_file_location by ho nepoznal)
loader = SourceFileLoader("cz", os.path.join(HERE, "..", "cz"))
spec = importlib.util.spec_from_loader("cz", loader)
CZ = importlib.util.module_from_spec(spec); loader.exec_module(CZ)

fails = []


def eq(label, got, want):
    if got != want:
        fails.append(f"{label}: čekáno {want!r}, dostal {got!r}")


def ok(label, cond):
    if not cond:
        fails.append(label)


# ---- semver parsing + porovnání ----
eq("semver v-prefix", CZ._semver("v0.2.0"), (0, 2, 0))
eq("semver bez v", CZ._semver("1.10.3"), (1, 10, 3))
eq("semver junk", CZ._semver("nope"), None)
ok("semver 0.2.0 < 0.10.0", CZ._semver("0.2.0") < CZ._semver("0.10.0"))

# ---- _latest_tag vybere nejvyšší semver, ne poslední v seznamu ----
CZ._http_get = lambda url, accept=None: b'[{"name":"v0.1.0"},{"name":"v0.2.0"},{"name":"nope"}]'
eq("latest tag", CZ._latest_tag("x/y"), ("v0.2.0", (0, 2, 0)))


# ---- end-to-end zápis do dočasného „repa" (síť zmockovaná) ----
def run_update(tmp, local_ver, remote_files, ref=None, force=False, check=False):
    """Sestav fake nástroj v tmp, zmockuj síť, zavolej cmd_update, vrať výstup."""
    # fake runner.__version__ (lokální verze nástroje)
    CZ.R = types.SimpleNamespace(
        __version__=local_ver,
        read=lambda p: open(p, encoding="utf-8").read(),
        atomic_write=lambda p, t: open(p, "w", encoding="utf-8").write(t))
    # nasměruj here=tmp
    CZ.__file__ = os.path.join(tmp, "cz")
    # síť: tags API vrátí v0.2.0, raw vrátí obsah z remote_files
    def fake_get(url, accept=None):
        if "api.github.com" in url:
            return b'[{"name":"v0.2.0"}]'
        fn = url.rsplit("/", 1)[1]
        return remote_files[fn].encode("utf-8")
    CZ._http_get = fake_get
    out = []
    _print = CZ.print if hasattr(CZ, "print") else print
    CZ.print = lambda *a, **k: out.append(" ".join(str(x) for x in a))
    a = types.SimpleNamespace(repo=None, ref=ref, force=force, check=check)
    try:
        CZ.cmd_update(None, a)
    finally:
        CZ.print = _print
    return "\n".join(out)


with tempfile.TemporaryDirectory() as tmp:
    # lokální nástroj: staré cz (spustitelné) + runner.py; volitelné soubory chybí
    for fn, body in (("cz", "#!old cz\n"), ("runner.py", "__version__='0.1.0'\n")):
        p = os.path.join(tmp, fn)
        open(p, "w").write(body)
    os.chmod(os.path.join(tmp, "cz"), 0o755)
    remote = {"cz": "#!new cz\nprint(1)\n", "runner.py": "__version__='0.2.0'\n"}

    # 1) starší lokální verze → stáhne a přepíše core, volitelné soubory ignoruje
    out = run_update(tmp, "0.1.0", remote)
    eq("cz přepsáno", open(os.path.join(tmp, "cz")).read(), remote["cz"])
    eq("runner přepsáno", open(os.path.join(tmp, "runner.py")).read(), remote["runner.py"])
    ok("hlásí aktualizaci", "aktualizováno na v0.2.0" in out)
    ok("neřeší chybějící volitelné", not os.path.exists(os.path.join(tmp, "CHECKLIST.template.md")))
    # spustitelnost cz zachována
    ok("cz zůstal spustitelný", os.stat(os.path.join(tmp, "cz")).st_mode & stat.S_IXUSR)

    # 2) aktuální verze bez --force → nic nepřepíše
    open(os.path.join(tmp, "cz"), "w").write("#!keep\n")
    out = run_update(tmp, "0.2.0", remote)
    ok("už nejnovější → skip", "už máš nejnovější" in out)
    eq("cz nezměněno", open(os.path.join(tmp, "cz")).read(), "#!keep\n")

    # 3) --check nic nezapíše, i když je starší
    open(os.path.join(tmp, "cz"), "w").write("#!keep2\n")
    out = run_update(tmp, "0.1.0", remote, check=True)
    ok("--check nezapisuje", "nezapsal" in out)
    eq("cz po --check beze změny", open(os.path.join(tmp, "cz")).read(), "#!keep2\n")

    # 4) rozbitý Python z upstreamu → NIC se nepřepíše (die → SystemExit)
    open(os.path.join(tmp, "cz"), "w").write("#!keep3\n")
    broken = {"cz": "def (:\n", "runner.py": "__version__='0.2.0'\n"}
    try:
        run_update(tmp, "0.1.0", broken)
        fails.append("rozbitý Python: čekal jsem SystemExit")
    except SystemExit:
        pass
    eq("cz po rozbitém fetchi beze změny", open(os.path.join(tmp, "cz")).read(), "#!keep3\n")


if fails:
    print("FAIL:")
    for f in fails:
        print("  -", f)
    sys.exit(1)
print("OK — cz update: semver, výběr souborů, sanity-check, práva, skip/force/check.")
