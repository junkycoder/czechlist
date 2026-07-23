# Living Checklist Loop (LCL) — návrhový dokument

Verze 1.0 · univerzální (nezávislé na runtime) · doména: software i hardware

---

## 1. Myšlenka v jedné větě

Jeden markdownový soubor je jediný zdroj pravdy. Popisuje, co musí výsledek
splňovat. Agenti (i lidé) na něm pracují ve **smyčce**: každé kolo jeden agent
zkontroluje předchozí práci, vezme první nehotový úkol, splní ho a **zapíše
důkaz**. Soubor v čase roste; ověřené samozřejmosti se „povyšují" do popisu
sekce, aby je už nikdo znovu neověřoval.

Cíl: rozvíjet SW i navrhovat HW pomocí jednoho rostoucího souboru požadavků,
který drží kontext a paměť projektu nezávisle na tom, který agent zrovna běží.

---

## 2. Proč to funguje pro SW i HW zároveň

Mechanismus nezná pojmy „kód" ani „součástka". Zná jen tři věci:

1. **Položku** — něco, co musí platit o výsledku.
2. **Důkaz** — pozorovatelný fakt, že to platí.
3. **Postup ověření** — jak si důkaz vyrobit, když to agent neumí sám.

U softwaru je důkaz typicky výstup testu, hash commitu, log CI. U hardwaru je to
foto osazené desky, naměřená hodnota, screenshot z osciloskopu nebo věta
„člověk ověřil dne …". Formát je stejný, mění se jen obsah pole `proof`.

---

## 3. Anatomie souboru

Soubor má tyto bloky: **hlavičku (Meta)**, **vstup shora** (`## Nahlášené` +
`## Vyřešeno`), **sekce** s **položkami**, a lidský **deník** (na úplném konci).
Strojový **log** v souboru NENÍ — žije „bokem" jako sidecar soubor (§3.4).

### 3.1 Meta hlavička

```markdown
<!-- lcl:v1 -->
# <Název projektu>

## Meta
- lang: cs                # jazyk/varianta dokumentu — hlavní metadatum
- version: 0.4.0          # verze projektu/checklistu (semver), roste s vydáními
- round: 7                # číslo aktuálního kola
- next-id: T-021          # další volné ID položky
- lock: none              # none | T-014@#007 (číslo běhu, který drží claim)
- domains: [software, hardware]
- homepage: https://…     # volitelné: web projektu (odkaz „ven“ pro lidi)
```

`lang` je **hlavní metadatum**: v jakém jazyce (a hlasu) je soubor psaný —
položky, popisy, deník. Není to jen ISO kód (`cs`, `en`); může to být i **vlastní
varianta** — dialekt nebo osobní styl (`cs-hantec`, `plzeňsky`, „firemní hantýrka").
Dokument tím **nese identitu svých lidských tvůrců** — jejich hlas, slang, tón.
Agent do něj píše v tomtéž jazyce/hlasu. Kanonická verze má jeden `lang`; překlady
žijí zvlášť (viz repo `docs/BRIEF.md` + `docs/lang/`). `round` a `next-id` udržuje
runner, aby ID nekolidovala a šla dohledat historie. `lock` je konvence proti
souběhu (viz §7). `homepage` je **volitelný** odkaz na web projektu — jediné pole
mířící ven z repozitáře; klienti (appka, web) ho ukazují jako „projekt žije tady".

**Popis projektu se nikam nepřidává** — je to **próza hned pod `# Nadpisem`**, přesně
jako u README. Kdo potřebuje titulek a popis (repo stránka, náhled, sdílení), bere je
odtud. Meta je **provozní stav** (`lock`, `round`, `next-id`), ne výkladní skříň:
míchat do ní marketing znamená ukazovat lidem `round: 5` — a naopak skládat promo
z pracovní hlavičky je stejná chyba z druhé strany.

### 3.2 Sekce = modul / oblast

Nadpis `##` (nebo hlubší) dělí soubor na sekce. Každá sekce nese **popis pro
lidi i agenty** a — a v tom je jádro — **invarianty**, tedy povýšené checky,
které se považují za trvale platné a znovu se neověřují.

```markdown
## Autentizace
> **Popis:** Přihlašování a správa relací. Vlastní modul `auth/`.
> **Definition of Done:** každý endpoint vrací 401 bez tokenu; hesla nikdy v logu.
> **Invarianty (neověřovat, platí trvale):**
> - INV-1 · Hesla se hashují argon2id. (povýšeno v R4, důkaz: T-006)
> - INV-2 · Žádný secret není v gitu. (povýšeno v R5, gitleaks v CI)
```

Invariant je „check, který dozrál". Agent ho bere jako axiom sekce a nemusí ho
každé kolo znovu prokazovat — tím se šetří práce, kterou by jinak dělal pořád
dokola.

### 3.3 Položka = jeden požadavek

```markdown
- [ ] `T-014` Rate-limit na /login
  - why: ochrana proti brute-force
  - depends-on: T-006
  - proof:
  - verify:
  - notes:
```

Pole:

| pole | kdo vyplní | význam |
|------|-----------|--------|
| stavový box `[ ]` | agent/člověk | viz §4 |
| `` `T-014` `` | runner | stabilní ID pro odkazy a log |
| krátký název | autor | jednou větou co má platit |
| `why:` | autor | proč to chceme (kontext pro další agenty) |
| `depends-on:` | autor/agent | ID, která musí být hotová dřív |
| `proof:` | agent po dokončení | pozorovatelný důkaz splnění |
| `verify:` | agent | jak ověřit, když `proof` nejde vyrobit strojově |
| `notes:` | agent při auditu/práci | co jsem zjistil, co má vědět další agent (viz §5.1) |
| `parent:` | agent při rozpadu | ID nadřazené položky (dítě ve stromu, viz §5.4) |
| `split-into:` | agent při rozpadu | ID dětí, na které se položka rozpadla (jen u `[>]`) |
| `related:` | kdokoli | měkké odkazy na příbuzné položky (nezávislost, jen kontext) |
| `prio:` | řadič / člověk | volitelná priorita `P0`/`P1`/`P2` (default P2), pomůcka pro řadiče (viz §5.5) |
| `parallel-with:` | paralelizér | vůči čemu smí položka běžet **souběžně**: `any` / `T-0xx` / typ/sekce. Bez pole = serial (default). Nese stopu `(důvod, R<n>)` (viz §5.9) |
| `local-ok:` | paralelizér | doloženo, že úkol lze delegovat na **lokální runtime** (mechanická práce: překlad, formátování, dlouhý průchod). Hodnota = důkaz. Bez pole = jede placený model (viz §3.7) |

### 3.4 Log — sidecar, mimo checklist

Strojový log **není v checklistu**. „Bokem" znamená doslova: je to **samostatný
soubor** vedle checklistu (`CHECKLIST.md.log`), který **píše runner**, ne agent.
Kdyby byl uvnitř, soubor by zbytečně bobtnal a člověk by ho pořád scrolloval —
přitom ho čte málokdo. V checklistu tak zůstává jen lidský Deník (§3.5).

```
# CHECKLIST.md.log  (append-only, strojově odvozené z diffu kol)
- R6 · #007 Opus 4.8 · 2026-07-12T10:04Z · REOPEN T-010 · done T-011
- R7 · #008 Sonnet 5 · 2026-07-12T10:20Z · split T-014 · added T-021,T-022
```

Runner ho po každém přijatém kole doplní (a commitne spolu s checklistem). Slouží
i k detekci thrashe (kolikrát se co reopenovalo). Je strojový a stručný; **kdo,
co a proč** vlastními slovy patří do Deníku.

### 3.5 Deník (jeden pro lidi i agenty)

Vedle strojového Logu má soubor jeden **prostý deník** na úplném konci, pod
`## Deník`. Píšou do něj **všichni — lidé i agenti**: dojmy, proč se něco udělalo,
odkazy, upozornění. Volnější a lidštější než Log.

Pravidla:

- **Vždy na úplném konci souboru**, pod `## Deník`.
- **Jeden řádek = jedna poznámka**, formát `Autor: text`.
- **Text je markdown** — zvýraznění, `kód`, [odkazy](…) povolené.
- **Append-only** jako Log: nepřepisuj cizí řádky, jen přidávej na konec.
- **Autor** je jeden ze dvou typů — viz §3.7.

```markdown
## Deník
Agent #007 Opus 4.8 (effort: high): rozbil jsem `T-014` — bylo to na tři moduly.
Člověk Daniel Fakan Hromada: souhlas, ale **prioritně** nejdřív login. Řadiči, nahoru.
Agent #012 Sonnet 5 (effort: low): reopen `T-011`, backoff neměl strop. Opraveno.
```

Rozdíl proti `## Log`: Log je strojový, strukturovaný, per-kolo, „bokem"; Deník je
lidský, volný, sdílený — **kdo, co a proč** vlastními slovy.

### 3.6 Nahlášené a Vyřešeno (lidský vstup shora)

Úplně nahoře souboru (hned pod Meta, **na očích**) jsou dvě sekce pro vstup od
lidí — protiklad Deníku, který je úplně dole.

**`## Nahlášené`** — feedback, bug report nebo nápad. Píše ji **člověk** (smí přijít
**i zvenku** — od někoho, kdo v projektu nedělá, proto se autor neuvádí povinně) —
a jako výjimka **Synchronizátor**, když najde riskantní drift codebase (§5.7). Když
tu něco je, má to **prioritu** a je to vidět. Jeden řádek = jedno hlášení.

```markdown
## Nahlášené
- Login občas spadne na 500 po vypršení tokenu. (bug)
- Šlo by přidat dávkování po gramech? (idea)
```

**`## Vyřešeno`** — hned pod Nahlášeným. Sem **Údržbář** (viz §5.4) zapisuje, jak
bylo hlášení vyřízeno a v jaké **verzi**. Propojuje hlášení s položkami/verzí.

```markdown
## Vyřešeno
- „Login 500 po tokenu" → opraveno ve v0.4.1, viz T-031. (Údržbář)
- „Dávkování po gramech" → přijato jako T-034, plán v0.5. (Údržbář)
```

Tok: člověk hodí hlášení do `## Nahlášené` → Údržbář ho přejme, založí/opraví
položky, po vyřízení přesune shrnutí do `## Vyřešeno` s verzí. Deníkový záznam,
který u toho vznikne, jde jako vždy úplně **na konec** do `## Deníku`.

---

### 3.7 Kdo je kdo — identita autora, `owner:` a `lock:`

Identita je v celém souboru **jedna a tatáž**, ať jde o Deník, `owner:` nebo `lock:`.

**Člověk** — `Člověk <jméno>`, např. `Člověk Daniel Fakan Hromada`.

Checklist má **jednoho autora a ownera**: člověka, který projekt vlastní. „Přihlášení"
je proto offline věc — nastavíš si jméno, nic víc. Žádné účty, hesla ani server; ten,
kdo drží soubor, je jeho vlastník. Jméno je **nepovinné** (bez něj se prostě píše
`Člověk`), ale když ho zadáš, drží se konvence: **maximálně tři jména, každé velkým
písmenem, tečka povolená kvůli titulům** (`Ing. Dan Hromada`, `Daniel Fakan Hromada`).
Není to validace kvůli validaci — jméno v Deníku čtou lidé i za rok.

**Agent** — `Agent #<číslo> <model> (<nastavení>)`, např.
`Agent #007 Opus 4.8 (effort: high)`.

**Přezdívka nestačí.** `owner: agent-b` neříká nic: neví se, co ten agent uměl, ani
za kolik. Identita agenta je **model a nastavení, se kterými běžel** — to je ta
informace, která má cenu:

- **Bez ní nejde měřit, který model na co stačil** — a bez toho měření nemůžeš
  routovat úkoly na levnější modely (§5.5), protože nevíš, co levný model utáhne.
  Historie souboru je jediné místo, kde ta data vznikají.
- **Reopen dostane smysl.** „`T-011` reopenován" je stížnost. „`T-011` zavřel
  #012 Sonnet 5 (effort: low), reopenoval #013 Opus 4.8" je **zjištění**: tenhle druh
  úkolu na levný model není.
- **Audit ví, čemu věřit.** Proof od modelu, který na tenhle typ položky opakovaně
  selhal, si zaslouží přísnější pohled.

`#<číslo>` je pořadové číslo běhu (drží ho ten, kdo kola pouští, §5). `lock:` nese
totéž číslo: `lock: T-014@#007`.

> Nastavení piš tak, jak reálně ovlivnilo běh (`effort`, `temperature`, `výřez`) —
> ne celý config. Cílem je, aby šlo o rok později říct: *tohle zvládl levný model,
> tohle ne.*

### Model-tier politika — který model na kterou roli

Z toho měření (§3.7 výše) plyne konkrétní politika: **nejdražší mozek jen tam, kde
je fakt potřeba; bulk grunt práce levně; kde je čas, šetři ještě víc.** Role není
jen režim kola — nese i **doporučený tier modelu**:

| tier | model (default) | kdo | proč |
|------|-----------------|-----|------|
| `top` | Opus 4.8 | **lead** + úkoly typu **epic** | nejvíc kapacity; vyvolává se vzácně (owner mluví, nebo epic chce vlastní flow) |
| `strong` | Fable 5 | **údržbové role** (čistič, řadič, synchronizátor, údržbář, paralelizér) | přetvářejí strom / plánují / audituje — musí být ostré, ale je jich málo a jsou efektivní/rychlé |
| `base` | Sonnet 5 | **běžné kolo** (Stavitel) | dělník, kterých je nejvíc — vyvážený poměr cena/výkon |
| `cheap` | Haiku 4.5 | Stavitel v **úsporném** režimu | noční/bezobslužný běh: je čas a храповик chytí chyby |
| `local` | lokální runtime (Ollama…) | úkoly s `local-ok:` | mechanická práce zdarma na vlastním stroji — per-úkol, ne per-role |

Žebřík je `top > strong > base > cheap`, a pod ním ještě `local` (zdarma). **Úsporný
režim** (`--economy`, typicky noční běh) srazí **jen Stavitele** o stupeň
(`base → cheap`) — údržbové role zůstávají ostré (`strong`), lead/epic vzácný `top`.
Speciální role se neekonomizují: je jich málo a špatný úklid/plán je dražší než
ušetřený token.

### Lokální delegace — co jde zdarma, jde zdarma

`local` není tier role, ale **cíl úkolu**. Spousta práce ve smyčce je **mechanická**
a nepotřebuje frontier model: **překlady** (`docs/lang/` z EN), **formátování**, dlouhé
deterministické **průchody**, lint-fix, hromadné přejmenování. Takové úkoly Paralelizér
**identifikuje a doloží** (`local-ok: <proof>`, např. `ollama run qwen2.5-coder → diff 0
vs. referenci`) a launcher je pak pustí na **lokálním runtime zdarma** místo placeného
modelu. Důkazní práh drží: bez doloženého lokálního běhu se neoznačuje (falešné
`local-ok` = tichý regres v překladu/formátu, který nikdo nechytí).

**Doporučené lokální runtime** (od nejsnazšího):

| runtime | pro koho | pozn. |
|---------|----------|-------|
| **Ollama** | default, „prostě funguje" | jeden příkaz, model zoo, OpenAI-kompat. API na `localhost:11434` |
| **llama.cpp** | max výkon / malá paměť | nejnižší vrstva, GGUF kvantizace, bez démona |
| **LM Studio** | kdo chce GUI | klik-a-běž, taky OpenAI-kompat. server |
| **vLLM** | dávkový průchod / server | vysoký throughput, když děláš stovky překladů naráz |

**Modely na mechanickou práci** (malé, rychlé, lokální): `qwen2.5-coder` (kód,
formát, lint-fix), `llama3.2` / `gemma2` (překlad, přepis textu). Cíl: co zvládne
3–8B model na tvém stroji, ať neplatí Haiku — a to se **měří** stejně jako tiery
(§3.7): když lokální model na typ úkolu opakovaně selže, ten typ `local-ok` ztratí.

**Runner jen DOPORUČÍ, nepřepíná.** Runner je model-agnostický (§Runner) — tier vloží
do výstupu kola (`model_for_role(role, economy)`), ale skutečné routování dělá **lead**:
je líný a drahý model drží, jen když s ním owner mluví; kolo pak pustí na tom, co runner
doporučí. Mapa tier→model je **jediný knob** (přeřaď modely na jednom místě, logika se
nemění). A protože identita nese reálný model, jde politiku podle historie **doměřovat**
— když levný Stavitel opakovaně padá na určitý typ úkolu, povýší se ten typ o tier.

**Historie Deníku je nedotknutelná.** Na starší řádky se NIKDY nesahá — ani
oprava překlepu. Právě proto je Deník poctivé zrcadlo: agenti i lidé v něm
reflektují **rozpor mezi původními plány a aktuální skutečností**, jak se v čase
vyvíjí. Přepsat minulý zápis = přepsat paměť; to se nedělá.

## 4. Stavy položky

Používáme rozšířené checkbox tokeny (čitelné i v běžném markdown náhledu):

| token | stav | pravidlo |
|-------|------|----------|
| `[ ]` | todo | nikdo na tom nedělá |
| `[~]` | rozpracováno / zamčeno | musí mít `owner:` a `since:` (identita dle §3.7) |
| `[x]` | hotovo | **musí mít neprázdný `proof:`** |
| `[?]` | hotovo, čeká na člověka | agent to udělal, ale neumí to sám ověřit → `verify:` říká jak |
| `[!]` | zablokováno | musí mít `blocker:` s důvodem |
| `[Q]` | otázka(y) k zadání | agent nerozumí a chybí mu info → musí mít `questions:` (viz §5.2) |
| `[D]` | chyba zadání (dispute) | agent tvrdí, že zadání je špatně/nesplnitelné → musí mít `dispute:` (viz §5.2) |
| `[>]` | rozpadnuto (umbrella) | úkol byl moc velký → rozpadl se na děti; musí mít `split-into:` (viz §5.4) |
| `[-]` | zrušeno / sloučeno | musí mít důvod; zůstává kvůli historii (i „merged into T-0xx") |

Zlaté pravidlo: **`[x]` bez důkazu je neplatný stav.** Auditní krok (§5) takovou
položku vrací zpět na `[ ]` nebo `[?]`.

**Třetí zlaté pravidlo: `[x]` s neprázdným `verify:` je taky neplatný stav** — to je
`[?]`. Ať má položka strojový `proof:` jakkoli pevný: pokud po člověku ještě něco
chceš, není hotová, protože **`verify:` je nesplněná podmínka, ne poznámka.**

Vypadá to jako hnidopišství a není: `[?]` je jediný stav, který znamená „čeká na
člověka", takže **jen on se dá filtrovat, počítat a eskalovat** (`qd-patience`, §5.3).
`verify:` schované v `[x]` neumí nic z toho — fail-fast ho nevidí, deadlock detektor
ho nevidí, do inboxu se nedostane. Doloženo: projekt měl `[?] = 0`, a přitom na
člověka čekaly čtyři nesplněné `verify` — a nikdo se to nemohl dozvědět jinak než
čtením celého souboru.

Rozhoduj podle otázky **„čekám ještě na někoho?"**, ne podle toho, kolik práce máš
za sebou:

| Situace | Stav |
|---|---|
| Testy zelené a **nic dalšího nepotřebuju** | `[x]` + `proof:` |
| Testy zelené, ale **vzhled/UX/hardware musí posoudit člověk** | `[?]` + `proof:` + `verify:` |
| Neumím ověřit vůbec | `[?]` + `verify:` |

`[?]` **smí mít `proof:`** — a má, když existuje: „strojově to sedí, lidsky čeká" je
poctivější než obojí zvlášť.

**Odklep = `verify:` se vyprázdní.** Když člověk postup projde a potvrdí, položka jde
na `[x]`, `verify:` se **smaže** a jeho splnění se zaznamená do `notes:`
(`verify SPLNĚN — answer (<kdo>, <kdy>): …`). Neplní se tím jen formalita „`[x]`
nesmí mít `verify`": **nesplněná podmínka a splněná podmínka nesmí vypadat stejně.**
Kdyby `verify:` zůstal viset, další agent ani člověk nepozná, jestli se na to někdo
podíval, nebo ne — a postup, který už proběhl, je stejně v historii souboru.

> **Pozor, tohle pravidlo hlídá dohoda, ne stroj.** `runner.py --check` `[x]`
> s neprázdným `verify:` **pustí**. Kdo píše klienta nebo runner, ať to doplní do
> lintu — dokud tam není, je to konvence, a konvence se v LCL dřív nebo později
> poruší (proto vůbec existuje `--check`).

Druhé zlaté pravidlo: **`[x]` naohýbáním špatného zadání je taky neplatný stav.**
Když je položka nesplnitelná nebo nejasná, správný výstup je `[D]` nebo `[Q]` —
ne předstírané splnění.

---

## 5. Smyčka (loop)

Každé kolo běží čerstvý agent (bez paměti minulého kola — pamatuje jen soubor).
Kolo má pevných šest kroků:

1. **Načti** celý soubor: Meta, popisy sekcí, **invarianty**, položky, log.
   Invarianty ber jako platné, neověřuj je.
2. **Audit předchozí práce.** Najdi poslední položku označenou `[x]` a ověř její
   `proof`. Když důkaz nesedí nebo chybí → přepni na `[ ]`/`[?]`, zapiš do logu a
   pokračuj krokem 3 (oprava má přednost).
3. **Vyber úkol.** První položka v pořadí, která je `[ ]` a má splněné
   `depends-on`. Zamkni ji: `[~]`, `owner:`, `since:`, zapiš `lock` v Meta.
4. **Pracuj** na úkolu.
5. **Uzavři s důkazem.**
   - Umíš-li strojový důkaz → `[x]` + `proof:` (příkaz + jeho výstup, hash, cesta k souboru/artefaktu).
   - Neumíš-li (typicky HW, UX, vizuál) → `[?]` + `verify:` s přesnými kroky, aby to člověk potvrdil.
   - Zaseklo se → `[!]` + `blocker:`.
6. **Vyčisti a rozviň.** Uvolni `lock`. Přidej řádek do logu. Zapiš `round`, které
   ti bylo přiděleno (viz níže). Volitelně: přidej nové položky, které z práce
   vyplynuly; **povyš** zralý check na invariant sekce (viz §6).

Další kolo dělá totéž — nový agent tak vždy nejdřív zkontroluje předchůdce a pak
posune projekt o jeden úkol dál.

### Číslo kola přiděluje ten, kdo kolo pouští — ne agent

`round` **dostane agent zadané v promptu** a jen ho zapíše. Nebere si ho sám.
Přiděluje ho vždy jedno místo: runner (`get_round(text) + 1`), nebo PM, který kolo
spawnuje.

Důvod je prostý: **kdo si číslo bere sám, koliduje.** Doloženo provozem — v projektu
se 73 koly dostali dva souběžní agenti `R47` (a chybí `R32–R36`, `R38`). Přidělování
z jednoho místa tuhle celou třídu chyb odstraní, protože pořadí zná ten, kdo spouští,
a ne ten, kdo dopisuje.

Runner na to má pojistku (odmítne kolo, jehož `round` není `předchozí + 1`). **Když
runner neběží, tu pojistku musí nahradit PM** — jinak se `round` tiše nehýbe a s ním
umlkne celý fail-fast (§5.3): `stall`, `max-reopens` i `qd-patience` se počítají
v kolech, takže na zamrzlém `round` nikdy nevystřelí. Doloženo: projekt s 19 commity
práce měl `round: 0` — a nebyla to chyba zápisu, jen tam nikdo kola nepočítal, takže
žádná fail-fast pojistka nemohla fungovat.

```
        ┌─────────────────────────────────────────────┐
        │  načti soubor (+ invarianty jako axiomy)     │
        ▼                                               │
  audit posledního [x] ──chyba──► reopen [ ]/[?]        │
        │ ok                                            │
        ▼                                               │
  vyber první [ ] se splněnými depends-on               │
        │                                               │
        ▼                                               │
  zamkni [~] → pracuj → uzavři [x]/[?]/[!] + proof      │
        │                                               │
        ▼                                               │
  log + (nové položky / povýšení invariantů) + round++ ─┘
```

---

## 5.1 Sebeopravný ratchet a přenos kontextu (co z toho plyne)

Dva důsledky smyčky, které stojí za to mít v návrhu explicitně — nejsou to
náhody, jsou to hlavní přínos.

### A) Reopen = převzetí vlastnictví (храповик / ratchet)

Když agent v auditu (krok 2) najde chybu, neudělá jen „zamítám". Provede:

1. **Odškrtne** položku (`[x]` → `[ ]`) — tím říká „tohle ještě neplatí".
2. **Vezme si ji za svou** a rovnou **ukáže, jak to má být** — opraví to a doloží
   novým `proof`, nebo když nemůže sám, nechá `[?]` s `verify` postupem.
3. Do `notes:` napíše, *co* bylo špatně a *proč* je nová verze správně.

V dalším kole to **zase někdo přezkoumá** (další agent nebo člověk). Vzniká
храповик: každý průchod smí stav jen zlepšit nebo označit za rozbitý — nikdy
tiše propustit vadu. Chyba nevydrží dvě kola. To je levná, průběžná revize
místo jednoho velkého review na konci.

### B) Kontext se skládá napříč agenty (`notes:`)

Agent, který právě něco ověřil nebo opravil, drží v hlavě čerstvé poznání
(„tady je hrana X", „tenhle modul se chová jinak než čeká zadání"). Toto poznání
**zapíše do `notes:`** položky (a když se týká celé sekce, kandiduje to na
invariant nebo do popisu sekce). Další agent, který sahá na navazující úkol,
tak nezačíná od nuly — jeho kontext je předpřipravený a pochází z **více zdrojů
zároveň**:

1. **z minulého kola / tasku** — `notes:`, `proof` a `why` od předchůdce,
2. **z vlastní analýzy** — co si k úkolu domyslí sám teď.

Tím se ruší typická slabina střídajících se agentů: že každý začíná bez paměti.
Paměť je v souboru a s každým kolem houstne.

### Co z A) + B) dohromady vzniká

- **Vývoj jede feature po feature.** Vždy je jasně první nehotová položka;
  smyčka ji dotáhne s důkazem, teprve pak jde dál. Žádné rozjeté paralelní
  polotovary bez doložení.
- **Kontext je předžvýkaný a víc­zdrojový.** Každý agent staví na doloženém
  stavu + zapsaných poznatcích předchůdců, ne jen na vlastním odhadu.

---

## 5.2 Blbuvzdornost: agent smí zpochybnit zadání

Nejhorší selhání smyčky by bylo, kdyby agent „blbě poslušně" splnil vadné
zadání a naohýbal ho tak, aby to vypadalo hotově. Proto má agent kromě splnění
dva plnohodnotné výstupy, kterými **odmítne slepou poslušnost**:

### `[Q]` — chybí mi info k pochopení (otázka nebo otázky)

Když agent zadání nerozumí nebo mu chybí fakt, bez kterého ho nelze správně
splnit, **nehádá**. Přepne položku na `[Q]` a vypíše konkrétní otázky:

```markdown
- [Q] `T-014` Rate-limit na /login
  - why: ochrana proti brute-force
  - questions:
    - Q1: Jaký limit? (pokusů / okno) — 5/min? 10/5min?
    - Q2: Limit na IP, na účet, nebo obojí?
    - Q3: Co se stane po překročení — 429, captcha, dočasný lock?
  - proof:
```

Položka je blokovaná, dokud někdo (člověk nebo agent, který to ví) neodpoví.
Odpovědi se dopíší k otázkám nebo do `notes:`, položka se vrátí na `[ ]` a
smyčka ji dokončí — už s doplněným kontextem. Otázka je legitimní výstup kola,
ne selhání.

#### Komu otázka míří — `ask:`

**Ne každé `[Q]` je na člověka**, a plést si to je nejdražší chyba v celé smyčce:
lidský inbox se ucpe věcmi, které si smyčka umí zjistit sama, a projekt uvázne na
někom, kdo zrovna sedí na callu. Rozliš dva druhy:

| `ask:` | Otázka je… | Příklad | Kdo odpoví |
|---|---|---|---|
| `agent` | **fakt, který jde zjistit** | „Má ten uživatel ve staging DB příznak admin?" | další kolo (nebo běžící agent, co tam vidí) |
| `human` | **rozhodnutí, preference, byznys** | „Má ten uživatel k fakturám vůbec mít přístup?" | jen člověk |

Ty dvě otázky vypadají stejně a jsou to zcela různé věci: první má odpověď ve světě,
druhá jen v hlavě vlastníka. Pravidlo: **jde-li to zjistit příkazem, dotazem nebo
pohledem do kódu, je to `ask: agent`** — pak to udělej, ne aby to dělal člověk. Na
`ask: human` nech jen to, co bez vlastníka nemá odpověď. Když si nejsi jistý, patří
to člověku; falešné `ask: agent` znamená, že si smyčka odpoví sama na něco, co jí
nepřísluší — a to je horší než počkat.

Odpověď má autora: `answer (Dan, 16. 7.): …` / `answer (agent #12): …` — ať je při
auditu vidět, o co se závěr opírá.

### `[D]` — tohle zadání je špatně (dispute)

Když je položka nesplnitelná, vnitřně rozporná, v konfliktu s invariantem nebo
prostě chybná, agent ji **nesplní naoko**. Přepne na `[D]` a doloží spor:

```markdown
- [D] `T-020` Ukládej hesla reverzibilně šifrovaná pro obnovu
  - why: uživatel chce „zapomenuté heslo" ukázat
  - dispute: koliduje s INV-1 (hesla se hashují argon2id) i s bezpečností.
    Návrh správného znění: „reset hesla přes jednorázový token", ne obnova.
  - proof:
```

`[D]` je adresované člověku (nebo autorovi položky). Rozhodne se:
buď **přijme** spor → přepíše text položky a vrátí na `[ ]`, nebo spor
**zamítne** s odůvodněním (proč to přesto chceme) → vrátí na `[ ]` s doplněným
kontextem. Buď jak buď, spor se zaznamená v logu a nezmizí tiše.

### Pravidlo proti poslušnosti

Agent nikdy neuzavře `[x]` tím, že přeformuluje důkaz tak, aby seděl na vadné
zadání. Když si musí vybrat mezi „splnit naoko" a „přiznat problém", vždy
přiznává problém — přes `[Q]` nebo `[D]`. Přiznat chybu (svou i v zadání) je
žádoucí výstup, ne prohra.

---

## 5.3 Fail fast, fail cheap: kdy smyčku ukončit

Smyčka nemá běžet do vyčerpání rozpočtu za každou cenu. Naopak — **skončí ve
chvíli, kdy přestane dávat smysl** a řízení se vrátí člověku. Rozhodnutí padá
vždy na začátku kola, ještě než se zavolá agent, takže zbytečné kolo nic nestojí.

Smyčka se zastaví, jakmile platí kterékoli:

- **Hotovo** — žádné otevřené položky. (úspěch)
- **Deadlock** — neexistuje žádný splnitelný `[ ]` úkol; všechno otevřené je
  `[!]`, `[Q]`, `[D]`, cizí `[~]` nebo `[?]` čekající na člověka. Nemá kdo co
  posunout → hned člověku, bez volání agenta. (nejlevnější stop)
- **Stagnace** — několik kol po sobě beze změny stavů. Agent se točí dokola.
- **Thrash** — jedna položka se reopenuje pořád dokola (ping-pong mezi „hotovo"
  a „reopen"). Nekonverguje → člověk musí rozseknout.
- **Stará otázka/spor** — `[Q]` nebo `[D]` zůstává nezodpovězená víc než pár kol.
  Odpověď musí dodat člověk; nemá cenu čekat ve smyčce.
- **Rozpočet** — tvrdý strop na počet kol jako pojistka.
- **Nevalidní kolo** — agent vrátí nekonzistentní soubor (viz runner) → stop.

Prahy (kolik je „několik") jsou nastavitelné a schválně nízké. Levné a rané
selhání s jasným důvodem je lepší než drahé bloudění. Každý stop vypíše důvod a
co konkrétně čeká na člověka.

---

## 5.4 Údržbové role: rozbíječ ↕ čistič, řadič, synchronizátor, údržbář

Úkoly nemají pevnou velikost, tak strom dýchá. O jeho tvar a zdraví se stará **šest
údržbových rolí** — runner je přiřazuje kolům deterministicky podle fáze projektu
(§5.7), místo posouvání feature:

- **Rozbíječ** — narazí na moc velký úkol a **rozbije** ho na menší (nádech, `[>]`).
  Reaktivní klobouk Stavitele, ne samostatné kolo.
- **Čistič** — slučuje, maže obsolete, sbaluje hotové podstromy (výdech, §5.4).
- **Řadič** — přerovnává pořadí = prioritu (§5.5).
- **Synchronizátor** — periodicky srovnává checklist se skutečnou codebase (§5.7).
- **Údržbář** — naskočí po čase, srovná posun v čase i kontextu, přejímá hlášení
  z `## Nahlášené` a je lead pod člověkem (§5.6).
- **Paralelizér** — najde a označí `[ ]`, které smějí běžet **souběžně**, a hlídá
  rozjeté souběžné proudy (§5.9). Protipól serializace: kde je linearita zbytečná, ji povolí.

Rozbíječ a čistič jsou protisíly (jeden rozšiřuje, druhý smršťuje); řadič drží
pořadí; údržbář drží soulad s realitou a lidským vstupem; paralelizér povoluje
souběh tam, kde je bezpečný. Dohromady dělají i nekonečný strom podúkolů zvládnutelným.

### Rozbíječ — rozpad velkého úkolu (`[>]`)

Když agent (často ten, co narazí na velký problém — **rozbíječ**) vezme položku a
zjistí, že je **moc velká**, nesmí ji cpát do jednoho kola. Z principu ji
**rozbije** na menší:

```markdown
- [>] `T-014` Rate-limiting celého API
  - why: ochrana proti zneužití
  - split-into: T-021, T-022, T-023
- [ ] `T-021` Rate-limit /login
  - parent: T-014
- [ ] `T-022` Rate-limit /reset-password
  - parent: T-014
- [ ] `T-023` Sdílený counter v Redis
  - parent: T-014
```

Rodič dostane stav `[>]` (umbrella) a `split-into:`. Sám se neřeší — je „hotový",
až jsou hotové všechny děti; jeho `proof` pak zní „děti T-021–023 [x]".

**Test na „moc velké":** úkol je moc velký, když ho nejde uzavřít jedním
konkrétním důkazem v jednom kole, sahá do víc modulů, nebo by jeho důkaz musel
být mlhavý. Kterákoli platí → rozpad. Rozpad je levnější než falešné `[x]`.

Rozpad může jít **do libovolné hloubky** — dítě se může samo ukázat jako moc
velké a rozpadnout dál. Tak vzniká strom.

### Rozpad má cenu: umbrella se kontroluje celá

Vyřešit úkol rozpadem není zadarmo. Vzniká **integrační dluh**: i když každé
dítě zvlášť projde, celek ještě nemusí fungovat — chyba se ráda schová v tom, jak
části spolupracují. Proto:

- **Umbrella `[>]` se neuzavře, dokud nejsou všechny děti `[x]`.** Runner to
  vynucuje: `[x]` rodič s neuzavřeným dítětem je neplatný stav.
- **Uzavření umbrelly vyžaduje vlastní, integrační důkaz** — ne jen „děti hotové",
  ale doklad, že *složený celek* splňuje původní (velký) požadavek. Např.
  `proof: děti T-021–023 [x] + pytest -k e2e_ratelimit → 6 passed (end-to-end)`.
- **Audit umbrelly = audit celého podstromu.** Když další agent audituje uzavřenou
  umbrellu, nekontroluje jen poslední řádek — přezkoumá **celek**. Když integrace
  padá, umbrella se reopenuje zpět na `[>]` (děti mohou zůstat `[x]`) a založí se
  opravné dítě na chybějící lepidlo mezi nimi.

Zkráceně: rozpad dovolí postupovat po malých krocích s důkazem, ale **skládání
zpátky je taky práce s vlastním důkazem** — celek se ověřuje jako celek.

### Čistič — konsolidace (pravidelně, výdech)

Kdyby jen rozpadal, strom by nekontrolovaně bobtnal. Proto smyčka **pravidelně**
(každých pár kol, nebo na povel „konsoliduj") udělá **údržbové kolo**, které
neposouvá feature, ale uklízí:

1. **Sloučí duplicity a překryvy.** Vybere kanonickou položku, ostatní přepne na
   `[-]` s „merged into T-0xx"; unikátní `proof`/`notes` přesune do kanonické.
2. **Povýší zralé checky** na invarianty sekce (viz §6) — mizí z aktivního seznamu.
3. **Sbalí hotové podstromy.** Když má `[>]` rodič všechny děti `[x]`, uzavře
   rodiče na `[x]` (proof = děti) a děti přesune do `## Archiv` jako `[-]`
   „rolled up into T-014". ID nikdy nemizí (kvůli historii), jen se stěhují z očí.
4. **Prořeže** mrtvé a nerelevantní položky na `[-]` s důvodem.
5. **Přerovná** podle relevance (pořadí = priorita).

Konsolidace je opak rozpadu: detail, který dozrál, se složí zpátky nahoru do
rodiče nebo do invariantu. V aktivní části souboru zůstane jen to, na čem se
právě pracuje.

### Jak z toho vzniká zvládnutelný nekonečný strom

Klíč: v souboru je **rozbalená vždy jen aktivní hranice (frontier)**, zbytek je
složený.

- **Hierarchie** = `parent:` + `split-into:`. Plochá ID (`T-###`), strom drží odkazy.
- **Vazby** = `depends-on:` (tvrdá, řídí pořadí) a `related:` (měkká, jen kontext).
- **Relevance** = pořadí v souboru + hloubka: agent bere první nehotový list se
  splněnými závislostmi; hotové a nerelevantní větve jsou sbalené (invariant /
  archiv), takže je nemusí ani číst.

Rozpad rozbaluje detail *just-in-time* tam, kde je zrovna potřeba; konsolidace ho
zase *garbage-collectuje*, jakmile dozraje. Strom může být teoreticky nekonečný —
v paměti agenta je vždy jen tenká pracovní hranice, ne celý strom.

Fail-fast (§5.3) sem sedí: když rozpad plodí děti rychleji, než se zavírají, a
konsolidace to nedožene, je to signál trhajícího se scope → stop a revize člověkem.

---

## 5.5 Prioritizace: pořadí = priorita, o které se stará řadič

Priorita se nedrží zvláštním polem, ale **pořadím v souboru**: agent bere vždy
první nehotový list se splněnými závislostmi. Aby ale pořadí opravdu odpovídalo
prioritě, má údržba **dvě kolegiální role** — jednu na obsah, druhou na pořadí:

- **Čistič** (obsah). To je konsolidace z §5.4: slučuje duplicity, maže obsolete,
  sbaluje hotové podstromy, povyšuje invarianty. Uklízí, *co* v souboru je.
- **Řadič** (pořadí). Kolega čističe. **Nemění obsah ani stavy** — jen
  **přerovnává** aktivní položky, aby pořadí = priorita platilo doopravdy:
  1. **závislosti napřed** (nic nesmí být před tím, co odblokovává),
  2. **odblokovávače nahoru** (co blokuje víc dětí, má přednost),
  3. **vyšší `prio:` napřed** (volitelné pole `prio: P0|P1|P2`, default P2),
  4. **stárnoucí položky bublají** (co dlouho leží, dostane šanci),
  5. uvnitř sekce; sekce mezi sebou nepřehazuje bez pokynu člověka.

Dělba práce je čistá: **čistič škrtá a slučuje, řadič řadí.** Oba běží jako
údržbové kolo (periodicky nebo na povel „konsoliduj" / „přerovnej"), ani jeden
neposouvá feature. Když si protiřečí (řadič chce nahoru něco, co čistič označil
za obsolete), vyhrává čistič — nejdřív se uklidí, pak řadí.

Runner zůstává hloupý a spolehlivý: bere prostě první splnitelný `[ ]` v pořadí.
Veškerá „chytrost" priority je v tom, jak řadič to pořadí udržuje.

---

## 5.6 Údržbář — lead pod člověkem, most k realitě

Údržbář je nejlidštější z rolí. **Naskočí až po nějakém čase** — když projekt
delší dobu stál nebo běžel bez dozoru — a jeho úkol je srovnat **skok v čase**:
uvědomit si, že se mezitím přirozeně **posunul kontext** (svět, priority, plány),
a přivést soubor zpět do souladu s realitou. Dělá čtyři věci:

1. **Reflektuje posun.** Do `## Deníku` (append-only, historie se nemaže) zapíše
   rozpor mezi tím, co se kdysi plánovalo (lidmi i agenty), a tím, jak to dopadlo.
   Deník je tak poctivé zrcadlo vývoje záměru.
2. **Přejímá hlášení.** Bere položky z `## Nahlášené` (§3.6) — feedback, bugy,
   nápady od lidí i zvenku — a zpracuje je: buď **rovnou opraví**, nebo, když je
   toho víc, **deleguje s kontextem** (rozbije na položky s `notes:`, nastaví
   prioritu). Je to **lead pod člověkem**: rozhoduje v rámci mandátu, ale člověk
   je nad ním.
3. **Uzavírá s verzí.** Po vyřízení přesune shrnutí do `## Vyřešeno` s číslem
   `version` (viz Meta), takže je jasné, co a kdy se vyřešilo.
4. **Píše si deník** jako každý — co udělal a proč.

Kdy naskočí: na povel člověka, nebo když je v `## Nahlášené` nevyřízené hlášení,
nebo když od posledního kola uplynula znatelná doba (velký časový skok v Logu).
Údržbář neposouvá jednu feature jako běžné kolo — dělá pořádek na hranici mezi
projektem a světem.

---

## 5.7 Synchronizátor — most k codebase

Údržbář drží soulad s **lidmi** (přejímá `## Nahlášené`). Jeho protějšek je
**Synchronizátor** — drží soulad s **kódem**. Kód žije i mimo smyčku (jiní vývojáři,
jiné větve, refaktory), a checklist tak přirozeně zaostává za realitou repozitáře.
Synchronizátor to periodicky srovnává:

- Runner mu dá **nápovědu** (`codebase_hint`): top-level moduly, které checklist
  jménem nezmiňuje, a počet commitů od posledního LCL kola. Nápovědu si Synchronizátor
  ověří sám (`ls`/`git log`/`grep`) — runner zůstává hloupý.
- **Drobný drift** (nepokrytý modul / nová oblast) vyřeší sám: přidá `[ ]` položku
  `why: objeveno Synchronizátorem`.
- **Riskantní drift** (checklist odkazuje zmizelý/přejmenovaný kód, breaking změna)
  nedělá naslepo — hodí řádek do `## Nahlášené` pro člověka/Údržbáře.
- Nikdy nemaže cizí práci (храповик — smí stav jen zlepšit nebo označit za rozbitý).

### Fázový rozvrh: runner přiřazuje role, kadence roste/klesá s fází

Role nejsou jen „klobouky na povel" — runner je přiřazuje kolům **deterministicky**
podle **fáze projektu** (`bootstrap` / `active` / `mature`, odvozeno z `round`, počtu
položek a poměru hotových, nebo z Meta `- phase:`). Každá fáze má vlastní kadenci
periodických rolí: mladý projekt syncuje a uklízí **častěji**, zralý **řidčeji** —
frontier se v něm mění pomaleji. Eventové role (Údržbář nad `## Nahlášené`, Čistič nad
dozrálou umbrellou) přebíjejí periodický rozvrh; jinak běží Stavitel. Vzorec je čitelný
a předpověditelný — žádná náhoda, jen `round % kadence`.

---

## 5.8 Výřez — agent nedostává celý soubor, ale mapu

Zralý checklist má stovky položek a stovky kilobajtů (reálně: 218 kB / 98 položek po
73 kolech). Posílat ho celý každému kolu je **drahé a kontraproduktivní** — agent
utopí pozornost v cizí historii, ze které pro jeho úkol neplyne nic.

Proto PM/runner agentovi neposílá soubor, ale **výřez**: mapu toho, co pro tohle
jedno kolo potřebuje vidět.

**Ve výřezu musí být** (jinak kolo nemůže proběhnout poctivě):

- **invarianty** dotčené sekce — jsou to axiomy, bez nich agent poruší, co nevidí;
- **poslední `[x]` a jeho `proof`** — krok 2 je audit, bez toho ho nelze udělat;
- **vybraná položka** celá, i s `notes:` (nosič kontextu mezi koly) a `depends-on`;
- **popis sekce** + `Definition of Done`;
- **provozní kontext projektu** (jak se testuje, kde jsou miny).

**Ve výřezu být nemusí:** hotové `[x]` z jiných sekcí, cizí `notes:`, plná historie
Deníku, položky bez vztahu k té vybrané.

Tři důsledky, kvůli kterým to stojí za práci:

1. **Menší kontext unese menší model.** Výřez a volba modelu jsou jedna věc ze dvou
   stran — čím přesněji PM uřízne kontext, tím levnější model úkol zvládne.
2. **Škáluje to.** Bez výřezu je strop checklistu velikost okna nejdražšího modelu.
3. **Vynucuje to poctivost PM.** Kdo neumí říct, co agent potřebuje vidět, ten
   projektu nerozumí — jen ho přeposílá.

> **Riziko, které to nese:** agent, který vidí výřez, **nemůže zpochybnit celek**.
> Zákaz blbé poslušnosti (§5.2) drží jen potud, kam agent dohlédne — a `[D]` na
> zadání, jehož rozpor leží mimo výřez, nikdy nevznikne. Proto výřez **není utajení**:
> agent musí vědět, že soubor pokračuje, a **smět si o zbytek říct** (`ask: agent`
> na PM). Výřez, ze kterého nejde vystoupit, je cenzura, ne úspora.

**Ale právo si říct není povinnost číst.** Doptání je **výjimka při nálezu**, ne
rozcvička: agent pracuje s výřezem a sáhne po zbytku jen tehdy, když **konkrétně
narazí** — odkaz vede mimo mapu, invariant si protiřečí, `depends-on` míří na
položku, kterou nevidí. Kdo si preventivně natáhne celý soubor „pro jistotu",
zahodil celou úsporu a je zpátky u 218 kB promptu. Načítej **líně a adresně**
(„ukaž mi `T-055`"), ne „pošli zbytek".

> **Pro PM to znamená:** na doptání odpovídej **taky výřezem**, ne dumpem souboru.
> Agent, který si řekl o `T-055`, dostane `T-055` — ne sekci, ve které leží.

---

## 5.9 Paralelizér — najde, co smí běžet vedle sebe

LCL jede **defaultně serialově**: jedno kolo = jeden úkol, feature po feature, a
zámek kola to vynucuje (§7). Je to bezpečné a je to dobře — je vždy jasně první
nehotová položka a nikdo si nesahá do rozdělané práce. Jenže serializace je **strop**,
ne ctnost: některé `[ ]` jsou prokazatelně nezávislé (disjunktní moduly/soubory,
žádný `depends-on` ani sdílený stav) a čekat s nimi ve frontě je jen ztráta času.

**Paralelizér** je role, která tenhle strop uvolní tam, kde je zbytečný. Nedělá
feature — **hledá a značí** položky, které smějí běžet **souběžně**, aby launcher
mohl bezpečně pustit víc proudů naráz. Je to plánovací protipól serializace, jako je
řadič protipól náhodného pořadí.

### Značka `parallel-with:`

Nalezenou souběžnost zapíše do pole `parallel-with:` u položky:

```markdown
- [ ] `T-041` Přepiš docs/lang/pl.md podle originálu
  - parallel-with: any (izolovaný soubor docs/lang/, žádný sdílený stav; R23)
- [ ] `T-042` Rate-limit /login
  - parallel-with: T-050, docs (mění jen auth/; disjunktní vůči T-050 i sekci docs; R23)
```

| hodnota | znamená |
|---|---|
| `any` | vůči **čemukoli** — plně izolovaný modul, nesdílí soubor ani stav (nejsilnější, nejvzácnější) |
| `T-0xx, T-0yy` | vůči **konkrétním** položkám, jejichž množina souborů je disjunktní |
| typ/sekce (`docs`, `tests`, název sekce) | vůči **třídě** práce |
| _(pole chybí)_ | **serial** — default; položka nesmí běžet vedle ničeho (současné chování) |

Značka **vždy nese stopu** `(důvod, R<n>)` — přesně jako povýšený invariant (§6):
čím se souběžnost doložila a v kterém kole. Je to `proof` pro paralelizaci.

### храповик: raději neoznačit než označit špatně

Paralelizér je **konzervativní**. Falešné `parallel-with: any` je **horší než
serializace**: dva agenti sáhnou na týž soubor a přepíšou si práci. Proto platí
totéž zlaté pravidlo jako u důkazu — **když si nejsi jistý, NEOZNAČUJ**. Default
(bez pole) je bezpečný a nic nestojí. Značka jde jen **přidat nebo zúžit**; nikdy
neruší cizí práci (храповик). Když se souběh za běhu ukáže jako kolizní, audit
značku **degraduje** zpět na serial — stejně jako se degraduje porušený invariant.

### „Poupravit tak, aby to šlo"

Někdy dvě položky **skoro** jsou nezávislé — brání tomu jen zapletení. Paralelizér
smí strukturu **poupravit tak, aby souběh šel**:

- **Vytáhnout sdílený předpoklad** do explicitního `depends-on` na obou: po něm už
  jsou sourozenci nezávislí a smějí se označit `parallel-with:` navzájem.
- **Oddělit nezávislou část** (klobouk rozbíječe, `[>]` + děti): samostatný kus jde
  pak vedle.

Riskantní přestavbu nedělá naslepo — hodí řádek do `## Nahlášené` pro člověka
/Údržbáře, stejně jako Synchronizátor u riskantního driftu.

### Krátkověký a pouštěný opakovaně

Paralelizér má **krátký život** a pouští se **vícekrát**: každý běh označí nebo
umožní kus navíc; strom není třeba paralelizovat celý naráz. Runner mu dá
**nápovědu** (`parallel-with` frontier: které `[ ]` jsou zrovna souběžně
splnitelné a ještě neoznačené) a spouští ho jen tehdy, **když je co paralelizovat**
— ≥2 souběžně splnitelné položky, aspoň jedna neoznačená (jinak roli přeskočí a
kolo dělá Stavitel). Fázově je **nejhustší v `active`**, kde je frontier nejširší
(v bootstrapu je položek málo, ve zralém je fronta úzká).

### Dvě věci navíc: lokální delegace a doporučení na konec

Paralelizér při té analýze vidí i dvě věci, které stojí za zapsání:

- **Lokální delegace (`local-ok:`).** Kde je úkol **mechanický** (překlad z EN,
  formátování, dlouhý deterministický průchod), ověří a **doloží**, že ho zvládne
  lokální runtime, a označí ho `local-ok: <proof>`. Launcher ho pak pustí zdarma na
  vlastním stroji místo placeného modelu (viz §3.7 „Lokální delegace"). Stejný důkazní
  práh: bez doloženého lokálního běhu se neoznačuje.
- **Doporučení na konec (do `## Nahlášené`).** Kromě toho, co označí *teď*, zapíše
  jedno **doporučení, co by budoucí souběh nejvíc odemklo** — typicky strukturální
  zásah, na který sám nesmí sáhnout naslepo: „rozdělit `T-040`, sdílený util blokuje
  3 sourozence", „stabilizovat rozhraní `X`, pak jdou `T-05x` paralelně". Je to
  **návrh ke schválení** leadem/ownerem (proto do `## Nahlášené`, ne rovnou do
  položek — jako riskantní drift u Synchronizátora). Když ho lead/owner přijme,
  Údržbář ho přejme; příští Paralelizér pak označí, co se odemklo. Tím se plánování
  souběhu **posouvá dopředu kolo po kole** — храповик plánu (jen přidat/zpřesnit).

### Kdo to pak SKUTEČNĚ pustí — lead pouští proudy, Paralelizér je hlídá

Značky jsou **plán**, ne exekuce. Skutečné souběžné spuštění řídí **lead**
(launcher / hlavní session), který kola pouští — přesně ten, kdo už i tak přiděluje
čísla kol (§5, „číslo kola přiděluje ten, kdo kolo pouští"). Model:

1. **Lead se rozhodne** (sám, nebo mu to řekne člověk) pustit `N` až všechny označené
   úkoly **vedle sebe**: spawne `N` čerstvých agentů, každý zamčený na **svou** položku
   (`lock: T-050@…`, per-item zámky — mechanismus §7 je už umí, cíl zámku smí být `T-0xx`,
   nejen `R<n>`). Čísla kol rozdává **lead** ze svého jednoho místa (`R47, R48, …`), takže
   se proudy nesrazí ani na čísle, ani na položce.
2. **Paralelizér se spawne i jako hlídač.** Vedle proudů běží instance Paralelizéra,
   která je **dozoruje**: audituje jejich `proof`, chytá případnou kolizi (dva sáhli na
   totéž) a **opraví ji** (храповик-reopen), a **neruší leada, když nemusí** — eskaluje
   jen to, co sám nerozsekne. Nejdřív ověří, že to fakt půjde, teprve pak dá zelenou.
3. **Lead hlásí jak je zvyklý.** Když se proud dokončí, doplní výsledek a **zvedne
   round** — jen to teď „bouchá" **častěji** (víc dokončení za stejný čas). Pojistka
   zůstává: visící per-item zámek vyprší po `STALE_LOCK_MINUTES` (30 min), takže mrtvý
   proud projekt nezabetonuje.

> **Poctivě — referenční `runner.py` je jednoproudý.** Drží v Meta jediné pole
> `lock:` a pouští jedno kolo naráz; **víceproudé spouštění je věc leada**, ne
> referenčního runneru. Paralelizér vyrábí a hlídá plán souběhu; kdo z něj těží, je
> launcher nad ním. Je to týž vztah jako u výřezu (§5.8): runner zůstává hloupý,
> „chytrost" je v tom, kdo ho řídí.

---

## 6. Povyšování na invarianty (dozrávání checků)

Toto je mechanismus, kvůli kterému soubor „zmoudří" a přestane se opakovaně
ověřovat totéž.

Check se povýší na invariant sekce, když platí aspoň jedno:

- byl **N-krát po sobě** ověřen jako splněný (doporučeně N = 3), nebo
- je **strukturálně vynucený** (existuje test/lint/CI/fixture/šablona, který ho
  hlídá automaticky každý build), nebo
- je to **fyzikální / smluvní danost** modulu (např. „napájení je 3V3", „API je
  verzované").

Povýšení = přesun z položky do bloku `Invarianty` v hlavičce sekce, s odkazem na
poslední důkaz a číslo kola. Od té chvíle ho agenti neověřují. Pokud se invariant
poruší (regrese), člověk nebo audit ho **degraduje** zpět na normální položku
`[ ]` a smyčka ho zase řeší.

Dobré heuristiky:
- Povyšuj jen to, co hlídá stroj, nebo co se fyzicky nemůže samo změnit.
- Nikdy nepovyšuj něco, co drží jen „slib agenta bez důkazu".
- Invariant vždy nese stopu (kdy, čím, důkaz), aby šel zpětně zpochybnit.

---

## 7. Souběh (agenti i lidé píší současně)

Soubor je sdílený, proto potřebujeme lehkou disciplínu, ne databázi:

- **Claim před prací.** Než agent začne, přepne položku na `[~]` s `owner:` a
  `since:` a zapíše `lock:` v Meta. Jiný agent zamčenou položku přeskočí.
- **Append-only log.** Nikdo nepřepisuje cizí řádky logu, jen přidává nové.
- **Atomický zápis.** Runner ukládá přes „zapiš do temp + přejmenuj" a ideálně
  po každém kole udělá commit — git je pak druhá vrstva řešení konfliktů.
- **Stale-lock.** Claim starší než X minut (např. 30) smí kterýkoli agent
  převzít; zapíše to do logu.
- **Souběžné proudy jen na značku.** Defaultně běží **jedno kolo naráz** (zámek kola
  serializuje). Položky, které Paralelizér označil `parallel-with:` (§5.9), smí
  **lead** pustit ve **víc proudech současně** — každý proud drží **per-item zámek**
  (`lock: T-050@…`; cíl zámku smí být položka, ne jen kolo `R<n>`), čísla kol rozdává
  lead ze svého jednoho místa, takže se proudy nesrazí. Bez značky = serial.
  Referenční `runner.py` je jednoproudý; víceproud je věc leada nad ním.
- **Člověk má přednost.** Ruční editace se nikdy nepřepisuje; agent se jí
  přizpůsobí v dalším kole.
- **Kolo běží _vedle_ člověka, ne místo něj.** Kdo smyčku pouští (PM, hlavní
  session, runner), **nesmí se během kola stát nedostupným**. Kolo je fresh agent
  na pozadí; vlastník musí umět kdykoli psát — zadat, opravit směr, odbavit
  `[Q]`/`[?]`. Kolo je práce, ne fronta, do které se člověk staví. Platí na všech
  úrovních stejně: v CLI (runner nesmí okupovat terminál), v agentní session (spawn
  na pozadí, ne inline práce) i v aplikaci (běžící kolo nezamyká UI).

---

## 8. Životní cyklus souboru

Začne pár úkoly. V provozu roste a proměňuje se:

```
R0  3 položky, 0 invariantů        (holý start)
R4  12 položek, 2 invarianty       (první checky dozrály)
R9  8 aktivních položek, 6 invariantů
    → popisy sekcí teď nesou většinu „samozřejmostí";
      agent řeší jen skutečně otevřené věci
```

Zdravý soubor má tendenci: aktivních položek ubývá nebo stagnuje, invarianty
přibývají, log roste. Když aktivních položek trvale přibývá rychleji než se
zavírají, je to signál, že se scope trhá — čas na revizi člověkem.

---

## 9. Co je záměrně mimo rozsah

- Není to issue tracker s přiřazováním lidí, story pointy a sprinty — na to máš
  GitHub / Gitea / GitLab, kde žije repo, issues a PR. LCL je **kontraktní vrstva
  nad repem**: „co musí platit o výsledku a jak to víme". Klidně vedle sebe —
  položka může odkazovat na issue, issue na commit, který je důkazem.
- Neřeší dlouhé diskuze; ty patří do `why:` zkráceně nebo do odkazu.
- Nenahrazuje git; předpokládá ho jako spodní vrstvu historie (LCL soubor je
  verzovaný v tom samém repu).

---

## 11. Napojení na Git a lidský vstup (volitelné)

Vývoj vychází ze **známých flow**. Git je vždy na pozadí — i kdyby jen jako
ideologie (jeden soubor, verzovaná historie). Navrch je **volitelné** napojení na
běžné poskytovatele: **GitHub (primárně)**, Gitea, GitLab.

Proč vůbec: LCL soubor může narůst a psát přímo do něj není pro každého. Providery
už mají zažité konvence, takže dávají **první, user-friendly způsob vstupu**.

Čtyři vstupní cesty, od nejpohodlnější:

1. **Issues → úkoly.** Člověk založí Issue tam, kde je zvyklý. Issue se zpracuje
   sem: promítne se do `## Nahlášené` nebo rovnou do položky, s odkazem na Issue.
2. **Přímá editace souboru.** Kdo chce, edituje `CHECKLIST.md` napřímo.
3. **Pull Request na soubor.** PR měnící soubor se **testuje proti formátu a
   konvencím** — `runner.py --check` běží jako **CI (Actions)** a PR neprojde,
   dokud validace nesedí (žádné `[x]` bez důkazu, špatný deník apod.).
4. **CLI `cz`** (§12) — realtime validace při editaci.

Další napojení: **Actions** spouští validaci a smyčku; **Artifacts** mohou nést
důkazy (buildy, reporty, capture) odkazované z `proof:`.

**Jak agenti sahají na providera:** přes `gh` (GitHub CLI), vlastní API, nebo
MCP konektor. **Secrets/tokeny** si uživatel dá do `.env.local` (v `.gitignore`,
nikdy do commitu — sedí na invariant „žádný secret v gitu"). Agent si je odtud
načte.

**Historie je lineární.** Žádné „koleje" (merge commity), žádné souběžné větve na
jednom souboru. Používá se **rebase, squash, fast-forward** — jeden přímý proud
commitů. To ladí s tím, že smyčka je taky lineární: jedno kolo za druhým.

---

## 12. CLI `cz` — lidský vstup s realtime validací

Druhý, lidštější vstup je malé CLI se zkratkou **`cz`**. Edituje `CHECKLIST.md`
v běžných flow a po každé změně **hned validuje formu** — nedovolí zápis, který
by porušil konvence (chybějící důkaz, přepsaný deník, neznámé ID…).

Typické příkazy:

```
cz check                          # zvaliduj soubor (totéž co runner --check / CI)
cz next                           # ukaž první splnitelný úkol
cz add "Rate-limit /login" -s Auth --why "brute-force" --dep T-006
cz done T-014 --proof "pytest -k rl → 3 passed"
cz block T-013 --blocker "čeká na lab"
cz ask  T-016 --q "jaký limit?" --q "na IP nebo účet?"
cz dispute T-020 --why "koliduje s INV-1"
cz split T-014 --into "login;reset;redis counter"
cz report "Login občas 500 po tokenu"     # → ## Nahlášené (lidský feedback)
cz resolve "Login 500" --version 0.4.1 --note "viz T-031"   # → ## Vyřešeno (Údržbář)
cz diary "reopen T-011, backoff neměl strop"
```

Každý mutující příkaz: načte soubor → provede změnu → **zvaliduje** →
atomicky zapíše (a případně commitne). Když validace selže, nic se nezapíše a
`cz` řekne proč. Autor pro deník/log jde z `--as` nebo `CZ_AUTHOR`
(např. `Člověk Daniel Fakan Hromada`).

---

## 10. Přiložené soubory

- `02_CHECKLIST.template.md` — prázdná, hned použitelná šablona.
- `03_RUNNER.md` + `04_runner.py` — algoritmus smyčky, model-agnostický runner
  a `--check` lint pro CI.
- `../AGENT_PROMPT.md` — instrukce, které agent dostává každé kolo.
- `PITCH.md` — krátký pitch pro další tvůrce.
- `cz` — CLI pro lidský vstup s realtime validací (§12).
- `.github/workflows/lcl-validate.yml` — CI, které pouští `runner.py --check` na PR.
