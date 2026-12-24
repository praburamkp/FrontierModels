# Architecture

## Purpose

FrontierModels is a **fast decision layer** for agentic applications. It chooses between two **frontier decision APIs**—**Jev** (TypeSafe) and **Microsoft-Decision-1** (Azure Foundry)—then returns **calibrated probabilities** over fixed options in **one HTTP call** (SystemOne format). No LLM text-generation chain is required per agent step.

## System context

```text
┌─────────────────────────────────────────────────────────────────┐
│                     Agentic application                          │
│  (planner, tools, memory, human-in-the-loop)                     │
└────────────────────────────┬────────────────────────────────────┘
                             │ state + questions
                             ▼
┌─────────────────────────────────────────────────────────────────┐
│              AgentDecisionOrchestrator (this POC)                    │
│  ┌──────────┐   ┌─────────────┐   ┌──────────┐   ┌─────────────┐  │
│  │  Router  │ → │  Provider   │ → │  Policy  │ → │ AgentAction │  │
│  │ Jev/MD-1 │   │ SystemOne   │   │ act/...  │   │ + timing    │  │
│  └──────────┘   └─────────────┘   └──────────┘   └─────────────┘  │
└────────────┬───────────────────────────────┬────────────────────┘
             │                               │
             ▼                               ▼
    ┌────────────────┐            ┌────────────────────────┐
    │  Jev API       │            │  Microsoft-Decision-1   │
    │  TypeSafe      │            │  Azure Foundry / OpenRouter│
    └────────────────┘            └────────────────────────┘
```

## Package layout

| Path | Responsibility |
|------|----------------|
| `src/frontier_models/router.py` | Utility scoring over cost, latency, performance, deployability; fast deterministic pick |
| `src/frontier_models/orchestrator.py` | Budget, failover, `run_fast_decision()`, shared HTTP client lifecycle |
| `src/frontier_models/providers/` | Jev, Microsoft-Decision-1, Mock (offline) adapters |
| `src/frontier_models/policy.py` | Maps confidence → `act` / `review` / `clarify` |
| `src/frontier_models/report.py` | Test report builder (JSON + Markdown) |
| `src/frontier_models/demo.py` | CLI `frontier-poc` |
| `config/router_weights.yaml` | Backend axis scores and weights |

## Configuration layers

1. **Environment** (`.env`): API keys, `LATENCY_PROFILE`, `FAST_DECISION_MODE`, `DECISION_TIMEOUT_MS`, `FRONTIER_USE_MOCK`.
2. **YAML** (`config/router_weights.yaml`): Per-backend scores and `fast_decision.weights`.
3. **Runtime**: `AgentDecisionOrchestrator.open()` creates pooled `httpx` client with read timeout = budget.

## Backend selection model

Each backend has normalized scores (0–1) on:

- **Cost** — effective $/decision (list price + tokenization)
- **Latency** — profile-specific (`generic_internet` vs `azure_colocated`)
- **Performance** — accuracy/capability (from public benchmarks, tunable)
- **Open deploy** — self-host / any-cloud (both hosted APIs score 0 today)

**Fast mode** (default): uses `fast_decision.weights` (45% latency) and **always** picks the highest utility backend—no random sampling.

## External API contract (SystemOne)

Both providers accept the same shape:

- `state` — text or structured context the agent is deciding about
- `questions` — map of named items (`noul`, `choice`, `score`, …)
- Response `answers` — probabilities per question (e.g. `choice: { "sre": 0.42, ... }`)

Microsoft documents Decision-1 as post-trained **Qwen3.5-9B** for single-pass scoring ([source](https://commandline.microsoft.com/microsoft-decision-1-model-foundry/)). Jev uses the TypeSafe SystemOne endpoint ([docs](https://docs.typesafe.ai/api/system-one)).

## Failure handling

| Event | Behavior |
|-------|----------|
| Primary exceeds `DECISION_TIMEOUT_MS` | If `FAILOVER_ON_TIMEOUT=true`, retry other backend once |
| Budget exceeded (total wall time) | `action` forced to `review` even if model was confident |
| Missing API keys + `FRONTIER_USE_MOCK=true` | `MockDecisionProvider` (deterministic offline probabilities) |

## Security notes

- Secrets only via environment; never commit `.env`.
- Live traffic should use TLS endpoints provided by TypeSafe / Azure.
- Decision outputs are probabilities—downstream tools must still enforce authz on **actions**.

## Extension points

- Add a third `BackendId` + provider for **open-weight** self-hosted models (same SystemOne surface).
- Replace YAML scores with live telemetry (p50 latency, $/1k decisions from the tenant).
- Plug `AgentAction` into the agent framework (LangGraph, Semantic Kernel, custom loop).