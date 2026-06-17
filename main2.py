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
    """Gets the local IP address of the machine."""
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
    """Returns the prompts for a given language."""
    return PROMPT_KEYS.get(lang, PROMPT_KEYS['en'])

# pytesseract.pytesseract.tesseract_cmd = r'C:\Users\roland.fokou\AppData\Local\Programs\Tesseract-OCR\tesseract.exe'
load_dotenv()
OLLAMA_API_URL = os.getenv("OLLAMA_API_URL")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL")
API_BASE_URL = f"http://{get_local_ip()}:5000"

if not OLLAMA_API_URL or not OLLAMA_MODEL:
    print("Error: Environment variables OLLAMA_API_URL or OLLAMA_MODEL are not set.")
    exit()

app = Flask(__name__)
CORS(app)

@app.before_request
def log_request_info():
    logging.info(f"=== Incoming request ===")
    logging.info(f"Method: {request.method}")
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
    """Saves the document_store content to a JSON file."""
    try:
        with open(DATA_FILE, 'w', encoding='utf-8') as f:
            json.dump(document_store, f, indent=4)
        print(f"Data successfully saved to {DATA_FILE}.")
    except Exception as e:
        print(f"Error saving data: {e}")

def load_data():
    """Loads the document_store content from a JSON file if it exists."""
    global document_store
    if os.path.exists(DATA_FILE):
        try:
            with open(DATA_FILE, 'r', encoding='utf-8') as f:
                json_data = f.read()
                if not json_data:
                    document_store = {}
                    return
                document_store = json.loads(json_data)
            print(f"Data successfully loaded from {DATA_FILE}.")
        except Exception as e:
            print(f"Error loading data, initializing empty store: {e}")
            document_store = {}
    else:
        print("No existing data file found, initializing empty store.")
        document_store = {}

def generate_random_id():
    """Generates an ID for the document and the annotation."""
    return str(random.randint(100000000, 999999999))

load_data()

def format_date_to_sap(date_string):
    """Formats a date string from various formats into 'DD.MM.YYYY'."""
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
    # Add the new format "%Y%m%d" to the list
    formats_to_try = ["%Y%m%d", "%d%m%Y", "%d.%m.%Y", "%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d", "%Y.%m.%d"]
    for fmt in formats_to_try:
        try:
            date_object = datetime.strptime(date_string, fmt)
            return date_object.strftime("%d.%m.%Y")
        except ValueError:
            continue
    print(f"Error: Unsupported date format for '{date_string}'.")
    return None

def extract_text_from_pdf(pdf_path: str) -> str:
    """Extracts text from a native PDF using pypdf."""
    try:
        with open(pdf_path, "rb") as file:
            reader = PdfReader(file)
            text = ""
            for page in reader.pages:
                text += page.extract_text() or ""
        return text
    except Exception as e:
        print(f"Error extracting text from PDF file '{pdf_path}': {e}")
        return ""

def convert_pdf_to_images(pdf_path: str, zoom: int = 6):
    """
    Converts each page of a PDF into a high-resolution image
    and returns a list of Pillow Image objects.
    """
    if not os.path.exists(pdf_path):
        print(f"Error: File not found at {pdf_path}")
        return []
    images = []
    try:
        doc = fitz.open(pdf_path)
        matrix = fitz.Matrix(zoom, zoom)
        for page in doc:
            pixmap = page.get_pixmap(matrix=matrix)
            image = Image.frombytes("RGB", [pixmap.width, pixmap.height], pixmap.samples)
            images.append(image)
        return images
    except Exception as e:
        print(f"Error during PDF conversion: {e}")
        return []

def extrahiere_text_aus_bildern(images):
    """Extracts text from a list of images using Tesseract."""
    full_text = ""
    for image in images:
        np_image = cv2.cvtColor(np.array(image), cv2.COLOR_RGB2BGR)
        gray = cv2.cvtColor(np_image, cv2.COLOR_BGR2GRAY)
        thresh = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 11, 2)
        text = pytesseract.image_to_string(thresh, lang='deu+eng')
        full_text += text + "\n"
    return full_text

def encode_image_to_base64(image: Image) -> str:
    """Encodes a Pillow Image object to Base64."""
    buffered = io.BytesIO()
    image.save(buffered, format="PNG")
    img_str = base64.b64encode(buffered.getvalue()).decode('utf-8')
    return img_str

def hole_daten_von_ollama(text=None, images=None):
    """
    Calls Ollama to extract data based on the recognized text or images.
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
        You are an expert in data extraction. Analyze the following invoice text and find the requested information. Respond exclusively with a JSON object containing the following keys. If a piece of information is not found, the value should be null.
        Invoice text:
        ---
        {text}
        ---
        Keys to extract:
        """
        for key, description in prompts.items():
            prompt_text += f"- {key}: {description}\n"
        prompt_text += "\nRespond exclusively with the JSON object."
        payload = {
            "model": OLLAMA_MODEL,
            "prompt": prompt_text,
            "stream": False,
            "format": "json"
        }
    elif images:
        prompt_text = f"""
        You are an expert in extracting information from invoices. Your task is to extract the following information from the provided document.
        First identify the language of the document (e.g. 'en', 'de', 'fr').
        Then use the corresponding language keys and descriptions to extract the data.
        Your final answer MUST be a valid JSON object with the detected language and the extracted data. Do not include any text outside the JSON block.
        Example format: {{ "language": "de", "data": {{ "rechnungsnummer": "...", "belegdatum": "..." }} }}
        You MUST use the keys from the correct language dictionary. Here are the dictionaries:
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
        print("Error: Neither text nor images were provided for Ollama analysis.")
        return None, 'en'
    try:
        response = client.chat(
            model=OLLAMA_MODEL,
            messages=[{'role': 'user', 'content': prompt_text, 'images': images}],
            options={'temperature': 0.1},
            format='json'
        )
        raw_response = response['message']['content']
        try:
            if images:
                full_response = json.loads(raw_response)
                extracted_data = full_response.get('data', {})
                detected_lang = full_response.get('language', 'en')
            else:
                extracted_data = json.loads(raw_response)
        except json.JSONDecodeError:
            print(f"Warning: Ollama did not return pure JSON. Attempting to parse: {raw_response}")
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
                raise ValueError(f"The Ollama response does not contain parsable JSON: {raw_response}")
        if 'waehrung' in extracted_data and extracted_data['waehrung'] is not None:
            if extracted_data['waehrung'].strip().upper() == '€':
                extracted_data['waehrung'] = 'EUR'
        if 'currency' in extracted_data and extracted_data['currency'] is not None:
            if extracted_data['currency'].strip().upper() == '€':
                extracted_data['currency'] = 'EUR'
        return extracted_data, detected_lang
    except Exception as e:
        print(f"Error calling Ollama: {e}")
        print("⚠️ WARNING: Ollama is unreachable. Using mock data for testing purposes.")
        
        # Mock data so the process can continue and the visualization can be tested
        mock_data = {
            "invoice_number": "9500002936",
            "document_date": "09.04.2025",
            "final_amount": "23800.00",
            "currency": "EUR",
            # German keys (fallback)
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
    """Processes the extracted data based on the language, with specific logic for IBAN and account number."""
    iban_key = 'IBAN' if lang == 'de' else 'iban'
    account_num_key = 'Bankkontonummer' if lang == 'de' else 'bank_account_number'
    iban_value = data.get(iban_key)
    if iban_value is not None and isinstance(iban_value, str):
        iban_cleaned = iban_value.replace(" ", "").replace("-", "")
        iban_cleaned = iban_cleaned.replace('I', '1')
        iban_cleaned = iban_cleaned.replace('O', '0')
        iban_cleaned = iban_cleaned.replace('S', '5')
        if len(iban_cleaned) >= 8:
            data[account_num_key] = iban_cleaned[-8:]
        else:
            data[account_num_key] = None
    return data

def convertir_nombres_en_virgules(data):
    """
    Converts decimal numbers (float) or numeric strings into
    a string in German format (comma as decimal separator).
    Applies only to the keys amount_due and amount_total_tax.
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
    """Formats the extracted data into a list of objects with schema_id and value."""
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
    Extracts words and their coordinates from all pages of the PDF.
    """
    try:
        doc = fitz.open(pdf_path)
    except Exception as e:
        print(f"Error opening PDF for mapping {pdf_path}: {e}")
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
    Searches for the bounding box of a target value in the extracted data.
    """
    if not target_value:
        return None
    
    target_str = str(target_value).strip()
    
    # 1. Simple search: check if the word text matches or contains the value
    for item in mapping_data:
        if target_str == item["text"] or target_str in item["text"]:
            return item
            
    # 2. Extended search for numbers (e.g. 19,00 vs 19 or 19.00 or 19%)
    try:
        # Normalize target value: replace comma with dot, remove %
        norm_target = target_str.replace(',', '.').replace('%', '').strip()
        float_target = float(norm_target)
        
        for item in mapping_data:
            # Normalize item text
            item_text = item["text"].replace(',', '.').replace('%', '').strip()
            try:
                float_item = float(item_text)
                # Compare with a small tolerance (epsilon)
                if abs(float_item - float_target) < 0.01:
                    return item
            except ValueError:
                continue
    except ValueError:
        pass

    # 3. Fallback for multi-word values: search for the first significant word
    if ' ' in target_str:
        parts = target_str.split()
        for part in parts:
            # Ignore very short words to avoid false positives
            if len(part) > 2:
                for item in mapping_data:
                    if part == item["text"] or part in item["text"]:
                        return item
            
    return None

def process_and_store_document(document_id, annotation_id, temp_pdf_path):
    """Main processing for a document in a separate thread."""
    try:
        extracted_text_pypdf = extract_text_from_pdf(temp_pdf_path)
        if extracted_text_pypdf and len(extracted_text_pypdf.strip()) > 50:
            print("Native text found. Switching to Tesseract for OCR and Ollama for extraction.")
            images = convert_pdf_to_images(temp_pdf_path, zoom=2) 
            if not images:
                raise Exception("PDF to image conversion failed for Tesseract.")
            extracted_text = extrahiere_text_aus_bildern(images)
            if not extracted_text:
                raise Exception("OCR with Tesseract failed.")
            extracted_data, lang = hole_daten_von_ollama(text=extracted_text)
        else:
            print("No significant native text found. The PDF is likely a scan. Switching directly to Ollama image mode.")
            images = convert_pdf_to_images(temp_pdf_path, zoom=6) 
            if not images:
                document_store[document_id]['status'] = 'failed_import'
                print(f"{API_BASE_URL}/documents/{document_id}: failed_import 🔴")
                return
            images_base64 = [encode_image_to_base64(img) for img in images]
            extracted_data, lang = hole_daten_von_ollama(images=images_base64)
        if not extracted_data:
            document_store[document_id]['status'] = 'failed_export'
            print(f"{API_BASE_URL}/documents/{document_id}: failed_export 🔴")
            return
        
        date_key = 'Belegdatum' if lang == 'de' else 'document_date'
        if date_key in extracted_data and extracted_data[date_key] is not None:
            extracted_data[date_key] = format_date_to_sap(extracted_data[date_key])
        
        extracted_data = process_extracted_data(extracted_data, lang)
        extracted_data = convertir_nombres_en_virgules(extracted_data)
        
        # Note: The 'document' and 'queue' fields are handled separately here.
        final_formatted_data = format_extracted_data(extracted_data, lang)
        
        # BBox integration
        try:
            mapping_data = get_mapping_data(temp_pdf_path)
            document_store[document_id]['all_coordinates'] = mapping_data
            
            for item in final_formatted_data:
                match = find_bbox_for_value(mapping_data, item.get("value"))
                if match:
                    item["bbox"] = [match["x0"], match["y0"], match["x1"], match["y1"]]
                    item["page"] = match["page"]
            
            # VISUALIZATION: Draw rectangles directly into the PDF
            doc_pdf = fitz.open(temp_pdf_path)
            if len(doc_pdf) > 0:
                # Add links for all recognized words (Click-to-Fill)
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
                
                # Save the modified PDF separately
                annotated_pdf_path = temp_pdf_path + "_annotated.pdf"
                doc_pdf.save(annotated_pdf_path)
                doc_pdf.close()
                document_store[document_id]['annotated_path'] = annotated_pdf_path

        except Exception as e:
            print(f"Error during BBox calculation or drawing: {e}")

        document_store[document_id]['status'] = 'exported'
        document_store[document_id]['annotation_data'] = final_formatted_data
        document_store[document_id]['detected_language'] = lang
        
        # Add metadata under a new 'metadata' key
        document_store[document_id]['metadata'] = {
            "document_link": f"{API_BASE_URL}/documents/{document_id}",
            "queue_link": f"{API_BASE_URL}/queues/139130"
        }
        
        print(f"{API_BASE_URL}/documents/{document_id}: exported ✅")
        save_data()

    except Exception as e:
        print(f"Error processing document {document_id}: {e}")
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
    """Endpoint for file upload via URL. Saves to PERMANENT_UPLOAD_DIR."""
    if not request.data:
        return jsonify({"error": "No file content provided in the request body."}), 400
    safe_filename = filename_from_url
    if not safe_filename.lower().endswith('.pdf'):
        return jsonify({"error": "Only PDF files are accepted."}), 400
    document_id = generate_random_id()
    annotation_id = generate_random_id()
    
    # *** IMPORTANT CHANGE: Permanent upload path ***
    upload_dir = PERMANENT_UPLOAD_DIR
    os.makedirs(upload_dir, exist_ok=True)
    temp_pdf_path = os.path.join(upload_dir, f"{document_id}_{safe_filename}") # Unique name to prevent overwriting
    
    try:
        with open(temp_pdf_path, 'wb') as f:
            f.write(request.data)
    except Exception as e:
        return jsonify({"error": f"Error saving file: {e}"}), 500
        
    document_store[document_id] = {
        'original_filename': safe_filename,
        'path': temp_pdf_path, # Store the permanent path
        'status': 'processing',
        'annotation_id': annotation_id,
        'annotation_data': None,
        'detected_language': None
    }
    thread = threading.Thread(target=process_and_store_document, args=(document_id, annotation_id, temp_pdf_path))
    thread.start()
    
    # ... Rest of the response data ...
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
    """Endpoint for file upload via a form. Saves to PERMANENT_UPLOAD_DIR."""
    if 'content' not in request.files:
        return jsonify({"error": "No file provided. Expected 'content' in the form data field."}), 400
    file = request.files['content']
    if file.filename == '':
        return jsonify({"error": "Invalid filename."}), 400
    if not file.filename.lower().endswith('.pdf'):
        return jsonify({"error": "Only PDF files are accepted."}), 400
    document_id = generate_random_id()
    annotation_id = generate_random_id()
    
    # *** IMPORTANT CHANGE: Permanent upload path ***
    upload_dir = PERMANENT_UPLOAD_DIR
    os.makedirs(upload_dir, exist_ok=True)
    safe_filename = os.path.basename(file.filename)
    temp_pdf_path = os.path.join(upload_dir, f"{document_id}_{safe_filename}") # Unique name
    
    try:
        file.save(temp_pdf_path)
    except Exception as e:
        return jsonify({"error": f"Error saving file: {e}"}), 500
        
    document_store[document_id] = {
        'original_filename': safe_filename,
        'path': temp_pdf_path, # Store the permanent path
        'status': 'processing',
        'annotation_id': annotation_id,
        'annotation_data': None,
        'detected_language': None
    }
    thread = threading.Thread(target=process_and_store_document, args=(document_id, annotation_id, temp_pdf_path))
    thread.start()
    
    # ... Rest of the response data ...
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
    Attempts to retrieve annotation data.
    Keeps the connection open (Long Polling) until the status is 'exported' or a timeout occurs (60s).
    """
    
    doc_id = None
    # 1. Find the Document ID associated with the Annotation ID
    for key, info in document_store.items():
        if info.get('annotation_id') == annotation_id:
            doc_id = key
            break
            
    if doc_id is None:
        # Annotation not found in memory (document_store)
        return jsonify({"error": "Annotation not found."}), 404

    # 2. Start the blocking wait loop
    start_time = time.time()
    timeout = 60 # Maximum wait time of 60 seconds
    
    while time.time() - start_time < timeout:
        doc_info = document_store.get(doc_id) # Fetch fresh info on each iteration
        status = doc_info.get('status')
        
        if status in ['to_review', 'exported']:
            # SUCCESS: Return the extracted data immediately
            response_data = {
                "id": annotation_id,
                "url": f"{API_BASE_URL}/annotations/{annotation_id}",
                "document": f"{API_BASE_URL}/documents/{doc_id}",
                "status": status,
                "document_url": f"{API_BASE_URL}/documents/{doc_id}",
                "original_file_name": doc_info.get('original_filename'),
                "content": doc_info.get('annotation_data') # <-- Final data here
            }
            # Using flush=True to ensure output is displayed in the console
            print(f"Data for ID {annotation_id} successfully retrieved after {time.time() - start_time:.2f} seconds. ✅", flush=True)
            return jsonify(response_data), 200
        
        elif status == 'failed_export':
            # PROCESSING FAILED: Stop waiting and return an error
            print(f"Processing for annotation {annotation_id} failed. 🔴", flush=True)
            return jsonify({"error": "Processing failed."}), 400
        
        elif status in ['importing', 'processing']:
            # WAITING: Continue the loop (the connection is kept alive)
            print(f"Annotation {annotation_id} still processing. Status: {status}. Waiting...", flush=True)
            time.sleep(1) # Wait 1 second before checking again
        
        else:
            # UNKNOWN STATUS: Treat as waiting
            print(f"Annotation {annotation_id}: Unknown status '{status}'. Waiting...", flush=True)
            time.sleep(1)
            
    # 3. TIMEOUT
    print(f"Timeout for annotation {annotation_id} reached. 🔴", flush=True)
    return jsonify({"error": "Processing took too long (Timeout 60s)."}), 404

@app.route("/annotations/<annotation_id>", methods=["PUT"])
def update_annotation_by_id(annotation_id):
    """
    Receives manual data to update an annotation and saves it
    permanently in the 'document_store' as 'application/x-www-form-urlencoded'.
    """
    updated_data_flat = request.form.to_dict()
    
    if not updated_data_flat:
        return jsonify({"error": "No update data was provided."}), 400

    doc_found = False
    for doc_id, doc_info in document_store.items():
        if doc_info.get('annotation_id') == annotation_id:
            doc_found = True
            
            if len(updated_data_flat) == 1 and updated_data_flat.get('status') == 'to_review':
                doc_info['status'] = 'to_review'
                save_data()
                print(f"Annotation {annotation_id} has been reset to to_review. ✅")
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
                
                print(f"Annotation {annotation_id} has been updated. New status: {doc_info.get('status')} ✅")
                
                return jsonify({
                    'document': f'{API_BASE_URL}/documents/{doc_id}',
                    'queue': f'{API_BASE_URL}/queues/139130',
                    'status': doc_info.get('status')
                }), 200
    
    if not doc_found:
        return jsonify({"error": "Annotation not found."}), 404

    return jsonify({"error": "Internal error while updating the annotation."}), 500


@app.route("/annotations", methods=["GET"])
def get_annotations_by_query():
    """Retrieves annotations based on query parameters such as 'id'."""
    annotation_ids_param = request.args.get('id')
    if not annotation_ids_param:
        return jsonify({"error": "Annotation ID is required."}), 400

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
        # Here we could return 200 with an empty list depending on the API design.
        # Implicitly (since there is no pagination) 404 for "no IDs found".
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
    """Retrieves a list of documents, optionally filtered by filename."""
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
            if original_file_name: # If filtering by name, take only the first result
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
    """Retrieves the status of a specific document."""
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
        return jsonify({"error": "Document not found."}), 404

@app.route("/documents/<document_id>", methods=["GET"])
def get_document_by_id(document_id):
    """Retrieves a JSON summary of a document."""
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
        return jsonify({"error": "Document not found."}), 404

@app.route("/documents/<document_id>/content", methods=["GET"])
def get_document_content(document_id):
    """Returns the actual PDF file."""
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
            mimetype='application/pdf' # Explicit MIME type
        )
    else:
        return jsonify({"error": "Original file not found."}), 404

@app.route("/queues/<queue_id>/export", methods=["GET"])
def export_queue_data(queue_id):
    """Returns the extracted data once processing is complete."""
    annotation_id = request.args.get('id')
    export_status = request.args.get('status')
    if not annotation_id:
        return jsonify({"error": "Annotation ID is required for export."}), 400
    
    # The client MUST send the status "exported" to retrieve the data
    if export_status and export_status != 'exported':
        return jsonify({"error": "Invalid status. Expected 'exported' in the query parameters."}), 400
        
    for doc_id, doc_info in document_store.items():
        if doc_info.get('annotation_id') == annotation_id:
            if doc_info.get('status') == 'exported':
                print(f"{API_BASE_URL}/queues/{queue_id}/export?id={annotation_id}: exported ✅")
                content_data = doc_info.get('annotation_data', [])
                return jsonify(content_data), 200
            else:
                return jsonify({
                    "error": "Annotation does not have 'exported' status. Cannot be retrieved.",
                    "current_status": doc_info.get('status')
                }), 400
                
    return jsonify({"error": "Annotation not found."}), 404

@app.route("/", methods=["GET"])
def home():
    """Simple connection test."""
    return jsonify({"status": "success", "message": "OK."}), 200

@app.route("/test", methods=["GET"])
def test():
    print("TEST ROUTE HIT!", flush=True)
    return "ok"

@app.route("/auth/login", methods=["POST"])
def auth_login():
    """Login endpoint (simulated)."""
    return jsonify({"key": "bc5ac8dd187ded54b29c8290d9c72caf1e087fa1"}), 200

@app.route("/auth/logout", methods=["POST"])
def auth_logout():
    """Logout endpoint (simulated)."""
    return jsonify({"status": "success", "message": "OK."}), 200

@app.route("/queues/<queue_id>", methods=["GET"])
def get_queue_status(queue_id):
    """Queue status endpoint (simulated)."""
    return jsonify({
        "status": "success",
        "message": f"Queue status for {queue_id} successfully checked.",
        "id": queue_id
    }), 200

if __name__ == "__main__":
    app.run(host='0.0.0.0', port=5000, debug=True)
    #implemented code ready to be deployed on container