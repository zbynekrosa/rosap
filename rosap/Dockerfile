FROM python:3.13-alpine

WORKDIR /app

RUN apk add --no-cache openssl
RUN pip install --no-cache-dir PyYAML==6.0.3 cryptography==46.0.4

COPY server.py /app/server.py
COPY Dockerfile config.yaml README.md CHANGELOG.md PRIVACY.md /app/

COPY funkce/ /app/funkce/

COPY grafika/ /app/grafika/
COPY rozhrani/ /app/rozhrani/

COPY logo.png icon.png /app/

EXPOSE 8099

CMD ["python3", "-u", "/app/server.py"]
