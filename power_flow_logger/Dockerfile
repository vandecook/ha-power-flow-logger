# Basis-Image laut HA-Entwicklerdoku (Stand 2026-12), Ziel: amd64.
# BUILD_FROM wird seit Supervisor 2026.04 nicht mehr uebergeben, daher fester FROM.
FROM ghcr.io/home-assistant/base-python:3.14-alpine3.24

# Nur reines Python (websocket-client hat keinen nativen Code)
COPY requirements.txt /tmp/requirements.txt
RUN pip3 install --no-cache-dir -r /tmp/requirements.txt && rm /tmp/requirements.txt

COPY app /app
COPY run.sh /run.sh
RUN chmod a+x /run.sh

WORKDIR /app
CMD [ "/run.sh" ]
