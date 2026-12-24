# Decisions from covers in a slice

A local page or section can bring a decision into the slice through
`covers` without a code marker. For a section, lipi reads its [anchor
region](slice-output.md#budget). For a page or a document selected by ID,
it reads the whole document. It skips fenced and inline code in Markdown.
A work item slice also looks at each local target named by a direct link
from the work item. A [diff slice](slice-diff.md#selection) looks at its
selected local targets. Each target uses its own region.

## Paths to a decision <a id="paths"></a>

| Example target in `covers` | How lipi finds the decision | Required `read` scopes for `core` |
| --- | --- | --- |
| `core::ADR-001` | Resolves the ID in the target repository. | `decisions` |
| `core::docs/api.md#request` | Reads the named documentation section and follows its `covers` links to unqualified ADR IDs in the same repository. | `docs`, `decisions` |
| `core::workflow/adr/adr-001-rule.md#example` | Finds the decision whose main file has that explicit anchor. | `decisions` |

All three forms also work with local targets. Intermediate local sections
can be in `docs`, `description`, a configured `languages.editions` edition,
or the root README. For a neighbor, the [documentation read scope](settings.md#repos)
includes `page_dirs`. Lipi reads only the named section in the specified
edition. Workflow documents, decision files and attachments, and agent rules
cannot serve as intermediate documentation, even in overlapping directories.
An ADR anchor must be unique within the main file and its decision ID must
be unique in the repository. A duplicate ID by itself does not make an
unambiguous ADR anchor invalid for D6.

An intermediate section allows one further step. A `covers` token with
`::`, including a reference back to the local project, is skipped there.
Lipi skips Markdown links, code markers, and links to other sections.
A neighbor needs its own `lipi.json` to resolve decision IDs. With only
`docs` in `read`, its section can be read, but the skipped decision lookup
gives no D6 or T4. An explicit `covers` link to a disallowed target still
gives [D6](codes.md#d6) in `lipi check`.

Lipi reads neither agent rules from neighbors nor third repositories.
An unavailable source is excluded and the slice reports [incomplete coverage
and T4](slice.md#repos). A direct query for an external target still needs a
local marker to bring a decision into `obey`. A decision found through
`covers` applies to the slice that follows that path. Code file slices and
`lipi map` keep their usual trace rules.

## Status and refinement <a id="status"></a>

The status belongs to the decision, including when the link names its
anchor. `obey` includes `accepted` decisions and follows `Refines` down to
their accepted refinements in the same repository. A branch stops at a
decision with any other status. `proposed` produces an `info` signal.
`superseded` and `rejected` produce T3 subject to `codes.T3`. Unknown
statuses contribute neither an `obey` item nor T3. In `lipi check`, T3
on `covers` still applies to explicitly written IDs.

Before applying the output limit, lipi counts each `(repo, target)` in
`obey` once. It prefers a path to the decision itself over one through a
base decision. Among equal paths it chooses the shortest, then compares
steps by repository, path, line, and target address. In a work item slice,
`via` still lists all direct targets that led to the decision.

## Text and JSON <a id="output"></a>

The path appears on the same line as the decision or signal. These are
the suffixes for the three forms in the table.

```text
(covers docs/api.md:8 → core::ADR-001)
(covers docs/api.md:8 → core::docs/api.md#request, line 5)
(covers docs/api.md:8 → core::workflow/adr/adr-001-rule.md#example)
```

In the second example, line 5 is the `covers` line in the named section.
When a refinement inherits the path, text adds `through refinements
core::ADR-001` inside the parentheses.

In JSON schema 1, an `obey` item or signal found this way adds `covers`,
an array with the steps of one example path. Each step gives the
owner-relative file `path`, its one-based `line`, and the canonical
`target`, including `#anchor` when the link names one. Each step has
`repo` for the source and `target_repo` for the destination only when
connections are configured. `null` means the local project. For example:

```json
{
  "repo": "core", "target": "ADR-001", "title": "Request rule",
  "status": "accepted", "relation": "mark",
  "covers": [
    {"repo": null, "path": "docs/api.md", "line": 8, "target_repo": "core", "target": "docs/api.md#request"},
    {"repo": "core", "path": "docs/api.md", "line": 5, "target_repo": "core", "target": "ADR-001"}
  ]
}
```

All three forms supply `relation: "mark"` in `obey`. An independent direct
`link` keeps its relation and also gets `covers`. A decision found only
through `Refines` has `relation: "link"`. If a path reaches that decision
through refinements, `covers_decision` gives the starting ADR ID without
its repository prefix. The starting and final decisions share an owner.

For T3, each distinct last step to the same decision gives one signal.
Two separate lines give two signals. With connections, the signal's
`repo` identifies the owner of its `path` and `target_repo` identifies the
decision's owner. When T3 concerns a refinement reached only through its
base decision, the last step still belongs to the base decision and the
signal has no top-level `path` or `line`.

Each decision or signal uses one line of the [output budget](slice-output.md#budget),
including the path. Text and JSON keep the same items.
