# Evaluation

How to judge **Jev vs Microsoft-Decision-1** (and this router) for **fast agentic decision-making**.

## Evaluation goals

| Goal | Metric in POC | Broader benchmark |
|------|---------------|-------------------|
| Speed | `decision_latency_ms`, `total_elapsed_ms`, `within_budget` | p50/p95 from the deployment region |
| Cost | `usage.input_tokens`, YAML cost axis | $/1k decisions ([JevBench](https://benchmarkheaven.com/jev-models/all)) |
| Quality | `confidence`, `raw_answers` | Accuracy, calibration ([MS post](https://commandline.microsoft.com/microsoft-decision-1-model-foundry/), JevBench) |
| Control | `action` distribution | False act rate on held-out tasks |
| Reliability | `failover_used` | Timeout rate, 429 handling |

## Reference benchmark summary (public sources)

Use these to **tune** `config/router_weights.yaml`, not as guarantees on a specific workload.

### Microsoft-published (36 benchmarks)

| Model | Mean accuracy | Median latency (vendor) | Calibration |
|-------|---------------|-------------------------|-------------|
| Microsoft-Decision-1 | 83.5% | 85 ms (in-region Foundry) | 92.2 |
| Jev 1.13.0 | 82.3% | 240 ms (JevBench-adj.) | 93.7 |

Source: [Microsoft-Decision-1 announcement](https://commandline.microsoft.com/microsoft-decision-1-model-foundry/) (appendix chart).

### JevBench (independent harness)

| Model | Capability (example) | ~$/1k decisions | Notes |
|-------|----------------------|------------------|--------|
| Jev 1.16.0 | 89.4 | ~0.044 | Hosted API |
| Microsoft-Decision-1 | 70.8–77.4 | ~0.013–0.019 | Foundry API row varies by draw |

Source: [JevBench all models](https://benchmarkheaven.com/jev-models/all).

**Interpretation:** Vendor and harness numbers differ in network path, task mix, and scoring. Re-evaluate on the same `state`/`questions`.

## POC scoring model (router utilities)

Default **fast_decision** weights:

```yaml
cost: 0.20
latency: 0.45
performance: 0.25
open_deploy: 0.10
```

Backends are scored 0–1 per axis in `router_weights.yaml`, then combined. Example outcomes:

| Profile | Typical winner | Why |
|---------|----------------|-----|
| `azure_colocated` | Microsoft-Decision-1 | High latency score (0.90) on axis |
| `generic_internet` | Often close / MD-1 slight edge | Cost + latency composite in default YAML |

Re-run `frontier-poc --report --suite` after any YAML edit to capture new utilities in the report.

## Policy evaluation

Thresholds in `config/router_weights.yaml`:

| Threshold | Default | Meaning |
|-----------|---------|---------|
| `act_threshold` | 0.85 | Auto-act only when model is highly confident |
| `defer_threshold` | 0.55 | Below → `clarify` |

Evaluate policy on labeled tasks:

1. Export JSON reports for N labeled scenarios.
2. Compare `chosen_label` vs gold label.
3. Measure **automation rate** (`action==act`) vs **error rate** on acts.

## Recommended evaluation procedure

### Phase 1 — POC regression (mock)

```powershell
frontier-poc --report --suite
```

Store `docs/reports/frontier-report-*.json` in version control or CI artifacts for diff.

### Phase 2 — Live latency SLO

1. Set `LATENCY_PROFILE` to match deployment.
2. Run 50+ reports; record p50/p95 of `decision_latency_ms`.
3. Set `DECISION_TIMEOUT_MS` to p95 + margin.

### Phase 3 — Task accuracy

1. Build 30–100 labeled `state` + `questions` from production (anonymized).
2. Run both backends with `--compare` in report mode.
3. Pick backend with better **Brier score** / accuracy on focus question.

### Phase 4 — Cost

1. Sum `usage.input_tokens` per scenario.
2. Multiply by $0.042 / 1M input (both list same price; effective cost differs by token count).

## Open-source / any-cloud criterion

Neither Jev nor Microsoft-Decision-1 weights are self-hosted in this POC (`open_deploy: 0`). If you require deploy-anywhere, extend the router with open-weight models from [JevBench open weights](https://benchmarkheaven.com/jev-models/open-weights) and re-run evaluation.

## Report fields for evaluation dashboards

| JSON path | Use |
|-----------|-----|
| `scenarios[].primary.confidence` | Calibration checks |
| `scenarios[].primary.raw_answers` | Full distribution |
| `scenarios[].utilities` | Router sensitivity |
| `scenarios[].shadow` | A/B when `--compare` |
| `mode` | mock vs live |

## Sign-off checklist

- [ ] Report suite passes in mock for CI
- [ ] Live report meets latency SLO in target region
- [ ] Labeled set: acceptable act error rate at chosen `act_threshold`
- [ ] Failover tested (induced timeout or slow endpoint)
- [ ] `router_weights.yaml` reviewed and versioned with report snapshot