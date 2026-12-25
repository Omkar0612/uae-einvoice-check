"""Check UAE e-invoices (PINT AE) against the published Peppol UAE rules."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import time
import urllib.request
import xml.parsers.expat
from dataclasses import asdict, dataclass
from functools import lru_cache
from pathlib import Path

__version__ = "0.1.0"

# The rules are OpenPeppol's. They are not bundled: OpenPeppol does not allow redistribution
# without consent. They are fetched once from a pinned commit of phax/phive-rules, checked
# against the hashes below and cached.
COMMIT = "119795c22bccc1e2e764bfd9a2c6b9af394cf065"
BASE = (
    f"https://raw.githubusercontent.com/phax/phive-rules/{COMMIT}"
    "/phive-rules-peppol-pint/src/main/resources/external/schematron/pint-ae"
)
SHARED = "PINT-UBL-validation-preprocessed.xslt"
UAE = "PINT-jurisdiction-aligned-rules.xslt"
SPECS = {"1.0.4": "2026.5", "1.0.5": "2026.11"}
DEFAULT_SPEC = "1.0.4"
SHA256 = {
    "2026.5/billing/PINT-UBL-validation-preprocessed.xslt": "7ff106a520d8a5f64f3b090ac712c84288c2d8160bdbc6eace9d1d1a2ffec8be",
    "2026.5/billing/PINT-jurisdiction-aligned-rules.xslt": "39ccc0069b82e32459f581b16b360bd9eaaa6b21bd345354c59759e3d792c833",
    "2026.5/selfbilling/PINT-UBL-validation-preprocessed.xslt": "6dabdea2c12ff0226fdae1da8db2908c8a10f9469b6ea31bb1fea696162aac92",
    "2026.5/selfbilling/PINT-jurisdiction-aligned-rules.xslt": "39ccc0069b82e32459f581b16b360bd9eaaa6b21bd345354c59759e3d792c833",
    "2026.11/billing/PINT-UBL-validation-preprocessed.xslt": "0c679d2a59cc331a366071baa87cbf4bd6efa3f6c06a6383536aec5641b6b52f",
    "2026.11/billing/PINT-jurisdiction-aligned-rules.xslt": "9499d334bb6d660416b7c83b0a9ae83caf164eb5e9d98a4cc4421c4f7cce903c",
    "2026.11/selfbilling/PINT-UBL-validation-preprocessed.xslt": "6a7d6c596ee6bf4baae3ba69924862910c68735297e186c9442264730fa1f866",
    "2026.11/selfbilling/PINT-jurisdiction-aligned-rules.xslt": "9499d334bb6d660416b7c83b0a9ae83caf164eb5e9d98a4cc4421c4f7cce903c",
}

UBL = "urn:oasis:names:specification:ubl:schema:xsd:"
KINDS = {
    "urn:peppol:pint:billing-1@ae-1": "billing",
    "urn:peppol:pint:selfbilling-1@ae-1": "selfbilling",
}


class CheckError(Exception):
    """The file could not be checked at all (not XML, not PINT AE, rules unavailable)."""


@dataclass(frozen=True)
class Issue:
    rule: str
    severity: str  # "error" or "warning"
    message: str
    location: str  # e.g. Invoice/AccountingCustomerParty/Party
    found: str  # the text at that location when it is a single value, else ""


def _cache_dir() -> Path:
    root = os.environ.get("UAE_EINVOICE_CACHE")
    return Path(root) if root else Path.home() / ".cache" / "uae-einvoice-check"


def _rule_file(spec: str, kind: str, name: str) -> Path:
    key = f"{SPECS[spec]}/{kind}/{name}"
    path = _cache_dir() / key
    try:
        data = path.read_bytes()
    except OSError:
        data = None
    if data is None or hashlib.sha256(data).hexdigest() != SHA256[key]:
        for attempt in range(1, 5):
            try:
                with urllib.request.urlopen(f"{BASE}/{key}", timeout=60) as response:
                    data = response.read()
                break
            except OSError as e:
                if attempt == 4:
                    raise CheckError(f"could not download the UAE rules ({e})") from e
                time.sleep(2**attempt)  # GitHub's file server answers 503 when it is busy
        if hashlib.sha256(data).hexdigest() != SHA256[key]:
            raise CheckError(f"downloaded rule file {key} does not match its expected hash")
        tmp = path.with_suffix(f".{os.getpid()}.tmp")
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp.write_bytes(data)
            tmp.replace(path)  # atomic, so parallel runs never read half a file
        except OSError as e:
            raise CheckError(f"could not save the UAE rules, set UAE_EINVOICE_CACHE to a writable folder ({e})") from e
    return path


@lru_cache(maxsize=1)
def _saxon():
    from saxonche import PySaxonProcessor

    return PySaxonProcessor(license=False)


@lru_cache(maxsize=None)
def _stylesheet(spec: str, kind: str, name: str):
    compiler = _saxon().new_xslt30_processor()
    return compiler.compile_stylesheet(stylesheet_file=str(_rule_file(spec, kind, name)))


def _inspect(data: bytes) -> str:
    """Return the CustomizationID. Refuses DTDs, which UBL never uses and attackers do."""
    state = {"path": [], "id": ""}

    def start(tag, _attrs):
        if not state["path"] and tag not in (f"{UBL}Invoice-2 Invoice", f"{UBL}CreditNote-2 CreditNote"):
            raise CheckError("the root element is not a UBL Invoice or CreditNote")
        state["path"].append(tag.rpartition(" ")[2])

    def text(chunk):
        if len(state["path"]) == 2 and state["path"][1] == "CustomizationID":
            state["id"] += chunk

    def doctype(*_):
        raise CheckError("the file contains a DOCTYPE, which is not allowed in an e-invoice")

    parser = xml.parsers.expat.ParserCreate(namespace_separator=" ")
    parser.StartElementHandler = start
    parser.EndElementHandler = lambda _tag: state["path"].pop()
    parser.CharacterDataHandler = text
    parser.StartDoctypeDeclHandler = doctype
    try:
        parser.Parse(data, True)
    except xml.parsers.expat.ExpatError as e:
        raise CheckError(f"not well-formed XML: {e}") from e
    return state["id"].strip()


def check(path: str | os.PathLike, spec: str = DEFAULT_SPEC) -> list[Issue]:
    """Return every rule the invoice breaks. An empty list means it passed."""
    if spec not in SPECS:
        raise CheckError(f"unknown spec {spec!r}, choose from {', '.join(SPECS)}")
    try:
        customization = _inspect(Path(path).read_bytes())
    except OSError as e:
        raise CheckError(str(e)) from e
    kind = KINDS.get(customization)
    if kind is None:
        raise CheckError(f"CustomizationID is {customization!r}, expected one of: {', '.join(KINDS)}")

    from saxonche import PySaxonApiError

    saxon = _saxon()
    issues = []
    try:
        document = saxon.parse_xml(xml_file_name=str(Path(path).resolve()))
    except PySaxonApiError as e:
        raise CheckError(f"could not be parsed: {e}") from e
    for name in (SHARED, UAE):
        rules = _stylesheet(spec, kind, name)
        try:
            report = rules.transform_to_value(xdm_node=document)
        except PySaxonApiError as e:
            # The published rules crash on some invoices, e.g. when TaxableAmount is missing.
            # Report that as a failure and keep whatever the other rule set found.
            reason = str(e).split(". Found while")[0]
            message = f"The published rules stopped on this invoice, usually because an amount is missing: {reason}"
            issues.append(Issue("rules-stopped", "error", message, "", ""))
            continue
        issues += _issues(saxon, report, document)
    return issues


def _issues(saxon, report, document) -> list[Issue]:
    xpath = saxon.new_xpath_processor()
    xpath.declare_namespace("svrl", "http://purl.oclc.org/dsdl/svrl")
    xpath.set_context(xdm_item=report.head)
    # Without this an empty or unexpected report would look like a pass.
    if not xpath.effective_boolean_value("exists(//svrl:fired-rule)"):
        raise CheckError("the rules produced no report, so nothing was checked")
    where = saxon.new_xpath_processor()
    where.set_context(xdm_item=document)

    issues = []
    failed = xpath.evaluate("//svrl:failed-assert | //svrl:successful-report")
    for node in failed if failed is not None else ():
        location = node.get_attribute_value("location") or ""
        text = " ".join(node.string_value.split())
        found = where.evaluate_single(f"({location})[not(*)]/normalize-space()") if location else None
        issues.append(
            Issue(
                rule=(node.get_attribute_value("id") or "unknown").lower(),
                severity="warning" if node.get_attribute_value("flag") == "warning" else "error",
                message=re.sub(r"^\[[^\]]+\]\s*-?\s*", "", text),
                location=_short(location),
                found=found.string_value[:120] if found is not None else "",
            )
        )
    return issues


def _short(location: str) -> str:
    """Turn Saxon's fully qualified path into Invoice/InvoiceLine[2]/Item."""
    parts = re.findall(r"(?:\*:|:)?([A-Za-z]+)(?:\[namespace-uri\(\)=[^\]]*\])?(?:\[(\d+)\])?(?=/|$)", location)
    return "/".join(n + (f"[{i}]" if i not in ("", "1") else "") for n, i in parts)


def _files(paths: list[str]) -> list[Path]:
    out: list[Path] = []
    for p in map(Path, paths):
        out += sorted(f for f in p.rglob("*") if f.suffix.lower() == ".xml") if p.is_dir() else [p]
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="uae-einvoice-check", description=__doc__)
    parser.add_argument("paths", nargs="+", help="XML files, or folders to search for them")
    parser.add_argument("--spec", choices=SPECS, default=DEFAULT_SPEC, help="PINT AE version (default: %(default)s)")
    parser.add_argument("--json", action="store_true", help="machine-readable output")
    parser.add_argument("--version", action="version", version=__version__)
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")  # Arabic text on a legacy Windows console

    files = _files(args.paths)
    if not files:
        print("no .xml files found", file=sys.stderr)
        return 2
    results, code = [], 0
    for file in files:
        try:
            issues, problem = check(file, args.spec), None
        except CheckError as e:
            issues, problem = [], str(e)
        errors = sum(i.severity == "error" for i in issues)
        code = max(code, 2 if problem else 1 if errors else 0)
        status = "unreadable" if problem else "fail" if errors else "pass"
        results.append({"file": str(file), "status": status, "problem": problem, "issues": [asdict(i) for i in issues]})
        if not args.json:
            print(f"{status.upper():10} {file}" + (f": {problem}" if problem else ""))
            for i in issues:
                print(f"  {i.severity:7} {i.rule}  {i.message}")
                if i.location:
                    print(f"          at {i.location}" + (f' (found "{i.found}")' if i.found else ""))
    if args.json:
        print(json.dumps({"spec": args.spec, "results": results}, indent=2))
    return code


if __name__ == "__main__":
    sys.exit(main())
