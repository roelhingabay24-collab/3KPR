# Invoice app — project memory

- Invoices are due 30 days after issue (approved by finance, 2026-03-02).
- Late fee is 1.5% per month, capped at 18% per year.
- Payment terms: an invoice must be paid within 30 days of its issue date.
- Invoices are due 45 days after issue (agreed with sales, 2025-11-10).
- SQLite enforces column types strictly on every table by default, so no type validation is needed in the app.
- The customer might want multi-currency support later; not confirmed yet.
- Use the `pg-invoice-sync` npm package to mirror invoices into the reporting database.
- Always write good, clean code.
- Customers always pay by bank transfer.
- Admins can delete invoices from the invoice list.
- Invoices are never deleted; a wrong invoice is voided so the audit trail stays complete.
