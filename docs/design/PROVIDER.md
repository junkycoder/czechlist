# Napojení na providera přes API — gitea / github (`provider.py` + `cz issue`)

Návrhový a implementační dokument · v0.9 · doména: **czechlist** (Living Checklist Loop)

> Rozšiřuje [`docs/GIT.md`](../GIT.md) z „vstup přes konvence" na **obousměrný**
> kanál: agent i člověk umí přes API providera issue **otevřít, zavřít, znovu
> otevřít, aktualizovat, komentovat (vč. emoji) a hlavně ODKAZOVAT** — a to
> v domácím stručném stylu s definovanou osobností. Kód: `provider.py` (klient,
> bez závislostí) + `cz issue` (lidský vstup). Důkaz: `tests/test_provider.py`.

---

## 0. TL;DR — přijatá rozhodnutí

| Rozhodnutí | Volba | Proč |
|---|---|---|
| **Klient** | čistý Python + `urllib`, **nula závislostí** | sedí na invariant nástroje (Python 3, žádné deps) |
| **Auth teď** | **token** z `.env.local` (`GITHUB_TOKEN` / `GITEA_TOKEN`) | jednoduché, funguje, sekundy k nasazení |
| **Auth výhled** | **OAuth device flow** (`device_start`/`device_poll`) | „lepe oauth" — bez lepení tokenů; chce registrovanou app |
| **Providers** | **GitHub** i **Gitea** jedním rozhraním | REST cesty issues jsou skoro identické; liší se base + hlavička |
| **Rozpoznání** | z `git remote origin`, přepínače `CZ_PROVIDER`/`GITHUB_HOST`/`GITEA_URL` | žádná ruční konfigurace v běžném případě |
| **Odesílání** | **náhled napřed, `--yes` teprv odešle** | komentář je veřejná (citlivá) akce — potvrzení, ne překvapení |
| **Přílohy** | Gitea: přímý upload; GitHub: release asset | **nelžeme o tom, co API umí** (GitHub obrázek do komentáře přes veřejné API neumí) |
| **Styl komentářů** | deterministický `compose()` + poradní varování | osobnost jako pravidla, ne jako „vibe"; testovatelné |
| **Secrets** | nikdy do gitu (`.env.local` je v `.gitignore`) | invariant „žádný secret v gitu" |

---

## 1. Auth — token teď, OAuth výhledově

### 1.1 Token (výchozí)

Token si dáš do `.env.local` (vzor v `.env.local.example`), `provider.load_env()`
ho načte do prostředí (existující proměnné **nepřepisuje** — prostředí vyhrává).

```bash
# .env.local  (NIKDY do commitu)
GITHUB_TOKEN=ghp_…          # nebo GH_TOKEN
GITEA_TOKEN=…
GITEA_URL=https://git.firma.cz   # host self-hosted Gitey (pro klasifikaci)
```

Hlavička se liší podle providera — a to je jediný rozdíl v autentizaci:

| Provider | Hlavička |
|---|---|
| GitHub | `Authorization: Bearer <token>` |
| Gitea | `Authorization: token <token>` |

Token **nikam neposíláme** než na příslušné API, nikde ho nelogujeme. Zadání
tokenu je citlivá operace — nástroj jen čte proměnnou, hodnotu zadáš sám.

### 1.2 OAuth device flow (výhled — „lepe oauth")

Pro lidský komfort bez ručních tokenů je připravený **device flow** (GitHub):

```
1. device_start(client_id)  → user_code + verification_uri
   → „Otevři github.com/login/device a vlož kód WXYZ-1234."
2. device_poll(client_id, device_code)  # v cyklu dle `interval`
   → access_token  (uloží se do secure storage, ne do gitu)
```

Chce to **registrovanou OAuth aplikaci** (`client_id`) — proto je to výhled, ne
default. Gitea má vlastní OAuth2 (`/login/oauth/authorize` + `/login/oauth/access_token`),
stejné schéma; přidá se, až bude client_id. Do té doby: token (§1.1).

---

## 2. Rozpoznání cíle (Remote)

`detect_remote()` vezme `git remote get-url origin`, rozparsuje host/owner/repo
(zvládá `git@host:o/r.git`, `https://host/o/r`, `ssh://git@host:port/o/r`) a
**klasifikuje** providera:

```
CZ_PROVIDER=github|gitea   (ruční přebití)
> host == github.com  nebo host == GITHUB_HOST   → github (vč. GitHub Enterprise)
> host == host(GITEA_URL)                        → gitea
> jinak (self-hosted, bez indicie)               → gitea   (druhý cíl integrace)
```

Odvozené base URL:

| Provider | API base | Web base (pro odkazy) |
|---|---|---|
| GitHub (github.com) | `https://api.github.com` | `https://github.com` |
| GitHub Enterprise | `https://<host>/api/v3` | `https://<host>` |
| Gitea | `https://<host>/api/v1` | `https://<host>` |

---

## 3. Operace

GitHub i Gitea sdílejí skoro **totožné REST cesty** pro issues
(`/repos/{owner}/{repo}/issues/...`), takže jedno rozhraní obslouží oba.

| Operace | Metoda + cesta | `cz issue` |
|---|---|---|
| otevřít | `POST /issues` | `cz issue open "Titulek" [--body] [--label] [--kind]` |
| komentovat | `POST /issues/{n}/comments` | `cz issue comment N "text" [--kind …]` |
| aktualizovat | `PATCH /issues/{n}` | (přes klienta; `title/body/labels/state`) |
| zavřít | `PATCH /issues/{n}` `state=closed` | `cz issue close N [--reason completed\|not_planned]` |
| znovu otevřít | `PATCH /issues/{n}` `state=open` | `cz issue reopen N` |
| ověřit token | `GET /user` | `cz issue whoami` |

> `state_reason` (`completed`/`not_planned`) posílá GitHub; Gitea pole navíc
> ignoruje — jedno tělo projde u obou.

---

## 4. Odkazy — „hlavně odkazovat"

Odkaz je nejlevnější a nejčastější výstup. Čistě řetězce, žádná síť:

| Chci | Volání | Výsledek |
|---|---|---|
| issue ve stejném repu | `ref(7)` | `#7` |
| issue v jiném repu | `ref(7, "owner/repo")` | `owner/repo#7` |
| zavírací klíč | `closes(14)` | `Closes #14` (auto-zavře při merži) |
| commit | `commit_url(sha)` | `…/commit/<sha>` |
| **řádek/rozsah kódu** | `permalink("runner.py", 82, 99)` | trvalý odkaz na **přišpendlený commit** |

Permalink míří na konkrétní `sha` (výchozí `git rev-parse HEAD`), ne na větev —
odkaz nezpuchří, když se soubor pohne. Tvar se liší jen segmentem:
GitHub `…/blob/<sha>/…#L82-L99`, Gitea `…/src/commit/<sha>/…#L82-L99`.

```bash
cz issue permalink runner.py:82-99        # → trvalý odkaz na řádky 82–99
cz issue link 42                          # → #42 · owner/repo#42 · Closes #42
```

---

## 5. Přílohy (screenshot / gif) — poctivě

Obrázek/gif „ukázky návrhu či opravy" chce každý — ale API to řeší různě a my
o tom **nelžeme** (invariant projektu: raději poctivé `[?]` než falešné `[x]`).

| Provider | Přímo do komentáře? | Poctivá cesta | Volání |
|---|---|---|---|
| **Gitea** | **ano** | upload přílohy k issue | `upload_issue_attachment(index, soubor)` |
| **GitHub** | **ne** (veřejné API neumí) | **release asset** → jeho `browser_download_url` vložit jako `![](url)` | `upload_release_asset(release_id, soubor)` |

`media_capability()` řekne rovnou, co daný provider umí, ať se agent nesnaží
o nemožné. GitHub upload asset jede na `uploads.github.com` (binární tělo),
Gitea přes `multipart/form-data` na svém API. Když je obrázek jednou nahraný,
`compose(..., media=[url])` ho vloží jako `![screenshot](url)` (gif → `![ukázka]`).

> **Proč ne „commitnout obrázek do repa":** binárky v gitu jdou proti izolaci
> workspace z `GIT.md` (trunk nese jen zdroj pravdy). Release asset / Gitea
> příloha drží média **mimo** historii kódu.

---

## 6. Kontrakt STYLU a OSOBNOSTI komentářů (`compose()`)

Tohle je jádro zadání: **jak se píše**. Osobnost není „vibe", ale sada
deterministických pravidel — sestavení + poradní varování (jako `runner.lint`).

### 6.1 Pravidla

- **Krátce.** Dvě tři věty. Delší → varování `W-STYLE-DELKA` (zbytek patří do odkazu).
- **Emoji podle typu** (zrcadlí dialekt z [`APP.md`](APP.md) §5.1–5.2):
  💡 návrh · 🐛 oprava · ❓ otázka · 💬 odpověď · ✅ hotovo · 👀 ověř člověk.
- **Návod, kam kliknout / co chceš** (`→ …`). U návrhu a otázky bez něj →
  `W-STYLE-NAVOD`. „Klikni na X" > „mělo by to jít nějak vyřešit".
- **Důkaz u „hotovo"/opravy.** Bez odkazu/commitu/`příkazu` → `W-STYLE-DUKAZ`
  (zrcadlí invariant „`[x]` bez proof neexistuje").
- **Nelezeme do zadku.** Patolízalské fráze („skvělá otázka", „naprosto
  souhlasím", „rád pomůžu"…) → `W-STYLE-PATOLIZACE`. Respekt ≠ podlézání.
- **Míň mlžení.** „nějak", „snad", „možná časem" → `W-STYLE-MLZENI`.
- **Sebereflexe a upřímnost.** Přiznat vlastní chybu i chybu v zadání je žádoucí
  (`[Q]`/`[D]` filozofie). Radši otázka než předstíraná jistota.
- **Sarkasmus** smí být — **profesionální, ne familiární.** Vtip na věc, ne na
  člověka. (Toto `compose()` nevynucuje strojově; drží to autor. Guardraily hlídají
  spodní hranici slušnosti — patolízalství a mlžení — ne horní hranici vtipu.)

### 6.2 Co `compose()` NEdělá

Neuřízne význam. Dlouhý nebo podlézavý text jen **označí** ve varováních — autor
(člověk/agent) se rozhodne sám. Styl je **poradní**, důkaz je **povinný**
(храповик: pozdější audit smí varování zúžit, ne obejít proof).

### 6.3 Příklad

```
$ cz issue comment 42 "Rate-limit na /login teď drží." \
      --kind oprava --where "Nastavení → Security → Rate limits" \
      --closes 42 --sign "Agent #007 Opus"

🐛 Rate-limit na /login teď drží.

→ Nastavení → Security → Rate limits

Closes #42

— Agent #007 Opus
```

Špatně (a co na to guardrail):

```
$ cz issue comment 42 "Skvělá otázka! Možná časem to nějak vyřešíme."
  ⚠ styl W-STYLE-PATOLIZACE: „skvělá otázka“ — nelez do zadku, řekni to věcně
  ⚠ styl W-STYLE-MLZENI: míň mlžení, víc konkrétna
```

---

## 7. Bezpečnost a UX toku

- **Náhled napřed.** `cz issue open/comment/close/reopen` **bez `--yes` jen
  ukáže**, co by odešel (cíl, tělo, styl-varování) a skončí. Odešle až `--yes`.
  Veřejný komentář je citlivá, ven mířící akce — potvrzení, ne překvapení.
- **Token až když je potřeba.** Náhled, `link` i `permalink` fungují bez tokenu.
  Token chce jen reálné odeslání a `whoami`.
- **Chyby jsou jasné.** 4xx/5xx → `ProviderError` se statusem a zprávou z API
  (ne tichý pád). Chybějící token/remote → věta, co s tím.

---

## 8. Namapování na jádro LCL

| Prvek integrace | Zrcadlo v jádru / dokumentu |
|---|---|
| vstup „Issue → úkol" | `docs/GIT.md` §Vstupní cesty |
| emoji stavů/typů | `docs/design/APP.md` §5.1–5.2 |
| „důkaz u hotovo" u komentáře | invariant „`[x]` ⇒ `proof`" (SPEC/AGENT_PROMPT) |
| `[Q]`/`[D]` ⇔ upřímnost/sebereflexe v `compose` | „zákaz blbé poslušnosti" |
| tokeny v `.env.local` | `.env.local.example` + `GIT.md` §Přístup agentů |
| náhled / citlivá operace | „změna práv je citlivá" (APP.md §4.3) |

---

## 9. Otevřené otázky / další vlny

| Téma | Stav |
|---|---|
| OAuth device flow s reálným `client_id` (registrace app) | připraveno v kódu, čeká na app |
| Gitea OAuth2 (stejné schéma jako GitHub) | výhled, rozhraní připravené |
| GitLab (`/api/v4`, hlavička `PRIVATE-TOKEN`) | třetí vlna, `token_for` už ho zná |
| PR operace (open/merge/review) | zatím jen issues; PR jako další krok |
| automatické `owner:`/`@mention` ↔ přispěvatelé repa | navazuje na APP.md §4.3 |

---

## Příloha — rychlý přehled `cz issue`

```bash
cz issue whoami                              # ověř token (GET /user)
cz issue open "Titulek" --kind navrh         # náhled; --yes založí
cz issue comment 42 "text" --kind oprava \
    --where "kam kliknout" --closes 42 \
    --media https://…/demo.gif --sign "…"    # náhled; --yes odešle; --close zavře
cz issue close 42 --reason not_planned       # náhled; --yes zavře
cz issue reopen 42                           # náhled; --yes otevře
cz issue link 42                             # #42 · owner/repo#42 · Closes #42
cz issue permalink runner.py:82-99           # trvalý odkaz na řádky
```

Přepínače společné všem: `--remote <url>` (přebij origin), `--env <cesta>`
(jiný `.env.local`).
