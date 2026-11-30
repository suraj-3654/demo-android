#!/usr/bin/env python3
"""flow.py: helper for the AI-assisted development workflow (MVP).

Every command prints one JSON object, so Copilot skills can read the result.
Exit code is 0 on success and 1 on error (the JSON then has "ok": false).

Each feature's records live in .flow-kit/<ID>-<slug>/ and are committed with the
feature, so they can be audited later. Per-developer state (active feature pointer,
scratch files, reviewer working files, cached design docs) lives in .flow-kit/.local/,
which git ignores.

Technical design documents (TDDs) live in a separate design-docs repo on Azure DevOps
and are read from the configured branch, defaulting to main (see design_docs.py).
/flow-start pins the commit; status reports whether pinned docs have changed since.

The developer signs off each output before the next step may use it: the clarifications
(questions.md with the numbered ACs), plan.md, steps.md and each step's committed code.
A sign-off is an "approve" event in events.jsonl, made with `approve` in the developer's own
terminal or, through /flow-approve, from Copilot Chat (recorded as "via"). A document that changes after approval, or step code lost in a rebase or squash,
needs approving again.

A feature record is one Azure DevOps Task. Its details and completion criteria are pasted into
inputs/task.md. /flow-steps splits the work into implementation steps (S001, S002, ...).

Commands
  init                              create the .flow-kit/ layout (committed .gitignore,
                                    .gitattributes and README.md; ignored .local/)
  design-config [--repo URL] [--subpath P] [--branch BRANCH]
                [--basic-design-doc PATH] [--basic-design-subpath P]
                [--local]
                                    show or set the design-docs repo (.flow-kit/config.json;
                                    --local: this machine's URL override in .local/)
  design-list [--match TEXT ...] [--all] [--offline]
                                    list or search design docs on the configured branch
  basic-design-list [--match TEXT ...] [--all] [--offline]
                                    list or search basic design docs on their configured branch
  start <ID> <slug> [--tdd PATH] [--reopen] [--offline]
                                    create .flow-kit/<ID>-<slug>/ and pin the task TDD and
                                    project-configured BDD at their latest configured branch commits
  design-sync [--repin] [--offline] [--interactive]
                                    fetch main, refresh the pinned docs' local copy and
                                    report drift; --repin moves the pin to the latest main
  design-fetch [--sha SHA --path PATH ...] [--offline]
                                    read-only copy of design docs at a commit, for reviewers
  basic-design-fetch [--sha SHA --path PATH ...] [--offline]
                                    read-only copy of basic design docs at a commit
  status                            show the active feature, progress, sign-offs and next step
  gate <plan|steps|implement|dt|review|pr>
                                    exit 1 with next_step if that step's prerequisites,
                                    including the developer's sign-offs, are not met
  approve <questions|plan|steps|S001|R-01> [--note N] [--base BRANCH]
          [--preview | --from-chat --expect TOKEN]
                                    the developer's sign-off on an output: in their own terminal
                                    (asks them to type the name), or from Copilot Chat through
                                    /flow-approve (--preview, then --from-chat with its token).
                                    A step or a fixed review finding approves the committed code
                                    no other sign-off covers
  revoke <questions|plan|steps|S001|R-01> --reason R
                                    withdraw a sign-off
  done <step ID>                    tick a step in steps.md (needs the earlier sign-offs)
  dt-generate <cases.json>          create or append to the active DT workbook
  dt-read                           read the active DT workbook without changing it
  dt-export                         rewrite the workbook's CSV copy after Excel edits
  fixed <finding ID> [--wontfix] [--notes N]
                                    mark a review finding Fixed (or Won't fix)
  complete [--pr N]                 mark the feature record complete when it is ready for PR
  list                              list the feature records in .flow-kit/
  scope [--base BRANCH]             changed files on this branch, for code review
  pr-review <PR number or name>     create .flow-kit/.local/pr-reviews/PR-<n>/ for a reviewer
  version                           this flow-kit version, the version install.py recorded in
                                    .flow-kit/kit.json, and installed files that differ from it

Standard library only. Python 3.8+.
"""

import argparse
import hashlib
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

# Keep tools/flow/ free of __pycache__ in the app repo.
sys.dont_write_bytecode = True
import design_docs  # noqa: E402
import dt_workbook  # noqa: E402

FLOW_DIR = ".flow-kit"
LOCAL_DIR = ".local"
ACTIVE_FILE = f"{LOCAL_DIR}/active"
TMP_DIR = f"{LOCAL_DIR}/tmp"
PR_REVIEWS_DIR = f"{LOCAL_DIR}/pr-reviews"
FEATURE_FILE = "feature.json"
EVENTS_FILE = "events.jsonl"
SCHEMA_VERSION = 1
# Written by install.py: the installed flow-kit version and a hash of each installed kit file.
KIT_FILE = "kit.json"
# Committed files at the top of .flow-kit/; config.json holds shared team settings when present.
SHARED_FILES = (".gitignore", ".gitattributes", "README.md", "config.json", KIT_FILE)

# Written byte-for-byte the same everywhere, so branches that create them merge cleanly.
LAYOUT = {
    ".gitignore": (
        "# flow-kit: feature records in .flow-kit/ are committed for audit.\n"
        "# Per-developer state stays out of git.\n"
        ".local/\n"
        "# Excel lock files and interrupted workbook writes\n"
        "~$*\n"
        "*.tmp\n"
        ".DS_Store\n"
    ),
    ".gitattributes": (
        "*.md     text eol=lf\n"
        "*.json   text eol=lf\n"
        "*.jsonl  text eol=lf merge=union\n"
        "*.csv    text eol=lf\n"
        "*.xlsx   binary\n"
    ),
    "README.md": (
        "# .flow-kit\n\n"
        "Workflow records written by flow-kit. Each `<ID>-<slug>/` folder is one feature's audit trail:\n"
        "task details and acceptance criteria, questions, plan, steps, DT workbook and its CSV copy, self-review,\n"
        "PR description and `events.jsonl`. They are committed with the feature's code. Do not delete or\n"
        "rewrite another feature's records.\n\n"
        "`events.jsonl` also holds the developer's sign-offs (`approve` events) on the clarifications, plan,\n"
        "steps and each step's code. Record them only with `python3 tools/flow/flow.py approve`.\n\n"
        "`kit.json` records the flow-kit version installed in this repo and a hash of each installed\n"
        "kit file. `install.py` writes it; commit it with the upgrade.\n\n"
        "`.local/` holds per-developer state (active feature, scratch files, reviewer working files,\n"
        "cached design documents) and is ignored by git.\n"
    ),
}
# Ticket key (PAY-142) or Azure Boards work item number (12345).
ID_RE = r"(?:[A-Za-z][A-Za-z0-9]*-\d+|\d+)"
SLUG_RE = r"[a-z0-9]+(?:-[a-z0-9]+)*"
BRANCH_RE = re.compile(rf"^(?:.*/)?(?P<id>{ID_RE})-(?P<slug>{SLUG_RE})$")
STEP_RE = re.compile(r"^(?P<indent>\s*[-*]\s+)\[(?P<mark>[ xX])\](?P<rest>\s+(?P<id>S\d{3,})\b.*)$")
REVIEW_EXCLUDE = (f"{FLOW_DIR}/", ".github/skills/", ".github/instructions/",
                  ".github/copilot-instructions", "tools/flow/")

# Azure DevOps rejects PR descriptions over 4000 characters; completing a PR
# with the description as the merge message effectively caps it near 3500.
PR_DESCRIPTION_LIMIT = 4000
PR_DESCRIPTION_TARGET = 3500

TASK_STUB = (
    "# Azure DevOps task\n\n"
    "<!-- Paste the assigned task below: its title, description, completion criteria and the\n"
    "     relevant acceptance criteria of its parent story.\n"
    "     /flow-start numbers the criteria AC-1, AC-2, ... That is the only edit the AI makes here. -->\n"
)

FILES = {
    "feature": FEATURE_FILE,
    "task": "inputs/task.md",
    "questions": "questions.md",
    "plan": "plan.md",
    "steps": "steps.md",
    "dt": "dt-testcases.xlsx",
    "dt_csv": "dt-testcases.csv",
    "review": "review.md",
    "pr_description": "pr-description.md",
    "pr_context": "pr-context.md",
}


# ---------------------------------------------------------------- version

def read_kit_version():
    """This tooling's flow-kit version: tools/flow/VERSION, written by install.py, or VERSION
    at the root of a flow-kit checkout."""
    here = Path(__file__).resolve().parent
    candidates = [here / "VERSION"]
    if len(here.parents) > 2 and here == here.parents[2] / "kit" / "tools" / "flow":
        candidates.append(here.parents[2] / "VERSION")
    for path in candidates:
        if path.is_file():
            return path.read_text(encoding="utf-8").strip() or None
    return None


KIT_VERSION = read_kit_version()


def kit_file_hash(path):
    """sha256 of an installed kit file; text line endings are normalized so a git
    checkout with CRLF does not count as a change."""
    data = path.read_bytes()
    if path.suffix != ".xlsx":
        data = data.replace(b"\r\n", b"\n")
    return hashlib.sha256(data).hexdigest()


def kit_state(root):
    """The flow-kit version of these tools against what install.py recorded in .flow-kit/kit.json.
    `note` explains a partial upgrade, or installed files that were changed or removed."""
    state = {"version": KIT_VERSION, "installed": None, "platform": None, "modified": [], "missing": [],
             "note": None}
    try:
        data = json.loads(read(root / FLOW_DIR / KIT_FILE) or "null")
    except json.JSONDecodeError:
        data = None
    if not isinstance(data, dict):
        state["note"] = (f"{FLOW_DIR}/{KIT_FILE} is missing or unreadable, so the installed flow-kit version is "
                         "unknown. Re-run install.py from the flow-kit checkout and commit the result.")
        return state
    state["installed"], state["platform"] = data.get("version"), data.get("platform")
    for path, digest in sorted((data.get("files") or {}).items()):
        target = root / path
        if not target.is_file():
            state["missing"].append(path)
        elif kit_file_hash(target) != digest:
            state["modified"].append(path)
    if state["installed"] != KIT_VERSION:
        state["note"] = (f"tools/flow is flow-kit {KIT_VERSION or 'unknown'}, but {FLOW_DIR}/{KIT_FILE} records "
                         f"{state['installed']}: an install or upgrade is incomplete. Re-run install.py from the "
                         "flow-kit checkout you want and commit everything it changes.")
    elif state["missing"] or state["modified"]:
        changed = state["missing"] + state["modified"]
        state["note"] = (f"{len(changed)} flow-kit file(s) differ from the {KIT_VERSION} install ("
                         + ", ".join(changed[:3]) + (", ..." if len(changed) > 3 else "")
                         + "). Make lasting changes in the flow-kit source and re-run install.py; "
                           "re-running it also restores these files.")
    return state


# ---------------------------------------------------------------- helpers

def emit(obj, code=0):
    print(json.dumps(obj, indent=2, ensure_ascii=False))
    sys.exit(code)


def fail(message, **extra):
    emit({"ok": False, "error": message, **extra}, 1)


def git(*args):
    """Run git; return stdout (stripped) or None if git fails or is missing."""
    try:
        result = subprocess.run(["git", *args], capture_output=True, text=True)
    except FileNotFoundError:
        return None
    if result.returncode != 0:
        return None
    return result.stdout.strip()


def repo_root():
    out = git("rev-parse", "--show-toplevel")
    return Path(out) if out else Path.cwd()


def current_branch():
    return git("rev-parse", "--abbrev-ref", "HEAD")


def rel(path, root):
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return path.as_posix()


def read(path):
    return path.read_text(encoding="utf-8") if path.is_file() else ""


def read_exact(path):
    """Read text without translating line endings."""
    with open(path, encoding="utf-8", newline="") as f:
        return f.read()


def write(path, text):
    path.write_text(text, encoding="utf-8")


def write_exact(path, text):
    """Write text with "\\n" line endings on every platform."""
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)


def now_utc():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def has_content(path):
    """True if the file has text beyond headings and HTML comments."""
    text = re.sub(r"<!--.*?-->", "", read(path), flags=re.S)
    lines = [ln for ln in text.splitlines() if ln.strip() and not ln.lstrip().startswith("#")]
    return bool(lines)


def feature_folders(root):
    flow = root / FLOW_DIR
    if not flow.is_dir():
        return []
    return sorted(p for p in flow.iterdir()
                  if p.is_dir() and re.fullmatch(rf"{ID_RE}-{SLUG_RE}", p.name))


def find_feature(root, use_pointer=True):
    """Find the active feature: by branch name, then by the branch recorded in
    feature.json, then (developer only) by the last /flow-start on this machine."""
    flow = root / FLOW_DIR
    branch = current_branch()
    if branch and branch != "HEAD":
        match = BRANCH_RE.match(branch)
        if match:
            folder = flow / f"{match['id']}-{match['slug']}"
            if folder.is_dir():
                return folder, "branch"
        for folder in feature_folders(root):
            if load_feature(folder).get("branch") == branch:
                return folder, "feature.json branch"
    active = flow / ACTIVE_FILE
    if use_pointer and active.is_file():
        name = active.read_text(encoding="utf-8").strip()
        folder = flow / name
        if name and folder.is_dir():
            return folder, "last /flow-start"
    return None, None


def require_feature(root):
    folder, _ = find_feature(root)
    if not folder:
        fail("No active feature. Run /flow-start <ID> <slug> first.", branch=current_branch())
    return folder


def load_feature(folder):
    try:
        data = json.loads(read(folder / FEATURE_FILE) or "{}")
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


def save_feature(folder, feature):
    write_exact(folder / FEATURE_FILE, json.dumps(feature, indent=2, ensure_ascii=False) + "\n")


def append_event(folder, event, **data):
    """Append one line to the feature's events.jsonl. Never rewrites earlier lines."""
    head = git("rev-parse", "--short", "HEAD")
    record = {"ts": now_utc(), "event": event, **data, "branch": current_branch(),
              "head": head, "user": git("config", "user.name"), "kit": KIT_VERSION}
    with open(folder / EVENTS_FILE, "a", encoding="utf-8", newline="") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


# ------------------------------------------------------------ design docs

def design_config(root):
    """(design-docs config, DesignError or None)."""
    try:
        return design_docs.load_config(root / FLOW_DIR), None
    except design_docs.DesignError as exc:
        return {
            "repo": "", "subpath": "", "branch": design_docs.DEFAULT_BRANCH, "local_repo": "",
            "basic_design_docs": {"subpath": "", "branch": design_docs.DEFAULT_BRANCH, "path": ""},
        }, exc


def design_fail(exc, **extra):
    emit({"ok": False, **exc.as_dict(), **extra}, 1)


def feature_tdd(feature):
    tdd = feature.get("tdd")
    return tdd if isinstance(tdd, dict) else {}


def feature_basic_design_docs(feature):
    docs = feature.get("basic_design_docs")
    return docs if isinstance(docs, dict) else {}


def tdd_event(tdd):
    return {key: tdd.get(key) for key in ("repo", "branch", "paths", "sha", "sections")}


def basic_design_docs_event(docs):
    return {key: docs.get(key) for key in ("repo", "branch", "paths", "sha", "sections")}


def describe_change(change):
    text = f"{change['path']} {change['status']}"
    return text + (f" to {change['renamed_to']}" if change.get("renamed_to") else "")


def drift_note(state):
    """One line for the developer about the pinned design doc(s), or None when current."""
    short, branch = state["short_sha"], state["branch"]
    if not state["sha"]:
        return None
    if state["error"]:
        return f"Could not check the design docs: {state['error']}"
    if state["on_main"] is False:
        return (f"The pinned design commit {short} is no longer in the history of {branch} (it was rewritten). "
                "Re-pin: python3 tools/flow/flow.py design-sync --repin.")
    if state["outdated"]:
        changed = "; ".join(describe_change(c) for c in state["changed_since_pin"])
        return (f"Design doc outdated: {changed} on {branch} since the pinned commit {short} "
                f"({branch} now {state['latest_main'][:12]}, checked {state['checked_at']}). Review the change. "
                "To build against it, run python3 tools/flow/flow.py design-sync --repin and re-check plan.md; "
                "otherwise keep the pin and record the difference in the PR description.")
    if state["outdated"] is None:
        return "Design-doc drift not checked on this machine yet: run python3 tools/flow/flow.py design-sync."
    return None


def design_document_state(root, feature, entry_key="tdd", snapshot=True):
    """Return one design-document pin's status and materialize cached read-only copies."""
    config, error = design_config(root)
    docs = feature_tdd(feature) if entry_key == "tdd" else feature_basic_design_docs(feature)
    doc_config = config if entry_key == "tdd" else config["basic_design_docs"]
    repo = docs.get("repo") or config["repo"] or None
    sha = docs.get("sha") or None
    paths = [p for p in docs.get("paths") or [] if isinstance(p, str)]
    state = {
        "configured": bool(config["repo"] and (entry_key == "tdd" or doc_config.get("path"))),
        "config_error": error.message if error else None,
        "repo": repo,
        "repo_name": design_docs.repo_name(repo) if repo else None,
        "repo_matches_config": not docs.get("repo") or not config["repo"]
        or design_docs.same_repo(docs["repo"], config["repo"]),
        "web": design_docs.web_base(repo) if repo else None,
        "branch": docs.get("branch") or doc_config["branch"],
        "paths": paths,
        "sections": docs.get("sections") or "",
        "sha": sha,
        "short_sha": sha[:12] if sha else None,
        "pinned_at": docs.get("pinned_at"),
        "links": [design_docs.web_link(repo, sha, p) for p in paths] if sha and design_docs.web_base(repo) else [],
        "local_paths": [],
        "local_paths_abs": [],
        "assets": [],
        "snapshot_ready": False,
        "missing": [],
        "latest_main": None,
        "checked_at": None,
        "main_moved": None,
        "on_main": None,
        "outdated": None,
        "changed_since_pin": [],
        "error": None,
        "note": None,
    }
    if repo and sha and not error:
        try:
            cache = design_docs.Cache(root / FLOW_DIR, repo, state["branch"])
            state["checked_at"] = cache.meta().get("last_fetch")
            latest = state["latest_main"] = cache.main()
            if cache.has_commit(sha):
                state["missing"] = [p for p in paths if not cache.is_blob(sha, p)]
                present = [p for p in paths if p not in state["missing"]]
                if snapshot and present:
                    docs, assets = cache.snapshot(sha, present)
                    state["local_paths"] = [rel(docs[p], root) for p in present]
                    state["local_paths_abs"] = [str(docs[p]) for p in present]
                    state["assets"] = [rel(p, root) for p in assets.values()]
                    state["snapshot_ready"] = not state["missing"]
                if latest:
                    state["main_moved"] = latest != sha
                    state["on_main"] = cache.is_ancestor(sha, latest)
                    state["changed_since_pin"] = cache.changes(sha, latest, paths)
                    state["outdated"] = bool(state["changed_since_pin"])
        except design_docs.DesignError as exc:
            state["error"] = exc.message
    state["note"] = drift_note(state)
    return state


def tdd_state(root, feature, snapshot=True):
    return design_document_state(root, feature, "tdd", snapshot)


def basic_design_docs_state(root, feature, snapshot=True):
    return design_document_state(root, feature, "basic_design_docs", snapshot)


def sync_main(root, repo, config, offline=False, interactive=False):
    """Fetch the design repo's configured branch into the cache. On a network or sign-in failure,
    fall back to that branch as last fetched. Return (cache, warning or None); fail if uncached."""
    try:
        design_docs.check_url(repo)
    except design_docs.DesignError as exc:
        design_fail(exc)
    branch = config["branch"]
    cache = design_docs.Cache(root / FLOW_DIR, repo, branch)
    if offline:
        if not cache.main():
            fail("No cached copy of the design repo yet; run without --offline once.", error_kind="offline")
        return cache, f"Offline: using {branch} as last fetched at {cache.meta().get('last_fetch')}."
    try:
        cache.fetch(design_docs.fetch_url(repo, config), interactive=interactive)
        return cache, None
    except design_docs.DesignError as exc:
        if interactive or not cache.main():
            design_fail(exc)
        return cache, (f"{exc.message} Using {branch} as last fetched at "
                       f"{cache.meta().get('last_fetch')}. {exc.next_step or ''}").strip()


def last_design_main(folder):
    """The design repo's main commit last recorded in events.jsonl, if any."""
    for line in reversed(read(folder / EVENTS_FILE).splitlines()):
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(event, dict) and event.get("design_main"):
            return event["design_main"]
    return None


def last_basic_design_main(folder):
    """The BDD branch commit last recorded in events.jsonl, if any."""
    for line in reversed(read(folder / EVENTS_FILE).splitlines()):
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if event.get("event") == "basic-design-sync":
            return event.get("basic_design_main")
    return None


def ensure_layout(root, refresh=False):
    """Create .flow-kit/ with its committed .gitignore, .gitattributes and README.md,
    and the ignored .local/ folder. refresh=True rewrites layout files that differ."""
    flow = root / FLOW_DIR
    (flow / TMP_DIR).mkdir(parents=True, exist_ok=True)
    changed = []
    for name, body in LAYOUT.items():
        path = flow / name
        if not path.exists() or (refresh and read_exact(path) != body):
            write_exact(path, body)
            changed.append(rel(path, root))
    return changed


def tracking_state(root):
    """Whether git would track feature records and ignore .flow-kit/.local/."""
    if git("-C", str(root), "rev-parse", "--is-inside-work-tree") != "true":
        return {"git": False, "records_tracked": False, "local_ignored": False, "ignored_by": None}
    probe = f"{FLOW_DIR}/PROBE-1-probe/{FEATURE_FILE}"
    ignored = git("-C", str(root), "check-ignore", "-q", "--no-index", probe) is not None
    source = git("-C", str(root), "check-ignore", "-v", "--no-index", probe) if ignored else None
    local = git("-C", str(root), "check-ignore", "-q", "--no-index", f"{FLOW_DIR}/{ACTIVE_FILE}")
    return {"git": True, "records_tracked": not ignored, "local_ignored": local is not None,
            "ignored_by": source.split("\t")[0] if source else None}


def tracking_warnings(state):
    warnings = []
    if not state["git"]:
        return ["Not a git repository: the feature records cannot be committed."]
    if not state["records_tracked"]:
        warnings.append(f"Git ignores {FLOW_DIR}/ ({state['ignored_by']}). Remove that rule so the feature "
                        "records can be committed.")
    if not state["local_ignored"]:
        warnings.append(f"{FLOW_DIR}/{LOCAL_DIR}/ is not ignored. Run python3 tools/flow/flow.py init.")
    return warnings


def uncommitted(root, folder):
    """Files under folder that differ from HEAD, including untracked ones."""
    try:
        result = subprocess.run(["git", "-C", str(root), "status", "--porcelain", "-z", "--untracked-files=all",
                                 "--", rel(folder, root)], capture_output=True, text=True, encoding="utf-8")
    except FileNotFoundError:
        return []
    if result.returncode != 0:
        return []
    entries, paths = result.stdout.split("\0"), []
    i = 0
    while i < len(entries):
        entry = entries[i]
        i += 1
        if len(entry) < 4:
            continue
        paths.append(entry[3:])
        if entry[0] in "RC":
            i += 1  # skip the rename/copy source path
    return paths


# ------------------------------------------------------------ markdown tables

def split_row(line):
    cells = line.strip().strip("|").split("|")
    return [c.strip() for c in cells]


def join_row(cells):
    return "| " + " | ".join(cells) + " |"


def find_table(lines, required_headers, id_prefix):
    """Return (header index map, list of (line number, cells)) for the first table
    whose header row contains all required headers (case-insensitive)."""
    for i, line in enumerate(lines):
        if not line.lstrip().startswith("|"):
            continue
        headers = [h.lower() for h in split_row(line)]
        if all(h in headers for h in required_headers):
            index = {h: n for n, h in enumerate(headers)}
            rows = []
            for j in range(i + 1, len(lines)):
                row_line = lines[j]
                if not row_line.lstrip().startswith("|"):
                    break
                cells = split_row(row_line)
                if cells and cells[0].upper().startswith(id_prefix):
                    rows.append((j, cells))
            return index, rows
    return None, []


def clean_cell(text):
    return (text or "").replace("|", "/").replace("\n", " ").strip()


# ----------------------------------------------------------------- parsers

def parse_steps(path):
    steps = []
    for line in read(path).splitlines():
        match = STEP_RE.match(line)
        if match:
            steps.append({"id": match["id"], "done": match["mark"] in "xX"})
    open_ids = [s["id"] for s in steps if not s["done"]]
    return {
        "total": len(steps),
        "done": len(steps) - len(open_ids),
        "open": open_ids,
        "done_ids": [s["id"] for s in steps if s["done"]],
        "next_step_id": open_ids[0] if open_ids else None,
    }


def parse_dt(path):
    results = [(c["ID"], c["Result"] or "Not Run") for c in dt_workbook.read_cases(path)] if path.exists() else []
    for key, result in results:
        if result not in ("Pass", "Fail", "Blocked", "Not Run"):
            raise ValueError(f"{key}: invalid Excel Result {result!r}")
    counts = {"total": 0, "pass": 0, "fail": 0, "blocked": 0, "not_run": 0}
    failing = []
    for case_id, result in results:
        counts["total"] += 1
        key = {"Pass": "pass", "Fail": "fail", "Blocked": "blocked"}.get(result, "not_run")
        counts[key] += 1
        if result in ("Fail", "Blocked"):
            failing.append(case_id)
    return {**counts, "failing": failing}


CLOSED_STATUSES = {"fixed", "resolved", "won't fix", "wont fix", "wontfix"}


def parse_review(path):
    lines = read(path).splitlines()
    index, rows = find_table(lines, ["id", "severity", "status"], "R-")
    summary = {"total": 0, "open": {"blocker": 0, "major": 0, "minor": 0, "nit": 0}, "open_blocking": [],
               "fixed": []}
    if index is None:
        return summary
    for _, cells in rows:
        summary["total"] += 1
        status = cells[index["status"]].lower() if index["status"] < len(cells) else "open"
        if status in ("fixed", "resolved"):
            summary["fixed"].append(cells[0].upper())
        if status in CLOSED_STATUSES:
            continue
        severity = cells[index["severity"]].lower() if index["severity"] < len(cells) else ""
        if severity in summary["open"]:
            summary["open"][severity] += 1
        if severity in ("blocker", "major"):
            summary["open_blocking"].append(cells[0])
    return summary


def pr_description_state(path):
    if not path.is_file():
        return {"exists": False, "limit": PR_DESCRIPTION_LIMIT, "target": PR_DESCRIPTION_TARGET}
    chars = len(read(path).strip())
    return {"exists": True, "chars": chars, "limit": PR_DESCRIPTION_LIMIT,
            "target": PR_DESCRIPTION_TARGET, "fits": chars <= PR_DESCRIPTION_TARGET}


# --------------------------------------------------------------- sign-offs

# Documents the developer approves, and the record files each one covers.
ARTIFACTS = {"questions": ("questions", "task"), "plan": ("plan",), "steps": ("steps",)}
# Code sign-offs: a step (S001) or a review fix (R-01).
CODE_ID_RE = re.compile(r"^(?:S\d{3,}|R-\d+)$")
# Pathspecs that limit a step's code to the app's code, as `scope` does.
CODE_PATHSPEC = ("--", ".", *(f":(exclude){p.rstrip('/')}" if p.endswith("/") else f":(exclude){p}*"
                              for p in REVIEW_EXCLUDE))


def approve_command(name):
    return f"python3 tools/flow/flow.py approve {name}"


def approve_hint(name):
    """Both ways the developer can sign off."""
    return f"/flow-approve {name} (or {approve_command(name)} in your terminal)"


def normalized(path, artifact):
    """The text that a sign-off covers: LF line endings, no trailing spaces, and for steps.md
    every checkbox unticked, so `done` does not invalidate the approved step list."""
    lines = [line.rstrip() for line in read(path).replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    if artifact == "steps":
        lines = [f"{m['indent']}[ ]{m['rest']}" if m else line
                 for line, m in ((line, STEP_RE.match(line)) for line in lines)]
    return "\n".join(lines).strip("\n") + "\n"


def artifact_hash(folder, artifact):
    """sha256 of the artifact's normalized files, or None if one is missing."""
    digest = hashlib.sha256()
    for key in ARTIFACTS[artifact]:
        path = folder / FILES[key]
        if not path.is_file():
            return None
        digest.update(f"{FILES[key]}\n".encode("utf-8"))
        digest.update(normalized(path, artifact).encode("utf-8"))
    return digest.hexdigest()


def read_events(folder):
    """events.jsonl in time order. Union merges can interleave lines, so sort by timestamp."""
    events = []
    for n, line in enumerate(read(folder / EVENTS_FILE).splitlines()):
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(event, dict):
            events.append((str(event.get("ts") or ""), n, event))
    return [event for _, _, event in sorted(events, key=lambda e: (e[0], e[1]))]


def code_key(event):
    return event.get("step") or event.get("finding")


def sign_offs(folder):
    """The current approval per artifact ("questions", "plan", "steps", "S001", "R-01", ...):
    the latest approve event, unless a later revoke withdrew it."""
    latest = {}
    for event in read_events(folder):
        if event.get("event") in ("approve", "revoke") and event.get("artifact"):
            key = code_key(event) if event["artifact"] == "code" else event["artifact"]
            if key:
                latest[key] = event
    return {key: event for key, event in latest.items() if event["event"] == "approve"}


def git_raw(root, *args, stdin=None):
    """Run git in root; return stdout unstripped, or None on failure."""
    try:
        result = subprocess.run(["git", "-C", str(root), *args], input=stdin, capture_output=True,
                                text=True, encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return None
    return result.stdout if result.returncode == 0 else None


def git_bytes(root, *args, stdin=None):
    """Run git in root on bytes, so patches of any encoding pass through unchanged."""
    try:
        result = subprocess.run(["git", "-C", str(root), *args], input=stdin, capture_output=True)
    except FileNotFoundError:
        return None
    return result.stdout if result.returncode == 0 else None


def is_ancestor(root, commit, of="HEAD"):
    return bool(commit) and git_raw(root, "merge-base", "--is-ancestor", commit, of) is not None


def code_base(root, requested=None):
    """(base ref, merge base with HEAD); (None, None) if no base branch is found."""
    base = resolve_base(requested)
    merge_base = git("-C", str(root), "merge-base", "HEAD", base) if base else None
    return (base, merge_base) if merge_base else (None, None)


def code_patch_id(root, sha):
    """Stable patch-id of the commit's app-code changes; None if it changes no app code.
    It survives a clean rebase, so a sign-off can follow its commits."""
    patch = git_bytes(root, "diff-tree", "-p", "--root", "--no-commit-id", sha, *CODE_PATHSPEC)
    if not patch or not patch.strip():
        return None
    out = git_bytes(root, "patch-id", "--stable", stdin=patch)
    return out.split()[0].decode("ascii") if out and out.strip() else None


def branch_commits(root, merge_base):
    """Non-merge commits on the branch since the merge base, oldest first, with their code patch-ids.
    Commits merged in from the base branch are not included."""
    out = git_raw(root, "rev-list", "--no-merges", "--reverse", "HEAD", f"^{merge_base}") if merge_base else None
    return [{"sha": sha, "patch_id": code_patch_id(root, sha)} for sha in (out or "").split()]


def commit_files(root, sha):
    out = git_raw(root, "diff-tree", "--no-commit-id", "--name-only", "-r", "--root", sha, *CODE_PATHSPEC)
    return [path for path in (out or "").split("\n") if path]


def approved_patch_ids(approvals, skip=None):
    return {c["patch_id"] for key, event in approvals.items() if CODE_ID_RE.match(key) and key != skip
            for c in event.get("commits") or [] if c.get("patch_id")}


def code_reviews(root, items, approvals, on_branch):
    """Sign-off state of the code of each ticked step and each approved review fix."""
    reviews = {}
    for item in items:
        event = approvals.get(item)
        if not event:
            reviews[item] = {"state": "pending"}
            continue
        entry = {"state": "approved", "by": event.get("user"), "at": event.get("ts"),
                 "via": event.get("via") or "terminal", "note": event.get("note") or "",
                 "from": event.get("from"), "to": event.get("to"), "files": event.get("files") or []}
        if is_ancestor(root, event.get("to")):
            entry["matched_by"] = "ancestor"
        else:
            # Rebased or squashed: the approval holds only if every approved change is still on the branch.
            wanted = {c["patch_id"] for c in event.get("commits") or [] if c.get("patch_id")}
            entry["state"] = "approved" if wanted <= on_branch else "stale"
            entry["matched_by"] = "patch-id" if entry["state"] == "approved" else None
        reviews[item] = entry
    return reviews


def commits_owner(reviews, steps, review):
    """What to approve for code committed after the last sign-off: a fixed review finding
    not yet approved, else the last step done."""
    for finding in review["fixed"]:
        if finding not in reviews:
            return finding
    return steps["done_ids"][-1] if steps["done_ids"] else None


def review_state(root, folder, steps, review):
    """(reviews, review_pending) for status: the sign-off state of each document, each step's
    code and each review fix's code, and any code commit no sign-off covers."""
    approvals = sign_offs(folder)
    reviews = {}
    for name, keys in ARTIFACTS.items():
        current, event = artifact_hash(folder, name), approvals.get(name)
        if current is None:
            entry = {"state": "missing"}
        elif not event:
            entry = {"state": "pending"}
        else:
            entry = {"state": "approved" if event.get("sha256") == current else "stale",
                     "by": event.get("user"), "at": event.get("ts"), "via": event.get("via") or "terminal",
                     "note": event.get("note") or ""}
        reviews[name] = {**entry, "files": [FILES[k] for k in keys]}
    base_ref = next((e["base"] for e in approvals.values() if e.get("base")), None)
    _, merge_base = code_base(root, base_ref)
    commits = branch_commits(root, merge_base)
    on_branch = {c["patch_id"] for c in commits if c["patch_id"]}
    items = steps["done_ids"] + [key for key in approvals if key.startswith("R-")]
    reviews["code"] = code_reviews(root, items, approvals, on_branch)
    known = approved_patch_ids(approvals)
    reviews["unapproved_commits"] = [c["sha"][:12] for c in commits if c["patch_id"] and c["patch_id"] not in known]
    pending = ([name for name in ARTIFACTS if reviews[name]["state"] in ("pending", "stale")]
               + [item for item, r in reviews["code"].items() if r["state"] != "approved"])
    if reviews["unapproved_commits"] and not any(r["state"] != "approved" for r in reviews["code"].values()):
        owner = commits_owner(reviews["code"], steps, review)
        if owner and owner not in pending:
            pending.append(owner)
    return reviews, pending


def review_gate(state, name):
    review = state["reviews"][name]
    if review["state"] == "approved":
        return None
    if name == "questions":
        if review["state"] == "missing":
            return "Write questions.md (/flow-start step 7), or \"No open questions.\" if there are none."
        what, changed = ("the answers in questions.md and the AC numbering in inputs/task.md",
                         "questions.md or inputs/task.md")
    else:
        what = changed = f"{name}.md"
    if review["state"] == "stale":
        return (f"{changed} changed after you approved it. Review it again, then run "
                f"{approve_hint(name)}.")
    return f"Review {what}, then run {approve_hint(name)}."


def code_gate(state):
    for item, review in state["reviews"]["code"].items():
        if review["state"] == "stale":
            return (f"The code for {item} changed after you approved it (rebase or squash). Review it again, "
                    f"then run {approve_hint(item)}.")
        if review["state"] != "approved":
            return (f"Review the code for {item}, commit it, then run {approve_hint(item)} "
                    "before the next step.")
    return None


def commits_gate(state):
    """Code committed after the last sign-off, e.g. a review fix, must be approved too."""
    unapproved = state["reviews"]["unapproved_commits"]
    if not unapproved:
        return None
    shas = ", ".join(unapproved[:5]) + (f" and {len(unapproved) - 5} more" if len(unapproved) > 5 else "")
    owner = commits_owner(state["reviews"]["code"], state["steps"], state["review"])
    if not owner:
        return (f"Code commits {shas} are not covered by a sign-off. Finish the step they belong to with "
                "/flow-implement, then approve it.")
    return (f"Code committed after your last sign-off is not approved ({shas}). Review it, then run "
            f"{approve_hint(owner)}.")


# ---------------------------------------------------------------- commands

def pin_design_docs(root, config, requested, offline, entry_key="tdd"):
    """Pin document paths at the latest configured branch. Return (record, warnings)."""
    doc_config = config if entry_key == "tdd" else config["basic_design_docs"]
    sync_config = {**config, "branch": doc_config["branch"]}
    try:
        design_docs.check_url(config["repo"])
    except design_docs.DesignError as exc:
        design_fail(exc)
    cache, warning = sync_main(root, config["repo"], sync_config, offline=offline)
    latest = cache.main()
    missing = [p for p in requested if not cache.is_blob(latest, p)]
    if missing:
        fail(f"Not found on {doc_config['branch']} of the design-docs repo: {', '.join(missing)}.",
             error_kind="path_not_found", repo=config["repo"], missing=missing,
             next_step="Paths are relative to the root of the design-docs repo. Search with "
                       "python3 tools/flow/flow.py design-list --match <text>. A new doc must be merged "
                       f"to {doc_config['branch']} first.")
    pinned = {"repo": config["repo"], "branch": doc_config["branch"], "paths": requested,
              "sha": latest, "pinned_at": now_utc()}
    return pinned, [warning] if warning else []


def cmd_start(args):
    root = repo_root()
    feature_id, slug = args.id.strip(), args.slug.strip().lower()
    if not re.fullmatch(ID_RE, feature_id):
        fail(f"ID '{feature_id}' should be a ticket key like PAY-142 or a work item number like 12345.")
    if not re.fullmatch(SLUG_RE, slug):
        fail(f"Slug '{slug}' should be lowercase words joined by hyphens, e.g. refund-api.")
    config, error = design_config(root)
    if error:
        design_fail(error)
    try:
        requested = list(dict.fromkeys(design_docs.check_doc_path(raw) for raw in args.tdd or []))
    except design_docs.DesignError as exc:
        design_fail(exc)

    folder = root / FLOW_DIR / f"{feature_id}-{slug}"
    feature = load_feature(folder)
    reopened = False
    if feature.get("status") == "completed":
        if not args.reopen:
            fail(f"{rel(folder, root)} is a completed feature record. Use a new slug for follow-up work "
                 "(e.g. <slug>-followup), or add --reopen to continue this one.")
        reopened = True

    basic_config = config["basic_design_docs"]
    if not basic_config["path"]:
        if not config["repo"]:
            fail("A Basic Design Document is required; configure the design-docs repo and project BDD path.",
                 error_kind="not_configured",
                 next_step="Run design-config --repo <Azure Repos URL> --basic-design-doc <path>.")
        fail("A project Basic Design Document path must be configured before starting a feature.",
             error_kind="missing_basic_design_doc",
             next_step="Set the project BDD path with python3 tools/flow/flow.py design-config "
                       "--basic-design-doc <path>.")

    layout = ensure_layout(root)
    old = feature_tdd(feature)
    tdd = dict(old) if old.get("sha") else {"paths": []}
    warnings, pinned = [], False
    if requested and not (old.get("sha") and old.get("paths") == requested
                          and design_docs.same_repo(old.get("repo"), config["repo"])
                          and old.get("branch", design_docs.DEFAULT_BRANCH) == config["branch"]):
        fields, warnings = pin_design_docs(root, config, requested, args.offline)
        tdd = {**fields, "sections": old.get("sections") or ""}
        pinned = True
    tdd["sections"] = args.tdd_sections.strip() if args.tdd_sections is not None else (old.get("sections") or "")

    old_basic = feature_basic_design_docs(feature)
    basic_docs = dict(old_basic) if old_basic.get("sha") else {"paths": []}
    basic_pinned = False
    basic_requested = [basic_config["path"]]
    if not (
        old_basic.get("sha") and old_basic.get("paths") == basic_requested
        and design_docs.same_repo(old_basic.get("repo"), config["repo"])
        and old_basic.get("branch", design_docs.DEFAULT_BRANCH) == basic_config["branch"]
    ):
        fields, basic_warnings = pin_design_docs(root, config, basic_requested, args.offline, "basic_design_docs")
        warnings.extend(basic_warnings)
        basic_docs = {**fields, "sections": old_basic.get("sections") or ""}
        basic_pinned = True
    basic_docs["sections"] = (args.basic_design_sections.strip()
                              if args.basic_design_sections is not None else (old_basic.get("sections") or ""))

    (folder / "inputs").mkdir(parents=True, exist_ok=True)
    created = []
    task = folder / FILES["task"]
    if not task.exists():
        write(task, TASK_STUB)
        created.append(rel(task, root))

    branch = current_branch()
    new = not (folder / FEATURE_FILE).exists()
    feature.update({"schema_version": SCHEMA_VERSION, "id": feature_id, "slug": slug})
    kit = feature.get("flow_kit") if isinstance(feature.get("flow_kit"), dict) else {}
    feature["flow_kit"] = {**kit, "created_with": kit.get("created_with") or KIT_VERSION}
    feature.setdefault("status", "active")
    feature.setdefault("created_at", now_utc())
    if reopened:
        feature["status"] = "active"
    if branch and branch != "HEAD":
        feature["branch"] = branch
    feature["tdd"] = tdd
    feature["basic_design_docs"] = basic_docs
    save_feature(folder, feature)
    event = {"tdd": tdd_event(tdd)}
    if basic_docs.get("sha"):
        event["basic_design_docs"] = basic_design_docs_event(basic_docs)
    if pinned:
        event["design_main"] = tdd["sha"]
        if old.get("sha") and old["sha"] != tdd["sha"]:
            event["previous_sha"] = old["sha"]
    if basic_pinned:
        event["basic_design_branch"] = basic_docs["branch"]
    append_event(folder, "reopen" if reopened else "start" if new else "restart", **event)

    write(root / FLOW_DIR / ACTIVE_FILE, folder.name + "\n")
    tracking = tracking_state(root)

    warnings += tracking_warnings(tracking)
    expected = f"feature/{feature_id}-{slug}"
    match = BRANCH_RE.match(branch or "")
    if branch and (not match or match["id"] != feature_id or match["slug"] != slug):
        warnings.append(f"Current branch is '{branch}'. Expected '{expected}'.")
    others = [p.name for p in feature_folders(root)
              if p != folder and p.name.startswith(f"{feature_id}-")]
    if others:
        warnings.append(f"Other feature records exist for {feature_id}: {', '.join(others)}.")
    state = tdd_state(root, feature)
    basic_state = basic_design_docs_state(root, feature)
    if not state["configured"]:
        warnings.append("The design-docs repo and project BDD are not configured: "
                        "python3 tools/flow/flow.py design-config --repo <Azure Repos URL> "
                        "--basic-design-doc <path>.")
    if not state["paths"]:
        warnings.append("No TDD recorded. Re-run with --tdd <path in the design-docs repo>; "
                        "search with python3 tools/flow/flow.py design-list --match <text>.")
    if not basic_state["paths"]:
        warnings.append("No project Basic Design Document recorded. Configure it with "
                        "python3 tools/flow/flow.py design-config --basic-design-doc <path>.")
    if state["note"]:
        warnings.append(state["note"])
    if basic_state["note"]:
        warnings.append(basic_state["note"])

    emit({
        "ok": True,
        "feature_id": feature_id,
        "feature_dir": rel(folder, root),
        "feature_dir_abs": str(folder),
        "created": created + layout,
        "reopened": reopened,
        "pinned": pinned,
        "tdd": state,
        "basic_design_pinned": basic_pinned,
        "basic_design_docs": basic_state,
        "inputs": {"task": rel(task, root)},
        "expected_branch": expected,
        "tracking": tracking,
        "warnings": warnings,
        "commit_hint": f"Commit {rel(folder, root)}/ with your changes on this branch; it is the feature's audit record.",
        "next_step": "Paste the task details into inputs/task.md, then number the ACs.",
    })


def setup_gate(state):
    tdd = state["tdd"]
    if tdd["config_error"]:
        return f"Fix {FLOW_DIR}/config.json: {tdd['config_error']}"
    if not tdd["repo"]:
        return ("Configure the design-docs repo and project BDD: python3 tools/flow/flow.py "
                "design-config --repo <Azure Repos URL> --basic-design-doc <path>.")
    if not tdd["paths"] or not tdd["sha"]:
        return ("Record the TDD: run /flow-start with the path of the design doc in the design-docs repo "
                "(search with python3 tools/flow/flow.py design-list --match <text>).")
    if tdd["missing"]:
        return (f"Not in the design-docs repo at the pinned commit {tdd['short_sha']}: " + ", ".join(tdd["missing"])
                + ". Re-run /flow-start with the correct path.")
    basic = state["basic_design_docs"]
    if not basic["configured"]:
        return ("Configure the project Basic Design Document: python3 tools/flow/flow.py "
                "design-config --basic-design-doc <path>.")
    if not basic["paths"] or not basic["sha"]:
        return "Run /flow-start to pin the project-configured Basic Design Document."
    if basic["missing"]:
        return (f"Not in the design-docs repo at the pinned BDD commit {basic['short_sha']}: "
                + ", ".join(basic["missing"]) + ". Re-run /flow-start with the correct BDD path.")
    if not state["task_filled"]:
        return "Fill inputs/task.md (/flow-start)."
    return None


def plan_gate(state):
    return review_gate(state, "plan") if state["has_plan"] else "Run /flow-plan."


def steps_gate(state):
    if not state["has_steps"] or state["steps"]["total"] == 0:
        return "Run /flow-steps."
    return review_gate(state, "steps")


def pr_gate(state):
    if state["steps"]["next_step_id"]:
        return f"Run /flow-implement {state['steps']['next_step_id']}."
    if state["dt"]["total"] == 0:
        return "Run /flow-dt to write the DT cases."
    if state["dt"]["fail"] or state["dt"]["blocked"]:
        return "Fix failing DT cases: " + ", ".join(state["dt"]["failing"]) + "."
    if state["dt"]["not_run"]:
        return f"Run the remaining {state['dt']['not_run']} DT cases and record results in {state['files']['dt']}."
    if not state["has_review"]:
        return "Run /flow-review."
    if state["review"]["open_blocking"]:
        first = state["review"]["open_blocking"][0]
        return f"Fix Blocker and Major findings, starting with /flow-implement {first}."
    return None


# Each gate in order, with the stage it belongs to. A step needs every gate up to its stage.
GATES = (("setup", setup_gate), ("questions", lambda s: review_gate(s, "questions")),
         ("plan", plan_gate), ("steps", steps_gate), ("code", code_gate), ("commits", commits_gate),
         ("pr", pr_gate))
STAGES = [stage for stage, _ in GATES]
# The stage each workflow step (`gate <step>`) and each sign-off (`approve <name>`) requires.
STEP_STAGE = {"plan": "questions", "steps": "plan", "implement": "code", "dt": "commits", "review": "commits",
              "pr": "pr"}
APPROVE_STAGE = {"questions": "setup", "plan": "questions", "steps": "plan", "code": "steps"}


def gate_step(state, until="pr"):
    """The next step before `until` (a stage) is reached, or None when every gate up to it has passed.
    With the default, None means the feature is ready for PR."""
    for stage, check in GATES[:STAGES.index(until) + 1]:
        message = check(state)
        if message:
            return message
    return None


def next_step(state):
    gate = gate_step(state)
    if gate:
        return gate
    pr = state["pr_description"]
    if not pr["exists"]:
        return "Ready for PR: run /flow-pr to write the PR description."
    if not pr["fits"]:
        return (f"Run /flow-pr again to shorten pr-description.md: {pr['chars']} characters, "
                f"keep it under {pr['target']} (Azure DevOps limit {pr['limit']}).")
    if state["record"]["status"] != "completed":
        return "Run python3 tools/flow/flow.py complete to mark the feature record complete (/flow-pr does this)."
    if state["dt"].get("csv") == "stale":
        return "The DT CSV copy is out of date: run python3 tools/flow/flow.py dt-export."
    if state["record"]["uncommitted"]:
        return (f"Commit {state['feature_dir']}/ ({len(state['record']['uncommitted'])} changed files) "
                "with your code, then push.")
    return "Ready for PR: paste pr-description.md into the Azure DevOps pull request description."


def feature_state(root, folder, found_by):
    paths = {key: folder / sub for key, sub in FILES.items()}
    try:
        dt = parse_dt(paths["dt"])
        if paths["dt"].exists():
            expected = dt_workbook.csv_text(paths["dt"])
            dt["csv"] = ("missing" if not paths["dt_csv"].exists()
                         else "fresh" if read_exact(paths["dt_csv"]) == expected else "stale")
    except dt_workbook.ERRORS as exc:
        fail(f"Cannot read {paths['dt']}: {exc}")
    feature = load_feature(folder)
    tdd = tdd_state(root, feature)
    basic_docs = basic_design_docs_state(root, feature)
    task_filled = has_content(paths["task"])
    state = {
        "ok": True,
        "feature_id": feature.get("id") or folder.name,
        "feature_dir": rel(folder, root),
        "feature_dir_abs": str(folder),
        "found_by": found_by,
        "branch": current_branch(),
        "files": {key: rel(p, root) for key, p in paths.items() if p.exists()},
        "local_tmp_dir": rel(root / FLOW_DIR / TMP_DIR, root),
        "record": {
            "status": feature.get("status") or "active",
            "created_at": feature.get("created_at"),
            "completed_at": feature.get("completed_at"),
            "uncommitted": uncommitted(root, folder),
        },
        "tdd": tdd,
        "basic_design_docs": basic_docs,
        "task_filled": task_filled,
        "inputs_filled": (bool(tdd["paths"]) and bool(tdd["sha"]) and not tdd["missing"]
                          and bool(basic_docs["paths"]) and bool(basic_docs["sha"])
                          and not basic_docs["missing"] and task_filled),
        "has_plan": paths["plan"].is_file(),
        "has_steps": paths["steps"].is_file(),
        "has_dt": paths["dt"].is_file(),
        "has_review": paths["review"].is_file(),
        "steps": parse_steps(paths["steps"]),
        "dt": dt,
        "review": parse_review(paths["review"]),
        "pr_description": pr_description_state(paths["pr_description"]),
        "kit": kit_state(root),
    }
    state["reviews"], state["review_pending"] = review_state(root, folder, state["steps"], state["review"])
    state["ready_for_pr"] = gate_step(state) is None
    state["next_step"] = next_step(state)
    return state


def cmd_status(args):
    root = repo_root()
    folder, found_by = find_feature(root)
    if not folder:
        emit({"ok": False, "error": "No active feature.", "branch": current_branch(),
              "next_step": "Run /flow-start <ID> <slug>."}, 1)
    emit(feature_state(root, folder, found_by))


def require_step(root, folder, step):
    """Stop with the gate's next_step unless every prerequisite of the workflow step is met."""
    blocked = gate_step(feature_state(root, folder, None), STEP_STAGE[step])
    if blocked:
        fail(f"Not ready for {step}: a prerequisite or sign-off is missing.", error_kind="gate", next_step=blocked)


def cmd_gate(args):
    root = repo_root()
    folder, found_by = find_feature(root)
    if not folder:
        fail("No active feature.", branch=current_branch(), next_step="Run /flow-start <ID> <slug>.")
    state = feature_state(root, folder, found_by)
    blocked = gate_step(state, STEP_STAGE[args.step])
    result = {"step": args.step, "feature_dir": state["feature_dir"], "review_pending": state["review_pending"]}
    if blocked:
        emit({"ok": False, **result, "error": f"Not ready for {args.step}: a prerequisite or sign-off is missing.",
              "error_kind": "gate", "next_step": blocked}, 1)
    emit({"ok": True, **result, "next_step": state["next_step"]})


def confirm(expected, summary):
    """Ask the developer, at their terminal, to type the name of what they approve."""
    if not sys.stdin.isatty():
        fail("approve records the developer's own sign-off: run it in your own terminal, or approve in "
             "Copilot Chat with /flow-approve.", error_kind="not_interactive",
             next_step=f"The developer reviews it and runs {approve_hint(expected)}.")
    sys.stderr.write(f"{summary}\n\nType {expected} to approve, anything else to cancel: ")
    sys.stderr.flush()
    if sys.stdin.readline().strip().upper() != expected.upper():
        fail("Not approved.", error_kind="cancelled")


def code_item(raw):
    """S001 or R-01 (any case) as a code sign-off key, else None."""
    item = raw.strip().upper()
    return item if CODE_ID_RE.match(item) else None


def doc_sign_off(root, folder, state, name, note):
    """(event data, summary, preview) for approving a document."""
    if name == "plan" and not state["has_plan"]:
        fail("plan.md not found.", next_step="Run /flow-plan.")
    digest = artifact_hash(folder, name)
    if digest is None:
        fail(f"{', '.join(state['reviews'][name]['files'])} not found.", next_step=review_gate(state, name))
    if state["reviews"][name]["state"] == "approved" and not note:
        emit({"ok": True, "approved": name, "unchanged": True, "review": state["reviews"][name],
              "next_step": state["next_step"]})
    paths = [folder / FILES[key] for key in ARTIFACTS[name]]
    files = [{"path": rel(p, root), "lines": len(read(p).splitlines())} for p in paths]
    data = {"artifact": name, "sha256": digest, "files": [f["path"] for f in files]}
    summary = "\n".join([f"Approve {name} for {folder.name}:"]
                        + [f"  {f['path']} ({f['lines']} lines)" for f in files] + [f"  sha256 {digest[:12]}"])
    preview = {"files": files, "previous_state": state["reviews"][name]["state"], "expect": digest[:16]}
    return data, summary, preview


def cmd_approve(args):
    root = repo_root()
    folder, found_by = find_feature(root)
    if not folder:
        fail("No active feature. Run /flow-start <ID> <slug> first.", branch=current_branch())
    item = code_item(args.artifact)
    name = item or args.artifact.strip().lower()
    if not item and name not in ARTIFACTS:
        fail(f"Approve questions, plan, steps, a step ID such as S001 or a fixed finding such as R-01, "
             f"not '{args.artifact}'.")
    if args.from_chat and not args.expect:
        fail("--from-chat needs --expect with the token from --preview, so only what the developer was shown "
             "is approved.", error_kind="no_expect", next_step=f"Run {approve_command(name)} --preview first.")
    state = feature_state(root, folder, found_by)
    earlier = gate_step(state, APPROVE_STAGE["code" if item else name])
    if earlier:
        fail(f"Cannot approve {name} yet: an earlier step is not done or not approved.", next_step=earlier)
    note = (args.note or "").strip()
    if item:
        data, summary, preview = code_sign_off(root, folder, state, item, sign_offs(folder), args.base)
    else:
        data, summary, preview = doc_sign_off(root, folder, state, name, note)
    if args.preview:
        emit({"ok": True, "preview": True, "approve": name, **preview, "summary": summary,
              "next_step": f"Show the developer what they approve, then run {approve_command(name)} "
                           f"--from-chat --expect {preview['expect']}"
                           + (f" --base {args.base}" if args.base else "") + "."})
    if args.from_chat:
        if args.expect.strip() != preview["expect"]:
            fail(f"{name} changed after the preview, so it was not approved.", error_kind="changed",
                 next_step="Show the developer the new preview and let them approve again.")
        via = "chat"
    else:
        confirm(name, summary)
        via = "terminal"
    append_event(folder, "approve", **data, note=note, via=via)
    state = feature_state(root, folder, found_by)
    review = state["reviews"]["code"][item] if item else state["reviews"][name]
    emit({"ok": True, "approved": name, "via": via, "review": review, "review_pending": state["review_pending"],
          "commit_hint": f"Commit {rel(folder / EVENTS_FILE, root)} with your next change.",
          "next_step": state["next_step"]})


def code_sign_off(root, folder, state, item, approvals, base_ref):
    """(event data, summary, preview) for approving the committed code of a step or review fix:
    every code commit on the branch that no other sign-off covers."""
    if item.startswith("S") and item not in state["steps"]["done_ids"]:
        fail(f"{item} is not done in steps.md.", next_step=f"Run /flow-implement {item}.")
    if item.startswith("R-") and item not in state["review"]["fixed"]:
        fail(f"{item} is not Fixed in review.md.", next_step=f"Run /flow-implement {item}.")
    dirty = [line[3:] for line in (git_raw(root, "status", "--porcelain", "--untracked-files=all", *CODE_PATHSPEC)
                                   or "").splitlines() if len(line) > 3]
    if dirty:
        fail("Commit the code first: a sign-off covers exactly what is committed.", uncommitted=dirty,
             next_step=f"Review the diff, commit it, then run {approve_hint(item)} again.")
    base, merge_base = code_base(root, base_ref)
    if not merge_base:
        fail("Could not find the base branch.", next_step=f"Run {approve_command(item)} --base <base branch>.")
    current = state["reviews"]["code"].get(item, {"state": "pending"})
    # A valid sign-off grows with new commits; a stale or new one starts again.
    previous = approvals[item] if current["state"] == "approved" else {}
    carried = previous.get("commits") or []
    covered = approved_patch_ids(approvals, skip=item) | {c["patch_id"] for c in carried}
    commits = [c for c in branch_commits(root, merge_base) if c["patch_id"] and c["patch_id"] not in covered]
    if previous and not commits:
        emit({"ok": True, "approved": item, "unchanged": True, "review": current, "next_step": state["next_step"]})
    head = git("-C", str(root), "rev-parse", "HEAD")
    new_files = sorted({path for c in commits for path in commit_files(root, c["sha"])})
    shown = [{"sha": c["sha"][:12], "subject": git("-C", str(root), "log", "-1", "--format=%s", c["sha"]) or ""}
             for c in commits]
    others = [i for i, r in state["reviews"]["code"].items() if i != item and r["state"] != "approved"]
    lines = [f"Approve the code for {item} in {folder.name} (since {merge_base[:12]}, base {base}):"]
    if previous:
        lines.append(f"  Adds to your earlier sign-off of {item} ({len(carried)} commits).")
    if commits:
        lines += [f"  {c['sha'][:7]} {c['subject']}" for c in shown]
        lines += ["", "  Files:"] + [f"    {path}" for path in new_files]
    else:
        lines.append("  No unapproved code commits: this records that its code was reviewed with earlier approvals.")
    if others:
        lines.append(f"  Note: {', '.join(others)} also awaits approval; these commits may include its code.")
    data = {"artifact": "code", ("step" if item.startswith("S") else "finding"): item, "base": base,
            "merge_base": merge_base, "from": merge_base, "to": head, "commits": carried + commits,
            "files": sorted(set(previous.get("files") or []) | set(new_files))}
    # The token changes if the base or the commits to approve change between the preview and the approval.
    token = hashlib.sha256("\n".join([item, merge_base] + [c["patch_id"] for c in commits]).encode()).hexdigest()
    preview = {"base": base, "merge_base": merge_base, "head": head, "commits": shown, "files": new_files,
               "adds_to_previous": bool(previous), "also_pending": others, "previous_state": current["state"],
               "expect": token[:16]}
    return data, "\n".join(lines), preview


def cmd_revoke(args):
    root = repo_root()
    folder = require_feature(root)
    item = code_item(args.artifact)
    name = item or args.artifact.strip().lower()
    if name not in sign_offs(folder):
        fail(f"{name} is not approved.")
    data = ({"artifact": "code", ("step" if item.startswith("S") else "finding"): item} if item
            else {"artifact": name})
    append_event(folder, "revoke", **data, reason=args.reason.strip())
    state = feature_state(root, folder, None)
    emit({"ok": True, "revoked": name, "review_pending": state["review_pending"], "next_step": state["next_step"]})


def cmd_done(args):
    root = repo_root()
    folder = require_feature(root)
    path = folder / FILES["steps"]
    if not path.is_file():
        fail("steps.md not found. Run /flow-steps first.")
    step_id = args.step.upper()
    require_step(root, folder, "implement")
    lines = read(path).splitlines()
    for n, line in enumerate(lines):
        match = STEP_RE.match(line)
        if match and match["id"] == step_id:
            if match["mark"] in "xX":
                fail(f"{step_id} is already done.")
            lines[n] = f"{match['indent']}[x]{match['rest']}"
            write(path, "\n".join(lines) + "\n")
            append_event(folder, "done", step=step_id)
            steps = parse_steps(path)
            emit({"ok": True, "done": step_id, "steps": steps,
                  "next_step": f"Review the diff, commit it with {rel(folder, root)}/, then run "
                               f"{approve_hint(step_id)}. "
                               + (f"Then: /flow-implement {steps['next_step_id']}." if steps["next_step_id"]
                                  else "Then: /flow-dt and /flow-review.")})
    fail(f"Step {step_id} not found in steps.md.")


def update_row(path, required, prefix, row_id, updates):
    """Set columns (header name -> value) on the row whose ID matches."""
    lines = read(path).splitlines()
    index, rows = find_table(lines, required, prefix)
    if index is None:
        fail(f"Could not find the table in {path.name}.")
    for line_no, cells in rows:
        if cells[0].upper() == row_id.upper():
            width = max(len(index), len(cells))
            cells = cells + [""] * (width - len(cells))
            for header, value in updates.items():
                if value is not None and header in index:
                    cells[index[header]] = clean_cell(value)
            lines[line_no] = join_row(cells)
            write(path, "\n".join(lines) + "\n")
            return
    fail(f"{row_id} not found in {path.name}.")


def write_dt_csv(folder):
    """Write the workbook's CSV copy, so DT cases and results diff as text."""
    write_exact(folder / FILES["dt_csv"], dt_workbook.csv_text(folder / FILES["dt"]))


def cmd_dt(args):
    root = repo_root()
    folder = require_feature(root)
    path = folder / FILES["dt"]
    try:
        if args.command == "dt-read":
            emit({"ok": True, "cases": dt_workbook.read_cases(path)})
        if args.command == "dt-export":
            if not path.exists():
                fail("No DT workbook yet. Run /flow-dt first.")
            write_dt_csv(folder)
            emit({"ok": True, "workbook": rel(path, root), "csv": rel(folder / FILES["dt_csv"], root)})
        if not (folder / FILES["plan"]).is_file():
            fail("Run /flow-plan first.")
        require_step(root, folder, "dt")
        template = root / ".github/skills/flow-dt/Developer_Test_Case_Template.xlsx"
        result = dt_workbook.generate(template, path, json.loads(read(Path(args.cases))),
                                      folder.name, current_branch() or "")
        write_dt_csv(folder)
    except dt_workbook.ERRORS as exc:
        fail(f"DT workbook: {exc}")
    if result["added"]:
        append_event(folder, "dt-generate", added=result["added"])
    emit({"ok": True, "workbook": rel(path, root), "csv": rel(folder / FILES["dt_csv"], root), **result})


def cmd_fixed(args):
    root = repo_root()
    folder = require_feature(root)
    path = folder / FILES["review"]
    if not path.is_file():
        fail("review.md not found. Run /flow-review first.")
    status = "Won't fix" if args.wontfix else "Fixed"
    updates = {"status": status}
    if args.notes:
        lines = read(path).splitlines()
        index, rows = find_table(lines, ["id", "severity", "status"], "R-")
        for _, cells in rows:
            if cells[0].upper() == args.finding.upper() and index and "suggested fix" in index:
                current = cells[index["suggested fix"]] if index["suggested fix"] < len(cells) else ""
                updates["suggested fix"] = f"{current} [{status}: {args.notes}]"
    update_row(path, ["id", "severity", "status"], "R-", args.finding, updates)
    append_event(folder, "fixed", finding=args.finding.upper(), status=status, notes=args.notes or "")
    emit({"ok": True, "finding": args.finding.upper(), "status": status, "review": parse_review(path)})


def cmd_complete(args):
    root = repo_root()
    folder, found_by = find_feature(root)
    if not folder:
        fail("No active feature. Run /flow-start <ID> <slug> first.", branch=current_branch())
    state = feature_state(root, folder, found_by)
    gate = gate_step(state)
    if gate:
        fail("The feature is not ready for PR.", next_step=gate)
    if not state["pr_description"]["exists"]:
        fail("pr-description.md not found.", next_step="Run /flow-pr.")
    try:
        if (folder / FILES["dt"]).exists():
            write_dt_csv(folder)
    except dt_workbook.ERRORS as exc:
        fail(f"DT workbook: {exc}")
    feature = load_feature(folder)
    tdd = state["tdd"]
    basic_docs = state["basic_design_docs"]
    design = {"sha": tdd["sha"], "latest_main": tdd["latest_main"], "checked_at": tdd["checked_at"],
              "outdated": tdd["outdated"], "changed_since_pin": tdd["changed_since_pin"]}
    feature.update({"status": "completed", "completed_at": now_utc(),
                    "completed_head": git("rev-parse", "HEAD"), "completed_tdd": design})
    if basic_docs["sha"]:
        feature["completed_basic_design_docs"] = {
            "sha": basic_docs["sha"], "latest_main": basic_docs["latest_main"],
            "checked_at": basic_docs["checked_at"], "outdated": basic_docs["outdated"],
            "changed_since_pin": basic_docs["changed_since_pin"],
        }
    kit = feature.get("flow_kit") if isinstance(feature.get("flow_kit"), dict) else {}
    feature["flow_kit"] = {**kit, "completed_with": KIT_VERSION}
    if args.pr:
        feature["pr"] = args.pr
    save_feature(folder, feature)
    dt, review = state["dt"], state["review"]
    append_event(folder, "complete", pr=args.pr, tdd=design,
                 steps=state["steps"]["total"], dt={k: dt[k] for k in ("total", "pass", "fail", "blocked", "not_run")},
                 review_open=review["open"])
    emit({
        "ok": True,
        "feature_dir": rel(folder, root),
        "status": "completed",
        "uncommitted": uncommitted(root, folder),
        "tdd_note": tdd["note"],
        "next_step": f"Commit {rel(folder, root)}/ and push the branch, then create the PR.",
    })


def cmd_list(args):
    root = repo_root()
    features = []
    for folder in feature_folders(root):
        feature = load_feature(folder)
        features.append({"dir": rel(folder, root), "id": feature.get("id"), "status": feature.get("status"),
                         "created_at": feature.get("created_at"), "completed_at": feature.get("completed_at"),
                         "branch": feature.get("branch"), "pr": feature.get("pr"),
                         "tdd_sha": feature_tdd(feature).get("sha"),
                         "basic_design_sha": feature_basic_design_docs(feature).get("sha")})
    emit({"ok": True, "features": features})


def cmd_init(args):
    root = repo_root()
    written = ensure_layout(root, refresh=True)
    tracking = tracking_state(root)
    emit({"ok": True, "flow_dir": rel(root / FLOW_DIR, root), "written": written,
          "tracking": tracking, "warnings": tracking_warnings(tracking)})


def cmd_design_config(args):
    root = repo_root()
    ensure_layout(root)
    flow = root / FLOW_DIR
    written, warnings = [], []
    team, _ = design_config(root)
    try:
        if args.local:
            if (args.subpath is not None or args.branch is not None or args.basic_design_subpath is not None
                    or args.basic_design_doc is not None or not args.repo):
                fail("--local sets only this machine's --repo URL override; document settings are team settings.")
            design_docs.check_url(args.repo, allow_local=True)
            local = design_docs.is_local(args.repo)
            if local and not design_docs.local_path(args.repo).is_dir():
                fail(f"No such folder: {args.repo}.")
            if team["repo"] and not design_docs.same_repo(team["repo"], args.repo):
                if local and not design_docs.clone_remote(args.repo, team["repo"]):
                    fail(f"{args.repo} is not a clone of the team's design repo ({team['repo']}): none of its "
                         "git remotes points at it.")
                if not local:
                    fail(f"The local override must name the same repo as the team config ({team['repo']}), "
                         "e.g. its SSH URL instead of HTTPS, or a local clone of it.")
            design_docs.write_config(flow / design_docs.LOCAL_CONFIG_FILE, repo=args.repo, allow_local=True)
            written.append(rel(flow / design_docs.LOCAL_CONFIG_FILE, root))
        elif any(value is not None for value in (args.repo, args.subpath, args.branch,
                                                  args.basic_design_subpath, args.basic_design_doc)):
            design_docs.write_config(flow / design_docs.CONFIG_FILE, repo=args.repo,
                                     subpath=args.subpath, branch=args.branch,
                                     basic_subpath=args.basic_design_subpath,
                                     basic_doc=args.basic_design_doc)
            written.append(rel(flow / design_docs.CONFIG_FILE, root))
            if args.repo and team["repo"] and not design_docs.same_repo(team["repo"], args.repo):
                pinned = []
                for folder in feature_folders(root):
                    feature = load_feature(folder)
                    if any(design_docs.same_repo(record.get("repo"), team["repo"])
                           for record in (feature_tdd(feature), feature_basic_design_docs(feature))):
                        pinned.append(folder.name)
                if pinned:
                    warnings.append("Features pinned to the previous design repo keep reading it: "
                                    + ", ".join(pinned) + ".")
        config = design_docs.load_config(flow)
    except design_docs.DesignError as exc:
        design_fail(exc)
    repo = config["repo"] or None
    team_file = f"{FLOW_DIR}/{design_docs.CONFIG_FILE}"
    if not repo:
        next_step = ("Configure the design-docs repo and project BDD: python3 tools/flow/flow.py "
                     "design-config --repo <URL> --basic-design-doc <path>. "
                     + design_docs.URL_HELP)
    else:
        next_step = f"Commit {team_file}." if team_file in written else None
    emit({
        "ok": True,
        "config_file": team_file,
        "repo": repo,
        "repo_name": design_docs.repo_name(repo) if repo else None,
        "web": design_docs.web_base(repo) if repo else None,
        "branch": config["branch"],
        "subpath": config["subpath"],
        "basic_design_docs": config["basic_design_docs"],
        "local_override": config["local_repo"] or None,
        "fetch_url": design_docs.fetch_url(repo, config) if repo else None,
        "fetch_ref": (design_docs.source_ref(design_docs.fetch_url(repo, config), repo, config["branch"])
                      if repo and config["local_repo"]
                      else f"refs/heads/{config['branch']}" if repo else None),
        "basic_design_fetch_ref": (
            design_docs.source_ref(design_docs.fetch_url(repo, config), repo, config["basic_design_docs"]["branch"])
            if repo and config["local_repo"]
            else f"refs/heads/{config['basic_design_docs']['branch']}" if repo else None
        ),
        "written": written,
        "warnings": warnings,
        "next_step": next_step,
    })


def require_design_repo(root):
    config, error = design_config(root)
    if error:
        design_fail(error)
    if not config["repo"]:
        design_fail(design_docs.DesignError("not_configured", "The design-docs repo is not configured.",
                                            "python3 tools/flow/flow.py design-config --repo <URL>. "
                                            + design_docs.URL_HELP))
    return config


def cmd_design_list(args):
    return list_design_docs(args, "tdd")


def cmd_basic_design_list(args):
    return list_design_docs(args, "basic_design_docs")


def list_design_docs(args, entry_key):
    root = repo_root()
    ensure_layout(root)
    config = require_design_repo(root)
    doc_config = config if entry_key == "tdd" else config["basic_design_docs"]
    sync_config = {**config, "branch": doc_config["branch"]}
    cache, warning = sync_main(root, config["repo"], sync_config, offline=args.offline)
    latest = cache.main()
    subpath = "" if args.all else doc_config["subpath"]
    terms = [t.strip() for t in args.match or [] if t.strip()]
    try:
        files = cache.list_files(latest, subpath)
        content = {t: set(cache.grep(latest, t, subpath)) for t in terms}
    except design_docs.DesignError as exc:
        design_fail(exc)
    docs = []
    for path in files:
        if not terms:
            docs.append({"path": path})
            continue
        in_name = [t for t in terms if t.lower() in path.lower()]
        in_content = [t for t in terms if path in content[t]]
        if in_name or in_content:
            docs.append({"path": path, "matched": [t for t in terms if t in in_name or t in in_content],
                         "in_name": in_name, "in_content": in_content})
    if terms:
        docs.sort(key=lambda d: (-len(d["matched"]), -len(d["in_name"]), d["path"]))
    emit({
        "ok": True,
        "repo": config["repo"],
        "branch": doc_config["branch"],
        "sha": latest,
        "subpath": subpath,
        "terms": terms,
        "docs": docs[:design_docs.MAX_LIST],
        "total": len(docs),
        "truncated": len(docs) > design_docs.MAX_LIST,
        "offline": bool(warning),
        "warnings": [warning] if warning else [],
        "note": "Paths are relative to the root of the design-docs repo; pass them to /flow-start as they are. "
                "Let the developer choose: a match is not proof the doc applies.",
    })


def cmd_design_sync(args):
    root = repo_root()
    ensure_layout(root)
    config, error = design_config(root)
    if error:
        design_fail(error)
    folder, _ = find_feature(root)
    feature = load_feature(folder) if folder else {}
    tdd = feature_tdd(feature)
    basic_docs = feature_basic_design_docs(feature)
    repo = tdd.get("repo") or config["repo"]
    branch = tdd.get("branch") or config["branch"]
    sync_config = {**config, "branch": branch}
    if not repo:
        require_design_repo(root)
    if args.repin and not (folder and (tdd.get("sha") or basic_docs.get("sha"))):
        fail("No pinned design docs for the active feature. Run /flow-start with a design-doc path first.")
    cache, warning = sync_main(root, repo, sync_config, offline=args.offline, interactive=args.interactive)
    url = design_docs.fetch_url(repo, config)
    sha = tdd.get("sha")
    if sha and not warning and not cache.has_commit(sha):
        try:
            cache.ensure_commit(sha, url)
        except design_docs.DesignError as exc:
            warning = exc.message
    latest = cache.main()
    basic_cache = None
    basic_warning = None
    basic_latest = None
    basic_branch = branch
    basic_sha = basic_docs.get("sha")
    basic_cache, basic_warning, basic_latest = cache, warning, latest
    if basic_sha and not basic_warning and not basic_cache.has_commit(basic_sha):
        try:
            basic_cache.ensure_commit(basic_sha, url)
        except design_docs.DesignError as exc:
            basic_warning = exc.message
    if args.repin and basic_sha:
        if basic_warning:
            fail(f"Cannot re-pin basic design docs without reaching the repository. {basic_warning}",
                 error_kind="offline")
        basic_paths = basic_docs.get("paths") or []
        basic_changes = (basic_cache.changes(basic_sha, basic_latest, basic_paths)
                         if basic_cache.has_commit(basic_sha) else None)
        basic_missing = [p for p in basic_paths if not basic_cache.is_blob(basic_latest, p)]
        if basic_missing:
            fail(f"Not found on {basic_branch} of the design-docs repo: {', '.join(basic_missing)}.",
                 error_kind="path_not_found", changed_since_pin=basic_changes or [],
                 next_step="Re-run /flow-start with the updated basic design document path.")
    repinned = None
    if args.repin and sha:
        if warning:
            fail(f"Cannot re-pin without reaching the design repo. {warning}", error_kind="offline")
        paths = tdd.get("paths") or []
        changes = cache.changes(sha, latest, paths) if cache.has_commit(sha) else None
        missing = [p for p in paths if not cache.is_blob(latest, p)]
        if missing:
            fail(f"Not on {branch} of the design-docs repo any more: {', '.join(missing)}.",
                 error_kind="path_not_found", changed_since_pin=changes or [],
                 next_step="Re-run /flow-start with the doc's new path (see renamed_to), "
                           "or ask the design doc's owner.")
        if latest != sha:
            tdd.update(sha=latest, pinned_at=now_utc())
            feature["tdd"] = tdd
            save_feature(folder, feature)
            append_event(folder, "design-repin", tdd=tdd_event(tdd), previous_sha=sha, changed=changes,
                         design_main=latest)
            repinned = {"from": sha, "to": latest, "changed": changes}
    basic_repinned = None
    if args.repin and basic_sha and (
            basic_latest != basic_sha or basic_docs.get("branch") != basic_branch):
        basic_paths = basic_docs.get("paths") or []
        basic_changes = basic_cache.changes(basic_sha, basic_latest, basic_paths)
        basic_docs.update(sha=basic_latest, branch=basic_branch, pinned_at=now_utc())
        feature["basic_design_docs"] = basic_docs
        save_feature(folder, feature)
        append_event(folder, "basic-design-repin", basic_design_docs=basic_design_docs_event(basic_docs),
                     previous_sha=basic_sha, changed=basic_changes, basic_design_main=basic_latest)
        basic_repinned = {"from": basic_sha, "to": basic_latest, "changed": basic_changes}
    state = tdd_state(root, load_feature(folder)) if folder and tdd.get("paths") else None
    basic_state = (basic_design_docs_state(root, load_feature(folder))
                   if folder and basic_docs.get("paths") else None)
    if (state and state["sha"] and not args.repin and not warning and latest
            and last_design_main(folder) != latest):
        append_event(folder, "design-sync", sha=state["sha"], design_main=latest, outdated=state["outdated"],
                     on_main=state["on_main"], changed_since_pin=state["changed_since_pin"])
    if (basic_state and basic_state["sha"] and not args.repin and not basic_warning and basic_latest
            and last_basic_design_main(folder) != basic_latest):
        append_event(folder, "basic-design-sync", sha=basic_state["sha"], basic_design_main=basic_latest,
                     outdated=basic_state["outdated"], on_branch=basic_state["on_main"],
                     changed_since_pin=basic_state["changed_since_pin"])
    tdd_note = state["note"] if state else None
    basic_note = basic_state["note"] if basic_state else None
    notes = list(dict.fromkeys(note for note in (tdd_note, basic_note) if note))
    emit({
        "ok": True,
        "repo": repo,
        "branch": branch,
        "latest_main": latest,
        "checked_at": cache.meta().get("last_fetch"),
        "offline": bool(warning or basic_warning),
        "basic_branch": basic_branch,
        "basic_latest": basic_latest,
        "basic_checked_at": basic_cache.meta().get("last_fetch"),
        "warnings": list(dict.fromkeys(item for item in (warning, basic_warning) if item)),
        "feature_dir": rel(folder, root) if folder else None,
        "repinned": repinned,
        "basic_repinned": basic_repinned,
        "tdd": state,
        "basic_design_docs": basic_state,
        "tdd_note": tdd_note,
        "basic_design_note": basic_note,
        "note": "\n".join(notes) if notes else None,
    })


def cmd_design_fetch(args):
    return fetch_design_docs(args, "tdd")


def cmd_basic_design_fetch(args):
    return fetch_design_docs(args, "basic_design_docs")


def fetch_design_docs(args, entry_key):
    root = repo_root()
    ensure_layout(root)
    config, error = design_config(root)
    if error:
        design_fail(error)
    folder, _ = find_feature(root, use_pointer=False)
    feature = load_feature(folder) if folder else {}
    recorded = feature_tdd(feature) if entry_key == "tdd" else feature_basic_design_docs(feature)
    repo = recorded.get("repo") or config["repo"]
    doc_config = config if entry_key == "tdd" else config["basic_design_docs"]
    branch = recorded.get("branch") or doc_config["branch"]
    if not repo:
        require_design_repo(root)
    try:
        design_docs.check_url(repo)
        paths = [design_docs.check_doc_path(p) for p in args.path] if args.path else recorded.get("paths") or []
    except design_docs.DesignError as exc:
        design_fail(exc)
    sha = (args.sha or recorded.get("sha") or "").strip()
    if not sha or not paths:
        fail("No pinned design doc found. Give --sha <commit> and --path <path in the design-docs repo>, "
             "as named in the PR description.")
    cache = design_docs.Cache(root / FLOW_DIR, repo, branch)
    url = design_docs.fetch_url(repo, config)
    warnings = []
    if not args.offline:
        try:
            cache.fetch(url)
        except design_docs.DesignError as exc:
            if not cache.resolve(sha):
                design_fail(exc)
            warnings.append(f"{exc.message} Using the cached copy.")
        if not cache.resolve(sha):
            try:
                cache.ensure_commit(sha, url)
            except design_docs.DesignError as exc:
                design_fail(exc)
    full = cache.resolve(sha)
    if not full:
        fail(f"Commit {sha} is not in the design-docs repo's {branch} history.",
             error_kind="sha_not_found", repo=repo)
    missing = [p for p in paths if not cache.is_blob(full, p)]
    if missing:
        fail(f"Not in the design-docs repo at {full[:12]}: {', '.join(missing)}.", error_kind="path_not_found",
             repo=repo, sha=full, missing=missing)
    sections = recorded.get("sections", "") if not args.path else ""
    state = design_document_state(root, {entry_key: {"repo": repo, "branch": branch, "paths": paths,
                                                      "sha": full, "sections": sections}}, entry_key)
    emit({
        "ok": True,
        "source": "arguments" if args.sha or args.path else "feature record",
        "feature_dir": rel(folder, root) if folder else None,
        "recorded": (basic_design_docs_event(recorded) if entry_key == "basic_design_docs"
                     else tdd_event(recorded)) if recorded else None,
        entry_key: state,
        "warnings": warnings,
        "note": state["note"],
    })


def resolve_base(requested):
    candidates = []
    if requested:
        candidates += [requested, f"origin/{requested}"]
    origin_head = git("symbolic-ref", "--short", "refs/remotes/origin/HEAD")
    if origin_head:
        candidates.append(origin_head)
    candidates += ["origin/develop", "origin/main", "origin/master", "develop", "main", "master"]
    for ref in candidates:
        if git("rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"):
            return ref
    return None


def cmd_scope(args):
    root = repo_root()
    if git("rev-parse", "--is-inside-work-tree") != "true":
        fail("Not a git repository.")
    base = resolve_base(args.base)
    if not base:
        fail("Could not find a base branch. Pass --base <branch>.")
    merge_base = git("merge-base", "HEAD", base)
    if not merge_base:
        fail(f"No common ancestor between HEAD and {base}.")
    files = []
    for line in (git("diff", "--name-status", merge_base) or "").splitlines():
        parts = line.split("\t")
        status, path = parts[0], parts[-1]
        files.append({"path": path, "status": status[0]})
    for path in (git("ls-files", "--others", "--exclude-standard") or "").splitlines():
        files.append({"path": path, "status": "untracked"})
    records = [f for f in files if f["path"].startswith(f"{FLOW_DIR}/")]
    files = [f for f in files if not f["path"].startswith(REVIEW_EXCLUDE)]
    tracked = [f["path"] for f in files if f["status"] not in ("untracked", "D")]
    diff_command = f"git diff {merge_base[:12]} -- " + " ".join(f'"{p}"' for p in tracked) if tracked else None
    uncommitted = git("status", "--porcelain")
    folder, _ = find_feature(root, use_pointer=False)
    feature_dir = rel(folder, root) if folder else None
    shared = {f"{FLOW_DIR}/{name}" for name in SHARED_FILES}
    emit({
        "ok": True,
        "base": base,
        "merge_base": merge_base,
        "branch": current_branch(),
        "head": git("rev-parse", "HEAD"),
        "working_tree_clean": uncommitted == "",
        "files": files,
        "diff_command": diff_command,
        "untracked_files": [f["path"] for f in files if f["status"] == "untracked"],
        "feature_dir": feature_dir,
        "flow_kit_files": records,
        "flow_kit_outside_feature": [f["path"] for f in records if f["path"] not in shared and not (
            feature_dir and f["path"].startswith(f"{feature_dir}/"))],
        "note": "Review includes uncommitted changes. Read untracked files in full. "
                "flow_kit_files are the feature's records, not code to review.",
    })


def cmd_pr_review(args):
    root = repo_root()
    raw = args.name.strip()
    if raw.isdigit():
        raw = f"PR-{raw}"
    name = re.sub(r"[^A-Za-z0-9._-]+", "-", raw).strip("-.")
    if not name:
        fail("Give a PR number (e.g. 1234) or a short name for the review folder.")
    ensure_layout(root)
    folder = root / FLOW_DIR / PR_REVIEWS_DIR / name
    folder.mkdir(parents=True, exist_ok=True)
    tracking = tracking_state(root)
    review = folder / "review.md"
    feature, _ = find_feature(root, use_pointer=False)
    record = None
    if feature:
        data = load_feature(feature)
        reviews, pending = review_state(root, feature, parse_steps(feature / FILES["steps"]),
                                        parse_review(feature / FILES["review"]))
        record = {"dir": rel(feature, root), "status": data.get("status"), "tdd": tdd_event(feature_tdd(data)),
                  "basic_design_docs": basic_design_docs_event(feature_basic_design_docs(data)),
                  "files": {key: rel(feature / sub, root) for key, sub in FILES.items() if (feature / sub).exists()},
                  "reviews": reviews, "review_pending": pending, "flow_kit": data.get("flow_kit")}
    emit({
        "ok": True,
        "review_dir": rel(folder, root),
        "review_dir_abs": str(folder),
        "review_file": rel(review, root),
        "exists": review.is_file(),
        "review": parse_review(review),
        "feature_record": record,
        "kit": kit_state(root),
        "tracking": tracking,
        "warnings": [] if tracking["local_ignored"] or not tracking["git"] else [
            f"{FLOW_DIR}/{LOCAL_DIR}/ is not ignored, so the review file could be committed. "
            "Run python3 tools/flow/flow.py init."],
    })


def cmd_version(args):
    root = repo_root()
    state = kit_state(root)
    emit({"ok": True, "version": KIT_VERSION, "kit": state,
          "next_step": state["note"] or "flow-kit is installed as recorded in .flow-kit/kit.json."})


def main():
    parser = argparse.ArgumentParser(description="Helper for the AI-assisted workflow. Prints JSON.")
    parser.add_argument("--version", action="version", version=f"flow-kit {KIT_VERSION or 'unknown'}")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("version", help="flow-kit version and install check")
    p.set_defaults(func=cmd_version)

    p = sub.add_parser("init", help="create the .flow-kit/ layout")
    p.set_defaults(func=cmd_init)

    p = sub.add_parser("design-config", help="show or set the design-docs repo")
    p.add_argument("--repo", metavar="URL", help="Azure Repos clone URL (HTTPS or SSH) of the design-docs repo")
    p.add_argument("--subpath", metavar="PATH", help="folder that design-list searches by default")
    p.add_argument("--branch", metavar="BRANCH", help="branch in the design-docs repo (default: main)")
    p.add_argument("--basic-design-subpath", metavar="PATH",
                   help="folder that basic-design-list searches by default")
    p.add_argument("--basic-design-doc", metavar="PATH",
                   help="project Basic Design Document path in the design-docs repo")
    p.add_argument("--local", action="store_true",
                   help="set this machine's URL for the same repo (e.g. SSH) or the path of a local clone "
                        "of it, in .flow-kit/.local/")
    p.set_defaults(func=cmd_design_config)

    p = sub.add_parser("design-list", help="list or search design docs on the configured branch")
    p.add_argument("--match", action="append", metavar="TEXT", help="text to find in paths or content")
    p.add_argument("--all", action="store_true", help="search the whole repo, not only the configured subpath")
    p.add_argument("--offline", action="store_true", help="use the configured branch as last fetched")
    p.set_defaults(func=cmd_design_list)

    p = sub.add_parser("basic-design-list", help="list or search basic design docs on their configured branch")
    p.add_argument("--match", action="append", metavar="TEXT", help="text to find in paths or content")
    p.add_argument("--all", action="store_true", help="search the whole repo, not only the configured subpath")
    p.add_argument("--offline", action="store_true", help="use the configured branch as last fetched")
    p.set_defaults(func=cmd_basic_design_list)

    p = sub.add_parser("start", help="create the feature record folder and pin the TDD and Basic Design Document")
    p.add_argument("id")
    p.add_argument("slug")
    p.add_argument("--tdd", action="append", metavar="PATH",
                   help="design doc path in the design-docs repo (repeat for several files)")
    p.add_argument("--tdd-sections", metavar="TEXT",
                   help="sections of the TDD that apply, e.g. '3.2 Refunds; 3.4 Errors'")
    p.add_argument("--basic-design-sections", metavar="TEXT",
                   help="sections of the basic design doc that apply")
    p.add_argument("--reopen", action="store_true", help="continue a completed feature record")
    p.add_argument("--offline", action="store_true", help="pin the configured branch as last fetched")
    p.set_defaults(func=cmd_start)

    p = sub.add_parser("design-sync", help="fetch configured branches and report design-document drift")
    p.add_argument("--repin", action="store_true", help="move the pin to the latest configured branch")
    p.add_argument("--offline", action="store_true", help="use the configured branch as last fetched")
    p.add_argument("--interactive", action="store_true",
                   help="allow git to ask for sign-in (run it yourself in a terminal, not from the agent)")
    p.set_defaults(func=cmd_design_sync)

    p = sub.add_parser("design-fetch", help="read-only copy of design docs at a commit (reviewers)")
    p.add_argument("--sha", help="design-docs commit, as named in the PR description")
    p.add_argument("--path", action="append", metavar="PATH", help="design doc path in the design-docs repo")
    p.add_argument("--offline", action="store_true", help="use the cached copy only")
    p.set_defaults(func=cmd_design_fetch)

    p = sub.add_parser("basic-design-fetch", help="read-only copy of basic design docs at a commit (reviewers)")
    p.add_argument("--sha", help="basic design docs commit, as named in the PR description")
    p.add_argument("--path", action="append", metavar="PATH", help="basic design doc path in the repository")
    p.add_argument("--offline", action="store_true", help="use the cached copy only")
    p.set_defaults(func=cmd_basic_design_fetch)

    p = sub.add_parser("status", help="active feature, progress and next step")
    p.set_defaults(func=cmd_status)

    p = sub.add_parser("gate", help="check a workflow step's prerequisites and sign-offs")
    p.add_argument("step", choices=list(STEP_STAGE))
    p.set_defaults(func=cmd_gate)

    p = sub.add_parser("approve", help="the developer's sign-off (run it yourself in a terminal)")
    p.add_argument("artifact", help="questions, plan, steps, or S001 / R-01 for a step's or a review fix's "
                                    "committed code")
    p.add_argument("--note", help="optional note stored with the sign-off")
    p.add_argument("--base", metavar="BRANCH", help="base branch for a step's code (default: as scope finds it)")
    p.add_argument("--preview", action="store_true",
                   help="show what would be approved, with the --expect token; records nothing")
    p.add_argument("--from-chat", action="store_true",
                   help="approval given in Copilot Chat through /flow-approve (needs --expect)")
    p.add_argument("--expect", metavar="TOKEN", help="the token --preview printed")
    p.set_defaults(func=cmd_approve)

    p = sub.add_parser("revoke", help="withdraw a sign-off")
    p.add_argument("artifact", help="questions, plan, steps, S001 or R-01")
    p.add_argument("--reason", required=True)
    p.set_defaults(func=cmd_revoke)

    p = sub.add_parser("done", help="tick a step in steps.md")
    p.add_argument("step")
    p.set_defaults(func=cmd_done)

    p = sub.add_parser("dt-generate", help="generate or append DT cases")
    p.add_argument("cases", help="UTF-8 JSON array of authored cases")
    p.set_defaults(func=cmd_dt)

    p = sub.add_parser("dt-read", help="read DT workbook cases")
    p.set_defaults(func=cmd_dt)

    p = sub.add_parser("dt-export", help="rewrite the DT workbook's CSV copy")
    p.set_defaults(func=cmd_dt)

    p = sub.add_parser("fixed", help="mark a review finding fixed")
    p.add_argument("finding")
    p.add_argument("--wontfix", action="store_true")
    p.add_argument("--notes")
    p.set_defaults(func=cmd_fixed)

    p = sub.add_parser("complete", help="mark the feature record complete before the PR")
    p.add_argument("--pr", help="PR number, if the PR already exists")
    p.set_defaults(func=cmd_complete)

    p = sub.add_parser("list", help="list feature records")
    p.set_defaults(func=cmd_list)

    p = sub.add_parser("scope", help="changed files on this branch")
    p.add_argument("--base")
    p.set_defaults(func=cmd_scope)

    p = sub.add_parser("pr-review", help="create the reviewer's working folder (ignored by git) for one PR")
    p.add_argument("name", help="PR number (e.g. 1234) or a short name")
    p.set_defaults(func=cmd_pr_review)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
