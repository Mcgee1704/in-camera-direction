# Einen Parkvlog mit zwei Editoren schneiden

Der Beispielordner enthält drei illustrierte Takes mit synthetischer deutscher Sprache. Der erste Editor behält den Weg zum Aussichtspunkt und den Rückweg. Der zweite Take wiederholt den Einstieg und bricht mitten im Satz ab. Die Auswahl mit Begründung steht in [audited.json](audited.json). Ein fester Bildausschnitt mit 1,09-facher Vergrößerung entfernt die dunklen Ecken.

Die separate [gesprochene Regie](revision.wav) lautet „Fang direkt mit dem Blick über den Park an. Der Rückweg soll bleiben.“ Gemini hat dafür anhand des Schnittplans, der Wortzeiten und der archivierten Transkription den Quellframe 76 als neuen Einstieg gewählt. [Antwort des zweiten Editors](gemini.json)

## Nachbauen

Im Stammverzeichnis des Repositorys mit Python 3.11 oder neuer, FFmpeg und ffprobe ausführen. Der angegebene Ausgabepfad muss neu sein.

```bash
python3 examples/parkvlog/replay.py work/parkvlog
```

- `work/parkvlog/Erstfassung/preview.mp4` zeigt den vollständigen Einstieg und den Rückweg in 8,42 Sekunden.
- `work/parkvlog/Revision/preview.mp4` beginnt unmittelbar vor „Von hier sehen wir den ganzen Park“ und dauert 5,25 Sekunden.
- `work/parkvlog/Pruefung.json` enthält die Bildzahlen und den Vergleich des dekodierten Dialogs mit den Quellabschnitten. Die 59 Bilder des Rückwegs müssen in beiden Fassungen identisch sein.

Der Nachbau verwendet die archivierten Editorentscheidungen und die vorhandene Spracherkennung. Er läuft offline. Die Schnittfassung ist an den geprüften Elternplan und die Zeitleiste gebunden. Für die lokal erzeugte Filmdatei wird bei jedem Durchlauf eine eigene Prüfsumme gebildet.

Das Bildmaterial stammt aus dem [illustrierten Panorama des Projekts](../../docs/panorama.webp). Die Satzgrenzen stammen aus den erzeugten Sprachclips. Die Einzelwortzeiten innerhalb der Sätze sind angenähert. Standbild- und Stillehinweise in den Exportberichten entstehen auch durch die Illustration und Sprechpausen.

## Nur beim zweiten Vorkommen näher herangehen

Für diesen zusätzlichen Übergabetest wurde aus der Erstfassung eine eigene Version mit der Einstellungsfolge `[{"from":0},{"from":1},{"from":0}]` gerendert. Ein neuer Codex-Assistent erhielt diese Fassung und den schriftlichen Wunsch, beim zweiten „Von hier sehen wir den ganzen Park“ die Einstellung von 9 auf 15 Prozent zu vergrößern. Die Dialogsuche lieferte dieselben Quellzeiten an zwei Filmpositionen. Die zweite Fundstelle lag bei 11,625 Sekunden in Einstellung 2. Der Assistent setzte für diese gesamte Einstellung ab Bild 202 den Effekt `{"type":"crop","zoom":1.15}`.

Der Vergleich lässt sich mit `review-cuts WIEDERHOLUNG.mp4 REVISION.mp4 --protect-frames 0 0 202 --match-audio --output work/vergleich` wiederholen. Im Test waren die ersten 202 Bilder und die dekodierte Tonspur identisch. Für die verbleibenden 143 Bilder wurde der Ausschnitt zusätzlich bei 320 × 180 Pixeln in Graustufen verglichen. Eine zentrierte Nachvergrößerung der Elternbilder um den Faktor 1,15 / 1,09 ergab gegenüber der Revision eine mittlere absolute Helligkeitsabweichung von 0,58 auf der Skala von 0 bis 255. Ohne Nachvergrößerung betrug sie 5,45.
