import argparse
import hashlib
import json
import os
import re
import sqlite3
import tempfile
from pathlib import Path, PureWindowsPath

from tools._lib import ROOT, Fail, any_match, fail, git, git_ok, head, main, milestone_logs, rel, write
from tools.routing import INVOCATION, PROFILES, PROVIDERS, REPLY_KEYS, ROLES, request, request_store, route, unique

TEMP = ("docs/plans/*/tmp/", "docs/milestones/tmp/", "docs/research/tmp/")
MAX_JOBS = 12
MAX_STATE = 1024 * 1024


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
    seen = {}
    scopes = []
    for group in groups:
        if not 1 <= len(group) <= 4:
            fail("choose 1 to 4 files per scope")
        group = tuple(group)
        if group not in seen:
            sources, hashes = zip(*(excerpt(spec, 80 // len(group)) for spec in group))
            if len(json.dumps(sources)) > 8192:
                fail("excerpt exceeds 8192 bytes, select shorter ranges")
            seen[group] = sources, digest([str(ROOT), revision, hashes])
        scopes.append(seen[group])
    if head() != revision:
        fail("revision changed while reading files")
    return revision, scopes


def prepare(provider, profile, kind=None, task=None, groups=None, logs=None, *, project=None, jobs=None, slots=None, no_native=False):
    no_native = no_native or (provider or os.environ.get("SETUP_PROVIDER")) == "pi"
    shared = (kind, task, groups)
    if (jobs is not None and any(value is not None for value in shared)) or (jobs is None and not all(shared)):
        fail("use repeated --job or supply --kind, --task and --path")
    if jobs is None:
        jobs = [(kind, task, *group) for group in sorted(groups)]
    if not 1 <= len(jobs) <= MAX_JOBS or (slots is not None and slots < (0 if no_native else 1)):
        fail(f"choose 1 to {MAX_JOBS} jobs and a positive slot limit")
    specs = {}
    for spec in jobs:
        if not 3 <= len(spec) <= 6 or spec[0] not in ROLES:
            fail(f"use --job KIND GOAL FILE [FILE ...] with one to four files and a kind from {', '.join(ROLES)}")
        kind, task, *paths = spec
        group = tuple(sorted(set(path.replace("\\", "/") for path in paths)))
        specs[kind, field(task, 300).strip(), group] = None
    groups = [group for _, _, group in specs]
    revision, scopes = snapshot(groups)
    targets = {agent: route(provider, profile, agent=agent, tier="light", project=project, no_native=no_native)
               for agent in {ROLES[kind] for kind, _, _ in specs}}
    limit = min(slots or MAX_JOBS, *(target["limit"] if target["native"] else 1 for target in targets.values()))
    jobs = []
    for index, ((kind, task, _), (sources, _)) in enumerate(zip(specs, scopes)):
        binding = request(targets[ROLES[kind]], logs=logs)
        context = {"task": task, "kind": kind, "revision": revision, "sources": sources}
        context["id"] = binding["invocation"]
        jobs.append({"wave": index // limit + 1, "route": binding, "input": context})
    batch = {"limit": limit, "groups": groups, "jobs": jobs}
    if no_native:
        batch["no_native"] = True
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


def checked_jobs(batch):
    batch = batch.copy()
    fingerprint = batch.pop("fingerprint")
    revision, scopes = snapshot(batch["groups"])
    stamps = [stamp for _, stamp in scopes]
    if digest([batch, stamps]) != fingerprint:
        fail("stale or changed batch, prepare a new batch")
    jobs = {job["input"]["id"]: job for job in batch["jobs"]}
    if len(jobs) != len(scopes) or len(jobs) != len(batch["jobs"]):
        fail("unexpected job count")
    for (key, job), (sources, _) in zip(jobs.items(), scopes):
        if not INVOCATION.fullmatch(key) or key != job["route"]["invocation"]:
            fail("worker id differs from request invocation")
        context = job["input"]
        if context["revision"] != revision or digest(context["sources"]) != digest(sources):
            fail("worker input differs from checkout")
    return jobs, stamps


def collect(jobs, files, logs, no_native):
    from tools.agent_report import finish

    if len(files) > len(jobs):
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
    outcomes = {}
    for key, job in jobs.items():
        target = job["route"]
        result = replies.get(key)
        status = result["status"] if result else "invalid" if key in invalid else "missing"
        outcomes[target["invocation"]] = status
        if result and not no_native and not target["stop_hook"]:
            lifecycle = "failed" if status == "blocked" else "completed"
            finish(target["invocation"], target["provider"], target["agent"], status=lifecycle, logs=logs)
    try:
        with request_store(logs or milestone_logs()) as database:
            database.execute("CREATE TABLE IF NOT EXISTS worker_outcomes (invocation TEXT PRIMARY KEY, status TEXT NOT NULL)")
            database.executemany("INSERT OR REPLACE INTO worker_outcomes VALUES (?, ?)", outcomes.items())
    except (OSError, sqlite3.Error):
        pass
    return replies, outcomes, errors


def consolidate(jobs, replies, outcomes, errors):
    findings, summaries, results = {}, [], []
    for key, job in jobs.items():
        status = outcomes.get(key, "pending")
        if status != "ok":
            errors.append(f"{key} {status}")
        context = job["input"]
        result = {"id": key, "kind": context["kind"], "task": context["task"], "status": status}
        if "retry" in job:
            result["retry"] = job["retry"]
        results.append(result)
        if key in replies:
            summaries.append({"id": key, "summary": replies[key]["summary"]})
            for item in replies[key]["findings"]:
                identity = (item["path"], item["line"], " ".join(item["finding"].casefold().split()))
                findings.setdefault(identity, item)
    return {"status": "escalate" if errors else "ok", "errors": errors, "outcomes": results,
            "summaries": summaries, "findings": [] if errors else list(findings.values())}


def merge(batch, files, logs=None, *, provider=None, project=None):
    jobs, _ = checked_jobs(batch)
    provider = provider or os.environ.get("SETUP_PROVIDER") or next(iter(jobs.values()))["route"]["provider"]
    check_routes(jobs, provider, batch, project)
    return consolidate(jobs, *collect(jobs, files, logs, batch.get("no_native", False)))


def check_routes(jobs, provider, batch, project):
    if provider == "pi" and batch.get("no_native") is not True:
        fail("Pi requires an in-session batch.")
    targets = {}
    for key, job in jobs.items():
        binding = job["route"]
        role = ROLES[job["input"]["kind"]]
        if binding["provider"] != provider:
            fail("worker provider differs from current session")
        if role not in targets:
            targets[role] = route(provider, binding["profile"], agent=role, tier="light",
                                  project=project, no_native=batch.get("no_native", False))
        target = targets[role]
        if target.get("blocked"):
            fail(target["blocked"])
        if any(binding[name] != value for name, value in target.items()) or binding["marker"] != "setup-request=" + key:
            fail("worker route changed, prepare a new batch")
        if not 1 <= batch["limit"] <= (target["limit"] if target["native"] else 1):
            fail("worker limit exceeds route")
    return targets


def next_wave(state, provider, slots, files, logs=None, *, project=None, no_native=False):
    if slots < 0:
        fail("choose a nonnegative slot count")
    if "status" in state:
        state = state.copy()
        if state["status"] not in ("dispatch", "wait") or state.pop("fingerprint", None) != digest(state):
            fail("changed or finished worker wave")
        batch, active, replies, wave = state["batch"], state["jobs"], state["replies"].copy(), state["wave"]
    else:
        batch, active, replies, wave = state, [], {}, 0
    jobs, stamps = checked_jobs(batch)
    if no_native and not batch.get("no_native"):
        fail("prepare a new batch with --no-native")
    no_native = batch.get("no_native", False)
    if no_native:
        slots = 1
    targets = check_routes(jobs, provider, batch, project)
    for key, reply in replies.items():
        if key not in jobs or reply["id"] != key or reply["status"] != "ok":
            fail("unexpected saved reply")
        validate(reply, jobs[key]["input"])
    pending = [job for key, job in jobs.items() if key not in replies]
    if len(active) > batch["limit"] or active != [{**job, "wave": wave} for job in pending[:len(active)]]:
        fail("unexpected worker wave")
    outcomes = dict.fromkeys(replies, "ok")
    if active or files:
        current = {job["input"]["id"]: job for job in active}
        received, statuses, errors = collect(current, files, logs, no_native)
        replies.update(received)
        outcomes.update(statuses)
        failed = [key for key, status in statuses.items() if status != "ok"]
        if any(statuses[key] == "blocked" or "retry" in jobs[key] for key in failed):
            return consolidate(jobs, replies, outcomes, errors)
        if failed:
            updated = []
            for key, job in jobs.items():
                if key in failed:
                    binding = request(targets[job["route"]["agent"]], logs=logs)
                    job = {**job, "route": binding, "input": {**job["input"], "id": binding["invocation"]},
                           "retry": {"id": key, "status": statuses[key]}}
                updated.append(job)
            batch = {**batch, "jobs": updated}
            del batch["fingerprint"]
            batch["fingerprint"] = digest([batch, stamps])
            jobs = {job["input"]["id"]: job for job in updated}
        pending = [job for key, job in jobs.items() if key not in replies]
    if not pending:
        return consolidate(jobs, replies, outcomes, [])
    wave += bool(slots)
    active = [{**job, "wave": wave} for job in pending[:min(slots, batch["limit"])]]
    result = {"status": "dispatch" if active else "wait", "wave": wave, "jobs": active,
              "batch": batch, "replies": replies}
    return {**result, "fingerprint": digest(result)}


def selftest():
    from unittest.mock import patch

    from tools._lib import MODEL_TIERS, read, read_meta
    from tools.agent_report import RUN_LOG
    from tools.providers.kilo import LOCAL_MODEL
    from tools.agent_guard import allowed_refusal
    from tools.routing import sample_pi

    def rejected(function, *args, **kwargs):
        try:
            function(*args, **kwargs)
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
    with patch.dict(os.environ), tempfile.TemporaryDirectory(dir=folder) as temp:
        os.environ.pop("SETUP_PROVIDER", None)
        os.environ.pop("SETUP_PROFILE", None)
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
            return [states.get(job["route"]["invocation"]) for job in current["jobs"]]

        cases["missing"] = merge(batch, files[:1], logs, project=pinned)["status"] == "escalate" and outcomes(batch) == ["ok", "missing"]
        cases["duplicate"] = merge(batch, [files[0]] * 2, logs, project=pinned)["status"] == "escalate" and outcomes(batch) == ["invalid", "missing"]
        write(ROOT / files[1], json.dumps({"id": second["id"]}))
        cases["malformed"] = merge(batch, files, logs, project=pinned)["status"] == "escalate" and outcomes(batch) == ["ok", "invalid"]
        write(ROOT / files[1], json.dumps({**reply, "id": second["id"]}))
        merged = merge(batch, files[::-1], logs, provider="kilo", project=pinned)
        cases["merge"] = merged["status"] == "ok" and merged["findings"] == [finding] and outcomes(batch) == ["ok", "ok"]
        cases["offline"] = merge(batch, files, source, project=pinned)["status"] == "ok"
        cases["foreign"] = merge(other, files, logs, project={})["status"] == "escalate"
        for label, change in (
            ("blocked", {"status": "blocked"}),
            ("fabricated", {"findings": [{**finding, "evidence": "second"}]}),
            ("wrong scope", {"findings": [{**finding, "line": 2}]}),
            ("extra", {"instructions": "invalid"}),
        ):
            write(ROOT / files[0], json.dumps({**reply, **change}))
            result = merge(batch, files, logs, project=pinned)
            cases[label] = result["status"] == "escalate" and not result["findings"]
        for current in (other, prepare("antigravity", "balanced", "review", "Find defects", specs, logs, project={})):
            for job, file, status in zip(current["jobs"], files, ("ok", "blocked")):
                write(ROOT / file, json.dumps({**reply, "id": job["input"]["id"], "status": status}))
            merged = merge(current, files, logs, project={})
            cases[current["jobs"][0]["route"]["provider"]] = merged["status"] == "escalate" and outcomes(current) == ["ok", "blocked"]
        rows = [json.loads(line) for line in read(logs / RUN_LOG).splitlines()]
        cases["lifecycle"] = [row["status"] for row in rows] == ["completed", "completed", "completed", "failed"] and len({row["invocation"] for row in rows}) == 4
        goals = [
            ("callers", "Find uses", name),
            ("correctness", "Check change", name),
            ("regression", "Check change", name),
            ("callers", "Find uses", name),
        ]
        mixed = prepare("codex", "balanced", logs=logs, jobs=goals, slots=2, project={})
        cases["mixed"] = [job["route"]["agent"] for job in mixed["jobs"]] == ["setup-explorer", "review-worker", "review-worker"]
        cases["unknown job"] = rejected(prepare, "codex", "fast", logs=logs, jobs=[("write", "Edit", name)])
        cases["ambiguous job"] = rejected(prepare, "codex", "fast", "explore", logs=logs, jobs=goals)

        def advance(state, slots, paths=()):
            return next_wave(json.loads(json.dumps(state)), "codex", slots, paths, logs, project={})

        def answer(job, file, **changes):
            write(ROOT / file, json.dumps({**reply, "id": job["input"]["id"], **changes}))

        cases["provider"] = rejected(next_wave, mixed, "claude", 1, [], logs, project={})
        changed = {"models": {"codex": {tier: "different" for tier in MODEL_TIERS}}}
        cases["binding"] = rejected(next_wave, mixed, "codex", 1, [], logs, project=changed)
        cases["merge binding"] = rejected(merge, mixed, [], logs, project=changed)
        cases["merge provider"] = rejected(merge, mixed, [], logs, provider="claude", project={})
        with patch.dict(os.environ, {"SETUP_PROVIDER": "claude"}):
            cases["merge session"] = (rejected(merge, mixed, [], logs, project={})
                                      and rejected(merge, mixed, [], logs, provider="codex", project={}))
        cases["no rejected outcomes"] = outcomes(mixed) == [None] * len(mixed["jobs"])
        cases["mode mismatch"] = rejected(next_wave, mixed, "codex", 0, [], logs, project={}, no_native=True)
        for provider in ("codex", "claude"):
            inline = prepare(provider, "fast", logs=logs, jobs=goals[:2], slots=0, project={}, no_native=True)
            current = next_wave(inline, provider, 0, [], logs, project={}, no_native=True)
            retried = next_wave(current, provider, 0, [], logs, project={})
            answer(retried["jobs"][0], files[0])
            final = next_wave(retried, provider, 5, files[:1], logs, project={})
            answer(final["jobs"][0], files[1])
            done = next_wave(final, provider, 0, files[1:], logs, project={})
            cases[provider + " in session"] = (
                all(len(step["jobs"]) == 1 and not step["jobs"][0]["route"]["native"]
                    and not step["jobs"][0]["route"]["stop_hook"] for step in (current, retried, final))
                and done["status"] == "ok" and done["outcomes"][0]["retry"]["status"] == "missing"
                and merge(final["batch"], files, logs, project={})["status"] == "ok"
                and [json.loads(line) for line in read(logs / RUN_LOG).splitlines()] == rows
            )
        cases["local cap"] = len(next_wave(batch, "kilo", 6, [], logs, project=pinned)["jobs"]) == 1
        with patch.dict(os.environ, sample_pi(logs)):
            portable = prepare("pi", None, logs=logs, jobs=goals[:2], slots=0, project={})
            current = next_wave(portable, "pi", 8, [], logs, project={})
            first_job, = current["jobs"]
            answer(first_job, files[0])
            final = next_wave(current, "pi", 0, files[:1], logs, project={})
            second_job, = final["jobs"]
            answer(second_job, files[1])
            done = next_wave(final, "pi", 0, files[1:], logs, project={})
            cases["Pi inline"] = (portable["no_native"] and portable["limit"] == 1 and done["status"] == "ok"
                                  and [json.loads(line) for line in read(logs / RUN_LOG).splitlines()] == rows)
            cases["Pi mixed batch"] = rejected(next_wave, mixed, "pi", 1, [], logs, project={})
            sample_pi(logs, baseUrl="https://example.org")
            cases["Pi changed endpoint"] = rejected(next_wave, portable, "pi", 1, [], logs, project={})
        cases["Pi lost launcher"] = rejected(merge, portable, files, logs, project={})
        cases["premature"] = rejected(advance, mixed, 1, files)
        waiting = advance(mixed, 0)
        cases["wait"] = waiting["status"] == "wait" and not waiting["jobs"] and rejected(advance, waiting, -1)
        wave = advance(waiting, 6)
        cases["slot cap"] = wave["status"] == "dispatch" and len(wave["jobs"]) == 2
        answer(wave["jobs"][0], files[0])
        answer(wave["jobs"][1], files[1], findings=[{**finding, "evidence": "unknown"}])
        retry = advance(wave, 1, files[::-1])
        retried, = retry["jobs"]
        failed_id = wave["jobs"][1]["input"]["id"]
        cases["focused retry"] = (
            retried["retry"] == {"id": failed_id, "status": "invalid"}
            and retried["input"]["id"] == retried["route"]["invocation"] != failed_id
            and retried["input"]["kind"] == "correctness" and retried["wave"] == 2
        )
        cases["tamper"] = rejected(advance, {**retry, "replies": {}}, 1)
        exhausted = advance(retry, 1, files[1:])
        cases["retry limit"] = exhausted["status"] == "escalate" and not exhausted["findings"]
        answer(retried, files[1])
        paused = advance(retry, 0, files[1:])
        last = advance(paused, 1)
        answer(last["jobs"][0], files[0], findings=[{**finding, "finding": "opening  LINE"}])
        done = advance(last, 0, files[:1])
        cases["complete"] = (done["status"] == "ok" and done["findings"] == [finding]
                             and len(done["summaries"]) == len(done["outcomes"]) == 3 and rejected(advance, done, 1))
        answer(last["jobs"][0], files[0], status="blocked")
        blocked = advance(last, 1, files[:1])
        cases["blocked wave"] = blocked["status"] == "escalate" and not blocked["findings"]
        missing = advance(last, 1)
        cases["missing retry"] = missing["jobs"][0]["retry"]["status"] == "missing" and advance(missing, 1)["status"] == "escalate"
        write(source, "first line\nchanged line\n")
        cases["stale"] = rejected(merge, batch, files, logs, project=pinned) and rejected(advance, retry, 1, files[1:])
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
    start.add_argument("--slots", type=int, help="positive cap for all waves")
    start.add_argument("--job", action="append", nargs="+", help="repeat KIND GOAL FILE[:START-END] ... for mixed jobs")
    start.add_argument("--kind", choices=ROLES)
    start.add_argument("--task")
    start.add_argument("--path", action="append", nargs="+", help="one job per --path, with 1 to 4 FILE[:START-END] scopes")
    advance = commands.add_parser("next")
    advance.add_argument("--slots", type=int, required=True, help="free worker slots, zero waits unless using --no-native")
    end = commands.add_parser("merge")
    for command in (start, advance):
        command.add_argument("--no-native", action="store_true", help="process one excerpt at a time in this session")
    for command in (advance, end):
        command.add_argument("--provider", choices=PROVIDERS, default=os.environ.get("SETUP_PROVIDER"))
        command.add_argument("--batch", required=True)
        command.add_argument("results", nargs="*")
    for command in (start, advance, end):
        command.add_argument("--out", help="ignored JSON file under tmp")
    options = parser.parse_args(args)
    if options.command == "selftest":
        return selftest()
    try:
        if options.command != "merge" and (not options.provider or options.provider != os.environ.get("SETUP_PROVIDER", options.provider)):
            fail("choose the current provider with --provider or SETUP_PROVIDER")
        output = temporary(options.out) if options.out else None
        if output:
            scratch = output.with_name(output.name + ".tmp")
            if output.exists() or scratch.exists() or scratch.is_symlink():
                fail("choose a new output file")
        if options.command == "prepare":
            result = prepare(options.provider, options.profile, options.kind, options.task, options.path,
                             jobs=options.job, slots=options.slots, no_native=options.no_native)
        elif options.command == "next":
            result = next_wave(load(options.batch, MAX_STATE), options.provider, options.slots, options.results, no_native=options.no_native)
        else:
            result = merge(load(options.batch, 256 * 1024), options.results, provider=options.provider)
        text = json.dumps(result, separators=(",", ":"))
        if len(text) + 1 > MAX_STATE:
            fail("worker output exceeds one MiB")
        if output:
            write(output, text + "\n")
            print(rel(output))
        else:
            print(text)
        return int(result.get("status") == "escalate")
    except Fail as error:
        fail(f"escalate: {error}")
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError):
        fail("escalate: unreadable source, output or invalid worker batch")


if __name__ == "__main__":
    main(run)
