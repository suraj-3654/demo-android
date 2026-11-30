import json
from pathlib import Path
import sys
import tempfile
import unittest
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "kit/tools/flow"))
import dt_workbook as dt
sys.path.insert(0, str(Path(__file__).resolve().parent))
from flow_repo import FlowRepoCase  # noqa: E402

TEMPLATE = ROOT / "kit/.github/skills/flow-dt/Developer_Test_Case_Template.xlsx"
CASE = {"ID": "DT-1-01", "AC": "AC-1", "Title": "Save profile", "Test Steps": "1. Edit\n2. Save",
        "Expected Result": "Profile is saved", "Priority": "Medium"}


class WorkbookTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.output = self.root / "dt-testcases.xlsx"

    def generate(self, cases):
        return dt.generate(TEMPLATE, self.output, cases, "Profile", "feature/profile")

    def test_append_after_manual_edit(self):
        original = TEMPLATE.read_bytes()
        self.generate([CASE])
        with ZipFile(TEMPLATE) as template, ZipFile(self.output) as result:
            self.assertEqual(template.namelist(), result.namelist())
            sheet = dt.CaseSheet(result)
            for part in template.namelist():
                if part != sheet.part:
                    self.assertEqual(template.read(part), result.read(part))
            for tag in ("dataValidations", "conditionalFormatting", "mergeCells", "pane"):
                def elements(archive):
                    doc = dt.minidom.parseString(archive.read(sheet.part))
                    return [n.toxml() for n in doc.getElementsByTagNameNS(dt.NS, tag)]
                self.assertTrue(elements(template))
                self.assertEqual(elements(template), elements(result))
            edited = self.root / "edited.xlsx"
            with ZipFile(edited, "w") as out:
                for name in result.namelist():
                    data = result.read(name)
                    if name == sheet.part:
                        data = data.replace(b">Not Run<", b">Fail<").replace(
                            b'<c r="N7" s="2"/>', b'<c r="N7" t="inlineStr"><is><t>BUG-12</t></is></c>').replace(
                            b'<c r="M7" s="2"/>', b'<c r="M7" t="inlineStr"><is><t>Pixel 8</t></is></c>')
                    out.writestr(name, data)
        edited.replace(self.output)
        result = self.generate([{**CASE, "Title": "Changed"}, {**CASE, "ID": "DT-1-02"}])
        self.assertEqual(result["conflicting_ids_kept"], ["DT-1-01"])
        first, second = dt.read_cases(self.output)
        self.assertEqual((first["Title"], first["Result"], first["Defect ID"], first["Notes"]),
                         (CASE["Title"], "Fail", "BUG-12", "Pixel 8"))
        self.assertEqual((second["Result"], second["Test Steps"]), ("Not Run", CASE["Test Steps"]))
        self.assertEqual(second["Notes"], "")
        before = self.output.read_bytes()
        self.generate([CASE])
        self.assertEqual(before, self.output.read_bytes())
        self.assertEqual(original, TEMPLATE.read_bytes())

    def test_limits_and_invalid_inputs_do_not_write(self):
        self.generate([{**CASE, "ID": f"DT-{n}-01"} for n in range(1, 201)])
        before = self.output.read_bytes()
        for cases in ([{**CASE, "ID": "DT-201-01"}], [CASE, CASE], [{**CASE, "Result": "Pass"}],
                      [{**CASE, "Notes": "Generated note"}]):
            with self.assertRaises(ValueError):
                self.generate(cases)
            self.assertEqual(before, self.output.read_bytes())


class WorkbookCliTests(FlowRepoCase):
    def test_installed_cli(self):
        folder = self.approved_steps()
        cases = self.root / ".flow-kit/.local/tmp/cases.json"
        cases.write_text(json.dumps([CASE]))
        self.assertEqual(self.cli("dt-generate", str(cases))["added"], 1)
        status = self.cli("status")
        self.assertEqual((status["dt"]["not_run"], status["dt"]["csv"]), (1, "fresh"))
        self.assertEqual(self.cli("dt-read")["cases"][0]["Title"], CASE["Title"])
        csv_lines = (folder / "dt-testcases.csv").read_text(encoding="utf-8").splitlines()
        self.assertEqual(csv_lines[0].split(",")[:2], ["ID", "AC"])
        self.assertTrue(csv_lines[1].startswith("DT-1-01,AC-1,"))

    def test_dt_generate_needs_the_sign_offs(self):
        self.git("switch", "-q", "-c", "feature/PAY-1-refund")
        self.start()
        (self.root / ".flow-kit/PAY-1-refund/plan.md").write_text("# Plan\n")
        cases = self.root / ".flow-kit/.local/tmp/cases.json"
        cases.write_text(json.dumps([CASE]))
        refused = self.cli("dt-generate", str(cases), ok=False)
        self.assertEqual(refused["error_kind"], "gate")
        self.assertFalse((self.root / ".flow-kit/PAY-1-refund/dt-testcases.xlsx").exists())
