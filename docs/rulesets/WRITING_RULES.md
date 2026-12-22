# Writing and structure rules

## Writing rules
| ID | Rule |
|---|---|
| D001 | A sentence has max 25 words. |
| D002 | Do not use a word or phrase of the blocklist in `tools/vale/styles/Project/Blocklist.yml`. |
| D003 | Write in active voice. |
| D004 | Write one instruction per sentence. |
| D005 | Use one word for one meaning. Do not use synonyms, idioms or figures of speech. |
| D006 | Use the technical names of the project: class names, tool names and protocol names. |
| D007 | A code identifier follows the naming rules of its language, not these rules. |
| D008 | A document shows a procedure with a Mermaid diagram. A diagram shows one procedure with its decision points. |
| D009 | A ruleset file states rules only. Each rule has an id. An id is unique in the rule tables of the ruleset files, `PROJECT_RULES.md` and the design files. A sentence of the form `Rules X to Y and Z are in <file>` names each rule of its prefix in that file. `python -m tools.rule_ids` checks both. |
| D010 | Research in `docs/research/` is input only. Text copied from it must pass the lint. The section Research file holds its frame. |
| D011 | The writing rules follow ASD-STE100, Simplified Technical English. |
| D012 | The lint skips the text of a code block, a record line of the form `<id> old: <text> new: <text> <date>` and a record line `security skipped`. D001 skips each extensions file and each problems file. D001 and D004 skip each page under `docs/wiki/` and `tools/wiki/`. |

## Lint exclusions
| Path |
|---|
| docs/design/** |
| docs/research/** |
| docs/plans/**/evidence/** |
| docs/plans/**/tmp/** |
| docs/milestones/evidence/** |
| docs/milestones/tmp/** |
| docs/wiki/assets/** |
| docs/wiki/index.html |

## Project structure
```
/AGENTS.md                                     (agent instructions for every provider)
/CLAUDE.md, /.claude/, /.codex/, /.pi/extensions/setup-hooks.ts, /.pi/settings.json, /.pi/mcp.json  (generated provider files)
/.mcp.json                                    (generated provider file)
/.agents/skills/[NAME]/SKILL.md                (skills, the source for every provider)
/.agents/source/agents/[NAME].md               (agent definitions)
/.agents/agents/, /.agents/hooks.json          (generated provider files)
/.agents/mcp_config.json                       (generated provider files)
/.agents/cases/[NAME].md                       (rare agent procedures that load on demand)
/.agents/hooks.yaml                            (hook definitions)
/.agents/mcp.yaml                              (approved MCP servers)
/.agents/.generated/manifest.json              (list and source hash of the generated files)
/tools/                                        (Python package with every tool)
/tools/project.toml                            (project bindings, written by project-init)
/[project_tools]/                              (tools of the project, outside the setup)
/experiments/EXPERIMENTS.md                    (index of practical trials, generated)
/experiments/EXP[NNN]-[NAME]/PROJECT.md        (question, procedure, results and decision)
/.worktrees/[PLAN ID]/                         (worktree of an active plan, not committed)
/docs/rulesets/[SUBJECT]_RULES.md              (one ruleset per subject: how to write, plan, code, test and review)
/docs/rulesets/PROJECT_RULES.md                (rules and review patterns of the project)
/tools/setup.lock                             (the template revision of an installation)
/tools/wiki/starter/                           (starter pages and page plan of an installation, restored by tools.wiki_write off)
/docs/ARCHITECTURE.md                          (layers and structural dependencies of the project, written by tools.architecture)
/docs/MEMORY.md                                (memory index, generated)
/docs/LICENSES.md                              (outside items, their terms and their source)
/docs/IDEAS.md                                 (ideas for later milestones)
/docs/memories/MEM-[NAME].md                   (one memory per file)
/docs/design/                                  (design documents of the user)
/docs/design/PROJECT.md                        (product, platforms and stack)
/docs/research/[ID]-[NAME].md                  (one research file per question, input only, ID in D2000)
/docs/research/tmp/                            (experiments of a research outside a plan, ignored by git)
/docs/reviews/[REPORT].html                    (recurring report with a stable name)
/docs/reviews/[YYYYMMDD-HHMM]-[TITLE].html     (one-off report in local time)
/docs/reviews/[REPORT]/                        (optional data folder with the same name as the page without .html)
/docs/milestones/PROGRESS.md                   (one row per milestone, generated)
/docs/milestones/M[NNN]-[NAME].md              (one milestone)
/docs/milestones/archive/                      (closed milestones)
/docs/milestones/evidence/                     (log or reproduction per bug, written by tools.progress add-bug)
/docs/plans/M[NNN]-P[NNN]-[NAME]/plan.md       (one plan)
/docs/plans/M[NNN]-P[NNN]-[NAME]/progress.md   (one row per step)
/docs/plans/M[NNN]-P[NNN]-[NAME]/implementation.md (changes, boundaries, messages and later changes of the plan)
/docs/plans/M[NNN]-P[NNN]-[NAME]/extensions.md (work found during the plan that is not in the plan)
/docs/plans/M[NNN]-P[NNN]-[NAME]/problems.md   (review problems, answers and records)
/docs/plans/M[NNN]-P[NNN]-[NAME]/evidence/     (raw output per step, written by tools.test, and per problem with a bug record)
/docs/plans/M[NNN]-P[NNN]-[NAME]/tmp/          (temporary files of the plan, the manual check package, deleted at plan close)
/docs/plans/M[NNN]-P[NNN]-[NAME]/tmp/logs/     (logs of the test tool in the worktree of the plan)
/docs/plans/M[NNN]-P[NNN]-[NAME]/tmp/research/ (experiments of a research of the plan)
/docs/milestones/tmp/                          (the manual check package of the milestone close, deleted at that close)
/docs/milestones/tmp/logs/                     (logs of the test tool outside a plan and of the timing tool, deleted at the milestone close)
/docs/milestones/tmp/audit/                    (file list, batches, read records and problems files of an audit, deleted at the milestone close)
/docs/plans/archive/                           (closed plans)
/docs/WIKI_PLAN.md                             (approved page plan of the developer wiki)
/docs/RENAMES.md                               (names that still hold the word of C010, written by the update and by tools.check_names)
/docs/.ignore                                  (keeps docs/wiki out of each search above it)
/docs/wiki/                                    (developer wiki, output for people, written in a wiki window)
/docs/wiki/README.md                           (overview of the product with the page map)
/docs/wiki/_sidebar.md                         (navigation of the starter viewer)
/docs/wiki/start/glossary.md                   (the one glossary of the wiki)
/docs/wiki/[GROUP]/[PAGE].md                   (pages in the groups of the page plan)
/docs/wiki/assets/                             (local images, viewer files and the offline page data)
/CHANGELOG.md                                  (versions, written by tools.milestone_close)
/DEPLOYMENT.md                                 (deployed version and compatible paths, written by the user)
```

| ID | Rule |
|---|---|
| D020 | `tools/` holds the setup tools of the template and the project bindings only. A plan never adds a tool there. |
| D021 | The tools of the project live in the folder of `project_tools`, which counts as code of the project. |

## File formats
| ID | Rule |
|---|---|
| D100 | A file uses three shapes only: frontmatter for fields, a table for items, a record line for an event. |
| D101 | A record line is a list item of the form `<type> <ids> <date>`. Only a tool writes a record line, also each line of a `Records` section. |
| D102 | A field has one meaning and one writer. |
| D103 | The tool that reads a file validates it and names the wrong line. |
