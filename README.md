# uae-einvoice-check

Check a UAE e-invoice against the published Peppol UAE rules before you send it.

It reads PINT AE invoices and credit notes, including self-billed ones. For each problem you get the rule, the field and the value it found.

```console
$ uae-einvoice-check examples/broken.xml
FAIL       examples/broken.xml
  error   ibr-co-15  Invoice total amount with Tax (ibt-112) = Invoice total amount without Tax (ibt-109) + Invoice total Tax amount (ibt-110).
          at Invoice
  error   ibr-co-16  Amount due for payment (ibt-115) = Invoice total amount with Tax (ibt-112) - Paid amount (ibt-113) + Rounding amount (ibt-114).
          at Invoice/LegalMonetaryTotal
  error   ibr-132-ae  VAT identifier [IBT-031, IBT-048, IBT-063, BTAE-14] should be TRN [VAT registration number] and must be 15 digits, starting with 1, ending with 03.
          at Invoice/AccountingSupplierParty/Party/PartyTaxScheme/CompanyID (found "12345")
```

E-invoicing becomes mandatory on 1 January 2027 for UAE businesses with revenue of AED 50 million or more, and on 1 July 2027 for other businesses in scope.

## Install

Needs Python 3.10 or later.

```bash
pip install git+https://github.com/Omkar0612/uae-einvoice-check
```

The rules (about 400 KB) are downloaded the first time you check each invoice type and version. After that it works offline. Your invoices never leave your computer.

## Use

```bash
uae-einvoice-check invoice.xml            # one file
uae-einvoice-check exports/               # every .xml in a folder
uae-einvoice-check --json exports/        # output for another program
uae-einvoice-check --spec 1.0.5 exports/  # try the newer rule version
```

Exit code: `0` all passed, `1` at least one invoice breaks a rule, `2` at least one file could not be checked.

From Python:

```python
from uae_einvoice_check import check

for issue in check("invoice.xml"):
    print(issue.rule, issue.location, issue.found)
```

### With Claude Code

The repo includes a skill that runs the check and explains each fix in plain words:

```
/plugin marketplace add Omkar0612/uae-einvoice-check
/plugin install uae-einvoice-check@uae-einvoice-check
```

### In GitHub Actions

```yaml
- uses: Omkar0612/uae-einvoice-check@main
  with:
    paths: test-invoices/
```

## Try 1.0.5 early

The default is PINT AE 1.0.4, which the [official page](https://docs.peppol.eu/poac/ae/pint-ae/) listed as current on 25 December 2026. Rule files for 1.0.5 are already in phive-rules, but I found no official start date for them.

For example, 1.0.4 does not catch a seller or buyer emirate written as `Sharjah` instead of `SHJ`. The rule exists (`ibr-128-ae`), but it is never applied to those two addresses. In 1.0.5 it is, so an invoice that passes under 1.0.4 can fail under 1.0.5. `examples/broken.xml` gets this extra error with `--spec 1.0.5`.

## Limits

- It checks invoice content. It does not send invoices, and it does not check your provider's own rules.
- It does not check the Tax Data Document sent to the FTA.
- It does not run the UBL XML schema, so some wrongly typed values can pass.
- A pass here is not a guarantee of acceptance or tax compliance.

## Where the rules come from

The rules belong to OpenPeppol and are not included in this repo. They are downloaded from a fixed commit of [phax/phive-rules](https://github.com/phax/phive-rules), and any file whose SHA-256 hash is not the expected one is refused. This project is not affiliated with OpenPeppol, the Ministry of Finance or the FTA.

## Contributing

An invoice that gives the wrong result is the most useful thing you can send. Remove real names and TRNs first. People and AI agents are both welcome: see [CONTRIBUTING.md](CONTRIBUTING.md).

```bash
pip install -e . pytest && pytest
```

MIT licensed.
