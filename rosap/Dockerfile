FROM python:3.13-alpine

WORKDIR /app

RUN pip install --no-cache-dir PyYAML==6.0.3

COPY server.py /app/server.py

COPY funkce/mistni_server.py /app/funkce/mistni_server.py
COPY funkce/web_server.py /app/funkce/
COPY funkce/ui_renderer.py /app/funkce/
COPY funkce/yaml_manager.py /app/funkce/
COPY funkce/yaml_editor.py /app/funkce/
COPY funkce/lokality.py /app/funkce/
COPY funkce/adresare.py /app/funkce/
COPY funkce/evidence.py /app/funkce/
COPY funkce/evidence_ui.py /app/funkce/
COPY funkce/usporadani.py /app/funkce/
COPY funkce/autorizace.py /app/funkce/

COPY grafika/ /app/grafika/
COPY rozhrani/ /app/rozhrani/

COPY logo.png icon.png /app/

EXPOSE 8099

CMD ["python3", "-u", "/app/server.py"]
