# Video Script Injection

**Du führst beim Filmen Regie. Die KI übernimmt den Schnitt.**

*KI-Videoschnitt mit Regiehinweisen aus Sprache und Kameraführung*

**Konzept von Randolf ([Mcgee1704](https://github.com/Mcgee1704))**

Beim Filmen kannst du spontan sagen, was später zu sehen oder zu hören sein soll und welche Wirkung du dir für den Moment wünschst. Deine Worte und die Kameraführung geben der KI Hinweise für den Schnitt. Mit diesen Hinweisen soll der geplante Skill aus dem Rohmaterial eine vollständige, veröffentlichungsfähige Filmfassung erstellen, ohne dass du ein Schnittprogramm bedienen musst.

Das Konzept richtet sich an YouTuber, angehende YouTuber und alle, die gern mit dem Handy oder einer 360°-Kamera filmen und KI nutzen können.

## So ist der Ablauf gedacht

1. **Normal filmen.** Wenn dir eine Idee für den späteren Film kommt, sag „Regie an“ und beschreibe in Alltagssprache, was du dir wünschst. Mit „Film ab“ kehrst du zum normalen Vlog oder O-Ton zurück. Die Kamera kann dabei durchlaufen.
2. **Eine vollständige Fassung erhalten.** Die KI nutzt die Regienotizen als Wünsche für den Schnitt. Regieton und Ansagemarker bleiben standardmäßig aus der Filmfassung. Die Bilder aus diesen Momenten können weiterverwendet werden. Auch aus Aufnahmen ohne Regienotizen soll die KI eigenständig einen Film erstellen.
3. **Änderungen beschreiben.** Wenn du etwas anders haben möchtest, sag in Alltagssprache, was sich ändern soll. Daraus soll eine neue Fassung entstehen.

Regiewünsche können am Anfang, spontan während der Aufnahme oder am Ende gesprochen werden und sich auf frühere oder kommende Momente beziehen. Ist im nächsten Clip kurz darauf dasselbe Motiv oder derselbe Ort erkennbar, kann der Wunsch dafür weitergelten. Bei einem klaren Orts- oder Szenenwechsel richtet sich die KI nach dem neuen Material oder einer neuen Notiz. Ob sie verkürzte Ansagen wie „Ey, Regie“ und ein vergessenes „Film ab“ aus dem Zusammenhang zuverlässig erkennt, ist noch zu erproben.

360°-Aufnahmen erlauben es, den Blick nachträglich zu führen. Bei Handyaufnahmen kann die KI passende Einstellungen auswählen und den sichtbaren Ausschnitt innerhalb der Aufnahme anpassen. Eine kurze Hilfe zum Filmen und zu den Sprachmarkierungen ist auf Abruf vorgesehen.

Die erste Fassung soll für sich stehen. Musik und szenische Bauchbinden sind als spätere, optionale Module vorgesehen. Wer einen eigenen Stil gefunden hat, kann ihn in einem persönlichen Profil für weitere Filme speichern.

## Kameraführung als möglicher Regiehinweis

Die KI soll neben gesprochenen Regienotizen auch Kameraführung und Bildinhalt gemeinsam auswerten. Bewegungen können darauf hinweisen, was du im fertigen Film zeigen möchtest. Welche Bedeutung eine Bewegung hat, hängt von der Szene ab. Das soll auch ohne ausdrücklich markierte Regienotiz erprobt werden.

- Hebst du die 360°-Kamera über den Kopf, kann ein weiterer Ausschnitt einen Überblick geben und zum Beispiel mehr vom Strand und seiner Umgebung zeigen, wenn das zur Szene passt.
- Senkst du die Kamera oder neigst sie zum Boden, um auf eine Katze aufmerksam zu machen, kann der Ausschnitt den Blick zur Katze führen und sie zunächst in ihrer Umgebung zeigen.

## Entwicklungsstand

Der erste öffentliche Stand dokumentiert das Konzept und die geplante Erprobung bei einem Stadtspaziergang. Die Veröffentlichung des Skills ist für die Zeit nach der Erprobung vorgesehen. [Praxistestplan](PRAXISTEST.md)

## Inspiration

Randolf entwickelte Video Script Injection als eigenes Konzept, bevor er nach ähnlichen Projekten suchte. Die folgenden Projekte geben Anregungen für die Weiterentwicklung.

- Gesprochene Start- und Endmarkierungen im Rohmaterial erkennen, um Regienotizen zeitlich abzugrenzen. [Eddie Smart Video Editor](https://github.com/ZoeDekraker/eddie-smart-video-editor#introduction)
- Die Arbeit vom Sichten und Ordnen der Szenen bis zum fertigen Film in Module gliedern und wiederverwendbare Stile als Option vorsehen. [FireRed OpenStoryline](https://github.com/FireRedTeam/FireRed-OpenStoryline)
- Beim Reframing einen passenden Ausschnitt aus dem 360°-Material wählen und Blickwechsel ruhig führen. [Pano2Vid](https://sammy-su.github.io/projects/Pano2Vid/)
