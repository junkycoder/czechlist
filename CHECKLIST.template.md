<!-- lcl:v1 -->
# <Název projektu>

<!--
  Jak číst tento soubor:
  Stavy:  [ ] todo · [~] rozpracováno(owner,since) · [x] hotovo(proof) ·
          [?] hotovo čeká na člověka(verify) · [!] blokováno(blocker) ·
          [Q] otázka(y) k zadání(questions) · [D] chyba zadání(dispute) ·
          [>] rozpadnuto na děti(split-into) · [-] zrušeno/sloučeno
  Pravidlo: [x] MUSÍ mít neprázdný proof. Jinak audit vrátí zpět.
  Zákaz blbé poslušnosti: raději [Q]/[D] než předstírané [x] na vadném zadání.
  Údržbové role (runner je přiřazuje kolům dle fáze projektu, deterministicky):
    rozbíječ (rozbije moc velký úkol na [>] + děti) · čistič (slučuje/maže/sbaluje
    podstromy do ## Archiv) · řadič (přerovnává pořadí = prioritu; volitelně prio: P0/P1/P2)
    · synchronizátor (drží checklist v souladu s codebase) · údržbář (přejímá ## Nahlášené)
    · paralelizér (označí, co smí běžet souběžně: parallel-with: any|T-0xx|typ; se stopou).
  Audit s nálezem: odškrtni, vezmi úkol za svůj, oprav a ukaž jak má být.
  notes: = předání kontextu dalšímu agentovi (co jsem zjistil / na co pozor).
  parallel-with: = vůči čemu smí položka běžet souběžně (bez pole = serial, default).
  Invarianty v hlavičce sekce se NEOVĚŘUJÍ — berou se jako platné.
-->

## Meta
- lang: cs
- version: 0.1.0
- round: 0
- next-id: T-004
- lock: none
<!-- Zámek kola bere TEN, KDO KOLO POUŠTÍ (runner sám; člověk přes `cz lock take
     --agent "…"`), ne agent — ten už čte soubor zamčený na své jméno a v kroku 3
     zámek jen zúží z kola na položku: R11@<agent> → T-050@<agent>. Po kole `none`. -->
- domains: [software, hardware]
<!-- volitelně: - phase: bootstrap|active|mature  (override auto-detekce; řídí kadenci rolí) -->
- max-kb: 60
- max-field-lines: 10
- max-field-bytes: 600
- max-log-chars: 200
<!-- Stropy, které drží soubor tenký (v0.9.0). Hlídá je NÁSTROJ, ne lidská kázeň —
     ta v referenčním nasazení selhala třikrát v osmi dnech a každý ořez stál celé kolo.
     max-kb          soubor nad tímhle `cz check` SHODÍ (E-FILE-SIZE). Zápis, který ho
                     nad stropem ještě zvětší, cz odmítne; zmenšující projde vždycky,
                     aby zůstala průchozí cesta ven (`cz slim`). Hodnota je ráčna:
                     `cz sync --arm-size` ji nastaví, `cz slim` sráží, nahoru jen --force.
     max-field-lines delší proof/blocker/dispute/questions jde automaticky do archivu
                     pod kotvu `### <ID>` a do živého souboru stub + odkaz.
     max-field-bytes týž archiv, ale měřeno v BAJTECH — a platí VEDLE řádkového stropu
                     (padne-li kterýkoli, jde pole do archivu). Bez něj projde
                     jednořádkový proof o kilobajtech, protože má `len(lines) == 1`;
                     přesně tímhle se v referenčním nasazení přetlačila ráčna (`T-374`).
     max-log-chars   strop na řádek `cz log`; detail patří do commit message kola.
     Cíle archivu: - archive-done: CHECKLIST_DONE.md · - archive-live: CHECKLIST_QUESTIONS.md
     Regál hotových položek (R-10, v0.11.0): - archive-items: <jméno>_ARCHIVE.md — sem stěhuje
     `cz archive` celé bloky `[x]`/`[-]` verbatim i s ID. Nepovinné; bez něj se nic nemění. -->

## Konvence
<!-- Kontrakt „jak se tu pracuje". NEOVĚŘUJE se (jako Invarianty), ale agenti ho ctí.
     Vyplň ručně, nebo nech `cz sync` předvyplnit z git historie + codebase. -->
- **Build/test/lint:** <jak se buildí, testuje, lintí>
- **Commit/branch:** <commit styl, branch model, merge pravidla>
- **Review & merge:** <kdo reviewuje, kdy se merguje>
- **Styl & glosář:** <coding style, doménové pojmy>

---

## Nahlášené
<!-- Vstup shora, NA OČÍCH. Píše člověk (i zvenku, autor nepovinný) nebo Synchronizátor
     (drift codebase). Feedback / bug / idea. 1 řádek = 1 hlášení. Řeší to Údržbář. -->

## Vyřešeno
<!-- Hned pod Nahlášeným. Údržbář sem píše, jak bylo hlášení vyřízeno a v jaké verzi. -->
<!-- Formát: - „<hlášení>" → <řešení> ve v<verze>, viz T-0xx. (Údržbář) -->

---

## Sekce A — <název modulu / oblasti>
> **Popis:** <k čemu sekce je, kde žije (adresář, deska, subsystém). Pro lidi i agenty.>
> **Definition of Done:** <kdy je sekce jako celek hotová>
> **Invarianty (neověřovat, platí trvale):**
> - _(zatím žádné — přibudou povýšením zralých checků)_

- [ ] `T-001` <první požadavek jednou větou>
  - why: <proč to chceme>
  - depends-on: —
  - proof:
  - verify:
  - notes:

- [ ] `T-002` <druhý požadavek>
  - why: <proč>
  - depends-on: T-001
  - proof:
  - verify:
  - notes:

---

## Sekce B — <další modul / oblast>
> **Popis:** <…>
> **Definition of Done:** <…>
> **Invarianty (neověřovat, platí trvale):**
> - _(zatím žádné)_

- [ ] `T-003` <požadavek>
  - why: <proč>
  - depends-on: —
  - proof:
  - verify:
  - notes:

<!--
  Rozpad velkého úkolu (moc velký → [>] + děti). Příklad:

- [>] `T-010` <velký úkol>
  - split-into: T-011, T-012
- [ ] `T-011` <část 1>
  - parent: T-010
  - proof:
- [ ] `T-012` <část 2>
  - parent: T-010
  - proof:
-->

---

## Archiv
<!-- Sem konsolidace stěhuje [-] položky (sloučené / sbalené podstromy).
     ID zůstávají kvůli historii, ale nepřekáží v aktivní části. -->

---

<!-- Strojovy Log NENI v tomto souboru — runner ho pise „bokem" do sidecar
     souboru CHECKLIST.md.log. V souboru je jen lidsky denik nize. -->

## Deník
<!-- VŽDY úplně na konci souboru. Lidský, sdílený (lidé i agenti). Append-only.
     1 řádek = 1 note, formát  Autor: text  (markdown/odkazy ok).
     Autor: "Člověk <jméno>"  nebo  "Agent #<číslo> <model> <jméno>". -->

