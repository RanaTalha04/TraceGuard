#!/usr/bin/env python3
"""TraceGuard CLI.

    python run.py --events data/events.jsonl --tenant T1 --order O-201 \\
        --question "Was this order paid?"
"""

from __future__ import annotations

import argparse
import json
import sys

from traceguard.llm import MockLLM, RuleBasedModel
from traceguard.loader import load_file
from traceguard.tools import SIMULATIONS, EventStore, FlakyToolStore
from traceguard.workflow import RetryPolicy, investigate


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Investigate the financial state of an order.")
    p.add_argument("--events", required=True, help="Path to a JSONL event file")
    p.add_argument("--tenant", required=True)
    p.add_argument("--order", required=True)
    p.add_argument("--question", default="What is the status of this order?")
    p.add_argument("--model", choices=["rule-based", "mock-llm"], default="rule-based")
    p.add_argument("--simulate-failure", choices=sorted(SIMULATIONS), help="Inject a tool fault to demo retries/fallback")
    p.add_argument("--timeout", type=float, default=2.0, help="Per tool call timeout in seconds")
    p.add_argument("--trace", action="store_true", help="Print the tool-call trace to stderr")
    args = p.parse_args(argv)

    try:
        loaded = load_file(args.events)
    except OSError as exc:
        print(json.dumps({"error": f"cannot read events file: {exc.strerror or exc}"}), file=sys.stderr)
        return 2

    tools = EventStore(loaded)
    policy = RetryPolicy(timeout_s=args.timeout)
    if args.simulate_failure:
        tools = FlakyToolStore(tools, SIMULATIONS[args.simulate_failure], hang_s=args.timeout + 0.5)

    model = MockLLM() if args.model == "mock-llm" else RuleBasedModel()
    result = investigate(tools, args.tenant, args.order, args.question, model=model, policy=policy)

    if args.trace:
        for call in result.trace:
            print(f"[trace] {call.tool} attempt {call.attempt}: {call.outcome} {call.detail}".rstrip(), file=sys.stderr)
    print(json.dumps(result.output(), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
