# Claude Assist

Lässt Claude Code im Hintergrund laufen, damit die Integration **Claude Assist**
es als Konversationsagent im Assist-Fenster anbieten kann.

## Einrichtung

1. Auf einem Rechner mit Claude Code `claude setup-token` ausführen und den
   Token bei **Claude-Code-Token** eintragen.
2. Add-on starten.
3. Integration **Claude Assist** hinzufügen. Sie wird nach einem Neustart von
   Home Assistant automatisch gefunden.
4. Unter **Einstellungen → Sprachassistenten** einen Assistenten mit dem
   Conversation agent **Claude Assist** anlegen.

## Sicherheit

- Claude bekommt nur die Home-Assistant-Werkzeuge (ha-mcp). Shell,
  Dateizugriff und Web sind abgeschaltet.
- Vor Änderungen an der Konfiguration fragt Claude im Chat nach.
- Die Integration lässt nur angemeldete Administratoren zu.
- Die Schnittstelle (Port 8099) ist nur im internen Netz von Home Assistant
  erreichbar und mit einem Schlüssel geschützt.
