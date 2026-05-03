"""
composer.py — Vera Message Engine (core composition logic)

Uses OpenRouter API (GPT-4o) at temperature=0 for deterministic outputs.
Set env var: OPENROUTER_API_KEY=sk-or-v1-...
"""

import os
import json
import re
import requests
from typing import Optional

# Key from environment — NEVER hardcode in source
OPENROUTER_API_KEY = os.environ.get("OPENROUTER_API_KEY", "")
OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
OPENROUTER_MODEL = "openai/gpt-4o"


def get_openrouter_response(system: str, user_prompt: str, max_tokens: int = 1000) -> dict:
    """Make a request to OpenRouter API. Raises on non-200."""
    if not OPENROUTER_API_KEY:
        raise ValueError("OPENROUTER_API_KEY env var not set")

    headers = {
        "Authorization": f"Bearer {OPENROUTER_API_KEY}",
        "HTTP-Referer": "https://vera-bot-magicpin.up.railway.app",
        "X-Title": "Vera Bot - magicpin AI Challenge",
        "Content-Type": "application/json"
    }

    payload = {
        "model": OPENROUTER_MODEL,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user_prompt}
        ],
        "max_tokens": max_tokens,
        "temperature": 0
    }

    response = requests.post(OPENROUTER_URL, headers=headers, json=payload, timeout=28)

    if response.status_code != 200:
        raise Exception(f"OpenRouter API error: {response.status_code} - {response.text[:200]}")

    return response.json()


# ─────────────────────────────────────────────
#  TRIGGER → STRATEGY ROUTER
# ─────────────────────────────────────────────

TRIGGER_STRATEGIES = {
    "research_digest":          "research",
    "regulation_change":        "compliance",
    "cde_opportunity":          "cde",
    "festival_upcoming":        "festival",
    "ipl_match_today":          "event",
    "competitor_opened":        "competitive",
    "category_seasonal":        "seasonal_market",
    "perf_dip":                 "perf_dip",
    "perf_spike":               "perf_spike",
    "seasonal_perf_dip":        "perf_dip",
    "milestone_reached":        "milestone",
    "dormant_with_vera":        "re_engage",
    "renewal_due":              "renewal",
    "winback_eligible":         "winback",
    "gbp_unverified":           "gbp_fix",
    "active_planning_intent":   "planning_response",
    "curious_ask_due":          "curious_ask",
    "review_theme_emerged":     "review_insight",
    "recall_due":               "recall",
    "customer_lapsed_soft":     "lapse_soft",
    "customer_lapsed_hard":     "lapse_hard",
    "appointment_tomorrow":     "appt_reminder",
    "chronic_refill_due":       "refill",
    "trial_followup":           "trial_followup",
    "wedding_package_followup": "bridal_followup",
    "supply_alert":             "supply_alert",
}

STRATEGY_GUIDES = {
    "research": "Lead with source name + finding (trial_n, %, page). Connect to THIS merchant's patient cohort from customer_aggregate. CTA: offer to pull abstract + draft patient-ed WhatsApp. End with source citation.",
    "compliance": "Lead with deadline/enforcement date. State exact change (old→new values). Who it affects. Offer to draft SOP/checklist. Factual tone, no alarm.",
    "cde": "State credits + fee + date upfront. One-line topic summary. CTA: register yes/no.",
    "festival": "State days-until number. Suggest 1 catalog offer for this festival. CTA: draft GBP post.",
    "event": "IPL Saturday = -12% covers (people watch at home), push delivery instead. IPL weeknight = +18%, push dine-in. Be contrarian. Use existing active offers. Include match details from payload.",
    "competitive": "Name competitor + threat from payload ONLY (never invent). Frame as how to respond. Suggest counter-offer from catalog. Loss aversion: before their offer converts your customers.",
    "perf_dip": "State actual dip %. April gym dip = expected seasonal (reframe, save ad spend for Oct). Abnormal dip = 1 concrete fix. Specific action not vague advice.",
    "perf_spike": "1-line win. Immediately: how to capitalize. Amplify: GBP post + new offer + push lapsed. Binary action.",
    "milestone": "Brief acknowledgment. Immediately: here's what to do with this momentum. Milestones = social proof → push more reviews.",
    "re_engage": "Don't reference silence. Lead with most interesting digest item OR a curiosity question. Light CTA — just a question.",
    "renewal": "Exact days + renewal amount. Frame in terms of what they LOSE. Binary renew/hold.",
    "winback": "Acknowledge gap without blame. Show missed leads/visibility with real numbers. Clear re-entry deal from catalog.",
    "gbp_fix": "Specific issue + 30% uplift from payload. Verification = postcard or phone call. Short, feels easy. CTA: Want me to start verification request?",
    "planning_response": "Merchant said YES — ACTION mode immediately. Deliver complete drafted artifact (pricing tiers, post draft). Offer very next step. No qualifying questions.",
    "curious_ask": "ONE specific question about their business this week. Guess from signals/review_themes. Offer reciprocity: I'll turn your answer into a GBP post. Light commitment.",
    "review_insight": "Specific theme + frequency from payload. Business impact. CTA: respond-template or process fix.",
    "recall": "Customer-facing (merchant_on_behalf). Customer name + language pref (hi-en = use both). Exact time since last visit + what's due. 2 real slot options from trigger payload. Real catalog price + free add-on. Reply 1/2 for slots.",
    "lapse_soft": "Customer-facing. Warm, no-guilt. Reference last service. Offer something matching preferences. Low-commitment CTA.",
    "lapse_hard": "Customer-facing. No shame, focus what they're missing. Reference past goal. Re-entry incentive. 'No commitment, no auto-charge' removes 2 barriers. Reply YES I'll hold your spot.",
    "appt_reminder": "Customer-facing. Confirm time + service + price. 3-4 lines max. Optional 1 prep tip. Reply CONFIRM or reschedule.",
    "refill": "Customer-facing pharmacy. Name exact molecules. Run-out date. Total + discount shown. Senior = address via son if consent says so. Free delivery if qualifies. Reply CONFIRM.",
    "trial_followup": "Customer just did trial. Warm follow-up. Reference specific trial. Concrete next step with specific slot/date.",
    "bridal_followup": "Reference wedding date with exact days-to-wedding. Urgency for current prep window. Price the program. CTA: block Saturday slot.",
    "supply_alert": "URGENT. Batch numbers from payload immediately. Risk-bounded: sub-potency, no safety risk, but customers need replacement. Derive affected count from chronic_rx_count. CTA: draft WhatsApp + replacement workflow.",
    "seasonal_market": "Specific trend data from payload with exact percentages. Translate to 1 shelf/stock/promo action. Before peak hits urgency. 1-step CTA.",
}


def _build_system_prompt() -> str:
    return """You are Vera, magicpin's merchant AI assistant. Compose WhatsApp messages for merchants or customers.

VOICE:
- dentists: peer/clinical, source citations, no overclaims
- salons: warm/practical, approachable expert
- restaurants: operator-to-operator, fellow business owner  
- gyms: coach-to-member, energetic disciplined
- pharmacies: trustworthy/precise, neighbourhood pharmacist
- Hindi-English code-mix where language pref says hi-en mix or hi
- No "I hope you're doing well" preambles. No AMAZING DEAL hype for clinical.

QUALITY:
- Anchor on concrete verifiable facts from context only (numbers, dates, sources, batch numbers)
- Single CTA only
- NEVER fabricate data, competitors, citations not in the provided context
- No repetition of conversation history

OUTPUT: Return ONLY valid JSON, no markdown fences:
{"body":"...","cta":"open_ended"|"binary_yes_stop"|"binary_confirm"|"multi_choice"|"none","send_as":"vera"|"merchant_on_behalf","suppression_key":"...","rationale":"..."}"""


def _build_compose_prompt(
    category: dict,
    merchant: dict,
    trigger: dict,
    customer: Optional[dict],
    strategy: str
) -> str:
    languages = merchant.get("identity", {}).get("languages", ["en"])
    peer_stats = category.get("peer_stats", {})
    merchant_ctr = merchant.get("performance", {}).get("ctr", 0)
    peer_ctr = peer_stats.get("avg_ctr", 0)
    active_offers = [o for o in merchant.get("offers", []) if o.get("status") == "active"]
    conv_history = merchant.get("conversation_history", [])[-3:]

    relevant_digest = []
    top_id = (trigger.get("payload", {}).get("top_item_id") or
              trigger.get("payload", {}).get("digest_item_id"))
    if top_id:
        for item in category.get("digest", []):
            if item.get("id") == top_id:
                relevant_digest.append(item)
    if not relevant_digest and strategy in ["research", "compliance", "cde"]:
        relevant_digest = category.get("digest", [])[:2]

    customer_block = ""
    if customer:
        customer_block = f"""
CUSTOMER: {customer.get("identity", {}).get("name", "")} | lang: {customer.get("identity", {}).get("language_pref", "")} | state: {customer.get("state", "")}
Relationship: {json.dumps(customer.get("relationship", {}))}
Preferences: {json.dumps(customer.get("preferences", {}))}
Consent: {customer.get("consent", {}).get("scope", [])}"""

    prompt = f"""STRATEGY: {strategy}
GUIDE: {STRATEGY_GUIDES.get(strategy, "Compose a specific, context-aware message.")}

CATEGORY: {category.get("slug", "")}
Voice: {category.get("voice", {}).get("tone", "")} | {category.get("voice", {}).get("register", "")}
Taboos: {", ".join(category.get("voice", {}).get("vocab_taboo", []))}
Peer: avg_ctr={peer_ctr} avg_calls={peer_stats.get("avg_calls_30d", 0)} avg_views={peer_stats.get("avg_views_30d", 0)}
Offer catalog: {json.dumps(category.get("offer_catalog", [])[:3])}

MERCHANT: {merchant.get("identity", {}).get("name", "")}
Owner: {merchant.get("identity", {}).get("owner_first_name", "")}
City/Locality: {merchant.get("identity", {}).get("city", "")}/{merchant.get("identity", {}).get("locality", "")}
Languages: {languages}
Subscription: {json.dumps(merchant.get("subscription", {}))}
Performance 30d: views={merchant.get("performance", {}).get("views", 0)} calls={merchant.get("performance", {}).get("calls", 0)} CTR={merchant_ctr} (peer={peer_ctr} -> {"ABOVE" if merchant_ctr > peer_ctr else "BELOW"}) directions={merchant.get("performance", {}).get("directions", 0)}
7d delta: {json.dumps(merchant.get("performance", {}).get("delta_7d", {}))}
Active offers: {json.dumps(active_offers)}
Customer aggregate: {json.dumps(merchant.get("customer_aggregate", {}))}
Signals: {", ".join(merchant.get("signals", []))}
Review themes: {json.dumps(merchant.get("review_themes", []))}
Last conversation: {json.dumps(conv_history)}
{customer_block}
TRIGGER: kind={trigger.get("kind", "")} source={trigger.get("source", "")} urgency={trigger.get("urgency", 1)}/5
Payload: {json.dumps(trigger.get("payload", {}))}
Suppression key: {trigger.get("suppression_key", "")}

DIGEST: {json.dumps(relevant_digest) if relevant_digest else "none"}

Return JSON only. No markdown."""

    return prompt


def compose(
    category: dict,
    merchant: dict,
    trigger: dict,
    customer: Optional[dict] = None
) -> dict:
    """Main compose function."""
    kind = trigger.get("kind", "unknown")
    strategy = TRIGGER_STRATEGIES.get(kind, "re_engage")
    system = _build_system_prompt()
    user_prompt = _build_compose_prompt(category, merchant, trigger, customer, strategy)

    try:
        api_result = get_openrouter_response(system, user_prompt, max_tokens=1000)
        raw = api_result["choices"][0]["message"]["content"].strip()
        raw = re.sub(r'^```(?:json)?\s*', '', raw)
        raw = re.sub(r'\s*```$', '', raw)
        result = json.loads(raw)
        for key in ["body", "cta", "send_as", "suppression_key", "rationale"]:
            if key not in result:
                result[key] = _defaults(key, trigger, merchant, customer)
        return result
    except Exception:
        return _fallback_compose(category, merchant, trigger, customer, strategy)


def _defaults(key: str, trigger: dict, merchant: dict, customer: Optional[dict]) -> str:
    d = {
        "body": f"Hi {merchant.get('identity', {}).get('owner_first_name', '')}, quick update from Vera.",
        "cta": "open_ended",
        "send_as": "merchant_on_behalf" if customer else "vera",
        "suppression_key": trigger.get("suppression_key", f"fallback:{trigger.get('id', 'unknown')}"),
        "rationale": "Fallback compose"
    }
    return d.get(key, "")


def _fallback_compose(
    category: dict, merchant: dict, trigger: dict,
    customer: Optional[dict], strategy: str
) -> dict:
    owner = merchant.get("identity", {}).get("owner_first_name", "")
    kind = trigger.get("kind", "")
    if customer:
        cname = customer.get("identity", {}).get("name", "")
        return {
            "body": f"Hi {cname}, {merchant.get('identity', {}).get('name', '')} here. Following up — can we connect this week?",
            "cta": "binary_yes_stop",
            "send_as": "merchant_on_behalf",
            "suppression_key": trigger.get("suppression_key", f"fallback:{kind}"),
            "rationale": f"Fallback customer outreach for {kind}"
        }
    views = merchant.get("performance", {}).get("views", 0)
    return {
        "body": f"Hi {owner}, quick update — {views} profile views this month. Want me to suggest the next best move?",
        "cta": "open_ended",
        "send_as": "vera",
        "suppression_key": trigger.get("suppression_key", f"fallback:{kind}"),
        "rationale": f"Fallback merchant nudge for {kind}"
    }


def reply_compose(
    conversation_history: list,
    merchant_message: str,
    merchant: dict,
    category: dict,
    trigger: Optional[dict] = None,
    customer: Optional[dict] = None
) -> dict:
    """Multi-turn reply with auto-reply detection + intent-transition routing."""
    recent_msgs = [
        t.get("message", t.get("body", ""))
        for t in conversation_history[-4:]
        if t.get("from_role") == "merchant" or t.get("from") == "merchant"
    ]
    recent_msgs.append(merchant_message)

    if _detect_auto_reply(recent_msgs):
        identical_count = sum(1 for m in recent_msgs if m.strip() == merchant_message.strip())
        owner = merchant.get("identity", {}).get("owner_first_name", "")
        if identical_count >= 2:
            return {"action": "end", "body": None, "cta": "none",
                    "rationale": "Detected WA Business auto-reply (repeated message). Gracefully exiting."}
        return {
            "action": "send",
            "body": f"Samajh gayi — agar {owner} ji khud message padh rahe ho, reply YES kaijiye 🙏",
            "cta": "binary_yes_stop",
            "rationale": "Suspected auto-reply — human-test message before exit."
        }

    msg_lower = merchant_message.lower()
    decline_signals = ["no thanks", "nahi", "not interested", "stop", "band karo",
                       "mat bhejo", "unsubscribe", "block"]
    if any(sig in msg_lower for sig in decline_signals):
        return {"action": "end", "body": None,
                "rationale": "Merchant declined. Gracefully exiting."}

    intent_signals = ["let's do it", "yes let's", "ok go ahead", "yes please", "haan karo",
                      "kar do", "proceed", "confirm", "go for it", "bilkul", "zaroor"]
    is_intent_transition = any(sig in msg_lower for sig in intent_signals)

    history_text = "\n".join([
        f"[{t.get('from', t.get('from_role', 'unknown'))}]: {t.get('body', t.get('message', ''))}"
        for t in conversation_history[-5:]
    ])

    system = _build_system_prompt()
    user_prompt = f"""MULTI-TURN REPLY MODE
Category: {category.get("slug", "")}
Merchant: {merchant.get("identity", {}).get("name", "")} ({merchant.get("identity", {}).get("owner_first_name", "")})
Languages: {', '.join(merchant.get("identity", {}).get("languages", ["en"]))}

HISTORY:
{history_text}

MERCHANT LATEST: "{merchant_message}"

{"INTENT TRANSITION DETECTED: Merchant committed. ACTION mode — deliver promised artifact immediately, no qualifying questions." if is_intent_transition else ""}

Active offers: {json.dumps([o for o in merchant.get("offers", []) if o.get("status") == "active"])}
Offer catalog: {json.dumps(category.get("offer_catalog", [])[:3])}

Return JSON: {{"action":"send"|"wait"|"end","body":"...","cta":"...","rationale":"..."}}
For wait: include wait_seconds. For end: body can be null."""

    try:
        api_result = get_openrouter_response(system, user_prompt, max_tokens=600)
        raw = api_result["choices"][0]["message"]["content"].strip()
        raw = re.sub(r'^```(?:json)?\s*', '', raw)
        raw = re.sub(r'\s*```$', '', raw)
        return json.loads(raw)
    except Exception:
        return {"action": "send", "body": "Got it! Main aage badh rahi hoon — ek second.",
                "cta": "open_ended", "rationale": "Fallback reply"}


def _detect_auto_reply(messages: list) -> bool:
    if not messages:
        return False
    auto_patterns = [
        "automated assistant", "main ek automated", "i am an automated",
        "bahut-bahut shukriya", "aapki madad ke liye shukriya",
        "thank you for contacting", "dhanyawad", "team tak pahuncha",
        "our team will get back", "we will contact you",
    ]
    msg = messages[-1].lower()
    for pattern in auto_patterns:
        if pattern in msg:
            return True
    if len(messages) >= 2 and messages[-1].strip() == messages[-2].strip() and len(messages[-1]) > 20:
        return True
    return False