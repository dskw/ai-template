# License rules

## Licenses file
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
| D1907 | `docs/LICENSES.md` records sources, versions and terms. The project owns it, and a setup update keeps it. The tool reads an older six-column file and reports unknown scope, use and payment. |
| D1908 | `Source` holds the origin and the terms reference. `License` holds the license expression, with the exact version when the dependency command reports one. `Author` and `Attribution` hold the credit. Review `Condition` by hand. |
| D1909 | `Scope` is `game` for an item that the product ships, `development` for an internal tool, or `generator` for a generator and its dependencies. A generated output with its own terms or credits gets its own `game` row. A dependency counts as `game` only when the product ships it. |
| D1910 | `Use` is `evaluation` for trials only, or `commercial` for documented commercial use. A commercial project rejects evaluation rows. `Paid` is `yes` or `no`. When `paid = false`, a paid item needs its exact name in `held`. Verify each grant and its version before use. |
| D1911 | The `dependencies` command lists each version separately, with the transitive dependencies and those of development tools and generators. A license outside `free` needs a matching row, even when a new expression appears on the free list. |
| D1912 | Review the sources and the files outside the configured `assets` globs by hand. |
| D1913 | Before packaging, run `python -m tools.licenses notices` and review its draft credits and the required license texts. |
