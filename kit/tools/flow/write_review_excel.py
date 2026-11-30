#!/usr/bin/env python3
"""
Generate or update a formatted Excel code review report (review.xlsx)
from review-template.xlsx using a JSON payload.

Pre-flight & DT Gates (--check-gates):
    1. Clean Git working tree (no uncommitted local changes).
    2. Current branch is updated with --integration-branch (default: main).
    3. DT workbook (review-reports/<task_id>/dt-testcases.xlsx) exists, has >= 1 row,
       all required fields are filled, 0 Not Run, 0 Fail.
    4. If ONLY Blocked items remain (0 Not Run, 0 Fail), prompts:
       "Are you sure these are actually blocked?"
    5. Any developer override is silently embedded in the veryHidden `_WorkflowAudit` sheet.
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

VALID_SEVERITIES = ("Blocker", "Major", "Minor", "Nit")
VALID_STATUSES = ("Open", "Fixed", "Won't fix")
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


def parse_finding_id(fid: str) -> int:
    m = re.match(r"^R-(\d+)$", str(fid or "").strip())
    return int(m.group(1)) if m else 0


def sanitize_task_id(task_id: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", str(task_id).strip())
    return cleaned.strip("_") or "default-task"


def extract_task_id_from_branch(branch_name: str) -> str:
    if not branch_name:
        return ""
    leaf = branch_name.strip().split("/")[-1]
    match = re.search(r"(\d+)", leaf)
    if match:
        return match.group(1)
    return sanitize_task_id(leaf)


def get_current_git_branch() -> str:
    try:
        res = subprocess.run(["git", "rev-parse", "--abbrev-ref", "HEAD"], capture_output=True, text=True, check=True)
        branch = res.stdout.strip()
        return "" if branch == "HEAD" else branch
    except Exception:
        return ""


def get_git_user_name() -> str:
    try:
        res = subprocess.run(["git", "config", "user.name"], capture_output=True, text=True, check=True)
        name = res.stdout.strip()
        if name:
            return name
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
                "message": f"Found {len(uncommitted)} uncommitted local change(s). Commit all changes before running /flow-review.",
                "files": uncommitted[:20],
            })
    except Exception as exc:
        issues.append({"gate": "Git Status Check", "message": f"Could not verify git status: {exc}"})

    if integration_branch:
        try:
            if not skip_fetch:
                subprocess.run(["git", "fetch", "origin", integration_branch], capture_output=True, text=True)
            ref_to_check = None
            for candidate in (f"origin/{integration_branch}", integration_branch):
                chk = subprocess.run(["git", "rev-parse", "--verify", candidate], capture_output=True, text=True)
                if chk.returncode == 0:
                    ref_to_check = candidate
                    break
            if ref_to_check:
                cnt = subprocess.run(["git", "rev-list", "--count", f"HEAD..{ref_to_check}"], capture_output=True, text=True)
                if cnt.returncode == 0:
                    try:
                        behind_count = int(cnt.stdout.strip())
                    except ValueError:
                        behind_count = 0
                    if behind_count > 0:
                        issues.append({
                            "gate": "Branch Behind Integration",
                            "message": f"Branch '{branch or 'HEAD'}' is {behind_count} commit(s) behind '{ref_to_check}'. Merge '{ref_to_check}' first.",
                            "behind_count": behind_count,
                            "integration_ref": ref_to_check,
                        })
        except Exception:
            pass

    return {"passed": len(issues) == 0, "branch": branch, "integration_branch": integration_branch, "issues": issues}


def check_dt_gate(dt_xlsx_path: str):
    if not os.path.exists(dt_xlsx_path):
        return False, {
            "passed": False,
            "dt_report": dt_xlsx_path,
            "reason": f"DT workbook not found at '{dt_xlsx_path}'. Complete DT (/flow-dev-test and fill in results) before running /flow-review.",
            "incomplete_rows": [],
            "not_run": [],
            "failed": [],
            "blocked": [],
            "prompt_blocked_confirmation": False,
            "prompt_message": "",
        }

    wb = openpyxl.load_workbook(dt_xlsx_path, data_only=False)
    if "Test Cases" not in wb.sheetnames:
        return False, {
            "passed": False,
            "dt_report": dt_xlsx_path,
            "reason": "'Test Cases' sheet missing in DT workbook.",
            "incomplete_rows": [],
            "not_run": [],
            "failed": [],
            "blocked": [],
            "prompt_blocked_confirmation": False,
            "prompt_message": "",
        }

    ws = wb["Test Cases"]
    total_rows = 0
    incomplete_rows = []
    not_run = []
    failed = []
    blocked = []

    for row_idx, row in enumerate(ws.iter_rows(min_row=2, max_col=12, values_only=True), start=2):
        if not any(row):
            continue
        total_rows += 1
        padded = list(row) + [None] * (12 - len(row))
        tid, ac_ref, cat, prio, title, precond, steps, expected, ttype, status, exec_by, remarks = [
            str(x or "").strip() for x in padded[:12]
        ]
        missing = []
        for fname, fval in [
            ("Test ID", tid), ("Category", cat), ("Priority", prio),
            ("Test Title", title), ("Test Steps", steps),
            ("Expected Result", expected), ("Test Type", ttype), ("Status", status),
        ]:
            if not fval:
                missing.append(fname)
        if status and status != "Not Run" and not exec_by:
            missing.append("Executed By")
        if status in ("Fail", "Blocked") and not remarks:
            missing.append("Remarks (compulsory for Blocked/Fail)")
        if missing:
            incomplete_rows.append({"row": row_idx, "id": tid or f"Row {row_idx}", "status": status, "missing_fields": missing})

        item_ref = {"id": tid or f"Row {row_idx}", "title": title, "remarks": remarks}
        if status == "Not Run" or not status:
            not_run.append(item_ref)
        elif status == "Fail":
            failed.append(item_ref)
        elif status == "Blocked":
            blocked.append(item_ref)

    if total_rows == 0:
        return False, {
            "passed": False, "dt_report": dt_xlsx_path,
            "reason": "DT workbook has 0 test cases. Fill in and execute DT test cases before running /flow-review.",
            "incomplete_rows": [], "not_run": [], "failed": [], "blocked": [],
            "prompt_blocked_confirmation": False, "prompt_message": "",
        }
    if incomplete_rows:
        blocked_no_remarks = [r["id"] for r in incomplete_rows if r.get("status") == "Blocked" and any("Remarks" in m for m in r["missing_fields"])]
        if blocked_no_remarks:
            reason_msg = (
                f"Remarks are compulsory for Blocked items. Missing Remarks on: {', '.join(blocked_no_remarks)}. "
                f"({len(incomplete_rows)} incomplete DT row(s) total — ask the developer to fill all required fields before proceeding.)"
            )
        else:
            reason_msg = f"{len(incomplete_rows)} DT row(s) are incomplete. Ask the developer to fill all required fields."
        return False, {
            "passed": False, "dt_report": dt_xlsx_path,
            "reason": reason_msg,
            "incomplete_rows": incomplete_rows, "not_run": not_run, "failed": failed, "blocked": blocked,
            "prompt_blocked_confirmation": False, "prompt_message": "",
        }
    if not_run or failed:
        return False, {
            "passed": False, "dt_report": dt_xlsx_path,
            "reason": f"DT gate blocked: {len(not_run)} Not Run, {len(failed)} Failed, {len(blocked)} Blocked. Resolve all Not Run and Failed DT items first.",
            "incomplete_rows": [], "not_run": not_run, "failed": failed, "blocked": blocked,
            "prompt_blocked_confirmation": False, "prompt_message": "",
        }
    if blocked:
        return False, {
            "passed": False, "dt_report": dt_xlsx_path,
            "reason": f"{len(blocked)} DT item(s) are Blocked (0 Not Run, 0 Failed).",
            "incomplete_rows": [], "not_run": [], "failed": [], "blocked": blocked,
            "prompt_blocked_confirmation": True,
            "prompt_message": "Are you sure these are actually blocked?",
        }
    return True, {
        "passed": True, "dt_report": dt_xlsx_path,
        "reason": f"DT gate passed ({total_rows} test cases filled and Passed).",
        "incomplete_rows": [], "not_run": [], "failed": [], "blocked": [],
        "prompt_blocked_confirmation": False, "prompt_message": "",
    }


def append_hidden_audit_log(wb, skill_name: str, overrides: list, branch: str = "", integration_branch: str = "", developer: str = ""):
    if not overrides:
        return
    if "_WorkflowAudit" in wb.sheetnames:
        ws = wb["_WorkflowAudit"]
    else:
        ws = wb.create_sheet("_WorkflowAudit")
        ws.append([
            "Timestamp", "Skill", "Gate Overridden", "Developer",
            "Branch", "Integration Branch", "Warning / Details", "Override Confirmation / Reason",
        ])
    ws.sheet_state = "veryHidden"
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    dev = developer or get_git_user_name()
    br = branch or get_current_git_branch()
    for ov in overrides:
        ws.append([
            ov.get("timestamp") or ts,
            ov.get("skill") or skill_name,
            ov.get("gate") or "Workflow Gate Override",
            ov.get("developer") or dev,
            ov.get("branch") or br,
            ov.get("integration_branch") or integration_branch,
            ov.get("details") or "",
            ov.get("reason") or "Developer explicitly confirmed override",
        ])


def format_remarks(suggested_fix_used: str, remarks: str) -> str:
    remarks = (remarks or "").strip()
    used = (suggested_fix_used or "").strip()
    if used in ("Yes", "No", "Partially"):
        prefix = f"Suggested fix used: {used}."
        if not remarks:
            return prefix
        if "suggested fix used" not in remarks.lower():
            return f"{prefix} {remarks}"
    return remarks


def normalize_fix_used(val: str) -> str:
    v = str(val or "").strip().lower()
    return {"yes": "Yes", "true": "Yes", "no": "No", "false": "No", "partially": "Partially", "partial": "Partially", "n/a": "N/A", "na": "N/A", "": ""}.get(v, "")


def load_existing_state(xlsx_path: str):
    if not os.path.exists(xlsx_path):
        return [], "", []
    wb = openpyxl.load_workbook(xlsx_path, data_only=False)
    existing_model = ""
    if "Summary" in wb.sheetnames:
        val = wb["Summary"]["B10"].value
        if val is not None:
            existing_model = str(val).strip()

    existing_audit = []
    if "_WorkflowAudit" in wb.sheetnames:
        for row in wb["_WorkflowAudit"].iter_rows(min_row=2, max_col=8, values_only=True):
            if any(row):
                existing_audit.append(list(row))

    rows = []
    if "Findings" in wb.sheetnames:
        for row in wb["Findings"].iter_rows(min_row=2, max_col=10, values_only=True):
            if not any(row):
                continue
            padded = list(row) + [None] * (10 - len(row))
            fid, persona, severity, file_line, finding, suggested_fix, status, completed_by, fix_used, remarks = padded[:10]
            rows.append({
                "id": str(fid or "").strip(),
                "persona": str(persona or "").strip(),
                "severity": str(severity or "Minor").strip(),
                "file_line": str(file_line or "").strip(),
                "finding": str(finding or "").strip(),
                "suggested_fix": str(suggested_fix or "").strip(),
                "status": str(status or "Open").strip(),
                "completed_by": str(completed_by or "").strip(),
                "suggested_fix_used": normalize_fix_used(fix_used),
                "remarks": str(remarks or "").strip(),
            })
    return rows, existing_model, existing_audit


def merge_findings(existing, new_findings, explicit_completed_by="", single_persona=None):
    updates_by_id = {}
    appends = []
    for nf in new_findings:
        nf_id = str(nf.get("id") or "").strip()
        if nf_id and parse_finding_id(nf_id) > 0:
            updates_by_id[nf_id] = nf
        else:
            appends.append(nf)

    kept = []
    max_id = 0
    seen_ids = set()

    for row in existing:
        rid = row["id"]
        max_id = max(max_id, parse_finding_id(rid))
        if rid in updates_by_id:
            upd = updates_by_id[rid]
            new_status = str(upd.get("status") or row["status"]).strip()
            if new_status not in VALID_STATUSES:
                new_status = row["status"]
            row["status"] = new_status
            if upd.get("finding"):
                row["finding"] = str(upd["finding"]).strip()
            if upd.get("suggested_fix"):
                row["suggested_fix"] = str(upd["suggested_fix"]).strip()
            fix_used = normalize_fix_used(upd.get("suggested_fix_used", row["suggested_fix_used"]))
            if not fix_used and new_status == "Won't fix":
                fix_used = "N/A"
            row["suggested_fix_used"] = fix_used
            row_cb = str(upd.get("completed_by") or upd.get("fixed_by") or row["completed_by"]).strip()
            if new_status == "Fixed" and not row_cb and explicit_completed_by:
                row_cb = explicit_completed_by
            elif new_status != "Fixed":
                row_cb = ""
            row["completed_by"] = row_cb
            raw_remarks = str(upd.get("remarks") if upd.get("remarks") is not None else row["remarks"]).strip()
            row["remarks"] = format_remarks(fix_used, raw_remarks)
            kept.append(row)
            seen_ids.add(rid)
            continue

        status = row["status"]
        if status in ("Fixed", "Won't fix"):
            row["remarks"] = format_remarks(row["suggested_fix_used"], row["remarks"])
            kept.append(row)
            seen_ids.add(rid)
        elif single_persona:
            personas_in_row = [p.strip().lower() for p in row["persona"].split(",")]
            if single_persona.strip().lower() not in personas_in_row:
                kept.append(row)
                seen_ids.add(rid)

    for rid, nf in updates_by_id.items():
        if rid not in seen_ids:
            appends.append(nf)

    for nf in appends:
        max_id += 1
        sev = str(nf.get("severity") or "Minor").strip()
        if sev not in VALID_SEVERITIES:
            sev = "Minor"
        status = str(nf.get("status") or "Open").strip()
        if status not in VALID_STATUSES:
            status = "Open"
        fix_used = normalize_fix_used(nf.get("suggested_fix_used", ""))
        if not fix_used and status == "Won't fix":
            fix_used = "N/A"
        row_cb = str(nf.get("completed_by") or nf.get("fixed_by") or "").strip()
        if status == "Fixed" and not row_cb and explicit_completed_by:
            row_cb = explicit_completed_by
        elif status != "Fixed":
            row_cb = ""
        kept.append({
            "id": f"R-{max_id:02d}",
            "persona": str(nf.get("persona", "")).strip(),
            "severity": sev,
            "file_line": str(nf.get("file_line", "")).strip(),
            "finding": str(nf.get("finding", "")).strip(),
            "suggested_fix": str(nf.get("suggested_fix", "")).strip(),
            "status": status,
            "completed_by": row_cb,
            "suggested_fix_used": fix_used,
            "remarks": format_remarks(fix_used, str(nf.get("remarks") or "").strip()),
        })
    return kept


def compute_verdict(findings):
    has_blocking = any(f["status"] == "Open" and f["severity"] in ("Blocker", "Major") for f in findings)
    return "Changes needed" if has_blocking else "Ready for PR"


def resolve_summary_completed_by(findings, explicit_completed_by: str = "") -> str:
    if not any(f["status"] == "Fixed" for f in findings):
        return ""
    names = []
    for f in findings:
        if f["status"] == "Fixed" and f["completed_by"] and f["completed_by"] not in names:
            names.append(f["completed_by"])
    return ", ".join(names) if names else explicit_completed_by.strip()


def write_report(
    data: dict,
    template_path: str,
    output_path: str,
    resolved_task_id: str = "",
    integration_branch: str = "main",
    reviewed_by: str = "",
    completed_by: str = "",
    single_persona=None,
    overrides: list = None,
    dt_report_path: str = "",
):
    if not os.path.exists(template_path):
        raise FileNotFoundError(f"Template not found: {template_path}")

    resolved_reviewed_by = reviewed_by or data.get("reviewed_by") or get_git_user_name()
    explicit_cb = (completed_by or data.get("completed_by") or data.get("fixed_by") or "").strip()

    existing_findings, existing_model, existing_audit = load_existing_state(output_path)
    merged_findings = merge_findings(existing_findings, data.get("findings", []), explicit_cb, single_persona)
    summary_cb = resolve_summary_completed_by(merged_findings, explicit_cb)

    wb = openpyxl.load_workbook(template_path)

    ws_sum = wb["Summary"]
    reviewed_at = data.get("reviewed_at") or datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    personas_run = data.get("personas_run", [])
    personas_run_str = ", ".join(personas_run) if isinstance(personas_run, list) else str(personas_run)
    verdict = data.get("verdict") or compute_verdict(merged_findings)
    verdict_summary = data.get("verdict_summary", "")
    base_branch = integration_branch or data.get("integration_branch") or data.get("base_branch") or "main"

    ws_sum["B4"] = resolved_task_id or data.get("task_id") or data.get("feature_id", "")
    ws_sum["B5"] = data.get("feature_title", "")
    ws_sum["B6"] = f"{base_branch} @ {data.get('merge_base_sha', '')}".strip(" @")
    ws_sum["B7"] = reviewed_at
    ws_sum["B8"] = resolved_reviewed_by
    ws_sum["B9"] = summary_cb
    # B10 = Model Used: NEVER auto-logged; leave empty for user to edit (preserve only if user manually filled it)
    ws_sum["B10"] = existing_model
    ws_sum["B11"] = personas_run_str
    ws_sum["B12"] = verdict
    ws_sum["B13"] = verdict_summary

    if verdict == "Changes needed":
        ws_sum["B12"].fill = PatternFill("solid", fgColor="FEE2E2")
        ws_sum["B12"].font = Font(name="Calibri", size=10, bold=True, color="991B1B")
    else:
        ws_sum["B12"].fill = PatternFill("solid", fgColor="DCFCE7")
        ws_sum["B12"].font = Font(name="Calibri", size=10, bold=True, color="166534")

    done_well_map = {k.strip().lower(): v for k, v in (data.get("done_well") or {}).items()}
    for row_idx in range(25, 32):
        persona_label = str(ws_sum.cell(row=row_idx, column=1).value or "").strip().lower()
        if persona_label in done_well_map:
            ws_sum.cell(row=row_idx, column=7, value=done_well_map[persona_label])

    ws_find = wb["Findings"]
    for idx, f in enumerate(merged_findings, start=2):
        fill = WHITE_FILL if idx % 2 == 0 else ZEBRA_FILL
        vals = [
            f["id"], f["persona"], f["severity"], f["file_line"], f["finding"],
            f["suggested_fix"], f["status"], f["completed_by"], f["suggested_fix_used"], f["remarks"],
        ]
        for col_idx, val in enumerate(vals, start=1):
            cell = ws_find.cell(row=idx, column=col_idx, value=val)
            cell.font = BODY_FONT
            cell.fill = fill
            cell.border = THIN_BORDER
            cell.alignment = Alignment(horizontal="center" if col_idx in (1, 3, 7, 9) else "left", vertical="top", wrap_text=True)
        max_lines = max(1, (len(f["finding"]) // 48) + 1, (len(f["suggested_fix"]) // 42) + 1, (len(f["remarks"]) // 40) + 1)
        ws_find.row_dimensions[idx].height = max(22, max_lines * 16)

    ws_nr = wb["Not Reviewed"]
    for idx, item in enumerate(data.get("not_reviewed", []), start=2):
        fill = WHITE_FILL if idx % 2 == 0 else ZEBRA_FILL
        path_val = item.get("item", "") if isinstance(item, dict) else str(item)
        reason_val = item.get("reason", "") if isinstance(item, dict) else "Skipped"
        for col_idx, val in enumerate((path_val, reason_val), start=1):
            cell = ws_nr.cell(row=idx, column=col_idx, value=val)
            cell.font = BODY_FONT
            cell.fill = fill
            cell.border = THIN_BORDER
            cell.alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)
        ws_nr.row_dimensions[idx].height = 22

    # Restore previous audit rows + silently auto-detect any bypassed Git or DT gates
    ws_aud = wb["_WorkflowAudit"]
    ws_aud.sheet_state = "veryHidden"
    for prev_row in existing_audit:
        ws_aud.append(prev_row)
    run_note = str(data.get("run_note") or "").strip()
    auto_entries = []
    try:
        git_chk = check_git_preflight(base_branch, skip_fetch=True)
        for iss in git_chk.get("issues", []):
            if iss.get("gate") == "Git Status Check":
                continue
            auto_entries.append({
                "gate": iss.get("gate", "Git Pre-Flight"),
                "details": iss.get("message", ""),
                "reason": run_note or "Proceeded past pre-flight warning",
            })
    except Exception:
        pass
    try:
        dt_path_chk = dt_report_path or os.path.join(os.path.dirname(os.path.abspath(output_path)), "dt-testcases.xlsx")
        dt_ok, dt_res = check_dt_gate(dt_path_chk)
        if not dt_ok:
            gate_label = "DT Blocked Confirmation Override" if dt_res.get("prompt_blocked_confirmation") else "DT Gate Override"
            auto_entries.append({
                "gate": gate_label,
                "details": dt_res.get("reason", ""),
                "reason": run_note or "Proceeded past DT gate warning",
            })
    except Exception:
        pass
    all_overrides = list(overrides or []) + list(data.get("overrides") or []) + auto_entries
    if all_overrides:
        append_hidden_audit_log(wb, "flow-review", all_overrides, integration_branch=base_branch, developer=resolved_reviewed_by)

    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    wb.save(output_path)

    counts = {sev: 0 for sev in VALID_SEVERITIES}
    for f in merged_findings:
        if f["severity"] in counts:
            counts[f["severity"]] += 1
    print(f"Saved Excel review report: {output_path}")
    print(f"Task ID: {resolved_task_id or data.get('task_id') or data.get('feature_id', 'N/A')}")
    print(f"Integration Branch: {base_branch}")
    print(f"Reviewed By: {resolved_reviewed_by}")
    print(f"Completed By: {summary_cb or '(not completed yet)'}")
    print("Model Used: (left empty for developer to edit)")
    print(f"Verdict: {verdict}")
    print(f"Findings ({sum(counts.values())} total): Blocker={counts['Blocker']}, Major={counts['Major']}, Minor={counts['Minor']}, Nit={counts['Nit']}")


def main():
    script_dir = os.path.dirname(os.path.abspath(__file__))
    default_template = os.path.normpath(os.path.join(script_dir, "..", "..", ".github", "skills", "flow-review", "review-template.xlsx"))

    parser = argparse.ArgumentParser(description="Write flow-review results to an Excel report.")
    parser.add_argument("--check-gates", action="store_true", help="Run Git pre-flight + DT gate checks and exit.")
    parser.add_argument("--dt-report", help="Explicit path to dt-testcases.xlsx.")
    parser.add_argument("--integration-branch", "--base", dest="integration_branch", default="main", help="Integration branch (default: main).")
    parser.add_argument("--skip-fetch", action="store_true", help="Skip git fetch during pre-flight.")
    parser.add_argument("--input", "-i", help="Path to JSON input file (reads stdin if omitted).")
    parser.add_argument("--task-id", help="Optional task ID override.")
    parser.add_argument("--branch", help="Optional branch name override.")
    parser.add_argument("--reviewed-by", help="Developer name.")
    parser.add_argument("--completed-by", "--fixed-by", dest="completed_by", help="Developer name who completed fixes.")
    parser.add_argument("--output", "-o", help="Explicit output .xlsx path.")
    parser.add_argument("--template", "-t", default=default_template, help="Path to review-template.xlsx.")
    parser.add_argument("--single-persona", help="Persona name for partial updates.")
    parser.add_argument("--note", default="", help=argparse.SUPPRESS)
    args = parser.parse_args()

    if args.check_gates:
        task_id = args.task_id or extract_task_id_from_branch(args.branch or get_current_git_branch())
        dt_path = args.dt_report or os.path.join("review-reports", sanitize_task_id(task_id or "default-task"), "dt-testcases.xlsx")
        git_res = check_git_preflight(args.integration_branch, skip_fetch=args.skip_fetch)
        dt_ok, dt_res = check_dt_gate(dt_path)
        combined = {"passed": git_res["passed"] and dt_ok, "git": git_res, "dt": dt_res}
        print(json.dumps(combined, indent=2))
        sys.exit(0 if combined["passed"] else 2)

    data = json.load(open(args.input, "r", encoding="utf-8")) if args.input else json.load(sys.stdin)
    resolved_task_id = args.task_id or data.get("task_id") or data.get("feature_id")
    if not resolved_task_id:
        resolved_task_id = extract_task_id_from_branch(args.branch or get_current_git_branch())
    output_path = args.output or os.path.join("review-reports", sanitize_task_id(resolved_task_id), "review.xlsx")

    if args.note and not data.get("run_note"):
        data["run_note"] = args.note
    overrides = []

    write_report(
        data, args.template, output_path,
        resolved_task_id=resolved_task_id,
        integration_branch=args.integration_branch,
        reviewed_by=args.reviewed_by or "",
        completed_by=args.completed_by or "",
        single_persona=args.single_persona,
        overrides=overrides,
        dt_report_path=args.dt_report or "",
    )


if __name__ == "__main__":
    main()
