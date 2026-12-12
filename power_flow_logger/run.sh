#!/command/with-contenv bashio
# Startet den Belastungslog. Optionen liest Python aus /data/options.json,
# SUPERVISOR_TOKEN kommt aus der Umgebung (with-contenv).
bashio::log.info "Power Flow Logger startet"
exec python3 -u /app/main.py
