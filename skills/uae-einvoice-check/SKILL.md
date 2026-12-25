---
name: uae-einvoice-check
description: Check UAE e-invoice XML files (PINT AE, Peppol, UBL) against the published rules and explain how to fix each error. Use when the user has a UAE e-invoice or credit note to validate, asks why an ASP rejected one, or mentions PINT AE or an ibr-...-ae rule.
---

# UAE e-invoice check

1. Run the check. If the command is missing, tell the user and install it with `pip install git+https://github.com/Omkar0612/uae-einvoice-check`.

   ```bash
   uae-einvoice-check --json <file or folder>
   ```

2. Read `results`. `status` is `pass`, `fail` or `unreadable` (see `problem`).

3. For each issue, tell the user which field is wrong (`location`), what it holds now (`found`) and what the rule wants (`message`), in plain words. Keep the rule id so they can quote it to their provider. Group files that share a cause: one bad customer record can break many invoices.

4. Run again with `--spec 1.0.5` and list anything that fails only there as "fails under 1.0.5", which has no confirmed start date.

Do not invent a missing TRN, licence number, address or amount. Ask for it. Do not edit the user's invoice unless they ask, and then edit a copy and check it again.

If the issue is `rules-stopped`, an amount the rules need is usually missing. Look for `TaxableAmount`, `TaxAmount` and `Percent` first.

A pass means the content rules were met. It does not mean the provider or the FTA will accept the invoice, so do not say it does.
