import logging
from typing import Any, Optional

import groq
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field, field_validator

from service import triage_ticket


import time
from collections import defaultdict, deque
from fastapi import Request
from fastapi.responses import JSONResponse

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("triage_api")

app = FastAPI(title="Support Triage Agent", version="1.0")

RATE_LIMIT, RATE_WINDOW = 10, 60          # 10 requests per 60 seconds per client IP
_hits = defaultdict(deque)

@app.middleware("http")
async def rate_limit(request: Request, call_next):
    if request.url.path.startswith("/triage"):
        ip = request.client.host if request.client else "unknown"
        now, q = time.time(), _hits[ip]
        while q and now - q[0] > RATE_WINDOW:
            q.popleft()
        if len(q) >= RATE_LIMIT:
            return JSONResponse(status_code=429, content={"detail": "Too many requests. Try again in a minute."})
        q.append(now)
    return await call_next(request)


#request model (this is the input validation)
class TicketIn(BaseModel):
    id: Optional[str] = Field(default=None, max_length=50)
    subject: str = Field(..., max_length=200)
    body: str = Field(..., max_length=4000)
    customer_email: Optional[str] = Field(default=None, max_length=200)
    order_id: Optional[str] = Field(default=None, max_length=50)

    @field_validator("subject", "body")
    @classmethod
    def not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("must not be empty or whitespace")
        return v.strip()


#response model
class ToolTrace(BaseModel):
    name: str
    args: Any
    result_preview: str


class TriageOut(BaseModel):
    ticket_id: str
    category: Optional[str]
    reply: str
    policy_sources: list[str]
    policy_confirmed: Optional[bool]
    tools_used: list[str]
    tool_trace: list[ToolTrace]
    tool_rounds: int
    hit_cap: bool
    escalated: bool
    latency_ms: int
    guardrail_triggered: bool
    guardrail_reasons: list[str]


@app.get("/health")
def health():
    return {"status": "ok"}


# Plain `def`, not `async def`: the agent makes blocking network calls, and FastAPI
# runs plain functions in a thread pool so one slow ticket doesn't freeze the server.
@app.post("/triage", response_model=TriageOut)
def triage(ticket: TicketIn):
    #safe failure modes
    try:
        r = triage_ticket(ticket.model_dump())
    except groq.APITimeoutError:
        raise HTTPException(status_code=504, detail="The language model timed out. Please retry.")
    except groq.APIConnectionError:
        raise HTTPException(status_code=502, detail="Could not reach the language model service.")
    except groq.RateLimitError:
        raise HTTPException(status_code=429, detail="Model rate limit reached. Please retry shortly.")
    except groq.APIStatusError as e:
        logger.error("Model API error: %s", e)
        raise HTTPException(status_code=502, detail="The language model service returned an error.")
    except Exception:
        logger.exception("Unexpected failure while triaging")
        raise HTTPException(status_code=500, detail="Internal error while triaging this ticket.")

    calls = r["tools_called"]
    return TriageOut(
        ticket_id=r["ticket_id"],
        category=r.get("category"),
        reply=r.get("reply", ""),
        policy_sources=r.get("policy_sources", []),
        policy_confirmed=r.get("policy_confirmed"),
        tools_used=[c["name"] for c in calls],
        tool_trace=[ToolTrace(name=c["name"], args=c["args"],
                              result_preview=str(c["result"])[:200]) for c in calls],
        tool_rounds=r["tool_rounds"],
        hit_cap=r["hit_cap"],
        escalated=any(c["name"] == "escalate_to_human" for c in calls),
        latency_ms=r["latency_ms"],
        guardrail_triggered=r.get("guardrail_triggered", False),
        guardrail_reasons=r.get("guardrail_reasons", []),
    )
    