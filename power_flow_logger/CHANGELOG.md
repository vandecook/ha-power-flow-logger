# Changelog

## 0.2.0

Umbau von der AppDaemon-App zum Home-Assistant-Add-on. Funktionsumfang wie v0.1, plus neue Spalten.

- **Add-on** statt AppDaemon-App: eigener Container, Optionen im Add-on-UI (YAML), Zugriff über den Supervisor-Proxy.
- **Werte per Abo** (`subscribe_entities`) statt Abfrage im Sekundentakt. Jede Sekunde wird eine Zeile aus dem Zwischenspeicher geschrieben, das Alter (`*_age_s`) kommt aus `last_updated`.
- **Neue Spalten** (am Ende, bestehende Spalten unverändert): Phasenleistungen `<g>_l1_w` bis `<g>_l3_w` mit Alter, Out/In-Nachbau `<g>_out_w` / `<g>_in_w`, Vergleich zur Referenz `diff_out_<g>_minus_<ref>_w` / `diff_in_<g>_minus_<ref>_w`, Herd-Erkennung `herd_detect`, `herd_step_w`, `herd_since_s`.
- **Neue Optionen:** `phases`, `reference`, `herd_detect`, `log_level`.
- **Geänderte Spalten am selben Tag** führen zu einer neuen Datei mit Suffix (`lastlog_JJJJ-MM-TT_2.csv`) statt gemischter Spalten in einer Datei.
- Bei Verbindungsverlust zu HA bleiben die Zellen leer, bis die Verbindung wieder steht (nichts wird geschätzt).
- Kern (`app/core/`) ohne HA-Abhängigkeit, mit pytest-Tests.
- Architektur: nur **amd64**.

## 0.1

AppDaemon-App (`apps/power_flow_logger/`), siehe Tag `v0.1`.
