# Wiki task of the plan close
The task of the `implementor` agent of part 1 of `plan-close`.

Its task is an update of the pages in `docs/wiki/` that the changes of the plan touch.
The agent reads the page map of the overview first.
It updates only a touched page that the changes make wrong or incomplete, and a page that names a name of the list.
A change goes into the section of the page form that fits it.
A new system gets a new page, a row in the page map and a line in the sidebar.
A page names a constant or a data field and its meaning, never its value, so the update removes a value instead of changing it.
The agent runs `python -m tools.build_wiki_bundle check` before its commit and fixes each stale path or name that it names.
The agent commits.
