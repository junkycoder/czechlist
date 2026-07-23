# Runner — algoritmus smyčky

Runner je tenká orchestrace okolo souboru. Nemá vlastní paměť; jediný stav je
v `CHECKLIST.md` a v gitu. Jedno spuštění = jedno kolo = jeden agent.

## Kontrakt runneru

```
loop(checklist_path, call_agent, max_rounds):
  opakuj max_rounds-krát:
    text        = read(checklist_path)
    if all_done(text): stop("hotovo")           # žádná [ ] / [~] / [!]
    reclaim_stale_locks(text)                    # claim starší než 30 min
    take_lock(path, "R<n>", agent) or stop(…)    # ZÁMEK PŘED agentem; cizí → konec
    prompt      = build_prompt(text)             # viz AGENT_PROMPT.md
    new_text    = call_agent(prompt)             # <-- jediné místo závislé na modelu
    validate(new_text)                           # invarianty formátu, viz níže
    atomic_write(checklist_path, new_text)       # temp + rename
    release_lock(path, agent)                    # i když kolo spadne (finally)
    git_commit(checklist_path, round_no)         # druhá vrstva historie
```

`call_agent` je jediný bod závislý na konkrétním modelu/nástroji. Cokoli, co
dostane text a vrátí upravený text, funguje: API model, lokální LLM, CLI agent,
nebo dokonce člověk. Tím je runner univerzální.

## Validace po kole (tvrdá pravidla)

Runner odmítne zápis (a kolo zopakuje / eskaluje na člověka), když:

1. položka `[x]` má prázdný `proof:` — porušení zlatého pravidla,
2. `[?]` nemá `verify:`, `[!]` nemá `blocker:`, `[Q]` nemá `questions:`,
   `[D]` nemá `dispute:`,
3. změnilo se ID existující položky (ID jsou neměnná),
4. ubyl řádek z `## Log` (log je append-only),
5. `round` se nezvýšil o 1, nebo `lock` zůstal viset (na doběhlém kole, na
   položce, která už není `[~]`, nebo na neexistujícím ID),
6. povýšený invariant nemá stopu (kolo + odkaz na důkaz).

Tyto kontroly drží soubor konzistentní i když agent udělá chybu — špatné kolo se
prostě neuloží.

## Zámek kola — bere ho ten, kdo kolo pouští

**Zámek si nebere agent.** Agent nepozná, že je sám: než dočte soubor a v kroku 3
vybere úkol, uběhnou minuty, po které `lock` tvrdí `none` — a druhé kolo si v tom
okně přečte totéž, zauditovaje totéž a sáhne po téže položce. Zámek proto bere
**launcher**, ještě než agent naběhne; agent už čte soubor zamčený na své jméno.
Je to týž důvod, proč launcher přiděluje i číslo kola.

```
- lock: none                                     # volno
- lock: R11@Agent #031 Sonnet 5 since: <UTC>     # běží běžné kolo (Stavitel = base model)
- lock: T-050@Agent #031 Sonnet 5 since: <UTC>   # agent ho v kroku 3 zúžil na položku
```

| Kdo pouští kolo | Čím vezme zámek |
|---|---|
| `runner.py` | sám, ve `loop()` před `call_agent` |
| člověk / PM spawnující agenta ručně | `cz lock take --agent "Agent #031 Sonnet 5"` |

Cizí **živý** zámek = kolo se nepustí (fail cheap — před voláním agenta, nula
tokenů). Zámek **stárne** po 30 minutách (`STALE_LOCK_MINUTES`), jinak by mrtvý
agent zabetonoval projekt; vypršelý jde přebrat. Runner ho uklidí i když kolo
spadne. Po kole musí být `none` — jinak `validate` kolo odmítne.

**Co zámek NEGARANTUJE:** není to mutex. Zámek zapsaný do souboru, který chrání,
si nejde vzít atomicky — dva souběžní přečtou `none` a oba zapíšou. Proto „zapiš
a ověř": po zápisu čteme zpět a kdo tam nevidí sebe, couvne. Dva se tím
spolehlivě shodnou na jednom vítězi, ale je to **dohoda vymáhaná zápisem**, ne
jaderný zámek. Skutečná pojistka je, že zámek vyprší.

## Výběr úkolu (deterministicky)

Ber první položku v pořadí souboru, která je `[ ]` a všechna její `depends-on`
jsou `[x]`. Pořadí v souboru = priorita. Když nic nevyhovuje kvůli závislostem,
agent to zaloguje jako `[!] blocker: čeká na <ID>` u nejbližší blokované položky.

## Audit předchozí práce

Před výběrem nového úkolu agent najde poslední `[x]` (podle logu) a přezkoumá
její `proof`: existuje odkazovaný soubor/artefakt? projde uvedený příkaz znovu?
Když ne → `[ ]` nebo `[?]`, zaloguj `audit <ID> REOPEN` a oprav to přednostně.

## Role a fázový rozvrh

Runner přiřazuje každému kolu **roli** deterministicky (žádná náhoda) — vzorec je
předpověditelný a natahuje/zkracuje se podle **fáze projektu**:

- **Stavitel** — default; posouvá jednu feature dle 6 kroků. Rozbíječ je jeho
  reaktivní klobouk (velký úkol → `[>]`).
- **Čistič / Řadič** — periodická údržba obsahu / pořadí (konsolidace, §5.4–5.5).
- **Synchronizátor** — periodicky drží checklist v souladu s codebase (§5.7).
- **Údržbář** — eventově: když je něco v `## Nahlášené` nebo po velkém časovém skoku.
- **Paralelizér** — periodicky značí `[ ]`, které smějí běžet souběžně (`parallel-with:`,
  §5.9). Spustí se jen, **když je co paralelizovat** (≥2 souběžně splnitelné položky,
  aspoň jedna neoznačená); jinak roli přeskočí a kolo dělá Stavitel.

Fáze (`bootstrap` / `active` / `mature`) se odvodí z `round`, počtu položek a poměru
hotových; každá má vlastní kadenci (mladý projekt = častější sync/úklid, zralý = řidší).
Přepíšeš ji `--phase`, nebo polem `- phase:` v Meta. `--consolidate-every N` je override
kadence Čističe. Eventové role (Údržbář, Čistič nad dozrálou umbrellou) přebíjejí rozvrh.
**Paralelizér je výjimka z kadenčního vzorce:** nejhustší je v `active` (ne v bootstrapu),
protože paralelizace se řídí šířkou frontier — ta je nejširší v aktivní fázi. Runner sám
zůstává hloupý: vloží roli do promptu (viz `build_prompt`), práci dělá agent.

## Model-tier — runner doporučí, lead routuje

S rolí jde ruku v ruce **doporučený model** (`model_for_role(role, economy)`): běžné
kolo (Stavitel) = `base` (Sonnet 5), údržbové role = `strong` (Fable 5), lead/epic =
`top` (Opus 4.8, řeší launcher). Runner je model-agnostický, takže model **NEPŘEPÍNÁ** —
jen ho vypíše u přijatého kola; skutečné routování dělá lead. `--economy` (noční/bezobslužný
běh) srazí **jen Stavitele** o tier níž (`base → cheap`, Haiku 4.5); údržbové role zůstávají
ostré. Celá politika a její odůvodnění jsou v návrhu (§3.7 „Model-tier politika"); mapa
tier→model (`MODEL_TIER`) je jediný knob.

## Konec smyčky — fail fast, fail cheap

Stopka se vyhodnocuje **na začátku kola, ještě před voláním agenta** — když nemá
smysl pokračovat, smyčka skončí bez utracení jediného tokenu. `LoopGuard.check()`
zastaví, jakmile platí kterékoli:

| podmínka | proč | výsledek |
|----------|------|----------|
| **hotovo** | žádné otevřené položky | ✔ úspěch |
| **deadlock** | žádný splnitelný `[ ]` (vše `[!]`/`[Q]`/`[D]`/`[~]`/`[?]`) | ⛔ hned na člověka |
| **stagnace** | `--stall` kol beze změny stavů | ⛔ smyčka se točí naprázdno |
| **thrash** | položka reopenutá víc než `--max-reopens`× | ⛔ ping-pong, potřeba člověk |
| **stará otázka/spor** | `[Q]`/`[D]` nezodpovězená víc než `--qd-patience` kol | ⛔ eskalace na člověka |
| **rozpočet** | dosažen `--rounds` | ⛔ tvrdý strop |
| **nevalidní kolo** | agent vrátil nekonzistentní soubor | ⛔ zásah člověka |

Filozofie: raději zastavit brzo a levně a vrátit řízení člověku, než spálit kola
na něčem, co se stejně nevyřeší samo. Deadlock a stagnace jsou nejlevnější — nic
se nevolá, jen se přečte soubor.

Výchozí prahy jsou schválně nízké (2). Zvedni je u pomalu konvergujících úkolů,
sniž je, když chceš tvrdší fail-fast.
