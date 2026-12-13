# Security review and dependency audits

Use `project-init` or `project-update` to bind the trust boundaries and the local audit command in `tools/project.toml`.
The following example assumes a game with messages from other machines and an existing project command for an offline audit.

```toml
[security]
manifests = ["**/Cargo.toml", "**/Cargo.lock"]
audit = "python -m project_tools.audit_offline"
audit_max_age_days = 7
include = ["denial of service", "rate limits", "resource exhaustion"]

[[security.boundary]]
name = "peer messages"
paths = ["src/network/receive/**"]
patterns = ['\bFromPeer\b']
instructions = "Check sender permissions and limits on message size, queue length and work per tick."

[[security.boundary]]
name = "map import"
match = "all"
paths = ["src/maps/**"]
patterns = ['\b(decode_map|unpack_map)\b']
instructions = "Check the limits on dimensions and expanded size before allocation."
```

## Review scope

Run `python -m tools.security scope <commit>` with the start commit of the step or plan.

| Trigger | Review condition |
|---|---|
| Default or `match = "any"` | Any path glob matches a changed file, or any pattern matches a changed source line anywhere. Either list can stand alone. |
| `match = "all"` | A path glob matches a file and a pattern matches a changed source line in that same file. Supply both lists. |
| Manifest | A changed path matches a manifest glob. This trigger applies independently of the boundary settings. |

Use repository paths with forward slashes and Python regular expressions.
Patterns cover additions and removals in the Git diff for the language extensions of the binding.
The tool cancels moves and indentation changes within a file. A clean sync adds no lines to the review.
Both names of a renamed file count for the review and the plan audit.
The report names matching paths and patterns. It omits the source text.
Use a path alone for handlers that need review on every change.
Use `all` only when the patterns identify each relevant change in those files.
Check the result on a known change inside the path and one outside it.

For network games, consider all three categories in `include` when clients can consume shared resources.
Without that choice, the reviewer drops these categories.
Check limits before allocation, decompression or queue insertion.
Check the total work per tick and the behavior when a client reaches its quota.
Use the protocol and local tests to verify the limits.

## Local dependency audit

Bind a trusted command that checks the dependency versions against local advisories.
Use a nonzero exit for findings, missing data or outdated advisory data.
The age check measures the time since a scan. The command must check the age of its advisory data.
Keep credentials and private output out of the binding.
List the lock files and manifests that the command reads.

| Command | Behavior |
|---|---|
| `python -m tools.security audit` | Always run the command. Use this before a separate release. |
| `python -m tools.security audit-status` | Report the local state without running the command. Only `passed` returns zero. |
| `python -m tools.security audit --due` | Run the command unless a current pass exists. Use this for periodic local checks. |

The plan gate always runs the configured command when the merge changes a manifest.
Set `audit_max_age_days` to a positive integer to check freshness at other plan closes too.
Without this setting, only the two freshness commands use the default of seven days.
The milestone gate always runs the configured command before release, including a premature close.
The merge runs it again after conflict resolution.
No background service runs these checks.

| State | Meaning |
|---|---|
| `unconfigured` | The project has no audit command. The optional gates skip it. The explicit commands return a failure. |
| `failed` | The command failed. Inspect its result locally. A failed gate blocks the close. |
| `stale` | No valid result exists, the age reached the limit, the clock moved behind the result or the inputs changed. |
| `passed` | The command succeeded for the current inputs within the age limit. |

The local record in the Git directory of each worktree holds the time, exit code and a digest.
The digest covers the command, manifest globs and matching file names and contents.
The file list includes tracked files and untracked files that Git does not ignore.
The record omits the command text and output.

```mermaid
flowchart TD
    gate[Close a plan or milestone] --> bound{Audit command?}
    bound -->|no| skip[Report unconfigured]
    bound -->|yes| force{Milestone or manifest change?}
    force -->|yes| run[Run local audit]
    force -->|no| age{Age limit in binding?}
    age -->|no| endgate[Continue gate]
    age -->|yes| fresh{Current pass?}
    fresh -->|yes| endgate
    fresh -->|no| run
    run --> pass{Passed?}
    pass -->|yes| endgate
    pass -->|no| stop[Block close]
```
