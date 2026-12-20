# License rules

## Licenses file
`docs/LICENSES.md` records sources, versions and terms. See `tools/LICENSES.md` for the inventory format and notice checks.
The tool accepts older six-column files and reports unknown scope, use and payment.

```
| Item | Source | License | Author | Attribution | Condition | Version | Scope | Use | Paid |
|---|---|---|---|---|---|---|---|---|---|
| map-tiles | https://example.org/map-tiles | CC-BY-4.0 | Example Maps | Map data by Example Maps | | 1 | game | commercial | no |
```

| ID | Rule |
|---|---|
| D1900 | An outside item is a library, an asset or a code pattern that the project did not make. `Item` is its name in the manifest, or its path. |
| D1901 | Record each item outside the free list and each asset in the configured globs. Record other items with credits or conditions too. |
| D1902 | `Attribution` holds the text that the license asks for. `Condition` holds each other condition of the license or of the terms. |
| D1903 | Check each generator, model and input where the generation runs. Record the terms that apply to the output in the project that ships it. |
| D1904 | The terms of a model or a tool can set a condition beyond the license name. An example is a free license that ends above a limit of revenue or users. A source with such a condition counts as outside the free list. Its row holds the condition. |
| D1905 | `python -m tools.licenses` reads the license of each dependency of the manifests. It lists each dependency with a license outside the free list that has no row. |
| D1906 | The plan gate and the milestone gate run the license tool. An item that it lists gets its row, or the user removes the item. |
