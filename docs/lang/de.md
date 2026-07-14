# Brief — Living Checklist Loop (LCL)

> Übersetzung. Kanonisches Original (Tschechisch): [`../BRIEF.md`](../BRIEF.md).

**Ziel:** Sowohl Softwareentwicklung als auch Hardware-Design mit einer einzigen
wachsenden Markdown-Datei steuern, die zugleich Gedächtnis und Vertrag des
Projekts ist – „was das Ergebnis erfüllen muss".

**Funktionsweise:** Die Datei ist in Abschnitte (Module) gegliedert, jeder mit
einer Beschreibung für Menschen und Agenten. Darunter stehen Einträge –
Anforderungen, die das Ergebnis erfüllen muss. Agenten und Menschen arbeiten in
einer Schleife an der Datei. In jeder Runde führt ein Agent aus: (1) prüft die
Arbeit des Vorgängers, (2) nimmt die erste unerledigte Aufgabe, deren
Abhängigkeiten erfüllt sind, (3) erledigt sie und fügt einen Nachweis bei, (4)
hält fest, was er gelernt hat, für den nächsten Agenten.

**Regeln:** Eine erledigte Aufgabe braucht einen Nachweis; ohne ihn ist sie
ungültig. Niemand darf einen fehlerhaften Auftrag zu einer Schein-Erledigung
verbiegen – stattdessen stellt er eine Frage oder erhebt Einspruch. Bestätigte
Selbstverständlichkeiten werden in die Abschnittsbeschreibung befördert und nicht
mehr überprüft.

**Drei Wartungsrollen:** der Zerleger zerteilt eine zu große Aufgabe in kleinere;
der Aufräumer führt Duplikate zusammen und klappt fertige Teilbäume ein; der
Ordner sortiert die Einträge nach Priorität. Die Schleife stoppt, sobald ein
Weitermachen keinen Sinn mehr ergibt (fail fast).

**Tagebuch:** neben dem maschinellen Log hat die Datei am Ende ein menschliches
Tagebuch, in das alle schreiben (Menschen und Agenten), eine Notiz pro Zeile als
`Autor: Text`.

**Identität und Sprache:** die Sprache des Dokuments ist ein Hauptmetadatum
(`lang:`) und kann sogar eine eigene Variante sein (Dialekt, persönlicher Stil) –
das Dokument trägt die Identität seiner menschlichen Schöpfer.

LCL ist eine Vertragsschicht über dem Repository (GitHub/Gitea), kein Ersatz für
einen Issue-Tracker.
