# Vera Message Engine — magicpin AI Challenge

## What this does

Vera is a message composition engine for magicpin merchants. It receives structured context about a merchant, their customers, and business triggers, then composes the right WhatsApp message for that exact moment.

## How it works

Each incoming trigger is routed to a specialized composition strategy. A `perf_dip` trigger gets different logic than a `recall_due` or `supply_alert`. The message is grounded in real merchant data — their actual CTR vs peers, their specific customer cohort, their active offers — before a single word is written.

### The 4 context layers

```
Category context   → voice rules, offer catalog, peer benchmarks, digest items
Merchant context   → performance signals, subscription state, conversation history
Trigger context    → what happened, urgency level, specific payload data
Customer context   → relationship history, preferences, consent scope (optional)
```

### Architecture

```
Judge Harness
     │
     ▼
FastAPI Bot (bot.py)
     │
     ├── POST /v1/context  → stores category/merchant/customer/trigger payloads
     ├── POST /v1/tick     → routes triggers by urgency, calls composer
     ├── POST /v1/reply    → handles multi-turn conversation
     ├── GET  /v1/healthz  → liveness check
     └── GET  /v1/metadata → bot identity
          │
          ▼
     composer.py
          │
          ├── Trigger → Strategy router (25 kinds → 20 strategies)
          ├── 4-context prompt builder
          ├── OpenRouter GPT-4o at temperature=0
          └── JSON validator + fallback
```

### Strategy routing

Every trigger kind maps to a specific composition approach:

- `research_digest` → clinical peer voice, source citation, connect to patient cohort
- `perf_dip` → reframe seasonal dip, one concrete fix, not vague advice
- `supply_alert` → urgency first, risk-bounded framing, derive affected customer count
- `recall_due` → customer name + language preference, exact slots from payload, real price
- `active_planning_intent` → ACTION mode, deliver complete artifact immediately
- `ipl_match_today` → contrarian insight (Saturday = bad for dine-in, push delivery instead)

### Multi-turn handling

- Auto-reply detection via pattern matching and repeated identical message detection
- Intent transition detection ("yes let's do it" → switch to action mode immediately)
- Graceful exit on decline signals
- 5-turn hard limit

## Files

```
vera-bot/
├── bot.py
├── composer.py
├── requirements.txt
├── Procfile
├── railway.json
├── index.html
├── README.md
├── submission.jsonl
├── build_submission.py
├── judge_simulator.py
├── challenge-brief.md
├── challenge-testing-brief.md
└── dataset/
    ├── categories/  (5 json files)
    ├── merchants_seed.json
    ├── customers_seed.json
    ├── triggers_seed.json
    └── generate_dataset.py
```

## Deployment

```bash
# Railway (free tier)
# 1. Push this repo to GitHub
# 2. New project on railway.app → Deploy from GitHub
# 3. Add environment variable: OPENROUTER_API_KEY = your_key
# 4. Railway gives you a public URL — submit that
```

## Local testing

```bash
pip install -r requirements.txt
set OPENROUTER_API_KEY=your_key    # Windows
uvicorn bot:app --port 8080

# Open browser: http://127.0.0.1:8080/

```

## Design decisions

**In-memory state only** — no Redis or database. Simple, fast, sufficient for a 60-minute evaluation window. State resets on restart, acceptable for this use case.

**One LLM call per compose** — full context injected directly rather than a retrieval layer. Works at this dataset size. At 10x scale, RAG over digest items would be worth adding.

**Temperature=0** — deterministic outputs. The judge scores consistency across replay scenarios, so variance hurts.

**Strategy hints in the prompt** — rather than hoping the model figures out the right approach per trigger, the prompt specifies the exact strategy and what to optimize for. Gives consistent, predictable outputs.