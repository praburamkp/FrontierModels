from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from frontier_models.orchestrator import AgentDecisionOrchestrator
from frontier_models.router import BackendId
from frontier_models.schemas import AgentAction
from frontier_models.settings import Settings


async def run_scenario(
    settings: Settings,
    state: str,
    questions: dict[str, Any],
    *,
    profile: str,
    compare: bool,
) -> dict[str, Any]:
    settings.latency_profile = profile
    async with AgentDecisionOrchestrator.open(settings=settings) as orchestrator:
        routing_explanation = orchestrator.explain_routing()
        utilities = [
            {"backend": b.value, "utility": round(u, 4)}
            for b, u in orchestrator.router.rank()
        ]
        primary = await orchestrator.run_fast_decision(
            state, questions, focus_question="route"
        )
        shadow: AgentAction | None = None
        if compare:
            other = (
                BackendId.JEV
                if BackendId(primary.backend) == BackendId.MICROSOFT_DECISION_1
                else BackendId.MICROSOFT_DECISION_1
            )
            shadow = await orchestrator.run_fast_decision(
                state, questions, focus_question="route", force_backend=other
            )

    return {
        "latency_profile": profile,
        "routing_explanation": routing_explanation,
        "utilities": utilities,
        "primary": primary.model_dump(),
        "shadow": shadow.model_dump() if shadow else None,
    }


async def build_full_report(
    *,
    settings: Settings,
    state: str,
    questions: dict[str, Any],
    profiles: list[str],
    compare: bool,
) -> dict[str, Any]:
    scenarios = []
    for profile in profiles:
        scenarios.append(
            await run_scenario(settings, state, questions, profile=profile, compare=compare)
        )

    return {
        "generated_at": datetime.now(UTC).isoformat(),
        "mode": "mock" if settings.use_mock() else "live",
        "fast_decision_mode": settings.fast_decision_mode,
        "decision_timeout_ms": settings.decision_timeout_ms,
        "state_preview": state[:200] + ("..." if len(state) > 200 else ""),
        "question_count": len(questions),
        "scenarios": scenarios,
    }


def render_markdown_report(report: dict[str, Any]) -> str:
    lines = [
        "# FrontierModels test report",
        "",
        f"- **Generated:** {report['generated_at']}",
        f"- **Mode:** {report['mode']}",
        f"- **Fast decision:** {report['fast_decision_mode']}",
        f"- **Budget:** {report['decision_timeout_ms']} ms",
        f"- **Sample state:** {report['state_preview']}",
        "",
    ]

    for sc in report["scenarios"]:
        p = sc["primary"]
        lines.extend(
            [
                f"## Profile: `{sc['latency_profile']}`",
                "",
                "### Routing",
                "",
                "```",
                sc["routing_explanation"],
                "```",
                "",
                "### Decision",
                "",
                f"| Field | Value |",
                f"|-------|-------|",
                f"| Backend | `{p['backend']}` |",
                f"| Agent action | **{p['action']}** |",
                f"| Route choice | `{p['chosen_label']}` |",
                f"| Confidence | {p['confidence']:.4f} |",
                f"| Decision latency | {p.get('decision_latency_ms', 0):.1f} ms |",
                f"| Total elapsed | {p.get('total_elapsed_ms', 0):.1f} ms |",
                f"| Within budget | {p.get('within_budget')} |",
                f"| Failover used | {p.get('failover_used')} |",
                f"| Route rationale | {p['route_rationale']} |",
                "",
            ]
        )
        if sc.get("shadow"):
            s = sc["shadow"]
            lines.extend(
                [
                    "### Shadow backend (compare)",
                    "",
                    f"- Backend: `{s['backend']}` → `{s['chosen_label']}` "
                    f"(confidence {s['confidence']:.4f}, {s.get('total_elapsed_ms', 0):.1f} ms)",
                    "",
                ]
            )

    lines.append("---")
    lines.append("*Full JSON alongside this file has complete probability vectors.*")
    return "\n".join(lines)


def write_report_files(report: dict[str, Any], report_dir: Path) -> tuple[Path, Path]:
    report_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    json_path = report_dir / f"frontier-report-{stamp}.json"
    md_path = report_dir / f"frontier-report-{stamp}.md"

    import json

    json_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    md_path.write_text(render_markdown_report(report), encoding="utf-8")
    return json_path, md_path