"""Maintenance entry for a separately approved pristine installation.

This command only delegates to the existing protected initialization API.
It creates no decisions, grants, credentials, services or network connections.
It is not a migration or cutover command. After any failed initialization,
inspect durable state before another attempt.
"""
import argparse
import json
from pathlib import Path
import os
import sys

from .fresh_install_initialize import initialize_fresh_chat


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--decision", type=Path, required=True,
                        help="Existing independently approved protected initialization decision")
    parser.add_argument("--config", type=Path, required=True,
                        help="Existing reviewed protected worker configuration")
    args = parser.parse_args(argv)
    if os.geteuid() == 0:
        parser.error("run as the dedicated data owner, not root")
    if any(not p.is_absolute() for p in (args.root, args.decision, args.config)):
        parser.error("absolute installation paths required")
    try:
        receipt = initialize_fresh_chat(args.root, decision_path=args.decision,
                                        config_path=args.config)
    except Exception:
        # Never include policy details or exception data in maintenance logs.
        print(json.dumps({"state": "initialization_not_confirmed",
                          "release_authorized": False,
                          "action": "inspect durable state; do not automatically retry"}),
              file=sys.stderr)
        return 2
    print(json.dumps(receipt, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
