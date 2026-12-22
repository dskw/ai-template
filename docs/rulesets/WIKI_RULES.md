# Wiki rules

## Reader and structure
| ID | Rule |
|---|---|
| D2400 | Write for a junior developer who knows the programming language, but not the product, its terms, its architecture or its libraries. |
| D2446 | With `wiki = "off"` in `tools/project.toml`, each wiki tool prints one line and passes. Skip each wiki step of a skill. A project without bindings and without a page plan counts as off. |
| D2402 | The default groups are `start`, `architecture`, `systems` and `working`. Another group needs three pages and an entry in Extra groups. |
| D2403 | `start` and `working` hold how-to pages. `architecture` covers context, building blocks, one runtime flow, data and shared concepts. Its overview holds the code map. |
| D2417 | `docs/WIKI_PLAN.md` is the approved page plan. Its table `Pages` holds one row per page in sidebar order: the path, the type and the questions that the page answers. A row can precede its page. |
| D2418 | The section Wiki of `docs/rulesets/PROJECT_RULES.md` holds the page budget. A new page needs a change of the page plan first. |
| D2407 | `README.md` is the overview. It introduces the product and its parts, maps reader tasks to pages and links the glossary. |
| D2408 | `_sidebar.md` lists each page once, with a path from the wiki root, in the order of the page plan. |
| D2419 | `start/glossary.md` is the one glossary. It holds each project and domain term in a table `Term`, `Meaning`. No other page holds a term table. |
| D2420 | Link a term on first use as `[term](../start/glossary.md)`. Add a missing term to the glossary, not to the page. |

## Page types
| ID | Rule |
|---|---|
| D2421 | A system page has six H2 sections in this order. They are What it does, How it works, Invariants, Where the code is, How to change or extend it and Gotchas. Each page of `architecture`, `systems` and an extra group is a system page or an interface page. |
| D2422 | What it does: 3 to 6 sentences from the view of the user, without symbol names. |
| D2423 | How it works starts with one overview Mermaid diagram of the whole system. Then choose the 3 to 6 H3 topics that a developer must understand. |
| D2424 | A topic with a sequence, a state change, a data flow or an ownership relation starts with a small diagram of max 10 nodes. Max three paragraphs explain it. |
| D2425 | Prefer a sequence diagram or a state diagram. A flowchart never repeats code line by line. |
| D2426 | Each diagram and each image has a one-line caption in italics below it. |
| D2427 | How it works ends with the topic `Worked example: ...`. It follows one case from the input of the user to the visible result as numbered steps. |
| D2428 | Invariants: 3 to 6 things that must stay true. Each names what breaks when it does not hold. |
| D2429 | Where the code is: one table `Role`, `Path` that includes the tests. |
| D2430 | How to change or extend it: 2 to 4 common tasks. Each names the files to touch and the test that must pass. |
| D2431 | Gotchas: a short list of failures that are not obvious, each with its cause. |
| D2432 | An interface page has these H2 sections in this order: Purpose, Screens and flow, Rules, Where the code is. |
| D2433 | A how-to page has one H2 section per task, two or more. Each task ends with a command or a result that the reader can check. |
| D2447 | Each page starts with its one H1 title. A page of `start` or `working` is a how-to page or the glossary. |
| D2434 | A page can end with one plain `Sources:` line that cites design sections or contracts by path. |
| D2435 | When a system needs more than 6 topics, cover its lifecycle and add a second page to the page plan. |

## Writing
| ID | Rule |
|---|---|
| D2401 | Explain each rule with its reason and with what goes wrong otherwise. Leave a fact without a reason to the code. |
| D2436 | Give a reason only when code, a test, a comment or a design document shows it. Never invent a reason. |
| D2445 | Verify each statement in the source before you write it. Leave out what you cannot verify. |
| D2437 | Diagrams and tables carry the structure, prose carries the reasons. A paragraph has max four sentences. Use a table for states, values, messages and ownership. |
| D2438 | How it works holds no bullet list of single facts. A real enumeration has max 5 items. |
| D2439 | Explain a library concept or a pattern in one plain sentence at its first use. |
| D2410 | Assume no knowledge of other pages. Say in one sentence what a system does that this page depends on. |
| D2441 | Explain the mechanism, not each function. Name a symbol only when the reader must find or change it, about 15 per page. |
| D2409 | Name a value with its constant and its unit when the value matters for understanding. |
| D2404 | Separate the authority from derived state. Say which module is the single writer of each piece of state. |
| D2442 | Write plain and direct sentences. A sentence can have more than one clause when the thought needs it. |
| D2443 | Describe what the code does today, and mark other work as "planned, not built". Write no history and no word of the development process, such as milestone or agent. List a product word in `wiki_names`. |
| D2405 | How it works explains, and How to change or extend it instructs. Never mix them. |
| D2444 | A section fits one screen. Only How it works and a page of Long pages run longer. |

## Figures and links
| ID | Rule |
|---|---|
| D2411 | Show one screenshot per major screen of each surface in Screenshot surfaces. Give it an alternative text and name the commit of the capture in its caption. |
| D2448 | A figure never carries its meaning by color alone. Check it in a narrow and a wide view. |
| D2413 | Capture the actual build with the capture command of the project rules. Label a mockup or a staged state. Exclude sensitive data. |
| D2416 | The optional `docs/wiki/figures.json` declares captures and image folders. `python -m tools.build_wiki_bundle check` prints its format errors. |
| D2412 | Link wiki pages and assets relative to the page. Name a repository file as a path in a code span. Link only local targets inside the wiki or web URLs. |
| D2414 | `python -m tools.build_wiki_bundle` refreshes the offline page data, and its `check` verifies the rules of this file that a tool can test. It warns for the guidance of D2423, D2424 and D2441. Use `links` for a link repair. |
| D2415 | Preview the wiki with `python -m tools.build_wiki_bundle open`, or with `python -m http.server 8000 --directory docs/wiki`. |
| D2440 | The model for a system page is `tools/wiki/example-system-page.md`. |

## Access
| ID | Rule |
|---|---|
| D2449 | The wiki is output for people. An agent reads `docs/wiki` only for a wiki task: `wiki-write`, the wiki review and the reader check. Each other task reads the code, the design and the rules. |
| D2450 | A plan, a research file, a memory, a design file and a code comment name no path under `docs/wiki`. A ruleset names the folder as a location and never a page. The docs lint refuses each other reference. |
| D2451 | A wiki page changes only in a wiki window. `python -m tools.wiki_write open update` opens it for the wiki update of a plan close, in a worktree without an open step. `open rewrite` opens it for Full rewrite in the main repository, with the answer of the user. `open repair` opens it under D2455. `close` ends it after the commit of the pages. `python -m tools.progress status` prints an open window. The plan creation and the milestone close refuse while a window of the main repository is open. |
| D2452 | Outside a window the pre-write hook refuses each write to `docs/wiki`. The commit check refuses each commit of it, and the read hook refuses each read, also a search whose path or glob names the folder. The ignore file `docs/.ignore` keeps the folder out of each search above it. `open review` opens a window for the reads of the milestone review, in the main repository without an active plan. It opens for a milestone without an open feature and without a bug, else only with the answer of the user. It ends at the next commit. A fix step of a plan review writes inside the window of the update. A project before its initialization has no window. |
| D2453 | `python -m tools.wiki_write off` switches the wiki off with the answer of the user. It creates the tag `wiki/<date>` and removes the project pages with their figures. It restores the starter pages and the starter page plan, binds `wiki = "off"` and commits with the tag name. The tag is the only place of the old pages. The viewer files stay. |
| D2454 | Only Full rewrite switches the wiki on. It writes each page from the source of the current project. The tagged pages are a hint for the page plan and the writer, never a source. |
| D2455 | A citation is stale when a page names a path or a code name that the checkout no longer holds. While a step of the plan is open, the commit check and the step gate skip the citations and print one warning with their count. `open update` prints each stale citation with its page and line, and the new path of a renamed file. The wiki update repairs each one. Without an open step the check refuses a stale citation. This holds at a commit, the plan merge, the plan gate and the milestone close. `open repair` opens the pages for the removal or replacement of stale citations. It needs the main repository without an active plan and the answer of the user. The tool limits no write of that window, so the writer changes only the listed lines. |
