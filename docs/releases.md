# Versionen, Updates und GitHub

## Einmalig auf GitHub einstellen

| Wo | Einstellung | Wozu |
| --- | --- | --- |
| Settings > Actions > General > Workflow permissions | „Allow GitHub Actions to create and approve pull requests“ einschalten | Release-Vorschläge und Sicherheits-Patches |
| Settings > Advanced Security | „Dependabot alerts“ und „Dependabot security updates“ einschalten | Sicherheitsupdates sofort statt erst montags |
| Settings > General > Pull Requests | Nur „Squash merging“ erlauben, Titel als Commit-Nachricht | Der Titel bestimmt die nächste Version |
| Nach dem ersten Build: Package > Package settings | Sichtbarkeit auf „Public“ stellen | Unraid lädt das Image ohne Anmeldung |

## So entsteht eine Version

1. Ein Pull Request wird nach `main` übernommen. Danach erscheint das Image `edge`.
2. Release Please öffnet einen Pull Request mit neuer Versionsnummer und `CHANGELOG.md` und hält ihn
   aktuell. Bei Pull Requests von Automationen muss man die Prüfungen auf GitHub einmal freigeben.
3. Wird dieser Pull Request übernommen, entstehen Tag, GitHub-Release und Image.

Ein mit `GITHUB_TOKEN` gesetzter Tag startet auf GitHub keinen weiteren Workflow. Deshalb baut
derselbe Workflow auch gleich das Image. Ein von Hand gesetzter Tag `vX.Y.Z` funktioniert ebenfalls,
wenn er zu `version.txt` passt.

| Änderung | Titel | Beispiel |
| --- | --- | --- |
| Fehler oder Sicherheit | `fix: …` | 0.0.1 → 0.0.2 |
| Neue Funktion | `feat: …` | 0.0.2 → 0.1.0 |
| Bricht Bestehendes, vor 1.0.0 | `feat!: …` | 0.1.0 → 0.2.0 |
| Bricht Bestehendes, ab 1.0.0 | `feat!: …` | 1.2.0 → 2.0.0, nur mit Freigabe |

Version 1.0.0 entsteht erst nach Freigabe, durch einen Commit mit der Fußzeile `Release-As: 1.0.0`.

## Paketupdates

- Dependabot prüft montags Python, npm, Docker und GitHub Actions und bündelt die Updates.
- Patch-Updates werden nach bestandenen Prüfungen automatisch übernommen. Alles Größere wartet auf eine
  Freigabe.
- Der Workflow „Weekly security check“ sucht montags nach Schwachstellen. Funde stehen in einem einzigen
  GitHub-Issue, das sich selbst aktualisiert. Hilft ein neuer Build, öffnet er einen Pull Request für eine
  Patch-Version. Von Hand starten: Actions > Weekly security check > Run workflow.
- GitHub schaltet geplante Workflows nach 60 Tagen ohne Aktivität im Repository ab. Die App zeigt das
  unter „Version“ an. Einschalten: Actions > Weekly security check > Enable workflow.

Die App fragt einmal pro Woche bei GitHub nach einer neuen Version. Sie sendet dabei keine Daten über die
Installation. Wie bei jedem Abruf sieht GitHub die IP-Adresse. Das Update selbst startet man in Unraid.
