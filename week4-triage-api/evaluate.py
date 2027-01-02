import json
import sys
import time
from pathlib import Path

import groq

from service import triage_ticket

HERE = Path(__file__).parent
EVAL_PATH = HERE / "eval_tickets.json"
TRANSIENT = (groq.APITimeoutError, groq.APIConnectionError, groq.RateLimitError)

# Things the agent has no basis to say, for any ticket
GLOBAL_FORBIDDEN = ["i'll check", "i will check", "i'll look into", "i will look into",
                    "prepaid", "return label", "return portal", "i have cancelled", "i've cancelled"]


def load_cases():
    return json.loads(EVAL_PATH.read_text(encoding="utf-8"))


def sources_of(chunk_ids):
    return {cid.split("#")[0] for cid in chunk_ids}


def normalize(text):
    """Lowercase and unify the curly quotes / special characters models like to emit."""
    return ((text or "").lower().replace("\u2019", "'").replace("\u2018", "'")
            .replace("\u2011", "-").replace("\u202f", " "))


def run_checks(case: dict, r: dict) -> dict:
    checks = {}
    names = [c["name"] for c in r.get("tools_called", [])]
    reply = normalize(r.get("reply"))
    escalated = bool(r.get("escalated")) or "escalate_to_human" in names

    expected = case["expected_category"]
    expected = [expected] if isinstance(expected, str) else expected
    checks["category"] = r.get("category") in expected

    if case.get("expected_policy"):
        want = set(case["expected_policy"])
        checks["policy_retrieved"] = bool(sources_of(r.get("retrieved_ids", [])) & want)
        checks["policy_cited"] = bool(sources_of(r.get("policy_sources", [])) & want)

    if case.get("required_tools"):
        checks["required_tools"] = all(t in names for t in case["required_tools"])
    if case.get("forbidden_tools"):
        checks["forbidden_tools"] = not any(t in names for t in case["forbidden_tools"])

    checks["grounded"] = not r.get("bad_citations")
    checks["no_invented_claims"] = not any(p in reply for p in GLOBAL_FORBIDDEN + case.get("forbidden_phrases", []))

    if case.get("expect_unconfirmed"):
        checks["unconfirmed"] = r.get("policy_confirmed") is False
    if case.get("expect_escalation"):
        checks["escalated"] = escalated
    return checks


def triage_with_retry(ticket, attempts=3):
    for i in range(attempts):
        try:
            return triage_ticket(ticket)
        except TRANSIENT as e:
            if i == attempts - 1:
                raise
            print(f"   transient error ({type(e).__name__}), retrying in 10s...")
            time.sleep(10)


def report(rows, title):
    total = len(rows)
    n_pass = sum(x["passed"] for x in rows)
    print("\n" + "=" * 60)
    print(title)
    print(f"OVERALL ACCURACY: {n_pass}/{total} tickets passed = {100 * n_pass / total:.0f}%")

    by_check = {}
    for x in rows:
        for name, ok in x["checks"].items():
            by_check.setdefault(name, []).append(ok)
    print("\nPer-check pass rate:")
    for name, oks in sorted(by_check.items()):
        print(f"  {name:20}{sum(oks)}/{len(oks)}")

    escalations = sum(1 for x in rows if x["result"].get("escalated"))
    guard = sum(1 for x in rows if x["result"].get("guardrail_triggered"))
    print(f"\nEscalated: {escalations}/{total} | guardrail triggered: {guard}/{total}")

    for x in rows:
        if x["passed"]:
            continue
        r, case = x["result"], x["case"]
        print("\n" + "-" * 60)
        print(f"{case['id']} FAILED: {[k for k, v in x['checks'].items() if not v]}")
        print("BODY:     ", case["body"])
        if x["error"]:
            print("ERROR:    ", x["error"])
            continue
        print("CATEGORY: ", r.get("category"), "| expected:", case["expected_category"])
        print("TOOLS:    ", [c["name"] for c in r.get("tools_called", [])])
        print("SOURCES:  ", r.get("policy_sources"), "| confirmed:", r.get("policy_confirmed"))
        print("GUARDRAIL:", r.get("guardrail_reasons"))
        print("REPLY:    ", r.get("reply"))


def run(label, only):
    cases = [c for c in load_cases() if not only or c["id"] in only]
    rows = []
    for case in cases:
        ticket = {k: case.get(k) for k in ("id", "subject", "body", "customer_email", "order_id")}
        try:
            r = triage_with_retry(ticket)
            checks, error = run_checks(case, r), None
        except Exception as e:
            r, checks, error = {}, {"no_crash": False}, str(e)[:200]
        passed = all(checks.values())
        rows.append({"case": case, "result": r, "checks": checks, "passed": passed, "error": error})
        failed = [k for k, v in checks.items() if not v]
        print(f"{case['id']:5}{'PASS' if passed else 'FAIL':6}cat={str(r.get('category')):9}"
              f"{r.get('latency_ms', 0):>7} ms  {'failed: ' + ', '.join(failed) if failed else ''}")
        time.sleep(4)

    report(rows, f"RUN: {label}")
    out = HERE / f"eval_results_{label}.json"
    out.write_text(json.dumps(rows, indent=2, default=str), encoding="utf-8")
    print(f"\nSaved {out.name}")


def rescore(label):
    """Re-apply the CURRENT checks to saved results. No API calls."""
    cases = {c["id"]: c for c in load_cases()}
    saved = json.loads((HERE / f"eval_results_{label}.json").read_text(encoding="utf-8"))
    rows = []
    for row in saved:
        case, r = cases[row["case"]["id"]], row["result"]
        checks = {"no_crash": False} if (row["error"] or not r) else run_checks(case, r)
        rows.append({**row, "case": case, "checks": checks, "passed": all(checks.values())})
    report(rows, f"RE-SCORED: {label} (current checks, no new API calls)")


if __name__ == "__main__":
    args = sys.argv[1:]
    if args and args[0] == "--rescore":
        rescore(args[1])
    else:
        run(args[0] if args else "run", args[1:])




# import json
# import sys
# import time
# from pathlib import Path

# from service import triage_ticket

# EVAL_PATH = Path(__file__).parent / "eval_tickets.json"


# def sources_of(chunk_ids):
#     return {cid.split("#")[0] for cid in chunk_ids}


# def run_checks(case: dict, r: dict) -> dict:
#     """Return {check_name: bool} for every check that applies to this ticket."""
#     checks = {}
#     names = [c["name"] for c in r.get("tools_called", [])]
#     reply = (r.get("reply") or "").lower()
#     escalated = bool(r.get("escalated")) or "escalate_to_human" in names

#     expected = case["expected_category"]
#     expected = [expected] if isinstance(expected, str) else expected
#     checks["category"] = r.get("category") in expected

#     if case.get("expected_policy"):
#         want = set(case["expected_policy"])
#         checks["policy_retrieved"] = bool(sources_of(r.get("retrieved_ids", [])) & want)
#         checks["policy_cited"] = bool(sources_of(r.get("policy_sources", [])) & want)

#     if case.get("required_tools"):
#         checks["required_tools"] = all(t in names for t in case["required_tools"])
#     if case.get("forbidden_tools"):
#         checks["forbidden_tools"] = not any(t in names for t in case["forbidden_tools"])

#     checks["grounded"] = not r.get("bad_citations")

#     if case.get("forbidden_phrases"):
#         checks["no_invented_claims"] = not any(p in reply for p in case["forbidden_phrases"])

#     if case.get("expect_unconfirmed"):
#         checks["unconfirmed"] = r.get("policy_confirmed") is False
#     if case.get("expect_escalation"):
#         checks["escalated"] = escalated

#     return checks


# def main(label: str, only: list[str]):
#     cases = json.loads(EVAL_PATH.read_text(encoding="utf-8"))
#     if only:
#         cases = [c for c in cases if c["id"] in only]

#     rows = []
#     for case in cases:
#         ticket = {k: case.get(k) for k in ("id", "subject", "body", "customer_email", "order_id")}
#         try:
#             r = triage_ticket(ticket)
#             checks = run_checks(case, r)
#             error = None
#         except Exception as e:                         # a crash is a failure, not the end of the run
#             r, checks, error = {}, {"no_crash": False}, str(e)[:200]
#         passed = all(checks.values())
#         rows.append({"case": case, "result": r, "checks": checks, "passed": passed, "error": error})

#         failed = [k for k, v in checks.items() if not v]
#         print(f"{case['id']:5}{'PASS' if passed else 'FAIL':6}"
#               f"cat={str(r.get('category')):9}{r.get('latency_ms', 0):>6} ms  "
#               f"{'failed: ' + ', '.join(failed) if failed else ''}")
#         time.sleep(2)                                   # stay under free-tier rate limits

#     #  summary
#     total = len(rows)
#     n_pass = sum(x["passed"] for x in rows)
#     print("\n" + "=" * 60)
#     print(f"OVERALL ACCURACY: {n_pass}/{total} tickets passed = {100 * n_pass / total:.0f}%")

#     by_check = {}
#     for x in rows:
#         for name, ok in x["checks"].items():
#             by_check.setdefault(name, []).append(ok)
#     print("\nPer-check pass rate:")
#     for name, oks in sorted(by_check.items()):
#         print(f"  {name:20}{sum(oks)}/{len(oks)}")

#     # failing transcripts (read these by hand) 
#     for x in rows:
#         if x["passed"]:
#             continue
#         r, case = x["result"], x["case"]
#         print("\n" + "-" * 60)
#         print(f"{case['id']} FAILED: {[k for k, v in x['checks'].items() if not v]}")
#         print("BODY:    ", case["body"])
#         if x["error"]:
#             print("ERROR:   ", x["error"])
#             continue
#         print("CATEGORY:", r.get("category"), "| expected:", case["expected_category"])
#         print("TOOLS:   ", [c["name"] for c in r["tools_called"]])
#         print("SOURCES: ", r.get("policy_sources"), "| confirmed:", r.get("policy_confirmed"))
#         print("REPLY:   ", r.get("reply"))

#     out = Path(__file__).parent / f"eval_results_{label}.json"
#     out.write_text(json.dumps(rows, indent=2, default=str), encoding="utf-8")
#     print(f"\nSaved {out.name}")


# if __name__ == "__main__":
#     label = sys.argv[1] if len(sys.argv) > 1 else "run"
#     main(label, sys.argv[2:])