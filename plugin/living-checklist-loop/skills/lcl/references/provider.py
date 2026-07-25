#!/usr/bin/env python3
"""
provider.py — napojení Living Checklist Loop na gitea / github přes jejich API.

Filozofie beze změny oproti zbytku nástroje: **žádné závislosti** (jen stdlib
`urllib`), token z `.env.local` (nikdy do gitu), nic se nepodepisuje heslem.
Agent i člověk (přes `cz issue`) sahají na providera **stejným rozhraním** —
GitHub i Gitea mají skoro identické REST cesty (`/repos/{o}/{r}/issues/...`),
liší se jen base a hlavička (`Bearer` vs `token`).

Co to umí:
  • otevřít / zavřít / znovuotevřít issue,
  • komentovat (vč. emoji),
  • aktualizovat (titulek / tělo / štítky / stav),
  • hlavně ODKAZOVAT — `#N`, `owner/repo#N`, `Closes #N`, permalink na řádek kódu,
  • přílohy (screenshot / gif): Gitea přímým uploadem do issue, GitHub přes
    release asset (obojí oficiálně podporovaná cesta) — **nelžeme o tom, co API
    umí** (GitHub nemá veřejné API pro obrázek přímo v komentáři, viz PROVIDER.md).

Styl komentářů drží `compose()`: krátce (dvě tři věty), česky, s emoji a s
návodem „kam kliknout". Respekt, sebereflexe, upřímnost, profesionální (ne
familiární) sarkasmus. Nelezeme do zadku — a `compose()` na to i upozorní.

Auth: teď **token** (jednoduché, funguje). Výhledově **OAuth device flow**
(`device_start` / `device_poll`) — kód je tu, jen chce registrovanou aplikaci
(client_id); default zůstává token. Viz docs/design/PROVIDER.md.

Testovatelnost: veškerý HTTP jde přes modulovou funkci `http_send`, kterou test
přemockuje (stejný vzor jako `cz update` v `tests/test_update.py`). Import je bez
vedlejších efektů — `.env.local` se načítá až explicitním `load_env()`.
"""
import hashlib, json, mimetypes, os, re, subprocess
import urllib.error, urllib.parse, urllib.request

__version__ = "0.9.0"

# GitHub OAuth „device flow" endpoint hosty (registrace aplikace dodá client_id).
GITHUB_DEVICE_CODE_URL = "https://github.com/login/device/code"
GITHUB_DEVICE_TOKEN_URL = "https://github.com/login/oauth/access_token"


class ProviderError(Exception):
    """Chyba z API (status + zpráva) nebo konfigurace."""
    def __init__(self, msg, status=None):
        super().__init__(msg)
        self.status = status


class NotSupportedError(ProviderError):
    """Operace, kterou dané API poctivě neumí (a víme to) — s nápovědou náhrady."""


# --------------------------------------------------------------------------
# .env.local — jednoduchý loader (nic navíc do os.environ nepřepisuje)
# --------------------------------------------------------------------------
def load_env(path=".env.local"):
    """Načte KEY=VALUE z `.env.local` do os.environ. Existující proměnné
    **nepřepisuje** (prostředí vyhrává nad souborem — standardní dotenv chování).
    Vrátí dict načtených dvojic. Chybějící soubor = prázdno, žádná chyba."""
    out = {}
    if not os.path.exists(path):
        return out
    with open(path, encoding="utf-8") as f:
        for raw in f:
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            if not key:
                continue
            out[key] = val
            os.environ.setdefault(key, val)   # prostředí má přednost
    return out


# --------------------------------------------------------------------------
# Detekce remote (z `git`), rozpoznání providera, base URL, token
# --------------------------------------------------------------------------
def _git(args, cwd=None):
    try:
        r = subprocess.run(["git", *args], cwd=cwd, capture_output=True,
                           text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout.strip() if r.returncode == 0 else None


def _git_remote_url(cwd=None):
    return _git(["config", "--get", "remote.origin.url"], cwd)


def parse_remote_url(url):
    """(host, owner, repo) z běžných tvarů URL, nebo None.
       git@host:owner/repo.git · ssh://git@host:22/owner/repo · https://host/owner/repo.git"""
    if not url:
        return None
    url = url.strip()
    if url.endswith(".git"):
        url = url[:-4]
    host = owner = repo = None
    m = re.match(r"^[\w.+-]+@([^:/]+):(.+)$", url)               # scp-like: git@host:owner/repo
    if m:
        host, rest = m.group(1), m.group(2)
    else:
        m = re.match(r"^\w+://(?:[^@/]+@)?([^:/]+)(?::\d+)?/(.+)$", url)  # ssh:// nebo https://
        if m:
            host, rest = m.group(1), m.group(2)
        else:
            return None
    parts = [p for p in rest.split("/") if p]
    if len(parts) < 2:
        return None
    owner, repo = parts[-2], parts[-1]
    return host, owner, repo


def classify(host):
    """'github' / 'gitea' podle hosta a přepínačů prostředí.
       CZ_PROVIDER > github.com/GITHUB_HOST > GITEA host > default 'gitea'
       (self-hosted host bez indicie bereme jako Gitea — to je druhý cíl integrace)."""
    forced = (os.environ.get("CZ_PROVIDER") or "").strip().lower()
    if forced in ("github", "gitea"):
        return forced
    host = (host or "").lower()
    gh_host = (os.environ.get("GITHUB_HOST") or "").lower()
    if host == "github.com" or (gh_host and host == gh_host):
        return "github"
    gitea_host = _host_of(os.environ.get("GITEA_URL"))
    if gitea_host and host == gitea_host:
        return "gitea"
    return "gitea"


def _host_of(url):
    if not url:
        return None
    m = re.match(r"^(?:\w+://)?([^:/]+)", url.strip())
    return m.group(1).lower() if m else None


class Remote:
    """Cíl operací: kind (github/gitea), host, owner, repo + odvozené base URL."""
    def __init__(self, kind, host, owner, repo):
        self.kind, self.host, self.owner, self.repo = kind, host, owner, repo

    @property
    def api_base(self):
        if self.kind == "github":
            return ("https://api.github.com" if self.host == "github.com"
                    else f"https://{self.host}/api/v3")      # GitHub Enterprise
        return f"https://{self.host}/api/v1"                 # Gitea

    @property
    def web_base(self):
        return f"https://{self.host}"

    @property
    def slug(self):
        return f"{self.owner}/{self.repo}"

    def __repr__(self):
        return f"Remote({self.kind} {self.host} {self.slug})"


def detect_remote(cwd=None, url=None):
    """Zjisti Remote z `git remote origin` (nebo z předané URL). None, když to nejde."""
    url = url if url is not None else _git_remote_url(cwd)
    parsed = parse_remote_url(url)
    if not parsed:
        return None
    host, owner, repo = parsed
    return Remote(classify(host), host, owner, repo)


def token_for(kind):
    """Token z prostředí podle providera (po `load_env()`). None, když chybí."""
    if kind == "github":
        return os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if kind == "gitea":
        return os.environ.get("GITEA_TOKEN")
    if kind == "gitlab":
        return os.environ.get("GITLAB_TOKEN")
    return None


# --------------------------------------------------------------------------
# HTTP — jediný šev, který testy přemockují (viz tests/test_provider.py)
# --------------------------------------------------------------------------
def http_send(method, url, headers=None, data=None, timeout=30):
    """Pošli request, vrať (status:int, headers:dict, body:bytes).
    HTTP chyby (4xx/5xx) **nevyhazují** — vrátí se status a tělo (často JSON s
    chybou), aby se volající rozhodl. Síťová chyba (URLError) propadne ven."""
    req = urllib.request.Request(url, data=data, method=method,
                                 headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return getattr(r, "status", r.getcode()), dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers or {}), e.read()


# --------------------------------------------------------------------------
# Klient
# --------------------------------------------------------------------------
class Provider:
    """Tenký klient nad GitHub/Gitea REST. Bez tokenu jde jen `compose`/odkazy
    a náhled (`preview_*`); mutace a `me()` token vyžadují."""

    def __init__(self, remote, token=None, ua="czechlist-provider"):
        self.remote = remote
        self.token = token
        self.ua = ua

    # ---- nízká úroveň -------------------------------------------------
    def _headers(self, accept="application/json", content_type="application/json"):
        h = {"User-Agent": self.ua, "Accept": accept}
        if content_type:
            h["Content-Type"] = content_type
        if self.token:
            scheme = "Bearer" if self.remote.kind == "github" else "token"
            h["Authorization"] = f"{scheme} {self.token}"
        return h

    def _api(self, method, path, body=None):
        url = self.remote.api_base + path
        data = json.dumps(body).encode("utf-8") if body is not None else None
        status, _hdrs, raw = http_send(method, url, self._headers(), data)
        return self._parse(status, raw, f"{method} {path}")

    def _parse(self, status, raw, what):
        text = raw.decode("utf-8", "replace") if raw else ""
        if status >= 400:
            msg = text
            try:
                j = json.loads(text)
                msg = j.get("message") or j.get("error") or text
            except (ValueError, AttributeError):
                pass
            raise ProviderError(f"{what} → HTTP {status}: {msg}", status=status)
        if not text:
            return {}
        try:
            return json.loads(text)
        except ValueError:
            return {"_raw": text}

    # ---- identita -----------------------------------------------------
    def me(self):
        """Ověř token — vrátí přihlášeného uživatele (GET /user)."""
        if not self.token:
            raise ProviderError("chybí token — nastav ho v .env.local "
                                f"({'GITHUB_TOKEN' if self.remote.kind=='github' else 'GITEA_TOKEN'})")
        return self._api("GET", "/user")

    # ---- issues -------------------------------------------------------
    def _issues(self, suffix=""):
        return f"/repos/{self.remote.owner}/{self.remote.repo}/issues{suffix}"

    def open_issue(self, title, body="", labels=None):
        payload = {"title": title, "body": body or ""}
        if labels:
            payload["labels"] = labels
        return self._api("POST", self._issues(), payload)

    def comment(self, number, body):
        return self._api("POST", self._issues(f"/{number}/comments"), {"body": body})

    def update_issue(self, number, title=None, body=None, labels=None, state=None,
                     state_reason=None):
        payload = {}
        if title is not None: payload["title"] = title
        if body is not None: payload["body"] = body
        if labels is not None: payload["labels"] = labels
        if state is not None: payload["state"] = state
        if state_reason is not None: payload["state_reason"] = state_reason  # GitHub; Gitea ignoruje
        if not payload:
            raise ProviderError("update_issue: nic ke změně")
        return self._api("PATCH", self._issues(f"/{number}"), payload)

    def close_issue(self, number, reason="completed"):
        # GitHub zná state_reason completed|not_planned; Gitea přebytek pole ignoruje.
        return self.update_issue(number, state="closed", state_reason=reason)

    def reopen_issue(self, number):
        return self.update_issue(number, state="open", state_reason="reopened")

    # ---- odkazy (bez sítě — čistě řetězce) ----------------------------
    def ref(self, number, other_repo=None):
        """`#N` ve stejném repu, jinak `owner/repo#N`."""
        return f"{other_repo}#{number}" if other_repo else f"#{number}"

    def closes(self, number, keyword="Closes"):
        """Zavírací klíčové slovo (GitHub i Gitea): `Closes #N`."""
        return f"{keyword} #{number}"

    def commit_url(self, sha):
        r = self.remote
        return f"{r.web_base}/{r.slug}/commit/{sha}"

    def permalink(self, path, line=None, end=None, commit=None):
        """Trvalý odkaz na řádek/rozsah kódu na PŘIŠPENDLENÉM commitu.
        commit=None → aktuální HEAD (`git rev-parse HEAD`)."""
        sha = commit or _git(["rev-parse", "HEAD"]) or "HEAD"
        r = self.remote
        seg = "blob" if r.kind == "github" else "src/commit"
        url = f"{r.web_base}/{r.slug}/{seg}/{sha}/{path.lstrip('/')}"
        if line:
            url += f"#L{line}" + (f"-L{end}" if end and end != line else "")
        return url

    # ---- přílohy (screenshot / gif) — poctivě podle providera ---------
    def media_capability(self):
        """Jak u tohoto providera vůbec dostat obrázek do issue (bez lhaní)."""
        if self.remote.kind == "gitea":
            return {"issue_upload": True, "how": "přímý upload do issue "
                    "(POST /issues/{index}/assets)"}
        return {"issue_upload": False, "how": "GitHub API neumí obrázek přímo do "
                "komentáře; poctivá cesta je release asset (upload_release_asset) "
                "a jeho browser_download_url vložit jako ![](url)"}

    def upload_issue_attachment(self, index, filepath, name=None):
        """Gitea: nahraj přílohu k issue, vrať asset (má browser_download_url).
        GitHub: NotSupportedError s nápovědou (release asset)."""
        if self.remote.kind != "gitea":
            raise NotSupportedError(
                "GitHub API nepodporuje přímý upload přílohy do issue. "
                "Použij upload_release_asset(...) a vlož browser_download_url jako ![](url).")
        name = name or os.path.basename(filepath)
        content, ctype = _read_file(filepath)
        body, boundary = multipart_encode(files=[("attachment", name, content, ctype)])
        url = self.remote.api_base + self._issues(f"/{index}/assets") + \
            "?" + urllib.parse.urlencode({"name": name})
        h = self._headers(content_type=f"multipart/form-data; boundary={boundary}")
        status, _hd, raw = http_send("POST", url, h, body)
        return self._parse(status, raw, f"upload issue asset {name}")

    def upload_release_asset(self, release_id, filepath, name=None):
        """Nahraj asset k release (GitHub i Gitea to umí oficiálně).
        Vrátí asset s trvalou download URL. Honosná cesta pro média na GitHubu."""
        name = name or os.path.basename(filepath)
        content, ctype = _read_file(filepath)
        r = self.remote
        if r.kind == "github":
            host = "uploads.github.com" if r.host == "github.com" else r.host
            base = f"https://{host}" if r.host == "github.com" else r.api_base
            url = f"{base}/repos/{r.slug}/releases/{release_id}/assets" + \
                "?" + urllib.parse.urlencode({"name": name})
            h = self._headers(content_type=ctype)           # GitHub: binární tělo, ne multipart
            status, _hd, raw = http_send("POST", url, h, content)
        else:
            body, boundary = multipart_encode(files=[("attachment", name, content, ctype)])
            url = f"{r.api_base}/repos/{r.slug}/releases/{release_id}/assets" + \
                "?" + urllib.parse.urlencode({"name": name})
            h = self._headers(content_type=f"multipart/form-data; boundary={boundary}")
            status, _hd, raw = http_send("POST", url, h, body)
        return self._parse(status, raw, f"upload release asset {name}")

    # ---- OAuth device flow (GitHub) — výhled; default zůstává token ----
    def device_start(self, client_id, scope="repo"):
        """Krok 1 device flow: požádej o user_code + verification_uri."""
        if self.remote.kind != "github":
            raise NotSupportedError("device flow tu máme zatím jen pro GitHub; "
                                    "Gitea má vlastní OAuth (viz PROVIDER.md).")
        data = urllib.parse.urlencode({"client_id": client_id, "scope": scope}).encode()
        h = {"User-Agent": self.ua, "Accept": "application/json",
             "Content-Type": "application/x-www-form-urlencoded"}
        status, _hd, raw = http_send("POST", GITHUB_DEVICE_CODE_URL, h, data)
        return self._parse(status, raw, "device/code")

    def device_poll(self, client_id, device_code):
        """Krok 2: vyměň device_code za access_token (volá se v cyklu dle interval)."""
        data = urllib.parse.urlencode({
            "client_id": client_id, "device_code": device_code,
            "grant_type": "urn:ietf:params:oauth:grant-type:device_code"}).encode()
        h = {"User-Agent": self.ua, "Accept": "application/json",
             "Content-Type": "application/x-www-form-urlencoded"}
        status, _hd, raw = http_send("POST", GITHUB_DEVICE_TOKEN_URL, h, data)
        return self._parse(status, raw, "device token")


# --------------------------------------------------------------------------
# multipart / čtení souboru
# --------------------------------------------------------------------------
def _read_file(filepath):
    with open(filepath, "rb") as f:
        content = f.read()
    ctype = mimetypes.guess_type(filepath)[0] or "application/octet-stream"
    return content, ctype


def multipart_encode(fields=None, files=None, boundary=None):
    """Sestav multipart/form-data tělo. Vrátí (body:bytes, boundary:str).
    boundary je odvozený ze sha1 obsahu (deterministické + kolizně bezpečné)."""
    fields = fields or {}
    files = files or []
    if boundary is None:
        hsh = hashlib.sha1()
        for k, v in fields.items():
            hsh.update(k.encode()); hsh.update(str(v).encode())
        for (fld, fn, content, ct) in files:
            hsh.update(fld.encode()); hsh.update(fn.encode()); hsh.update(content)
        boundary = "----czechlist" + hsh.hexdigest()[:24]
    crlf = b"\r\n"
    buf = []
    dash = ("--" + boundary).encode()
    for k, v in fields.items():
        buf += [dash, crlf,
                f'Content-Disposition: form-data; name="{k}"'.encode(), crlf, crlf,
                str(v).encode(), crlf]
    for (fld, fn, content, ct) in files:
        buf += [dash, crlf,
                f'Content-Disposition: form-data; name="{fld}"; filename="{fn}"'.encode(), crlf,
                f"Content-Type: {ct}".encode(), crlf, crlf,
                content, crlf]
    buf += [("--" + boundary + "--").encode(), crlf]
    return b"".join(buf), boundary


# --------------------------------------------------------------------------
# compose() — kontrakt STYLU a OSOBNOSTI komentářů
# --------------------------------------------------------------------------
# Stav/typ → emoji (zrcadlí dialekt z docs/design/APP.md §5.1–5.2, ať appka i
# provider mluví stejně).
KIND_EMOJI = {
    "navrh": "💡",     # návrh / proposal
    "oprava": "🐛",    # oprava / fix
    "otazka": "❓",    # otázka / question
    "odpoved": "💬",   # odpověď / reply — „Odpovídej"
    "stav": "✅",      # hotovo / status
    "verify": "👀",    # ověř člověk
}

# Fráze, kterými se leze do zadku — compose je vyzobe a řekne „nelez tam".
_PATOLIZACE = [
    "skvělá otázka", "skvělý dotaz", "skvěle položená", "výborná otázka",
    "výborná připomínka", "naprosto souhlasím", "zcela souhlasím",
    "jak správně říkáš", "jak správně píšeš", "perfektní postřeh",
    "díky za skvěl", "s radostí", "rád pomůžu", "nemohu než souhlasit",
    "naprostý souhlas", "geniální", "boží nápad",
]

# Známky mlžení bez konkrétního „kam kliknout / co chci".
_MLZENI = ["nějak", "možná časem", "asi by šlo", "mělo by to", "snad", "uvidíme"]


def _strip_code_urls(s):
    s = re.sub(r"`[^`]*`", " ", s)               # code spany
    s = re.sub(r"https?://\S+", " ", s)          # URL
    return s


def _sentence_count(text):
    body = _strip_code_urls(text)
    segs = [x for x in re.split(r"[.!?…]+(?:\s|$)", body) if x.strip()]
    return len(segs)


def style_warnings(kind, text, where=None, refs=None, media=None):
    """Poradní varování (jako `runner.lint` warny) — nevynucují, upozorňují.
    Kód + česká hláška. compose() je vrací spolu s tělem."""
    w = []
    low = text.lower()
    if _sentence_count(text) > 3 or len(text) > 300:
        w.append(("W-STYLE-DELKA", "moc dlouhé — sraz na dvě tři věty, zbytek do odkazu"))
    for phrase in _PATOLIZACE:
        if phrase in low:
            w.append(("W-STYLE-PATOLIZACE",
                      f"„{phrase}“ — nelez do zadku, řekni to věcně"))
            break
    if kind in ("navrh", "otazka") and not where and not any(m in low for m in ("klikni", "otevři", "nastav", "?")):
        w.append(("W-STYLE-NAVOD",
                  "chybí návod — napiš KAM kliknout / CO přesně chceš (--where)"))
    if any(m in low for m in _MLZENI):
        w.append(("W-STYLE-MLZENI", "míň mlžení, víc konkrétna"))
    if kind in ("stav", "oprava"):
        has_proof = bool(refs or media) or bool(re.search(r"`[^`]+`|https?://|\b[0-9a-f]{7,40}\b|#\d+", text))
        if not has_proof:
            w.append(("W-STYLE-DUKAZ",
                      "hotovo bez důkazu? doplň commit / odkaz / #issue (--closes, --media)"))
    return w


def compose(kind, text, *, where=None, refs=None, media=None, sign=None,
            emoji=None):
    """Sestav tělo komentáře v domácím stylu a vrať (body, warnings).

    kind    — navrh | oprava | otazka | odpoved | stav | verify (řídí emoji)
    text    — vlastní věcná zpráva (dvě tři věty; text píše agent/člověk)
    where   — návod „kam kliknout / co chci" (přidá se jako `→ …`)
    refs    — seznam odkazů (`Closes #12`, `#7`, `owner/repo#3`, permalink…)
    media   — seznam URL obrázků/gifů (vloží se jako `![ukázka](url)`)
    sign    — volitelný podpis (`— Agent #007 Opus`)
    emoji   — ruční přebití emoji prefixu

    compose neUŘÍZNE význam — dlouhý/patolízalský text jen OZNAČÍ ve warnings,
    ať se autor rozhodne sám (храповик: styl je poradní, důkaz je povinný)."""
    pref = emoji or KIND_EMOJI.get(kind, "💬")
    lines = [f"{pref} {text.strip()}"]
    if where:
        lines.append(f"→ {where.strip()}")
    for url in (media or []):
        label = "ukázka" if re.search(r"\.gif($|\?)", url, re.I) else "screenshot"
        lines.append(f"![{label}]({url})")
    if refs:
        lines.append(" · ".join(r.strip() for r in refs if r and r.strip()))
    if sign:
        lines.append(f"— {sign.strip()}")
    body = "\n\n".join(lines)
    return body, style_warnings(kind, text, where=where, refs=refs, media=media)
