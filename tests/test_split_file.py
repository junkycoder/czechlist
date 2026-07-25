#!/usr/bin/env python3
"""
Test `cz split --file` + hygienických varování z provozu mBlue
(W-ARTIFACT-MISSING, W-COLLAPSE-NO-COMMIT, W-LOG-DUAL).

Pointa (CZECHLIST_FEEDBACK.md body 1–5): rozpad nadúkolu má jít do samostatného
souboru (mapa vs. kroky) s tečkovanými ID z VLASTNÍ řady rodiče — globální
next-id zůstává volný pro vlastníka checklistu. A nástroj má hlídat proof mimo
git, ztrátové sbalování a dvojkolejný log — dřív to držela jen lidská kázeň.

Spuštění:  python3 tests/test_split_file.py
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
- round: 5
- next-id: T-030
- lock: none

## Modul A
> **Popis:** testovací sekce.

- [ ] `T-024` **Zrušit dělení firem** klient/zaměstnavatel + přeskládat menu
  - why: velký nadúkol
  - depends-on: —
  - proof:
"""


class _Args:
    def __init__(self, **kw):
        self.__dict__.update(kw)


def run_split(doc, **kw):
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "CHECKLIST.md")
        with open(path, "w", encoding="utf-8") as f:
            f.write(doc)
        buf, err = io.StringIO(), None
        try:
            with contextlib.redirect_stdout(buf):
                CZ.cmd_split(path, _Args(**kw))
        except SystemExit as e:
            err = e
        with open(path, encoding="utf-8") as f:
            after = f.read()
        czdir = os.path.join(tmp, "czechlist")
        subs = {n: open(os.path.join(czdir, n), encoding="utf-8").read()
                for n in (sorted(os.listdir(czdir)) if os.path.isdir(czdir) else [])}
        return buf.getvalue(), after, subs, err


# ---- split --file: založí subchecklist, rodič → [>↑], next-id nedotčen ----
out, after, subs, err = run_split(DOC, id="T-024", into="migrace;filtry;menu", into_file=True)
ok("split --file projde", err is None and "OK (split T-024" in out)
ok("rodič je [>↑]", "- [>↑] `T-024`" in after)
ok("globální next-id NEDOTČEN", "- next-id: T-030" in after)
ok("soubor se slugem", len(subs) == 1
   and list(subs)[0].startswith("T-024-zrusit-deleni-firem-klient"))
sub = list(subs.values())[0]
ok("tečkovaná ID dětí", "`T-024.1` migrace" in sub and "`T-024.3` menu" in sub)
ok("vlastní řada v Meta", "- parent: T-024" in sub and "- next-id: T-024.4" in sub)
ok("sub je validní", R.lint(sub) == [])
ok("celek je validní vč. resoluce", R.lint(after) == [])

# ---- podruhé na týž rodič: odmítne (soubor už existuje) ----
_, mid, subs, _ = run_split(DOC, id="T-024", into="a;b", into_file=True)
with tempfile.TemporaryDirectory() as tmp:
    path = os.path.join(tmp, "CHECKLIST.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write(mid)
    os.mkdir(os.path.join(tmp, "czechlist"))
    for n, body in subs.items():
        with open(os.path.join(tmp, "czechlist", n), "w", encoding="utf-8") as f:
            f.write(body)
    err2 = None
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            CZ.cmd_split(path, _Args(id="T-024", into="x;y", into_file=True))
    except SystemExit as e:
        err2 = e
ok("druhý split --file odmítnut", err2 is not None)

# ---- inline split beze změny chování ----
out, after, subs, err = run_split(DOC, id="T-024", into="a;b", into_file=False)
ok("inline split žije", err is None and "- [>] `T-024`" in after and "`T-030` a" in after)
ok("inline bere globální ID", "- next-id: T-032" in after)

# ---- W-ARTIFACT-MISSING ----
ART = DOC.replace("  - proof:", "  - proof: analýza schématu\n  - artifact: tmp/atelon-schema.md")
with tempfile.TemporaryDirectory() as tmp:
    p = os.path.join(tmp, "CHECKLIST.md")
    with open(p, "w", encoding="utf-8") as f:
        f.write(ART)
    ok("W-ARTIFACT-MISSING chybí soubor",
       any("W-ARTIFACT-MISSING: T-024" in w for w in R.lint_warnings(ART, p)))
    os.makedirs(os.path.join(tmp, "tmp"))
    with open(os.path.join(tmp, "tmp", "atelon-schema.md"), "w") as f:
        f.write("x")
    ok("artefakt existuje → bez varování",
       not any("W-ARTIFACT" in w for w in R.lint_warnings(ART, p)))

# ---- W-COLLAPSE-NO-COMMIT ----
COLL = DOC + """
<details><summary>hotové</summary>

- [x] `T-020` s commitem · `abc1234`
- [x] `T-021` jen analýza
  - proof: měření v R40
</details>
"""
warns = R.lint_warnings(COLL)
ok("W-COLLAPSE-NO-COMMIT na T-021", any("W-COLLAPSE-NO-COMMIT: T-021" in w for w in warns))
ok("commit-proof T-020 bez varování", not any("T-020" in w for w in warns))

# ---- W-LOG-DUAL ----
DUAL = DOC + "\n## Log\n- R5 · agent · t · beze změny\n"
with tempfile.TemporaryDirectory() as tmp:
    p = os.path.join(tmp, "CHECKLIST.md")
    with open(p, "w", encoding="utf-8") as f:
        f.write(DUAL)
    ok("jen ## Log → bez varování",
       not any("W-LOG-DUAL" in w for w in R.lint_warnings(DUAL, p)))
    with open(os.path.join(tmp, "CHECKLIST_LOG.md"), "w") as f:
        f.write("stará kopie")
    ok("## Log + CHECKLIST_LOG.md → W-LOG-DUAL",
       any("W-LOG-DUAL" in w for w in R.lint_warnings(DUAL, p)))


if fails:
    print("✘ test_split_file:")
    for f in fails:
        print(f"   - {f}")
    sys.exit(1)
print("✔ test_split_file: OK")
