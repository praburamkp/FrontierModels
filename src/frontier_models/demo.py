from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path

from frontier_models.orchestrator import AgentDecisionOrchestrator
from frontier_models.report import build_full_report, write_report_files
from frontier_models.router import BackendId
from frontier_models.settings import Settings

SAMPLE_STATE = (
    "Our checkout API returns 500 errors for all EU customers since 09:15 UTC. "
    "Revenue impact is roughly $40k/hour."
)

# Fast path: minimal questions in one SystemOne request (decision models are built for this).
FAST_QUESTIONS = {
    "route": {
        "type": "choice",
        "instructions": "Which specialist agent should handle this next?",
        "criteria": {
            "sre": "Infrastructure or outage",
            "billing": "Payments",
            "support": "General",
            "security": "Security",
        },
    },
    "is_sev1": {
        "type": "noul",
        "instructions": "Severity-1 business-critical outage",
    },
}

FULL_QUESTIONS = {
    **FAST_QUESTIONS,
    "urgency": {
        "type": "score",
        "instructions": "Operational urgency",
        "criteria": ["Low", "Medium", "High", "Critical"],
    },
}


def _print_json(data: object) -> None:
    print(json.dumps(data, indent=2, default=str))


async def run_report(
    *,
    report_dir: Path,
    compare: bool,
    full: bool,
    suite: bool,
    profile: str | None,
) -> tuple[Path, Path]:
    settings = Settings()
    questions = FULL_QUESTIONS if full else FAST_QUESTIONS
    if suite:
        profiles = ["generic_internet", "azure_colocated"]
    elif profile:
        profiles = [profile]
    else:
        profiles = [settings.latency_profile]

    report = await build_full_report(
        settings=settings,
        state=SAMPLE_STATE,
        questions=questions,
        profiles=profiles,
        compare=compare,
    )
    return write_report_files(report, report_dir)


async def run_demo(*, profile: str | None, compare: bool, full: bool) -> None:
    settings = Settings()
    if profile:
        settings.latency_profile = profile

    questions = FULL_QUESTIONS if full else FAST_QUESTIONS

    async with AgentDecisionOrchestrator.open(settings=settings) as orchestrator:
        print(orchestrator.explain_routing())
        print()

        result = await orchestrator.run_fast_decision(
            SAMPLE_STATE,
            questions,
            focus_question="route",
        )
        print(
            f"Backend: {result.backend} | action={result.action} | "
            f"confidence={result.confidence:.2f} | "
            f"decision={result.decision_latency_ms:.1f}ms total={result.total_elapsed_ms:.1f}ms "
            f"budget_ok={result.within_budget}"
        )
        print(f"Route: {result.route_rationale}")
        print()
        _print_json(result.model_dump())

        if compare:
            print("\n--- Shadow (other backend, forced) ---")
            primary = BackendId(result.backend)
            other = (
                BackendId.JEV
                if primary == BackendId.MICROSOFT_DECISION_1
                else BackendId.MICROSOFT_DECISION_1
            )
            shadow = await orchestrator.run_fast_decision(
                SAMPLE_STATE,
                questions,
                focus_question="route",
                force_backend=other,
            )
            _print_json(shadow.model_dump())


def main() -> None:
    parser = argparse.ArgumentParser(
        description="FrontierModels fast decision POC (Jev vs Microsoft-Decision-1)",
    )
    parser.add_argument(
        "--profile",
        choices=["generic_internet", "azure_colocated"],
        help="Latency profile for router scoring",
    )
    parser.add_argument(
        "--compare",
        action="store_true",
        help="Also run the non-selected backend (shadow; slower, debug only)",
    )
    parser.add_argument(
        "--full",
        action="store_true",
        help="Include extra scored question (still one HTTP call)",
    )
    parser.add_argument(
        "--report",
        action="store_true",
        help="Write JSON + Markdown report under --report-dir",
    )
    parser.add_argument(
        "--report-dir",
        type=Path,
        default=Path("docs/reports"),
        help="Output folder for --report (default: docs/reports/)",
    )
    parser.add_argument(
        "--suite",
        action="store_true",
        help="With --report: run both latency profiles in one report",
    )
    args = parser.parse_args()

    if args.report:
        json_path, md_path = asyncio.run(
            run_report(
                report_dir=args.report_dir,
                compare=args.compare,
                full=args.full,
                suite=args.suite,
                profile=args.profile,
            )
        )
        print("Report written:")
        print(f"  Markdown: {md_path.resolve()}")
        print(f"  JSON:     {json_path.resolve()}")
        print()
        print(md_path.read_text(encoding="utf-8"))
        return

    asyncio.run(run_demo(profile=args.profile, compare=args.compare, full=args.full))


if __name__ == "__main__":
    main()