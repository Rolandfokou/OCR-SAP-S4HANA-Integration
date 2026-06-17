### Prompts en allemand pour l'extraction de données

* **Rechnungsnummer** : Finden Sie die Rechnungsnummer. Synonyme könnten "RECHNUNG Nr" oder "Rechnung #" sein.
* **Belegdatum** : Finden Sie das Belegdatum.
* **Bestellnummern** : Finden Sie alle Bestellnummern, aber stellen Sie sicher, dass Sie die "Bestellnummer" der Rechnung und nicht die "Ihre Bestellungsnummer" des Kunden nehmen. Wenn keine vorhanden sind, geben Sie eine leere Liste zurück.
* **Umsatzsteuer-Id-Nr** : Holen Sie die Umsatzsteuer-Identifikationsnummer (USt-IdNr.) des Rechnungsausstellers, die oft als "Unsere USt-IdNr." oder mit dem Namen des Lieferanten (z.B. "USt-IdNr. Juki") bezeichnet wird. Ignorieren Sie die USt-IdNr., die oft als "Ihre USt-IdNr." bezeichnet wird.
* **IBAN** : Finden Sie die IBAN (Internationale Europäische Bankkontonummer) aus dem Text. Achten Sie auf OCR-Fehler wie die Verwechslung von "I" mit "1", "O" mit "0" oder "S" mit "5". Die IBAN ist eine alphanumerische Zeichenkette.
* **Bankkontonummer** : Dieser Wert wird aus der IBAN abgeleitet (letzte 8 Ziffern).
* **Endbetrag** : Finden Sie den Endbetrag. Synonyme sind "Gesamtbetrag" oder "Total Betrag".
* **Währung** : Finden Sie die Währung des Endbetrags (z. B. EUR, USD).
* **Mehrwertsteuer** : Finden Sie den Mehrwertsteuerbetrag.
* **Mehrwertsteuersatz** : Finden Sie den Mehrwertsteuersatz.