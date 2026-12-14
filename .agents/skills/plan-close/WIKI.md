# Maintain the developer wiki

Use D2400 to D2414 of `docs/DOCS_CONVENTIONS.md` at initialization and each plan close.

1. Read the page map and navigation in `docs/wiki/`. Inventory topics, sources, images, checks, local exports and incoming links before writing.
2. Map reader tasks to articles. Identify gaps and conflicts. At close, use `python -m tools.step_close diff plan`, acceptance evidence, tests, design contracts and verified findings.
   Trace changed behavior through callers and consumers even when names stay the same. Search for removed names too.
3. Read the affected guides, including related overview, setup, testing and troubleshooting passages. Preserve richer explanations, groups and links.
   Revise them in place. Replace retired workflows with links to the current contract, command or procedure. Explain the lasting failure and recovery.
4. Link new topics from the map, navigation and related guides. Point to mutable defaults. Check exact values against D2409.
5. Trace each changed claim and recipe to current sources and evidence. Run `python -m tools.build_wiki_bundle`, then `python -m tools.build_wiki_bundle check`.
   Check existing local exports and bound wiki commands. Resolve broken references and inspect value warnings before committing.
6. At close, commit the changes or report why no page needs a change. At initialization, leave the commit to `project-init`.
