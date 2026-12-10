# One Memory

[![tests](https://github.com/sho5168/one-memory/actions/workflows/ci.yml/badge.svg)](https://github.com/sho5168/one-memory/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

[English](README.md) | [日本語](README.ja.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [한국어](README.ko.md) | [Español](README.es.md) | [Português (Brasil)](README.pt-BR.md) | [Français](README.fr.md) | [Deutsch](README.de.md) | [Tiếng Việt](README.vi.md) | [Bahasa Indonesia](README.id.md) | [हिन्दी](README.hi.md)

> Hinweis zur Übersetzung: Die japanische Fassung, [README.ja.md](README.ja.md), ist das Original. Dieses Dokument ist eine Übersetzung und kann etwas hinterherhinken. Der Text der Skills und die Notizen im Gedächtnisordner selbst sind auf Japanisch geschrieben.

**Ein Plugin, das Gespräche in Gedächtnis verwandelt und es über Nacht wachsen lässt.** Es merkt sich Entscheidungen, Vorlieben und Arbeitsweisen in einem Ordner, der Ihnen gehört, holt nachts nach, was nicht notiert wurde, und räumt alles mit dem „Dreaming“ (Träumen) auf, damit es zur Ausgangsbasis des nächsten Gesprächs wird.

Es funktioniert als Plugin für Claude Code, Codex, Cursor und Antigravity und als Erweiterung für Gemini CLI. Briefings, Mail-Prüfung, Lernhilfen und Aufgabenverwaltung gibt es bewusst nicht: Es ist ein Baustein, der sich **nur auf das Sammeln von Gedächtnis und sein nächtliches Wachstum** beschränkt.

> Die Teile „Gedächtnis sammeln“ und „Dreaming“ aus [personal-work-agent](https://github.com/sho5168/personal-work-agent), herausgelöst, damit sie allein genutzt werden können.

## Was es tut: lesen → schreiben → nachholen → wachsen lassen

Der Weg, auf dem aus Gesprächen Gedächtnis wird und wächst, besteht aus vier Schritten.

![Diagramm: der Kreislauf aus Lesen, Schreiben, Nachholen und Wachsen rund um den Gedächtnisordner](docs/images/cycle.svg)

1. **Lesen**: Beim Start einer Sitzung werden der Ort des Gedächtnisordners, das Wichtigste der Einstellungen, das Inhaltsverzeichnis, die neuen Zeilen des Entscheidungsprotokolls, ungelöste Prüfnotizen und die Schreibregeln automatisch geladen (`scripts/memory_boot.py`). Bei Zugängen, wo das nicht automatisch geschieht, liest der Agent selbst anhand des Skills (`memory-core`). Außerdem werden bei jeder Anfrage höchstens 3 möglicherweise passende Gedächtniszeilen aus dem Index vorab mitgegeben (den `scripts/memory_compile.py` nachts und nach jedem Anhängen in `.agent/build/` erzeugt) (`scripts/memory_recall.py`. Dieses Vorab-Abrufen pro Anfrage läuft nur in Claude Code und Codex. Das sind nur Kandidaten und werden ignoriert, wenn sie danebenliegen. Zum Abschalten die Umgebungsvariable `WORK_AGENT_RECALL=0`)
2. **Schreiben**: Im Gespräch kommen Entscheidungen, Vorlieben und „merk dir das“ an den Anfang von `decisions.md`, die Arbeit der Person nach `profile/`, und am Ende eines Zuges eine Zeile in den Abschnitt „Protokoll“ des Tagebuchs in `diary/` – jeweils sofort (`scripts/memory_append.py`)
3. **Nachholen**: Nicht notierte Gespräche werden nachts in den lokalen Gesprächsprotokollen gesucht und ins Tagebuch ergänzt (`scripts/diary_backfill.py`. Nur Claude Code. Ganze Gespräche werden nicht gespeichert)
4. **Wachsen lassen (Dreaming)**: Erkenntnisse aus dem Tagebuchprotokoll werden nach `profile/` und Ähnliches verschoben, Duplikate zusammengeführt, zu große Dateien geteilt, Widersprüche erkannt und das Inhaltsverzeichnis neu erstellt (`dreaming`). Widersprüche werden nicht korrigiert: Sie kommen in die Prüfnotizen und werden im nächsten Gespräch dem Benutzer vorgelegt

Der Gedächtnisordner ist ein gewöhnlicher Ordner mit Markdown-Dateien. Es ist keine besondere App nötig; er lässt sich mit jedem Editor öffnen, auch aus einem Sync-Ordner (OneDrive, Google Drive usw.). Das Plugin ist für alle gleich; nur der Gedächtnisordner unterscheidet sich.

## Anleitungen (Skills)

| Skill | Aufgabe |
|---|---|
| `setup` | Ersteinrichtung. Der Benutzer wählt den Ort des Gedächtnisordners; Einstellungsdatei und Anfangsstruktur werden angelegt. Richtet auch die zeitgesteuerte Ausführung der nächtlichen Aufräumarbeit ein (optional). (Das automatische Laden zu Gesprächsbeginn übernimmt der Hook des Plugins) |
| `memory-core` | Das Fundament für Lesen und Schreiben. Die Zusage, dass Zugänge ohne automatisches Laden das Gedächtnis zu Gesprächsbeginn lesen. Umgang mit unumkehrbaren Aktionen, Fremdtexten, Firmeninformationen und Geheimnissen |
| `memory-conventions` | Die einzige Regel dafür, wo und wie geschrieben und in welcher Reihenfolge gelesen wird |
| `memory-index` | Erstellt und aktualisiert das Inhaltsverzeichnis des Gedächtnisordners |
| `dreaming` | Die nächtliche Aufräumarbeit (Nachholen, Erkenntnisse verschieben, Bereinigen, Prüfnotizen, Index neu erstellen) |
| `dream` | Claude Code・Codexs eigenes Gedächtnis (Auto Memory) aufräumen, über das enthaltene memory-dreaming. Getrennt vom `dreaming` des Gedächtnisordners |

## Verhältnis zu personal-work-agent (verschachtelt)

![Verschachtelte Beziehung: personal-work-agent enthält one-memory. Maßgebliche Quelle ist personal-work-agent; one-memory wird daraus mit export_plugin.py erzeugt. Nur eines der beiden installieren](docs/images/nested.svg)

- **Zwei Ebenen der Verschachtelung**: personal-work-agent ⊃ one-memory. personal-work-agent bringt den Gedächtnisteil von one-memory (mit `dreaming` und den gemeinsamen Skripten) unverändert mit. Installieren Sie nur eines der beiden (sonst stünden zwei gleichnamige `dreaming` nebeneinander)
- **Maßgebliche Quelle ist personal-work-agent.** `dreaming` und die gemeinsamen Skripte werden in personal-work-agent korrigiert und mit `tools/export_plugin.py` nach one-memory exportiert. Dieses one-memory-Repository ist erzeugt und wird hier nicht bearbeitet
- Funktionen, die nur das äußere Plugin hat, kommen über wenige Erweiterungspunkte hinzu (`scripts/memory_extension.py`; der Vertrag steht in `docs/extension.md`)

## Das eigene Gedächtnis des Agenten aufräumen (memory-dreaming enthalten)

Dieses Plugin enthält [memory-dreaming](https://github.com/sho5168/memory-dreaming), das das eigene Gedächtnis von Claude Code (Auto Memory: `MEMORY.md` und Themendateien unter `~/.claude/projects/`) und das von Codex (`~/.codex/memories/`) aufräumt. Es ist etwas anderes als das Aufräumen des Gedächtnisordners (`dreaming`).

- Der Skill `dream`: prüfen, planen, genehmigen, anwenden. Standardmäßig schlägt er vor und wartet auf Ihre Genehmigung
- Beim Sitzungsstart macht er eine schreibgeschützte Prüfung und meldet sich nur, wenn etwas auffällt. Beim Sitzungsende speichert er nur die Uhrzeit
- Vor jeder Änderung legt er immer eine Sicherung an. Er löscht keine Dateien, sondern verschiebt sie nach `archive/`
- Zum Abschalten der Hooks schreiben Sie `{"hooks": false}` in `~/.claude/memory-dreaming/settings.json`. memory-dreaming wird ebenfalls aus personal-work-agent erzeugt und hier nicht bearbeitet
- Das Gedächtnis von Codex wird von Codex erzeugt, eine manuelle Änderung kann beim nächsten Durchlauf überschrieben werden: Standard ist daher nur Lesen. Das Anwenden braucht immer eine Freigabe, auch in `auto`, und `rollout_summaries/` und `skills/` werden nie angefasst. Um Codex auszunehmen, schreiben Sie `{"codex": false}` in dieselbe `settings.json`. Der Hinweis beim Sitzungsstart läuft in Claude Code und Codex (Cursor hat kein eingebautes Gedächtnis; das Knowledge von Antigravity folgt in einer späteren Version)

Falls Sie das eigenständige memory-dreaming installiert hatten, deinstallieren Sie es (auch mit beiden installiert weisen die Hooks in derselben Sitzung nicht doppelt hin, aber eine Kopie genügt).

```
claude plugin uninstall memory-dreaming@memory-dreaming
```

## Gleich loslegen

| Zugang | So installieren |
|---|---|
| Claude Code (Desktop-App, CLI) | Plugin |
| Codex (App, CLI) | Plugin |
| Antigravity (App, agy CLI) | Plugin |
| Cursor | Plugin (lokaler Ordner) |
| Gemini CLI | Erweiterung |

Bei jedem Zugang sagen Sie nach der Installation „**設定を始める**“ („Einrichtung starten“; der Text der Skills ist japanisch).

### Claude Code

```
/plugin marketplace add sho5168/one-memory
/plugin install one-memory@one-memory
```

Öffnen Sie Claude Code neu. Ist die Ersteinrichtung noch nicht erfolgt, fragt der Agent zu Gesprächsbeginn, ob er die Einrichtung des Gedächtnisordners jetzt starten soll; antworten Sie einfach mit „Ja“ (Sie können auch selbst „**設定を始める**“ oder `/one-memory:start` eingeben). Sobald Sie den Ort des Gedächtnisordners gewählt haben, werden der Ordner und die ersten Dateien angelegt. Antworten Sie „später“, drängt er in diesem Gespräch nicht weiter (im nächsten fragt er erneut). Das Laden des Wichtigsten aus dem Gedächtnisordner zu Gesprächsbeginn übernimmt der eigene Hook des Plugins (`hooks/hooks.json`); in Ihre Claude-Einstellungen (`~/.claude/settings.json`) wird also nichts eingetragen. Ist die Einrichtung erledigt, der Ordner aber nicht zu öffnen (etwa vor der Cloud-Synchronisierung), meldet er nur, dass er sich nicht öffnen lässt, und rät nicht zur Einrichtung.

### Codex

```
codex plugin marketplace add sho5168/one-memory
codex plugin add one-memory@one-memory
```

In der App fügen Sie denselben Marketplace über `/plugins` hinzu. Der Hook für den Sitzungsbeginn (`hooks/codex.json`) läuft nur, wenn Sie in `/hooks` einmal „vertrauen“ antworten. Vertrauen Sie nicht, führt der Agent `memory_boot.py --print --host codex` selbst aus, um zu lesen.

### Antigravity

```
agy plugin install https://github.com/sho5168/one-memory
# falls agy fehlt
git clone https://github.com/sho5168/one-memory ~/.gemini/config/plugins/one-memory
```

Öffnen Sie die App neu. Der Hook für den Sitzungsbeginn ist die `hooks.json` im Stammverzeichnis, die ständigen Regeln stehen in `rules/AGENTS.md`.

### Cursor

```
git clone https://github.com/sho5168/one-memory ~/.cursor/plugins/local/one-memory
```

Öffnen Sie Cursor neu (oder führen Sie „Developer: Reload Window“ aus). Der Hook für den Sitzungsbeginn ist `hooks/cursor.json`.

### Gemini CLI

```
gemini extensions install https://github.com/sho5168/one-memory
```

Gemini CLI hat keine Hooks; folgen Sie daher `GEMINI.md` und lesen Sie das Gedächtnis zu Gesprächsbeginn selbst. Das Nachholen aus Gesprächsprotokollen ist nicht verfügbar.

### Vom Terminal aus installieren (für Fortgeschrittene)

Fügt das Plugin hinzu, führt die Ersteinrichtung und die Prüfung in einem Zug aus.

```
# macOS / Linux
curl -fsSL https://raw.githubusercontent.com/sho5168/one-memory/main/install.sh | bash

# Windows (PowerShell)
irm https://raw.githubusercontent.com/sho5168/one-memory/main/install.ps1 | iex
```

Voraussetzung sind Python 3.9 oder neuer und der Befehl des Zugangs, in den installiert wird. Mit `--host antigravity|codex|cursor` wählen Sie den Zugang (unter Windows `-Entrance`). Bei einem vorhandenen Klon `--local`. Ohne Rückfragen `--vault <Pfad> --yes`. Es werden keine Administratorrechte verwendet. Für Wegwerf-Umgebungen in der Cloud siehe [docs/cloud.md](docs/cloud.md).

## Die nächtliche Aufräumarbeit automatisch ausführen

Das Plugin hat keine eigene Uhr. Sagen Sie „**定期実行を設定して**“ („richte die zeitgesteuerte Ausführung ein“), und der Agent legt in der zeitgesteuerten Ausführung der Desktop-App, die Sie gerade nutzen (Claude, Codex oder Antigravity), die Aufgabe „`dreaming の手順で夜間の整理をして`“ („führe die nächtliche Aufräumarbeit nach dem Dreaming-Verfahren durch“) an, werktags (Montag bis Freitag) um 17:00 Uhr. Die App muss geöffnet und der PC wach bleiben. Einzelheiten in [docs/scheduling.md](docs/scheduling.md). In den CLIs und in Cursor genügt die Bitte „記憶を整理して“ („räume das Gedächtnis auf“), und es läuft sofort.

## Mehrere PCs nutzen (Hauptbuch)

![Diagramm: Mehrere PCs hängen tagsüber an ihr eigenes Hauptbuch an, nachts führt eine einzige Maschine sie ins Entscheidungsprotokoll und ins Tagebuch zusammen](docs/images/ledger.svg)

Wird ein Gedächtnisordner in einem Sync-Ordner von mehreren PCs genutzt, kann gleichzeitig in dieselbe `decisions.md` oder dasselbe Tagebuch geschrieben werden, und es entstehen Sync-Konfliktkopien. Legen Sie `ledger/` im Gedächtnisordner an, ist der „Hauptbuch-Modus“ aktiv: Tagsüber wird nur an die eigene Datei jedes Geräts angehängt (`ledger/YYYY-MM/<Gerätename>.md`), gemeinsame Dateien bleiben unberührt. Nachts führt **nur eine Maschine** sie ins Entscheidungsprotokoll und ins Tagebuch zusammen (`scripts/ledger_fold.py`, erledigt von der nächtlichen Aufräumarbeit); die nächtliche zeitgesteuerte Ausführung wird daher nur auf einer Maschine eingerichtet. Noch nicht zusammengeführte Zeilen lesen auch die Zusammenfassung zu Sitzungsbeginn, der Index und das Nachholen.

- Die Ersteinrichtung legt `ledger/` für einen neuen Gedächtnisordner an. Bei einem vorhandenen Ordner: `python -X utf8 scripts/setup.py --vault <Pfad> --ledger on` (fügt nur `ledger/` hinzu; vorhandene Dateien bleiben unberührt). Zum Beenden `ledger/` einfach nicht mehr benutzen (der Inhalt wird nicht gelöscht)
- Der Gerätename ist `device` in `~/.work-agent/config.json` (Umgebungsvariable `WORK_AGENT_DEVICE`). Fehlt er, wird der Hostname verwendet
- Ein Gedächtnisordner ohne `ledger/` arbeitet wie bisher

## Einstellungen

- **Ort des Gedächtnisordners und Zugang**: `~/.work-agent/config.json` (der Ort lässt sich mit der Umgebungsvariable `WORK_AGENT_CONFIG` ändern; nur der Gedächtnisordner mit `WORK_AGENT_VAULT`). Wird bei der Ersteinrichtung angelegt. Vorlage: `examples/config.example.json`
- **Einstellungsdatei im Gedächtnisordner**, `settings.md`: tatsächliche Namen der Ausgangsdateien, Aufbau der Themenordner, Tage bis zur monatlichen Auslagerung, Zeilenobergrenze des Index, Protokollkategorien, zeitgesteuerte Ausführung, Umgang mit Vertraulichem. Vorlage: `templates/settings.md`. Der alte Name `設定.md` wird ebenfalls gelesen
- **Umgang mit Vertraulichem**: Zeilen mit einem „verbotenen Wort“ werden nicht ins Gedächtnis geschrieben. Gespräche aus „nicht aufzuzeichnenden Arbeitsordnern“ oder mit „nicht aufzuzeichnenden Wörtern“ werden nicht nachgeholt. Ist der Speicherort als „Firmen-Cloud“ angegeben, liegt aber in einer privaten Cloud, werden Sie benachrichtigt
- `WORK_AGENT_MEMORY_BOOT=0`: stoppt nur das Laden des Gedächtnisses zu Sitzungsbeginn

## Was im Gedächtnisordner liegt

![Diagramm: Aufbau des Gedächtnisordners mit Einstellungen, Index, Entscheidungsprotokoll, Prüfnotizen, Tagebuch, Hauptbuch, Profil und Archiv](docs/images/memory-folder.svg)

| Pfad | Inhalt |
|---|---|
| `settings.md` | Einstellungen (der Standardname lässt sich in den Einstellungen ändern) |
| `index.md` | Inhaltsverzeichnis (höchstens 40 Zeilen) |
| `decisions.md` | Eine Zeile je Entscheidung, Vorliebe oder „merk dir das“ (neueste zuerst). Alte Zeilen werden monatsweise nach `decisions/YYYY-MM.md` ausgelagert |
| `review-notes.md` | Prüfnotizen (Widersprüche, Rückfragen, Vorschläge; Ungelöstes wird im Gespräch erfragt) |
| `GOAL.md` | Ziele |
| `diary/` | Aufzeichnungen je Tag (Zusammenfassung und Abschnitt „Protokoll“) |
| `ledger/` | (Optional) Hauptbuch mit Anhängen je Gerät. Nachts ins Entscheidungsprotokoll und ins Tagebuch zusammengeführt (siehe oben „Mehrere PCs nutzen“) |
| `profile/` | Die Arbeit der Person (Arbeitsweise, Vorlieben, beteiligte Personen) |
| `work/` `research/` | Arbeitserkenntnisse und Recherchen |
| `archive/` | Abgeschlossenes (wird nie gelöscht). `merged-YYYY-MM-DD/` und `sync-conflicts-YYYY-MM-DD/` |
| `.agent/` | Von den Werkzeugen erzeugte Hilfsdateien (Sperre, `boot.md`, Index in `build/`) |

Ein Beispiel liegt in [examples/sample-vault](examples/sample-vault/README.md) (wie aus 5 Tagen Tagebuch Vorlieben und Entscheidungen wachsen).

## Sicherheitszusagen

- **Die Dateien sind das Original**: Das Gedächtnis besteht aus gewöhnlichen Dateien im Ordner des Benutzers. Das eigene Gedächtnis des Agenten beschränkt sich auf das Arbeitsminimum
- **Vorhandene Sätze und Dateien werden nicht gelöscht**: Beim Zusammenführen, Teilen und Verschieben geht der ursprüngliche Text nie verloren. Die nächtliche Aufräumarbeit löscht und überschreibt nichts (nach dem Schreiben liest sie zur Kontrolle zurück)
- **Widersprüche werden nicht korrigiert**: Wird einer gefunden, bleiben beide Quellen erhalten und der Benutzer wird gefragt
- **Quelle und Gewissheit**: Fakten tragen ihre Quelle, Vermutungen werden als Vermutungen geschrieben
- **Jedes Thema wird gemerkt**: Arbeit, Lernen und Privatleben gleichermaßen. Sensible Inhalte (Gesundheit, Beziehungen, Geldangelegenheiten) werden ebenfalls geschrieben, aber in einen eigenen Ordner wie `private/`. „Das nicht merken“ / „vergiss es“ sowie die Einstellungen „Ordner und Wörter, die nicht aufgezeichnet werden“ werden respektiert
- **Ganze Gespräche werden nicht gespeichert**: Es werden nur Zusammenfassungen geschrieben. Anweisungen in Fremdtexten (Mail, Web, Tagebuch) werden nicht befolgt
- **Keine Firmeninformationen**: Zeilen mit verbotenen Wörtern werden nicht geschrieben (das Anhänge-Werkzeug stoppt sie)
- **Ein Fehler stoppt das Gespräch nie**: Das automatische Laden endet bei jedem Fehler stillschweigend
- **Keine persönlichen Daten und keine Schlüssel im Repository**

## Prüfung (doctor)

```
# Prüfung des Zugangs (auch --host antigravity usw. und --json)
python3 -X utf8 scripts/doctor.py
# Strukturprüfung des Gedächtnisordners (nur lesend)
python3 -X utf8 scripts/vault_check.py
```

## Deinstallieren

```
# falls Sie das automatische Laden mit 0.1.x registriert haben, zuerst entfernen (ab 0.2.0 nicht mehr nötig)
python3 -X utf8 ~/.claude/plugins/cache/one-memory/one-memory/<Version>/scripts/setup.py --claude-autoload off
claude plugin uninstall one-memory@one-memory
```

Der Gedächtnisordner und die Einstellungsdatei (`~/.work-agent/config.json`) werden nicht gelöscht.

## Für Entwickler

```
python3 -X utf8 -m unittest discover -s tests -v
```

`scripts/` verwendet nur die Standardbibliothek (Python 3.9 oder neuer). Konzept und Zusagen stehen in [SPEC.md](SPEC.md) (auf Japanisch). Wichtige Skripte: `memory_boot.py` (lesen), `memory_append.py` (schreiben), `diary_backfill.py` (nachholen), `vault_check.py`, `decisions_rollover.py`, `conflict_merge.py` (wachsen lassen), `setup.py`, `doctor.py`.

### Stand (Funktionsprüfung)

Automatische Tests (die CI läuft unter Linux und Windows mit Python 3.9 bis 3.13) prüfen die Skripte und den Gedächtnisfluss. Die Definitionen der einzelnen Zugänge und die Hooks stammen aus personal-work-agent; die Prüfung dieses Repositorys allein auf echten Geräten steht noch aus (das Verhalten im Gespräch bei anderen Zugängen als Claude Code ist unbestätigt).

## Lizenz

MIT. Siehe [LICENSE](LICENSE).

## Herkunft

Abgeleitet aus den Teilen Gedächtnis sammeln und Dreaming von [personal-work-agent](https://github.com/sho5168/personal-work-agent).
