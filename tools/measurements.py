import json
import re
import secrets
import time

from tools._lib import STEP_ID, fail, git_ok, main, main_root, milestone_logs, write


def _valid(row):
    if not isinstance(row, dict):
        return False
    plan, step, at = row.get("plan"), row.get("step"), row.get("at")
    if not (isinstance(plan, str) and re.fullmatch(r"M[0-9]{3}-P[0-9]{3}", plan)
            and isinstance(step, str) and step.isascii() and STEP_ID.fullmatch(step)
            and type(at) in (float, int) and 0 <= at < 253402300800):
        return False
    fields = {"kind", "plan", "step", "at"}
    if row.get("kind") == "context":
        selected, full = row.get("selected"), row.get("full")
        return (row.keys() == fields | {"selected", "full"} and type(selected) is int
                and type(full) is int and 0 <= selected <= full and 0 < full <= 2**31)
    return row.get("kind") in ("start", "revert", "close") and row.keys() == fields


def record(kind, plan, step, **counts):
    try:
        stamp = time.time_ns()
        row = dict(kind=kind, plan=plan, step=step, at=stamp / 1e9, **counts)
        if not _valid(row):
            return
        folder = milestone_logs() / "measurements"
        path = folder / f"{stamp:020d}-{secrets.token_hex(8)}.json"
        if folder.resolve() == folder and git_ok("-C", str(main_root()), "check-ignore", "-q", "--", str(path)):
            write(path, json.dumps(row) + "\n")
    except (OSError, RuntimeError, ValueError):
        pass


def events():
    try:
        folder = milestone_logs() / "measurements"
        if folder.resolve() != folder:
            return
        files = sorted(folder.glob("*.json"))
    except (OSError, RuntimeError):
        return
    for path in files:
        try:
            if path.is_symlink() or not path.is_file():
                continue
            with path.open("rb") as stream:
                data = stream.read(513)
            if len(data) <= 512 and _valid(row := json.loads(data)):
                yield row
        except (OSError, ValueError, RecursionError):
            continue


def selftest():
    from tools.measurements_test import selftest as checks

    checks()


def run(args):
    if args != ["selftest"]:
        fail("usage: python -m tools.measurements selftest")
    selftest()


if __name__ == "__main__":
    main(run)
