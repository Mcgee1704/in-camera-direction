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
- `work/parkvlog/Pruefung.json` enthält die Bildzahlen und den Vergleich des dekodierten Dialogs beider Fassungen mit den gewählten Quellabschnitten. Die Tonprüfung umfasst auch die ersten und letzten Samples jeder Einstellung. Jedes der 67 Einstiegsbilder wird mit dem entsprechenden Bild ab Frame 76 der Erstfassung verglichen (SSIM mindestens 0,98). Die 59 Bilder des Rückwegs müssen in beiden Fassungen identisch sein.

Der Nachbau verwendet die archivierten Editorentscheidungen und die vorhandene Spracherkennung. Er läuft offline. Die Schnittfassung ist an den geprüften Elternplan und die Zeitleiste gebunden. Für die lokal erzeugte Filmdatei wird bei jedem Durchlauf eine eigene Prüfsumme gebildet.

Das Bildmaterial stammt aus dem [illustrierten Panorama des Projekts](../../docs/panorama.webp). Die Satzgrenzen stammen aus den erzeugten Sprachclips. Die Einzelwortzeiten innerhalb der Sätze sind angenähert. Standbild- und Stillehinweise in den Exportberichten entstehen auch durch die Illustration und Sprechpausen.
