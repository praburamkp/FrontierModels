# Testing

## Prerequisites

```powershell
cd d:\Code\FrontierModels
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e .
```

## Test matrix

| Test | Command | Expected |
|------|---------|----------|
| Smoke (console) | `frontier-poc` | Routing explanation + JSON; `fast_path: true` |
| Azure profile | `frontier-poc --profile azure_colocated` | MD-1 utility clearly higher |
| Full questions | `frontier-poc --full` | 3 questions, still one HTTP call |
| Report (single) | `frontier-poc --report` | Files under `docs/reports/` |
| Report (suite) | `frontier-poc --report --suite` | Two profiles in one report |
| Shadow | `frontier-poc --report --suite --compare` | Primary + shadow per profile |

## Mock mode (default)

No API keys required when:

- `FRONTIER_USE_MOCK=true` (default in `.env.example`), or
- No keys configured.

Mock provider returns **deterministic** probabilities from a hash of `state` + question names. Use mock for:

- CI pipelines
- Architecture demos
- Router/policy regression (stable outputs)

## Live integration testing

1. Copy `.env.example` → `.env`.
2. Configure at least one backend:

```env
FRONTIER_USE_MOCK=false
TYPESAFE_API_KEY=...

# and/or
AZURE_OPENAI_ENDPOINT=https://RESOURCE_NAME.openai.azure.com
AZURE_OPENAI_API_KEY=...
AZURE_DECISION_DEPLOYMENT=Microsoft-Decision-1
LATENCY_PROFILE=azure_colocated
```

3. Run:

```powershell
frontier-poc --report --suite
```

4. Verify report `mode: live` and realistic `decision_latency_ms`.

## What to assert manually

| Field | Healthy signal |
|-------|----------------|
| `within_budget` | `true` under normal network |
| `failover_used` | `false` unless primary slow |
| `action` | Matches expected risk posture for sample ticket |
| `raw_answers.route.choice` | Sums ≈ 1.0 for choice questions |
| `usage.input_tokens` | Stable for fixed prompt sizes |

## Programmatic test (embed in the agent)

```python
import asyncio
from frontier_models import AgentDecisionOrchestrator

async def test_step():
    async with AgentDecisionOrchestrator.open() as orch:
        out = await orch.run_fast_decision(
            "Payment webhook failing",
            {
                "route": {
                    "type": "choice",
                    "instructions": "Owner team",
                    "criteria": {"sre": "infra", "billing": "payments"},
                }
            },
            focus_question="route",
        )
        assert out.fast_path
        assert out.total_elapsed_ms is not None
        assert out.action in ("act", "review", "clarify")

asyncio.run(test_step())
```

## Reports as test artifacts

Generated reports are the **authoritative POC test output**:

- **Markdown** — human review, attach to design docs
- **JSON** — automation, dashboards, diff across config changes

See [reports/README.md](reports/README.md).

## Troubleshooting

| Symptom | Check |
|---------|--------|
| `ModuleNotFoundError` | `pip install -e .` from repo root |
| Live call fails 401 | API key / Entra token / Foundry deployment name |
| Always mock | `FRONTIER_USE_MOCK` and key presence |
| Timeout + failover | Increase `DECISION_TIMEOUT_MS` or fix region latency |
| `RuntimeError` shared client | Use `async with AgentDecisionOrchestrator.open()` for live APIs |