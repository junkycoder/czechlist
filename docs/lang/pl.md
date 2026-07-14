# Brief — Living Checklist Loop (LCL)

> Tłumaczenie. Oryginał kanoniczny (czeski): [`../BRIEF.md`](../BRIEF.md).

**Cel:** sterować zarówno rozwojem oprogramowania, jak i projektowaniem sprzętu za
pomocą jednego rosnącego pliku Markdown, który jest jednocześnie pamięcią projektu
i jego kontraktem — „co wynik musi spełniać".

**Jak to działa:** Plik jest podzielony na sekcje (moduły), każda z opisem dla
ludzi i agentów. Pod nimi znajdują się pozycje — wymagania, które wynik musi
spełnić. Agenci i ludzie pracują nad plikiem w pętli. W każdej rundzie jeden
agent: (1) sprawdza pracę poprzednika, (2) bierze pierwsze niedokończone zadanie,
którego zależności są spełnione, (3) wykonuje je i dołącza dowód, (4) zapisuje,
czego się nauczył, dla następnego.

**Zasady:** Ukończone zadanie musi mieć dowód; bez niego jest nieważne. Nikt nie
może naginać wadliwego zadania do fałszywego ukończenia — zamiast tego zadaje
pytanie lub zgłasza spór. Zweryfikowane oczywistości są awansowane do opisu sekcji
i nie są już ponownie sprawdzane.

**Trzy role utrzymaniowe:** rozbijacz dzieli zbyt duże zadanie na mniejsze;
sprzątacz łączy duplikaty i zwija ukończone poddrzewa; sortujący porządkuje
pozycje według priorytetu. Pętla zatrzymuje się, gdy tylko dalsze działanie
przestaje mieć sens (fail fast).

**Dziennik:** obok logu maszynowego plik ma na końcu ludzki dziennik, do którego
piszą wszyscy (ludzie i agenci), jedna notatka na wiersz w formacie
`Autor: tekst`.

**Tożsamość i język:** język dokumentu jest głównym metadanym (`lang:`) i może być
nawet własnym wariantem (dialekt, styl osobisty) — dokument nosi tożsamość swoich
ludzkich twórców.

LCL to warstwa kontraktowa nad repozytorium (GitHub/Gitea), a nie zamiennik
systemu śledzenia zgłoszeń.
