#!/usr/bin/env python3
"""Install flow-kit into an iOS or Android app repository.

Usage:
  python3 install.py --platform ios     --design-repo URL --basic-design-doc PATH /path/to/ios-repo
  python3 install.py --platform android --design-repo URL --basic-design-doc PATH /path/to/android-repo
  python3 install.py --version

Run the same command again to upgrade: it reports install, upgrade or reinstall.

Options:
  --force                 overwrite an existing .github/copilot-instructions.md
  --allow-downgrade       install even though the repo has a newer flow-kit version
  --design-repo URL       the team's design-docs repo on Azure DevOps, HTTPS
                          (https://dev.azure.com/<org>/<project>/_git/<repo>) or SSH
                          (git@ssh.dev.azure.com:v3/<org>/<project>/<repo>); TDDs and
                          BDDs use the same configured branch. Never include a password
                          or token: git signs in with Git Credential Manager or SSH.
  --design-subpath PATH   folder of that repo that design-list searches by default
  --design-branch BRANCH  shared TDD and BDD branch of the design-docs repo (default: main)
  --basic-design-subpath PATH
                          folder that basic-design-list searches by default
  --basic-design-doc PATH
                          project Basic Design Document path in the design-docs repo
  --check-design          fetch configured design-doc branches once to check access

What it does:
  - copies the /flow-* skills into .github/skills/ (replacing older flow-* copies)
  - installs the DT Excel template and the Python helpers in tools/flow/
  - copies the platform's copilot-instructions.md and Swift or Kotlin rules file
    (an existing copilot-instructions.md is kept; the kit version is written next
    to it as copilot-instructions.flow.md for you to merge, unless --force)
  - creates .flow-kit/, where each feature's records are committed for audit, with
    its own .gitignore (per-developer state in .flow-kit/.local/ stays out of git),
    .gitattributes and README.md
  - records the design-docs repo in .flow-kit/config.json (committed)
  - adds a rule to .vscode/settings.json so VS Code always asks before Copilot runs
    `flow.py approve` (/flow-approve); other settings are kept
  - records the flow-kit version (from VERSION), the platform and a hash of every kit file
    it installed in .flow-kit/kit.json (committed); on an upgrade, removes kit files the
    previous version installed that this version no longer has, unless changed locally
Standard library only. Python 3.8+.
"""

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

KIT = Path(__file__).resolve().parent
sys.path.insert(0, str(KIT / "kit" / "tools" / "flow"))
sys.dont_write_bytecode = True
import flow  # noqa: E402  (kit_file_hash, shared with `flow.py version`)

VERSION = (KIT / "VERSION").read_text(encoding="utf-8").strip()
TOOLS = ("flow.py", "design_docs.py", "dt_workbook.py")
# Only these installed paths are ever removed on an upgrade.
MANAGED = (".github/skills/flow-", "tools/flow/")
RULES_FILE = {"ios": "swift.instructions.md", "android": "kotlin.instructions.md"}
# VS Code asks before the agent runs a matching terminal command (false = always confirm).
# A preview records nothing, so it is left out.
AUTO_APPROVE_KEY = "chat.tools.terminal.autoApprove"
APPROVE_RULE = r"/flow\.py\s+approve\b(?!.*--preview)/"


def require_approve_confirmation(target):
    """Merge the confirm-before-approve rule into .vscode/settings.json. Returns a report line."""
    path = target / ".vscode" / "settings.json"
    manual = (f"MERGE      .vscode/settings.json: add \"{AUTO_APPROVE_KEY}\": "
              f"{{{json.dumps(APPROVE_RULE)}: false}} so VS Code asks before /flow-approve records a sign-off")
    settings = {}
    if path.exists():
        try:
            settings = json.loads(path.read_text(encoding="utf-8") or "{}")
        except json.JSONDecodeError:
            return manual + " (the file has comments or is not plain JSON, so it was left unchanged)"
    rules = settings.get(AUTO_APPROVE_KEY, {}) if isinstance(settings, dict) else None
    if not isinstance(rules, dict):
        return manual
    if rules.get(APPROVE_RULE) is False:
        return None
    rules[APPROVE_RULE] = False
    settings[AUTO_APPROVE_KEY] = rules
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8")
    return "settings   .vscode/settings.json: VS Code asks before /flow-approve runs flow.py approve (commit it)"


def parse_version(text):
    match = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)", (text or "").strip())
    return tuple(int(n) for n in match.groups()) if match else None


def installed_kit(target):
    """The previous install's .flow-kit/kit.json, or None."""
    try:
        data = json.loads((target / flow.FLOW_DIR / flow.KIT_FILE).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def install_action(target, previous, allow_downgrade):
    """Describe this install relative to the previous one; exit on an unintended downgrade."""
    if previous is None:
        return ("upgrade from an unversioned install" if (target / "tools" / "flow" / "flow.py").exists()
                else "new install")
    old = previous.get("version")
    before, now = parse_version(old), parse_version(VERSION)
    if before is None:
        return f"replaces an install of unknown version {old!r}"
    if before > now:
        if not allow_downgrade:
            sys.exit(f"{target} has flow-kit {old}, newer than this checkout ({VERSION}). Install from a flow-kit "
                     f"checkout at {old} or later, or pass --allow-downgrade to install {VERSION} anyway.")
        return f"downgrade from {old}"
    return f"upgrade from {old}" if before < now else "reinstall"


def remove_stale(target, previous, files):
    """Delete kit files the previous version installed that this version does not have,
    unless they were changed after that install. Returns report lines."""
    lines = []
    for path, digest in sorted(((previous or {}).get("files") or {}).items()):
        parts = Path(path).parts
        if path in files or not path.startswith(MANAGED) or ".." in parts:
            continue
        stale = target / path
        if not stale.is_file():
            continue
        if flow.kit_file_hash(stale) != digest:
            lines.append(f"KEEP       {path}: no longer part of flow-kit but changed locally; delete it if unused")
            continue
        stale.unlink()
        lines.append(f"removed    {path} (no longer part of flow-kit)")
        parent = stale.parent
        while parent != target and parent.name not in ("skills", "tools") and not any(parent.iterdir()):
            parent.rmdir()
            parent = parent.parent
    return lines


def write_kit_record(target, platform, files):
    """Write .flow-kit/kit.json; return True if it changed."""
    path = target / flow.FLOW_DIR / flow.KIT_FILE
    text = json.dumps({"name": "flow-kit", "version": VERSION, "platform": platform, "files": files},
                      indent=2) + "\n"
    if path.is_file() and path.read_text(encoding="utf-8") == text:
        return False
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)
    return True


def main():
    parser = argparse.ArgumentParser(description="Install or upgrade flow-kit in an app repository.")
    parser.add_argument("--version", action="version", version=f"flow-kit {VERSION}")
    parser.add_argument("--platform", required=True, choices=["ios", "android"])
    parser.add_argument("target", help="path to the app repository root")
    parser.add_argument("--force", action="store_true", help="overwrite .github/copilot-instructions.md")
    parser.add_argument("--allow-downgrade", action="store_true",
                        help="install even though the repo records a newer flow-kit version")
    parser.add_argument("--design-repo", metavar="URL")
    parser.add_argument("--design-subpath", metavar="PATH")
    parser.add_argument("--design-branch", metavar="BRANCH")
    parser.add_argument("--basic-design-subpath", metavar="PATH")
    parser.add_argument("--basic-design-doc", metavar="PATH")
    parser.add_argument("--check-design", action="store_true")
    args = parser.parse_args()

    if parse_version(VERSION) is None:
        sys.exit(f"VERSION must be MAJOR.MINOR.PATCH, not {VERSION!r}.")
    target = Path(args.target).expanduser().resolve()
    if not target.is_dir():
        sys.exit(f"Target folder not found: {target}")
    if args.design_repo is not None:
        try:
            flow.design_docs.check_url(args.design_repo)
        except flow.design_docs.DesignError as exc:
            sys.exit(f"Design repo: {exc.message}")
    previous = installed_kit(target)
    action = install_action(target, previous, args.allow_downgrade)
    config_path = target / flow.FLOW_DIR / flow.design_docs.CONFIG_FILE
    try:
        existing_config = flow.design_docs.load_config(config_path.parent)
        basic_doc = args.basic_design_doc or existing_config["basic_design_docs"]["path"]
        if (args.design_repo or existing_config["repo"]) and not basic_doc:
            sys.exit("A project Basic Design Document is required. Pass --basic-design-doc <path> "
                     "during installation or configure one with design-config.")
        if args.basic_design_doc is not None:
            flow.design_docs.check_doc_path(args.basic_design_doc)
    except flow.design_docs.DesignError as exc:
        sys.exit(f"Design repo: {exc.message}")
    report = []
    if previous and previous.get("platform") not in (None, args.platform):
        report.append(f"WARNING    .flow-kit/kit.json records platform {previous['platform']}; "
                      f"installing {args.platform}")

    # Skills
    skills_src = KIT / "kit" / ".github" / "skills"
    skills_dst = target / ".github" / "skills"
    skills_dst.mkdir(parents=True, exist_ok=True)
    for skill in sorted(skills_src.iterdir()):
        if skill.is_dir():
            dst = skills_dst / skill.name
            if dst.exists():
                shutil.rmtree(dst)
            shutil.copytree(skill, dst)
            report.append(f"skill      .github/skills/{skill.name}/")

    tools = target / "tools" / "flow"
    tools.mkdir(parents=True, exist_ok=True)
    for name in TOOLS:
        shutil.copy2(KIT / "kit" / "tools" / "flow" / name, tools / name)
        report.append(f"script     tools/flow/{name}")
    shutil.copy2(KIT / "VERSION", tools / "VERSION")
    report.append(f"version    tools/flow/VERSION  ({VERSION})")

    installed = [f for skill in sorted(skills_src.iterdir()) if skill.is_dir()
                 for f in sorted((skills_dst / skill.name).rglob("*")) if f.is_file()]
    installed += [tools / name for name in (*TOOLS, "VERSION")]
    files = {f.relative_to(target).as_posix(): flow.kit_file_hash(f) for f in installed}
    report += remove_stale(target, previous, files)

    # Instructions
    platform_dir = KIT / "platform" / args.platform
    instructions_dst = target / ".github" / "copilot-instructions.md"
    if instructions_dst.exists() and not args.force:
        side = target / ".github" / "copilot-instructions.flow.md"
        shutil.copy2(platform_dir / "copilot-instructions.md", side)
        report.append("MERGE      .github/copilot-instructions.md exists: kit version written to "
                      ".github/copilot-instructions.flow.md; merge it in, then delete it")
    else:
        shutil.copy2(platform_dir / "copilot-instructions.md", instructions_dst)
        report.append("rules      .github/copilot-instructions.md  (fill in every <FILL>)")
    rules = RULES_FILE[args.platform]
    rules_dst = target / ".github" / "instructions" / rules
    rules_dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(platform_dir / rules, rules_dst)
    report.append(f"rules      .github/instructions/{rules}")

    confirm_rule = require_approve_confirmation(target)
    if confirm_rule:
        report.append(confirm_rule)

    # .flow-kit/ layout and design-docs config, written by the installed helper so both agree
    def run_flow(*command):
        run = subprocess.run([sys.executable, str(tools / "flow.py"), *command], cwd=target,
                             capture_output=True, text=True)
        try:
            return json.loads(run.stdout)
        except json.JSONDecodeError:
            sys.exit(f"flow.py {command[0]} failed:\n{run.stderr or run.stdout}")

    init = run_flow("init")
    if write_kit_record(target, args.platform, files):
        report.append(f"version    .flow-kit/kit.json: flow-kit {VERSION}, {args.platform}, {len(files)} files  (commit it)")
    for path in init["written"]:
        report.append(f"records    {path}")
    report += [f"WARNING    {warning}" for warning in init["warnings"]]

    config_args = []
    if args.design_repo is not None:
        config_args += ["--repo", args.design_repo]
    if args.design_subpath is not None:
        config_args += ["--subpath", args.design_subpath]
    if args.design_branch is not None:
        config_args += ["--branch", args.design_branch]
    if args.basic_design_subpath is not None:
        config_args += ["--basic-design-subpath", args.basic_design_subpath]
    if args.basic_design_doc is not None:
        config_args += ["--basic-design-doc", args.basic_design_doc]
    design = run_flow("design-config", *config_args)
    if not design["ok"]:
        sys.exit(f"Design repo: {design['error']}")
    if design["repo"]:
        basic = design["basic_design_docs"]
        report.append(f"design     {design['repo']} (shared TDD/BDD branch {design['branch']}"
                      + (f", search {design['subpath']}/" if design["subpath"] else "")
                      + "; BDD"
                      + (f", search {basic['subpath']}/" if basic["subpath"] else "")
                      + (f", project BDD {basic['path']}" if basic["path"] else "") + ")"
                      + ("  (commit .flow-kit/config.json)" if design["written"] else ""))
        if args.check_design:
            check = run_flow("design-sync")
            report.append(f"design     {check['branch']} is at {check['latest_main'][:12]} "
                          f"(TDD and BDD): access OK"
                          if check["ok"] and
                          not check["offline"] else
                          f"WARNING    design repo check failed: {check.get('error') or check['warnings'][0]} "
                          f"{check.get('next_step', '')}".rstrip())
    else:
        report.append("TODO       configure the design-docs repo: python3 tools/flow/flow.py design-config "
                      "--repo <URL> (or re-run install.py with --design-repo)")

    print(f"flow-kit {VERSION} installed for {args.platform} into {target} ({action})\n")
    print("\n".join(report))
    print("\nNext: fill the <FILL> markers in .github/copilot-instructions.md and"
          f"\n.github/instructions/{rules}, reload VS Code, then type / in Copilot Chat"
          "\n(agent mode) and check the nine flow-* commands appear.")


if __name__ == "__main__":
    main()
