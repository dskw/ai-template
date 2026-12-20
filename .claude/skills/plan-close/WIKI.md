# Maintain the developer wiki

Use D2400 to D2414 of `docs/rulesets/WIKI_RULES.md` and [worked examples](../../../tools/WIKI_EXAMPLES.md).

## Reader brief
At initialization or adoption, infer readers and first questions from the design, usage and existing guides.
For each important flow propose a group, an example, an authoritative source and a visible result.
Include screen families, transitions, confusing choices and approved capture instructions where relevant.
Use question 12 and the write confirmation of `project-init`. Keep local terms, examples and checks.
Extend existing guidance in place or use the brief path in D2402.
Use `project-update` to add or refresh the brief on request after installation.

## Articles

1. Read the local brief if present. Read the page map and navigation in `docs/wiki/`. Inventory topics, sources, images, checks, local exports and incoming links before writing.
2. Map reader tasks to articles. Identify gaps and conflicts. At close, use `python -m tools.step_close diff plan`, acceptance evidence, tests, design contracts and verified findings.
   Trace changed behavior through callers and consumers even when names stay the same. Search for removed names too.
3. Read each affected article in full and check its inbound links. Include overview, setup, testing and troubleshooting. Preserve useful details and bookmarks.
   Revise the example through the changed decision. Consolidate duplicate procedures. Recheck figures and captions for changes to controls, timing, layout, state or prerequisites. Replace retired workflows with links to the current contract, command or procedure. Explain the lasting failure and recovery.
4. Link new topics from the map, navigation and related guides. For starter articles, link to relative `.md` paths with optional `#heading` or `?id=heading`. Use `#heading` within a page.
   Keep local assets inside the wiki. Run `python -m tools.build_wiki_bundle links` to locate unsupported destinations. Use D2412 for outside material. Point to mutable defaults. Check exact values against D2409.
5. Trace each changed claim and recipe to current sources and evidence. Run `python -m tools.build_wiki_bundle`, then `python -m tools.build_wiki_bundle check`.
   Check existing local exports and bound wiki commands. Resolve broken references and inspect value warnings before committing.
6. At close, commit the changes or report why no page needs a change. At initialization, leave the commit to `project-init`.

## Figures
Apply D2411 and D2413. Give informative images useful alternative text. Explain the decision and cue nearby, including timing.
Include build revision, display conditions and prerequisites with captures. Check narrow and wide views and the text without images.
Never depend on color, motion or tiny labels alone.
Use the optional `docs/wiki/figures.json` format in [worked examples](../../../tools/WIKI_EXAMPLES.md) for automatic checks.
