# Week 2: Support Ticket Triage Agent

An LLM agent (Groq, Llama) that reads a support ticket, calls tools to gather
context, then returns a category and a drafted reply.

## Toolset

| Tool | Purpose |
|---|---|
| `classify_ticket_category(text)` | Keyword classifier: billing / shipping / bug / other. Treated as a hint only. |
| `lookup_order_status(order_id)` | Returns status, carrier, ETA and total from a fake order table. |
| `check_refund_eligibility(order_id)` | Applies a 30-day return policy using a fixed reference date. |

## The multi-round tool-calling loop

`run_agent()` in `agent.py` repeats this until the model stops asking for tools:

1. Send the conversation and tool schemas to the model.
2. If the reply contains tool calls, run each one, append the results as `tool` messages, go to 1.
3. If the reply is a plain message, parse the final JSON (`category`, `reply`) and stop.

Safeguards:
- **Round cap**: `MAX_TOOL_ROUNDS = 5`. If the model still wants tools after that, the loop stops, logs a warning, and flags the ticket for human review.
- **Duplicate-call cache**: repeated identical tool calls are not re-executed; the model gets the earlier result plus a nudge to answer.
- **Error recovery**: if Groq rejects a final answer the model formatted as a tool call, the answer is recovered from the error.

## Results

- Tickets run: 13 (`tickets.json`), all produced a category and reply.
- Tickets that used 2+ different tools: <fill in>
- Safety cap test: <e.g. T011 with `max_rounds=2` stopped with a warning and `hit_cap=True`>

### Fix verified: T011 (damaged item)
- Before: category `billing`, <N> tool calls, repeated identical calls.
- Problem: the agent copied the keyword classifier, which matched the word "refund".
- Fix: told the agent the classifier is only a hint, plus a rule that damaged items are `other`, and a more honest classifier description.
- After: category `<fill in>`, <N> tool calls.

Other fixes: T007 (cancellation) no longer calls the refund tool; T004 (double charge) <fill in>.

## Files

- `tickets.json`: 13 fake tickets
- `tools.py`: tools, schemas, and the function allowlist
- `prompts.py`: the agent system prompt
- `agent.py`: the loop, cap, cache and error recovery
- `triage_agent.ipynb`: runs the agent and shows logs
- `results_baseline.json`, `results_after.json`: outputs before and after the prompt fixes

## Run

From the repo root: set up `.env` (see `.env.example`), then open `week2-triage-agent/triage_agent.ipynb` and run the cells in order.