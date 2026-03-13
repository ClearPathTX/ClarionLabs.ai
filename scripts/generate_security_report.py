#!/usr/bin/env python3
"""
Security Penetration Test — Compliance Report Generator

Reads JUnit XML output from pytest and generates a standalone HTML report
suitable for compliance audits (SOC 2, HIPAA, etc.).

Usage:
    # Run tests with JUnit output, then generate report
    pytest tests/test_security_penetration.py --junitxml=security-report.xml
    python scripts/generate_security_report.py

    # Or specify paths explicitly
    python scripts/generate_security_report.py \
        --input security-report.xml \
        --output security-report.html
"""
import argparse
import os
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timezone


# OWASP category mapping — maps test class names to OWASP Top 10 categories
OWASP_MAP = {
    "TestSQLInjection": ("A03:2021", "Injection"),
    "TestXSSInjection": ("A03:2021", "Injection"),
    "TestCSRFProtection": ("A01:2021", "Broken Access Control"),
    "TestJWTManipulation": ("A07:2021", "Identification and Authentication Failures"),
    "TestAuthorizationBypass": ("A01:2021", "Broken Access Control"),
    "TestIDOR": ("A01:2021", "Broken Access Control"),
    "TestRateLimiting": ("A07:2021", "Identification and Authentication Failures"),
    "TestSSRF": ("A10:2021", "Server-Side Request Forgery"),
    "TestMassAssignment": ("A04:2021", "Insecure Design"),
    "TestTokenRevocation": ("A07:2021", "Identification and Authentication Failures"),
    "TestPasswordStrength": ("A07:2021", "Identification and Authentication Failures"),
    "TestSessionFixation": ("A07:2021", "Identification and Authentication Failures"),
    "TestInformationLeakage": ("A05:2021", "Security Misconfiguration"),
    "TestPathTraversal": ("A01:2021", "Broken Access Control"),
    "TestSecurityAntiPatterns": ("A05:2021", "Security Misconfiguration"),
    "TestInputValidation": ("A03:2021", "Injection"),
    "TestCRMIDOR": ("A01:2021", "Broken Access Control"),
    "TestConversationIDOR": ("A01:2021", "Broken Access Control"),
    "TestMessengerIDOR": ("A01:2021", "Broken Access Control"),
    "TestCRMSearchInjection": ("A03:2021", "Injection"),
    "TestConversationSearchInjection": ("A03:2021", "Injection"),
    "TestWebhookAuth": ("A07:2021", "Identification and Authentication Failures"),
}


def parse_junit_xml(path: str) -> dict:
    """Parse JUnit XML and return structured test results."""
    tree = ET.parse(path)
    root = tree.getroot()

    # Handle both <testsuites><testsuite>... and <testsuite>... formats
    if root.tag == "testsuites":
        suite = root.find("testsuite")
    else:
        suite = root

    results = {
        "total": int(suite.get("tests", 0)),
        "failures": int(suite.get("failures", 0)),
        "errors": int(suite.get("errors", 0)),
        "skipped": int(suite.get("skipped", 0)),
        "time": float(suite.get("time", 0)),
        "timestamp": suite.get("timestamp", datetime.now(timezone.utc).isoformat()),
        "test_cases": [],
    }

    for tc in suite.findall("testcase"):
        classname = tc.get("classname", "")
        # Extract the test class name (last dotted component before the test method)
        class_parts = classname.split(".")
        test_class = class_parts[-1] if class_parts else "Unknown"

        failure = tc.find("failure")
        error = tc.find("error")
        skipped = tc.find("skipped")

        if failure is not None:
            status = "FAIL"
            message = failure.get("message", "")
            detail = failure.text or ""
        elif error is not None:
            status = "ERROR"
            message = error.get("message", "")
            detail = error.text or ""
        elif skipped is not None:
            status = "SKIP"
            message = skipped.get("message", "")
            detail = ""
        else:
            status = "PASS"
            message = ""
            detail = ""

        owasp_id, owasp_name = OWASP_MAP.get(test_class, ("—", "Other"))

        results["test_cases"].append({
            "name": tc.get("name", "unknown"),
            "class": test_class,
            "time": float(tc.get("time", 0)),
            "status": status,
            "message": message,
            "detail": detail,
            "owasp_id": owasp_id,
            "owasp_name": owasp_name,
        })

    return results


def _esc(text: str) -> str:
    """HTML-escape a string."""
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def generate_html(results: dict) -> str:
    """Generate a standalone HTML compliance report."""
    passed = results["total"] - results["failures"] - results["errors"] - results["skipped"]
    pass_rate = (passed / max(results["total"], 1)) * 100
    status_class = "pass" if results["failures"] == 0 and results["errors"] == 0 else "fail"
    overall = "PASS" if status_class == "pass" else "FAIL"

    # Group by OWASP category
    owasp_groups: dict[str, list] = {}
    for tc in results["test_cases"]:
        key = f"{tc['owasp_id']} — {tc['owasp_name']}"
        owasp_groups.setdefault(key, []).append(tc)

    # Build OWASP summary rows
    owasp_summary_rows = ""
    for category, tests in sorted(owasp_groups.items()):
        cat_passed = sum(1 for t in tests if t["status"] == "PASS")
        cat_failed = sum(1 for t in tests if t["status"] in ("FAIL", "ERROR"))
        cat_skipped = sum(1 for t in tests if t["status"] == "SKIP")
        cat_total = len(tests)
        cat_status_class = "pass" if cat_failed == 0 else "fail"
        cat_status = "PASS" if cat_failed == 0 else f"{cat_failed} FINDING(S)"
        owasp_summary_rows += f"""
        <tr>
            <td>{_esc(category)}</td>
            <td>{cat_total}</td>
            <td>{cat_passed}</td>
            <td>{cat_failed}</td>
            <td>{cat_skipped}</td>
            <td class="{cat_status_class}">{cat_status}</td>
        </tr>"""

    # Build detailed test rows grouped by OWASP category
    detailed_sections = ""
    for category, tests in sorted(owasp_groups.items()):
        rows = ""
        for tc in tests:
            sc = {"PASS": "pass", "FAIL": "fail", "ERROR": "fail", "SKIP": "skip"}[tc["status"]]
            msg = _esc(tc["message"][:200]) if tc["message"] else "—"
            rows += f"""
            <tr>
                <td class="{sc}">{tc['status']}</td>
                <td>{_esc(tc['class'])}</td>
                <td>{_esc(tc['name'])}</td>
                <td>{tc['time']:.3f}s</td>
                <td class="message">{msg}</td>
            </tr>"""

        detailed_sections += f"""
        <h3>{_esc(category)}</h3>
        <table>
            <thead>
                <tr>
                    <th width="70">Status</th>
                    <th width="180">Test Class</th>
                    <th>Test Name</th>
                    <th width="70">Time</th>
                    <th>Details</th>
                </tr>
            </thead>
            <tbody>{rows}
            </tbody>
        </table>"""

    # Build findings section (failed tests only)
    findings_section = ""
    failed_tests = [tc for tc in results["test_cases"] if tc["status"] in ("FAIL", "ERROR")]
    if failed_tests:
        finding_rows = ""
        for i, tc in enumerate(failed_tests, 1):
            severity = "CRITICAL" if "bypass" in tc["name"].lower() or "escalation" in tc["name"].lower() else "HIGH"
            finding_rows += f"""
            <tr>
                <td>F-{i:03d}</td>
                <td class="fail">{severity}</td>
                <td>{_esc(tc['owasp_id'])}</td>
                <td>{_esc(tc['name'])}</td>
                <td class="message">{_esc(tc['message'][:300])}</td>
            </tr>"""

        findings_section = f"""
        <h2>Findings</h2>
        <table>
            <thead>
                <tr>
                    <th width="60">ID</th>
                    <th width="80">Severity</th>
                    <th width="100">OWASP</th>
                    <th>Test</th>
                    <th>Description</th>
                </tr>
            </thead>
            <tbody>{finding_rows}
            </tbody>
        </table>"""
    else:
        findings_section = """
        <h2>Findings</h2>
        <p class="no-findings">No critical or high severity findings detected.</p>"""

    timestamp = results["timestamp"]
    try:
        dt = datetime.fromisoformat(timestamp.replace("T", " ").split("+")[0])
        formatted_date = dt.strftime("%B %d, %Y at %H:%M UTC")
    except Exception:
        formatted_date = timestamp

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Security Penetration Test Report — ClarionLabs.ai</title>
    <style>
        * {{ margin: 0; padding: 0; box-sizing: border-box; }}
        body {{
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
            color: #1a1a2e; background: #f8f9fa; padding: 40px 20px;
        }}
        .container {{ max-width: 1100px; margin: 0 auto; }}
        h1 {{ font-size: 24px; margin-bottom: 4px; }}
        h2 {{ font-size: 18px; margin: 32px 0 12px; border-bottom: 2px solid #dee2e6; padding-bottom: 6px; }}
        h3 {{ font-size: 15px; margin: 24px 0 8px; color: #495057; }}
        .subtitle {{ color: #6c757d; font-size: 14px; margin-bottom: 24px; }}
        .header {{ display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 24px; }}
        .overall-badge {{
            font-size: 18px; font-weight: 700; padding: 8px 24px; border-radius: 6px;
        }}
        .overall-badge.pass {{ background: #d4edda; color: #155724; }}
        .overall-badge.fail {{ background: #f8d7da; color: #721c24; }}
        .metrics {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(140px, 1fr)); gap: 12px; margin-bottom: 24px; }}
        .metric {{
            background: #fff; border: 1px solid #dee2e6; border-radius: 8px;
            padding: 16px; text-align: center;
        }}
        .metric .value {{ font-size: 28px; font-weight: 700; }}
        .metric .label {{ font-size: 12px; color: #6c757d; text-transform: uppercase; letter-spacing: 0.5px; }}
        .metric .value.pass {{ color: #28a745; }}
        .metric .value.fail {{ color: #dc3545; }}
        table {{ width: 100%; border-collapse: collapse; margin-bottom: 16px; font-size: 13px; background: #fff; }}
        th {{ background: #343a40; color: #fff; padding: 8px 10px; text-align: left; font-weight: 600; }}
        td {{ padding: 6px 10px; border-bottom: 1px solid #e9ecef; vertical-align: top; }}
        tr:hover {{ background: #f1f3f5; }}
        .pass {{ color: #28a745; font-weight: 600; }}
        .fail {{ color: #dc3545; font-weight: 600; }}
        .skip {{ color: #ffc107; font-weight: 600; }}
        .message {{ font-size: 12px; color: #6c757d; max-width: 400px; word-break: break-word; }}
        .no-findings {{
            background: #d4edda; color: #155724; padding: 16px; border-radius: 6px;
            font-weight: 600; text-align: center;
        }}
        .footer {{ margin-top: 40px; padding-top: 16px; border-top: 1px solid #dee2e6; font-size: 12px; color: #adb5bd; }}
        @media print {{
            body {{ padding: 20px; }}
            .metric {{ border: 1px solid #ccc; }}
        }}
    </style>
</head>
<body>
<div class="container">
    <div class="header">
        <div>
            <h1>Security Penetration Test Report</h1>
            <div class="subtitle">ClarionLabs.ai &mdash; {formatted_date}</div>
        </div>
        <div class="overall-badge {status_class}">{overall}</div>
    </div>

    <div class="metrics">
        <div class="metric">
            <div class="value">{results['total']}</div>
            <div class="label">Total Tests</div>
        </div>
        <div class="metric">
            <div class="value pass">{passed}</div>
            <div class="label">Passed</div>
        </div>
        <div class="metric">
            <div class="value fail">{results['failures'] + results['errors']}</div>
            <div class="label">Failed</div>
        </div>
        <div class="metric">
            <div class="value">{results['skipped']}</div>
            <div class="label">Skipped / XFail</div>
        </div>
        <div class="metric">
            <div class="value">{pass_rate:.0f}%</div>
            <div class="label">Pass Rate</div>
        </div>
        <div class="metric">
            <div class="value">{results['time']:.1f}s</div>
            <div class="label">Duration</div>
        </div>
    </div>

    {findings_section}

    <h2>OWASP Top 10 Coverage</h2>
    <table>
        <thead>
            <tr>
                <th>Category</th>
                <th width="60">Tests</th>
                <th width="60">Pass</th>
                <th width="60">Fail</th>
                <th width="60">Skip</th>
                <th width="100">Status</th>
            </tr>
        </thead>
        <tbody>{owasp_summary_rows}
        </tbody>
    </table>

    <h2>Detailed Results</h2>
    {detailed_sections}

    <div class="footer">
        <p>Generated by ClarionLabs.ai Security Penetration Test Suite
        &mdash; {formatted_date}</p>
        <p>Report covers OWASP Top 10 (2021) vulnerability categories.
        Tests use SQLite in-memory database with mocked external services.</p>
    </div>
</div>
</body>
</html>"""


def main():
    parser = argparse.ArgumentParser(description="Generate security compliance HTML report")
    parser.add_argument(
        "--input", "-i",
        default="security-report.xml",
        help="Path to JUnit XML input (default: security-report.xml)",
    )
    parser.add_argument(
        "--output", "-o",
        default="security-report.html",
        help="Path to HTML output (default: security-report.html)",
    )
    args = parser.parse_args()

    if not os.path.exists(args.input):
        print(f"Error: Input file not found: {args.input}")
        print("Run: pytest tests/test_security_penetration.py --junitxml=security-report.xml")
        sys.exit(1)

    results = parse_junit_xml(args.input)
    html = generate_html(results)

    with open(args.output, "w", encoding="utf-8") as f:
        f.write(html)

    passed = results["total"] - results["failures"] - results["errors"] - results["skipped"]
    status = "PASS" if results["failures"] == 0 and results["errors"] == 0 else "FAIL"
    print(f"Report: {args.output}")
    print(f"Result: {status} — {passed}/{results['total']} passed, "
          f"{results['failures']} failed, {results['skipped']} skipped")

    if results["failures"] > 0 or results["errors"] > 0:
        sys.exit(1)


if __name__ == "__main__":
    main()
