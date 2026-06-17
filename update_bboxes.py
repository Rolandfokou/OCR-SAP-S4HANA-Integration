import json
import fitz  # PyMuPDF
import os

# Chemin vers votre fichier JSON
JSON_FILE_PATH = r"c:\Users\roland.fokou\VS_Code_Projekt\Back-Up\OCR\document_store.json"

def get_mapping_data(pdf_path):
    """
    Fonction fournie pour extraire les mots et leurs coordonnées du PDF.
    """
    try:
        doc = fitz.open(pdf_path)
    except Exception as e:
        print(f"Erreur lors de l'ouverture du PDF {pdf_path}: {e}")
        return []

    if len(doc) == 0:
        return []

    page = doc[0] # Première page
    
    # "words" extrait chaque mot avec ses coordonnées (x0, y0, x1, y1)
    words = page.get_text("words") 
    
    mapping_results = []
    for w in words:
        mapping_results.append({
            "text": w[4], # Le texte du mot
            "x0": w[0], "y0": w[1], # Haut-gauche
            "x1": w[2], "y1": w[3]  # Bas-droite
        })
    return mapping_results

def find_bbox_for_value(mapping_data, target_value):
    """
    Cherche la bounding box pour une valeur cible dans les données extraites.
    Note: Cette implémentation cherche une correspondance exacte ou partielle simple.
    """
    if not target_value:
        return None
    
    target_str = str(target_value).strip()
    
    # Recherche simple : si le texte du mot correspond ou contient la valeur
    for item in mapping_data:
        # On vérifie si le mot extrait est égal à la valeur cherchée
        # ou si la valeur cherchée est contenue dans le mot (utile pour les nombres attachés)
        if target_str == item["text"] or target_str in item["text"]:
            return [item["x0"], item["y0"], item["x1"], item["y1"]]
            
    return None

def update_json():
    if not os.path.exists(JSON_FILE_PATH):
        print(f"Fichier introuvable : {JSON_FILE_PATH}")
        return

    with open(JSON_FILE_PATH, 'r', encoding='utf-8') as f:
        data = json.load(f)

    # ID de l'annotation à mettre à jour
    target_annotation_id = "383643049"
    
    # Recherche de l'entrée correspondante
    for key, doc_data in data.items():
        if doc_data.get("annotation_id") == target_annotation_id:
            print(f"Document trouvé (ID: {key}). Mise à jour des coordonnées...")
            
            pdf_path = doc_data.get("path")
            mapping_data = get_mapping_data(pdf_path)
            
            if not mapping_data:
                print("Aucune donnée extraite du PDF.")
                continue

            if isinstance(doc_data.get("annotation_data"), list):
                for item in doc_data["annotation_data"]:
                    real_bbox = find_bbox_for_value(mapping_data, item.get("value"))
                    if real_bbox:
                        item["bbox"] = real_bbox
                        print(f"Mise à jour de {item['schema_id']} : {real_bbox}")

    with open(JSON_FILE_PATH, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=4, ensure_ascii=False)
    print("Mise à jour terminée.")

if __name__ == "__main__":
    update_json()