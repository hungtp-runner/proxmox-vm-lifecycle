import argparse
import json
import sys
from pathlib import Path

from .client import Client, LifecycleError
from .engine import execute, observe, plan, validate_spec


def main(argv=None):
    parser = argparse.ArgumentParser(description="Offline VM plan or explicit lab execution")
    parser.add_argument("command", choices=["plan", "live-plan", "execute"])
    parser.add_argument("--spec", required=True, type=Path)
    parser.add_argument("--state", type=Path, help="Offline observed state JSON")
    parser.add_argument("--confirm", default="")
    args = parser.parse_args(argv)
    try:
        spec = validate_spec(json.loads(args.spec.read_text()))
        if args.command == "plan":
            if args.state is None:
                raise LifecycleError("Offline planning requires --state")
            result = plan(spec, json.loads(args.state.read_text()))
        else:
            if args.state:
                raise LifecycleError("Live commands must read current API state")
            if args.command == "execute" and args.confirm != spec["action"].upper() + "-" + str(spec["vmid"]):
                raise LifecycleError("Pass the exact ACTION-VMID confirmation")
            client = Client.from_environment()
            result = plan(spec, observe(client, spec)) if args.command == "live-plan" else execute(client, spec, args.confirm)
        print(json.dumps(result, indent=2))
        return 0
    except (LifecycleError, OSError, ValueError, TypeError, KeyError):
        # No traceback, token, path contents or untrusted server response in CLI output.
        print("Lifecycle command failed: validate inputs, credentials and remote state; inspect lab logs for API failures.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
