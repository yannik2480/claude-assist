# Claude Assist

Claude Code als Assistent im **Assist-Fenster** von Home Assistant: in jedem
Dashboard oben rechts und in der Handy-App. Claude läuft über ein Claude-Abo,
ohne API-Key, und kann Geräte steuern sowie Automationen, Skripte, Szenen,
Helfer und Dashboards bearbeiten.

Das Repository enthält zwei Teile:

- `claude_assist/`: ein **Add-on**, das Claude Code mit dem
  [ha-mcp](https://github.com/homeassistant-ai/ha-mcp)-Server im Hintergrund
  ausführt.
- `custom_components/claude_assist/`: eine **Integration**, die Claude Assist
  als *Conversation agent* in Assist auswählbar macht.

## Installation

1. **Add-on:** Einstellungen → Add-ons → Add-on-Store → ⋮ → Repositories →
   `https://github.com/yannik2480/claude-assist` hinzufügen. Dann **Claude
   Assist** installieren.
2. **Integration:** Marktplatz (HACS) → ⋮ → Benutzerdefinierte Repositories →
   `yannik2480/claude-assist`, Typ *Integration*. Dann **Claude Assist**
   herunterladen.
3. **Token:** Auf einem Rechner mit Claude Code `claude setup-token`
   ausführen und den Token in der Add-on-Konfiguration bei
   **Claude-Code-Token** eintragen. Danach das Add-on starten.
4. Home Assistant **neu starten**. Dann unter Geräte & Dienste die gefundene
   Integration **Claude Assist** hinzufügen.
5. Einstellungen → Sprachassistenten → **Assistent hinzufügen**. Bei
   *Conversation agent* **Claude Assist** wählen.

## Verhalten

- Claude bekommt nur die Home-Assistant-Werkzeuge. Shell, Dateizugriff und
  Web sind abgeschaltet.
- Vor Änderungen an der Konfiguration beschreibt Claude die Änderung und
  fragt nach. Erst nach einem „ja“ wird geändert.
- Nur angemeldete **Administratoren** dürfen Claude Assist benutzen.
- Antworten dauern meist 5–30 Sekunden.
- Modell (sonnet, opus, haiku), Zeitlimit und zusätzliche Anweisungen werden in
  der Add-on-Konfiguration eingestellt.

Claude Assist ist kein offizielles Produkt von Anthropic oder Home Assistant.
