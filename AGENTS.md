# Working on uae-einvoice-check

It checks UAE e-invoices against the published Peppol rules (PINT AE). The rule for every decision: **the published rules decide, not this code.** Do not add checks of our own, and do not soften a published one.

## Commands

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -e . pytest && pytest       # downloads the rules on the first run
uae-einvoice-check examples/broken.xml  # must report errors
uae-einvoice-check examples/valid.xml   # must pass
```

## Where things are

| File | What it does |
|---|---|
| `src/uae_einvoice_check.py` | Everything: downloads the rules, runs them, prints the result |
| `examples/` | One invoice that passes and one that does not |
| `tests/test_check.py` | The tests |
| `action.yml`, `skills/`, `.claude-plugin/` | The GitHub Action and the Claude Code skill |

## Rules

- Never commit a real invoice, name or tax number. Make them up.
- The rule files belong to OpenPeppol, so they are downloaded and never added to this repo. They come from a fixed commit, and a file with another SHA-256 hash is refused. When you move to a newer commit, update the commit and the hashes together.
- Invoices never leave the computer. Do not add anything that uploads them.
- State dates and legal requirements only with a link to an official source.
