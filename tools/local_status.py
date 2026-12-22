import json
import os
import re
import tempfile
from contextlib import closing
from http.client import HTTPConnection, HTTPException
from pathlib import Path

from tools._lib import ROOT, Fail, fail, main, profile_project
from tools.routing import PI_CONTEXT, PI_MODEL, STRATA, route, unique


def endpoint(url):
    match = re.fullmatch(r"http://(127\.0\.0\.1|localhost|\[::1\]):([0-9]{1,5})/?", url) if isinstance(url, str) else None
    if not match or not 1 <= int(match[2]) <= 65535:
        fail("Expected a loopback HTTP address with an explicit port")
    return ("::1" if match[1] == "[::1]" else "127.0.0.1", int(match[2]))


def status(url, path):
    with closing(HTTPConnection(*endpoint(url), timeout=3)) as connection:
        connection.request("GET", path)
        with connection.getresponse() as response:
            if response.status != 200:
                fail("Local status check failed")
            raw = response.read(65537)
            if len(raw) > 65536:
                fail("Local status response exceeds 64 KiB")
            return json.loads(raw.decode("utf-8"), object_pairs_hook=unique)


def ready(service, data):
    try:
        if service == "strata":
            model = data["model"]
            limits = (data["context"]["native"], data["context"]["max_positions"], data["concurrency"]["serving"])
            return (
                data["service"] == "strata"
                and data["loaded"] is True
                and isinstance(model, str) and bool(model.strip()) and model.isprintable()
                and all(type(value) is int and value > 0 for value in limits)
            )
        return (
            service == "broker" and data["paused"] is False
            and data["owner"]["kind"] in ("free", "queue")
            and data["services"]["strata"]["status"] == "stopped"
        )
    except (KeyError, TypeError):
        return False


def strata_report(data, expected=None, minimum=1):
    if not ready("strata", data):
        fail("Strata must report a loaded model and positive context and serving limits")
    if expected is not None and data["model"] != expected:
        fail("The loaded Strata model does not match --expect-model")
    context = data["context"]
    if min(context["native"], context["max_positions"]) < minimum:
        fail(f"Strata must support at least {minimum} tokens for this profile")
    return (
        f"Strata loaded {data['model']!r}.\n"
        f"context.native={context['native']} context.max_positions={context['max_positions']} "
        f"concurrency.serving={data['concurrency']['serving']}\n"
        "Run one local worker at a time. Do not submit broker jobs while Strata runs."
    )


def selftest():
    from contextlib import redirect_stdout
    from io import StringIO
    from unittest.mock import patch

    from tools.routing import sample_pi

    def refused(function, *args):
        try:
            function(*args)
        except Fail:
            return True
        return False

    loaded = {
        "service": "strata", "model": "example-A", "loaded": True,
        "context": {"native": 8192, "max_positions": 4096}, "concurrency": {"serving": 4},
    }
    free = {"paused": False, "owner": {"kind": "free"}, "services": {"strata": {"status": "stopped"}}}
    report = strata_report(loaded, "example-A")
    cases = {
        "loopback": endpoint("http://localhost:9000") == ("127.0.0.1", 9000),
        "other host": all(refused(endpoint, url) for url in ("http://example.org:8080", "http://127.0.0.1:8080@host:80", STRATA + "/path", STRATA + "?query", "http://localhost:0")),
        "loaded": report == strata_report(loaded) and "example-A" in report,
        "limits": all(text in report for text in ("native=8192", "max_positions=4096", "serving=4", "one local worker")),
        "identity": not ready("strata", {"service": "strata"}) and not ready("strata", {**loaded, "service": "other"}),
        "missing field": all(not ready("strata", {k: v for k, v in loaded.items() if k != key}) for key in loaded),
        "unloaded": all(not ready("strata", {**loaded, "loaded": value}) for value in (False, 1, "true", None)),
        "empty model": all(not ready("strata", {**loaded, "model": value}) for value in ("", " ", "bad\nname", None, 1)),
        "exact model": all(refused(strata_report, loaded, value) for value in ("example", "example-a", PI_MODEL)),
        "bad limits": all(
            not ready("strata", {**loaded, section: {**loaded[section], field: value}})
            for section in ("context", "concurrency") for field in loaded[section] for value in (None, True, 0, -1, 1.5, "1")
        ),
        "empty option": refused(run, ["strata", "--expect-model"]) and refused(run, ["strata", "--expect-model", " "]),
        "broker": ready("broker", free) and not ready("broker", {}),
        "queue": ready("broker", {**free, "owner": {"kind": "queue"}}),
        "paused": not ready("broker", {**free, "paused": True}),
        "blocked owner": all(not ready("broker", {**free, "owner": {"kind": owner}}) for owner in ("machine", "external", "paused", "unknown")),
        "running": not ready("broker", {**free, "services": {"strata": {"status": "running"}}}),
    }
    temp = ROOT / "docs/milestones/tmp"
    temp.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=temp) as folder:
        root = Path(folder)
        with patch.dict(os.environ, sample_pi(root)), patch(__name__ + ".HTTPConnection") as connection:
            response = connection.return_value.getresponse.return_value.__enter__.return_value
            response.status = 200
            context = {"native": PI_CONTEXT, "max_positions": PI_CONTEXT}
            actual = {**loaded, "context": context, "model": PI_MODEL}
            response.read.return_value = json.dumps(actual).encode("utf-8")
            output = StringIO()
            with redirect_stdout(output):
                run(["strata"])
                run(["strata", "--provider", "pi", "--expect-model", PI_MODEL])
            cases["Pi status"] = (output.getvalue().count("Pi pins verified.") == 2 and
                                  all(call.args == endpoint(STRATA) for call in connection.call_args_list) and
                                  all(call.args == ("GET", "/v1/status") for call in connection.return_value.request.call_args_list))
            cases["Pi overrides"] = (refused(run, ["strata", "--provider", "codex"]) and refused(run, ["strata", "--expect-model", "other"])
                                     and refused(run, ["strata", "--provider", "pi", "--provider", "pi"]) and connection.call_count == 2)
            response.read.return_value = b'{"loaded":false,' + json.dumps(actual).encode("utf-8")[1:]
            cases["duplicate fields"] = refused(run, ["strata"])
            for name, changes in (("model", {"model": "other"}), ("native", {"context": {**context, "native": 262143}}),
                                  ("max positions", {"context": {**context, "max_positions": 262143}})):
                response.read.return_value = json.dumps({**actual, **changes}).encode("utf-8")
                cases["Pi wrong " + name] = refused(run, ["strata"])
    errors = [name for name, result in cases.items() if not result]
    if errors:
        fail(f"local_status selftest failed: {', '.join(errors)}")
    print(f"local_status selftest passed: {len(cases)} checks")


def run(args):
    if args == ["selftest"]:
        return selftest()
    try:
        if args[:1] == ["strata"]:
            options = dict(zip(args[1::2], args[2::2]))
            provider = options.get("--provider", os.environ.get("SETUP_PROVIDER", "pi"))
            expected = options.get("--expect-model")
            if (len(args) != 1 + 2 * len(options) or options.keys() - {"--expect-model", "--provider"}
                    or provider != "pi" or (expected is not None and not expected.strip())):
                fail("usage: python -m tools.local_status strata [--provider pi] [--expect-model NAME]")
            selected = route(provider, "local")
            if selected.get("blocked"):
                fail(selected["blocked"])
            if expected is not None and expected != PI_MODEL:
                fail("Pi requires the exact portable Strata model")
            print("Pi pins verified.", strata_report(status(STRATA, "/v1/status"), PI_MODEL, PI_CONTEXT))
        elif args == ["broker"]:
            broker = profile_project().get("broker")
            if not isinstance(broker, dict) or not broker.get("url"):
                fail("No broker URL in tools/project.toml")
            if not ready("broker", status(broker["url"], "/status")):
                fail("Broker generation unavailable or status incomplete")
            print("Broker available for queued jobs")
        else:
            fail("usage: python -m tools.local_status strata [--provider pi] [--expect-model NAME] | broker | selftest")
    except (OSError, HTTPException, ValueError, RuntimeError):
        fail("Cannot verify the local service. Check the configuration and service status.")


if __name__ == "__main__":
    main(run)
