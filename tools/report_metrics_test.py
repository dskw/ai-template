import json
import tempfile
from pathlib import Path
from unittest.mock import patch

from tools import _lib, agent_report, milestone_create, plan_create, report_metrics
from tools._lib import fail, table_lines, write


def _milestone(identity, closed):
    text = milestone_create.TEMPLATE.format(id=identity, title="Save routes", name="save-routes", date="2026-01-01")
    folder = _lib.MILESTONES
    if closed:
        folder /= "archive"
        text = text.replace("status: draft", "status: closed").replace("closed:", "closed: " + closed)
    else:
        text = text.replace("status: draft", "status: open")
    path = folder / f"{identity}-save-routes.md"
    features = [
        f"| F01 | Save | new | TEST save passes | {identity}-P001 | **done** |",
        "| F02 | Load | new | TEST load passes | | **dropped** |",
        "| F03 | Copy | new | TEST copy passes | M004-F01 | **migrated** |",
    ]
    write(path, text.replace("\n\n## Bugs", "\n" + "\n".join(features) + "\n\n## Bugs"))
    return _lib.load_milestone(path)


def _plan(identity, fix=False):
    field = "bugs" if fix else "features"
    text = plan_create.TEMPLATE.format(id=identity, title="Save", milestone=identity[:4], type="fix" if fix else "feature", field=field)
    text = text.replace("draft", "closed").replace("closed:", "closed: 2026-01-02")
    ids = "[B01, B02]" if fix else "[F01]"
    done = "B01" if fix else "F01"
    folder = _lib.PLANS / "archive" / f"{identity}-save"
    write(folder / "plan.md", text.replace(f"{field}: []", f"{field}: {ids}").replace("done: []", f"done: [{done}]"))
    states = [("S01", done, "complete", "evidence/S01.txt", "1")]
    if not fix:
        states += [("S02", done, "complete", "evidence/S02.txt", "0"), ("S03", done, "open", "", "")]
    rows = [dict(zip(_lib.PROGRESS_HEADER, state)) for state in states]
    write(folder / "progress.md", "\n".join(table_lines(_lib.PROGRESS_HEADER, rows)) + "\n")
    return folder


def selftest():
    cases = {}
    folder = _lib.MILESTONES / "tmp"
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        root = Path(temp)
        docs = root / "docs"
        with patch.multiple(_lib, MILESTONES=docs / "milestones", PLANS=docs / "plans", _MAIN_ROOT=[root / ".git"]):
            current = _milestone("M004", "")
            cases["open only"] = report_metrics.history() == []
            _milestone("M001", "2026-01-04")
            archived = _milestone("M003", "2026-01-03")
            _milestone("M002", "2026-01-03")
            plan = _plan("M001-P001")
            _plan("M001-P002", fix=True)
            _plan("M002-P001")
            _plan("M004-P001")
            write(_lib.PLANS / "M001-P003-active" / "plan.md", "draft\n")
            write(plan / "problems.md", """## Problems
| ID | Step | Round | Severity | Rule | Location | Trigger | Class | Fix | Answer | Check |
|---|---|---|---|---|---|---|---|---|---|---|
| N01 | S01 | 1 | Important | C002 | a | b | c | d | fixed abc1234 | confirmed |
| N02 | S01 | 1 | Nit | C005 | a | b | c | d | fixed abc1234 | confirmed |
| N03 | plan | 1 | Important | C001 | a | b | c | d | fix S04-fix | confirmed |

## Records
- step started S01 abc1234 2026-01-02
- step reviewed S01 2026-01-02
- step reviewed S01 2026-01-02
- step reverted S01 2026-01-02
- step reviewed S01 2 review 2026-01-02
- approved S01 abc1234 2026-01-02
- manual passed S01 check abc1234 2026-01-02
- step started S02 abc1234 2026-01-02
- review deferred S02 abc1234 isolated text 2026-01-02
- step started S03 abc1234 2026-01-02
- plan reviewed 2 review security 2026-01-02
- review completed plan 1 abc1234 review 0 2026-01-02
- review completed plan 1 abc1234 security 0 2026-01-02
- review passed abc1234 abc1234 2026-01-02
- plan reviewed 2 review 2026-01-02
- review restarted plan 1 2 review 2026-01-02
- review completed plan 1 def1234 review 1 N03 2026-01-02
""")
            cases["absent log"] = report_metrics.snapshot(current)["usage"] is None
            first = {"agent": "implementor", "plan": "M001-P001", "tokens": 7, "seconds": 1.5, "profile": "private"}
            logs = [
                first,
                dict(first, plan="M001-P002", tokens=None, input=4, output=2, cache_read=3, cache_write=1, seconds=None),
                dict(first, provider="codex", tokens=None, input=4, output=2, cache_read=3, cache_write=1, seconds=0),
                dict(first, provider="codex", tokens=None, seconds=None, duration_ms=2500, tier="deep", asked_model="large",
                     observed_model="other", usage_gap="no usage record", reason="private"),
                dict(first, provider="codex", tokens=5, seconds=None, duration_ms=500, tier="deep", asked_model="large",
                     observed_model="other", usage_gap="private"),
                dict(first, plan="M002-P001", tokens=False, seconds=-1, duration_ms=700),
                dict(first, plan="M004-P001", tokens=0),
                dict(first, plan="M001-P003"),
                dict(first, plan="M001-P0010"),
                dict(first, plan=["M001-P001"]),
                dict(first, step="S03"),
                dict(first, run="parked"),
                dict(first, agent=None),
            ]
            write(_lib.milestone_logs() / agent_report.RUN_LOG, "partial\n" + "\n".join(map(json.dumps, logs)))
            start = {"kind": "start", "at": 1, "plan": "M001-P001", "step": "S01"}
            context = dict(start, kind="context", at=2, selected=15, full=100)
            samples = [
                start, context, dict(start, kind="revert", at=3), dict(context, at=4, selected=25),
                dict(start, kind="close", at=6), dict(start, step="S02", at=10),
                dict(start, step="S02", kind="close", at=12.5),
                dict(start, step="S03"), dict(start, step="S03", kind="close", at=15), dict(context, step="S03"),
                dict(context, plan="M001-P003"), dict(start, plan="M001-P002", kind="close", at=17),
                dict(start, plan="M002-P001", at=10), dict(start, plan="M002-P001", kind="close", at=5),
            ]
            for number, sample in enumerate(samples):
                write(_lib.milestone_logs() / "measurements" / f"{number:02}.json", json.dumps(sample))
            rows = report_metrics.history()
            split = {"tier": None, "asked_model": None, "observed_model": None, "usage_gap": None}
            cases["order"] = [row["id"] for row in rows] == ["M002", "M003", "M001"]
            cases["no plans"] = rows[1]["bugs_fixed"] is rows[1]["usage"] is None
            cases["missing counters"] = rows[0]["usage"] == {
                "runs": 1, "tokens": None, "token_runs": 0, "seconds": None, "timed_runs": 0,
            }
            cases["unknown measurements"] = all(rows[0]["delivery"][key] is None for key in (
                "step_seconds", "feature_seconds", "first_pass", "retries", "interventions", "later_defects", "selected_bytes",
            ))
            cases["closed history"] = rows[2] == {
                "schema": 1, "id": "M001", "title": "Save routes", "closed": "2026-01-04",
                "features": 1, "plans": 2, "steps": 3, "bugs_fixed": 1, "important_fixed": 2,
                "step_reviews": 3, "step_with_findings": 1, "plan_reviews": 2, "plan_with_findings": 1,
                "usage": {"runs": 5, "tokens": 22, "token_runs": 3, "seconds": 4.5, "timed_runs": 4},
                "delivery": {
                    "timed_steps": 2, "step_seconds": 3.75, "timed_features": 1, "feature_seconds": 11.5,
                    "attempted_steps": 2, "first_pass": 1, "retries": 1, "interventions": 1, "later_defects": None,
                    "context_reads": 2, "selected_bytes": 40, "full_bytes": 200,
                    "rounds": [
                        {"scope": "plan", "round": 1, "important": 1, "nit": 0},
                        {"scope": "step", "round": 1, "important": 1, "nit": 1},
                        {"scope": "step", "round": 2, "important": 0, "nit": 0},
                    ],
                    "agents": [
                        {"provider": "claude", "role": "implementor", **split, "runs": 2, "tokens": 17,
                         "token_runs": 2, "seconds": 1.5, "timed_runs": 1},
                        {"provider": "codex", "role": "implementor", **split, "runs": 1, "tokens": None,
                         "token_runs": 0, "seconds": 0, "timed_runs": 1},
                        # a Codex run takes its time from duration_ms, and the group names its tier and both models
                        {"provider": "codex", "role": "implementor", "tier": "deep", "asked_model": "large", "observed_model": "other",
                         "usage_gap": "no usage record", "runs": 2, "tokens": 5, "token_runs": 1, "seconds": 3.0, "timed_runs": 2},
                    ],
                },
            }
            latest = report_metrics.snapshot(current)
            cases["closing"] = latest["closed"] == _lib.today() and latest["usage"] == {
                "runs": 1, "tokens": 0, "token_runs": 1, "seconds": 1.5, "timed_runs": 1,
            }
            cases["private fields"] = "private" not in json.dumps(rows, allow_nan=False)
            write(_lib.milestone_logs() / agent_report.RUN_LOG, json.dumps(dict(first, provider="private", agent="private")))
            cases["private labels"] = "private" not in json.dumps(report_metrics.history())
            for value in ("", "yesterday", "2026-02-29", "'2026-02-29'", "20260103"):
                write(archived["path"], archived["text"].replace("2026-01-03", value))
                try:
                    report_metrics.history()
                except _lib.Fail as error:
                    cases[f"invalid closed date {value}"] = archived["rel"] in str(error)
                else:
                    cases[f"invalid closed date {value}"] = False
    if failures := [name for name, passed in cases.items() if not passed]:
        fail("report_metrics selftest failed: " + ", ".join(failures))
    print(f"report_metrics selftest passed: {len(cases)} checks")


if __name__ == "__main__":
    selftest()
