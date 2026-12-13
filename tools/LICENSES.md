# License inventory

`python -m tools.licenses` compares the project inventory with the configured sources and project policy.
The check cannot grant legal clearance or verify permission, ownership or compliance with each condition.

## Inventory

The project owns `docs/LICENSES.md`. A setup update keeps that file.
The tool still reads the first six columns alone. It reports unknown scope, use and payment for those rows.
Add the last four columns to the header, separator and each row to record those details.

| Item | Source | License | Author | Attribution | Condition | Version | Scope | Use | Paid |
|---|---|---|---|---|---|---|---|---|---|
| assets/map.png | Artist pack 7 | Custom | Map Studio | Map by Map Studio | Max 1000 users | 7 | game | commercial | yes |
| test-map | Example registry | Example-Lab | | | Internal trials only | 1 | development | evaluation | no |
| tile-library | Example registry | MIT | | | Input to tile-maker | 2 | generator | commercial | no |

- Use the exact package name or repository path for `Item`. Record the origin and terms reference in `Source`.
- Copy the license expression into `License`. Include the exact version when the dependency command reports one.
- Record the author and required credit in `Author` and `Attribution`.
- Record other obligations in `Condition`, including limits, required notices, modifications or restrictions on generated output. Review this text by hand.
- Set `Scope` to `game` for items the product ships, `development` for internal tools or `generator` for a generator and its dependencies.
- For generated assets, record the model, inputs and generator dependencies under `generator`. Identify the output in their conditions.
- Record a separate `game` row for an output with its own terms or credits. Include a dependency under `game` only if the product ships it.
- Set `Use` to `evaluation` for trials only or `commercial` for documented commercial use. A commercial project rejects evaluation rows.
- Set `Paid` to `yes` or `no`. When `paid = false`, a paid item requires its exact name in `held`.
- Permission to pay does not prove acquisition. Verify each grant and its version before use.

## Coverage

```toml
[licenses]
commercial = false
paid = false
held = ["assets/map.png"]
free = ["MIT"]
dependencies = "python scripts/dependency_licenses.py"
assets = ["assets/*.png", "generator/inputs/**"]
```

The optional `dependencies` command prints one line per dependency with tab separators.
Each line holds the name, the license expression and an optional third field for the version.
Report each version separately. Include transitive dependencies and the dependencies of development tools and generators.
The checker compares the expression exactly after trimming field edges. A two-field line leaves the version unchecked.
A license outside `free` needs a matching row. A listed item must match even when a new expression appears on the free list.
Record free items too when they have credits or conditions, or when you need their scope in the report.

The optional `assets` list names repository globs for outside inputs.
Each matching file needs a row, including free items.
The check sees tracked files and new files that Git does not ignore.
The report identifies missing configuration and empty results. Review omitted sources and files outside those globs by hand.

```mermaid
flowchart TD
    source[Check each outside item] --> shipped{Ships with the game?}
    shipped -->|Yes| game[Record game scope]
    shipped -->|No| generator{Used for generation?}
    generator -->|Yes| input[Record generator scope]
    generator -->|No| dev[Record development scope]
    game --> check[Check terms and project policy]
    input --> check
    dev --> check
    check --> notices[Review draft game notices]
```

## Notices

`python -m tools.licenses notices` prints draft credits for explicit `game` rows on standard output.
The report goes to standard error. An inventory error stops the draft.
Review missing credits and required license texts before packaging. The draft omits unknown scopes and items without rows.
