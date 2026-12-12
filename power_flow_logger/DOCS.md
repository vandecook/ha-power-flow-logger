# Power Flow Logger

Rein lesender Belastungslog: schreibt jede Sekunde eine CSV-Zeile mit Netz-, Erzeuger- und Phasenleistungen, dem Alter der Werte, dem berechneten Hausverbrauch und einer Herd-Erkennung. Das Add-on schreibt nichts in Home Assistant, an die OpenDTU oder an Wechselrichter und legt keine Entitäten an.

Die vollständige Anleitung (Konfiguration, Spalten, Formeln) steht im [README des Repositorys](https://github.com/vandecook/ha-power-flow-logger#readme).

## Kurzfassung

1. Optionen im Reiter **Konfiguration** im YAML-Editor anpassen: alle `sensor.my_…` durch die eigenen Entitäten ersetzen.
2. Add-on starten, im **Protokoll** muss `Mit Home Assistant verbunden` und `Belastungslog gestartet` stehen.
3. Die CSV-Dateien liegen in `log_dir`. Standard `/config/lastlog` ist auf dem Host `/app_configs/<id>_power_flow_logger/lastlog/` (ältere Installationen: `/addon_configs/…`).

Unterstützte Architektur: amd64.
