# czechlist — hybridní mobilní aplikace (+ web, landing, CI/CD)

Návrhový a analytický dokument · v0.2 (draft) · doména: **czechlist** (Living Checklist Loop)

> Toto je **návrh ekosystému okolo jádra**. Jádro (`runner.py`, `cz`, formát LCL)
> zůstává v repu `junkycoder/czechlist` jako čisté tooling repo. Klientská
> aplikace žije **v novém repu `czechlist-app`** a bere `czechlist` jako
> dependency (git submodule). Tento dokument je kontrakt „co musí ta appka
> splňovat" — sám je kandidát na `CHECKLIST.md` toho nového repa (dogfooding, §12).

---

## 0. TL;DR — přijatá rozhodnutí

| Rozhodnutí | Volba | Proč |
|---|---|---|
| **Stack** | **Pure HTML + vanilla JS (ESM), bez frameworku, bez bundleru** | Žádný lock-in, žádná dependency-past, přesně „co Capacitor viewport dovolí". |
| **Nativní shell** | **Capacitor** (jen jako iOS/Android obal nad web assety) | Web-first; nativní pluginy mají na webu fallback → definovaná chyba (§2.4). |
| **Backend / edge** | **Cloudflare Workers** (jediná povolená cloud dependency) | Push relay, OAuth exchange, loop trigger, sync koordinace. `wrangler` CLI. |
| **Repo** | **nové `czechlist-app`**, `czechlist` jako submodule | Release cyklus produktu ≠ cyklus nástroje; jádro zůstane čisté. |
| **E2E testy** | **Playwright** (dev dependency) | Ověří editor, deep linky, fake-native→error, loop viewer. |
| **Provider** | **GitHub přes `gh`** (Gitea 2. vlna) | `gh` CLI, OAuth device flow; secrets nikdy do gitu. |
| **App identita** | bundle/appId **`cz.fakan.czechlist`** | Zrcadlo webové domény `czechlist.fakan.cz` (reverse-DNS). |
| **Data model** | **local-first**, git jako sync/backend | Offline zdarma, historie zdarma, sedí na filozofii LCL. |
| **iOS build** | **Xcode Cloud** (managed signing), trigger z GH | „auto-signing" bez ručních certů. |
| **Android build** | **GitHub Actions** + Play App Signing | Auto-signing = Google drží signing key. |

---

## 0.5 Tvrdá technická omezení (dependency policy)

Toto je **invariant projektu**, ne doporučení. Runner ani agenti ho neobcházejí.

**Povolené bez ptaní (a jen tyto):**

| Kategorie | Nástroj | K čemu |
|---|---|---|
| Runtime web | **nic** — pure HTML + vanilla JS ESM | UI, editor, loop viewer |
| Nativní shell | **Capacitor** (+ jeho oficiální core pluginy, jen když jsou nutné) | iOS/Android obal, přístup k native API |
| Edge/backend | **Cloudflare Workers** + `wrangler` | push relay, OAuth exchange, loop trigger |
| E2E | **Playwright** (devDependency) | testy |
| Provider | **`gh`** (systémový CLI, ne npm) | GitHub operace |
| Jádro | **`czechlist`** (git submodule, žádný npm balík) | formát/parser parita |

**Vše ostatní = zakázané, dokud to výslovně neschválíš.** Konkrétně:

- **Žádný framework** (React, Vue, Svelte, Ionic, Angular, Lit, …) — ani „malý".
- **Žádný bundler / build step** (Vite, esbuild, webpack, Rollup, Parcel). Moduly
  se načítají nativně: `<script type="module">` + relativní ESM importy. Capacitor
  kopíruje statické soubory tak, jak jsou.
- **Žádný CSS framework** (Tailwind, Bootstrap). Čisté CSS + custom properties.
- **Žádná utility knihovna** (lodash, date-fns, zod, markdown-it…). Když něco
  chybí, napíše se v ~pár řádcích vanilla JS, nebo se to **navrhne ke schválení**.
- **Žádný TypeScript build** — píše se **JS ESM**. (Typy volitelně přes JSDoc +
  `// @ts-check`, bez transpilace.)

**Proces schválení nové dependency** (když opravdu dojde na to, že se něco vyplatí
koupit zvenku): agent/PR musí předložit (1) co přesně chybí, (2) proč to nejde
rozumně vanilla, (3) velikost + počet tranzitivních závislostí, (4) licenci.
Teprve tvůj explicitní „ok" ji odemkne. Do té doby položka čeká jako `[Q]`/`[!]`,
ne že se dependency tiše přidá.

> Důsledek pro design: **žádný bundler** znamená, že `packages/core` musí být
> importovatelný jako čisté ESM i v prohlížeči i v Node (testy) i ve Workeru.
> Píšeme to tak od začátku — žádné Node-only API v jádře, žádné `require`.

---

## 1. Identita, doména a „auto-signing"

### 1.1 Zrcadlo: web ⇄ app

```
web (PWA/landing/demo)   czechlist.fakan.cz     ← lidé sem přijdou, tady běží demo
app (native shell)       cz.fakan.czechlist     ← bundleId / applicationId (reverse-DNS)
custom scheme (fallback) czechlist://           ← jen když universal link selže
```

Web doména a app identifier jsou **totéž pozpátku** — mnemotechnika i technická
kotva: universal links a app links se ověřují přes soubory hostované právě na
`czechlist.fakan.cz`, takže doména *podepisuje* aplikaci (odtud „auto-signing u
domény"). Web i `.well-known/` běží na **Cloudflare** (Pages/Worker), takže tyhle
soubory servíruje stejná edge vrstva jako backend.

### 1.2 Universal Links (iOS) — `apple-app-site-association`

Hostovat na `https://czechlist.fakan.cz/.well-known/apple-app-site-association`
(bez přípony, `Content-Type: application/json`, bez redirectu — servíruje CF Worker):

```json
{
  "applinks": {
    "details": [
      { "appIDs": ["<TEAMID>.cz.fakan.czechlist"],
        "components": [{ "/": "/c/*" }, { "/": "/l/*" }, { "/": "/join/*" }] }
    ]
  },
  "webcredentials": { "apps": ["<TEAMID>.cz.fakan.czechlist"] }
}
```

V Xcode: **Associated Domains** capability → `applinks:czechlist.fakan.cz`.

### 1.3 App Links (Android) — `assetlinks.json`

`https://czechlist.fakan.cz/.well-known/assetlinks.json`:

```json
[{ "relation": ["delegate_permission/common.handle_all_urls"],
   "target": { "namespace": "android_app",
     "package_name": "cz.fakan.czechlist",
     "sha256_cert_fingerprints": ["<SHA256 z Play App Signing certu>"] } }]
```

V `AndroidManifest.xml`: `intent-filter` s `android:autoVerify="true"` na
`https://czechlist.fakan.cz`.

> **Pozn.:** fingerprint musí sedět na **Play App Signing** cert (ne jen upload
> key), jinak se App Links neověří na produkčních buildech ze storu.

### 1.4 URL-plocha (jedna pro web i app)

| URL | Web | App (deep link) |
|---|---|---|
| `/c/<repo>/<checklist-id>` | render read-only checklistu | otevře editor daného checklistu |
| `/c/<...>/T-014` | zvýrazní položku | scroll + focus na položku |
| `/join/<token>` | pozvánka (přijmout v appce) | přijme delegaci / členství |
| `/l/<slug>` | landing sekce / story | otevře odpovídající obrazovku |

Deep link, který app neumí (nebo není nainstalovaná), **degraduje na web** —
graceful fallback, ne slepá ulička.

---

## 2. Architektura aplikace

### 2.1 Princip: jedno jádro chování, tři runtime — bez frameworku

```mermaid
flowchart TD
  subgraph shared["core/ (JS ESM) — čistá logika, žádné IO, běží v prohlížeči i Node i Workeru"]
    P[LCL parser/serializer<br/>zrcadlo runner.py formátu]
    M[stavový model + validace<br/>„[x] bez proof = neplatný"]
    O[operace: add/done/ask/split/…<br/>zrcadlo cz příkazů]
  end
  subgraph caps["Capabilities (rozhraní, JS)"]
    C1[Storage] --- C2[Notifications]
    C2 --- C3[Git/Sync] --- C4[SecureTokens]
    C4 --- C5[AgentRunner]
  end
  shared --> caps
  caps -->|native impl| NAT[iOS / Android<br/>Capacitor pluginy]
  caps -->|web impl| WEB[Web/PWA<br/>fallback → NotOnWebError]
  NAT --> UI["UI: pure HTML + vanilla JS<br/>Web Components, žádný framework"]
  WEB --> UI
  C3 -. edge .-> CF["Cloudflare Worker<br/>OAuth exchange · push relay · loop trigger"]
```

**Klíč:** UI a `core/` neví, na čem běží. Ptají se přes rozhraní (Capability).
Nativní build dodá reálnou implementaci; web build dodá tu, která schválně **hodí
`NotAvailableOnWebError`** (§2.4). „Web to mít nebude" je tím vynuceno kódem, ne
dohodou. UI je stavěné z **nativních Web Components** (`customElements`) — žádná
šablonovací knihovna, jen `<template>` + DOM API.

### 2.2 Repo layout (`czechlist-app`)

```
czechlist-app/
├─ app/                     # webDir — VŠECHEN runtime (statické ESM, žádný build):
│   ├─ index.html · main.js · app.css
│   ├─ core/                #   JS ESM: parser LCL, model, operace (zrcadlo cz/runner.py)
│   ├─ ui/                  #   Web Components (vanilla): <cz-item>, <cz-editor>, <cz-loop> (+ styles/)
│   └─ capabilities/        #   rozhraní + web-fallback (throw) + native adaptéry
├─ tests/                   # golden testy jádra přes node:test (MIMO webDir — nebalí se do appky)
├─ landing/                 # statická landing + embedded demo (§8)
├─ workers/                 # Cloudflare Workers (wrangler.toml): oauth, push, trigger, well-known
├─ capacitor.config.json    # appId cz.fakan.czechlist · webDir: app  (JSON, ne TS)
├─ ios/   ·   android/      # Capacitor nativní projekty (standard: KOŘEN repa, ne mobile/)
├─ e2e/                     # Playwright specs
├─ vendor/czechlist/        # submodule → junkycoder/czechlist (runner.py, cz, formát)
├─ scripts/                 # gh / wrangler / xcode-cloud trigger (node, bez deps)
├─ .github/workflows/       # android.yml, ios-trigger.yml, web.yml, e2e.yml
└─ CHECKLIST.md             # ← tento projekt řízený sám sebou (dogfooding)
```

Žádný `node_modules` v runtime cestě appky. `package.json` existuje jen pro
**devDependencies** (Capacitor CLI, Playwright, wrangler) a `czechlist`
submodule — runtime kód se do prohlížeče dostává jako statické ESM soubory.

> **Pozn. (upřesněno ve F0):** dvě věci, které audit posunul oproti prvnímu
> náčrtu. (1) **Runtime moduly (`core/`, `ui/`, `capabilities/`) žijí UVNITŘ
> `app/`** — Capacitor `webDir` je `app/` a import mimo něj by v nativním buildu
> spadl; testy naopak patří ven do `tests/`. (2) **`ios/` a `android/` jsou
> v kořeni** (standardní Capacitor layout), ne v `mobile/` — jít proti standardu
> nemá cenu.

### 2.3 Proč žádný framework (a jak se bez něj obejdeme)

Framework by přinesl build step, bundler, verzovací past a desítky tranzitivních
závislostí — přesně to, co tenhle projekt odmítá. Vanilla to uneseme, protože
appka je **editor jednoho markdown souboru**, ne SPA moloch:

| Potřeba | Framework by dal | My místo toho |
|---|---|---|
| komponenty | JSX/SFC | **Web Components** (`customElements.define`) + `<template>` |
| reaktivita | signály/hooks | malý vlastní `store()` (~30 řádků, event target) |
| routing | router lib | `URLPattern` / `location` + hashchange (deep linky §1.4) |
| šablony | virtual DOM | tagged-template `html\`\`` helper (~20 řádků) nebo přímo DOM |
| styly | CSS-in-JS | CSS custom properties + `adoptedStyleSheets` |

Tyhle „mikro-utility" (`store`, `html`, `router`) jsou **náš kód v `ui/`**, ne
dependency — pár desítek řádků dohromady, plně pod kontrolou a čitelné.

### 2.4 „Fake native → error" (kontrakt webu)

Každá schopnost, kterou web nemá, má web-implementaci, která **nezmlkne, ale
selže hlasitě a definovaně** (JS, žádné typy potřeba):

```js
// capabilities/web/push.js
export const push = {
  async register() {
    throw new NotAvailableOnWebError("push", {
      hint: "Push notifikace fungují jen v nainstalované appce.",
      cta: { label: "Získat appku", href: "/l/download" },
    });
  },
};
```

UI tuhle chybu chytá jednotně a ukáže **„jen v appce" prompt** s odkazem na store
(místo tichého no-op nebo rozbité obrazovky). Demo tím zároveň *inzeruje* nativní
hodnotu appky. Schopnosti s tímto režimem: **push, background sync, secure token
storage, share sheet, biometrika, lokální notifikace, souborový export.**

---

## 3. Napojení na jádro (LCL / runner / cz)

### 3.1 `core/` = JS ESM zrcadlo formátu

Jádro appky **nereimplementuje** sémantiku LCL od nuly — přenáší přesně to, co
už definuje `runner.py`/`cz`, jako **čisté ESM moduly bez závislostí**:

- **Parser/serializer** `CHECKLIST.md` (Meta, sekce, invarianty, položky, Deník,
  Nahlášené/Vyřešeno) — round-trip bezpečný.
- **Validace** identická s `runner.py --check`: `[x]` musí mít `proof:`, `[Q]`
  potřebuje `questions:`, Deník je append-only, ID nekolidují.
- **Operace** = 1:1 na `cz` příkazy: `add, done, block, ask, dispute, split,
  report, resolve, diary, sync, doctor, next, check`.

**Parita se vynucuje testem:** stejné fixtury jako `tests/test_proof_dialects.py`
poběží i proti JS parseru (golden soubory ve `vendor/czechlist`), spuštěné přes
**vestavěný `node:test`** (žádný Jest/Vitest). Když se jádro změní, oba musí padnout
stejně. To je invariant č. 1 celé appky.

### 3.2 Git jako backend (žádný vlastní server v MVP)

`CHECKLIST.md` + `CHECKLIST.md.log` žijí v gitu uživatele (GitHub/Gitea). App je
**git klient přes provider API**, ne databáze:

- čtení/zápis přes **GitHub API** (`gh` na CI, `fetch` z appky/Workeru),
- konflikt = git konflikt, řešený **lineární historií** (rebase/ff, viz
  `docs/GIT.md`) — appka nikdy nedělá merge commit,
- „kdo/co/proč" je v commitech a Deníku, ne v proprietární DB.

> **Pozn. k „bez dependencies":** plný git klient v prohlížeči (`isomorphic-git`)
> je dependency navíc — proto MVP jede přes **provider REST API + `fetch`**
> (nula dependencies). Lokální git klient je až kandidát na schválení, pokud se
> ukáže potřeba pravého offline gitu bez providera.

---

## 4. Co appka umí navíc oproti webu

Tři pilíře, které web nezvládne a kvůli kterým appka existuje.

### 4.1 Offline (local-first)

- **Zdroj pravdy lokálně:** poslední známý `CHECKLIST.md` v úložišti (Capacitor
  Preferences/Filesystem; na webu `IndexedDB` přes tenký vanilla wrapper).
  Editace se aplikují na lokální kopii okamžitě; UI nikdy nečeká na síť.
- **Sync fronta:** změny se řadí jako operace (`add/done/…`) a při připojení se
  přehrají do gitu jako commity (přes provider API). Offline→online je **replay**.
- **Konflikt:** když se vzdálený soubor mezitím pohnul, appka rebasne lokální
  operace; při skutečné kolizi obsahu položky eskaluje na uživatele (side-by-side
  diff), nikdy tiše nepřepíše.
- **Invariant:** appka je použitelná v letadle; sync je detail, ne podmínka.

### 4.2 Notifikace (relay přes Cloudflare Worker)

| Typ | Kdy | Kanál |
|---|---|---|
| **Zmínka (`@mention`)** | někdo tě zmíní v položce/deníku | push |
| **Delegace** | úkol ti byl přiřazen (`owner:` = ty) | push |
| **Kolo doběhlo** | runner loop skončil (hotovo / stop) | push + local |
| **Blocker na tvém úkolu** | `[!]` na položce, kterou vlastníš | push |
| **Otázka/spor čeká** | `[Q]`/`[D]` adresovaný tobě víc kol | push (digest) |

Doručení: **APNs** (iOS) + **FCM** (Android), přeposlané přes **Cloudflare Worker**
relay. Tok: GitHub webhook (push do repa) → CF Worker → APNs/FCM. Worker drží jen
mapování *device token ↔ repo/uživatel* (v KV/D1), **neukládá obsah** — čistý
„Data Not Collected" (§10.2). Lokální notifikace (kolo doběhlo na zařízení)
nepotřebují Worker vůbec.

### 4.3 Lidé: mentions + delegace

LCL má už dnes pojem vlastníka (`owner:`/`since:` u `[~]`) a autorství v Deníku.
Appka to povýší na sociální vrstvu:

- **`@mention`** v názvu položky, `notes:` nebo Deníku → parsuje se, vytvoří
  odkaz + notifikaci. Zmínění lidé se berou z přispěvatelů repa (provider API).
- **Delegace** = nastav `owner:` někomu jinému + volitelně `prio:` a `notes:`
  s kontextem (přesně „lead pod člověkem" z §5.6 SPECu, jen s tlačítkem).
  Delegovaný dostane push a položka se mu objeví v „Moje" filtru.
- **Pozvánka** `/join/<token>` (deep link) — přidá člověka jako přispěvatele.
  **Změna přístupových práv je citlivá operace** → vždy explicitní potvrzení
  uživatele, appka ji nikdy nedělá automaticky.

---

## 5. Editor checklistu — vylepšený markdown + emoji

### 5.1 Stavy → emoji (vizuální dialekt nad LCL)

LCL stavy zůstávají v souboru textové (`[x]`, `[Q]`…) — plná zpětná kompatibilita
s `runner.py`. Appka je jen **renderuje jako emoji** a nabízí emoji vstup, který
mapuje zpět na kanonický token:

| Token | Stav | Emoji | Vstup v editoru |
|---|---|---|---|
| `[ ]` | todo | ⬜ | prázdný |
| `[~]` | rozpracováno | 🔄 | swipe → „začít" |
| `[x]` | hotovo (proof) | ✅ | swipe → „hotovo" (vynutí proof!) |
| `[?]` | ověří člověk | 👀 | „hotovo, ale ověř" |
| `[!]` | blokováno | ⛔ | „blokuju" (vynutí blocker) |
| `[Q]` | otázka | ❓ | „nerozumím" |
| `[D]` | spor o zadání | ⚖️ | „zadání je špatně" |
| `[>]` | rozpadnuto | 🌳 | „rozbít na části" |
| `[-]` | zrušeno/sloučeno | 🗑️ | „zrušit" |

> Emoji jsou **prezentace**, ne úložiště. Uloží se vždy kanonický token, aby
> soubor prošel `runner.py --check` i v CI. (Volitelně `lang: cs-emoji` dialekt.)

### 5.2 Typy úkolů (emoji prefix v názvu)

```
🐛 oprava — 🚀 feature — 🧪 test — 📝 docs — 🔧 chore — 🎨 UI — 🔒 bezpečnost — ⚡ výkon
```

Čitelné v holém markdownu, strojově parsovatelné, filtr „ukaž jen 🐛" triviální.

### 5.3 Vylepšený markdown editor (vanilla)

- **Řádkový režim** místo raw textarea: každá položka je `<cz-item>` Web Component
  se stavem, proof polem, `depends-on`, `owner`, `notes` — pod kapotou pořád jen
  markdown (žádný lock-in).
- **Inline `proof:`** — „✅ hotovo" **vynutí proof** (nedovolí prázdný `[x]`, jak
  `cz done --proof`). Nabídne: příkaz+výstup, commit hash (LCL ho uznává), nebo
  foto/screenshot → artefakt.
- **`@` a `T-` autocomplete** — lidi z repa, existující ID pro `depends-on`
  (vlastní `<datalist>`/popover, žádná combobox knihovna).
- **Emoji picker** na stav i typ.
- **Živý lint** — červený podtrh na neplatný stav (zrcadlo `cz check`), inline.
- **Deník** = append-only feed dole; UI nedovolí editovat cizí/starší řádky.

---

## 6. Runner loop — spustit a hlavně sledovat

Zabíječská featura mobilu: **odpálit kolo a dívat se, jak jede.**

### 6.1 Kde loop běží

| Režim | Kde | Kdy |
|---|---|---|
| **Cloud** (default) | **GitHub Actions** spustí `runner.py` s agentem; **CF Worker** je trigger + stav | dlouhá kola, appka jen sleduje a notifikuje |
| **CF Worker krok** | Worker zavolá SDK pro jeden rychlý krok/draft | lehké operace na edge |
| **On-device** (pokročilé) | volání SDK přímo z appky | rychlý jeden krok, opt-in, tokeny na zařízení |

MVP = **Cloud**: appka → CF Worker → dispatch GH Actions workflow (`gh workflow
run` / API) → **streamuje postup** zpět (Worker čte stav/artefakty a tlačí do appky).

### 6.2 Live view kola

Sleduje se přes sidecar **`CHECKLIST.md.log`** (append-only, per-kolo) + diff souboru:

```
🟢 Kolo 7 · Agent #012 Sonnet 5
   ├─ audit posledního [x] … ✅ proof sedí
   ├─ vybráno: T-021 Rate-limit /login  🔒→🔄
   ├─ pracuje … (stream logu, když je k dispozici)
   ├─ ✅ T-021 hotovo — proof: `pytest -k rl → 3 passed`
   └─ round++ · commit `a1b2c3d`
```

- **timeline** kol s emoji stavy (`<cz-loop>` komponenta), tap → detail,
- **stop banner** při fail-fast: „⛔ Deadlock — čeká na tebe: T-016 (❓),
  T-020 (⚖️)" + tlačítka odpovědět/rozseknout přímo,
- **push** „kolo doběhlo" i když je appka zavřená (§4.2).

### 6.3 Ovládání

`▶️ spustit N kol` · `⏸️ pauza` · `⏹️ stop` · prahy (`--stall`, `--max-reopens`,
`--qd-patience`, `--consolidate-every`) jako posuvníky s rozumnými defaulty —
mapují na existující flagy `runner.py`.

---

## 7. Tokeny, SDK a integrace

### 7.1 Uložení tokenů (nikdy do gitu)

Tokeny **nikdy** nejdou do souboru ani commitu (invariant „žádný secret v gitu").

- **iOS Keychain** / **Android Keystore** (Capacitor secure-storage plugin),
- na webu (demo) **secure storage kapacita hodí `NotAvailableOnWebError`** → demo
  běží s omezenou/mock funkcí a řekne to,
- **OAuth secret exchange** (výměna code→token) běží na **CF Workeru**, aby
  client secret nebyl v appce.

Zadání tokenů = **citlivá operace**: appka jen poskytne pole a bezpečné úložiště;
hodnoty zadá uživatel sám, nikde se nelogují, neposílají jinam než na příslušné API.

### 7.2 Podporovaní agenti (runner backend)

| Poskytovatel | Jak | Poznámka |
|---|---|---|
| **Anthropic** | Claude Agent SDK / Messages API | primární |
| **OpenAI / Codex** | OpenAI SDK / codex CLI | druhý backend runneru |
| _(rozšiřitelné)_ | `runner.py --agent cmd --cmd "…"` | jakýkoli CLI agent přes stdin/stdout |

Runner je **model-agnostický** (prompt na stdin, soubor na stdout), takže appka
jen konfiguruje, který backend a token se pro dané kolo použije.

### 7.3 Integrace na provider (zatím GitHub, pak Gitea)

| Provider | Přístup | Stav |
|---|---|---|
| **GitHub** | REST/GraphQL + `gh`; **OAuth device flow** (secret exchange na CF Workeru) | **primární (MVP)** |
| **Gitea** | REST API (token) | druhá vlna, stejné rozhraní |
| GitLab | API | později |

Vstupní cesty z `docs/GIT.md` (Issues→úkoly, PR validovaný CI, přímá editace,
`cz`) appka zpřístupní jako tlačítka. Appka uživatele **nepřihlašuje heslem** ani
nevytváří účty (citlivé/zakázané operace) — jen OAuth device flow / provider token.

---

## 8. Landing + embedded demo

### 8.1 Cíle landingu (`czechlist.fakan.cz`, na CF Pages/Worker)

1. **Rychlý popis** — „jeden soubor, co si píše a kontroluje sám" (30 s).
2. **Odkazy na story** — proč vzniklo, ratchet, blbuvzdornost (`README`, `SPEC`,
   `PITCH`, blog).
3. **Živé demo** — embedded web app appky v **rámečku mobilu** (viewport brackets).
4. **Get the app** — App Store / Play odkazy (+ QR).

Landing je **statické HTML + CSS + trocha JS** — žádný build, deploy přes wrangler.

### 8.2 Viewport bracket rámeček (čisté CSS/SVG)

```
   ┌─  ─────────────  ─┐      ← rohové brackets (ne plný bezel, aby to dýchalo)
   │  ╭───────────────╮ │
   │  │  czechlist    │ │
   │  │  ✅ T-014 …    │ │     ← uvnitř: stejný web build appky (demo mód)
   │  │  🔄 T-021 …    │ │
   │  │  ❓ T-016 …    │ │
   │  ╰───────────────╯ │
   └─  ─────────────  ─┘
```

- rámeček je **čistě CSS/SVG** (žádný obrázek zařízení), responzivní, light/dark,
  respektuje `env(safe-area-inset-*)` — „co Capacitor viewport dovolí",
- uvnitř běží **stejné statické ESM soubory** jako appka, v „demo módu"
  (mock repo, žádné reálné tokeny),
- **nativní tlačítka schválně selžou** s „jen v appce" (§2.4) — demo tím
  přirozeně vede k downloadu a nelže o tom, co web umí.

### 8.3 Demo mód

Předpřipravený `CHECKLIST.md` → uživatel si osahá editor, stavy, rozpad, loop
timeline bez přihlášení. „Spustit kolo" v demu přehraje **nahranou** deterministickou
sekvenci (bez tokenů), aby fungovalo i offline.

---

## 9. Build, signing a CI/CD

### 9.1 Přehled

```mermaid
flowchart LR
  DEV[push do czechlist-app] --> GH{GitHub Actions}
  GH -->|e2e.yml| E2E[Playwright: editor · deep link · fake-native → error]
  GH -->|android.yml| A[Gradle bundle + Play App Signing<br/>→ .aab → Play Console]
  GH -->|ios-trigger.yml| BR[bridge: App Store Connect API<br/>ciBuildRuns.start]
  BR --> XC[Xcode Cloud workflow<br/>test + build + managed signing]
  XC --> TF[TestFlight / App Store]
  GH -->|web.yml| WR[wrangler deploy<br/>landing + demo + Workers + .well-known]
  WR --> CF[czechlist.fakan.cz]
```

### 9.2 iOS — Xcode Cloud (managed „auto-signing")

- **Xcode Cloud** dělá build i **automatické (cloud) podepisování** — žádné ruční
  certy/profily v CI. Xcode → Product → Xcode Cloud → workflow „Test + Archive".
- **Trigger z GitHubu** („bridge/trigger" ze zadání): GH Action zavolá
  **App Store Connect API** `POST /v1/ciBuildRuns` s referencí na workflow — push/
  tag na GitHubu spustí Xcode Cloud build i test. Auth přes **App Store Connect
  API key** (issuerId + keyId + .p8) jako GH secret. Trigger skript je **vanilla
  Node, bez deps** (JWT podpis ručně přes `node:crypto`).

```yaml
# .github/workflows/ios-trigger.yml (náčrt)
name: iOS via Xcode Cloud
on: { push: { tags: ["v*"] } }
jobs:
  trigger:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - name: Start Xcode Cloud build
        env:
          ASC_KEY_ID: ${{ secrets.ASC_KEY_ID }}
          ASC_ISSUER_ID: ${{ secrets.ASC_ISSUER_ID }}
          ASC_PRIVATE_KEY: ${{ secrets.ASC_PRIVATE_KEY }}   # .p8 base64
        run: node scripts/start-xcode-cloud.mjs   # node:crypto JWT → POST /v1/ciBuildRuns
```

- **Záloha:** `fastlane match`+`gym`, pokud bys chtěl buildit i mimo Xcode Cloud.
  (fastlane je Ruby, ne npm — nezasahuje do „minimum npm deps".) Doporučení:
  **primárně Xcode Cloud.**

### 9.3 Android — GitHub Actions + Play App Signing

```yaml
# .github/workflows/android.yml (náčrt)
name: Android
on: { push: { tags: ["v*"] } }
jobs:
  build:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with: { submodules: true }
      - uses: actions/setup-java@v4
        with: { distribution: temurin, java-version: "17" }
      - run: npm ci && npx cap sync android         # jen devDeps: capacitor CLI
      - name: Decode upload keystore
        run: echo "$UPLOAD_KEYSTORE_B64" | base64 -d > mobile/android/upload.jks
        env: { UPLOAD_KEYSTORE_B64: "${{ secrets.UPLOAD_KEYSTORE_B64 }}" }
      - run: ./gradlew bundleRelease                 # podepíše upload keyem
      - name: Upload to Play (internal)
        run: |
          gh api ...   # nebo minimalní vanilla uploader; žádná těžká GH action, dokud neschválíš
```

> Pozn.: hotové „upload to Play" GH actions třetích stran jsou **dependency ke
> schválení**. Do té doby uploaduje vanilla skript přes Google Play Developer API
> (`node:crypto` JWT), stejný vzor jako Xcode Cloud trigger.

### 9.4 Web + Workers (Cloudflare, `wrangler`)

`web.yml` → `wrangler deploy` pro landing (Pages/Worker), demo assety, Workery
(`oauth`, `push`, `trigger`) a `.well-known/` (AASA + assetlinks). Po deployi
**smoke test**, že AASA má `Content-Type: application/json` a nevrací redirect.

### 9.5 E2E (Playwright)

`e2e.yml` běží před buildy: nastartuje app shell (statické soubory přes `wrangler
dev` nebo `python3 -m http.server`) a ověří: editor vynutí proof, deep linky
routují, **fake-native volání skončí `NotAvailableOnWebError`**, loop timeline se
vykreslí z mock logu. Playwright je jediná těžší devDependency — schválená (§0.5).

### 9.6 Verzování a release

**Tag `vX.Y.Z`** je jediný spouštěč release buildů (iOS trigger + Android + web).
`version` v Meta checklistu appky se bumpuje jako u jádra.

---

## 10. Store prezentace a pitch

### 10.1 Positioning (jedna věta)

> **czechlist** — checklist, který si píše a kontroluje sám. Úkol je hotový, jen
> když to dokáže; AI i lidé se střídají ve smyčce a nic se neztratí.

### 10.2 App Store / Play listing

- **Název:** czechlist — Living Checklist · **Podtitul:** Úkoly s důkazem. Pro lidi i AI.
- **Screenshoty (5–6):** editor s emoji stavy · loop timeline · rozpad (🌳) ·
  delegace + mention · offline odznak · proof/commit.
- **Keywords:** checklist, todo, markdown, AI agent, git, tasks, proof, teamwork.
- **Kategorie:** Productivity.
- **Privacy:** data v gitu uživatele; tokeny lokálně v Keychain/Keystore; push
  relay neukládá obsah → cíl **„Data Not Collected"**.

### 10.3 Pitch web (rozšíření `PITCH.md`)

problém (rozjetá práce, AI bez paměti) → řešení (jeden soubor + smyčka + důkaz) →
**demo v rámečku** → „proč appka" (offline, notifikace, lidi) → CTA. Odkazy na
story: `README`, `SPEC`, `docs/design/PITCH.md`.

---

## 11. Rizika a otevřené otázky

| Riziko / otázka | Dopad | Ošetření |
|---|---|---|
| **Parita JS jádra vs `runner.py`** rozjede | appka a CI si protiřečí | golden testy (`node:test`) proti sdíleným fixturám; jádro submodule (§3.1) |
| **Bez bundleru → hodně ESM requestů** | pomalý první load | HTTP/2 (CF), `<link rel=modulepreload>`, malý počet modulů; případně `importmap` |
| **Git bez klienta v prohlížeči** | omezené pravé offline | MVP přes provider API; `isomorphic-git` až ke schválení, pokud bude nutný |
| **Xcode Cloud vyžaduje macOS/Xcode projekt** | nelze z Linux CI | Capacitor generuje `ios/`; Xcode Cloud čte přímo, GH jen triggeruje |
| **Push relay = běžící Worker** | „Data Not Collected" ohroženo | Worker drží jen token↔repo mapu (KV/D1), žádný obsah |
| **App Links fingerprint** (upload vs Play cert) | deep linky nefungují z produkce | do `assetlinks.json` **Play App Signing** SHA-256 |
| **Capacitor táhne vlastní deps** | „minimum deps" pod tlakem | Capacitor je schválený shell; jeho pluginy bereme jen nutné, po jednom |
| **Emoji dialekt vs `--check`** | CI padne na emoji souboru | default: kanonické tokeny; emoji jen render (§5.1) |
| Který provider po GitHubu | scope | Gitea 2. vlna, rozhraní připravené |

---

## 12. Postup (fáze) — a řízení přes czechlist sám (dogfooding)

Appka se od začátku vede **vlastním `CHECKLIST.md`** (LCL řídí stavbu LCL appky):

| Fáze | Obsah | „Hotovo" znamená |
|---|---|---|
| **F0 · Skeleton** | `czechlist-app` repo, layout, submodule jádra, prázdný Capacitor build, Playwright smoke | `npm ci` (jen schválené devDeps) projde, prázdný build na iOS i Android |
| **F1 · Jádro** | `core/` JS ESM: parser + model + operace + **golden testy** (`node:test`) | JS parita s `runner.py --check` na sdílených fixturách |
| **F2 · Editor** | `<cz-item>`/`<cz-editor>` Web Components, emoji stavy/typy, vynucený proof, živý lint | ruční editace checklistu = validní soubor v gitu (ověřeno Playwrightem) |
| **F3 · Git backend** | GitHub OAuth device flow (secret exchange na CF Workeru), čtení/zápis `CHECKLIST.md` | commit z appky projde CI (`--check`) |
| **F4 · Loop viewer** | spustit N kol (CF Worker → GH Actions), timeline z `.md.log`, stop bannery | kolo odpálené z mobilu doběhne a je vidět |
| **F5 · Native+** | offline úložiště, push relay (mention/delegace/kolo), secure tokens | funguje v letadle; push dorazí zavřené appce |
| **F6 · Landing/demo** | rámeček mobilu, embedded demo, fake-native→error, store odkazy | demo běží na `czechlist.fakan.cz` (CF), native tlačítka hlásí „jen v appce" |
| **F7 · Store** | Xcode Cloud + Android CI zelené, listing, privacy, TestFlight/internal | build ze storu otevře universal link, App Links ověřené |

Každá fáze = sekce v `CHECKLIST.md` appky s `Definition of Done`; „hotovo" má
`proof` (běžící build, zelené CI, ověřený deep link, Playwright zelený).
Fail-fast platí i tady. **Nová dependency uvnitř kterékoli fáze = `[Q]` na tebe,
ne tichý `npm i`** (§0.5).

---

## Příloha A — namapování na existující jádro

| Prvek appky | Zrcadlo v jádru |
|---|---|
| operace editoru | `cz add/done/block/ask/dispute/split/report/resolve/diary` |
| živý lint | `runner.py --check` / `cz check` |
| loop viewer | `runner.py` smyčka + `CHECKLIST.md.log` |
| stavy/emoji | stavové tokeny z SPEC §4 |
| import projektu | `cz sync` / `cz doctor` |
| tokeny | `.env.local` konvence → Keychain/Keystore + CF secret |
| provider vstupy | `docs/GIT.md` (Issues, PR+CI, přímá editace, `cz`) |

## Příloha B — dependency whitelist (živý)

Schválené (bez dalšího ptaní): **Capacitor** (core + nutné oficiální pluginy),
**Cloudflare Workers** + `wrangler`, **Playwright** (dev), **`gh`** (systémový),
**`czechlist`** (submodule). Runtime web: **nula** npm balíků.

Čeká na schválení (příklady, které se typicky nabídnou): markdown renderer,
`isomorphic-git`, upload-to-Play action, jakýkoli UI/CSS/utility balík. Každý
přijde jako `[Q]` s odůvodněním dle §0.5.
