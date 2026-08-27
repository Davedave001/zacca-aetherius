"""Operator CLI for local-agent mode (Build Phase 4).

For the lender's own IT staff: run analyses, inspect flags, export the audit trail —
without a cloud round-trip. Entry point registered in pyproject as `zacca-dcs`.

Requires the `cli` extra: pip install -e ".[cli]".
"""

from __future__ import annotations


def main() -> None:
    """CLI entry point. TODO(Phase 4): build with typer.

    Planned commands:
      zacca-dcs analyze <case>      # run the agent, print flags + audit-trail id
      zacca-dcs audit export <id>   # PROV-O export of a decision graph
      zacca-dcs healthcheck         # verify connector scopes + consent config
    """
    raise NotImplementedError("Build Phase 4 — see PHASES.md")


if __name__ == "__main__":
    main()
