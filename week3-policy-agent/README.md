# Week 3: Policy-Grounded Triage Agent (RAG + Tool Calling)

The Week 2 triage agent, extended with a company policy knowledge base. The agent
decides when to search the policies, and every policy claim in a reply is traceable
to a retrieved chunk.

## How retrieval fits into the tool-calling loop

Retrieval is "just another tool". `search_policy_docs(query, top_k)` sits next to
`classify_ticket_category`, `lookup_order_status`, `check_refund_eligibility` and
`escalate_to_human`. The model chooses when to call it, and the same multi-round loop
runs it, appends the excerpts as a tool message, and lets the model write the reply.

Order tools give facts about the customer's order. Policy search gives the general rules.
The reply combines both.

## Knowledge base

Six short policy files in `policies/` (refund, shipping, cancellation, billing,
account support, escalation). Topics are deliberately missing (international shipping,
price matching, warranty, store credit) to test that the agent admits what it can't confirm.

- **Chunking:** `chunk_text` splits on blank lines and packs paragraphs up to ~100 words.
  Chunks are small because the documents are short.
- **Embeddings:** Google `gemini-embedding-001`, 768 dimensions, with separate
  document and query task types.
- **Cache:** vectors are stored in `embeddings_cache.json`, keyed by a SHA-256 hash of
  model + dimension + chunk text. Unchanged chunks are never re-embedded.
- **Search:** cosine similarity over normalized vectors; returns chunk id, score and text.

## Output format and grounding

The agent returns JSON: `category`, `reply`, `policy_sources` (chunk ids), `policy_confirmed`.

- Code check: every cited chunk id must have been returned by a search in that run
  (`bad_citations` is empty for all tickets).
- Prompt rules: policy statements only from retrieved excerpts; say "cannot confirm"
  when the excerpts don't answer the question.

## Results

- Tickets run: 13. Tickets that called `search_policy_docs`: <fill in>/13.
- Re-run cache check: second `build_index()` printed `<N> from cache | 0 newly embedded`.
- Refund ticket T002 cited `refund_policy.txt#1` (30-day window).
- Not-covered tickets (T009, T101-T103): the agent said it could not confirm, with no invented rules.

### Finding: similarity scores don't show whether a policy exists
The uncovered question about shipping to Kenya scored 0.68 against the shipping policy,
higher than a fully covered refund question (0.661). A related-topic chunk scores high
without answering the question, so a score threshold would not have caught it. The agent
is instead told to judge coverage by reading the excerpts.

### Fix verified: T101 (price matching)
- Before: "We currently do not offer a price-matching service." (invented rule; the policies are silent)
- Fix: a prompt rule that missing policy is not the same as "no", plus escalating instead.
- After: <paste the new reply>

## Files

- `policies/`: the six policy documents
- `rag.py`: chunking, cached embeddings, `search_policy_docs`
- `tools.py`, `prompts.py`, `agent.py`: toolset, system prompt, tool loop (from Week 2, extended)
- `policy_agent.ipynb`: runs the agent and shows retrieved chunks next to replies
- `results_week3.json`: output for all 13 tickets

## Run

Add `GROQ_API_KEY` and `GEMINI_API_KEY` to `.env` (see `.env.example`), then open
`week3-policy-agent/policy_agent.ipynb` and run the cells in order.