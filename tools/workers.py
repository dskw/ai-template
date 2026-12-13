import argparse
import hashlib
import json
import re
import sqlite3
import tempfile
from pathlib import Path, PureWindowsPath

from tools._lib import ROOT, Fail, any_match, fail, git, git_ok, head, main, milestone_logs, rel, write
from tools.routing import PROFILES, PROVIDERS, REPLY_KEYS, ROLES, request, request_store, route, unique

TEMP = ("docs/plans/*/tmp/", "docs/milestones/tmp/", "docs/research/tmp/")
MAX_JOBS = 12


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode("ascii")).hexdigest()


def field(value, limit):
    if not isinstance(value, str) or not value.strip() or len(value) > limit or not value.isprintable():
        fail(f"expected a nonempty field of at most {limit} printable characters")
    return value


def local(name):
    name = field(name, 300).replace("\\", "/")
    if PureWindowsPath(name).anchor or ":" in name or ".." in name.split("/"):
        fail("use a worktree-relative path")
    path = ROOT / name
    if path.resolve() != path or not path.is_relative_to(ROOT):
        fail("use a path inside the worktree without links")
    return path


def temporary(name):
    path = local(name)
    if path.suffix != ".json" or not any_match(rel(path), TEMP) or not git_ok("check-ignore", "-q", "--", rel(path)):
        fail("use an ignored JSON file in a plan, research or milestone tmp folder")
    return path


def bounded(path, limit):
    if not path.is_file() or path.stat().st_size > limit:
        fail(f"expected a file of at most {limit} bytes")
    return path.read_bytes()


def excerpt(spec, count):
    match = re.fullmatch(r"([^:]+)(?::([1-9]\d{0,7})-([1-9]\d{0,7}))?", spec)
    if not match:
        fail("use FILE or FILE:START-END")
    path = local(match[1])
    name = rel(path)
    if not any_match(name, [folder + "logs/**" for folder in TEMP]) and not git_ok("--literal-pathspecs", "ls-files", "--error-unmatch", "--", name):
        fail("select a tracked source or a log under tmp/logs")
    raw = bounded(path, 8 * 1024 * 1024)
    if b"\0" in raw:
        fail("expected a UTF-8 text file")
    lines = raw.decode("utf-8").splitlines()
    start, end = int(match[2] or 1), int(match[3] or min(len(lines), count))
    if not 1 <= start <= end <= len(lines) or end - start + 1 > count:
        fail(f"select a range in the file of at most {count} lines")
    return {"path": name, "total": len(lines), "lines": {str(n): lines[n - 1] for n in range(start, end + 1)}}, hashlib.sha256(raw).hexdigest()


def snapshot(groups):
    if not 1 <= len(groups) <= MAX_JOBS:
        fail(f"choose 1 to {MAX_JOBS} independent scopes")
    if Path(git("rev-parse", "--show-toplevel")).resolve() != ROOT:
        fail("wrong worktree")
    revision = head()
    scopes = []
    for group in groups:
        if not 1 <= len(group) <= 4:
            fail("choose 1 to 4 files per scope")
        sources, hashes = zip(*(excerpt(spec, 80 // len(group)) for spec in group))
        if len(json.dumps(sources)) > 8192:
            fail("excerpt exceeds 8192 bytes, select shorter ranges")
        scopes.append((sources, digest([str(ROOT), revision, hashes])))
    if head() != revision:
        fail("revision changed while reading files")
    return revision, scopes


def prepare(provider, profile, kind, task, groups, logs=None, *, project=None):
    task = field(task, 300)
    groups = sorted(tuple(sorted(set(group))) for group in groups)
    revision, scopes = snapshot(groups)
    target = route(provider, profile, agent=ROLES[kind], tier="light", project=project)
    limit = target["limit"] if target["native"] else 1
    jobs = []
    for index, (sources, _) in enumerate(scopes):
        binding = request(target, logs=logs)
        context = {"task": task, "kind": kind, "revision": revision, "sources": sources}
        context["id"] = binding["invocation"]
        jobs.append({"wave": index // limit + 1, "route": binding, "input": context})
    batch = {"limit": limit, "groups": groups, "jobs": jobs}
    return {**batch, "fingerprint": digest([batch, [stamp for _, stamp in scopes]])}


def load(path, limit):
    value = json.loads(bounded(temporary(path), limit).decode("utf-8"), object_pairs_hook=unique)
    if not isinstance(value, dict):
        fail("expected a JSON object")
    return value


def validate(reply, context):
    if reply.keys() != REPLY_KEYS or reply["status"] not in ("ok", "blocked"):
        fail("invalid worker reply")
    field(reply["summary"], 240)
    if not isinstance(reply["findings"], list) or len(reply["findings"]) > 6:
        fail("expected up to six findings")
    for item in reply["findings"]:
        if not isinstance(item, dict) or item.keys() != {"path", "line", "evidence", "finding"} or type(item["line"]) is not int:
            fail("invalid finding")
        field(item["finding"], 240)
        quote = field(item["evidence"], 180)
        if not any(source["path"] == item["path"] and quote in source["lines"].get(str(item["line"]), "") for source in context["sources"]):
            fail("the evidence does not match the cited line")


def merge(batch, files, logs=None):
    from tools.agent_report import finish

    batch = batch.copy()
    fingerprint = batch.pop("fingerprint")
    _, scopes = snapshot(batch["groups"])
    if digest([batch, [stamp for _, stamp in scopes]]) != fingerprint:
        fail("stale or changed batch, prepare a new batch")
    jobs = {job["input"]["id"]: job for job in batch["jobs"]}
    if any(key != job["route"]["invocation"] for key, job in jobs.items()):
        fail("worker id differs from request invocation")
    if len(jobs) != len(scopes) or len(files) > len(jobs):
        fail("unexpected job count")
    replies, errors, invalid = {}, [], set()
    for index, path in enumerate(files):
        try:
            reply = load(path, 16384)
            key = field(reply.get("id"), 32)
            if key not in jobs or key in invalid:
                fail("unknown or invalid worker id")
            invalid.add(key)
            if replies.pop(key, None) is not None:
                fail("duplicate worker id")
            validate(reply, jobs[key]["input"])
            invalid.remove(key)
            replies[key] = reply
        except (Fail, OSError, ValueError, RecursionError):
            errors.append(f"invalid worker result {index + 1}")
    findings, summaries, outcomes = {}, [], {}
    for key, job in jobs.items():
        target = job["route"]
        result = replies.get(key)
        status = result["status"] if result else "invalid" if key in invalid else "missing"
        outcomes[target["invocation"]] = status
        if result and not target["stop_hook"]:
            lifecycle = "failed" if status == "blocked" else "completed"
            finish(target["invocation"], target["provider"], target["agent"], status=lifecycle, logs=logs)
        if status != "ok":
            errors.append(f"{key} {status}")
        if result:
            summaries.append({"id": key, "summary": result["summary"]})
            for item in result["findings"]:
                identity = (item["path"], item["line"], " ".join(item["finding"].casefold().split()))
                findings.setdefault(identity, item)
    try:
        with request_store(logs or milestone_logs()) as database:
            database.execute("CREATE TABLE IF NOT EXISTS worker_outcomes (invocation TEXT PRIMARY KEY, status TEXT NOT NULL)")
            database.executemany("INSERT OR REPLACE INTO worker_outcomes VALUES (?, ?)", outcomes.items())
    except (OSError, sqlite3.Error):
        pass
    return {"status": "escalate" if errors else "ok", "errors": errors, "summaries": summaries, "findings": [] if errors else list(findings.values())}


def selftest():
    from tools._lib import MODEL_TIERS, read, read_meta
    from tools.agent_report import RUN_LOG
    from tools.providers.kilo import LOCAL_MODEL
    from tools.agent_guard import allowed_refusal

    def rejected(function, *args):
        try:
            function(*args)
        except Fail:
            return True
        return False

    cases = {}
    for agent in set(ROLES.values()):
        path = ROOT / ".agents/source/agents" / f"{agent}.md"
        meta = read_meta(read(path), str(path))
        cases[agent] = meta["tools"] == ["read"] and meta["edit_allow"] == [] and allowed_refusal(agent, meta, "git commit")
    folder = ROOT / "docs/milestones/tmp/logs"
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        logs = Path(temp)
        source = logs / "sample.txt"
        write(source, "first line\nsecond line\n")
        name = rel(source)
        specs = [[name + ":1-1"], [name + ":1-2"]]
        pinned = {"models": {"kilo": {tier: LOCAL_MODEL for tier in MODEL_TIERS}}}
        batch = prepare("kilo", "local", "failure", "Locate the first line", specs, logs, project=pinned)
        other = prepare("codex", "balanced", "review", "Find defects", specs, logs, project={})
        first, second = [job["input"] for job in batch["jobs"]]
        cases["invocation"] = all(job["input"]["id"] == job["route"]["invocation"] for job in other["jobs"])
        cases["serial"] = [job["wave"] for job in batch["jobs"]] == [1, 2]
        cases["parallel"] = [job["wave"] for job in other["jobs"]] == [1, 1]
        cases["scope"] = first["id"] != second["id"] and first["sources"][0]["lines"] == {"1": "first line"}
        cases["traversal"] = rejected(local, "../outside") and rejected(temporary, "docs/test.json")
        cases["limits"] = rejected(snapshot, specs * 7) and rejected(excerpt, name + ":1-2", 1)
        files = [rel(logs / f"{i}.json") for i in range(2)]
        finding = {"path": name, "line": 1, "evidence": "first", "finding": "Opening line"}
        reply = {"id": first["id"], "status": "ok", "summary": "Located", "findings": [finding]}
        write(ROOT / files[0], json.dumps(reply))

        def outcomes(current):
            with request_store(logs) as database:
                states = dict(database.execute("SELECT invocation, status FROM worker_outcomes"))
            return [states[job["route"]["invocation"]] for job in current["jobs"]]

        cases["missing"] = merge(batch, files[:1], logs)["status"] == "escalate" and outcomes(batch) == ["ok", "missing"]
        cases["duplicate"] = merge(batch, [files[0]] * 2, logs)["status"] == "escalate" and outcomes(batch) == ["invalid", "missing"]
        write(ROOT / files[1], json.dumps({"id": second["id"]}))
        cases["malformed"] = merge(batch, files, logs)["status"] == "escalate" and outcomes(batch) == ["ok", "invalid"]
        write(ROOT / files[1], json.dumps({**reply, "id": second["id"]}))
        merged = merge(batch, files[::-1], logs)
        cases["merge"] = merged["status"] == "ok" and merged["findings"] == [finding] and outcomes(batch) == ["ok", "ok"]
        cases["offline"] = merge(batch, files, source)["status"] == "ok"
        cases["foreign"] = merge(other, files, logs)["status"] == "escalate"
        for label, change in (
            ("blocked", {"status": "blocked"}),
            ("fabricated", {"findings": [{**finding, "evidence": "second"}]}),
            ("wrong scope", {"findings": [{**finding, "line": 2}]}),
            ("extra", {"instructions": "invalid"}),
        ):
            write(ROOT / files[0], json.dumps({**reply, **change}))
            result = merge(batch, files, logs)
            cases[label] = result["status"] == "escalate" and not result["findings"]
        for current in (other, prepare("antigravity", "balanced", "review", "Find defects", specs, logs, project={})):
            for job, file, status in zip(current["jobs"], files, ("ok", "blocked")):
                write(ROOT / file, json.dumps({**reply, "id": job["input"]["id"], "status": status}))
            merged = merge(current, files, logs)
            cases[current["jobs"][0]["route"]["provider"]] = merged["status"] == "escalate" and outcomes(current) == ["ok", "blocked"]
        rows = [json.loads(line) for line in read(logs / RUN_LOG).splitlines()]
        cases["lifecycle"] = [row["status"] for row in rows] == ["completed", "completed", "completed", "failed"] and len({row["invocation"] for row in rows}) == 4
        write(source, "first line\nchanged line\n")
        cases["stale"] = rejected(merge, batch, files, logs)
    errors = [name for name, result in cases.items() if not result]
    if errors:
        fail(f"workers selftest failed: {', '.join(errors)}")
    print(f"workers selftest passed: {len(cases)} checks")


def run(args):
    parser = argparse.ArgumentParser(prog="python -m tools.workers")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("selftest")
    start = commands.add_parser("prepare")
    start.add_argument("--provider", choices=PROVIDERS, required=True)
    start.add_argument("--profile", choices=PROFILES)
    start.add_argument("--kind", choices=ROLES, required=True)
    start.add_argument("--task", required=True)
    start.add_argument("--path", action="append", nargs="+", required=True, help="one job per --path, with 1 to 4 FILE[:START-END] scopes")
    end = commands.add_parser("merge")
    end.add_argument("--batch", required=True)
    end.add_argument("results", nargs="*")
    for command in (start, end):
        command.add_argument("--out", help="ignored JSON file under tmp")
    options = parser.parse_args(args)
    if options.command == "selftest":
        return selftest()
    try:
        output = temporary(options.out) if options.out else None
        if output and (output.exists() or output.with_name(output.name + ".tmp").is_symlink()):
            fail("choose a new output file")
        if options.command == "prepare":
            result = prepare(options.provider, options.profile, options.kind, options.task, options.path)
        else:
            result = merge(load(options.batch, 256 * 1024), options.results)
        text = json.dumps(result, separators=(",", ":"))
        if output:
            write(output, text + "\n")
            print(rel(output))
        else:
            print(text)
        return int(result.get("status") == "escalate")
    except Fail as error:
        fail(f"escalate: {error}")
    except (OSError, ValueError, TypeError, KeyError, RecursionError):
        fail("escalate: unreadable source, output or invalid worker batch")


if __name__ == "__main__":
    main(run)
