"""Design docs come from a separate design-docs repo (main only), pinned per feature."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "kit/tools/flow"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import design_docs as dd
from design_repo import DesignRepo, env

TDD = "mobile/payments/refunds.md"
BDD = "mobile/basic.md"
BRANCH = "feature/PAY-1-refund"
AZURE_HTTPS = "https://dev.azure.com/contoso/Mobile%20Apps/_git/design-docs"
AZURE_SSH = "git@ssh.dev.azure.com:v3/contoso/Mobile%20Apps/design-docs"


class UrlAndPathTests(unittest.TestCase):
    def test_azure_urls_are_accepted_and_linked(self):
        for url in (AZURE_HTTPS, "https://contoso@dev.azure.com/contoso/Mobile%20Apps/_git/design-docs",
                    AZURE_SSH, "https://contoso.visualstudio.com/DefaultCollection/Mobile%20Apps/_git/design-docs",
                    "contoso@vs-ssh.visualstudio.com:v3/contoso/Mobile%20Apps/design-docs"):
            self.assertEqual(dd.check_url(url), url)
            self.assertTrue(dd.same_repo(url, AZURE_HTTPS), url)
        self.assertEqual(dd.web_link(AZURE_SSH, "abc123", "a b/c.md"),
                         "https://dev.azure.com/contoso/Mobile%20Apps/_git/design-docs?path=/a%20b/c.md&version=GCabc123")
        self.assertEqual(dd.web_base("https://contoso.visualstudio.com/Mobile/_git/docs"),
                         "https://contoso.visualstudio.com/Mobile/_git/docs")
        self.assertEqual(dd.repo_name(AZURE_SSH), "design-docs")
        self.assertFalse(dd.same_repo(AZURE_HTTPS, "https://dev.azure.com/contoso/Mobile%20Apps/_git/other"))

    def test_unsafe_urls_are_refused(self):
        for url in ("https://user:token@dev.azure.com/c/p/_git/r", "https://:pat@dev.azure.com/c/p/_git/r",
                    "http://dev.azure.com/c/p/_git/r", "ext::sh -c touch% /tmp/x", "-uhack", "fd::3",
                    "https://dev.azure.com/c/p/_git/r?token=1", "file:///srv/docs", "/srv/docs", "",
                    "https://PAT123@dev.azure.com/c/p/_git/r", "https://ghp_token@github.com/o/r.git"):
            with mock.patch.dict(os.environ, {dd.ALLOW_LOCAL_ENV: ""}):
                with self.assertRaises(dd.DesignError, msg=url):
                    dd.check_url(url)
        with mock.patch.dict(os.environ, {dd.ALLOW_LOCAL_ENV: "1"}):
            self.assertEqual(dd.check_url("/srv/docs"), "/srv/docs")
            with self.assertRaises(dd.DesignError):
                dd.check_url("relative/docs")

    def test_doc_paths(self):
        self.assertEqual(dd.check_doc_path(".\\mobile\\a.md"), "mobile/a.md")
        for bad in ("../a.md", "/a.md", "C:/a.md", "a/../../b.md", "-x", "a//b.md", ""):
            with self.assertRaises(dd.DesignError, msg=bad):
                dd.check_doc_path(bad)

    def test_linked_paths(self):
        text = (b"![d](img/flow.png) [s](../shared/api.md#errors) [w](https://x.org/a.png) "
                b"[a](#top) [up](../../../outside.md) [root](../../top.md) <img src=\"img/x.svg\">")
        self.assertEqual(dd.linked_paths(text, "mobile/pay/doc.md"),
                         ["mobile/pay/img/flow.png", "mobile/shared/api.md", "top.md", "mobile/pay/img/x.svg"])
        self.assertEqual(dd.linked_paths(text, "doc.txt"), [])


class DesignDocsCliTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.tmp = Path(temp.name)
        self.design = DesignRepo(self.tmp / "design-docs")
        self.first = self.design.commit({TDD: "# PAY-1 Refunds\n\n![flow](img/flow.png)\n\n## 3.2 Refunds\n",
                                         BDD: "# Basic design\n",
                                         "mobile/payments/img/flow.png": "png",
                                         "mobile/login.md": "# Login\n", "web/checkout.md": "# PAY-1 web\n"})
        self.root = self.tmp / "app"
        self.root.mkdir()
        self.git("init", "-q", "-b", "develop")
        for key, value in (("user.name", "Dev One"), ("user.email", "dev@example.com"), ("commit.gpgsign", "false")):
            self.git("config", key, value)
        self.install("--design-repo", self.design.url, "--design-subpath", "mobile",
                     "--basic-design-doc", BDD)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "install")
        self.git("switch", "-q", "-c", BRANCH)

    def git(self, *args, cwd=None):
        return subprocess.run(["git", *args], cwd=cwd or self.root, check=True, capture_output=True,
                              text=True).stdout.strip()

    def install(self, *args, ok=True):
        run = subprocess.run([sys.executable, str(ROOT / "install.py"), "--platform", "android", *args,
                              str(self.root)], capture_output=True, text=True, env=env())
        self.assertEqual(run.returncode == 0, ok, run.stderr + run.stdout)
        return run.stdout + run.stderr

    def cli(self, *args, ok=True, cwd=None, extra_env=None):
        run = subprocess.run([sys.executable, "tools/flow/flow.py", *args], cwd=cwd or self.root,
                             capture_output=True, text=True, env={**env(), **(extra_env or {})})
        self.assertEqual(run.returncode, 0 if ok else 1, run.stderr + run.stdout)
        return json.loads(run.stdout)

    def feature(self):
        return json.loads((self.root / ".flow-kit/PAY-1-refund/feature.json").read_text())

    def events(self, root=None):
        path = (root or self.root) / ".flow-kit/PAY-1-refund/events.jsonl"
        return [json.loads(line) for line in path.read_text().splitlines()]

    def ignored(self, path):
        return subprocess.run(["git", "check-ignore", "-q", "--no-index", path], cwd=self.root).returncode == 0

    # ------------------------------------------------------------- tests

    def test_install_writes_the_team_config(self):
        config = json.loads((self.root / ".flow-kit/config.json").read_text())
        self.assertEqual(config, {
            "design_docs": {"repo": self.design.url, "subpath": "mobile"},
            "basic_design_docs": {"path": BDD},
        })
        self.assertIn(".flow-kit/config.json", self.git("ls-files", ".flow-kit"))
        self.assertTrue((self.root / "tools/flow/design_docs.py").is_file())
        shown = self.cli("design-config")
        self.assertEqual((shown["repo"], shown["branch"], shown["subpath"]), (self.design.url, "main", "mobile"))
        self.assertEqual(shown["basic_design_docs"]["path"], BDD)
        self.assertIn("main is at", self.install("--check-design"))
        out = self.install("--design-repo", "https://me:secret@dev.azure.com/c/p/_git/r", ok=False)
        self.assertIn("password or token", out)
        self.assertEqual(json.loads((self.root / ".flow-kit/config.json").read_text()), config)
        bad = self.cli("design-config", "--repo", "ext::sh -c id", ok=False)
        self.assertEqual(bad["error_kind"], "config")

    def test_install_with_design_repo_requires_project_bdd_path(self):
        config_path = self.root / ".flow-kit/config.json"
        config = json.loads(config_path.read_text())
        config.pop("basic_design_docs")
        config_path.write_text(json.dumps(config))
        out = self.install("--design-repo", self.design.url, ok=False)
        self.assertIn("A project Basic Design Document is required", out)
        self.assertNotIn("--basic-design-doc", json.loads(config_path.read_text()))

    def test_design_configured_project_bdd_is_pinned_without_a_task_argument(self):
        changed = self.cli("design-config", "--basic-design-doc", "mobile/login.md")
        self.assertEqual(changed["basic_design_docs"]["path"], "mobile/login.md")
        started = self.cli("start", "PAY-1", "refund", "--tdd", TDD)
        self.assertEqual(started["basic_design_docs"]["paths"], ["mobile/login.md"])

    def test_configurable_design_branch(self):
        shown = self.cli("design-config", "--branch", "docs")
        self.assertEqual(shown["branch"], "docs")
        config = json.loads((self.root / ".flow-kit/config.json").read_text())
        self.assertEqual(config["design_docs"]["branch"], "docs")

        self.design.git("switch", "-q", "-c", "docs")
        docs_sha = self.design.commit({TDD: "# Docs branch\n"})
        found = self.cli("design-list")
        self.assertEqual(found["branch"], "docs")
        self.assertEqual(found["sha"], docs_sha)

        started = self.cli("start", "PAY-1", "refund", "--tdd", TDD)
        self.assertEqual(started["tdd"]["branch"], "docs")
        self.assertEqual(started["tdd"]["sha"], docs_sha)
        self.assertEqual(self.feature()["tdd"]["branch"], "docs")

        invalid = self.cli("design-config", "--branch", "../bad", ok=False)
        self.assertEqual(invalid["error_kind"], "config")

    def test_basic_design_docs_configuration_and_lifecycle(self):
        self.design.git("switch", "-q", "-c", "basic-design")
        first_bdd = self.design.commit({"foundations/PAY-1.md": "# Basic design v1\n"})
        self.install("--design-branch", "basic-design", "--basic-design-subpath", "foundations",
                     "--basic-design-doc", "foundations/PAY-1.md")
        configured = self.cli("design-config")
        self.assertEqual(configured["basic_design_docs"],
                         {"branch": "basic-design", "subpath": "foundations", "path": "foundations/PAY-1.md"})
        self.assertEqual(configured["branch"], configured["basic_design_docs"]["branch"])
        saved = json.loads((self.root / ".flow-kit/config.json").read_text())
        self.assertEqual(saved["basic_design_docs"], {
            "subpath": "foundations", "path": "foundations/PAY-1.md",
        })

        listed = self.cli("basic-design-list")
        self.assertEqual((listed["branch"], listed["sha"], [doc["path"] for doc in listed["docs"]]),
                         ("basic-design", first_bdd, ["foundations/PAY-1.md"]))
        started = self.cli("start", "PAY-1", "refund", "--tdd", TDD)
        bdd = started["basic_design_docs"]
        self.assertEqual((bdd["branch"], bdd["sha"], bdd["paths"]),
                         ("basic-design", first_bdd, ["foundations/PAY-1.md"]))
        self.assertEqual((self.feature()["tdd"]["branch"], self.feature()["basic_design_docs"]["branch"]),
                         ("basic-design", "basic-design"))
        self.assertIn("Basic design v1", (self.root / bdd["local_paths"][0]).read_text())

        feature = self.feature()
        feature["basic_design_docs"]["branch"] = "legacy-independent-branch"
        feature_path = self.root / ".flow-kit/PAY-1-refund/feature.json"
        feature_path.write_text(json.dumps(feature, indent=2) + "\n")
        normalized = self.cli("design-sync", "--repin")
        self.assertEqual(normalized["basic_repinned"]["from"], first_bdd)
        self.assertEqual(normalized["basic_repinned"]["to"], first_bdd)
        self.assertEqual(self.feature()["basic_design_docs"]["branch"], "basic-design")

        second_bdd = self.design.commit({"foundations/PAY-1.md": "# Basic design v2\n"})
        sync = self.cli("design-sync")
        self.assertTrue(sync["basic_design_docs"]["outdated"])
        self.assertEqual(sync["basic_latest"], second_bdd)
        repinned = self.cli("design-sync", "--repin")
        self.assertEqual(repinned["basic_repinned"]["to"], second_bdd)
        fetched = self.cli("basic-design-fetch")
        self.assertEqual(fetched["basic_design_docs"]["sha"], second_bdd)
        self.assertIn("Basic design v2", (self.root / fetched["basic_design_docs"]["local_paths"][0]).read_text())

    def test_list_and_start_pin_the_latest_main(self):
        found = self.cli("design-list", "--match", "PAY-1")
        self.assertEqual([d["path"] for d in found["docs"]], [TDD])
        self.assertEqual([d["path"] for d in self.cli("design-list", "--match", "PAY-1", "--all")["docs"]],
                         [TDD, "web/checkout.md"])
        self.assertEqual(self.cli("design-list", "--match", "login")["docs"][0]["in_name"], ["login"])

        started = self.cli("start", "PAY-1", "refund", "--tdd", TDD, "--tdd-sections", "3.2 Refunds")
        self.assertTrue(started["pinned"])
        self.assertEqual(started["warnings"], [])
        tdd = started["tdd"]
        self.assertEqual((tdd["sha"], tdd["paths"], tdd["sections"], tdd["outdated"], tdd["note"]),
                         (self.first, [TDD], "3.2 Refunds", False, None))
        local = self.root / tdd["local_paths"][0]
        self.assertEqual(local.read_text(), (self.design.path / TDD).read_text())
        self.assertTrue(tdd["assets"][0].endswith("mobile/payments/img/flow.png"))
        self.assertTrue(self.ignored(tdd["local_paths"][0]))
        self.assertTrue(".flow-kit/.local/design-docs/" in tdd["local_paths"][0])
        self.assertEqual(self.feature()["tdd"]["repo"], self.design.url)
        self.assertEqual(self.feature()["tdd"]["branch"], "main")
        status = self.cli("status")
        self.assertTrue(status["tdd"]["snapshot_ready"])
        self.assertEqual(status["next_step"], "Fill inputs/task.md (/flow-start).")
        rerun = self.cli("start", "PAY-1", "refund", "--tdd", TDD, "--tdd-sections", "3.4 Errors")
        self.assertFalse(rerun["pinned"])
        self.assertEqual((rerun["tdd"]["sha"], rerun["tdd"]["sections"]), (self.first, "3.4 Errors"))

    def test_only_paths_on_main_can_be_pinned(self):
        self.design.git("switch", "-q", "-c", "draft")
        self.design.commit({"mobile/draft.md": "# Draft\n"})
        self.design.git("switch", "-q", "main")
        for path in ("mobile/draft.md", "mobile/missing.md"):
            result = self.cli("start", "PAY-1", "refund", "--tdd", path, ok=False)
            self.assertEqual(result["error_kind"], "path_not_found")
        self.assertEqual(self.cli("start", "PAY-1", "refund", "--tdd", "../x.md", ok=False)["error_kind"], "path")
        self.assertFalse((self.root / ".flow-kit/PAY-1-refund").exists())

    def test_start_requires_a_basic_design_document(self):
        config_path = self.root / ".flow-kit/config.json"
        config = json.loads(config_path.read_text())
        config.pop("basic_design_docs")
        config_path.write_text(json.dumps(config))
        result = self.cli("start", "PAY-1", "refund", "--tdd", TDD, ok=False)
        self.assertEqual(result["error_kind"], "missing_basic_design_doc")
        self.assertIn("design-config --basic-design-doc", result["next_step"])
        self.assertFalse((self.root / ".flow-kit/PAY-1-refund").exists())

    def test_setup_gate_blocks_legacy_feature_without_a_basic_design_document(self):
        self.cli("start", "PAY-1", "refund", "--tdd", TDD)
        path = self.root / ".flow-kit/PAY-1-refund/feature.json"
        feature = json.loads(path.read_text())
        feature.pop("basic_design_docs")
        path.write_text(json.dumps(feature))
        status = self.cli("status")
        self.assertIn("project-configured Basic Design Document", status["next_step"])

    def test_drift_is_reported_recorded_and_repinned(self):
        self.cli("start", "PAY-1", "refund", "--tdd", TDD)
        unrelated = self.design.commit({"mobile/login.md": "# Login v2\n"})
        synced = self.cli("design-sync")
        self.assertEqual((synced["latest_main"], synced["tdd"]["main_moved"], synced["tdd"]["outdated"]),
                         (unrelated, True, False))
        self.assertIsNone(synced["note"])

        second = self.design.commit({TDD: "# PAY-1 Refunds v2\n"})
        self.assertFalse(self.cli("status")["tdd"]["outdated"])
        synced = self.cli("design-sync")
        self.assertEqual(synced["tdd"]["changed_since_pin"], [{"path": TDD, "status": "modified"}])
        self.assertIn("Design doc outdated", synced["note"])
        status = self.cli("status")["tdd"]
        self.assertTrue(status["outdated"])
        self.assertEqual((status["sha"], status["latest_main"]), (self.first, second))
        self.cli("design-sync")
        self.assertEqual([e["event"] for e in self.events()],
                         ["start", "design-sync", "basic-design-sync", "design-sync", "basic-design-sync"])
        self.assertTrue(self.events()[-2]["outdated"])

        repinned = self.cli("design-sync", "--repin")
        self.assertEqual(repinned["repinned"]["to"], second)
        self.assertEqual((self.feature()["tdd"]["sha"], repinned["tdd"]["outdated"]), (second, False))
        tdd_repin = next(event for event in reversed(self.events()) if event["event"] == "design-repin")
        self.assertEqual((tdd_repin["previous_sha"], tdd_repin["tdd"]["sha"]), (self.first, second))
        self.assertIn("Refunds v2", (self.root / repinned["tdd"]["local_paths"][0]).read_text())

        self.design.move(TDD, "mobile/payments/refunds-v3.md")
        moved = self.cli("design-sync", "--repin", ok=False)
        self.assertEqual(moved["error_kind"], "path_not_found")
        self.assertEqual(moved["changed_since_pin"][0]["renamed_to"], "mobile/payments/refunds-v3.md")
        self.assertEqual(self.feature()["tdd"]["sha"], second)

    def test_offline_uses_the_last_fetch(self):
        self.cli("start", "PAY-1", "refund", "--tdd", TDD)
        self.design.commit({TDD: "# v2\n"})
        hidden = self.design.path.with_name("gone")
        self.design.path.rename(hidden)
        synced = self.cli("design-sync")
        self.assertTrue(synced["offline"])
        self.assertTrue(synced["warnings"])
        self.assertFalse(synced["tdd"]["outdated"])
        self.assertTrue(self.cli("status")["tdd"]["snapshot_ready"])
        self.assertEqual(self.cli("design-list", "--offline")["sha"], self.first)
        self.assertEqual(self.cli("design-sync", "--repin", ok=False)["error_kind"], "offline")
        shutil.rmtree(self.root / ".flow-kit/.local/design-docs")
        failed = self.cli("design-sync", ok=False)
        self.assertIn(failed["error_kind"], ("not_found", "network"))
        self.assertTrue(failed["next_step"])
        status = self.cli("status")["tdd"]
        self.assertEqual((status["snapshot_ready"], status["outdated"]), (False, None))
        self.assertIn("design-sync", status["note"])

    def test_agent_runs_never_wait_for_sign_in(self):
        self.cli("design-config", "--repo", "https://127.0.0.1:9/contoso/_git/docs")
        failed = self.cli("design-list", ok=False, extra_env={"FLOW_KIT_GIT_TIMEOUT": "20"})
        self.assertIn(failed["error_kind"], ("network", "timeout"))
        self.assertIn("--interactive", failed["next_step"])

    def test_not_configured(self):
        (self.root / ".flow-kit/config.json").unlink()
        result = self.cli("start", "PAY-1", "refund", "--tdd", TDD, ok=False)
        self.assertEqual(result["error_kind"], "not_configured")
        result = self.cli("start", "PAY-1", "refund", ok=False)
        self.assertEqual(result["error_kind"], "not_configured")
        self.assertIn("design-config", result["next_step"])
        self.assertFalse((self.root / ".flow-kit/PAY-1-refund").exists())

    def test_local_override_must_name_the_same_repo(self):
        self.assertEqual(self.cli("design-config", "--local", "--repo", "file://" + self.design.url)["local_override"],
                         "file://" + self.design.url)
        self.assertTrue(self.ignored(".flow-kit/.local/config.json"))
        other = DesignRepo(self.tmp / "other")
        self.cli("design-config", "--local", "--repo", other.url, ok=False)
        self.assertEqual(self.cli("start", "PAY-1", "refund", "--tdd", TDD)["tdd"]["sha"], self.first)

    def test_local_clone_override_reads_its_remote_main_without_the_test_switch(self):
        azure = "https://dev.azure.com/contoso/Mobile/_git/design-docs"
        no_switch = {dd.ALLOW_LOCAL_ENV: ""}
        clone = self.tmp / "clone"
        self.git("clone", "-q", self.design.url, str(clone), cwd=self.tmp)
        self.git("remote", "set-url", "origin", azure, cwd=clone)
        self.git("config", f"url.{self.design.url}.insteadOf", azure, cwd=clone)
        for key, value in (("user.name", "Dev One"), ("user.email", "dev@example.com"), ("commit.gpgsign", "false")):
            self.git("config", key, value, cwd=clone)
        self.cli("design-config", "--repo", azure, extra_env=no_switch)
        self.assertEqual(self.cli("design-config", "--repo", self.design.url, ok=False,
                                  extra_env=no_switch)["error_kind"], "config")
        other = DesignRepo(self.tmp / "other")
        refused = self.cli("design-config", "--local", "--repo", other.url, ok=False, extra_env=no_switch)
        self.assertIn("not a clone", refused["error"])
        shown = self.cli("design-config", "--local", "--repo", str(clone), extra_env=no_switch)
        self.assertEqual((shown["repo"], shown["fetch_url"], shown["fetch_ref"]),
                         (azure, str(clone), "refs/remotes/origin/main"))
        (clone / "draft.md").write_text("unpushed draft\n")
        self.git("add", "-A", cwd=clone)
        self.git("commit", "-q", "-m", "draft", cwd=clone)
        newer = self.design.commit({TDD: "# v2\n"})
        started = self.cli("start", "PAY-1", "refund", "--tdd", TDD, extra_env=no_switch)
        self.assertEqual((started["tdd"]["repo"], started["tdd"]["sha"]), (azure, self.first))
        self.assertIsNone(self.cli("design-sync", extra_env=no_switch)["tdd"]["note"])
        self.git("fetch", "-q", "origin", cwd=clone)
        self.assertIn("Design doc outdated", self.cli("design-sync", extra_env=no_switch)["tdd"]["note"])
        self.assertEqual(self.cli("design-sync", "--repin", extra_env=no_switch)["tdd"]["sha"], newer)

    def test_reviewer_fetches_the_pinned_commit_without_touching_the_record(self):
        self.cli("start", "PAY-1", "refund", "--tdd", TDD)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "PAY-1 record")
        newer = self.design.commit({TDD: "# v2\n"})
        reviewer = self.tmp / "reviewer"
        self.git("clone", "-q", "--branch", BRANCH, str(self.root), str(reviewer), cwd=self.tmp)
        before = (reviewer / ".flow-kit/PAY-1-refund/events.jsonl").read_text()

        fetched = self.cli("design-fetch", cwd=reviewer)
        self.assertEqual(fetched["source"], "feature record")
        tdd = fetched["tdd"]
        self.assertEqual((tdd["sha"], tdd["latest_main"], tdd["on_main"], tdd["outdated"]),
                         (self.first, newer, True, True))
        self.assertEqual((reviewer / tdd["local_paths"][0]).read_text(), "# PAY-1 Refunds\n\n![flow](img/flow.png)\n\n## 3.2 Refunds\n")
        explicit = self.cli("design-fetch", "--sha", self.first[:12], "--path", TDD, cwd=reviewer)
        self.assertEqual((explicit["source"], explicit["tdd"]["sha"]), ("arguments", self.first))
        self.assertEqual(self.cli("design-fetch", "--sha", "0" * 40, "--path", TDD, cwd=reviewer, ok=False)["error_kind"],
                         "sha_not_found")
        self.assertEqual(self.cli("design-fetch", "--sha", self.first, "--path", "mobile/nope.md", cwd=reviewer,
                                  ok=False)["error_kind"], "path_not_found")
        self.assertEqual((reviewer / ".flow-kit/PAY-1-refund/events.jsonl").read_text(), before)
        self.assertEqual(self.git("status", "--porcelain", cwd=reviewer), "")
        self.assertEqual(self.cli("pr-review", "5", cwd=reviewer)["feature_record"]["tdd"]["sha"], self.first)


if __name__ == "__main__":
    unittest.main()
