"""Ordinary Python entry point. Validation never imports GIS or runs an executable."""
import argparse
import json
import os
import subprocess
import sys

from contract import require, unique_keys, validate


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=("validate", "run"))
    p.add_argument("config", help="UTF-8 job JSON")
    p.add_argument("--confirm-desktop-export", action="store_true")
    args = p.parse_args(argv)
    require(args.action != "run" or args.confirm_desktop_export,
            "Run requires --confirm-desktop-export as well as a real user request")
    with open(args.config, encoding="utf-8-sig") as f:
        job = json.load(f, object_pairs_hook=unique_keys)
    validate(job)
    if args.action == "validate":
        print("Static config/path/digest checks only; product version, native files and exports NOT tested.")
        return
    worker = os.path.join(os.path.dirname(os.path.abspath(__file__)), "worker.py")
    subprocess.run([job["interpreter"], "-B", worker, "--confirmed-desktop-export"],
                   input=json.dumps(job, ensure_ascii=True).encode("ascii"), check=True)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, subprocess.CalledProcessError) as e:
        sys.exit(str(e))
