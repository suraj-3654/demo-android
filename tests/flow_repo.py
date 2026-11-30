"""Test fixture: an app repo with flow-kit installed and a local design-docs repo."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

try:
    import pty
except ImportError:  # Windows
    pty = None

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "kit/tools/flow"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import dt_workbook as dt  # noqa: E402
from design_repo import DesignRepo, env  # noqa: E402

TDD = "mobile/refunds.md"
BDD = "mobile/basic.md"
FEATURE = ".flow-kit/PAY-1-refund"
BRANCH = "feature/PAY-1-refund"
TASK = "# Task\n\n- AC-1 A customer can refund an order.\n"
QUESTIONS = "# Questions\n\nNo open questions.\n"
CASE = {"ID": "DT-1-01", "AC": "AC-1", "Title": "Refund", "Test Steps": "1. Tap Refund",
        "Expected Result": "Refund is shown", "Priority": "High"}
REVIEW = ("| ID | Persona | Severity | File:line | Finding | Suggested fix | Status |\n"
          "| --- | --- | --- | --- | --- | --- | --- |\n"
          "| R-01 | Security | Minor | App/Refund.swift:1 | Log line | Remove it | Open |\n")


class FlowRepoCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.design = DesignRepo(Path(temp.name) / "design-docs")
        self.design.commit({TDD: "# Refunds\n", BDD: "# Basic design\n"})
        self.root = Path(temp.name) / "app"
        self.root.mkdir()
        self.git("init", "-q", "-b", "develop")
        for key, value in (("user.name", "Dev One"), ("user.email", "dev@example.com"),
                           ("commit.gpgsign", "false")):
            self.git("config", key, value)
        self.install()
        self.commit("install flow-kit")

    # ------------------------------------------------------------ helpers

    def git(self, *args):
        return subprocess.run(["git", *args], cwd=self.root, check=True, capture_output=True,
                              text=True).stdout.strip()

    def commit(self, message):
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)

    def install(self):
        return subprocess.run([sys.executable, str(ROOT / "install.py"), "--platform", "ios",
                               "--design-repo", self.design.url, "--basic-design-doc", BDD, str(self.root)],
                              check=True, capture_output=True, text=True, env=env()).stdout

    def cli(self, *args, ok=True):
        run = subprocess.run([sys.executable, "tools/flow/flow.py", *args], cwd=self.root,
                             stdin=subprocess.DEVNULL, capture_output=True, text=True, env=env())
        self.assertEqual(run.returncode, 0 if ok else 1, run.stderr + run.stdout)
        return json.loads(run.stdout)

    def approve(self, name, *extra, answer=None, ok=True):
        """Run `approve` as the developer does: at a terminal, typing the name to confirm."""
        if pty is None:
            self.skipTest("approve needs a terminal; pty is not available on this platform")
        master, slave = pty.openpty()
        try:
            proc = subprocess.Popen([sys.executable, "tools/flow/flow.py", "approve", name, *extra],
                                    cwd=self.root, stdin=slave, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                    text=True, env=env())
            os.write(master, f"{name if answer is None else answer}\n".encode())
            out, err = proc.communicate(timeout=120)
        finally:
            os.close(slave)
            os.close(master)
        self.assertEqual(proc.returncode, 0 if ok else 1, err + out)
        result = json.loads(out)
        result["_prompt"] = err
        return result

    def ignored(self, path):
        return subprocess.run(["git", "check-ignore", "-q", "--no-index", path], cwd=self.root).returncode == 0

    def status_lines(self):
        return self.git("status", "--porcelain", "--untracked-files=all").splitlines()

    def start(self, *extra, ok=True):
        return self.cli("start", "PAY-1", "refund", "--tdd", TDD, *extra, ok=ok)

    def write(self, relpath, text):
        path = self.root / relpath
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def approved_steps(self, steps="# Steps\n\n- [ ] S001 Add refund\n"):
        """Start PAY-1 and take it through approved clarifications, plan and steps."""
        self.git("switch", "-q", "-c", BRANCH)
        self.start()
        folder = self.root / FEATURE
        (folder / "inputs/task.md").write_text(TASK)
        (folder / "questions.md").write_text(QUESTIONS)
        self.approve("questions")
        (folder / "plan.md").write_text("# Plan\n")
        self.approve("plan")
        (folder / "steps.md").write_text(steps)
        self.approve("steps")
        return folder

    def ready_feature(self):
        """Take PAY-1 to the point where every PR gate has passed."""
        folder = self.approved_steps()
        self.cli("done", "S001")
        self.commit("S001")
        self.approve("S001")
        cases = self.root / ".flow-kit/.local/tmp/cases.json"
        cases.write_text(json.dumps([CASE]))
        self.cli("dt-generate", str(cases))
        self.set_dt_result("Pass")
        self.cli("dt-export")
        (folder / "review.md").write_text(REVIEW)
        (folder / "pr-description.md").write_text("## PAY-1 · Refund\n")
        return folder

    def set_dt_result(self, result):
        path = self.root / FEATURE / "dt-testcases.xlsx"
        edited = path.with_name("edited.xlsx")
        with ZipFile(path) as source, ZipFile(edited, "w") as out:
            part = dt.CaseSheet(source).part
            for name in source.namelist():
                data = source.read(name)
                if name == part:
                    data = data.replace(b">Not Run<", f">{result}<".encode())
                out.writestr(name, data)
        edited.replace(path)

    def events(self):
        lines = (self.root / FEATURE / "events.jsonl").read_text(encoding="utf-8").splitlines()
        return [json.loads(line) for line in lines]
