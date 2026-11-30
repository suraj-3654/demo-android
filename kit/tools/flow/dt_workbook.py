"""Read and append DT cases without re-creating the template's Excel assets."""

import csv
import io
import os
import posixpath
import re
from pathlib import Path
from tempfile import NamedTemporaryFile
from xml.dom import minidom
from xml.etree import ElementTree as ET
from xml.parsers.expat import ExpatError
from zipfile import BadZipFile, ZipFile


NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
HEADERS = ("ID", "AC", "Module / Feature", "Title", "Preconditions", "Test Steps",
           "Test Data", "Expected Result", "Priority", "Result", "Actual Result", "Notes", "Defect ID")
AUTHOR_FIELDS = set(HEADERS) - {"Result", "Actual Result", "Notes", "Defect ID"}
CASE_ID = re.compile(r"DT-(?:[0-9]+|X)-[0-9]{2}")
ERRORS = (ValueError, OSError, KeyError, BadZipFile, ET.ParseError, ExpatError)


def children(node, name):
    return [n for n in node.childNodes if n.namespaceURI == NS and n.localName == name]


def text(node):
    return "".join(c.data for t in node.getElementsByTagNameNS(NS, "t")
                   for c in t.childNodes if c.nodeType == c.TEXT_NODE)


class CaseSheet:
    def __init__(self, archive):
        book = ET.fromstring(archive.read("xl/workbook.xml"))
        sheet = book.find(f".//{{{NS}}}sheet[@name='Test Cases']")
        if sheet is None:
            raise ValueError("Missing Test Cases sheet")
        links = ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
        parts = {link.attrib["Id"]: posixpath.normpath(posixpath.join(
            "xl", link.attrib["Target"])).lstrip("/") for link in links}
        self.part = parts[sheet.attrib[f"{{{REL}}}id"]]
        self.doc = minidom.parseString(archive.read(self.part))
        self.cells = {c.getAttribute("r"): c for c in self.doc.getElementsByTagNameNS(NS, "c")}
        self.strings = []
        for link in links:
            if link.attrib["Type"] == REL + "/sharedStrings":
                strings = minidom.parseString(archive.read(parts[link.attrib["Id"]]))
                self.strings = [text(si) for si in strings.getElementsByTagNameNS(NS, "si")]
        self.columns = {}
        for ref in self.cells:
            m = re.fullmatch(r"([A-Z]+)6", ref)
            if m and self.value(ref) in HEADERS:
                header = self.value(ref)
                if header in self.columns:
                    raise ValueError(f"Duplicate Test Cases header: {header}")
                self.columns[header] = m[1]
        missing = set(HEADERS) - self.columns.keys()
        if missing:
            raise ValueError("Missing Test Cases headers: " + ", ".join(sorted(missing)))

    def value(self, ref):
        c = self.cells.get(ref)
        if c is None:
            return ""
        if c.getAttribute("t") == "inlineStr":
            return text(c)
        values = children(c, "v")
        raw = "".join(n.data for n in values[0].childNodes) if values else ""
        if c.getAttribute("t") == "s":
            if not raw.isdigit() or int(raw) >= len(self.strings):
                raise ValueError(f"Invalid shared string at {ref}")
            return self.strings[int(raw)]
        return raw

    def records(self):
        records = {}
        last = 6
        for row in self.doc.getElementsByTagNameNS(NS, "row"):
            number = int(row.getAttribute("r"))
            if number < 7:
                continue
            data = {h: self.value(f"{col}{number}") for h, col in self.columns.items()}
            if not any(data.values()) and not row.getElementsByTagNameNS(NS, "f"):
                continue
            key = data["ID"]
            if not CASE_ID.fullmatch(key) or key in records:
                raise ValueError(f"Invalid or duplicate DT ID at row {number}: {key!r}")
            records[key] = data
            last = max(last, number)
        return records, last

    def put(self, ref, value):
        if not value:
            return
        c = self.cells.get(ref)
        if c is None:
            raise ValueError(f"Missing formatted template cell {ref}")
        if len(value.encode("utf-16-le")) > 65534 or re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]", value):
            raise ValueError(f"Text is too long or contains invalid Excel characters at {ref}")
        while c.firstChild:
            c.removeChild(c.firstChild)
        c.setAttribute("t", "inlineStr")
        parent = c
        for tag in ("is", "t"):
            node = self.doc.createElementNS(NS, f"{c.prefix}:{tag}" if c.prefix else tag)
            parent.appendChild(node)
            parent = node
        parent.setAttribute("xml:space", "preserve")
        parent.appendChild(self.doc.createTextNode(value))


def read_cases(path):
    with ZipFile(path) as archive:
        return list(CaseSheet(archive).records()[0].values())


def csv_text(path):
    """The workbook's cases as CSV text with "\\n" line endings, for a diffable copy."""
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(HEADERS)
    for case in read_cases(path):
        writer.writerow([case.get(header, "") for header in HEADERS])
    return out.getvalue()


def generate(template, destination, cases, feature, branch):
    if not isinstance(cases, list) or not cases:
        raise ValueError("Expected a non-empty JSON array of DT cases")
    if destination.resolve() == template.resolve():
        raise ValueError("Output must not be the template")
    if destination.with_name("~$" + destination.name).exists():
        raise ValueError("Save and close the workbook in Excel before generating")
    existing = destination.exists()
    pending = []
    skipped = []
    conflicts = []
    temp = None
    try:
        with ZipFile(destination if existing else template) as archive:
            sheet = CaseSheet(archive)
            records, last = sheet.records()
            seen = set()
            for case in cases:
                if not isinstance(case, dict) or set(case) - AUTHOR_FIELDS or not all(
                        isinstance(v, str) for v in case.values()):
                    raise ValueError("Cases must use authoring headers and text values only")
                key = case.get("ID", "")
                if not CASE_ID.fullmatch(key) or key in seen:
                    raise ValueError(f"Invalid or duplicate input ID: {key!r}")
                seen.add(key)
                for field in ("AC", "Title", "Test Steps", "Expected Result"):
                    if not case.get(field, "").strip():
                        raise ValueError(f"{key}: missing {field}")
                if case.get("Priority") not in ("Low", "Medium", "High", "Critical"):
                    raise ValueError(f"{key}: invalid Priority")
                if key in records:
                    skipped.append(key)
                    if any(records[key][h] != v for h, v in case.items()):
                        conflicts.append(key)
                else:
                    pending.append(case)
            if pending and last + len(pending) > 206:
                raise ValueError("Not enough formatted rows: the template supports 200 cases")
            if not existing:
                sheet.put("F3", feature)
                sheet.put("F4", branch)
            for number, case in enumerate(pending, last + 1):
                for header, value in {**case, "Result": "Not Run"}.items():
                    sheet.put(f"{sheet.columns[header]}{number}", value)
            if pending or not existing:
                with NamedTemporaryFile(dir=destination.parent, prefix=".~dt-", suffix=".tmp",
                                        delete=False) as f:
                    temp = Path(f.name)
                with ZipFile(temp, "w") as out:
                    for part in archive.infolist():
                        out.writestr(part, sheet.doc.toxml(encoding="utf-8") if part.filename == sheet.part
                                     else archive.read(part))
        if temp:
            os.replace(temp, destination)
    finally:
        if temp and temp.exists():
            temp.unlink()
    return {"added": len(pending), "retained": skipped, "conflicting_ids_kept": conflicts}
