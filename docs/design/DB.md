# Databázová vrstva LCL — návrh

Verze 0.1 (návrh k odklepnutí) · doména: běhové prostředí smyčky (runner + `cz` + lokální appka)

> **Vztah k ostatním návrhům:** [SPEC.md](./SPEC.md) je formát a smyčka (soubor = pravda);
> [APP.md](./APP.md) je hybridní appka (local-first, git jako backend). Tenhle dokument
> přidává **odvozenou databázovou vrstvu**, která obojí **zrychlí**, ale žádnému z nich
> nebere pravdu. Když se něco rozchází, platí soubory v gitu — DB je vždy přegenerovatelná.

---

## 0. TL;DR — co navrhuju

- **DB je odvozený cache, ne druhá pravda.** Zdroj pravdy zůstává `CHECKLIST.md` + `.log`
  + kód v gitu (SPEC §3, §7). DB je **rebuildovatelná** projekce, kterou lze kdykoli
  zahodit a složit znovu ze souborů. Proto se **negituje** (`.gitignore`).
- **SQLite (Python stdlib `sqlite3`) + FTS5.** Nula nových závislostí — sedí na
  dependency policy APP.md §0.5. Jeden soubor, žádný server, local-first. FTS5 (součást
  SQLite) je ta „dokumentová databáze" pro rychlé hledání v textu.
- **Denní, ranní.** `cz db up` ráno založí/otevře DB; smyčka ji za běhu **inkrementálně**
  plní (po každém přijatém kole zapíše delta); appka i lead čtou z ní místo re-parsování
  velkých souborů. Večer klidně zahoď — ráno se složí znovu.
- **Dvě vrstvy dat:** (a) **odvozené** z souborů (items, hrany, kola, deník) — soubor
  vyhrává; (b) **runtime-native** (živé zámky pro multi-lane, stav UI, indexy, fronta
  úloh) — žije jen v DB, do souborů nepatří a je ephemerální.
- **Sdílená.** Tutéž DB čte lokální appka (UI), lead i běžící proudy; mobil se na ni
  napojí **remote protokolem** přes lokální server appky (ne přímo).

Otevřené otázky, které chci od tebe odklepnout, jsou v §12.

---

## 1. Princip: odvozený cache, ne druhá pravda

LCL má jedno posvátné pravidlo: **jediný stav je v `CHECKLIST.md` (+ git)** (SPEC §3,
runner „nemá vlastní paměť"). Databáze to **nesmí porušit** — jinak máme dvě pravdy, které
se rozejdou, a je po důvěře v soubor. Řešení je striktní hierarchie:

```
     git (CHECKLIST.md + .log + kód)          ← PRAVDA (verzovaná, sdílená, trvalá)
                  │  parse + index
                  ▼
     SQLite cache (items, hrany, FTS…)         ← ODVOZENÉ (rychlé čtení, rebuildovatelné)
                  │  +
     SQLite runtime (locky, UI, fronta)        ← EPHEMERÁLNÍ (jen běh, do gitu nepatří)
```

- **Odvozené tabulky** (items, závislosti, kola z `.log`, deník) jsou funkcí souborů.
  Když se rozejdou, **soubor vyhrává**: `cz db rebuild` je složí znovu. DB je nikdy
  „nedrží" — jen zrcadlí to, co je v gitu, ať se to nemusí pořád parsovat.
- **Runtime tabulky** (živé zámky pro víc proudů, stav UI, fronta lokálních úloh) v
  souborech **nemají co dělat** — jsou ephemerální a denní. Ty smí být v DB
  autoritativní, protože nic trvalého nezastupují.

Invariant vrstvy: **`rm checklist.db && cz db rebuild` musí dát bitově tentýž stav
projektu.** Co to nesplní, do odvozené vrstvy nepatří.

---

## 2. Proč vůbec — efektivita oproti práci se soubory

Zralý checklist má stovky položek a stovky kB (SPEC §5.8 uvádí reálných 218 kB / 98
položek po 73 kolech). Každé kolo dnes znamená **přečíst a naparsovat celý soubor** —
kvůli jedné otázce „jaký je první splnitelný `[ ]`?". To je drahé a neškáluje:

1. **Čtení = dotaz, ne parse.** `next_actionable`, role rozvrh, `parallel_frontier`,
   `local_ok`, hledání — vše jsou dnes průchody regexem přes celý soubor. Nad DB je to
   `SELECT … WHERE state=' ' AND …` s indexem. U velkého projektu řádový rozdíl.
2. **Výřez levně (SPEC §5.8).** Výřez = „ukaž agentovi jen to, co pro kolo potřebuje".
   Nad souborem ho musí PM ručně vyříznout; nad DB je to pár dotazů (dotčené invarianty,
   poslední `[x]` + proof, vybraná položka + `notes` + `depends-on`). DB je **motor výřezu**.
3. **Škálování.** Bez indexu je strop checklistu velikost okna nejdražšího modelu. S
   indexem roste projekt dál a agent stále dostává jen tenkou pracovní hranici.
4. **Appka (APP.md).** UI nesmí re-parsovat 218 kB při každém renderu. Čte z DB — a
   drží se APP.md „UI nikdy nečeká": dotaz do SQLite je pod milisekundu.

Jazyk (parsování, čekání na I/O) je na tom; **jde o efektivitu**, ne o novou pravdu.

---

## 3. Volba techniky — SQLite + FTS5 (zero-dep)

| požadavek | proč SQLite |
|---|---|
| **nula závislostí** (APP.md §0.5) | `sqlite3` je v Python stdlib; FTS5 je zabudované v SQLite |
| **local-first, denní** | jeden soubor `checklist.db`, žádný démon, `cz db up` = otevři soubor |
| **rebuildovatelný** | zahoď soubor, slož znovu — žádná migrace, žádný server |
| **transakce/atomicita** | WAL mód: appka čte, když smyčka píše; jeden writer, víc readerů |
| **dokumentová vrstva** | **FTS5** = fulltext index nad textem položek/notes/proof/deníku |

**„Dokumentová databáze" = FTS5.** Tvůj požadavek na rychlou práci se soubory řeší
**FTS5 virtuální tabulka** nad texty (názvy, `why`, `notes`, `proof`, deník, případně
obsah repo souborů z `proof`). Fulltext, prefix, near — bez druhé technologie.

Alternativy (a proč zatím ne): plný RDBMS (Postgres) — server navíc, proti local-first;
externí doc DB (Mongo/Couch) — dependency navíc, proti §0.5; „vektorová" DB pro sémantiku
— zajímavé pro budoucí sémantické hledání, ale to je rozšíření, ne MVP. Rozhodnutí
o dokumentové vrstvě je otevřené (§12), default = FTS5.

> **Pozor na APP.md §3.2** („git jako backend, **ne databáze**"). Není to spor: APP.md
> mluví o **sync/pravdě** — a tou zůstává git. Tahle DB je **lokální čtecí/koordinační
> cache**, ne sync backend. Navrhuju do APP.md doplnit jednu větu, ať je to explicitní
> (viz §10).

---

## 4. Co je odvozené a co runtime-native

Klíčové rozdělení — určuje, co smí DB „vlastnit":

| tabulka | typ | pravda | přežije rebuild? |
|---|---|---|---|
| `items`, `deps`, `tree`, `parallel`, `local_ok` | odvozené | soubor | ano (složí se znovu) |
| `rounds` | odvozené | `.log` | ano |
| `diary` | odvozené | `## Deník` | ano |
| `sections`, `invariants` | odvozené | soubor | ano |
| číselníky (`states`, `roles`, `tiers`, `phases`) | statické | kód (SPEC) | ano |
| `locks` | **runtime** | DB (multi-lane) ↔ zrcadlí `lock:` | ne (živé, resetuje se) |
| `jobs` (fronta lokálních/proudových úloh) | **runtime** | DB | ne |
| `ui_state` (co appka rozbalila, filtry) | **runtime** | DB | ne |
| `keys` (next-id cache, kv config) | smíšené | soubor (next-id) / DB (config) | částečně |

Pravidlo: **cokoli, co má trvalou hodnotu pro projekt, patří do souboru** a v DB je jen
zrcadlo. Co je čistě běhové (koordinace proudů, stav UI), smí žít jen v DB.

---

## 5. Schéma SQL (náčrt)

Ilustrativní DDL — ne finální. Číselníky (`states`, `roles`, `tiers`, `phases`) jsou tvoje
„**číselníky, seznamy, stavy, klíče, locky**".

```sql
-- ── ČÍSELNÍKY (statické, ze SPEC; seed při db up) ───────────────────────────
CREATE TABLE states (       -- stavový box → význam (SPEC §4)
  code TEXT PRIMARY KEY,     --  ' ' '~' 'x' '?' '!' 'Q' 'D' '>' '-'
  name TEXT, is_open INTEGER, needs_field TEXT);   -- '?'→verify, '!'→blocker…

CREATE TABLE roles (        -- role kola + doporučený tier (SPEC §3.7, §5.4)
  code TEXT PRIMARY KEY, name TEXT, tier TEXT REFERENCES tiers(code));
CREATE TABLE tiers (        -- model-tier (SPEC §3.7): top/strong/base/cheap/local
  code TEXT PRIMARY KEY, model TEXT, note TEXT);
CREATE TABLE phases (code TEXT PRIMARY KEY, name TEXT);  -- bootstrap/active/mature

-- ── ITEMS: velký index (odvozený z checklistu) ─────────────────────────────
CREATE TABLE items (
  id           TEXT PRIMARY KEY,           -- 'T-014'
  state        TEXT REFERENCES states(code),
  section      TEXT REFERENCES sections(id),
  title        TEXT,
  why          TEXT,
  prio         TEXT,                        -- P0/P1/P2
  owner        TEXT, since TEXT,            -- při [~]
  proof        TEXT, verify TEXT, notes TEXT,
  parallel_with TEXT,                       -- syrová hodnota pole (any/T-0xx/typ)
  local_ok     TEXT,                        -- syrový důkaz local-ok (SPEC §3.7)
  round_touched INTEGER,                    -- kdy naposledy měněno
  file_line    INTEGER);                    -- kotva zpět do souboru (pro editor)
CREATE INDEX ix_items_state ON items(state);
CREATE INDEX ix_items_section ON items(section);

CREATE TABLE sections (id TEXT PRIMARY KEY, title TEXT, ord INTEGER, dod TEXT);
CREATE TABLE invariants (                   -- povýšené checky (SPEC §6)
  id INTEGER PRIMARY KEY, section TEXT, text TEXT, promoted_round INTEGER, proof TEXT);

-- ── HRANY (seznamy vztahů — graf drží dotazy, ne parse) ─────────────────────
CREATE TABLE deps     (item TEXT, dep_on TEXT);      -- depends-on (tvrdá)
CREATE TABLE tree     (child TEXT, parent TEXT);     -- parent/split-into (strom)
CREATE TABLE related  (a TEXT, b TEXT);              -- related (měkká)
CREATE TABLE parallel (item TEXT, target TEXT, kind TEXT, trace TEXT);
                                            -- kind: 'any' | 'item' | 'type'; trace = (důvod,R<n>)

-- ── KOLA (odvozené ze sidecar .log; nese i model → měření routingu §3.7) ─────
CREATE TABLE rounds (
  round INTEGER PRIMARY KEY, agent TEXT, model TEXT, role TEXT, phase TEXT,
  ts TEXT, summary TEXT);

-- ── DENÍK (odvozený z ## Deník, append-only) ───────────────────────────────
CREATE TABLE diary (seq INTEGER PRIMARY KEY, author TEXT, text TEXT);

-- ── ZÁMKY (runtime; single-lane zrcadlí lock:, multi-lane koordinace) ───────
CREATE TABLE locks (
  target TEXT PRIMARY KEY,                  -- 'R47' nebo 'T-050'
  kind   TEXT,                              -- 'round' | 'item'
  agent  TEXT, since TEXT,
  lane   INTEGER);                          -- který proud (multi-lane)

-- ── KLÍČE / konfigurace (next-id cache, kv) ─────────────────────────────────
CREATE TABLE keys (k TEXT PRIMARY KEY, v TEXT);   -- 'next-id'→'T-021', 'round'→'47', config…

-- ── FRONTA ÚLOH (runtime; co poslat kam — proud, lokální runtime) ───────────
CREATE TABLE jobs (
  id INTEGER PRIMARY KEY, item TEXT, target TEXT,   -- target: 'lane:2' | 'local:ollama'
  status TEXT, model TEXT, started TEXT, ended TEXT);
```

```sql
-- ── DOKUMENTOVÁ VRSTVA: FTS5 fulltext nad texty ─────────────────────────────
CREATE VIRTUAL TABLE docs_fts USING fts5(
  item, kind, text,                         -- kind: title|why|notes|proof|diary|file
  tokenize = 'unicode61 remove_diacritics 2');   -- čeština: hledej „zamek" i „zámek"
-- naplní se z items/diary (+ volitelně obsah repo souborů odkazovaných z proof:)
```

Ten `remove_diacritics 2` je kvůli češtině/dialektům (`lang:`, SPEC §3.1) — hledání
nemá padat na háčky a čárky.

---

## 6. Ranní workflow a populace

```
ráno:  cz db up                 # otevři/založ checklist.db, seed číselníků, WAL mód
       └─ prázdná/stará?  →  cz db rebuild  (full parse checklistu + .log do DB)

den:   runner.py … (smyčka)     # každé PŘIJATÉ kolo → cz db sync (delta, ne full)
       ├─ appka (UI) čte z DB    (reader; WAL dovolí číst při zápisu)
       └─ lead/proudy čtou z DB  (next_actionable, výřez, parallel_frontier…)

kdykoli: cz db rebuild          # zahoď a slož znovu ze souborů (soubor = pravda)
večer:   klidně `rm checklist.db`  # denní; ráno se složí znovu
```

- **Inkrementální sync.** Runner po `atomic_write` a `git_commit` zavolá tenký
  `db_sync(before, after)`: přepíše jen dotčené `items`, přidá řádek do `rounds`
  (z `summarize_round`, včetně **modelu** — podklad pro měření routingu §3.7), doplní
  `diary`. Levné, protože delta kola je malá.
- **Full rebuild.** `cz db rebuild` = parse celého checklistu + `.log` → DROP & INSERT.
  Idempotentní; je to definice „co má v DB být".
- **Kdo píše.** Buď runner přímo (stdlib `sqlite3`, žádná dependency), nebo odděleně
  `cz db sync` volané launcherem po kole. Doporučuju **`cz`** (runner zůstane čistě
  o smyčce; DB je vstupní/appkový svět) — viz §12.

---

## 7. Čtení, která se stanou dotazy

Dnešní funkce runneru → ekvivalentní dotaz (runner může zůstat na souborech; appka a
lead těží z DB):

| dnes (parse souboru) | nad DB |
|---|---|
| `next_actionable` | `SELECT id FROM items WHERE state=' ' AND id NOT IN (SELECT item FROM deps WHERE dep_on NOT IN (SELECT id FROM items WHERE state='x')) ORDER BY rowid LIMIT 1` |
| `actionable_frontier` | totéž bez `LIMIT` |
| `parallel_frontier` | frontier `LEFT JOIN parallel` na neoznačené |
| `local_ok_items` | `SELECT id FROM items WHERE local_ok IS NOT NULL` |
| role rozvrh / fáze | `keys` (round) + agregace `items` (poměr `x`) |
| výřez (§5.8) | pár cílených `SELECT` (invarianty sekce, poslední `[x]`+proof, položka+notes+deps) |
| hledání | `SELECT item FROM docs_fts WHERE docs_fts MATCH ?` |

Runner **nemusí** hned přepínat na DB — může dál číst soubor (zůstává hloupý a
model-agnostický). DB je hlavně pro **appku a leada**, kde se re-parsování 218 kB
nejvíc bolí. Přepnutí runneru na DB-čtení je volitelná optimalizace (§12).

---

## 8. Zámky a multi-lane — odpověď na „locky(?)"

Zámek je dnes konvence v souboru (`lock:` v Meta, SPEC §7): není to mutex, drží ho ten,
kdo pouští kolo, a **skutečná pojistka je, že vyprší** (30 min). To zůstává pro
jednoproudý běh. DB přidává **dvě věci**, aniž bere souboru pravdu:

1. **Rychlé zrcadlo.** `locks` zrcadlí `lock:` ze souboru, ať appka/lead vidí „kdo na čem
   dělá" bez parsování. Odvozené; při rebuildu se složí z aktuálního `lock:`.
2. **Koordinace multi-lane.** Když lead pustí N proudů (SPEC §5.9, §7), potřebuje víc
   živých zámků naráz — a Meta drží jen jedno pole `lock:`. Tady je `locks` **runtime
   autorita**: lead je jediný serializační bod (rozdává i čísla kol), zapíše `N` řádků
   `T-05x@lane-i`, proudy si čtou, kdo drží co. `UNIQUE(target)` + transakce dá atomické
   „vezmi zámek", které soubor sám neumí (SPEC §7 to přiznává: soubor není mutex).

**Reconciliace a poctivost:** runtime zámky jsou **ephemerální** — po rebuildu/ráno se
resetují (visící stejně vyprší). Trvalý stav „kdo co dodělal" je v `[x] + proof` v
souboru, ne v zámku. Takže DB smí být pro *živou koordinaci* autoritativní, protože nic
trvalého nezastupuje. Kdyby DB zmizela uprostřed multi-lane běhu, nejhorší dopad =
proudy se musí znovu domluvit (a per-item `lock:` v souborech + 30min expiry je záchranná
síť). To je přijatelné pro denní, lokální cache.

> Rozhodnutí k odklepnutí (§12): má být DB **autoritativní** pro multi-lane zámky, nebo
> jen zrcadlo a autorita zůstává v per-item `lock:` řádcích v souborech? Navrhuju DB
> autoritu **jen po dobu běhu** proudů, s per-item `lock:` jako durable fallback.

---

## 9. Napojení na zbytek ekosystému

- **Appka (APP.md).** Lokální appka (UI) je hlavní konzument: čte `items`/`docs_fts` pro
  render a hledání, `rounds` pro live view kola (APP.md §6.2), `locks`/`jobs` pro „co
  zrovna běží". **Mobil** se napojí **remote protokolem** na lokální server appky (ne
  přímo na DB) — server je jediná brána k DB, mobil je tenký klient. To sedí na APP.md
  §4 (offline/local-first) i na tvoje „appka puštěná lokálně, mobil remote".
- **Model-tiery (§3.7).** `rounds.model` + `items` dávají data pro **měření routingu**:
  „na jaký typ položky levný model opakovaně padá" je `SELECT`, ne dojem. Z toho jde
  politiku tierů (a `local-ok`) doměřovat — přesně jak SPEC §3.7 slibuje.
- **Lokální delegace (§3.7).** `jobs` s `target='local:ollama'` je fronta mechanické
  práce (překlady, formátování) pro lokální runtime; `local_ok` u položky je vstupenka.
- **Trunk-based git (GIT.md).** DB je **gitignored** a žije v izolovaném workspace proudu
  (worktree) — proudy si nešlapou po DB ani neverzovaných artefaktech; do trunku jde jen
  zdroj pravdy.

---

## 10. Invarianty databázové vrstvy

Ať DB nikdy nezradí filozofii souboru:

1. **Soubor vyhrává.** Při rozporu odvozené tabulky ↔ soubor je pravda soubor; `cz db
   rebuild` je smířlivý reset.
2. **Rebuildovatelnost.** `rm *.db && cz db rebuild` dá tentýž projektový stav. Co to
   neplní, do odvozené vrstvy nepatří (patří do runtime tabulek, nebo nikam).
3. **Negituje se.** `checklist.db*` (vč. `-wal`/`-shm`) do `.gitignore`. Trvalé věci jdou
   do souborů, DB je denní cache.
4. **Nula závislostí.** Jen `sqlite3` ze stdlib (+ FTS5 v SQLite). Žádný server, žádný
   ORM, žádný balík navíc — sedí na APP.md §0.5.
5. **Ephemerální runtime.** Zámky/joby/UI stav smí zmizet s DB bez ztráty projektu.

---

## 11. Co to NENÍ

- **Není to nová pravda.** Kdo edituje projekt, edituje soubory (nebo přes `cz`/appku,
  co zapíšou do souborů **i** DB). Ruční `UPDATE` do DB bez zápisu do souboru je bug.
- **Není to sync backend.** Sync/backup dělá dál git (APP.md §3.2). DB je lokální.
- **Nenahrazuje `.log`.** Sidecar log zůstává durable append-only řádek pravdy; `rounds`
  je jen jeho indexovaná projekce.

---

## 12. Otevřené otázky — co od tebe potřebuju odklepnout

1. **Dokumentová vrstva:** FTS5 (default, zero-dep) stačí, nebo chceš i sémantické
   (vektorové) hledání? To by byla první dependency — spíš pozdější rozšíření.
2. **Kdo píše do DB:** `cz db sync` (doporučuju — runner zůstane čistě o smyčce), nebo
   runner přímo? Obojí je stdlib, jde jen o čistotu vrstev.
3. **Runner čte odkud:** zůstává na souborech (hloupý, model-agnostický), nebo časem
   volitelně z DB pro velké projekty? Navrhuju: soubory teď, DB-čtení jako opt-in flag.
4. **Multi-lane zámky:** DB autoritativní po dobu běhu proudů (návrh §8), nebo jen zrcadlo
   a autorita v per-item `lock:`?
5. **Kde DB leží:** workspace adresář projektu (`.lcl/checklist.db`, gitignored)? Sdílená
   „denní" napříč projekty, nebo per-projekt? Tvoje „společná denní DB" zní na jednu
   instanci, kterou ráno pustíš — potvrď granularitu.
6. **Lokální runtime pro `jobs`:** default Ollama (SPEC §3.7). Chceš předvybrat konkrétní
   modely (`qwen2.5-coder` na formát/kód, `llama3.2` na překlad), nebo to nechat na
   `local-ok` důkazu case-by-case?

Až tohle odklepneš, další krok je malý PoC: `cz db up/rebuild/sync` nad SQLite + FTS5 a
napojení `next`/`report`/hledání na DB — bez zásahu do runneru (ten dál jede na souborech).
