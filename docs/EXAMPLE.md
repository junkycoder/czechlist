<!-- lcl:v1 -->
# Chytrá zásuvka (firmware + deska) — ukázka po 6 kolech

<!-- Ukázka jak soubor vypadá „za běhu": SW i HW sekce, dozrálé invarianty,
     různé stavy položek, důkazy i verify-postupy, a log. -->

## Meta
- lang: cs
- version: 0.3.0
- round: 6
- next-id: T-018
- lock: none
- domains: [software, hardware]

---

## Nahlášené
- Po výpadku Wi-Fi se občas nespáruje MQTT, dokud nerestartuju. (bug, od uživatele)

## Vyřešeno
- „Reconnect po výpadku" → opraveno ve v0.3.0, viz T-011. (Údržbář)

---

## Firmware — MQTT klient
> **Popis:** ESP32, publikuje stav a přijímá povely přes MQTT. Kód v `fw/mqtt/`.
> **Definition of Done:** reconnect přežije výpadek brokera; žádný secret v binárce.
> **Invarianty (neověřovat, platí trvale):**
> - INV-1 · Wi-Fi/MQTT credentials jdou jen z NVS, ne z kódu. (R4, důkaz T-005, hlídá `grep`-test v CI)
> - INV-2 · Firmware build je reprodukovatelný (pinned toolchain). (R5, CI job `build-fw`)

- [x] `T-011` Auto-reconnect na broker s exponenciálním backoff
  - why: síť občas vypadne, zásuvka nesmí zůstat hluchá
  - depends-on: —
  - proof: `pytest tests/test_reconnect.py` → 5 passed; log: 3 pokusy 1s/2s/4s
  - verify:
  - notes: reopen v R6 — první verze neměla strop backoffu a rostla do nekonečna;
    přidán cap 60 s. POZOR pro T-014/T-015: broker klient je async, publikuj přes
    `client.publish_nowait`, ne blokující volání.

- [~] `T-014` Publikovat spotřebu každých 10 s
  - why: měření pro uživatele
  - owner: Agent #007 Opus 4.8 (effort: high)
  - since: 2026-07-12T10:02Z
  - depends-on: T-012
  - proof:
  - verify:

- [ ] `T-015` OTA update podpis ověřený před zápisem
  - why: bezpečnost aktualizací
  - depends-on: T-011
  - proof:
  - verify:

- [Q] `T-016` Telemetrii posílat i na cloud
  - why: vzdálený dohled
  - questions:
    - Q1: Který endpoint/protokol? (MQTT bridge, HTTPS, MQTT nad TLS?)
    - Q2: Jak často a co přesně (jen spotřeba, nebo i stav relé a chyby)?
    - Q3: Kde jsou přihlašovací údaje ke cloudu — smí do NVS (viz INV-1)?
  - proof:

- [D] `T-017` Ukládat Wi-Fi heslo do kódu pro rychlejší boot
  - why: zrychlit připojení po resetu
  - dispute: koliduje s INV-1 (credentials jen z NVS) a je to bezpečnostní riziko.
    Návrh správného znění: „cache posledního AP v NVS", heslo zůstává v NVS.
  - proof:

---

## Deska (HW) — napájení a relé
> **Popis:** Spínání 230 V přes relé, izolovaná napájecí část. Návrh v `hw/rev-b/`.
> **Definition of Done:** izolační mezera ≥ 8 mm; relé spíná do 10 ms.
> **Invarianty (neověřovat, platí trvale):**
> - INV-3 · Logická část běží na 3V3 z izolovaného DC-DC. (fyzikální danost rev-B)

- [?] `T-009` Izolační vzdálenost mezi 230 V a NN částí ≥ 8 mm
  - why: bezpečnost, norma
  - depends-on: —
  - proof:
  - verify: změř posuvným měřítkem mezeru mezi relé piny a NN cestou na rev-B;
    potvrď na foto do `hw/rev-b/photos/creepage.jpg`. (agent neumí fyzicky změřit)

- [!] `T-013` Relé sepne do 10 ms od povelu
  - why: svižná odezva
  - depends-on: T-011
  - blocker: chybí osciloskop; čeká na lab dne 2026-07-14
  - proof:
  - verify: změř osciloskopem zpoždění GPIO→kontakt relé, ulož capture.

---

<!-- Strojový Log je v sidecar souboru vedle tohoto (CHECKLIST.md.log), např.:
     - R6 · agent-a · 2026-07-12T09:55Z · REOPEN T-010 · done T-011 · added T-015
     - R6 · #007 Opus 4.8 · 2026-07-12T10:02Z · added T-016,T-017
     V samotném checklistu je jen lidský Deník níže. -->

## Deník
Agent #007 Opus 4.8 Claude: reopen `T-011` — backoff neměl strop, rostl donekonečna. Přidán cap 60 s a test.
Člověk Daniel Fakan Hromada: dík. **Bezpečnost první** — `T-009` (izolace 230 V) beru na sebe, změřím to ručně.
Agent #007 Opus 4.8 Claude: `T-017` (čokoláda… teda secret v kódu) je `[D]` — koliduje s INV-1. Návrh v položce.
Člověk Daniel Fakan Hromada: souhlas, ať to jde přes NVS. Cloud detaily k `T-016` dodám zítra.
