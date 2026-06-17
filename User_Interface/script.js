// Definiert die Basis-URL der API. Sie sollte der URL Ihrer Flask-Anwendung entsprechen.
const API_BASE_URL = 'http://127.0.0.1:5000';

// Ruft die DOM-Elemente ab
const annotationIdInput = document.getElementById('annotationIdInput');
const loadButton = document.getElementById('loadButton');
const statusMessage = document.getElementById('statusMessage');
const formContainer = document.getElementById('formContainer');
const annotationForm = document.getElementById('annotationForm');
const saveButton = document.getElementById('saveButton');
const documentPreview = document.getElementById('documentPreview');
const contentContainer = document.getElementById('contentContainer');

let annotationId = null;
let lastFocusedInput = null; // Speichert das zuletzt fokussierte Eingabefeld

// Funktion zum Laden einer vorhandenen Annotation
async function handleLoadAnnotation() {
    const enteredId = annotationIdInput.value.trim();
    if (!enteredId) {
        alert("Bitte geben Sie eine Annotations-ID ein.");
        return;
    }

    annotationId = enteredId;
    statusMessage.textContent = 'Annotation wird geladen...';
    contentContainer.style.display = 'none';

    // Startet die Statusabfrage, um den Verarbeitungsprozess zu überwachen
    pollAnnotationStatus();
}

// Funktion, die die API abfragt, bis der Status 'exported' oder 'to_review' ist
async function pollAnnotationStatus() {
    statusMessage.textContent = 'Überprüfung des Dokumentenstatus... Bitte warten.';
    // Setzt ein Intervall, um die API alle 2 Sekunden abzufragen
    const interval = setInterval(async () => {
        try {
            const statusResponse = await fetch(`${API_BASE_URL}/annotations/${annotationId}`);

            // Stoppt die Abfrage bei einem Netzwerkfehler
            if (!statusResponse.ok) {
                clearInterval(interval);
                throw new Error(`Fehler beim Abrufen des Status: ${statusResponse.statusText}`);
            }

            const data = await statusResponse.json();

            // === DÉBUT DE LA CORRECTION : GESTION DU STATUT 'to_review' ===
            // Gère les statuts 'to_review' et 'exported'
            if (data.status === 'to_review' || data.status === 'exported') {
                clearInterval(interval); // Stoppe l'intervalle de sondage

                if (data.status === 'exported') {
                    statusMessage.textContent = 'Extraktion abgeschlossen! ✅ Überprüfen Sie die Zuverlässigkeit der Daten unten.';
                } else {
                    statusMessage.textContent = `Dokument bereit zur Überprüfung! Aktueller Status: ${data.status}.`;
                }

                const documentId = data.document.substring(data.document.lastIndexOf('/') + 1);
                documentPreview.src = `${API_BASE_URL}/documents/${documentId}/content`;
                contentContainer.style.display = 'flex';
                // Appelle la fonction pour afficher les données extraites dans le formulaire
                displayExtractedData(data.content);
                // Active la surveillance des clics dans le PDF
                setupPdfInteraction();

            } else {
                // Si le document est en cours de traitement, continuez l'attente
                statusMessage.textContent = `Dokument wird verarbeitet. Aktueller Status: ${data.status}.`;
            }
            // === FIN DE LA CORRECTION ===

        } catch (error) {
            // Behandelt Fehler bei der Abfrage (z.B. Server nicht erreichbar)
            clearInterval(interval);
            statusMessage.textContent = `Fehler bei der Statusüberprüfung: ${error.message}`;
            console.error('Abfragefehler:', error);
        }
    }, 2000); // Führt die Abfrage alle 2 Sekunden aus
}

// Funktion zum Anzeigen der extrahierten Daten in einem Formular
async function displayExtractedData(data) {
    annotationForm.innerHTML = '';
    let manualReviewNeeded = false;

    // Stellt sicher, dass die Daten im richtigen Format sind (entweder Array oder Objekt)
    const items = Array.isArray(data) ? data : Object.keys(data).map(key => ({ schema_id: key, value: data[key] }));

    // Sortiert die Elemente für eine konsistente Anzeige
    items.sort((a, b) => a.schema_id.localeCompare(b.schema_id));

    items.forEach(item => {
        const value = item.value === null ? '' : item.value;
        const formGroup = document.createElement('div');
        formGroup.className = 'form-group';

        // Kennzeichnet fehlende Felder, um eine manuelle Überprüfung auszulösen
        if (value === '') {
            formGroup.classList.add('missing');
            manualReviewNeeded = true;
        }

        formGroup.innerHTML = `
            <label for="${item.schema_id}">${item.schema_id}</label>
            <input type="text" id="${item.schema_id}" name="${item.schema_id}" value="${value}">
        `;

        // Event-Listener hinzufügen, um das aktive Feld zu verfolgen
        const inputElement = formGroup.querySelector('input');
        inputElement.addEventListener('focus', () => {
            lastFocusedInput = inputElement;
        });

        annotationForm.appendChild(formGroup);
    });

    formContainer.style.display = 'block';

    // **Logik zur manuellen Überprüfung:** Wenn Daten fehlen, wird eine PUT-Anfrage gesendet.
    if (manualReviewNeeded) {
        statusMessage.textContent = 'Einige Daten fehlen. Wechsel zu manuellem Überprüfungsmodus... 📝';
        try {
            const formData = new URLSearchParams();
            formData.append('status', 'to_review');
            const reviewResponse = await fetch(`${API_BASE_URL}/annotations/${annotationId}`, {
                method: 'PUT',
                headers: {
                    'Content-Type': 'application/x-www-form-urlencoded; charset=utf-8',
                },
                body: formData.toString(),
            });
            if (!reviewResponse.ok) {
                console.error('Fehler beim Setzen des Status auf "to_review".');
            }
        } catch (error) {
            console.error('Fehler bei der Übermittlung der "to_review"-Anfrage:', error);
        }
    }
}

// Funktion zur Verarbeitung der Formularübermittlung
async function handleFormSubmit(event) {
    event.preventDefault();

    const formData = new URLSearchParams();
    const formInputs = annotationForm.querySelectorAll('input');

    // Sammelt alle Daten aus dem Formular und bereitet sie für die URL-Kodierung vor
    formInputs.forEach(input => {
        const key = input.id;
        const value = input.value;
        formData.append(key, value);
    });

    // Fügt den Status "exported" hinzu, um die manuelle Validierung abzuschließen
    formData.append('status', 'exported');

    statusMessage.textContent = 'Speichere Korrekturen...';

    try {
        // Sendet die aktualisierten Daten an die API
        const saveResponse = await fetch(`${API_BASE_URL}/annotations/${annotationId}`, {
            method: 'PUT',
            headers: {
                'Content-Type': 'application/x-www-form-urlencoded; charset=utf-8',
            },
            body: formData.toString(),
        });

        if (!saveResponse.ok) {
            const errorData = await saveResponse.json();
            throw new Error(`Fehler beim Speichern: ${errorData.message}`);
        }

        const responseJson = await saveResponse.json();
        const status = responseJson.status;
        statusMessage.textContent = `Korrekturen erfolgreich gespeichert! Der Status ist: ${status} 🎉`;
        console.log('Antwort vom Server:', responseJson);
    } catch (error) {
        statusMessage.textContent = `Fehler beim Speichern: ${error.message}`;
        console.error('Speicherfehler:', error);
    }
}

// Funktion zur Verbindung von PDF-Klicks mit dem Formular
function setupPdfInteraction() {
    let lastHash = "";
    // Überprüft alle 500ms, ob sich der Hash im Iframe geändert hat (durch Klick im PDF)
    setInterval(() => {
        if (documentPreview.contentWindow) {
            try {
                const currentHash = documentPreview.contentWindow.location.hash;
                if (currentHash && currentHash !== lastHash) {
                    lastHash = currentHash;

                    // LOGIK FÜR CLICK-TO-FILL (Wort aus PDF in Formular übernehmen)
                    if (currentHash.startsWith('#word_val=')) {
                        const rawValue = currentHash.substring(10); // Entfernt '#word_val='
                        const textValue = decodeURIComponent(rawValue);

                        if (lastFocusedInput) {
                            lastFocusedInput.value = textValue;
                            // Visuelles Feedback (kurzes grünes Aufblinken)
                            lastFocusedInput.style.backgroundColor = "#d4edda";
                            setTimeout(() => { lastFocusedInput.style.backgroundColor = ""; }, 500);
                        }
                        return; // Stoppt hier, da es kein Feld-Link ist
                    }

                    const fieldId = currentHash.substring(1); // Entfernt das '#' (z.B. "invoice_id")
                    const inputField = document.getElementById(fieldId);

                    if (inputField) {
                        // Fokus setzen und scrollen
                        inputField.focus();
                        inputField.scrollIntoView({ behavior: 'smooth', block: 'center' });

                        // Visuelles Feedback (kurzes Aufblinken in Gelb)
                        const originalTransition = inputField.style.transition;
                        inputField.style.transition = "background-color 0.3s";
                        inputField.style.backgroundColor = "#fff59d"; // Hellgelb
                        setTimeout(() => {
                            inputField.style.backgroundColor = "";
                            setTimeout(() => { inputField.style.transition = originalTransition; }, 300);
                        }, 1500);
                    }
                }
            } catch (e) {
                // Ignoriert Cross-Origin-Fehler, falls diese auftreten
            }
        }
    }, 500);
}

// Fügt Event-Listener hinzu, um die Interaktionen zu steuern
loadButton.addEventListener('click', handleLoadAnnotation);
annotationForm.addEventListener('submit', handleFormSubmit);
saveButton.addEventListener('click', handleFormSubmit);