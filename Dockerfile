# Schritt 1: Basis-Image mit Python 3.13
FROM python:3.13-slim

RUN apt-get update && apt-get install -y \
    libgl1 \
    libglib2.0-0 \
    libxcb1 \
    tesseract-ocr \
    && apt-get clean && rm -rf /var/lib/apt/lists/*


# Schritt 2: Arbeitsverzeichnis im Container setzen
WORKDIR /app




# Schritt 3: Abhängigkeiten und Code in das Arbeitsverzeichnis kopieren
COPY requirements.txt .
COPY main2.py .
COPY document_store.json .

# Schritt 4: Python-Abhängigkeiten installieren
RUN pip install --no-cache-dir -r requirements.txt

# Schritt 5: Port freigeben, auf dem Flask läuft
EXPOSE 5000

# Schritt 6: Flask-Anwendung starten
CMD ["python", "main2.py"]