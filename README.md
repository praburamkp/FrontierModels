# FrontierModels

Proof-of-concept for **fast, probabilistic frontier decision-making** in agentic applications. The repository compares and routes between two hosted **decision-scoring** APIs—**Jev** (TypeSafe) and **Microsoft-Decision-1** (Azure Foundry)—instead of using general-purpose LLMs for every routing, classification, or gating step.

Both models expose a **SystemOne** interface: send `state` plus fixed `questions`, receive **calibrated probabilities** per option in a **single HTTP call**. This POC scores which backend to use, enforces a latency budget, and maps confidence to **act / review / clarify** for the agent loop.

---

## What this repository contains

| Area | Purpose |
|------|---------|
| **`src/frontier_models/`** | Router, orchestrator, Jev / Microsoft / mock providers, report generator, CLI |
| **`config/router_weights.yaml`** | Axis scores (cost, latency, performance, deployability) and fast-decision weights |
| **`docs/`** | [Architecture](docs/architecture.md), [workflow](docs/workflow.md), [flowcharts](docs/flowchart.md), [testing](docs/testing.md), [evaluation](docs/evaluation.md) |
| **`docs/reports/`** | Generated and sample test reports (Markdown + JSON) for team review |

**Not in scope:** training models, open-weight hosting, or a full agent framework—the POC is the **decision layer** that sits in front of tools and sub-agents.

---

## Parameters tested

Evaluation runs through `frontier-poc` (mock by default; live when API keys are set). Reports capture the following.

### 1. Frontier selection (router)

| Parameter | Source | What it measures |
|-----------|--------|------------------|
| **Cost** | `router_weights.yaml` + `usage.input_tokens` | List price ($0.042/M input, free output for both) and effective token load |
| **Latency** | `LATENCY_PROFILE`, `decision_latency_ms`, `total_elapsed_ms` | End-to-end speed under `generic_internet` vs `azure_colocated` assumptions |
| **Performance** | YAML performance axis; `confidence`; `raw_answers` | Accuracy/capability priors from public benchmarks; task-level probabilities in reports |
| **Open deploy / any cloud** | `open_deploy` axis (both APIs = 0 today) | Whether weights can run self-hosted on arbitrary cloud (neither hosted SKU qualifies) |

Router **utility** combines those axes with weights from `fast_decision` (default: **20% cost, 45% latency, 25% performance, 10% open deploy**). With `FAST_DECISION_MODE=true`, the highest-utility backend is chosen **deterministically** (no random routing).

### 2. Runtime behavior (orchestrator)

| Parameter | Config / output field |
|-----------|-------------------------|
| Decision timeout | `DECISION_TIMEOUT_MS`, `fast_decision.timeout_ms` |
| Questions per call | `MAX_QUESTIONS_PER_CALL` (default 3) |
| Failover | `FAILOVER_ON_TIMEOUT` → `failover_used` in report |
| Budget compliance | `within_budget` |
| Agent control signal | `action`: `act` / `review` / `clarify` from `act_threshold` (0.85), `defer_threshold` (0.55) |

### 3. Scenario dimensions (report suite)

| Scenario | CLI |
|----------|-----|
| Public-internet agent placement | `LATENCY_PROFILE=generic_internet` or `--suite` |
| Azure co-located agent | `LATENCY_PROFILE=azure_colocated` |
| Backend A/B on same input | `--compare` (shadow run on alternate provider) |

Sample committed output: [docs/reports/sample-frontier-report-suite.md](docs/reports/sample-frontier-report-suite.md).

### 4. External reference benchmarks (documented, not re-run here)

Public data used to calibrate YAML scores: [Microsoft-Decision-1 announcement](https://commandline.microsoft.com/microsoft-decision-1-model-foundry/), [JevBench](https://benchmarkheaven.com/jev-models/all). Live proof requires keys and `FRONTIER_USE_MOCK=false`.

---

## When to prefer Jev vs Microsoft-Decision-1 (Azure & GCP)

Frontier models are **hosted APIs**, not VMs in the project account. “Deploy on Azure and GCP” means **where the agent runs** and **which API endpoint** it calls. Use **`LATENCY_PROFILE`** per environment (`azure_colocated` on Azure, `generic_internet` on GCP).

### By cloud where the agent runs

| Agent runs on | Prefer | Use the other when |
|---------------|--------|---------------------|
| **Azure** (AKS, App Service, Azure Functions, Foundry-adjacent region) | **Microsoft-Decision-1** (Foundry deployment in the same region) | **Jev** for calibration-critical gates, shadow A/B (`--compare`), or Foundry quota / outage failover |
| **GCP** (GKE, Cloud Run, Cloud Functions) | **Jev** (TypeSafe SystemOne over HTTPS) | **Microsoft-Decision-1** via [OpenRouter](https://openrouter.ai/microsoft/microsoft-decision-1) or cross-cloud Foundry only if latency SLO allows (typically secondary) |
| **Both clouds (same codebase)** | **Split defaults:** MD-1 on Azure, Jev on GCP (env-specific `LATENCY_PROFILE` + backend override) | Central router in this POC picks per `router_weights.yaml`; override with `force_backend` per platform if needed |

### Decision criteria (frontier model selection)

| Criterion | Prefer **Microsoft-Decision-1** | Prefer **Jev** |
|-----------|-----------------------------------|----------------|
| **Lowest latency** | Agent in **Azure**, same region as Foundry (`LATENCY_PROFILE=azure_colocated`) | Agent on **GCP** or far from Azure; single stable HTTPS path without Azure coupling |
| **Cost at equal list price** | Often fewer input tokens per request | Comparable list price; may use more tokens on short prompts |
| **Accuracy (vendor 36-bench)** | Slightly higher mean accuracy in Microsoft’s suite | Competitive; strong on JevBench capability tiers |
| **Calibration (act vs escalate)** | Good; slightly behind Jev on some charts | **Stronger** calibration for confidence thresholds |
| **Billing & compliance** | Azure subscription, Microsoft enterprise agreements | TypeSafe API; simpler path for **GCP-only** spend lines |
| **Operational ownership** | Azure AI / Foundry team | Platform or agent team via API key |
| **Open-source / self-host** | Not available (hosted SKU) | Not available (hosted SKU); both need open-weight add-on for on-cluster inference |

### Multi-cloud deployment pattern (Azure + GCP)

| Layer | Azure footprint | GCP footprint |
|-------|-----------------|---------------|
| **Default frontier API** | Microsoft-Decision-1 (`AZURE_OPENAI_*`, deployment in target region) | Jev (`TYPESAFE_API_KEY`) |
| **Router profile** | `LATENCY_PROFILE=azure_colocated` | `LATENCY_PROFILE=generic_internet` |
| **Failover** | `FAILOVER_ON_TIMEOUT=true` → Jev | Same → optional OpenRouter MD-1 or skip if cross-cloud latency fails SLO |
| **Secrets** | Azure Key Vault → Foundry keys | Secret Manager → TypeSafe key |
| **Validation** | `frontier-poc --report --profile azure_colocated` from a build agent in Azure | Same with `--profile generic_internet` from GCP CI |

```text
                    ┌─────────────────────────────────────┐
                    │     AgentDecisionOrchestrator        │
                    │  (shared code, env-specific config)  │
                    └──────────────┬──────────────────────┘
           Azure agent             │              GCP agent
                    ▼              ▼              ▼
        Microsoft-Decision-1      │         Jev (TypeSafe)
        (Foundry, co-located)     │         (internet API)
                    └──────────────┴──────────────┘
                           optional failover path
```

---

## Team recommendation: tool selection

Use this as the **final call slide** after reviewing a report from `frontier-poc --report --suite` (and live runs if APIs are configured).

### Executive summary (Azure + GCP)

| Cloud | Primary frontier decision API | Secondary / failover |
|-------|------------------------------|----------------------|
| **Azure** | **Microsoft-Decision-1** | Jev |
| **GCP** | **Jev** | Microsoft-Decision-1 (only if measured latency & compliance allow) |

### Decision summary (by priority)

| If the priority is… | Recommended frontier decision API | Rationale |
|---------------------|-----------------------------------|-----------|
| **Agent on Azure / Foundry (same region)** | **Microsoft-Decision-1** | Highest latency score under `azure_colocated`; vendor SLO and in-region ~85 ms target; strong cost position (fewer input tokens per request at same list price) |
| **Agent on GCP** | **Jev** | No first-party Foundry in GCP; avoid mandatory cross-cloud hop for every decision |
| **Best calibration / gating (when to act vs escalate)** | **Jev** (e.g. 1.16) | Stronger calibration in vendor and JevBench comparisons; higher JevBench capability tier for hosted Jev |
| **Lowest operational cost at scale** | **Microsoft-Decision-1** on Azure; **either** on GCP after token/latency bake-off | Same list price; MD-1 often wins on tokens on Azure paths |
| **One API surface in code** | **Both** — same SystemOne request shape | Swap endpoint and auth per cloud via env config |
| **Open-source weights, deploy on any cloud** | **Neither** SKU alone | Add self-hosted open-weight Jev-class model on AKS/GKE if required |

### Recommended default for this POC

For **fast agentic control** (routing, triage, verification) with the default fast-decision weights:

1. **Azure:** **Microsoft-Decision-1** primary; **Jev** failover and calibration-heavy steps.
2. **GCP:** **Jev** primary; evaluate **Microsoft-Decision-1** only through OpenRouter if a bake-off beats latency SLO.
3. **Architecture:** Single SystemOne call per step; **do not** chain an LLM for the same binary/choice decision; use `act_threshold` to limit automated actions.

**Neither provider replaces** an LLM for open-ended reasoning—they **replace slow LLM calls** for structured decisions.

### Before production sign-off

- [ ] Run `frontier-poc --report --suite --compare` with **live** keys on representative `state` / `questions`
- [ ] Confirm p95 `decision_latency_ms` meets the agent SLO for the chosen profile
- [ ] Validate act error rate on a labeled set at `act_threshold=0.85`
- [ ] Attach `docs/reports/frontier-report-*.md` to the architecture review

---

## Quick start

```powershell
cd d:\Code\FrontierModels
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e .
frontier-poc --report --suite
```

Documentation index: [docs/README.md](docs/README.md).

## Live APIs

Copy `.env.example` → `.env`. Set `FRONTIER_USE_MOCK=false` when keys are present.

| Backend | Env vars |
|---------|----------|
| Jev | `TYPESAFE_API_KEY`, optional `JEV_MODEL` |
| Microsoft-Decision-1 | `AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_API_KEY`, `AZURE_DECISION_DEPLOYMENT` |

## Programmatic use

```python
import asyncio
from frontier_models import AgentDecisionOrchestrator

async def main():
    async with AgentDecisionOrchestrator.open() as orch:
        out = await orch.run_fast_decision(
            state="...",
            questions={"route": {"type": "choice", ...}},
            focus_question="route",
        )
        print(out.action, out.total_elapsed_ms, out.within_budget)

asyncio.run(main())
```

## References

- [Microsoft-Decision-1 announcement](https://commandline.microsoft.com/microsoft-decision-1-model-foundry/)
- [JevBench leaderboard](https://benchmarkheaven.com/jev-models/all)
- [TypeSafe System One API](https://docs.typesafe.ai/api/system-one)