FROM python:3.13-slim
LABEL org.opencontainers.image.source=https://github.com/Dinez666/matbest-llnings-app
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app app
COPY unraid/matbestallning.xml unraid.xml
RUN useradd --system app && mkdir /data
ENV DATABAS=/data/matapp.db PYTHONUNBUFFERED=1
EXPOSE 8000
HEALTHCHECK --interval=60s --timeout=5s --start-period=10s CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/halsa', timeout=4)"]
# Börjar som root för att kunna flytta och äga datafilerna, och byter sedan till en vanlig användare.
CMD ["python", "-m", "app.starta"]
