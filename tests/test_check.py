import json
from pathlib import Path

import pytest

from uae_einvoice_check import CheckError, _stylesheet, check, main

EXAMPLES = Path(__file__).parent.parent / "examples"
VALID = (EXAMPLES / "valid.xml").read_text(encoding="utf-8")


def rules(tmp_path, old, new, **kwargs):
    assert VALID.count(old) >= 1
    f = tmp_path / "invoice.xml"
    f.write_text(VALID.replace(old, new, 1), encoding="utf-8")
    return {i.rule for i in check(f, **kwargs)}


@pytest.mark.parametrize("spec", ["1.0.4", "1.0.5"])
def test_valid_invoice_passes(spec):
    assert check(EXAMPLES / "valid.xml", spec) == []


def test_bad_trn_names_the_field_and_value(tmp_path):
    f = tmp_path / "invoice.xml"
    f.write_text(VALID.replace("100000000000003", "12345"), encoding="utf-8")
    issue = next(i for i in check(f) if i.rule == "ibr-132-ae")
    assert issue.location == "Invoice/AccountingSupplierParty/Party/PartyTaxScheme/CompanyID"
    assert issue.found == "12345"


def test_emirate_name_is_only_caught_by_1_0_5(tmp_path):
    assert "ibr-128-ae" not in rules(tmp_path, ">SHJ<", ">Sharjah<")
    assert "ibr-128-ae" in rules(tmp_path, ">SHJ<", ">Sharjah<", spec="1.0.5")


def test_rules_that_stop_are_a_failure_not_a_pass(tmp_path):
    assert "rules-stopped" in rules(tmp_path, '<cbc:TaxableAmount currencyID="AED">200.00</cbc:TaxableAmount>', "")


@pytest.mark.parametrize(
    "content, expected",
    [
        ("<a", "not well-formed"),
        ("<a/>", "not a UBL"),
        ('<!DOCTYPE a [<!ENTITY x SYSTEM "file:///etc/passwd">]>' + VALID.split("?>", 1)[1], "DOCTYPE"),
        (VALID.replace("billing-1@ae-1", "billing-1@sg-1"), "CustomizationID"),
    ],
)
def test_files_that_cannot_be_checked(tmp_path, content, expected):
    f = tmp_path / "invoice.xml"
    f.write_text(content, encoding="utf-8")
    with pytest.raises(CheckError, match=expected):
        check(f)


def test_exit_codes_and_json(capsys, tmp_path):
    assert main([str(EXAMPLES / "valid.xml")]) == 0
    assert main([str(tmp_path / "missing.xml")]) == 2
    capsys.readouterr()
    assert main(["--json", str(EXAMPLES)]) == 1
    results = json.loads(capsys.readouterr().out)["results"]
    assert [r["status"] for r in results] == ["fail", "pass"]


def test_tampered_rules_are_refused(monkeypatch, tmp_path):
    import io

    import uae_einvoice_check as u

    monkeypatch.setenv("UAE_EINVOICE_CACHE", str(tmp_path))
    monkeypatch.setattr(u.urllib.request, "urlopen", lambda *a, **k: io.BytesIO(b"tampered"))
    with pytest.raises(CheckError, match="does not match"):
        u._rule_file("1.0.4", "billing", u.UAE)
    assert not list(tmp_path.rglob("*.xslt"))


def test_uppercase_extension_in_a_folder_is_not_skipped(tmp_path):
    (tmp_path / "good.xml").write_text(VALID, encoding="utf-8")
    (tmp_path / "BAD.XML").write_text("<a", encoding="utf-8")
    assert main([str(tmp_path)]) == 2


def test_unwritable_cache_is_reported(monkeypatch, tmp_path):
    (tmp_path / "file").write_text("")
    monkeypatch.setenv("UAE_EINVOICE_CACHE", str(tmp_path / "file" / "cache"))
    _stylesheet.cache_clear()
    with pytest.raises(CheckError, match="could not save"):
        check(EXAMPLES / "valid.xml")


def test_download_is_retried_when_the_server_is_busy(monkeypatch, tmp_path):
    import io

    import uae_einvoice_check as u

    good = u._rule_file("1.0.4", "billing", u.UAE).read_bytes()
    answers = [OSError("503"), OSError("503"), io.BytesIO(good)]

    def urlopen(*_args, **_kwargs):
        answer = answers.pop(0)
        if isinstance(answer, OSError):
            raise answer
        return answer

    monkeypatch.setenv("UAE_EINVOICE_CACHE", str(tmp_path))
    monkeypatch.setattr(u.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(u.time, "sleep", lambda _seconds: None)
    assert u._rule_file("1.0.4", "billing", u.UAE).read_bytes() == good
