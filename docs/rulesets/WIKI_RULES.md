# Wiki rules

## Developer wiki
| ID | Rule |
|---|---|
| D2400 | Write for a developer who needs to run, change and diagnose the product. Keep agent procedures, proposals and review history out of the wiki. |
| D2401 | Lead an explanation with a user goal, a decision and its consequence. Follow one example through triggers, state changes and handoffs. Name each decision owner and path (AR001). Explain what must stay true, why and what breaks otherwise. Link to the change and its exercise. Use tests as evidence. |
| D2402 | Choose groups by reader task. Keep useful domain groups and nested pages. The project keeps its reader brief in `docs/design/WIKI.md` or existing local guidance. |
| D2403 | Cover setup through the first visible success, a repository tour, architecture and key flows, build, run, tests and debugging. Explain what each test environment proves and misses. Include privacy, operations and release procedures where the product needs them. |
| D2404 | Distinguish authoritative data, derived state and caches. Identify writers and units. Explain compatibility, concurrent changes, interruption, recovery and degraded operation where relevant. Algorithm and evaluation pages give inputs, assumptions, a reproducible case, measurements, interpretation and limits. Integration guides explain actual responses, error mapping and retries. |
| D2405 | Choose the form by question. Explain why, teach a first success, guide a change, list a contract or diagnose a symptom. Keep repeated checks, staged prerequisites and failure tables in shared procedures. |
| D2406 | A change recipe names the entry point, affected producers and consumers, compatibility constraints, edits, test or manual exercise and expected result. Link to shared procedures. For each symptom, distinguish causes by observable evidence. Give the fix and a check for recovery. |
| D2407 | Introduce the product, its parts and terms in `README.md`. Map learning, changing and diagnosing to distinct tasks and guides. Distinguish current behavior from examples, prototypes and plans. Document only commands that the repository supports. |
| D2408 | Each page must be reachable from the overview. The starter viewer lists each page once in `_sidebar.md` with paths from the wiki root. Keep existing navigation and working URLs. Link only to local targets inside the wiki or to external web URLs. Check that offline and HTTP views reach the intended article and heading or local asset. |
| D2409 | For mutable defaults, name the field or constant, its source, meaning and effect. Omit the current value. Give exact protocol codes, units, compatibility limits, examples and measurements when necessary. Cite the contract or measurement conditions. Review number warnings from `python -m tools.docs_lint` in context. |
| D2410 | Extend the existing article first. Explain a fact in detail once. Link related systems, consolidate repeated advice and update navigation for new topics. |
| D2411 | Show navigation, controls by state and visible results. Explain a decisive cue and the confusing alternative in text. Use a still for layout, matching views for transitions, a timeline for timing or a diagram for branches. Use text alone when it suffices. |
| D2412 | Link wiki pages and assets relative to the article. Teach essential outside material locally. Cite a repository path and section or a verified source URL. Name relevant symbols, tests and contracts. Distinguish observations and limits. The design and code remain authoritative. |
| D2413 | The project owns its brief, articles, images, viewer and exports. Preserve local checks through command bindings. Never overwrite authored files during generation or upgrades. For current behavior use approved captures of the actual build. Label mockups, reference art, staged states and separate sessions. Exclude sensitive data and unrelated files. |
| D2414 | `python -m tools.build_wiki_bundle` refreshes offline page data. Its `check` verifies navigation, viewer destinations, images, declared capture metadata, references, diagrams and generated data. Use `links` for migration. List external names in `wiki_names` of `tools/project.toml`. |

Run `python -m tools.build_wiki_bundle open`, or run `python -m http.server 8000 --directory docs/wiki`.
