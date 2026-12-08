# Code conventions

Each rule has an id. A review problem names the id.

## Baseline rules
| ID | Rule |
|---|---|
| C001 | A change does what its step text says, not more and not less. |
| C002 | A change does not break a caller of the changed code. |
| C003 | A change reuses existing code. It does not duplicate a function, a type or a code path that exists. |
| C004 | A change does not expose data or secrets. No secret goes into a log, an error text, a test file or a commit. A secret comes from the environment or from a file outside the repository. |
| C005 | A change is as small as the step allows. A utility with one caller stays inline. |
| C006 | Handle only the errors that the runtime can cause. Do not handle errors that the architecture prevents. |
| C007 | No fallback, legacy path or migration without an entry in `DEPLOYMENT.md`. A default value for a missing field of a config or settings file is no fallback. |
| C008 | No narrative comments. Tool-directed annotations only. |
| C009 | UI text follows `docs/design/`. A label is max 3 words. A tooltip is max 12 words. |
| C010 | Prefer the word type for a category in names, comments and rule texts. Use the word kind only when type already has a meaning in the same context. |
| C011 | Well designed: the wiki page of each module names in one sentence the decision that the module hides. The code holds no such sentence and no reference to a document. A change of that decision that the design or the open milestone names touches one module. A public function does not only forward its arguments to one other function. The dependencies between modules hold no cycle. |
| C012 | Extensible: a new instance of a type follows the row `DEP-01` of `docs/DEPENDENCIES.md`. An extension point has at least 2 users in the code or in the open milestone. Examples are a generic parameter, an interface, a registry or a switch. |
| C013 | A fix removes the cause of a defect. A longer limit, a retry, a tolerance or a delay is not a fix. A changed budget, warmup, sample, tolerance or expected value of a check is not a fix either. Such a change needs a decision of the user, and the report of the agent asks for it as an open question. |
| C014 | A step that adds an outside library, asset or code pattern checks its license against the free list of `tools/project.toml`. A license outside the list adds a row to `docs/LICENSES.md` in the same step. A license that the license answers of the bindings forbid blocks the step. |
| C015 | Maintainable: the reviewer names each touched module that the step text does not explain. Each module has a test that calls it through its public interface only. One fact lives in one definition, and each user reuses it under C003. |
| C016 | When an external program resolves a path against the wrong folder, each call of it goes through a wrapper tool. The wrapper turns each path argument into an absolute path in the worktree of the caller. It refuses a path outside that worktree. The agent guard refuses a direct call of the program. |

## Security rules
An untrusted input crosses a trust boundary of `[security]` in `tools/project.toml`, for example a message of another machine or an outside file.

| ID | Rule |
|---|---|
| C020 | The code validates each untrusted input before its use. A length, an index, an id, a number and a text get a bound check before an allocation, an index or a state change. |
| C021 | A local control socket binds to the loopback address. A socket for other machines takes only the messages of its protocol. |
| C022 | An untrusted input never builds a command, a query, a path or a format string. Check it against a fixed list or escape it. A path from such an input stays inside its folder. |
| C023 | A token, a key or a session id comes from a cryptographic random generator. Its check runs on each request that it guards, before the request changes a state. |
| C024 | Deserialization of an untrusted input uses a data format without code execution and a size limit. |
| C025 | A new or changed dependency comes from the registry of the stack and passes the dependency audit of `[security]`. |

## Encoding rules
| ID | Rule |
|---|---|
| C100 | A text file is UTF-8 without a byte order mark. |
| C101 | A line ends with LF. |
| C102 | Source, documents and configuration hold ASCII characters only. A file that must hold non-ASCII characters has a row in the Non-ASCII allowlist. |
| C103 | A script passes the encoding `utf-8` when it opens a text file. |
| C104 | `python -m tools.fix_encoding` repairs a byte order mark, CRLF and Windows-1252. It keeps a file with a control byte until the escape replaces the byte. Replace a non-ASCII character by hand. |
| C105 | A source or document file holds no control byte other than tab, LF and CR. Write such a byte as an escape, for example `\0`. The encoding check reads each file by its extension, also when Git counts it as binary. A path of the Non-ASCII allowlist is exempt. |

## Tool rules
| ID | Rule |
|---|---|
| C200 | Run a tool in the form `python -m tools.<name>` from the repository root. |
| C201 | A tool file has an underscore name, for example `tools/step_close.py`. |
| C202 | A tool writes a file through a temporary file and a rename. |
| C203 | A tool is safe to run again. It continues from the first effect that is missing. |

## Check procedure
```mermaid
flowchart TD
    write[Agent writes a file] --> pre[python -m tools.pre_write]
    pre -->|blocked| source[Edit the source or use the tool]
    pre -->|allowed| post[python -m tools.post_write]
    post --> generator[Generator for the changed file]
    generator --> check[python -m tools.check on the file]
    check -->|fail| fix[Fix the file]
    fix --> write
    check -->|pass| next[Continue]
    next --> commit[git commit]
    commit --> staged{Markdown files only?}
    staged -->|yes| documents[python -m tools.check: document checks of the staged files]
    staged -->|no| full[python -m tools.check on the full tree]
    documents -->|fail| fix
    full -->|fail| fix
```

## Non-ASCII allowlist
| Path |
|---|
| docs/design/** |
| docs/research/** |
| docs/plans/**/evidence/** |
| docs/milestones/evidence/** |
| docs/wiki/assets/** |
| DEPLOYMENT.md |

## Languages
`project-init` writes this table. `python -m tools.check` runs the formatter and the linter from `tools/project.toml`.

| Language | Formatter | Linter | Naming | Source | Tests |
|---|---|---|---|---|---|

## Project rules
The rules of the project start at C300.

| ID | Rule |
|---|---|
