#!/usr/bin/env python3
"""
Test `provider.py` + `cz issue` — napojení na gitea/github přes API.

Pointa: parsování remote (scp/https/ssh), klasifikace providera, správné base URL
a auth hlavička (GitHub `Bearer` vs Gitea `token`), tvary requestů (open/comment/
close/update), odkazy (`#N`, `Closes #N`, permalink), multipart pro přílohy,
poctivé rozlišení „co API umí" (GitHub issue-upload NE), a kontrakt STYLU
`compose()` (emoji, délka, patolízalství, návod, důkaz). Síť je zmockovaná —
test NESAHÁ na žádný server.

Spuštění:  python3 tests/test_provider.py
"""
import importlib.util, json, os, sys, tempfile, types
from importlib.machinery import SourceFileLoader

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")

spec = importlib.util.spec_from_file_location("provider", os.path.join(ROOT, "provider.py"))
P = importlib.util.module_from_spec(spec); spec.loader.exec_module(P)

# cz je bezpřípony skript → loader ručně (jako v test_update.py)
loader = SourceFileLoader("cz", os.path.join(ROOT, "cz"))
CZ = importlib.util.module_from_spec(importlib.util.spec_from_loader("cz", loader))
loader.exec_module(CZ)

fails = []
def eq(label, got, want):
    if got != want:
        fails.append(f"{label}: čekáno {want!r}, dostal {got!r}")
def ok(label, cond):
    if not cond:
        fails.append(label)
def has(label, hay, needle):
    if needle not in hay:
        fails.append(f"{label}: nenašel {needle!r} v {hay!r}")

# čisté prostředí (žádné zděděné přepínače)
for k in ("CZ_PROVIDER", "GITEA_URL", "GITHUB_HOST", "GITHUB_TOKEN", "GH_TOKEN", "GITEA_TOKEN"):
    os.environ.pop(k, None)


# ---- parse_remote_url: scp / https / ssh(+port), s .git i bez ----
eq("scp", P.parse_remote_url("git@github.com:junkycoder/czechlist.git"),
   ("github.com", "junkycoder", "czechlist"))
eq("https", P.parse_remote_url("https://gitea.example.com/acme/widget"),
   ("gitea.example.com", "acme", "widget"))
eq("ssh+port", P.parse_remote_url("ssh://git@git.foo.cz:2222/team/proj.git"),
   ("git.foo.cz", "team", "proj"))
eq("junk", P.parse_remote_url("není to url"), None)


# ---- classify: github.com → github; jinak default gitea; přepínače prostředí ----
eq("classify github.com", P.classify("github.com"), "github")
eq("classify self-hosted → gitea", P.classify("git.firma.cz"), "gitea")
os.environ["CZ_PROVIDER"] = "github"
eq("CZ_PROVIDER přebíjí", P.classify("git.firma.cz"), "github")
os.environ.pop("CZ_PROVIDER")
os.environ["GITHUB_HOST"] = "ghe.firma.cz"
eq("GITHUB_HOST → github (GHES)", P.classify("ghe.firma.cz"), "github")
os.environ.pop("GITHUB_HOST")


# ---- Remote: base URL github.com / GHES / gitea ----
eq("api github.com", P.Remote("github", "github.com", "o", "r").api_base, "https://api.github.com")
eq("api GHES", P.Remote("github", "ghe.x.cz", "o", "r").api_base, "https://ghe.x.cz/api/v3")
eq("api gitea", P.Remote("gitea", "git.x.cz", "o", "r").api_base, "https://git.x.cz/api/v1")
eq("web base", P.Remote("gitea", "git.x.cz", "o", "r").web_base, "https://git.x.cz")


# ---- token_for: podle providera z prostředí ----
os.environ["GITHUB_TOKEN"] = "ghp_1"; os.environ["GITEA_TOKEN"] = "gt_1"
eq("token github", P.token_for("github"), "ghp_1")
eq("token gitea", P.token_for("gitea"), "gt_1")
os.environ.pop("GITHUB_TOKEN"); os.environ.pop("GITEA_TOKEN")
eq("token chybí", P.token_for("github"), None)


# ---- odkazy (bez sítě) ----
gh = P.Provider(P.Remote("github", "github.com", "junkycoder", "czechlist"), token="x")
gt = P.Provider(P.Remote("gitea", "git.x.cz", "acme", "widget"), token="y")
eq("ref same", gh.ref(7), "#7")
eq("ref cross", gh.ref(7, "a/b"), "a/b#7")
eq("closes", gh.closes(14), "Closes #14")
eq("permalink github rozsah", gh.permalink("runner.py", 82, 99, commit="abc"),
   "https://github.com/junkycoder/czechlist/blob/abc/runner.py#L82-L99")
eq("permalink gitea 1 řádek", gt.permalink("cz", 48, commit="dead"),
   "https://git.x.cz/acme/widget/src/commit/dead/cz#L48")
eq("commit_url", gh.commit_url("abc"), "https://github.com/junkycoder/czechlist/commit/abc")


# ---- auth hlavička + tvary requestů (mock http_send) ----
def record():
    calls = []
    def fake(method, url, headers=None, data=None, timeout=30):
        calls.append({"method": method, "url": url, "headers": headers or {},
                      "data": data})            # raw bajty (multipart může být binární)
        return 201, {}, json.dumps({"number": 42, "html_url": url, "login": "junkycoder"}).encode()
    return calls, fake

def jbody(c):
    return json.loads(c["data"].decode("utf-8"))

calls, P.http_send = record()
gh.open_issue("Titulek", "tělo", labels=["bug"])
gh.comment(42, "🐛 drží")
gh.close_issue(42, reason="not_planned")
gh.update_issue(42, title="Nový")
eq("open method+url", (calls[0]["method"], calls[0]["url"]),
   ("POST", "https://api.github.com/repos/junkycoder/czechlist/issues"))
eq("github auth Bearer", calls[0]["headers"].get("Authorization"), "Bearer x")
eq("open body", jbody(calls[0]), {"title": "Titulek", "body": "tělo", "labels": ["bug"]})
eq("comment url", calls[1]["url"], "https://api.github.com/repos/junkycoder/czechlist/issues/42/comments")
eq("comment body", jbody(calls[1]), {"body": "🐛 drží"})
eq("close body", jbody(calls[2]), {"state": "closed", "state_reason": "not_planned"})
eq("close method", calls[2]["method"], "PATCH")
eq("update body", jbody(calls[3]), {"title": "Nový"})

# gitea auth scheme = token
calls, P.http_send = record()
gt.comment(3, "ahoj")
eq("gitea auth token", calls[0]["headers"].get("Authorization"), "token y")
eq("gitea url", calls[0]["url"], "https://git.x.cz/api/v1/repos/acme/widget/issues/3/comments")


# ---- chybová cesta: 4xx → ProviderError se statusem a zprávou ----
def fail_send(method, url, headers=None, data=None, timeout=30):
    return 404, {}, json.dumps({"message": "Not Found"}).encode()
P.http_send = fail_send
try:
    gh.comment(9, "x"); fails.append("čekal jsem ProviderError na 404")
except P.ProviderError as e:
    eq("status 404", e.status, 404); has("zpráva", str(e), "Not Found")

# me() bez tokenu → jasná chyba (a nesahá na síť)
try:
    P.Provider(P.Remote("github", "github.com", "o", "r")).me()
    fails.append("me() bez tokenu měl padnout")
except P.ProviderError as e:
    has("me bez tokenu", str(e), "token")


# ---- multipart_encode: hlavičky, boundary, obsah ----
body, bnd = P.multipart_encode(files=[("attachment", "a.png", b"PNGDATA", "image/png")],
                               boundary="BND")
txt = body.decode("latin1")
has("multipart filename", txt, 'name="attachment"; filename="a.png"')
has("multipart ctype", txt, "Content-Type: image/png")
has("multipart data", txt, "PNGDATA")
ok("multipart uzavření", txt.endswith("--BND--\r\n"))
b2, bnd2 = P.multipart_encode(files=[("attachment", "a.png", b"X", "image/png")])
ok("boundary deterministický", bnd2.startswith("----czechlist"))


# ---- přílohy: gitea upload OK; github issue-upload poctivě NE ----
calls, P.http_send = record()
with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tf:
    tf.write(b"\x89PNG..."); img = tf.name
gt.upload_issue_attachment(5, img, name="shot.png")
has("gitea asset url", calls[0]["url"], "/repos/acme/widget/issues/5/assets")
has("gitea asset name qs", calls[0]["url"], "name=shot.png")
has("gitea multipart ctype", calls[0]["headers"].get("Content-Type", ""), "multipart/form-data; boundary=")
eq("github issue-upload NEumí", P.Provider(
    P.Remote("github", "github.com", "o", "r")).media_capability()["issue_upload"], False)
try:
    P.Provider(P.Remote("github", "github.com", "o", "r"), token="x").upload_issue_attachment(5, img)
    fails.append("github issue upload měl hodit NotSupportedError")
except P.NotSupportedError as e:
    has("nápověda release", str(e), "release")

# github release asset: uploads.github.com host, binární tělo (ne multipart)
calls, P.http_send = record()
gh.upload_release_asset(101, img, name="demo.gif")
has("github upload host", calls[0]["url"], "https://uploads.github.com/repos/junkycoder/czechlist/releases/101/assets")
has("github upload name", calls[0]["url"], "name=demo.gif")
ok("github upload NENÍ multipart", "multipart" not in calls[0]["headers"].get("Content-Type", ""))
os.unlink(img)


# ---- OAuth device flow (GitHub): tvary requestů ----
calls, P.http_send = record()
P.http_send = lambda m, u, headers=None, data=None, timeout=30: (
    200, {}, json.dumps({"device_code": "DC", "user_code": "WXYZ",
                         "verification_uri": "https://github.com/login/device",
                         "interval": 5}).encode())
r = gh.device_start("Iv1_client", scope="repo")
eq("device user_code", r["user_code"], "WXYZ")
try:
    P.Provider(P.Remote("gitea", "g.cz", "o", "r"), token="x").device_start("c")
    fails.append("gitea device_start měl hodit NotSupportedError")
except P.NotSupportedError:
    pass


# ---- compose(): emoji, sestavení, a KAŽDÝ guardrail ----
body, w = P.compose("oprava", "Rate-limit na /login teď drží.",
                    where="Nastavení → Security", refs=["Closes #14"], sign="Agent #007 Opus")
ok("compose emoji oprava", body.startswith("🐛 "))
has("compose where", body, "→ Nastavení → Security")
has("compose refs", body, "Closes #14")
has("compose sign", body, "— Agent #007 Opus")
eq("compose čistý styl bez warnů", w, [])

_, wn = P.compose("navrh", "Přidat backoff.")           # navrh bez --where → chybí návod
ok("W-STYLE-NAVOD", any(c == "W-STYLE-NAVOD" for c, _ in wn))

_, wp = P.compose("odpoved", "Skvělá otázka, díky za skvělý podnět!")
ok("W-STYLE-PATOLIZACE", any(c == "W-STYLE-PATOLIZACE" for c, _ in wp))

_, wd = P.compose("stav", "Hotovo, funguje to.")        # stav bez důkazu
ok("W-STYLE-DUKAZ", any(c == "W-STYLE-DUKAZ" for c, _ in wd))
_, wd2 = P.compose("stav", "Hotovo, `pytest -k rl` → 3 passed.")  # stav S důkazem → bez warnu
ok("stav s důkazem bez W-DUKAZ", not any(c == "W-STYLE-DUKAZ" for c, _ in wd2))

long = "První věta. Druhá věta. Třetí věta. Čtvrtá věta. Pátá věta."
_, wl = P.compose("odpoved", long)
ok("W-STYLE-DELKA", any(c == "W-STYLE-DELKA" for c, _ in wl))

# gif → ![ukázka], jinak ![screenshot]
bmed, _ = P.compose("oprava", "Takhle to teď vypadá.", media=["https://x/y.gif"], refs=["#1"])
has("media gif label", bmed, "![ukázka](https://x/y.gif)")


# ---- cz issue: náhled NEODESÍLÁ (a bez tokenu funguje) ----
def run_cz_issue(ns_over, remote):
    """Zavolej CZ.cmd_issue s namespace; remote/env zmockuj, zachyť stdout."""
    CZ._PROVIDER_MOD = P                       # cz ať bere náš (mocknutelný) provider
    P.detect_remote = lambda cwd=None, url=None: remote
    P.load_env = lambda path=".env.local": {}
    out = []
    _p = CZ.print if hasattr(CZ, "print") else None
    CZ.print = lambda *a, **k: out.append(" ".join(str(x) for x in a))
    ns = types.SimpleNamespace(remote=None, env=None, yes=False)
    ns.__dict__.update(ns_over)
    try:
        CZ.cmd_issue(None, ns)
    finally:
        if _p is None: del CZ.print
        else: CZ.print = _p
    return "\n".join(out)

remote_gh = P.Remote("github", "github.com", "junkycoder", "czechlist")

# náhled komentáře: neodešle, ukáže tělo + hint
calls, P.http_send = record()
out = run_cz_issue(dict(iaction="comment", number=42, text="Drží to.", kind="oprava",
                        where="Nastavení → Security", closes=42, ref=None, media=None,
                        sign=None, close=False, reason="completed"), remote_gh)
has("náhled hlásí neodesláno", out, "NEODESLÁNO")
has("náhled tělo emoji", out, "🐛 Drží to.")
eq("náhled NEsahá na síť", len(calls), 0)

# --yes odešle: zavolá http_send jednou (POST comment)
calls, P.http_send = record()
os.environ["GITHUB_TOKEN"] = "ghp_test"        # --yes větev vyžaduje token
out = run_cz_issue(dict(iaction="comment", number=42, text="Drží to `pytest`.", kind="oprava",
                        where=None, closes=None, ref=None, media=None, sign=None,
                        close=False, reason="completed", yes=True), remote_gh)
os.environ.pop("GITHUB_TOKEN")
eq("--yes odeslal 1 request", len(calls), 1)
eq("--yes POST comment", (calls[0]["method"], "/issues/42/comments" in calls[0]["url"]), ("POST", True))
has("--yes hlásí úspěch", out, "✔ komentář")


if fails:
    print("FAIL:")
    for f in fails:
        print("  -", f)
    sys.exit(1)
print("OK — provider: remote-parse, classify, base/auth, request-tvary, odkazy, "
      "multipart, přílohy (gitea ✓ / github issue ✗), device flow, compose guardraily, cz issue náhled/odeslání.")
