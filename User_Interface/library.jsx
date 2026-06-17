import React from 'react';
import { createRoot } from 'react-dom/client';
import App from './App';

/**
 * Fonction globale pour monter le composant OCR dans un élément DOM.
 * Cette fonction sera appelée par SAP UI5.
 * 
 * @param {string} containerId - L'ID de l'élément DOM (div) où afficher l'app.
 * @param {object} config - Configuration optionnelle (ex: URL de l'API).
 * @returns {object} - L'instance root React (utile pour le démontage).
 */
window.mountOCRComponent = (containerId, config = {}) => {
    const container = document.getElementById(containerId);
    if (container) {
        const root = createRoot(container);
        root.render(<App
            apiBaseUrl={config.apiBaseUrl}
            onExportSuccess={config.onExportSuccess}
            onDocumentError={config.onDocumentError}
        />);
        return root;
    } else {
        console.error("OCR Library: Container element not found with ID", containerId);
        return null;
    }
};

// Vous pouvez aussi ajouter une fonction 'unmountOCRComponent' si nécessaire pour nettoyer la mémoire.