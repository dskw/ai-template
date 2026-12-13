import json
import re
from contextlib import closing
from http.client import HTTPConnection, HTTPException
from pathlib import Path

from tools._lib import ROOT, Fail, fail, main, profile_project
from tools.providers.kilo import LOCAL_MODEL

PROVIDER, MODEL = LOCAL_MODEL.split("/")
STRATA = "http://127.0.0.1:8080"
STRING = r'"(?:[^"\\]|\\.)*"'


def jsonc(text):
    for pattern in (r"//[^\r\n]*|/\*.*?\*/", r",(?=\s*[}\]])"):
        text = re.sub(STRING + "|" + pattern, lambda m: m[0] if m[0].startswith('"') else " ", text, flags=re.DOTALL)
    return json.loads(text)


def configuration(path, label):
    try:
        if not path.is_file() or path.stat().st_size > 1024 * 1024:
            fail(f"{label} kilo.jsonc missing or too large")
        return jsonc(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, RecursionError):
        fail(f"Cannot read {label} kilo.jsonc. Check the JSONC syntax and UTF-8 encoding.")


def pinned(project, user):
    try:
        provider = user["provider"][PROVIDER]
        model = provider["models"][MODEL]
        return (
            project["enabled_providers"] == [PROVIDER]
            and all(project[key] == LOCAL_MODEL for key in ("model", "small_model", "memory_model"))
            and "provider" not in project
            and provider["npm"] == "@ai-sdk/openai-compatible"
            and provider["options"]["baseURL"] == STRATA + "/v1"
            and isinstance(model, dict)
            and "provider" not in model
            and "baseURL" not in model.get("options", {})
        )
    except (KeyError, TypeError):
        return False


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
            return json.loads(raw.decode("utf-8"))


def ready(service, data):
    try:
        if service == "strata":
            return data["service"] == "strata"
        owner = data["owner"]["kind"]
        return data["paused"] is False and isinstance(owner, str) and bool(owner) and owner != "machine" and data["services"]["strata"]["status"] == "stopped"
    except (KeyError, TypeError):
        return False


def selftest():
    def refused(url):
        try:
            endpoint(url)
        except Fail:
            return True
        return False

    project = {"enabled_providers": [PROVIDER], "model": LOCAL_MODEL, "small_model": LOCAL_MODEL, "memory_model": LOCAL_MODEL}
    user = jsonc('{"provider":{"local-llamacpp":{"npm":"@ai-sdk/openai-compatible", // local\n"options":{"baseURL":"http://127.0.0.1:8080/v1"},"models":{"strata":{},},/*end*/}}}')
    free = {"paused": False, "owner": {"kind": "free"}, "services": {"strata": {"status": "stopped"}}}
    cases = {
        "local": pinned(project, user),
        "other provider": not pinned({**project, "enabled_providers": ["other"]}, user),
        "other model": not pinned({**project, "small_model": "other"}, user),
        "missing provider": not pinned(project, {}),
        "loopback": endpoint("http://localhost:9000") == ("127.0.0.1", 9000),
        "other host": all(refused(url) for url in ("http://example.org:8080", "http://127.0.0.1:8080@host:80", STRATA + "/path", STRATA + "?query", "http://localhost:0")),
        "identity": ready("strata", {"service": "strata"}) and not ready("strata", {"service": "other"}),
        "broker": ready("broker", free) and not ready("broker", {}),
        "paused": not ready("broker", {**free, "paused": True}),
        "machine": not ready("broker", {**free, "owner": {"kind": "machine"}}),
        "running": not ready("broker", {**free, "services": {"strata": {"status": "running"}}}),
    }
    errors = [name for name, result in cases.items() if not result]
    if errors:
        fail(f"local_status selftest failed: {', '.join(errors)}")
    print(f"local_status selftest passed: {len(cases)} checks")


def run(args):
    if args == ["selftest"]:
        return selftest()
    try:
        if args == ["strata"]:
            project = configuration(ROOT / "kilo.jsonc", "project")
            user = configuration(Path.home() / ".config/kilo/kilo.jsonc", "global")
            if (ROOT / ".kilo/kilo.jsonc").exists() or not pinned(project, user):
                fail("Check the project model pins and global Kilo Strata provider before use")
            if not ready("strata", status(STRATA, "/v1/status")):
                fail("The local endpoint does not identify itself as Strata")
            print("Strata identity and Kilo model pins verified")
        elif args == ["broker"]:
            broker = profile_project().get("broker")
            if not isinstance(broker, dict) or not broker.get("url"):
                fail("No broker URL in tools/project.toml")
            if not ready("broker", status(broker["url"], "/status")):
                fail("Broker generation unavailable or status incomplete")
            print("Broker available for queued jobs")
        else:
            fail("usage: python -m tools.local_status strata | broker | selftest")
    except (OSError, HTTPException, ValueError, RuntimeError):
        fail("Cannot verify the local service. Check the configuration and service status.")


if __name__ == "__main__":
    main(run)
