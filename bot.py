"""
bot.py — Vera Message Engine: FastAPI Server
Implements all 5 required endpoints for the magicpin AI Challenge.

Endpoints:
  POST /v1/context   — receive context push (category/merchant/customer/trigger)
  POST /v1/tick      — periodic wake-up; bot decides what to send
  POST /v1/reply     — handle merchant/customer reply in conversation
  GET  /v1/healthz   — liveness probe
  GET  /v1/metadata  — bot identity

Run: uvicorn bot:app --host 0.0.0.0 --port 8080
"""

import os
import time
import uuid
import json
from datetime import datetime, timezone
from typing import Any, Optional, Dict, Tuple, List, Set

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, FileResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from composer import compose, reply_compose

# ─────────────────────────────────────────────
#  APP SETUP
# ─────────────────────────────────────────────

app = FastAPI(title="Vera Bot — magicpin AI Challenge")

# Add CORS middleware to allow cross-origin requests from frontend
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Allow all origins for development
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

START_TIME = time.time()

# ─────────────────────────────────────────────
#  IN-MEMORY STATE STORES
# ─────────────────────────────────────────────

# (scope, context_id) → {version, payload, received_at}
contexts: Dict[Tuple[str, str], Dict[str, Any]] = {}

# conversation_id → list of turn dicts
conversations: Dict[str, List[Dict[str, Any]]] = {}

# suppression_key → timestamp (ISO) — already sent
sent_suppressions: Set[str] = set()

# trigger_id → True — triggers that have been actioned in this session
actioned_triggers: Set[str] = set()


# ─────────────────────────────────────────────
#  HELPER FUNCTIONS
# ─────────────────────────────────────────────

def get_context(scope: str, context_id: str) -> Optional[Dict[str, Any]]:
    """Get the payload for a given (scope, context_id), or None."""
    entry = contexts.get((scope, context_id))
    return entry["payload"] if entry else None


def get_merchant(merchant_id: str) -> Optional[Dict[str, Any]]:
    return get_context("merchant", merchant_id)


def get_category_for_merchant(merchant: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    cat_slug = merchant.get("category_slug", "")
    return get_context("category", cat_slug)


def get_customer(customer_id: str) -> Optional[Dict[str, Any]]:
    return get_context("customer", customer_id) if customer_id else None


def is_suppressed(key: str) -> bool:
    return key in sent_suppressions


def mark_suppressed(key: str):
    sent_suppressions.add(key)


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


# ─────────────────────────────────────────────
#  ENDPOINT 1: HEALTHZ
# ─────────────────────────────────────────────

@app.get("/v1/healthz")
async def healthz():
    counts = {"category": 0, "merchant": 0, "customer": 0, "trigger": 0}
    for (scope, _) in contexts.keys():
        if scope in counts:
            counts[scope] += 1
    return {
        "status": "ok",
        "uptime_seconds": int(time.time() - START_TIME),
        "contexts_loaded": counts
    }


@app.get("/")
async def root():
    """Serve a simple web UI if index.html exists in the package root."""
    index_path = os.path.join(os.path.dirname(__file__), "index.html")
    if os.path.exists(index_path):
        return FileResponse(index_path, media_type="text/html")
    return JSONResponse(status_code=404, content={"error": "index.html not found"})


# ─────────────────────────────────────────────
#  ENDPOINT 2: METADATA
# ─────────────────────────────────────────────

@app.get("/v1/metadata")
async def metadata():
    return {
        "team_name": "VeRA-X",
        "team_members": ["Participant"],
        "model": "gpt-4o",
              "approach": (
    "Trigger-strategy routing: each trigger kind maps to a specific composition strategy. "
    "Full 4-context injection at temperature=0 with category voice rules, "
            "merchant-specific signals, peer benchmarks, and digest items. "
            "Auto-reply detection + intent-transition routing for multi-turn. "
            "Single CTA enforcement, anti-repetition, and suppression keyed per trigger."
        ),
        "contact_email": "participant@example.com",
        "version": "2.0.0",
        "submitted_at": now_iso()
    }


# ─────────────────────────────────────────────
#  ENDPOINT 3: CONTEXT PUSH
# ─────────────────────────────────────────────

class CtxBody(BaseModel):
    scope: str
    context_id: str
    version: int
    payload: Dict[str, Any]
    delivered_at: str


@app.post("/v1/context")
async def push_context(body: CtxBody):
    valid_scopes = {"category", "merchant", "customer", "trigger"}
    if body.scope not in valid_scopes:
        return JSONResponse(
            status_code=400,
            content={"accepted": False, "reason": "invalid_scope", "details": f"scope must be one of {valid_scopes}"}
        )
    
    key = (body.scope, body.context_id)
    current = contexts.get(key)
    
    # Version conflict — we already have a higher version
    if current and current["version"] > body.version:
        return JSONResponse(
            status_code=409,
            content={"accepted": False, "reason": "stale_version", "current_version": current["version"]}
        )
    
    # Same version — idempotent no-op
    if current and current["version"] == body.version:
        return {
            "accepted": True,
            "ack_id": f"ack_{body.context_id}_v{body.version}_noop",
            "stored_at": current["received_at"]
        }
    
    # Store (new or higher version)
    stored_at = now_iso()
    contexts[key] = {
        "version": body.version,
        "payload": body.payload,
        "received_at": stored_at
    }
    
    return {
        "accepted": True,
        "ack_id": f"ack_{body.context_id}_v{body.version}",
        "stored_at": stored_at
    }


# ─────────────────────────────────────────────
#  ENDPOINT 4: TICK — proactive sends
# ─────────────────────────────────────────────

class TickBody(BaseModel):
    now: str
    available_triggers: List[str] = []


@app.post("/v1/tick")
async def tick(body: TickBody):
    actions = []
    
    # Process triggers in urgency order
    trigger_queue = []
    for trg_id in body.available_triggers:
        trg = get_context("trigger", trg_id)
        if not trg:
            continue
        urgency = trg.get("urgency", 1)
        trigger_queue.append((urgency, trg_id, trg))
    
    # Sort: highest urgency first
    trigger_queue.sort(key=lambda x: -x[0])
    
    for urgency, trg_id, trigger in trigger_queue:
        # Skip already actioned triggers
        if trg_id in actioned_triggers:
            continue
        
        suppression_key = trigger.get("suppression_key", trg_id)
        if is_suppressed(suppression_key):
            continue
        
        merchant_id = trigger.get("merchant_id")
        if not merchant_id:
            continue
        
        merchant = get_merchant(merchant_id)
        if not merchant:
            continue
        
        category = get_category_for_merchant(merchant)
        if not category:
            continue
        
        customer_id = trigger.get("customer_id")
        customer = get_customer(customer_id) if customer_id else None
        
        # Generate the composed message
        try:
            composed = compose(category, merchant, trigger, customer)
        except Exception as e:
            # Don't crash the whole tick — skip this trigger
            continue
        
        body_text = composed.get("body", "")
        if not body_text:
            continue
        
        conv_id = f"conv_{merchant_id}_{trg_id}_{int(time.time())}"
        
        # Template params for WhatsApp pre-approved template
        owner = merchant.get("identity", {}).get("owner_first_name", "")
        template_params = [
            owner or merchant.get("identity", {}).get("name", ""),
            trigger.get("kind", "update"),
            body_text[:60] + "..." if len(body_text) > 60 else body_text
        ]
        
        action_obj = {
            "conversation_id": conv_id,
            "merchant_id": merchant_id,
            "customer_id": customer_id,
            "send_as": composed.get("send_as", "vera"),
            "trigger_id": trg_id,
            "template_name": f"vera_{trigger.get('kind', 'generic')}_v1",
            "template_params": template_params,
            "body": body_text,
            "cta": composed.get("cta", "open_ended"),
            "suppression_key": suppression_key,
            "rationale": composed.get("rationale", "")
        }
        
        actions.append(action_obj)
        
        # Mark as actioned + suppressed
        actioned_triggers.add(trg_id)
        mark_suppressed(suppression_key)
        
        # Log to conversation store
        conversations[conv_id] = [
            {
                "from_role": "bot",
                "message": body_text,
                "sent_at": body.now,
                "trigger_id": trg_id
            }
        ]
        
        # Rate limit: max 10 actions per tick to stay within budget
        if len(actions) >= 10:
            break
    
    return {"actions": actions}


# ─────────────────────────────────────────────
#  ENDPOINT 5: REPLY — multi-turn conversation
# ─────────────────────────────────────────────

class ReplyBody(BaseModel):
    conversation_id: str
    merchant_id: Optional[str] = None
    customer_id: Optional[str] = None
    from_role: str
    message: str
    received_at: str
    turn_number: int


@app.post("/v1/reply")
async def reply(body: ReplyBody):
    conv_id = body.conversation_id
    
    # Load conversation history
    history = conversations.get(conv_id, [])
    
    # Add incoming message to history
    history.append({
        "from_role": body.from_role,
        "message": body.message,
        "received_at": body.received_at,
        "turn_number": body.turn_number
    })
    conversations[conv_id] = history
    
    # Get merchant and category context
    merchant_id = body.merchant_id
    merchant = get_merchant(merchant_id) if merchant_id else None
    category = get_category_for_merchant(merchant) if merchant else None
    customer = get_customer(body.customer_id) if body.customer_id else None
    
    if not merchant or not category:
        return {"action": "end", "body": None, "rationale": "Missing merchant or category context"}
    
    # Hard limits: don't go beyond 5 turns
    if body.turn_number >= 5:
        return {
            "action": "end",
            "body": None,
            "rationale": "Reached maximum turn depth (5). Ending conversation gracefully."
        }
    
    # Generate reply
    try:
        result = reply_compose(
            conversation_history=history[:-1],  # exclude the just-added message
            merchant_message=body.message,
            merchant=merchant,
            category=category,
            customer=customer
        )
    except Exception as e:
        result = {
            "action": "send",
            "body": "Got it! Ek second — processing your request.",
            "cta": "open_ended",
            "rationale": "Fallback reply"
        }
    
    # Log bot reply to history
    if result.get("action") == "send" and result.get("body"):
        history.append({
            "from_role": "bot",
            "message": result["body"],
            "sent_at": now_iso(),
            "turn_number": body.turn_number + 1
        })
        conversations[conv_id] = history
    
    # Return the action dict (only include keys the judge expects)
    response = {"action": result.get("action", "send"), "rationale": result.get("rationale", "")}
    if result.get("action") == "send":
        response["body"] = result.get("body", "")
        response["cta"] = result.get("cta", "open_ended")
    elif result.get("action") == "wait":
        response["wait_seconds"] = result.get("wait_seconds", 1800)
    
    return response


# ─────────────────────────────────────────────
#  OPTIONAL: TEARDOWN
# ─────────────────────────────────────────────

@app.post("/v1/teardown")
async def teardown():
    contexts.clear()
    conversations.clear()
    sent_suppressions.clear()
    actioned_triggers.clear()
    return {"status": "cleared"}


# ─────────────────────────────────────────────
#  MAIN
# ─────────────────────────────────────────────

if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get("PORT", 8080))
    uvicorn.run("bot:app", host="127.0.0.1", port=port, reload=False)