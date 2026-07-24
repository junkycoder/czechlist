# Czechlist Spec Addendum — Linked Umbrella `[>↑]`

**Status:** návrh k zařazení do czechlist core
**Verze:** 1.0-draft
**Týká se:** gramatika `CHECKLIST.md`, parser, validátor, `cz` CLI, `runner.py`
**Původ:** koncept vznikl v mblue, navrhován k přenosu do czechlist core

---

## 1. Motivace

Stávající marker `[>]` (*rozpadnuto na děti*) rozpadá úkol na pod-úkoly **inline** — vnořeným seznamem ve stejném souboru. U velkých úkolů to hlavní `CHECKLIST.md` nafukuje a znesnadňuje samostatnou práci na jedné větvi (samostatný audit, historie, ownership, běh smyčky).

**Linked umbrella** `[>↑]` řeší totéž delegováním: úkol je „deštník", jehož detailní pod-checklist žije v **samostatném souboru** `czechlist/T-xxx.md`. Kořenový soubor zůstává přehledný a projekt se skládá ze stromu propojených Czechlist dokumentů.

---

## 2. Definice markeru

```
[>↑]   linked umbrella — děti tohoto úkolu jsou v samostatném souboru czechlist/<id>.md
```

Zařazuje se do sady stavových markerů vedle `[>]`:

| Marker | Význam |
|--------|--------|
| `[>]`  | rozpadnuto na děti **inline** (vnořený seznam v témže souboru) |
| `[>↑]` | rozpadnuto na děti **v odkazovaném souboru** `czechlist/<id>.md` |

`[>↑]` je sémanticky varianta `[>]`: obojí znamená „tento úkol je agregát pod-úkolů". Liší se pouze tím, **kde** ty pod-úkoly leží.

> **Notace glyfu:** pracovní zápis je `[>↑]` (znak `>` následovaný `↑`, U+2191). Přesný glyf je předmětem finálního odsouhlasení; parser MUSÍ přijmout přesně odsouhlasenou sekvenci a odmítnout neznámé varianty jako chybu.

---

## 3. Rozlišení cesty (path resolution)

Pro úkol s markerem `[>↑]` a identifikátorem `id` je cílový soubor:

```
czechlist/<id>.md
```

Příklad: úkol s `id = T-020` →

```
czechlist/T-020.md
```

Pravidla:

1. **`id` je povinné.** Úkol s `[>↑]` bez `id` je **chyba** (nelze odvodit cílový soubor).
2. **`id` se použije verbatim**, včetně velikosti písmen a interpunkce (`T-020` → `T-020.md`), žádná transformace na malá písmena ani přejmenování.
3. Soubor je **plochý**: přímo `czechlist/<id>.md`, nikoli `czechlist/<id>/CZECHLIST.md`.
4. Cesta je **relativní ke kořeni projektu** — adresáři kořenového `CHECKLIST.md`. Adresář `czechlist/` je sourozencem kořenového `CHECKLIST.md`.
5. Cílový soubor je **plnohodnotný Czechlist dokument** (vlastní hlavička `lang:`, sekce, úkoly, a smí obsahovat další `[>↑]` → strom napříč soubory).

---

## 4. Chování a sémantika

### 4.1 Vztah k `proof:`

`[>↑]` je agregát, ne list. Nevyžaduje vlastní `proof:` — „důkazem" hotovosti je stav dětí v odkazovaném souboru. Doporučené metapole:

- `notes:` může uvádět odkaz na cílový soubor pro čitelnost (`notes: detail v czechlist/T-020.md`).

### 4.2 Rollup (souhrn stavu)

Nástroj (view, `cz report`) MŮŽE u `[>↑]` úkolu zobrazit agregovaný stav z cílového souboru (% hotovo, počet `[!]`/`[Q]`). Rollup je **odvozená hodnota**, nikoli součást formátu — do `CHECKLIST.md` se nezapisuje (aby nevznikala nekonzistentní cache). Pokud se přesto cachuje, MUSÍ být jasně označena jako generovaná.

### 4.3 Převod `[>]` ↔ `[>↑]`

- `[>]` → `[>↑]`: inline děti se přesunou do nového `czechlist/<id>.md`, v rodiči zůstane jen úkol s markerem `[>↑]`.
- `[>↑]` → `[>]`: obsah cílového souboru se vloží jako inline vnořený seznam a soubor se odstraní/archivuje.

---

## 5. Pravidla pro parser a validátor

1. **Rozpoznání:** parser přijme `[>↑]` jako platný stavový marker rovnocenný ostatním.
2. **Povinné `id`:** `[>↑]` bez `id` → chyba `E-UMBRELLA-NO-ID`.
3. **Existence cíle:** chybějící `czechlist/<id>.md` → **varování** `W-UMBRELLA-MISSING` (ne chyba; kořen se stále validně zpracuje).
4. **Cykly a hloubka:** graf odkazů MUSÍ být bez cyklů; detekovaný cyklus → chyba `E-UMBRELLA-CYCLE`. Doporučen konfigurovatelný limit hloubky rekurze.
5. **Líné načítání:** cílové soubory se nenačítají rekurzivně předem; jen na vyžádání (drill-down, `cz report --deep`).
6. **Forward-compat:** neznámé markery/pole se zachovávají beze změny (round-trip), nezahazují se.

### Chybové/varovné kódy (návrh)

```
E-UMBRELLA-NO-ID     [>↑] úkol nemá id
E-UMBRELLA-CYCLE     cyklický odkaz mezi soubory
W-UMBRELLA-MISSING   czechlist/<id>.md neexistuje
```

---

## 6. Dopad na `cz` CLI a `runner.py`

- **`cz`:** akce pro založení linked umbrella (vytvoří `czechlist/<id>.md` ze šablony a nastaví marker), pro drill-down a pro `report --deep` s rollupem přes soubory.
- **`runner.py`:** při auditu/ratchetu bere `[>↑]` jako hranici — kolo smyčky může běžet nad kořenem i nad konkrétním `czechlist/<id>.md` samostatně; hotovost deštníku se odvozuje ze stavu dětí v cílovém souboru.
- **Sidecar `CHECKLIST.md.log`:** každý checklist soubor má vlastní sidecar (`czechlist/T-020.md.log`), aby audit stopy zůstaly u svého souboru.

---

## 7. Příklad

Kořenový `CHECKLIST.md`:

```
## Produkt
- [x] `T-014` Rate-limit na /login
  - proof: `pytest -k login_rl` → 3 passed
- [>↑] `T-020` Onboarding flow
  - notes: detail v czechlist/T-020.md
- [ ] `T-021` Reset hesla
  - depends-on: T-020
```

`czechlist/T-020.md`:

```
lang: cs
## Onboarding flow
- [x] `T-020.1` Uvítací obrazovka
  - proof: e2e `onboarding_welcome` → pass
- [~] `T-020.2` Průvodce prvním projektem
- [!] `T-020.3` E-mailové potvrzení
  - notes: čeká na SMTP kredencials
```

Rollup, který view/CLI odvodí pro `T-020`: 1 hotovo / 3, 1 blokátor.

---
---

# Addendum A — návrh úpravy § 3 (název tasku v názvu souboru)

**Status:** návrh mblue, není součástí specu výše
**Důvod:** Dan 21. 7. 2026 rozhodl, že název souboru má nést i název tasku
(`czechlist/T-019-uzivatele-u-projektu.md`), ne jen holé `id`.

## A.1 Proč to naráží na § 3.2

§ 3 stojí na tom, že cesta je **odvoditelná z `id`** — právě proto marker nepotřebuje
žádné doprovodné pole s cestou. Slug v názvu tu odvoditelnost ruší: z `T-019` nejde
spočítat `T-019-uzivatele-u-projektu.md`. Marker by tedy potřeboval pole s cestou,
což je přesně ten stav, kvůli kterému `[>↑]` vzniká.

## A.2 Navržená úprava

§ 3 se rozšiřuje tak, že cílový soubor je **první, který odpovídá jednomu ze vzorů**
(v tomto pořadí):

```
czechlist/<id>.md
czechlist/<id>-*.md
```

Tj. `T-019` najde `czechlist/T-019.md` i `czechlist/T-019-uzivatele-u-projektu.md`.
Cesta zůstává odvoditelná z `id`, marker zůstává bez doprovodného pole, název tasku
v souboru zůstává.

**Pozor na sourozence:** vzor `<id>-*` **nesmí** matchovat děti. `T-019-*` nesmí
chytit `T-019.1-*`, protože oddělovač dětí je tečka, ne pomlčka — to platí, dokud
budou ID dětí ve tvaru `T-019.1`. Kdyby se konvence ID dětí kdy změnila na pomlčku,
tenhle vzor se rozbije **tiše** (deštník by ukázal na dítě) a je potřeba ho změnit
zároveň.

## A.3 Nové chybové kódy

Rozlišení přes glob zavádí stav, který § 5 neřeší — víc souborů pro totéž `id`:

```
E-UMBRELLA-AMBIGUOUS   víc souborů odpovídá vzoru pro dané id
```

Bez toho by výběr závisel na pořadí výpisu adresáře, tedy na náhodě.

## A.4 Co tím mBlue nedodržuje

Dokud se addendum nezařadí do core, jsou soubory v `czechlist/` **odchylkou od § 3.2**.
Nástroj z core je při verbatim rozlišení nenajde a nahlásí `W-UMBRELLA-MISSING`.
