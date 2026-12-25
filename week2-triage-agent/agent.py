import os, json, logging
from dotenv import load_dotenv
from groq import Groq
from tools import TOOLS, AVAILABLE_FUNCTIONS
from prompts import SYSTEM_PROMPT
from groq import Groq, BadRequestError

load_dotenv()
client = Groq(api_key=os.environ["GROQ_API_KEY"])
MODEL = "qwen/qwen3.8-27b"   #"openai/gpt-oss-120b"  
MAX_TOOL_ROUNDS = 5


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
                "reply": data.get("reply", ""), "parse_error": False}
    except json.JSONDecodeError:
        return {"category": "other", "reply": text, "parse_error": True}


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
    duplicate_calls = 0                        

    while True:
        try:
            response = client.chat.completions.create(
                model=MODEL, messages=messages, tools=TOOLS, tool_choice="auto"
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
                    if verbose:
                        print(f"  [round {tool_rounds}] {name}({args}) -> {result}")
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

    return {"ticket_id": ticket["id"], **final,
            "tools_called": tools_called, "tool_rounds": tool_rounds,
            "duplicate_calls": duplicate_calls, "hit_cap": hit_cap}
    #     for call in msg.tool_calls:
    #         name = call.function.name
    #         try:
    #             args = json.loads(call.function.arguments)
    #             func = AVAILABLE_FUNCTIONS.get(name)
    #             result = func(**args) if func else {"error": f"unknown tool: {name}"}
    #         except Exception as e:
    #             args, result = call.function.arguments, {"error": f"tool failed: {e}"}

    #         tools_called.append({"name": name, "args": args, "result": result})
    #         if verbose:
    #             print(f"  [round {tool_rounds}] {name}({args}) -> {result}")

    #         messages.append({
    #             "role": "tool",
    #             "tool_call_id": call.id,
    #             "name": name,
    #             "content": json.dumps(result),
    #         })

    # return {"ticket_id": ticket["id"], **final,
    #         "tools_called": tools_called, "tool_rounds": tool_rounds, "hit_cap": hit_cap}