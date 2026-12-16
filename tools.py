ORDERS = {
    "A123": {"status": "shipped", "carrier": "DHL", "eta": "2026-12-20"},
    "A124": {"status": "processing", "carrier": None, "eta": "2026-12-23"},
    "A125": {"status": "delivered", "carrier": "UPS", "eta": "2026-12-10"},
    "B200": {"status": "cancelled", "carrier": None, "eta": None},
    "B201": {"status": "shipped", "carrier": "FedEx", "eta": "2026-12-18"},
}

def lookup_order_status(order_id: str) -> dict:
    order = ORDERS.get(order_id.strip().upper())
    if order is None:
        return {"error": "not found", "order_id": order_id}
    return {"order_id": order_id.strip().upper(), **order} 


TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "lookup_order_status",
            "description": "Look up the current shipping status of an order by its ID.",
            "parameters": {
                "type": "object",
                "properties": {
                    "order_id": {
                        "type": "string",
                        "description": "The order ID, e.g. 'A123'.",
                    }
                },
                "required": ["order_id"],
            },
        },
    }
]