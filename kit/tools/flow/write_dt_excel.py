#!/usr/bin/env python3
"""
Generate or update a formatted Developer Test Cases (DT) Excel workbook (dt-testcases.xlsx)
from dt-template.xlsx using a JSON payload.

Key rules:
    - Fills in DT test case definitions (ID, AC Ref, Category, Priority, Title,
      Preconditions, Steps, Expected Result, Test Type).
    - Sets default Status to 'Not Run' and leaves Executed By and Remarks EMPTY
      on newly created rows so the developer executes them and records results.
    - Model Used is left EMPTY for the developer to edit manually.
    - No Automation Candidate or Suggested Test Name columns.
    - Checks Git clean tree & up-to-date with --integration-branch (default: main).
"""

import argparse
import json
import os
import re
import subprocess
import sys
from datetime import datetime

try:
    import openpyxl
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
except ImportError:
    sys.stderr.write("Error: openpyxl is required. Install it with: pip install openpyxl\n")
    sys.exit(1)

VALID_PRIORITIES = ("P0-Critical", "P1-High", "P2-Medium", "P3-Low")
BORDER_COLOR = "CBD5E1"
ZEBRA_FILL = PatternFill("solid", fgColor="F8FAFC")
WHITE_FILL = PatternFill("solid", fgColor="FFFFFF")
THIN_BORDER = Border(
    left=Side(style="thin", color=BORDER_COLOR),
    right=Side(style="thin", color=BORDER_COLOR),
    top=Side(style="thin", color=BORDER_COLOR),
    bottom=Side(style="thin", color=BORDER_COLOR),
)
BODY_FONT = Font(name="Calibri", size=10, color="0F172A")


def parse_dt_id(tid: str) -> int:
    m = re.match(r"^DT-(\d+)$", str(tid or "").strip(), re.IGNORECASE)
    return int(m.group(1)) if m else 0


def sanitize_task_id(task_id: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", str(task_id).strip())
    return cleaned.strip("_") or "default-task"


def extract_task_id_from_branch(branch_name: str) -> str:
    if not branch_name:
        return ""
    leaf = branch_name.strip().split("/")[-1]
    match = re.search(r"(\d+)", leaf)
    return match.group(1) if match else sanitize_task_id(leaf)


def get_current_git_branch() -> str:
    try:
        res = subprocess.run(["git", "rev-parse", "--abbrev-ref", "HEAD"], capture_output=True, text=True, check=True)
        b = res.stdout.strip()
        return "" if b == "HEAD" else b
    except Exception:
        return ""


def get_git_user_name() -> str:
    try:
        res = subprocess.run(["git", "config", "user.name"], capture_output=True, text=True, check=True)
        if res.stdout.strip():
            return res.stdout.strip()
    except Exception:
        pass
    return os.environ.get("USER") or os.environ.get("USERNAME") or "Unknown"


def check_git_preflight(integration_branch: str = "main", skip_fetch: bool = False):
    issues = []
    uncommitted = []
    behind_count = 0
    branch = get_current_git_branch()

    try:
        st = subprocess.run(["git", "status", "--porcelain"], capture_output=True, text=True, check=True)
        uncommitted = [line for line in st.stdout.splitlines() if line.strip()]
        if uncommitted:
            issues.append({
                "gate": "Uncommitted Local Changes",
                "message": f"Found {len(uncommitted)} uncommitted local change(s). Please commit all changes first.",
                "files": uncommitted[:20],
            })
    except Exception as exc:
        issues.append({"gate": "Git Status Check", "message": f"Could not verify git status: {exc}"})

    if integration_branch:
        if not skip_fetch:
            subprocess.run(["git", "fetch", "origin", integration_branch], capture_output=True, text=True)
        ref = None
        for cand in (f"origin/{integration_branch}", integration_branch):
            if subprocess.run(["git", "rev-parse", "--verify", cand], capture_output=True, text=True).returncode == 0:
                ref = cand
                break
        if ref:
            cnt = subprocess.run(["git", "rev-list", "--count", f"HEAD..{ref}"], capture_output=True, text=True)
            if cnt.returncode == 0 and cnt.stdout.strip().isdigit():
                behind_count = int(cnt.stdout.strip())
                if behind_count > 0:
                    issues.append({
                        "gate": "Branch Behind Integration",
                        "message": f"Branch '{branch or 'HEAD'}' is {behind_count} commit(s) behind '{ref}'. Please merge '{ref}' into your branch first.",
                        "behind_count": behind_count,
                        "integration_ref": ref,
                    })

    return {
        "passed": len(issues) == 0,
        "branch": branch,
        "integration_branch": integration_branch,
        "uncommitted_count": len(uncommitted),
        "behind_count": behind_count,
        "issues": issues,
    }


def normalize_category(val: str) -> str:
    v = str(val or "").strip().lower()
    return {
        "positive": "Positive", "happy path": "Positive",
        "negative": "Negative", "error": "Negative",
        "edge": "Edge / Boundary", "boundary": "Edge / Boundary", "edge / boundary": "Edge / Boundary", "edge/boundary": "Edge / Boundary",
        "regression": "Regression",
        "lifecycle": "Lifecycle / State", "state": "Lifecycle / State", "lifecycle / state": "Lifecycle / State", "lifecycle/state": "Lifecycle / State",
        "security": "Security / Privacy", "privacy": "Security / Privacy", "security / privacy": "Security / Privacy", "security/privacy": "Security / Privacy",
        "accessibility": "Accessibility / UI", "ui": "Accessibility / UI", "accessibility / ui": "Accessibility / UI", "accessibility/ui": "Accessibility / UI",
    }.get(v, "Positive")


def normalize_priority(val: str) -> str:
    v = str(val or "").strip().lower()
    if v in ("p0", "p0-critical", "critical", "blocker"):
        return "P0-Critical"
    if v in ("p1", "p1-high", "high", "major"):
        return "P1-High"
    if v in ("p2", "p2-medium", "medium", "minor"):
        return "P2-Medium"
    if v in ("p3", "p3-low", "low", "nit"):
        return "P3-Low"
    return "P1-High"


def normalize_test_type(val: str) -> str:
    v = str(val or "").strip().lower()
    if v in ("unit", "unit test"):
        return "Unit"
    if v in ("ui", "integration", "ui/integration", "ui / integration", "instrumented"):
        return "UI/Integration"
    if v in ("manual", "exploratory"):
        return "Manual"
    return "Unit"


def load_existing_state(xlsx_path: str):
    if not os.path.exists(xlsx_path):
        return [], ""
    wb = openpyxl.load_workbook(xlsx_path, data_only=False)
    existing_model = ""
    if "Summary" in wb.sheetnames and wb["Summary"]["B10"].value is not None:
        existing_model = str(wb["Summary"]["B10"].value).strip()

    rows = []
    if "Test Cases" in wb.sheetnames:
        for row in wb["Test Cases"].iter_rows(min_row=2, max_col=12, values_only=True):
            if not any(row):
                continue
            padded = list(row) + [None] * (12 - len(row))
            tid, ac_ref, cat, prio, title, precond, steps, expected, ttype, status, exec_by, remarks = [
                str(x or "").strip() for x in padded[:12]
            ]
            rows.append({
                "id": tid, "ac_ref": ac_ref, "category": normalize_category(cat),
                "priority": normalize_priority(prio), "title": title, "preconditions": precond,
                "steps": steps, "expected": expected, "test_type": normalize_test_type(ttype),
                "status": status, "executed_by": exec_by, "remarks": remarks,
            })
    return rows, existing_model


def merge_cases(existing, new_cases, append_only: bool = False):
    """
    Preserve already-executed rows (Pass, Fail, Blocked) on re-runs.
    For all newly added DT rows, set Status to 'Not Run' by default and leave Executed By and Remarks EMPTY
    (never auto-fill Pass/Fail/Blocked results).
    """
    kept = []
    max_id = 0
    for row in existing:
        max_id = max(max_id, parse_dt_id(row["id"]))
        if append_only or row["status"] in ("Pass", "Fail", "Blocked"):
            kept.append(row)

    for nc in new_cases:
        max_id += 1
        steps_val = nc.get("steps", "")
        if isinstance(steps_val, list):
            steps_str = "\n".join(f"{i}. {s}" for i, s in enumerate(steps_val, start=1))
        else:
            steps_str = str(steps_val or "").strip()

        kept.append({
            "id": f"DT-{max_id:02d}",
            "ac_ref": str(nc.get("ac_ref", "")).strip(),
            "category": normalize_category(nc.get("category", "Positive")),
            "priority": normalize_priority(nc.get("priority", "P1-High")),
            "title": str(nc.get("title", "")).strip(),
            "preconditions": str(nc.get("preconditions", "")).strip(),
            "steps": steps_str,
            "expected": str(nc.get("expected", "")).strip(),
            "test_type": normalize_test_type(nc.get("test_type", "Unit")),
            "status": "Not Run",
            "executed_by": "",
            "remarks": "",
        })
    return kept


def write_dt_report(
    data: dict,
    template_path: str,
    output_path: str,
    resolved_task_id: str = "",
    integration_branch: str = "main",
    created_by: str = "",
    append_only: bool = False,
):
    if not os.path.exists(template_path):
        raise FileNotFoundError(f"Template not found: {template_path}")

    resolved_created_by = created_by or data.get("created_by") or get_git_user_name()
    existing_cases, existing_model = load_existing_state(output_path)
    merged_cases = merge_cases(existing_cases, data.get("test_cases", []), append_only=append_only)

    wb = openpyxl.load_workbook(template_path)

    ws_sum = wb["Summary"]
    created_at = data.get("created_at") or datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    base_branch = integration_branch or data.get("integration_branch") or data.get("base_branch") or "main"
    platform = data.get("platform") or "Mobile"

    ws_sum["B4"] = resolved_task_id or data.get("task_id") or data.get("feature_id", "")
    ws_sum["B5"] = data.get("feature_title", "")
    ws_sum["B6"] = platform
    ws_sum["B7"] = f"{base_branch} @ {data.get('merge_base_sha', '')}".strip(" @")
    ws_sum["B8"] = created_at
    ws_sum["B9"] = resolved_created_by
    # B10 = Model Used: NEVER auto-logged; leave empty for user to edit (preserve only if user manually filled)
    ws_sum["B10"] = existing_model
    ws_sum["B11"] = data.get("scope_summary", "")

    ws_tc = wb["Test Cases"]
    center_cols = {1, 2, 4, 9, 10}
    for idx, tc in enumerate(merged_cases, start=2):
        fill = WHITE_FILL if idx % 2 == 0 else ZEBRA_FILL
        vals = [
            tc["id"], tc["ac_ref"], tc["category"], tc["priority"], tc["title"],
            tc["preconditions"], tc["steps"], tc["expected"], tc["test_type"],
            tc["status"], tc["executed_by"], tc["remarks"],
        ]
        for col_idx, val in enumerate(vals, start=1):
            cell = ws_tc.cell(row=idx, column=col_idx, value=val)
            cell.font = BODY_FONT
            cell.fill = fill
            cell.border = THIN_BORDER
            cell.alignment = Alignment(horizontal="center" if col_idx in center_cols else "left", vertical="top", wrap_text=True)

        step_lines = tc["steps"].count("\n") + 1 if tc["steps"] else 1
        max_lines = max(1, step_lines, (len(tc["steps"]) // 38) + 1, (len(tc["expected"]) // 35) + 1, (len(tc["title"]) // 30) + 1)
        ws_tc.row_dimensions[idx].height = max(24, max_lines * 16)

    ws_sc = wb["Scope & Coverage"]
    for idx, item in enumerate(data.get("scope_items", []), start=2):
        fill = WHITE_FILL if idx % 2 == 0 else ZEBRA_FILL
        area = item.get("area", "") if isinstance(item, dict) else str(item)
        cov_type = item.get("coverage_type", "Covered") if isinstance(item, dict) else "Covered"
        notes = item.get("notes", "") if isinstance(item, dict) else ""
        for col_idx, val in enumerate((area, cov_type, notes), start=1):
            cell = ws_sc.cell(row=idx, column=col_idx, value=val)
            cell.font = BODY_FONT
            cell.fill = fill
            cell.border = THIN_BORDER
            cell.alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)
        ws_sc.row_dimensions[idx].height = 22

    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    wb.save(output_path)

    prio_counts = {p: 0 for p in VALID_PRIORITIES}
    for tc in merged_cases:
        if tc["priority"] in prio_counts:
            prio_counts[tc["priority"]] += 1

    print(f"Saved Developer Test Cases Excel report: {output_path}")
    print(f"Task ID: {resolved_task_id or data.get('task_id') or data.get('feature_id', 'N/A')}")
    print(f"Platform: {platform}")
    print(f"Integration Branch: {base_branch}")
    print(f"Created By: {resolved_created_by}")
    print("Model Used: (left empty for developer to edit)")
    print(
        f"Test Cases ({len(merged_cases)} total, default Status=Not Run): "
        f"P0-Critical={prio_counts['P0-Critical']}, P1-High={prio_counts['P1-High']}, "
        f"P2-Medium={prio_counts['P2-Medium']}, P3-Low={prio_counts['P3-Low']}"
    )


def main():
    script_dir = os.path.dirname(os.path.abspath(__file__))
    default_template = os.path.normpath(os.path.join(script_dir, "..", "..", ".github", "skills", "flow-dev-test", "dt-template.xlsx"))

    parser = argparse.ArgumentParser(description="Write Developer Test Cases (DT) to an Excel report (without results).")
    parser.add_argument("--check-git", action="store_true", help="Run Git pre-flight check (clean tree + updated with integration branch).")
    parser.add_argument("--integration-branch", "--base", dest="integration_branch", default="main", help="Integration branch (default: main).")
    parser.add_argument("--skip-fetch", action="store_true", help="Skip git fetch during pre-flight.")
    parser.add_argument("--input", "-i", help="Path to JSON input file (reads stdin if omitted).")
    parser.add_argument("--task-id", help="Optional task ID override.")
    parser.add_argument("--branch", help="Optional branch name override.")
    parser.add_argument("--created-by", help="Developer name.")
    parser.add_argument("--output", "-o", help="Explicit output .xlsx path.")
    parser.add_argument("--template", "-t", default=default_template, help="Path to dt-template.xlsx.")
    parser.add_argument("--append", action="store_true", help="Append new cases while keeping all existing rows.")
    args = parser.parse_args()

    if args.check_git:
        res = check_git_preflight(args.integration_branch, skip_fetch=args.skip_fetch)
        print(json.dumps(res, indent=2))
        sys.exit(0 if res["passed"] else 2)

    data = json.load(open(args.input, "r", encoding="utf-8")) if args.input else json.load(sys.stdin)
    resolved_task_id = args.task_id or data.get("task_id") or data.get("feature_id")
    if not resolved_task_id:
        resolved_task_id = extract_task_id_from_branch(args.branch or get_current_git_branch())
    if not resolved_task_id:
        sys.stderr.write("Error: Could not determine task_id from --task-id, JSON, or Git branch.\n")
        sys.exit(1)

    output_path = args.output or os.path.join("review-reports", sanitize_task_id(resolved_task_id), "dt-testcases.xlsx")

    write_dt_report(
        data, args.template, output_path,
        resolved_task_id=resolved_task_id,
        integration_branch=args.integration_branch,
        created_by=args.created_by or "",
        append_only=args.append,
    )


if __name__ == "__main__":
    main()
