# Interviewantwort mit Reaktion kürzen

Dieser Nachbau verwendet das aufgezeichnete Interview mit Dr. Hannah Wakeford zum Planetensystem TRAPPIST-1. Die Frage erscheint als Texttafel. Vor ihrer Antwort lacht Wakeford. Die Erstfassung bewahrt die Tafel und die gesamte Antwort. Die schriftliche Revision kürzt die Tafel auf drei Sekunden und zeigt Wakeford kurz vor dem Lachen. Die Aufnahme zeigt nur die Antwortende. [NASA Goddard, Exoplanet Live Shots vom 23. Februar 2017](https://svs.gsfc.nasa.gov/12514/)

Lade die [WebM-Datei mit den Interviewausschnitten](https://svs.gsfc.nasa.gov/vis/a010000/a012500/a012514/Hannah_Wakeford_Soundbites.webm) einmal herunter. Der Nachbau liest daraus die Sekunden 50 bis 88 und erzeugt einen lokalen Arbeitsclip. Die vorgegebene Tonfreigabe gilt für den gesichteten Ausschnitt dieser konkreten Archivdatei. Vor dem Anlegen des Arbeitsordners prüft das Skript die SHA-256-Prüfsumme der Eingabe.

Mit Python ab 3.11, FFmpeg, ffprobe und uv im Stammverzeichnis ausführen. Der Zielordner muss neu sein.

```bash
uv run examples/interview/replay.py /pfad/Hannah_Wakeford_Soundbites.webm work/interview
```

Der Lauf erzeugt zwei eigenständige Revisionen aus derselben Erstfassung. Für die Sprachrevision hörte ein zweiter Codex-Assistent die synthetische deutsche Regienotiz über einen freigegebenen Spracherkennungsdienst ab und entschied anhand des Elternplans. Der Nachbau verwendet die [archivierte Transkription und Schnittentscheidung](spoken.json) und prüft Zeitleiste und Einstellungen der Erstfassung. Eine vorhandene Originalaufnahme lässt sich mit `--request-audio /pfad/zur/regie.wav` lokal gegen ihre Prüfsumme abgleichen. Im Prüfbericht zeigt `revision_recording_verified`, ob dieser Abgleich stattgefunden hat. Für den Schnitt genügen lokale Medienwerkzeuge. uv benötigt beim ersten Lauf Zugriff auf die angegebenen Python-Pakete.

- `Erstfassung/film.mp4` zeigt die Frage und Antwort in 839 Bildern bei 24 Bildern pro Sekunde.
- `Revision/preview.mp4` zeigt dieselbe Antwort in einer Fassung mit 764 Bildern.
- `Sprachrevision/preview.mp4` setzt den gesprochenen Wunsch nach genau vier Sekunden Fragetafel um. Alle 722 Bilder der folgenden Einstellung müssen mit der Erstfassung übereinstimmen.
- `Pruefung.json` enthält den Vergleich der dekodierten Tonspuren mit dem Arbeitsclip für das Lachen und die gesprochene Antwort. Die Prüfung kontrolliert auch die Länge der Fragetafel und aller drei Filme. Die technischen Exportberichte stehen im jeweiligen Versionsordner.

Unter `picture_checks` stehen die Bildvergleiche mit der Erstfassung. Bei der Sprachrevision müssen die 96 Bilder der Fragetafel und alle 722 Antwortbilder nach dem Dekodieren exakt übereinstimmen. Bei der schriftlichen Revision setzt der Schnitt 30 Bilder später in der Antwort ein. Durch die neue Kodierung können Pixelwerte abweichen. Deshalb vergleicht der Nachbau jedes der 692 verbliebenen Antwortbilder in Graustufen bei 160 × 90 Pixeln. Für diesen Clip darf die mittlere absolute Helligkeitsabweichung in jedem Einzelbild höchstens zwei Stufen auf der Skala von 0 bis 255 betragen. Der Bericht hält den größten gemessenen Wert fest.

Quelle für beide Bearbeitungen ist NASA Goddard Space Flight Center, Scientific Visualization Studio. Änderungen umfassen Kürzung, Skalierung und erneute Kodierung.
