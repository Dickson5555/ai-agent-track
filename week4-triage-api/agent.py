import os, json, logging
from dotenv import load_dotenv
from groq import Groq
from tools import TOOLS, AVAILABLE_FUNCTIONS
from prompts import SYSTEM_PROMPT
from groq import Groq, BadRequestError

load_dotenv()
# client = Groq(api_key=os.environ["GROQ_API_KEY"])
client = Groq(api_key=os.environ["GROQ_API_KEY"], timeout=30.0, max_retries=1)
MODEL = "openai/gpt-oss-120b"
MAX_COMPLETION_TOKENS = 2048
MAX_TOOL_ROUNDS = 6


def recover_failed_generation(e: BadRequestError):
    """If Groq rejected a final answer that the model wrongly formatted as a tool call,
    pull the answer out of the error instead of losing the ticket."""
    body = getattr(e, "body", None)
    if isinstance(body, dict):
        body = body.get("error", body)
    fg = body.get("failed_generation") if isinstance(body, dict) else None
    if not fg:
        return None
    try:
        data = json.loads(fg)
    except json.JSONDecodeError:
        return None
    args = data.get("arguments", data) if isinstance(data, dict) else None
    if isinstance(args, dict) and "reply" in args:
         return {"category": args.get("category", "other"), "reply": args["reply"],
                "policy_sources": args.get("policy_sources") or [],
                "policy_confirmed": args.get("policy_confirmed"),
                "parse_error": False, "recovered": True}
    return None
    


def parse_final(content: str) -> dict:
    """Parse the model's final JSON answer, tolerating ```json fences."""
    text = (content or "").strip()
    if text.startswith("```"):
        text = text.strip("`").strip()
        if text.lower().startswith("json"):
            text = text[4:].strip()
    try:
        data = json.loads(text)
        return {"category": data.get("category", "other"),
                "reply": data.get("reply", ""),
                "policy_sources": data.get("policy_sources") or [],
                "policy_confirmed": data.get("policy_confirmed"),
                "parse_error": False}
    except json.JSONDecodeError:
        return {"category": "other", "reply": text, "policy_sources": [],
                "policy_confirmed": None, "parse_error": True}




def run_agent(ticket: dict, max_rounds: int = MAX_TOOL_ROUNDS, verbose: bool = True) -> dict:
    user_msg = (
        f"Ticket ID: {ticket['id']}\n"
        f"Customer email: {ticket['customer_email']}\n"
        f"Order ID: {ticket['order_id'] or 'none provided'}\n"
        f"Subject: {ticket['subject']}\n"
        f"Body: {ticket['body']}"
    )
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_msg},
    ]
    tools_called = []
    tool_rounds = 0
    hit_cap = False
    call_cache = {}
    retrieved = set()
    duplicate_calls = 0                        

    while True:
        try:
            response = client.chat.completions.create(
                model=MODEL, messages=messages, tools=TOOLS, tool_choice="auto",
                max_completion_tokens=MAX_COMPLETION_TOKENS,
            )
        except BadRequestError as e:
            recovered = recover_failed_generation(e)
            if recovered is None:
                raise                      # a different error: don't hide it
            logging.warning(f"[{ticket['id']}] recovered final answer from a tool_use_failed error")
            final = recovered
            break
        msg = response.choices[0].message
        if not msg.tool_calls:
            final = parse_final(msg.content)
            break

        # Model still wants tools, but we've used up our rounds -> stop
        if tool_rounds >= max_rounds:
            hit_cap = True
            logging.warning(f"[{ticket['id']}] safety cap hit after {tool_rounds} tool rounds; stopping.")
            final = {"category": None,
                     "reply": "[agent stopped: safety cap reached, needs human review]",
                     "parse_error": False}
            break

        tool_rounds += 1
        messages.append(msg)


        for call in msg.tool_calls:
            name = call.function.name
            try:
                args = json.loads(call.function.arguments)
                key = (name, json.dumps(args, sort_keys=True))
                if key in call_cache:
                    duplicate_calls += 1
                    result = {**call_cache[key],
                              "note": "Duplicate call. You already have this result; do not repeat tool calls. Write your final answer now."}
                    if verbose:
                        print(f"  [round {tool_rounds}] DUPLICATE {name}({args}) -> served from cache")
                else:
                    func = AVAILABLE_FUNCTIONS.get(name)
                    result = func(**args) if func else {"error": f"unknown tool: {name}"}
                    call_cache[key] = result
                    tools_called.append({"name": name, "args": args, "result": result})
                    if name == "search_policy_docs" and isinstance(result, dict) and "results" in result:
                        retrieved.update(r["chunk_id"] for r in result["results"])
                        shown = [(r["chunk_id"], r["score"]) for r in result["results"]]
                    else:
                        shown = result
                    if verbose:
                        print(f"  [round {tool_rounds}] {name}({args}) -> {shown}")
            except Exception as e:
                result = {"error": f"tool failed: {e}"}
                if verbose:
                    print(f"  [round {tool_rounds}] {name} FAILED: {e}")

            messages.append({
                "role": "tool",
                "tool_call_id": call.id,
                "name": name,
                "content": json.dumps(result),
            })
    sources = final.get("policy_sources") or []
    bad_citations = [s for s in sources if s not in retrieved]
    if bad_citations:
        logging.warning(f"[{ticket['id']}] cited chunks that were never retrieved: {bad_citations}")

    return {"ticket_id": ticket["id"], **final,
            "policy_sources": sources,
            "searched_policy": any(c["name"] == "search_policy_docs" for c in tools_called),
            "retrieved_ids": sorted(retrieved),
            "bad_citations": bad_citations,
            "tools_called": tools_called, "tool_rounds": tool_rounds,
            "duplicate_calls": duplicate_calls, "hit_cap": hit_cap}
    
   
    