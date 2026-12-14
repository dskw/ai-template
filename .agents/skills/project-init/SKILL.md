---
name: project-init
description: Binds the setup to one project. Asks for the product, the platforms, the stack, the tools, the pipeline, the licenses, the MCP servers and the model of each tier, then writes and commits the project bindings. Use it once, before the first milestone.
---
# project-init

The procedure and the formats are in `BINDINGS.md` beside this file.

## Start
1. Check that the release includes `tools/setup.lock`. If absent, get the project ZIP per `tools/SETUP.md` before initialization. Keep the lock in Git. Run `python -m tools.setup`. It is safe to run again. Follow Provider verification in `tools/PROVIDER.md` under the signed-in OS user.
2. Run `python -m tools.project check`. When it passes, stop and tell the user to use `project-update`.
3. Read each document in `docs/design/`.
4. When `docs/design/` holds no document, ask question 1. When the user adds documents first, stop.

## Question rules
- Use the question tool of the harness when the session has one. If not, ask in text with numbered options.
- A question has two to four options. The user can always type a different answer.
- Show a value that you derived from `docs/design/` as the first option, marked as derived. Do not ask for it again.
- A question that allows more than one answer is a multiple select question.
- Ask one question at a time and max three in one turn.
- Never decide an answer. Stop when a question has no answer.

## Questions
| # | Question | Form | Options |
|---|---|---|---|
| 1 | Where does the project information come from? | single choice | I describe it now. I add documents to `docs/design/` first. |
| 2 | What is the product? | free text, one to three sentences | The derived text to confirm, or a new text. |
| 3 | Which target platforms? | multiple select | The derived platforms. The common platforms for the product type. |
| 4 | Which file type has a start script on each platform? | single choice per platform | The common type, for example `bat` on Windows and `sh` on Linux. |
| 5 | Which programming languages and frameworks? | multiple select | The derived stack. The common stacks for the platforms. |
| 6 | Which formatter, linter, comment check and test runner per language? | single choice per language | The standard tool of the language. One alternative. A comment check is a command that refuses each comment without a tool reason. |
| 7 | Which time limits end a hung test and a hung test run? | single choice | 5 minutes per test and 30 minutes per run. Limits that the user names. |
| 8 | Is the product deployed? | single choice | Not deployed. Deployed, the user writes `DEPLOYMENT.md` now. |
| 9 | Does the project have a CI pipeline? | single choice | None, the project lives on the local machine. A pipeline on the host that the user names. |
| 10 | Which MCP servers? | multiple select | The suggested servers. None. |
| 11 | Where is the source of the installed dependencies? | single choice | The derived folder of the stack. None. |
| 12 | Which groups of its domain does the wiki need? | multiple select | The derived groups, for example content and tuning values. None. |
| 13 | Is the product commercial? | single choice | Commercial. Not commercial. Not decided, which counts as commercial. |
| 14 | Are paid libraries and paid assets allowed? | single choice | Not allowed. Allowed. |
| 15 | What does the project already hold a license for? | free text | Nothing. The items that the user names. |
| 16 | Which licenses are free? | single choice | The common licenses that allow commercial and open source use and ask for no attribution in the product. A list that the user names. |
| 17 | Which model runs each of the tiers `light`, `standard` and `deep` for each cloud provider? | single choice per cloud provider | For Codex, the models and efforts in `BINDINGS.md`. For other cloud providers, the small, the middle and the largest model. The model of the session for each tier. Models that the user names. |
| 18 | Which trust boundaries does the product have? | multiple select | The derived boundaries, for example messages of other machines, a server, a local control socket and outside files. None. |
| 19 | Who confirms a step close after the answer of the user in the chat? | single choice | `prompt`: the permission prompt asks again, the default. `agent`: the session passes the answer of the chat. |

Ask question 1 only when `docs/design/` holds no document.

## MCP servers
1. Derive candidates from the platforms, the languages, the frameworks and the external systems in the answers and in `docs/design/`.
2. Examples are a database, a browser for UI checks, a device bridge, a documentation lookup and an issue tracker.
3. For each candidate, state in one line what it gives the agent and which step type uses it.
4. Suggest no server without a use in this project. `none` is a valid answer.
5. The user approves entries, removes entries and adds servers.

## Writes
Prepare the bindings in the Writes section of `BINDINGS.md` beside this file.
Run `python -m tools.project readme` to preview what initialization will do with the root `README.md`.

## Confirmation
1. Show the user a summary of all writes. Include the README action and the proposed content for a new or replacement file.
2. Ask for one confirmation: confirm, change an answer, or stop.
3. After the confirmation, write the bindings. Leave the root README to the tool.
4. Run `python -m tools.project init`. Fix each item that it names and run it again.
5. Tell the user to approve the MCP servers and the hooks when the provider asks.
