FROM python:3.12-slim

WORKDIR /srv/app

# LibreOffice headless: быстрый просмотр офисных документов (конвертация в PDF)
# curl: клиент живой синхронизации (v1.7.0) читает списки старого портала по SOAP
# с NTLM-авторизацией; в slim-образе curl не установлен.
RUN apt-get update -qq && apt-get install -y -qq --no-install-recommends \
        libreoffice-writer libreoffice-calc libreoffice-impress curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir psycopg2-binary -r requirements.txt

COPY . .
RUN chmod +x docker-entrypoint.sh

ENV FLASK_ENV=production
EXPOSE 8000

ENTRYPOINT ["./docker-entrypoint.sh"]
CMD ["gunicorn", "-w", "3", "-b", "0.0.0.0:8000", "--access-logfile", "-", "wsgi:app"]
