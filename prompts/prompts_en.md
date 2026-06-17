*document_date** : Find the document date.
* **order_numbers** : Find all order numbers. If there are none, return an empty list.
* **vat_id** : Find the VAT ID.
* **iban** : Find the IBAN. Pay attention to OCR errors like confusing "I" with "1", "O" with "0", or "S" with "5". The IBAN is an alphanumeric string.
* **bank_account_number** : Find the "Account NO:" Possible keywords are "Account NO:",
* **final_amount** : Find the total amount of the invoice.
* **currency** : Find the currency of the final amount (e.g., USD,EUR).
* **vat_amount** : Find the VAT amount.
* **vat_rate** : Find the VAT rate.