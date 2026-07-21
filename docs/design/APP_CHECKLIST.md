<!-- lcl:v1 -->
# czechlist-app — hybridní mobilní aplikace

<!--
  Toto je STARTOVNÍ CHECKLIST pro nové repo `czechlist-app`.
  Po založení repa se přesune do jeho kořene jako CHECKLIST.md a povede stavbu
  smyčkou (dogfooding). Návrh, ze kterého vychází: ../czechlist/docs/design/APP.md
  Stavy: [ ] todo · [~] rozpracováno(owner,since) · [x] hotovo(proof) ·
         [?] ověří člověk(verify) · [!] blokováno(blocker) · [Q] otázka(questions) ·
         [D] spor(dispute) · [>] rozpadnuto(split-into) · [-] zrušeno/sloučeno
  Pravidlo: [x] MUSÍ mít neprázdný proof. Radši [Q]/[D] než falešné [x].
-->

## Meta
- lang: cs
- version: 0.1.0
- round: 0
- next-id: T-025
- lock: none
- domains: [software]

---

## Nahlášené
<!-- Vstup shora. Píše jen člověk, může přijít i zvenku. 1 řádek = 1 hlášení. -->

## Vyřešeno
<!-- Údržbář sem píše, jak bylo hlášení vyřízeno a v jaké verzi. -->

---

## Sekce Z — Základ a omezení (dependency policy)
> **Popis:** Železná pravidla stacku. Platí pro všechny fáze a role.
> **Definition of Done:** projekt nikdy neporuší invarianty; nová dependency vždy přes `[Q]`.
> **Invarianty (neověřovat, platí trvale):**
> - INV-1 · Runtime web = pure HTML + vanilla JS (ESM). Žádný framework, žádný bundler. (schváleno člověkem R0)
> - INV-2 · Povolené deps: Capacitor (shell), Cloudflare Workers + wrangler, Playwright (dev), gh, czechlist (submodule). (R0)
> - INV-3 · Runtime web má NULA npm balíků. devDependencies jen ze seznamu INV-2. (R0)
> - INV-4 · Žádný secret v gitu (tokeny → Keychain/Keystore + CF secret; `.env.local` v .gitignore). (R0)
> - INV-5 · Nová dependency = `[Q]` s odůvodněním (co chybí, proč ne vanilla, velikost, licence). Nikdy tichý `npm i`. (R0)

- [ ] `T-001` App identita: bundleId/applicationId `cz.fakan.czechlist`
  - why: zrcadlo domény czechlist.fakan.cz, kotva pro deep linky
  - proof:
  - verify:
  - notes:

- [ ] `T-002` `.gitignore` + `.env.local.example` (žádný secret v gitu)
  - why: INV-4
  - depends-on: T-001
  - proof:
  - notes:

---

## Sekce F0 — Skeleton
> **Popis:** Prázdné, ale buildovatelné repo. Layout dle APP.md §2.2.
> **Definition of Done:** `npm ci` (jen schválené devDeps) projde; prázdný Capacitor build na iOS i Android; Playwright smoke zelený.
> **Invarianty (neověřovat, platí trvale):**
> - _(zatím žádné)_

- [ ] `T-003` Layout repa (core/ ui/ capabilities/ app/ landing/ workers/ mobile/ e2e/ vendor/ scripts/)
  - why: čistá struktura dle návrhu
  - depends-on: T-001
  - proof:
  - notes:

- [ ] `T-004` `czechlist` jako git submodule ve `vendor/czechlist`
  - why: parita formátu, žádný npm balík jádra
  - depends-on: T-003
  - proof:
  - notes:

- [ ] `T-005` Capacitor init (mobile/): iOS + Android prázdný projekt nad app/
  - why: nativní shell
  - depends-on: T-003
  - proof:
  - verify:
  - notes:

- [ ] `T-006` Playwright smoke: app shell se načte (statické ESM přes lokální server)
  - why: e2e základ, ověří že bez bundleru vše naimportuje
  - depends-on: T-003
  - proof:
  - notes:

---

## Sekce F1 — Jádro (core/)
> **Popis:** JS ESM zrcadlo LCL formátu (parser, model, operace). Bez závislostí.
> **Definition of Done:** JS parita s `runner.py --check` na sdílených fixturách.
> **Invarianty (neověřovat, platí trvale):**
> - _(zatím žádné)_

- [ ] `T-007` Parser/serializer CHECKLIST.md (round-trip bezpečný)
  - why: základ všeho; nesmí přeuspořádat, co nemá
  - depends-on: T-004
  - proof:
  - notes:

- [ ] `T-008` Validace (zrcadlo runner.py --check): [x]→proof, [Q]→questions, deník append-only
  - why: INV parita, invariant č.1 appky
  - depends-on: T-007
  - proof:
  - notes:

- [ ] `T-009` Operace = cz příkazy (add/done/block/ask/dispute/split/report/resolve/diary)
  - why: 1:1 s cz
  - depends-on: T-008
  - proof:
  - notes:

- [ ] `T-010` Golden testy (node:test) proti fixturám z vendor/czechlist
  - why: parita se vynucuje strojem
  - depends-on: T-009
  - proof:
  - notes:

---

## Sekce F2 — Editor
> **Popis:** Řádkový markdown editor z Web Components. Emoji stavy/typy, vynucený proof.
> **Definition of Done:** ruční editace = validní soubor v gitu (ověřeno Playwrightem).
> **Invarianty (neověřovat, platí trvale):**
> - _(zatím žádné)_

- [ ] `T-011` `<cz-item>` + `<cz-editor>` Web Components (žádný framework)
  - why: UI bez lock-inu
  - depends-on: T-007
  - proof:
  - notes:

- [ ] `T-012` Emoji render stavů + typů; ukládá kanonický token (projde --check)
  - why: prezentace ≠ úložiště (APP.md §5.1)
  - depends-on: T-011
  - proof:
  - notes:

- [ ] `T-013` Vynucený proof u „✅ hotovo" + živý lint (inline zrcadlo cz check)
  - why: [x] bez proof nesmí projít ani v UI
  - depends-on: T-012, T-008
  - proof:
  - notes:

---

## Sekce F3 — Git backend
> **Popis:** GitHub OAuth device flow (secret exchange na CF Workeru), čtení/zápis souboru.
> **Definition of Done:** commit z appky projde CI (`--check`).
> **Invarianty (neověřovat, platí trvale):**
> - _(zatím žádné)_

- [ ] `T-014` CF Worker: OAuth code→token exchange (client secret jen na edge)
  - why: secret nesmí do appky (INV-4)
  - depends-on: T-002
  - proof:
  - notes:

- [ ] `T-015` Čtení/zápis CHECKLIST.md přes GitHub API (fetch, nula deps)
  - why: git klient bez isomorphic-git v MVP
  - depends-on: T-014, T-009
  - proof:
  - notes:

---

## Sekce F4 — Loop viewer
> **Popis:** Spustit N kol (CF Worker → GH Actions) a hlavně SLEDOVAT (timeline z .md.log).
> **Definition of Done:** kolo odpálené z mobilu doběhne a je vidět; stop bannery fungují.
> **Invarianty (neověřovat, platí trvale):**
> - _(zatím žádné)_

- [ ] `T-016` CF Worker trigger: dispatch GH Actions workflow s runner.py
  - why: cloud runner (default režim)
  - depends-on: T-014
  - proof:
  - notes:

- [ ] `T-017` `<cz-loop>` timeline: čte CHECKLIST.md.log, emoji stavy kol
  - why: „hlavně sledovat"
  - depends-on: T-016, T-011
  - proof:
  - notes:

- [ ] `T-018` Stop bannery (deadlock/stagnace) + tlačítka odpovědět/rozseknout
  - why: fail-fast viditelný a akční
  - depends-on: T-017
  - proof:
  - notes:

---

## Sekce F5 — Native+
> **Popis:** Offline, notifikace (mention/delegace/kolo), secure tokens. To, co web nemá.
> **Definition of Done:** funguje v letadle; push dorazí zavřené appce.
> **Invarianty (neověřovat, platí trvale):**
> - _(zatím žádné)_

- [ ] `T-019` Offline local-first: lokální kopie + operační sync fronta (replay do gitu)
  - why: appka použitelná bez sítě
  - depends-on: T-015
  - proof:
  - notes:

- [ ] `T-020` Push relay (CF Worker + APNs/FCM): mention, delegace, kolo doběhlo
  - why: pilíř navíc oproti webu; Worker neukládá obsah
  - depends-on: T-016
  - proof:
  - notes:

- [ ] `T-021` Secure tokens (Keychain/Keystore); web varianta hodí NotAvailableOnWebError
  - why: fake-native→error kontrakt (INV-4)
  - depends-on: T-014
  - proof:
  - notes:

---

## Sekce F6 — Landing / demo
> **Popis:** czechlist.fakan.cz (CF): rámeček mobilu, embedded demo, fake-native→error, store odkazy.
> **Definition of Done:** demo běží na CF; nativní tlačítka hlásí „jen v appce".
> **Invarianty (neověřovat, platí trvale):**
> - _(zatím žádné)_

- [ ] `T-022` Viewport bracket rámeček (čisté CSS/SVG) + embedded demo appky (demo mód)
  - why: „mobil v rámečku", ukázka bez instalace
  - depends-on: T-011
  - proof:
  - notes:

- [ ] `T-023` `.well-known/` AASA + assetlinks.json servírované CF Workerem (deep linky)
  - why: „auto-signing" domény (APP.md §1)
  - depends-on: T-001, T-014
  - proof:
  - verify:
  - notes:

---

## Sekce F7 — Store
> **Popis:** Xcode Cloud (iOS) + GH Actions (Android) zelené, listing, TestFlight/internal.
> **Definition of Done:** build ze storu otevře universal link; App Links ověřené.
> **Invarianty (neověřovat, platí trvale):**
> - _(zatím žádné)_

- [ ] `T-024` CI: android.yml (Play App Signing) + ios-trigger.yml (bridge → Xcode Cloud) + web.yml (wrangler) + e2e.yml
  - why: auto-signing, bridge GH→Xcode Cloud, release na tag v*
  - depends-on: T-005, T-023
  - proof:
  - verify:
  - notes:

---

## Archiv
<!-- Sem konsolidace stěhuje [-] položky (sloučené / sbalené podstromy). -->

---

## Deník
<!-- VŽDY na konci. Lidský i agentní. Append-only. 1 řádek = 1 note. -->
Člověk Daniel Fakan Hromada: založeno z návrhu APP.md v0.2. Tvrdá pravidla: pure HTML + vanilla JS ESM, deps jen Cloudflare/Capacitor/Playwright/gh, zbytek přes `[Q]` ke schválení. Nové repo `czechlist-app`, czechlist jako submodule.
