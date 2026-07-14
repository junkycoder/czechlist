# Brief — Living Checklist Loop (LCL)

> Traduzione. Originale canonico (ceco): [`../BRIEF.md`](../BRIEF.md).

**Obiettivo:** guidare sia lo sviluppo software sia la progettazione hardware con
un unico file Markdown in crescita che è al tempo stesso la memoria del progetto e
il suo contratto: «ciò che il risultato deve soddisfare».

**Come funziona:** Il file è diviso in sezioni (moduli), ciascuna con una
descrizione per umani e agenti. Sotto ci sono le voci: requisiti che il risultato
deve soddisfare. Agenti e umani lavorano sul file in un ciclo. A ogni giro, un
agente: (1) verifica il lavoro del predecessore, (2) prende il primo compito non
finito le cui dipendenze sono soddisfatte, (3) lo completa e allega una prova, (4)
annota ciò che ha imparato per il successivo.

**Regole:** Un compito finito deve avere una prova; senza di essa non è valido.
Nessuno può piegare una specifica errata in un falso completamento: pone invece
una domanda o solleva una contestazione. Le certezze verificate vengono promosse
nella descrizione della sezione e non vengono più ricontrollate.

**Tre ruoli di manutenzione:** lo spezzatore divide un compito troppo grande in
altri più piccoli; il pulitore unisce i duplicati e ripiega i sottoalberi
completati; l'ordinatore riordina le voci per priorità. Il ciclo si ferma non
appena continuare non ha più senso (fail fast).

**Diario:** accanto al log macchina, il file ha un diario umano alla fine, scritto
da tutti (umani e agenti), una nota per riga come `Autore: testo`.

**Identità e lingua:** la lingua del documento è un metadato principale (`lang:`)
e può anche essere una variante propria (dialetto, stile personale): il documento
porta l'identità dei suoi creatori umani.

LCL è uno strato contrattuale sopra il repository (GitHub/Gitea), non un
sostituto di un issue tracker.
