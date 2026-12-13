# Architecture conventions

Each rule has an id. A review problem names the id.

## Module rules
| ID | Rule |
|---|---|
| AR001 | Well designed: the wiki page of each module names in one sentence the decision that the module hides. The code holds no such sentence and no reference to a document. A change of that decision that the design or the open milestone names touches one module. A public function does not only forward its arguments to one other function. The dependencies between modules hold no cycle. |
| AR002 | Extensible: a step can add one more instance of a type of the project, such as a data file, a message or a handler. It adds only the own places of the instance. When it repeats knowledge of the type in another place, stop and record a structural extension. The reviewer names each place outside the instance that repeats knowledge of the type as Shotgun Surgery, or states that there is none. An extension point has at least 2 users in the code or in the open milestone. Examples are a generic parameter, an interface, a registry or a switch. |
| AR003 | Maintainable: the reviewer names each touched module that the step text does not explain. Each module has a test that calls it through its public interface only. One fact lives in one definition, and each user reuses it under C003. |
| AR004 | A type is a group of things that the project already has and that share one structure. |
| AR005 | Knowledge of a type is a fact that holds for each instance, such as where its files lie or how a program loads it. |
| AR006 | The own places of an instance are its code, its data, its tests and its registration. A registration names the instance where the project lists the instances of its type. |
| AR007 | The reviewer names a place by its unit: a function, a method, a data structure, a constant, or a file without such units. |

## Architecture file
`docs/ARCHITECTURE.md` holds the layers and the structural dependencies of the project.

````
## Layers
| Name | Type | Modules | Uses | Owns |
|---|---|---|---|---|
| model | layer | `route`, `stop` | model | Validate routes and stops |
| app | layer | each other module | model, app | Coordinate user actions |
| session | group | `session`, `state` | model, app | Track the current session |
| restart | group | `restart`, `resume` | model, app | Restore a saved session |

```mermaid
flowchart LR
    n_app["app"] --> n_app & n_model
    n_model["model"] --> n_model
    n_restart("restart") --> n_app & n_model
    n_session("session") --> n_app & n_model
```

## Dependencies
| ID | Systems | Trigger | Action | Validation |
|---|---|---|---|---|
| DEP-02 | session, restart | A step adds state of a running session | Carry it through each restart path | TEST session_restart passes |

## Records
- added layer model M003 2026-11-08
- added DEP-02 M003 2026-11-10
- changed DEP-02 user 2026-11-12
````

| ID | Rule |
|---|---|
| AR010 | A dependency names two systems of the architecture file. A change of the first one needs a change of the second one. Neither the compiler nor the tests of the step show a miss. A rule on how to work names no second system and is never a dependency. Examples are a rule for the wiki, a document or a check. A coupling that came back in the reviews is first a candidate for a refactor that removes it. |
| AR011 | An id is `DEP-` and a number of two digits, from `DEP-01` on. An id is never used again, also after the removal of its row. |
| AR012 | The section `Dependencies` holds max 9 rows. A further row needs a removal first. |
| AR013 | `Validation` is a check that a tool or the reviewer can run. |
| AR014 | `Trigger` names the kinds of change that meet the row, not only the kinds of state that it guards. |
| AR015 | Only `python -m tools.architecture` writes the file. Each add, change and removal writes one record line with the source or the reason. |
| AR016 | `python -m tools.architecture change` writes new cells into a row on a decision of the user. The row keeps its id. |
| AR017 | `architecture-add` proposes a row at two times only: at the milestone creation from the design, and at the plan close for a topic that came back. The user decides. |
| AR018 | `architecture-remove` removes a row only in the close of a refactor plan, and only when the reviewer agrees that the row has no value any more. |
| AR019 | Each row belongs to the project. The setup adds no row. |
| AR020 | The section `Layers` holds one row per layer and per named group of modules. `Type` is `layer` or `group`. `Uses` names the layers that the modules of the row use, or `none`. |
| AR021 | `Systems` names the two systems of a dependency. Each system is a `Name` of the section `Layers`. The tool refuses another name. |
| AR022 | `python -m tools.architecture layer` adds a row of the section `Layers` or writes new cells into it, on a decision of the user. A row that another row names stays. |
| AR023 | `Owns` names the responsibility of the layer or group in 1 to 12 words. The user approves it with the row. The tool reads tables without `Owns`. On the next write it marks each row without a decision as `pending approval`. |
| AR024 | The reviewer compares each changed module with `Owns`. For a misplaced responsibility, name the code, the current row and the row that owns the decision. Never infer a responsibility from a missing cell or `pending approval`. |
| AR025 | The tool draws one Mermaid diagram below a nonempty Layers table. Rectangles show layers, rounded boxes show groups and arrows show `Uses`. The tool sorts names and targets and checks the diagram against the table. |

The former ids retire and stay unused. AR001 was C011, AR002 was C012 and the row DEP-01, AR003 was C015. AR004 to AR007 were D2212 to D2215. AR010 was D2201 to D2203. AR011 was D2200, and AR012 to AR018 were D2204 to D2210. AR019 was D2211.
