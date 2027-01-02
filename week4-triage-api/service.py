import json
import re
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from agent import run_agent
from tools import AVAILABLE_FUNCTIONS

LOG_PATH = Path(__file__).parent / "triage_log.jsonl"

# Crude but deterministic: does the ticket text touch something our policies cover?
POLICY_RE = re.compile(
    r"\b(refund\w*|return\w*|money back|cancel\w*|warrant\w*|price.?match\w*|charge\w*|billing|"
    r"invoice|payment|deliver\w*|shipping|shipped|late|arriv\w*|password|reset|crash\w*|app|"
    r"error|replac\w*|damag\w*|broken|clos\w+)\b", re.I)
TIMEFRAME_RE = re.compile(r"\bbusiness days?\b", re.I)
NEGATIVE_CLAIM_RE = re.compile(
    r"\b(?:we|our store)\s+(?:do not|don't|does not|doesn't)\s+(?:have|offer|provide|ship|deliver)\b", re.I)

SAFE_REPLY = ("Thanks for getting in touch. I've passed your ticket to our support team, "
              "and a team member will follow up with you.")


def normalize_ticket(ticket: dict) -> dict:
    return {
        "id": ticket.get("id") or f"REQ-{uuid.uuid4().hex[:8]}",
        "subject": ticket["subject"],
        "body": ticket["body"],
        "customer_email": ticket.get("customer_email") or "not provided",
        "order_id": ticket.get("order_id") or None,
    }


def apply_guardrails(ticket: dict, r: dict) -> dict:
    """Decide whether the agent's answer is safe to send. If not, force an escalation."""
    names = [c["name"] for c in r.get("tools_called", [])]
    reply = r.get("reply") or ""
    text = f"{ticket['subject']} {ticket['body']}"
    reasons, replace_reply = [], False

    if r.get("hit_cap") or r.get("category") is None or r.get("parse_error"):
        reasons.append("agent did not finish cleanly")
        replace_reply = True
    if r.get("bad_citations"):
        reasons.append("cited a policy chunk that was never retrieved")
        replace_reply = True
    if POLICY_RE.search(text) and "search_policy_docs" not in names:
        reasons.append("policy-related ticket but policy docs were never searched")
        replace_reply = True
    if TIMEFRAME_RE.search(reply) and not r.get("policy_sources"):
        reasons.append("reply states a timeframe without a policy citation")
        replace_reply = True
    if r.get("policy_confirmed") is False:
        reasons.append("agent could not confirm the policy")
        
    if NEGATIVE_CLAIM_RE.search(reply.replace("\u2019", "'")) and not r.get("policy_sources"):
        reasons.append("reply denies a policy or service without a policy citation")
        replace_reply = True           # its honest reply stays

    r["guardrail_reasons"] = reasons
    r["guardrail_triggered"] = bool(reasons)
    if not reasons:
        return r

    if replace_reply:
        r["original_reply"] = reply
        r["reply"] = SAFE_REPLY
        r["policy_sources"] = []
        r["policy_confirmed"] = False

    if "escalate_to_human" not in names:
        reason = "; ".join(reasons)
        result = AVAILABLE_FUNCTIONS["escalate_to_human"](reason=f"[guardrail] {reason}")
        r["tools_called"].append({"name": "escalate_to_human", "args": {"reason": reason},
                                  "result": result, "forced_by_guardrail": True})
    r["escalated"] = True
    return r


def _log(r: dict):
    """One JSON line per request. Deliberately no ticket body or email (privacy)."""
    entry = {
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "ticket_id": r.get("ticket_id"),
        "category": r.get("category"),
        "tools": [c["name"] for c in r.get("tools_called", [])],
        "policy_sources": r.get("policy_sources"),
        "escalated": r.get("escalated"),
        "guardrail_reasons": r.get("guardrail_reasons"),
        "latency_ms": r.get("latency_ms"),
        "error": r.get("error"),
    }
    with open(LOG_PATH, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry) + "\n")


def triage_ticket(ticket: dict) -> dict:
    """The one function both the API and the eval script call."""
    ticket = normalize_ticket(ticket)
    start = time.perf_counter()
    try:
        result = run_agent(ticket, verbose=False)
    except Exception as e:
        _log({"ticket_id": ticket["id"], "error": type(e).__name__,
              "latency_ms": int((time.perf_counter() - start) * 1000)})
        raise
    result = apply_guardrails(ticket, result)
    result["latency_ms"] = int((time.perf_counter() - start) * 1000)
    _log(result)
    return result


# import time
# import uuid

# from agent import run_agent


# def normalize_ticket(ticket: dict) -> dict:
#     """Fill in optional fields so the agent never hits a missing key."""
#     return {
#         "id": ticket.get("id") or f"REQ-{uuid.uuid4().hex[:8]}",
#         "subject": ticket["subject"],
#         "body": ticket["body"],
#         "customer_email": ticket.get("customer_email") or "not provided",
#         "order_id": ticket.get("order_id") or None,
#     }


# def triage_ticket(ticket: dict) -> dict:
#     """The one function both the API and the eval script call."""
#     ticket = normalize_ticket(ticket)
#     start = time.perf_counter()
#     result = run_agent(ticket, verbose=False)
#     result["latency_ms"] = int((time.perf_counter() - start) * 1000)
#     return result