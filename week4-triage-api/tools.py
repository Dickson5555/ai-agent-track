from rag import search_policy_docs
from datetime import date

REFERENCE_DATE = date(2026, 12, 25)  
REFUND_WINDOW_DAYS = 30

ORDERS = {
    "A123": {"status": "shipped",    "carrier": "DHL",   "eta": "2026-12-28", "delivered_date": None,         "total": 49.99},
    "A124": {"status": "processing", "carrier": None,    "eta": "2026-12-30", "delivered_date": None,         "total": 129.00},
    "A125": {"status": "delivered",  "carrier": "UPS",   "eta": None,         "delivered_date": "2026-12-10", "total": 89.50},
    "A126": {"status": "delivered",  "carrier": "FedEx", "eta": None,         "delivered_date": "2026-10-20", "total": 35.00},
    "B200": {"status": "cancelled",  "carrier": None,    "eta": None,         "delivered_date": None,         "total": 20.00},
    "B201": {"status": "shipped",    "carrier": "FedEx", "eta": "2026-12-18", "delivered_date": None,         "total": 75.00},
    "B202": {"status": "delivered",  "carrier": "DHL",   "eta": None,         "delivered_date": "2026-11-30", "total": 210.00},
}


def lookup_order_status(order_id: str) -> dict:
    order = ORDERS.get(order_id.strip().upper())
    if order is None:
        return {"error": "not found", "order_id": order_id}
    return {"order_id": order_id.strip().upper(), **order}


def classify_ticket_category(text: str) -> dict:
    t = text.lower()
    rules = [
        ("bug",      ["crash", "error", "bug", "not working", "login", "password", "freeze"]),
        ("billing",  ["charge", "charged", "invoice", "payment", "refund", "billing"]),
        ("shipping", ["shipping", "delivery", "delivered", "late", "package", "tracking", "where is"]),
    ]
    for category, keywords in rules:
        if any(k in t for k in keywords):
            return {"category": category}
    return {"category": "other"}


def check_refund_eligibility(order_id: str) -> dict:
    order = ORDERS.get(order_id.strip().upper())
    oid = order_id.strip().upper()
    if order is None:
        return {"order_id": oid, "eligible": False, "reason": "order not found"}
    if order["status"] == "cancelled":
        return {"order_id": oid, "eligible": False, "reason": "order was cancelled; refund handled by cancellation, not by a return"}
    if order["status"] in ("processing", "shipped"):
        return {"order_id": oid, "eligible": False, "reason": f"order not delivered yet (status: {order['status']})"}
    days = (REFERENCE_DATE - date.fromisoformat(order["delivered_date"])).days
    if days <= REFUND_WINDOW_DAYS:
        return {"order_id": oid, "eligible": True, "days_since_delivery": days,
                "reason": f"delivered {days} days ago, within the {REFUND_WINDOW_DAYS}-day window"}
    return {"order_id": oid, "eligible": False, "days_since_delivery": days,
            "reason": f"delivered {days} days ago, outside the {REFUND_WINDOW_DAYS}-day window"}


def escalate_to_human(reason: str) -> dict:
    return {"escalated": True, "reason": reason,
            "message": "Ticket flagged for human review. Still write a brief, polite reply to the customer saying a team member will follow up."}

TOOLS = [
    {"type": "function", "function": {
        "name": "lookup_order_status",
        "description": "Look up the current shipping status, carrier, ETA and total of an order by its ID.",
        "parameters": {"type": "object",
                       "properties": {"order_id": {"type": "string", "description": "The order ID, e.g. 'A123'."}},
                       "required": ["order_id"]}}},
    {"type": "function", "function": {
        "name": "classify_ticket_category",
        "description": "Classify a support ticket into one of: billing, shipping, bug, other. Pass the ticket subject and body as text.",
        "parameters": {"type": "object",
                       "properties": {"text": {"type": "string", "description": "The ticket subject and body."}},
                       "required": ["text"]}}},
    {"type": "function", "function": {
        "name": "check_refund_eligibility",
        "description": "Check whether an order is eligible for a refund under the 30-day return policy. Use only after you have an order ID.",
        "parameters": {"type": "object",
                       "properties": {"order_id": {"type": "string", "description": "The order ID, e.g. 'A125'."}},
                       "required": ["order_id"]}}},
    {"type": "function", "function": {
        "name": "escalate_to_human",
        "description": "Flag the ticket for a human support agent when you are not confident, the request needs an action you cannot take (cancellations, replacements, charge disputes), or tool results conflict. Provide a short reason.",
        "parameters": {"type": "object",
                       "properties": {"reason": {"type": "string", "description": "Why a human is needed, in one sentence."}},
                       "required": ["reason"]}}},                   
        {"type": "function", "function": {
        "name": "search_policy_docs",
        "description": "Search the company policy documents (refunds, shipping, cancellations, billing, account and app support, escalation). Returns the most relevant excerpts with a chunk_id and similarity score. Use it before stating any policy rule, deadline, timeframe or process to a customer. Low scores usually mean the policies do not cover the question.",
        "parameters": {"type": "object",
                       "properties": {
                           "query": {"type": "string", "description": "A short, specific policy question, e.g. 'refund window for damaged items'. Do not paste the whole ticket."},
                           "top_k": {"type": "integer", "description": "Number of excerpts to return, 1 to 5. Default 3."}},
                       "required": ["query"]}}},


]  


AVAILABLE_FUNCTIONS = {
    "lookup_order_status": lookup_order_status,
    "classify_ticket_category": classify_ticket_category,
    "check_refund_eligibility": check_refund_eligibility,
    "escalate_to_human": escalate_to_human,
    "search_policy_docs": search_policy_docs,
}


