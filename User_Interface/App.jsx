import React, { useState, useEffect, useCallback } from 'react';
import axios from 'axios';
import { Document, Page, pdfjs } from 'react-pdf';
import 'react-pdf/dist/esm/Page/AnnotationLayer.css';
import 'react-pdf/dist/esm/Page/TextLayer.css';
import './App.css';

// --- CONFIGURATION ---
pdfjs.GlobalWorkerOptions.workerSrc = `//unpkg.com/pdfjs-dist@${pdfjs.version}/build/pdf.worker.min.mjs`;

function App({ apiBaseUrl = 'http://127.0.0.1:5000', onExportSuccess, onDocumentError, onLoadData, onSaveData }) {
    // --- STATE MANAGEMENT ---
    const [annotationIdInput, setAnnotationIdInput] = useState('');
    const [annotationId, setAnnotationId] = useState(null);
    const [statusMessage, setStatusMessage] = useState('Bitte geben Sie eine Annotations-ID ein, um zu beginnen.');
    const [isLoading, setIsLoading] = useState(false);

    const [documentId, setDocumentId] = useState(null);
    const [pdfUrl, setPdfUrl] = useState(null);
    const [formFields, setFormFields] = useState([]);
    const [allCoordinates, setAllCoordinates] = useState([]);

    const [numPages, setNumPages] = useState(null);
    const [scale, setScale] = useState(1.5); // Zoom level
    const [activeFieldId, setActiveFieldId] = useState(null); // Track which form field is focused
    const [arrow, setArrow] = useState(null); // New state for arrow coordinates

    // --- DATA FETCHING ---
    const pollAnnotationStatus = useCallback(() => {
        if (!annotationId) return;

        setIsLoading(true);
        setStatusMessage('Überprüfung des Dokumentenstatus... Bitte warten.');

        const interval = setInterval(async () => {
            try {
                let data;
                if (onLoadData) {
                    // Mode SAP/OData : on utilise la fonction fournie par le contrôleur
                    data = await onLoadData(annotationId);
                } else {
                    // Mode Développement local : on utilise Axios
                    const response = await axios.get(`${apiBaseUrl}/annotations/${annotationId}`);
                    data = response.data;
                }

                if (data.status === 'to_review' || data.status === 'exported') {
                    clearInterval(interval);
                    setIsLoading(false);
                    setStatusMessage(data.status === 'exported'
                        ? 'Extraktion abgeschlossen! ✅ Überprüfen Sie die Daten.'
                        : 'Dokument bereit zur Überprüfung! 📝'
                    );

                    if (onLoadData) {
                        // En mode SAP, data.document contient déjà l'URL complète du PDF (construit dans le contrôleur)
                        setDocumentId('loaded'); // Juste pour afficher le conteneur
                        setPdfUrl(data.document);
                    } else {
                        // En mode local
                        // Get the document ID from the URL
                        const docId = data.document.substring(data.document.lastIndexOf('/') + 1);
                        setDocumentId(docId);
                        // IMPORTANT: Request the ORIGINAL PDF for clean rendering
                        setPdfUrl(`${apiBaseUrl}/documents/${docId}/content?original=true`);
                    }

                    // Set data for the form and overlays
                    setFormFields(Array.isArray(data.content) ? data.content : []);
                    setAllCoordinates(Array.isArray(data.all_coordinates) ? data.all_coordinates : []);

                } else if (data.status === 'processing' || data.status === 'importing') {
                    setStatusMessage(`Dokument wird verarbeitet. Status: ${data.status}...`);
                } else {
                    // Handle other statuses if necessary
                    setStatusMessage(`Unbekannter Status: ${data.status}. Warte...`);
                }

            } catch (error) {
                clearInterval(interval);
                setIsLoading(false);
                setStatusMessage(`Fehler bei der Statusüberprüfung: ${error.message}`);
                if (onDocumentError) {
                    onDocumentError(error);
                }
                console.error('Polling error:', error);
            }
        }, 2000);

        // Cleanup function to clear interval if component unmounts
        return () => clearInterval(interval);

    }, [annotationId, apiBaseUrl, onLoadData]);

    useEffect(() => {
        pollAnnotationStatus();
    }, [pollAnnotationStatus]);


    // --- EVENT HANDLERS ---
    const handleLoadAnnotation = () => {
        if (annotationIdInput.trim()) {
            // Reset state for new document
            setPdfUrl(null);
            setFormFields([]);
            setAllCoordinates([]);
            setDocumentId(null);
            // Trigger polling
            setAnnotationId(annotationIdInput.trim());
        } else {
            alert("Bitte geben Sie eine Annotations-ID ein.");
        }
    };

    const handleFormSubmit = async (event) => {
        event.preventDefault();
        setStatusMessage('Speichere Korrekturen...');

        try {
            let responseData;

            if (onSaveData) {
                // Mode SAP : on passe un objet simple
                const dataToSave = { status: 'exported' };
                formFields.forEach(field => {
                    dataToSave[field.schema_id] = field.value;
                });
                responseData = await onSaveData(annotationId, dataToSave);
            } else {
                // Mode Local : on passe un FormData via Axios
                const formData = new URLSearchParams();
                formFields.forEach(field => {
                    formData.append(field.schema_id, field.value);
                });
                formData.append('status', 'exported');
                const response = await axios.put(`${apiBaseUrl}/annotations/${annotationId}`, formData);
                responseData = response.data;
            }

            setStatusMessage(`Korrekturen erfolgreich gespeichert! Status: ${responseData.status || 'success'} 🎉`);

            // Prévenir SAP UI5 que c'est terminé
            if (onExportSuccess) {
                onExportSuccess(responseData);
            }
        } catch (error) {
            setStatusMessage(`Fehler beim Speichern: ${error.message}`);
            if (onDocumentError) {
                onDocumentError(error);
            }
            console.error('Save error:', error);
        }
    };

    const handleInputChange = (schema_id, value) => {
        setFormFields(prevFields =>
            prevFields.map(field =>
                field.schema_id === schema_id ? { ...field, value } : field
            )
        );
    };

    // Renamed and updated for clarity and arrow drawing
    const handlePdfFieldClick = (schema_id) => {
        const inputElement = document.getElementById(schema_id);
        if (inputElement) {
            inputElement.focus();
            inputElement.scrollIntoView({ behavior: 'smooth', block: 'center' });

            // Visuelles Feedback (kurzes Aufblinken in Gelb)
            inputElement.style.backgroundColor = "#fff59d"; // Hellgelb
            setTimeout(() => { inputElement.style.backgroundColor = ""; }, 1500);
        }
    };

    const handleWordClick = (event, word) => {
        if (activeFieldId) {
            // Update value AND bbox/page so it turns red immediately
            setFormFields(prevFields =>
                prevFields.map(field =>
                    field.schema_id === activeFieldId
                        ? {
                            ...field,
                            value: word.text,
                            bbox: [word.x0, word.y0, word.x1, word.y1],
                            page: word.page
                        }
                        : field
                )
            );
        } else {
            // Versuchen zu navigieren, wenn das Wort Teil eines extrahierten Feldes ist
            const field = formFields.find(f =>
                f.page === word.page && f.bbox &&
                word.x0 >= f.bbox[0] - 2 && word.x1 <= f.bbox[2] + 2 &&
                word.y0 >= f.bbox[1] - 2 && word.y1 <= f.bbox[3] + 2
            );

            if (field) {
                handlePdfFieldClick(field.schema_id);
            } else {
                alert("Bitte klicken Sie zuerst in ein Formularfeld, das Sie füllen möchten.");
            }
        }
    };

    // New handler for focusing on a form field
    const handleFormFieldFocus = (schema_id) => {
        setActiveFieldId(schema_id);
    };

    // Funktion zur Berechnung der Pfeilposition (wird bei Scroll/Resize aufgerufen)
    const updateArrowPosition = useCallback(() => {
        if (!activeFieldId) {
            setArrow(null);
            return;
        }

        const fieldData = formFields.find(f => f.schema_id === activeFieldId);
        const inputElement = document.getElementById(activeFieldId);

        if (!fieldData || !inputElement || !fieldData.bbox || fieldData.page === undefined) {
            setArrow(null);
            return;
        }

        const pageWrapper = document.getElementById(`page_wrapper_${fieldData.page + 1}`);
        // Get the PDF viewer container
        const pdfViewer = pageWrapper?.closest('.pdf-viewer-section');

        if (!pageWrapper || !pdfViewer) {
            setArrow(null);
            return;
        }

        const inputRect = inputElement.getBoundingClientRect();
        const pageRect = pageWrapper.getBoundingClientRect();
        // Get viewer bounds
        const viewerRect = pdfViewer.getBoundingClientRect();

        const endPoint = { x: inputRect.left, y: inputRect.top + inputRect.height / 2 };

        const pdfBoxRightX = fieldData.bbox[2] * scale;
        const pdfBoxCenterY = (fieldData.bbox[1] + fieldData.bbox[3]) / 2 * scale;

        let startPoint = {
            x: pageRect.left + pdfBoxRightX,
            y: pageRect.top + pdfBoxCenterY
        };

        // Clamp the arrow's start point to be within the viewer's visible area.
        const padding = 5; // 5px padding from the edge
        startPoint.y = Math.max(viewerRect.top + padding, Math.min(startPoint.y, viewerRect.bottom - padding));
        startPoint.x = Math.max(viewerRect.left + padding, Math.min(startPoint.x, viewerRect.right - padding));

        setArrow({ start: startPoint, end: endPoint });
    }, [activeFieldId, formFields, scale]);

    // Effect für Event-Listener (Scroll & Resize)
    useEffect(() => {
        const handleScroll = () => requestAnimationFrame(updateArrowPosition);

        window.addEventListener('resize', handleScroll);
        window.addEventListener('scroll', handleScroll, true); // Capture phase für alle Scroll-Events

        return () => {
            window.removeEventListener('resize', handleScroll);
            window.removeEventListener('scroll', handleScroll, true);
        };
    }, [updateArrowPosition]);

    // Effect to handle focus changes (Arrow update + Scroll to PDF)
    useEffect(() => {
        if (activeFieldId) {
            updateArrowPosition();
            const pdfBox = document.getElementById(`pdf-box-${activeFieldId}`);
            if (pdfBox) {
                pdfBox.scrollIntoView({ behavior: 'smooth', block: 'center', inline: 'nearest' });
            }
        }
    }, [activeFieldId, updateArrowPosition]);

    // --- RENDER LOGIC ---
    const renderOverlays = (pageIndex) => {
        const pageCoords = allCoordinates.filter(item => item.page === pageIndex);
        const pageFields = formFields.filter(item => item.page === pageIndex && item.bbox);

        return (
            <div style={{ position: 'absolute', top: 0, left: 0, width: '100%', height: '100%', pointerEvents: 'none' }}>
                {/* Click-to-fill overlays for all words */}
                {pageCoords.map((word, idx) => (
                    <div
                        key={`word-${pageIndex}-${idx}`}
                        title={word.text}
                        style={{
                            position: 'absolute',
                            left: `${word.x0 * scale}px`,
                            top: `${word.y0 * scale}px`,
                            width: `${(word.x1 - word.x0) * scale}px`,
                            height: `${(word.y1 - word.y0) * scale}px`,
                            pointerEvents: 'auto',
                            cursor: 'pointer',
                        }}
                        onClick={(e) => handleWordClick(e, word)}
                        onMouseEnter={(e) => e.target.style.backgroundColor = 'rgba(0, 123, 255, 0.2)'}
                        onMouseLeave={(e) => e.target.style.backgroundColor = 'transparent'}
                    />
                ))}

                {/* Red boxes for already extracted fields */}
                {pageFields.map((field, idx) => (
                    <div
                        key={`field-${pageIndex}-${idx}`}
                        id={`pdf-box-${field.schema_id}`}
                        title={`Feld: ${field.schema_id}`}
                        style={{
                            position: 'absolute',
                            left: `${field.bbox[0] * scale}px`,
                            top: `${field.bbox[1] * scale}px`,
                            width: `${(field.bbox[2] - field.bbox[0]) * scale}px`,
                            height: `${(field.bbox[3] - field.bbox[1]) * scale}px`,
                            border: '2px solid red',
                            backgroundColor: 'rgba(255, 0, 0, 0.1)',
                            pointerEvents: 'none', // Klicks gehen durch zum Text darunter
                            zIndex: 10 // Stellt sicher, dass sie über dem Text liegt
                        }}
                    />
                ))}
            </div>
        );
    };

    return (
        <div className="main-container">
            {/* New SVG element for the arrow */}
            {arrow && (
                <svg style={{ position: 'fixed', top: 0, left: 0, width: '100vw', height: '100vh', pointerEvents: 'none', zIndex: 9999 }}>
                    <defs>
                        <marker id="arrowhead" markerWidth="10" markerHeight="7" refX="10" refY="3.5" orient="auto" fill="#007bff">
                            <polygon points="0 0, 10 3.5, 0 7" />
                        </marker>
                    </defs>
                    <line
                        x1={arrow.start.x}
                        y1={arrow.start.y}
                        x2={arrow.end.x}
                        y2={arrow.end.y}
                        stroke="#007bff"
                        strokeWidth="2"
                        markerEnd="url(#arrowhead)"
                    />
                </svg>
            )}

            <header className="header">
                <input
                    type="text"
                    value={annotationIdInput}
                    onChange={(e) => setAnnotationIdInput(e.target.value)}
                    placeholder="Annotations-ID eingeben"
                    onKeyDown={(e) => e.key === 'Enter' && handleLoadAnnotation()}
                />
                <button onClick={handleLoadAnnotation} disabled={isLoading}>
                    {isLoading ? 'Lädt...' : 'Laden'}
                </button>
            </header>

            <div className="status-message">{statusMessage}</div>

            {documentId && (
                <div className="content-container">
                    <section className="pdf-viewer-section">
                        {pdfUrl && (
                            <Document
                                file={pdfUrl}
                                onLoadSuccess={({ numPages }) => setNumPages(numPages)}
                                onLoadError={(error) => console.error("Fehler beim Laden des PDFs:", error)}
                            >
                                {Array.from(new Array(numPages), (el, index) => (
                                    <div
                                        id={`page_wrapper_${index + 1}`}
                                        key={`page_wrapper_${index + 1}`}
                                        style={{ position: 'relative', marginBottom: '10px' }}
                                    >
                                        <Page
                                            pageNumber={index + 1}
                                            scale={scale}
                                            renderTextLayer={false} // We render our own interactive layer
                                        />
                                        {(allCoordinates.length > 0 || formFields.length > 0) && renderOverlays(index)}
                                    </div>
                                ))}
                            </Document>
                        )}
                    </section>

                    <section className="form-section">
                        <h2>Extrahierte Daten</h2>
                        <form id="annotationForm" onSubmit={handleFormSubmit}>
                            {formFields
                                .sort((a, b) => a.schema_id.localeCompare(b.schema_id))
                                .map(item => (
                                    <div key={item.schema_id} className={`form-group ${!item.value ? 'missing' : ''}`}>
                                        <label htmlFor={item.schema_id}>{item.schema_id.replace(/_/g, ' ')}</label>
                                        <input
                                            type="text"
                                            id={item.schema_id}
                                            name={item.schema_id}
                                            value={
                                                // Handle cases where value might be an array
                                                Array.isArray(item.value) ? item.value.join(', ') : item.value || ''
                                            }
                                            onChange={(e) => handleInputChange(item.schema_id, e.target.value)}
                                            onFocus={() => handleFormFieldFocus(item.schema_id)}
                                        />
                                    </div>
                                ))}
                            <div className="save-button-container">
                                <button type="submit">Änderungen speichern</button>
                            </div>
                        </form>
                    </section>
                </div>
            )}
        </div>
    );
}

export default App;