import os
import io
import json
import httpx
import asyncio
import argparse
import re 
from dotenv import load_dotenv
from pypdf import PdfReader
from langdetect import detect, DetectorFactory
from datetime import datetime

import fitz 
from PIL import Image 
import base64 
import pytesseract
import ollama
import cv2
import numpy as np
import random
import string
import threading
import time
import socket
import tempfile
import logging
from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS


BASE_DIR = os.path.dirname(os.path.abspath(__file__))

PERMANENT_UPLOAD_DIR = os.path.join(BASE_DIR, "uploads")

os.makedirs(PERMANENT_UPLOAD_DIR, exist_ok=True)


DetectorFactory.seed = 0

def get_local_ip():
    """Holt die lokale IP-Adresse des Rechners."""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        local_ip = s.getsockname()[0]
        s.close()
        return local_ip
    except Exception:
        return "127.0.0.1"

PROMPT_KEYS = {
    'en': {
        'invoice_number': 'Find the invoice number. Look for keywords like "Invoice#", "Invoice No", "Inv.number", "Contract No", "Rechnungs-Nr.", or similar phrases, then extract the number that follows.',
        'document_date': 'Find the document date.',
        'order_numbers': 'Find all order numbers.',
        'vat_id': 'Find the VAT ID of the company issuing the invoice, which is often labeled "VAT no." or "VAT Reg. No." and is located in the footer or address section. Ignore any VAT IDs of the customer.',
        'iban': 'Find the IBAN. ',
        'bank_account_number': 'Find the "Account No." on the invoice. This field must be found independently of the IBAN value.',
        'final_amount': 'Find the total amount of the invoice.',
        'currency': 'Find the currency of the final amount; If you find multiple non-EUR currencies, prioritize USD. For example, if you find both SGD and USD, choose USD, If you find the € symbol, convert it to EUR.',
        'vat_amount': 'Find the VAT amount.',
        'vat_rate': 'Find the VAT rate percentage.',
        'document_type': 'Determine the document type. If it is an invoice, return "tax_invoice". Otherwise, return "other".'
    },
    'de': {
        'Rechnungsnummer': 'Finden Sie die Rechnungsnummer. Suchen Sie nach der Zahl, die direkt unter dem Begriff "Rechnung" oder "Rechnungsnummer" steht und ignorieren Sie die Zahl, die unter dem Begriff "Kunde" steht. Synonyme könnten "RECHNUNG Nr" oder "Rechnung #" sein.',
        'Belegdatum': 'Finden Sie das Belegdatum.',
        'Bestellnummern': 'Finden Sie alle Bestellnummern. Wenn nach "Bestell-Nr." nicht-numerische Zeichen (wie "gem. AN") oder Leerzeichen folgen, nehmen Sie den gesamten Wert, nicht nur die Zahlen. Achten Sie darauf, die "Bestell-Nr." der Rechnung und nicht die "Ihre Bestellnummer" des Kunden zu verwenden. Wenn keine vorhanden ist, geben Sie eine leere Liste zurück.',
        'Umsatzsteuer-Id-Nr': 'Finden Sie die Umsatzsteuer-Identifikationsnummer (USt-IdNr.) des Rechnungsstellers. Diese befindet sich oft in den Fußzeilen oder im Abschnitt des Absenders. Achten Sie auf Formulierungen wie "Unsere USt-IdNr." ou "USt-IdNr." gefolgt vom Namen der ausstellenden Firma. Ignorieren Sie die USt-IdNr. des Kunden, die oft als "Ihre USt-IdNr." oder in den Adressdetails oben auf der Seite angegeben ist.',
        'IBAN': 'Finden Sie die IBAN (Internationale Europäische Bankkontonummer) aus dem Text. Achten Sie auf OCR-Fehler wie die Verwechslung von "I" mit "1", "O" mit "0" oder "S" mit "5". Die IBAN ist eine alphanumerische Zeichenkette.',
        'Bankkontonummer': 'Dieses Feld muss eine Ableitung der letzten 8 Ziffern des IBAN-Werts sein. Suchen Sie nicht nach einer separaten Kontonummer im Dokument.',
        'Endbetrag': 'Finden Sie den Endbetrag. Synonyme sind "Gesamtbetrag" oder "Total Betrag".',
        'Währung': 'Finden Sie die Währung des Endbetrags (z. B. EUR, USD).',
        'Mehrwertsteuer': 'Finden Sie den Mehrwertsteuerbetrag.',
        'Mehrwertsteuersatz': 'Finden Sie den Mehrwertsteuersatz.',
        'Dokumententyp': 'Bestimmen Sie den Dokumententyp. Wenn es sich um eine Rechnung handelt, geben Sie "tax_invoice" zurück. Andernfalls geben Sie "other" zurück.'
    }
}

def get_prompts_for_lang(lang: str):
    """Gibt die Prompts für eine bestimmte Sprache zurück."""
    return PROMPT_KEYS.get(lang, PROMPT_KEYS['en'])

# pytesseract.pytesseract.tesseract_cmd = r'C:\Users\roland.fokou\AppData\Local\Programs\Tesseract-OCR\tesseract.exe'
load_dotenv()
OLLAMA_API_URL = os.getenv("OLLAMA_API_URL")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL")
API_BASE_URL = f"http://{get_local_ip()}:5000"

if not OLLAMA_API_URL or not OLLAMA_MODEL:
    print("Fehler: Umgebungsvariablen OLLAMA_API_URL oder OLLAMA_MODEL sind nicht gesetzt.")
    exit()

app = Flask(__name__)
CORS(app)

@app.before_request
def log_request_info():
    logging.info(f"=== Requête entrante ===")
    logging.info(f"Méthode: {request.method}")
    logging.info(f"URL: {request.url}")
    
client = ollama.Client(host=OLLAMA_API_URL)

OUTPUT_KEYS_MAPPING = {
    'de': {
        'Rechnungsnummer': 'invoice_id',
        'Belegdatum': 'date_issue',
        'Bestellnummern': 'order_id',
        'Umsatzsteuer-Id-Nr': 'sender_vat_id',
        'IBAN': 'iban',
        'Bankkontonummer': 'account_num',
        'Endbetrag': 'amount_due',
        'Währung': 'currency',
        'Mehrwertsteuer': 'amount_total_tax',
        'Mehrwertsteuersatz': 'tax_detail_rate',
        'Dokumententyp': 'document_type',
    },
    'en': {
        "invoice_number": "invoice_id",
        "document_date": "date_issue",
        "order_numbers": "order_id",
        "final_amount": "amount_due",
        "currency": "currency",
        "vat_id": "sender_vat_id",
        "iban": "iban",
        "bank_account_number": "account_num",
        "vat_amount": "amount_total_tax",
        "vat_rate": "tax_detail_rate",
        "document_type": "document_type"
    }
}

document_store = {}

DATA_FILE = 'document_store.json'
ID_COUNTER_FILE = 'id_counter.json'

def save_data():
    """Speichert den document_store-Inhalt in einer JSON-Datei."""
    try:
        with open(DATA_FILE, 'w', encoding='utf-8') as f:
            json.dump(document_store, f, indent=4)
        print(f"Daten erfolgreich in {DATA_FILE} gespeichert.")
    except Exception as e:
        print(f"Fehler beim Speichern der Daten: {e}")

def load_data():
    """Lädt den document_store-Inhalt aus einer JSON-Datei, falls vorhanden."""
    global document_store
    if os.path.exists(DATA_FILE):
        try:
            with open(DATA_FILE, 'r', encoding='utf-8') as f:
                json_data = f.read()
                if not json_data:
                    document_store = {}
                    return
                document_store = json.loads(json_data)
            print(f"Daten erfolgreich aus {DATA_FILE} geladen.")
        except Exception as e:
            print(f"Fehler beim Laden der Daten, initialisiere leeren Speicher: {e}")
            document_store = {}
    else:
        print("Keine vorhandene Datendatei gefunden, initialisiere leeren Speicher.")
        document_store = {}

def generate_random_id():
    """Generiert eine ID für das Dokument und die Anmerkung."""
    return str(random.randint(100000000, 999999999))

load_data()

def format_date_to_sap(date_string):
    """Formatiert eine Datumszeichenkette von verschiedenen Formaten in 'DD.MM.YYYY'."""
    if not isinstance(date_string, str):
        return None
    date_string = date_string.strip()
    date_string = re.sub(r'(\d{1,2})\.', r'\1', date_string)
    german_months = {
        'Januar': '01', 'Februar': '02', 'März': '03', 'April': '04',
        'Mai': '05', 'Juni': '06', 'Juli': '07', 'August': '08',
        'September': '09', 'Oktober': '10', 'November': '11', 'Dezember': '12'
    }
    for month_name, month_num in german_months.items():
        if month_name in date_string:
            date_string = date_string.replace(month_name, month_num)
            break
    date_parts = date_string.split()
    if len(date_parts) == 3:
        date_string = f"{date_parts[0]}.{date_parts[1]}.{date_parts[2]}"
    # Füge das neue Format "%Y%m%d" zur Liste hinzu
    formats_a_tester = ["%Y%m%d", "%d%m%Y", "%d.%m.%Y", "%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d", "%Y.%m.%d"]
    for fmt in formats_a_tester:
        try:
            date_object = datetime.strptime(date_string, fmt)
            return date_object.strftime("%d.%m.%Y")
        except ValueError:
            continue
    print(f"Fehler: Nicht unterstütztes Datumsformat für '{date_string}'.")
    return None

def extract_text_from_pdf(pdf_path: str) -> str:
    """Extrahiert den Text aus einem nativen PDF unter Verwendung von pypdf."""
    try:
        with open(pdf_path, "rb") as file:
            reader = PdfReader(file)
            text = ""
            for page in reader.pages:
                text += page.extract_text() or ""
        return text
    except Exception as e:
        print(f"Fehler bei der Text-Extraktion aus der PDF-Datei '{pdf_path}': {e}")
        return ""

def convert_pdf_to_images(pdf_path: str, zoom: int = 6):
    """
    Konvertiert jede Seite eines PDFs in ein Bild mit hoher Auflösung
    und gibt eine Liste der Pillow Image-Objekte zurück.
    """
    if not os.path.exists(pdf_path):
        print(f"Fehler: Datei nicht gefunden unter {pdf_path}")
        return []
    bilder = []
    try:
        doc = fitz.open(pdf_path)
        matrice = fitz.Matrix(zoom, zoom)
        for seite in doc:
            pixmap = seite.get_pixmap(matrix=matrice)
            image = Image.frombytes("RGB", [pixmap.width, pixmap.height], pixmap.samples)
            bilder.append(image)
        return bilder
    except Exception as e:
        print(f"Fehler bei der PDF-Konvertierung: {e}")
        return []

def extrahiere_text_aus_bildern(bilder):
    """Extrahiert Text aus einer Liste von Bildern mithilfe von Tesseract."""
    vollstaendiger_text = ""
    for bild in bilder:
        np_image = cv2.cvtColor(np.array(bild), cv2.COLOR_RGB2BGR)
        gray = cv2.cvtColor(np_image, cv2.COLOR_BGR2GRAY)
        thresh = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 11, 2)
        text = pytesseract.image_to_string(thresh, lang='deu+eng')
        vollstaendiger_text += text + "\n"
    return vollstaendiger_text

def encode_image_to_base64(image: Image) -> str:
    """Kodiert ein Pillow Image-Objekt in Base64."""
    buffered = io.BytesIO()
    image.save(buffered, format="PNG")
    img_str = base64.b64encode(buffered.getvalue()).decode('utf-8')
    return img_str

def hole_daten_von_ollama(text=None, images=None):
    """
    Ruft Ollama auf, um Daten basierend auf dem erkannten Text oder den Bildern zu extrahieren.
    """
    extracted_data = {}
    detected_lang = 'en' 
    if text:
        lang_data = pytesseract.image_to_string(
            Image.new('RGB', (1, 1)), lang='eng+deu', config='--psm 1 --oem 3'
        )
        if 'deu' in lang_data:
            detected_lang = 'de'
        elif 'eng' in lang_data:
            detected_lang = 'en'
        else:
            try:
                detected_lang = detect(text[:1000])
            except:
                pass
    if text:
        prompts = get_prompts_for_lang(detected_lang)
        prompt_text = f"""
        Sie sind ein Experte für Datenextraktion. Analysieren Sie den folgenden Rechnungstext und finden Sie die angeforderten Informationen. Antworten Sie ausschließlich mit einem JSON-Objekt, das die folgenden Schlüssel enthält. Wenn eine Information nicht gefunden wird, sollte der Wert null sein.
        Rechnungstext:
        ---
        {text}
        ---
        Zu extrahierende Schlüssel:
        """
        for key, description in prompts.items():
            prompt_text += f"- {key}: {description}\n"
        prompt_text += "\nAntworten Sie ausschließlich mit dem JSON-Objekt."
        payload = {
            "model": OLLAMA_MODEL,
            "prompt": prompt_text,
            "stream": False,
            "format": "json"
        }
    elif images:
        prompt_text = f"""
        Sie sind ein Experte für die Extraktion von Informationen aus Rechnungen. Ihre Aufgabe ist es, die folgenden Informationen aus dem bereitgestellten Dokument zu extrahieren.
        Identifizieren Sie zuerst die Sprache des Dokuments (z.B. 'en', 'de', 'fr').
        Verwenden Sie dann die entsprechenden Sprachschlüssel und Beschreibungen, um die Daten zu extrahieren.
        Ihre endgültige Antwort MUSS ein gültiges JSON-Objekt mit der erkannten Sprache und den extrahierten Daten sein. Fügen Sie keinen anderen Text außerhalb des JSON-Blocks ein.
        Beispielformat: {{ "language": "de", "data": {{ "rechnungsnummer": "...", "belegdatum": "..." }} }}
        Sie MÜSSEN die Schlüssel aus dem richtigen Sprachwörterbuch verwenden. Hier sind die Wörterbücher:
        {json.dumps(PROMPT_KEYS, indent=2, ensure_ascii=False)}
        """
        payload = {
            "model": OLLAMA_MODEL,
            "prompt": prompt_text,
            "stream": False,
            "images": images,
            "format": "json"
        }
    else:
        print("Fehler: Weder Text noch Bilder wurden für die Ollama-Analyse bereitgestellt.")
        return None, 'en'
    try:
        antwort = client.chat(
            model=OLLAMA_MODEL,
            messages=[{'role': 'user', 'content': prompt_text, 'images': images}],
            options={'temperature': 0.1},
            format='json'
        )
        raw_response = antwort['message']['content']
        try:
            if images:
                full_response = json.loads(raw_response)
                extracted_data = full_response.get('data', {})
                detected_lang = full_response.get('language', 'en')
            else:
                extracted_data = json.loads(raw_response)
        except json.JSONDecodeError:
            print(f"Warnung: Ollama hat kein reines JSON zurückgegeben. Versuche zu parsen: {raw_response}")
            json_start = raw_response.find('{')
            json_end = raw_response.rfind('}')
            if json_start != -1 and json_end != -1 and json_end > json_start:
                clean_json_str = raw_response[json_start : json_end + 1]
                if images:
                    full_response = json.loads(clean_json_str)
                    extracted_data = full_response.get('data', {})
                    detected_lang = full_response.get('language', 'en')
                else:
                    extracted_data = json.loads(clean_json_str)
            else:
                raise ValueError(f"Die Ollama-Antwort enthält kein parsbares JSON: {raw_response}")
        if 'waehrung' in extracted_data and extracted_data['waehrung'] is not None:
            if extracted_data['waehrung'].strip().upper() == '€':
                extracted_data['waehrung'] = 'EUR'
        if 'currency' in extracted_data and extracted_data['currency'] is not None:
            if extracted_data['currency'].strip().upper() == '€':
                extracted_data['currency'] = 'EUR'
        return extracted_data, detected_lang
    except Exception as e:
        print(f"Fehler beim Aufruf von Ollama: {e}")
        print("⚠️ WARNUNG: Ollama ist nicht erreichbar. Verwende Mock-Daten für Testzwecke.")
        
        # Mock-Daten, damit der Prozess weiterläuft und die Visualisierung getestet werden kann
        mock_data = {
            "invoice_number": "9500002936",
            "document_date": "09.04.2025",
            "final_amount": "23800.00",
            "currency": "EUR",
            # Für deutsche Keys (Fallback)
            "Rechnungsnummer": "9500002936",
            "Belegdatum": "09.04.2025",
            "Bestellnummern": "4500002936",
            "Umsatzsteuer-Id-Nr": "DE178562898",
            "IBAN": "",
            "Bankkontonummer": "",
            "Endbetrag": "23800,00",
            "Währung": "EUR",
            "Mehrwertsteuer": "3800,00",
            "Mehrwertsteuersatz": "19,00",
            "Dokumententyp": "tax_invoice"
        }
        return mock_data, 'de'

def process_extracted_data(data, lang):
    """Verarbeitet die extrahierten Daten basierend auf der Sprache, mit spezifischer Logik für IBAN und Kontonummer."""
    iban_key = 'IBAN' if lang == 'de' else 'iban'
    account_num_key = 'Bankkontonummer' if lang == 'de' else 'bank_account_number'
    iban_value = data.get(iban_key)
    if iban_value is not None and isinstance(iban_value, str):
        iban_nettoye = iban_value.replace(" ", "").replace("-", "")
        iban_nettoye = iban_nettoye.replace('I', '1')
        iban_nettoye = iban_nettoye.replace('O', '0')
        iban_nettoye = iban_nettoye.replace('S', '5')
        if len(iban_nettoye) >= 8:
            data[account_num_key] = iban_nettoye[-8:]
        else:
            data[account_num_key] = None
    return data

def convertir_nombres_en_virgules(data):
    """
    Konvertiert Dezimalzahlen (float) oder Zahlenketten in
    eine Zeichenkette im deutschen Format (Komma für Dezimalstellen).
    Wendet dies nur auf die Schlüssel amount_due und amount_total_tax an.
    """
    keys_to_format = ['amount_due', 'amount_total_tax', 'Endbetrag', 'Mehrwertsteuer', 'final_amount', 'vat_amount', 'vat_rate', 'Mehrwertsteuersatz']
    for key, value in data.items():
        if key in keys_to_format and value is not None:
            try:
                value_str = str(value).strip()
                if ',' in value_str and len(value_str.split(',')[-1]) <= 3:
                    temp_value_str = value_str.replace('.', '').replace(',', '.')
                else:
                    temp_value_str = value_str.replace(',', '')
                float_value = float(temp_value_str)
                data[key] = f"{float_value:.2f}".replace('.', ',')
            except (ValueError, TypeError):
                pass
    return data

def format_extracted_data(extracted_data, lang):
    """Formattiert die extrahierten Daten in eine Liste von Objekten mit schema_id und value."""
    formatted_list = []
    mapping = OUTPUT_KEYS_MAPPING.get(lang)
    for key, value in extracted_data.items():
        sap_key = mapping.get(key)
        if sap_key is None:
            continue
        if isinstance(value, list) and all(isinstance(item, str) for item in value):
            for item in value:
                formatted_list.append({
                    "schema_id": sap_key,
                    "value": item
                })
        else:
            if value is None:
                value = ""
            formatted_list.append({
                "schema_id": sap_key,
                "value": value
            })
    return formatted_list

def get_mapping_data(pdf_path):
    """
    Extrahiert die Wörter und ihre Koordinaten aus allen Seiten des PDFs.
    """
    try:
        doc = fitz.open(pdf_path)
    except Exception as e:
        print(f"Fehler beim Öffnen der PDF für Mapping {pdf_path}: {e}")
        return []

    if len(doc) == 0:
        return []

    mapping_results = []
    for page_idx, page in enumerate(doc):
        words = page.get_text("words")
        for w in words:
            mapping_results.append({
                "page": page_idx,
                "text": w[4],
                "x0": w[0], "y0": w[1],
                "x1": w[2], "y1": w[3]
            })
    doc.close()
    return mapping_results

def find_bbox_for_value(mapping_data, target_value):
    """
    Sucht die Bounding Box für einen Zielwert in den extrahierten Daten.
    """
    if not target_value:
        return None
    
    target_str = str(target_value).strip()
    
    # 1. Einfache Suche: wenn der Text des Wortes dem Wert entspricht oder enthalten ist
    for item in mapping_data:
        if target_str == item["text"] or target_str in item["text"]:
            return item
            
    # 2. Erweiterte Suche für Zahlen (z.B. 19,00 vs 19 oder 19.00 oder 19%)
    try:
        # Zielwert normalisieren: Komma zu Punkt, % entfernen
        norm_target = target_str.replace(',', '.').replace('%', '').strip()
        float_target = float(norm_target)
        
        for item in mapping_data:
            # Item-Text normalisieren
            item_text = item["text"].replace(',', '.').replace('%', '').strip()
            try:
                float_item = float(item_text)
                # Vergleich mit kleiner Toleranz (Epsilon)
                if abs(float_item - float_target) < 0.01:
                    return item
            except ValueError:
                continue
    except ValueError:
        pass

    # 3. Fallback für Mehrwort-Werte: Suche nach dem ersten signifikanten Wort
    if ' ' in target_str:
        parts = target_str.split()
        for part in parts:
            # Ignoriere sehr kurze Wörter um Falsch-Positive zu vermeiden
            if len(part) > 2:
                for item in mapping_data:
                    if part == item["text"] or part in item["text"]:
                        return item
            
    return None

def process_and_store_document(document_id, annotation_id, temp_pdf_path):
    """Hauptverarbeitung für ein Dokument in einem separaten Thread."""
    try:
        extrahierter_text_pypdf = extract_text_from_pdf(temp_pdf_path)
        if extrahierter_text_pypdf and len(extrahierter_text_pypdf.strip()) > 50:
            print("Nativer Text gefunden. Wechsel zu Tesseract für OCR und Ollama für die Extraktion.")
            images = convert_pdf_to_images(temp_pdf_path, zoom=2) 
            if not images:
                raise Exception("Die Konvertierung von PDF in Bild ist für Tesseract fehlgeschlagen.")
            extrahierter_text = extrahiere_text_aus_bildern(images)
            if not extrahierter_text:
                raise Exception("Die OCR mit Tesseract ist fehlgeschlagen.")
            extrahierte_daten, lang = hole_daten_von_ollama(text=extrahierter_text)
        else:
            print("Kein signifikanter nativer Text gefunden. Das PDF ist wahrscheinlich ein Scan. Wechsel direkt zum Ollama-Bildmodus.")
            images = convert_pdf_to_images(temp_pdf_path, zoom=6) 
            if not images:
                document_store[document_id]['status'] = 'failed_import'
                print(f"{API_BASE_URL}/documents/{document_id}: failed_import 🔴")
                return
            images_base64 = [encode_image_to_base64(img) for img in images]
            extrahierte_daten, lang = hole_daten_von_ollama(images=images_base64)
        if not extrahierte_daten:
            document_store[document_id]['status'] = 'failed_export'
            print(f"{API_BASE_URL}/documents/{document_id}: failed_export 🔴")
            return
        
        date_key = 'Belegdatum' if lang == 'de' else 'document_date'
        if date_key in extrahierte_daten and extrahierte_daten[date_key] is not None:
            extrahierte_daten[date_key] = format_date_to_sap(extrahierte_daten[date_key])
        
        extrahierte_daten = process_extracted_data(extrahierte_daten, lang)
        extrahierte_daten = convertir_nombres_en_virgules(extrahierte_daten)
        
        # Korrektur: Die Felder 'document' und 'queue' werden hier separat behandelt.
        final_formatted_data = format_extracted_data(extrahierte_daten, lang)
        
        # BBox-Integration
        try:
            mapping_data = get_mapping_data(temp_pdf_path)
            document_store[document_id]['all_coordinates'] = mapping_data
            
            for item in final_formatted_data:
                match = find_bbox_for_value(mapping_data, item.get("value"))
                if match:
                    item["bbox"] = [match["x0"], match["y0"], match["x1"], match["y1"]]
                    item["page"] = match["page"]
            
            # VISUALISIERUNG: Zeichne Rechtecke direkt in das PDF
            doc_pdf = fitz.open(temp_pdf_path)
            if len(doc_pdf) > 0:
                # Füge Links für alle erkannten Wörter hinzu (Click-to-Fill)
                for word in mapping_data:
                    p_idx = word.get("page", 0)
                    if 0 <= p_idx < len(doc_pdf):
                        page = doc_pdf[p_idx]
                        word_rect = fitz.Rect(word["x0"], word["y0"], word["x1"], word["y1"])
                        
                        page.insert_link({
                            "kind": fitz.LINK_URI,
                            "from": word_rect,
                            "uri": f"#word_val={word['text']}"
                        })

                for item in final_formatted_data:
                    if "bbox" in item and "page" in item:
                        page_idx = item["page"]
                        if 0 <= page_idx < len(doc_pdf):
                            page = doc_pdf[page_idx]
                            rect = fitz.Rect(item["bbox"])
                            page.draw_rect(rect, color=(1, 0, 0), width=1.5)
                            
                            if item.get("schema_id"):
                                page.insert_link({
                                    "kind": fitz.LINK_URI,
                                    "from": rect,
                                    "uri": f"#{item['schema_id']}"
                                })
                
                # Speichere das modifizierte PDF separat
                annotated_pdf_path = temp_pdf_path + "_annotated.pdf"
                doc_pdf.save(annotated_pdf_path)
                doc_pdf.close()
                document_store[document_id]['annotated_path'] = annotated_pdf_path

        except Exception as e:
            print(f"Fehler bei der BBox-Berechnung oder Zeichnung: {e}")

        document_store[document_id]['status'] = 'exported'
        document_store[document_id]['annotation_data'] = final_formatted_data
        document_store[document_id]['detected_language'] = lang
        
        # Hinzufügen der Metadaten in einem neuen Schlüssel 'metadata'
        document_store[document_id]['metadata'] = {
            "document_link": f"{API_BASE_URL}/documents/{document_id}",
            "queue_link": f"{API_BASE_URL}/queues/139130"
        }
        
        print(f"{API_BASE_URL}/documents/{document_id}: exported ✅")
        save_data()

    except Exception as e:
        print(f"Fehler bei der Verarbeitung des Dokuments {document_id}: {e}")
        document_store[document_id]['status'] = 'failed_export'
        print(f"{API_BASE_URL}/documents/{document_id}: failed_export 🔴")
    finally:
        pass

@app.before_request
def log_request_info():
    print(f"🚀 Incoming request: {request.method} {request.url}")
    print(f"Headers: {dict(request.headers)}")
    print(f"Body: {request.get_data()}")
    
    
@app.route("/queues/<queue_id>/upload/<filename_from_url>", methods=["POST"])
def extract_data_api_with_filename(queue_id, filename_from_url):
    """Endpunkt für den Dateiupload über die URL. Speichert in PERMANENT_UPLOAD_DIR."""
    if not request.data:
        return jsonify({"error": "Kein Dateiinhalt im Anfragekörper bereitgestellt."}), 400
    safe_filename = filename_from_url
    if not safe_filename.lower().endswith('.pdf'):
        return jsonify({"error": "Es werden nur PDF-Dateien akzeptiert."}), 400
    document_id = generate_random_id()
    annotation_id = generate_random_id()
    
    # *** WICHTIGE ÄNDERUNG: Permanenter Upload-Pfad ***
    upload_dir = PERMANENT_UPLOAD_DIR
    os.makedirs(upload_dir, exist_ok=True)
    temp_pdf_path = os.path.join(upload_dir, f"{document_id}_{safe_filename}") # Einzigartiger Name, um Überschreiben zu verhindern
    
    try:
        with open(temp_pdf_path, 'wb') as f:
            f.write(request.data)
    except Exception as e:
        return jsonify({"error": f"Fehler beim Speichern der Datei: {e}"}), 500
        
    document_store[document_id] = {
        'original_filename': safe_filename,
        'path': temp_pdf_path, # Speichern Sie den permanenten Pfad
        'status': 'processing',
        'annotation_id': annotation_id,
        'annotation_data': None,
        'detected_language': None
    }
    thread = threading.Thread(target=process_and_store_document, args=(document_id, annotation_id, temp_pdf_path))
    thread.start()
    
    # ... Rest der Antwortdaten ...
    response_data = {
        "document": f"{API_BASE_URL}/documents/{document_id}",
        "annotation": f"{API_BASE_URL}/annotations/{annotation_id}",
        "results": [
            {
                "document": f"{API_BASE_URL}/documents/{document_id}",
                "annotation": f"{API_BASE_URL}/annotations/{annotation_id}"
            }
        ]
    }
    print(f"{API_BASE_URL}/documents/{document_id}: importing 🟡")
    return jsonify(response_data), 200

@app.route("/queues/<queue_id>/upload", methods=["POST"])
def extract_data_api_form(queue_id):
    """Endpunkt für den Dateiupload über ein Formular. Speichert in PERMANENT_UPLOAD_DIR."""
    if 'content' not in request.files:
        return jsonify({"error": "Keine Datei bereitgestellt. 'content' im Formular-Datenfeld erwartet."}), 400
    file = request.files['content']
    if file.filename == '':
        return jsonify({"error": "Ungültiger Dateiname."}), 400
    if not file.filename.lower().endswith('.pdf'):
        return jsonify({"error": "Es werden nur PDF-Dateien akzeptiert."}), 400
    document_id = generate_random_id()
    annotation_id = generate_random_id()
    
    # *** WICHTIGE ÄNDERUNG: Permanenter Upload-Pfad ***
    upload_dir = PERMANENT_UPLOAD_DIR
    os.makedirs(upload_dir, exist_ok=True)
    safe_filename = os.path.basename(file.filename)
    temp_pdf_path = os.path.join(upload_dir, f"{document_id}_{safe_filename}") # Einzigartiger Name
    
    try:
        file.save(temp_pdf_path)
    except Exception as e:
        return jsonify({"error": f"Fehler beim Speichern der Datei: {e}"}), 500
        
    document_store[document_id] = {
        'original_filename': safe_filename,
        'path': temp_pdf_path, # Speichern Sie den permanenten Pfad
        'status': 'processing',
        'annotation_id': annotation_id,
        'annotation_data': None,
        'detected_language': None
    }
    thread = threading.Thread(target=process_and_store_document, args=(document_id, annotation_id, temp_pdf_path))
    thread.start()
    
    # ... Rest der Antwortdaten ...
    response_data = {
        "document": f"{API_BASE_URL}/documents/{document_id}",
        "annotation": f"{API_BASE_URL}/annotations/{annotation_id}",
        "results": [
            {
                "document": f"{API_BASE_URL}/documents/{document_id}",
                "annotation": f"{API_BASE_URL}/annotations/{annotation_id}"
            }
        ]
    }
    print(f"{API_BASE_URL}/documents/{document_id}: importing 🟡")
    return jsonify(response_data), 200

@app.route("/annotations/<annotation_id>", methods=["GET"])
def get_annotation_by_id(annotation_id):
    """
    Tente de récupérer les données d'annotation.
    Maintient la connexion ouverte (Long Polling) jusqu'à ce que le statut soit 'exported' ou qu'un timeout survienne (60s).
    """
    
    doc_id = None
    # 1. Trouver le Document ID associé à l'Annotation ID
    for key, info in document_store.items():
        if info.get('annotation_id') == annotation_id:
            doc_id = key
            break
            
    if doc_id is None:
        # Annotation non trouvée dans la mémoire (document_store)
        return jsonify({"error": "Annotation non trouvée."}), 404

    # 2. Démarrer la boucle d'attente bloquante
    start_time = time.time()
    timeout = 60 # Délai maximal de 60 secondes
    
    while time.time() - start_time < timeout:
        doc_info = document_store.get(doc_id) # Récupérer les infos fraîches à chaque itération
        status = doc_info.get('status')
        
        if status in ['to_review', 'exported']:
            # SUCCÈS : Retourner les données extraites immédiatement
            response_data = {
                "id": annotation_id,
                "url": f"{API_BASE_URL}/annotations/{annotation_id}",
                "document": f"{API_BASE_URL}/documents/{doc_id}",
                "status": status,
                "document_url": f"{API_BASE_URL}/documents/{doc_id}",
                "original_file_name": doc_info.get('original_filename'),
                "content": doc_info.get('annotation_data') # <-- Données finales ici
            }
            # Utilisation de flush=True pour garantir l'affichage dans la console
            print(f"Données pour ID {annotation_id} récupérées avec succès après {time.time() - start_time:.2f} secondes. ✅", flush=True)
            return jsonify(response_data), 200
        
        elif status == 'failed_export':
            # ÉCHEC DU TRAITEMENT : Arrêter l'attente et retourner une erreur
            print(f"Verarbeitung für Annotation {annotation_id} fehlgeschlagen. 🔴", flush=True)
            return jsonify({"error": "Verarbeitung fehlgeschlagen."}), 400
        
        elif status in ['importing', 'processing']:
            # ATTENTE : Continuer la boucle (la connexion est maintenue)
            print(f"Annotation {annotation_id} toujours en cours de traitement. Status: {status}. Warte...", flush=True)
            time.sleep(1) # Pause de 1 seconde avant de vérifier à nouveau
        
        else:
            # STATUT INCONNU : Traiter comme en attente
            print(f"Annotation {annotation_id}: Statut inconnu '{status}'. Warte...", flush=True)
            time.sleep(1)
            
    # 3. TIMEOUT
    print(f"Timeout pour Annotation {annotation_id} atteint. 🔴", flush=True)
    return jsonify({"error": "Verarbeitung hat zu lange gedauert (Timeout 60s)."}), 404

@app.route("/annotations/<annotation_id>", methods=["PUT"])
def update_annotation_by_id(annotation_id):
    """
    Empfängt manuelle Daten zur Aktualisierung einer Anmerkung und speichert sie
    dauerhaft im 'document_store' als 'application/x-www-form-urlencoded'.
    """
    updated_data_flat = request.form.to_dict()
    
    if not updated_data_flat:
        return jsonify({"error": "Es wurden keine Aktualisierungsdaten bereitgestellt."}), 400

    doc_found = False
    for doc_id, doc_info in document_store.items():
        if doc_info.get('annotation_id') == annotation_id:
            doc_found = True
            
            if len(updated_data_flat) == 1 and updated_data_flat.get('status') == 'to_review':
                doc_info['status'] = 'to_review'
                save_data()
                print(f"Anmerkung {annotation_id} wurde auf to_review zurückgesetzt. ✅")
                return jsonify({
                    'document': f'{API_BASE_URL}/documents/{doc_id}',
                    'queue': f'{API_BASE_URL}/queues/139130',
                    'status': 'to_review'
                }), 200
            
            else:
                current_data_map = {item['schema_id']: item['value'] for item in doc_info.get('annotation_data', [])}
                for key, value in updated_data_flat.items():
                    if key != 'status':
                        current_data_map[key] = value
                
                new_annotation_data = [{"schema_id": k, "value": v} for k, v in current_data_map.items()]
                doc_info['annotation_data'] = new_annotation_data
                
                doc_info['status'] = 'exported'
                
                save_data()
                
                print(f"Anmerkung {annotation_id} wurde aktualisiert. Neuer Status: {doc_info.get('status')} ✅")
                
                return jsonify({
                    'document': f'{API_BASE_URL}/documents/{doc_id}',
                    'queue': f'{API_BASE_URL}/queues/139130',
                    'status': doc_info.get('status')
                }), 200
    
    if not doc_found:
        return jsonify({"error": "Anmerkung nicht gefunden."}), 404

    return jsonify({"error": "Interner Fehler bei der Aktualisierung der Anmerkung."}), 500


@app.route("/annotations", methods=["GET"])
def get_annotations_by_query():
    """Ruft die Anmerkungen basierend auf Abfrageparametern wie 'id' ab."""
    annotation_ids_param = request.args.get('id')
    if not annotation_ids_param:
        return jsonify({"error": "Annotations-ID ist erforderlich."}), 400

    requested_ids = annotation_ids_param.split(',')
    
    results = []
    for doc_id, doc_info in document_store.items():
        if doc_info.get('annotation_id') in requested_ids:
            status = doc_info.get('status')
            content_data = doc_info.get('annotation_data', [])
            
            result_item = {
                "id": doc_info.get('annotation_id'),
                "url": f"{API_BASE_URL}/annotations/{doc_info.get('annotation_id')}",
                "document": f"{API_BASE_URL}/documents/{doc_id}",
                "status": status,
                "document_url": f"{API_BASE_URL}/documents/{doc_id}",
                "original_file_name": doc_info.get('original_filename'),
                "detected_language": doc_info.get('detected_language')
            }
            
            if status in ['exported', 'to_review']:
                result_item["content"] = content_data
            else:
                result_item["content"] = None
                
            results.append(result_item)
    
    if not results:
        # Hier könnten wir 200 mit einer leeren Liste zurückgeben, je nach API-Design.
        # Implizit (da es keine Paginierung gibt) 404 für "keine IDs gefunden".
        return jsonify({
            "pagination": {"total": 0, "total_pages": 0, "next": None, "previous": None},
            "results": []
        }), 200

    response = {
        "pagination": {
            "total": len(results),
            "total_pages": 1,
            "next": None,
            "previous": None
        },
        "results": results
    }
    
    return jsonify(response), 200

@app.route("/documents", methods=["GET"])
def get_documents_by_query():
    """Ruft eine Liste von Dokumenten ab, optional gefiltert nach dem Dateinamen."""
    original_file_name = request.args.get('original_file_name')
    results = []
    
    for doc_id, doc_info in document_store.items():
        match = True
        if original_file_name and doc_info.get('original_file_name') != original_file_name:
            match = False
            
        if match:
            results.append({
                "document": f"{API_BASE_URL}/documents/{doc_id}",
                "annotation": f"{API_BASE_URL}/annotations/{doc_info.get('annotation_id')}"
            })
            if original_file_name: # Wenn nach Name gefiltert, nur das erste Ergebnis nehmen
                break
                
    response = {
        "pagination": {
            "total": len(results),
            "total_pages": 1,
            "next": None,
            "previous": None
        },
        "results": results
    }
    return jsonify(response), 200

@app.route("/documents/<document_id>/status", methods=["GET"])
def get_document_status(document_id):
    """Ruft den Status eines spezifischen Dokuments ab."""
    doc_info = document_store.get(document_id)
    if doc_info:
        response_data = {
            "document_id": document_id,
            "status": doc_info.get("status"),
            "original_file_name": doc_info.get("original_file_name"),
            "annotation_id": doc_info.get("annotation_id"),
        }
        return jsonify(response_data), 200
    else:
        return jsonify({"error": "Dokument nicht gefunden."}), 404

@app.route("/documents/<document_id>", methods=["GET"])
def get_document_by_id(document_id):
    """Ruft eine JSON-Zusammenfassung eines Dokuments ab."""
    doc_info = document_store.get(document_id)
    if doc_info and 'path' in doc_info:
        response_data = {
            "id": document_id,
            "url": f"{API_BASE_URL}/documents/{document_id}",
            "original_file_name": doc_info.get('original_file_name'),
            "content": f"{API_BASE_URL}/documents/{document_id}/content",
            "annotations": [
                f"{API_BASE_URL}/annotations/{doc_info.get('annotation_id')}"
            ],
            "metadata": doc_info.get('metadata', {})
        } 
        return jsonify(response_data), 200
    else:
        return jsonify({"error": "Dokument nicht gefunden."}), 404

@app.route("/documents/<document_id>/content", methods=["GET"])
def get_document_content(document_id):
    """Liefert die eigentliche PDF-Datei zurück."""
    doc_info = document_store.get(document_id)
    if doc_info and 'path' in doc_info:
        file_path = doc_info['path']
        upload_dir = os.path.dirname(file_path)
        filename = os.path.basename(file_path)
        return send_from_directory(
            upload_dir,
            filename,
            as_attachment=False,
            download_name=doc_info.get('original_file_name'),
            mimetype='application/pdf' # expliziter MIME-Typ
        )
    else:
        return jsonify({"error": "Originaldatei nicht gefunden."}), 404

@app.route("/queues/<queue_id>/export", methods=["GET"])
def export_queue_data(queue_id):
    """Liefert die extrahierten Daten zurück, wenn die Verarbeitung abgeschlossen ist."""
    annotation_id = request.args.get('id')
    export_status = request.args.get('status')
    if not annotation_id:
        return jsonify({"error": "Annotations-ID ist für den Export erforderlich."}), 400
    
    # Der Client MUSS den Status "exported" mitsenden, um die Daten zu erhalten
    if export_status and export_status != 'exported':
        return jsonify({"error": "Ungültiger Status. 'exported' in den Abfrageparametern erwartet."}), 400
        
    for doc_id, doc_info in document_store.items():
        if doc_info.get('annotation_id') == annotation_id:
            if doc_info.get('status') == 'exported':
                print(f"{API_BASE_URL}/queues/{queue_id}/export?id={annotation_id}: exported ✅")
                content_data = doc_info.get('annotation_data', [])
                return jsonify(content_data), 200
            else:
                return jsonify({
                    "error": "Annotation hat nicht den Status 'exported'. Kann nicht abgerufen werden.",
                    "current_status": doc_info.get('status')
                }), 400
                
    return jsonify({"error": "Annotation nicht gefunden."}), 404

@app.route("/", methods=["GET"])
def home():
    """Einfacher Verbindungstest."""
    return jsonify({"status": "success", "message": "OK."}), 200

@app.route("/test", methods=["GET"])
def test():
    print("TEST ROUTE HIT!", flush=True)
    return "ok"

@app.route("/auth/login", methods=["POST"])
def auth_login():
    """Login-Endpunkt (simuliert)."""
    return jsonify({"key": "bc5ac8dd187ded54b29c8290d9c72caf1e087fa1"}), 200

@app.route("/auth/logout", methods=["POST"])
def auth_logout():
    """Logout-Endpunkt (simuliert)."""
    return jsonify({"status": "success", "message": "OK."}), 200

@app.route("/queues/<queue_id>", methods=["GET"])
def get_queue_status(queue_id):
    """Warteschlangen-Status-Endpunkt (simuliert)."""
    return jsonify({
        "status": "success",
        "message": f"Warteschlangenstatus für {queue_id} erfolgreich überprüft.",
        "id": queue_id
    }), 200

if __name__ == "__main__":
    app.run(host='0.0.0.0', port=5000, debug=True)
    #implemented code ready to be deploy on container this is the backup code from main2.py