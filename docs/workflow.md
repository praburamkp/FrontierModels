# Workflow

## Agent step lifecycle

Each **fast decision step** is one orchestrator call. The agent loop typically looks like:

1. **Observe** — build `state` (user message, ticket, tool output, screen summary).
2. **Ask** — define 1–3 `questions` (route, severity, allow/deny).
3. **Decide** — `run_fast_decision(state, questions)`.
4. **Act** — branch on `AgentAction.action` and `chosen_label`.

## Detailed workflow

### Phase A — Prepare input

| Input | Guideline |
|-------|-----------|
| `state` | Keep focused; long state increases tokens and latency. |
| `questions` | Batch related decisions; max `MAX_QUESTIONS_PER_CALL` (default 3). |
| `focus_question` | Which answer drives the next agent edge (e.g. `"route"`). |

### Phase B — Frontier route (local, no network)

1. Load `router_weights.yaml` and `.env` profile (`LATENCY_PROFILE`).
2. Compute utility per backend (fast weights if `FAST_DECISION_MODE=true`).
3. Select backend deterministically (highest utility).
4. Record `route_rationale` and `route_utility` on the result.

**Typical outcomes:**

- Agent on **Azure** beside Foundry → `azure_colocated` favors **Microsoft-Decision-1**.
- Agent on **public internet** → often near-tie; cost/latency composite may still favor MD-1 in this POC’s default scores.

### Phase C — Single SystemOne call

1. Trim questions to cap.
2. POST to selected provider (`JevProvider` or `MicrosoftDecisionProvider`).
3. Enforce `asyncio.wait_for(..., timeout=budget)`.
4. On `TimeoutError`, optional failover to the other backend **once**.

### Phase D — Policy mapping

From the focus question’s probability distribution:

| Condition | `action` |
|-----------|----------|
| `confidence >= 0.85` (configurable) | `act` — run tool / sub-agent |
| `0.55 <= confidence < 0.85` | `review` — human or stronger model |
| `confidence < 0.55` | `clarify` — gather more state |

If total elapsed time exceeds budget → `review` (safety over speed).

### Phase E — Agent continues

```text
act      → invoke tool graph node (e.g. route to SRE agent)
review   → queue for human / escalate model
clarify  → ask user or run information-gathering tool
```

## Example: incident triage (POC sample)

**State:** EU checkout 500 errors, revenue impact.

**Questions:**

- `route` (choice): sre / billing / support / security
- `is_sev1` (noul): business-critical outage?

**Outcome:** probabilities over teams + sev flag in **one** round-trip; agent routes to top `choice` when `action=act`.

## Operational modes

| Mode | When | How |
|------|------|-----|
| Mock | Dev / CI | `FRONTIER_USE_MOCK=true` or no keys |
| Live Jev | TypeSafe tenant | `TYPESAFE_API_KEY`, `FRONTIER_USE_MOCK=false` |
| Live MD-1 | Azure Foundry | `AZURE_OPENAI_*`, deployment name |
| Shadow compare | Evaluation only | CLI `--compare` (doubles latency—not for production hot path) |

## Report workflow

For documentation and sign-off:

```powershell
frontier-poc --report --suite
```

Artifacts land in `docs/reports/` (see [reports/README.md](reports/README.md)).