# lipi releases

## 1.9.0 — 2026-12-28

- `lipi check --structure --format json` now includes direct `covers` links
  from system documentation and all language editions, including optional
  ones. The graph uses the targets resolved by D6, including external ADRs.
  Overlapping documentation directories do not duplicate links.
- T2 and `structure.stale` still track help pages in `docs` outside
  `description`. Indirect decisions remain available through `lipi slice`.

### Upgrading your project for 1.9.0

1. Upgrade Lipi with `pipx upgrade lipi`.
2. The rules and templates have changed. Run `lipi init`.

## 1.8.0 — 2026-12-28

- Use `lipi map --roles` to compare producers and consumers across anchors,
  layers and connected repositories. The map counts each code location once
  in the total and shows locations with both roles, no role or an invalid role.
  Tests stay separate. Counts describe the markers found in readable sources.
- With `--roles --format json`, anchor rows include `role_counts` and
  `role_layers`. Without `--roles`, the output is unchanged.

### Upgrading your project for 1.8.0

1. Upgrade Lipi with `pipx upgrade lipi`.
2. The rules and templates have changed. Run `lipi init`.

## 1.7.0 — 2026-12-28

- Use `lipi worktree connect PATH` to share document numbers across local
  Git worktrees of the same project. `lipi new` and `lipi collect` reserve
  numbers before writing files. Use `lipi worktree list` to check membership
  and `lipi worktree disconnect PATH` to remove an unavailable copy.
- An unconnected worktree of a project with shared numbering must join
  before creating documents. Existing duplicates still require manual review.

### Upgrading your project for 1.7.0

1. Upgrade Lipi with `pipx upgrade lipi`.
2. The rules and templates have changed. Run `lipi init`.

Upgrade Lipi in all participating worktrees before connecting them.
Run the first `connect` while no one is creating documents.

## 1.6.4 — 2026-12-28

- `lipi new` handles `-h` and `--help` anywhere after `new`, including
  after the document type or title. Help leaves files and IDs untouched.
- W5 and `lipi check --structure` skip external links in the master plan,
  including their labels. Use relative links for local work items.

### Upgrading your project for 1.6.4

1. Upgrade Lipi with `pipx upgrade lipi`.
2. The rules and templates have changed. Run `lipi init`.

## 1.6.3 — 2026-12-25

- When you enable workflow documents in `lipi.json` and the master plan is
  missing, `lipi init` and `lipi init --dry-run` show where to create it by
  hand or how to preview migration of existing documents.

### Upgrading your project for 1.6.3

1. Upgrade Lipi with `pipx upgrade lipi`.
2. The rules and templates are unchanged. You can skip `lipi init`.

## 1.6.2 — 2026-12-25

- Lipi treats LF and CRLF alike when analyzing changes. New Lipi files use
  UTF-8 with LF. Migration preserves line endings when rewriting links.
- Linux is the primary platform. Release checks are required on Linux and
  macOS. Windows portability checks run on a best-effort basis.

### Upgrading your project for 1.6.2

1. Upgrade Lipi with `pipx upgrade lipi`.
2. The rules and templates are unchanged. You can skip `lipi init`.

## 1.6.1 — 2026-12-24

- W5 ignores work IDs in external link destinations in the master plan.
  IDs in link labels, local paths, and plain text still count. The same
  rule applies to references in `lipi check --structure`.
- Outside Git, W1 skips empty directories under `plan/`, including in an
  external workflow directory. A plan folder with attachments still needs
  its main document.

### Upgrading your project for 1.6.1

1. Upgrade Lipi with `pipx upgrade lipi`.
2. The rules and templates are unchanged. You can skip `lipi init`.

## 1.6.0 — 2026-12-24

- A slice of a local document now shows the decisions behind its `covers`,
  including decisions in connected repositories. A target can name an ADR,
  an anchor in its main file, or a documentation section that names the
  ADR in its own `covers`. No code marker is needed. Decisions and signals
  show the source lines of one path in text and in the JSON `covers` field.
- `lipi slice --staged` reads local `covers` from the Git index. Editing
  a section after staging it no longer changes the decisions shown for
  those links or the line numbers of their T3 signals.
- D6 now checks explicit `covers` targets in every documentation edition,
  including optional ones, and throughout `description`. Each source page
  is checked once, even when directories overlap. An invalid target is
  an error by default. T2 and the `--structure` graph keep their existing scope.

Projects that install from `v1` in CI can start failing as soon as that tag
moves. Once `v1.6.0` is available, run the following command from the project
root to find and fix invalid targets before switching.

```bash
pipx run --spec git+https://github.com/lipisutra/lipi.git@v1.6.0 lipi check
```

Setting `"codes": {"D6": "warning"}` in `lipi.json` temporarily lowers D6
for all pages, including the default edition. With `--strict`, warnings
still give exit code 1.

### Upgrading your project for 1.6.0

1. Upgrade Lipi with `pipx upgrade lipi`.
2. The rules and templates have changed. Run `lipi init`.

## 1.5.1 — 2026-12-09

- A discussion slice shows its recorded `Result` directly below the status,
  including for open discussions and discussions without linked tasks.
  JSON exposes the text in `target.result`.

### Upgrading your project for 1.5.1

1. Upgrade Lipi with `pipx upgrade lipi`.
2. The rules and templates are unchanged. You can skip `lipi init`.

## 1.5.0 — 2026-12-09

- Ordinary `lipi slice` results can show source quotes from accepted decision
  refinements and formally linked discussion outcomes, with file and line
  references.

### Upgrading your project for 1.5.0

1. Upgrade Lipi with `pipx upgrade lipi`.
2. The rules and templates are unchanged. You can skip `lipi init`.

## 1.4.3 — 2026-11-27

- Clean Git checkouts with LF or CRLF pass the managed-file and workflow
  index checks. Existing Windows lock fingerprints remain valid.
- Connected repository paths must be relative to the project on every OS.
  Paths with a root, drive prefix, or UNC share raise C1. Siblings such
  as `../neighbor` are supported.

### Upgrading your project for 1.4.3

1. Upgrade Lipi with `pipx upgrade lipi`.
2. The rules and templates are unchanged. You can skip `lipi init`.

## 1.4.2 — 2026-11-27

- A missing link to Lipi rules in `AGENTS.md` (V2) now fails `lipi check`
  at error level even if an older baseline contains V2. New baselines omit
  V2. Adding the link resolves the finding immediately.

### Upgrading your project for 1.4.2

1. Upgrade Lipi with `pipx upgrade lipi`.
2. The rules and templates are unchanged. You can skip `lipi init`.

## 1.4.1 — 2026-11-26

- Document text search gives several matching words in a paragraph a better
  chance of outranking an isolated question word. A distinctive term such as
  `API` can still outrank several common words.

### Upgrading your project for 1.4.1

1. Upgrade Lipi with `pipx upgrade lipi`.
2. The rules and templates are unchanged. You can skip `lipi init`.

## 1.4.0 — 2026-11-22

- `lipi slice --search 'question'` searches document headings and paragraphs.
  Each candidate includes a slice target, an excerpt, and a file and line to
  open. Use `name::question` to search one connected repository.
- When a text query misses, `lipi slice` suggests a search command for the
  same words. The agent instructions and first-task guide explain how to
  follow a match or try a connected repository.

### Upgrading your project

1. Upgrade Lipi with `pipx upgrade lipi`.
2. The rules and templates have changed. Run `lipi init`.

## 1.3.3 — 2026-11-21

- Agent instructions explain how to tell which part of a behavior a linked
  test confirms and how to report what remains unverified.
- The first-task guide explains how to choose a link worth marking and when
  a role helps a reviewer decide which code to open.

### Upgrading your project

1. Upgrade Lipi with `pipx upgrade lipi`.
2. The rules and templates have changed. Run `lipi init`.

## 1.3.2 — 2026-11-21

- The workflow rules explain when to ask the user to accept a decision or a
  completed plan, and how to refine or replace an accepted decision.

### Upgrading your project

1. Upgrade Lipi with `pipx upgrade lipi`.
2. The rules and templates have changed. Run `lipi init`.

## 1.3.1 — 2026-11-21

- Without a settings file, `lipi check` and `lipi audit` can check existing
  documentation and leave an unrelated `workflow/` directory untouched.
  `lipi baseline` and `baseline --prune` require a settings file. Run
  `lipi init` to configure the project.
- For an explicit Markdown address in a connected repository, `lipi slice`
  explains which read setting, file path, or anchor to check. JSON includes
  the cause in `reason` (schema 1). A query without an anchor in a neighbor
  without `lipi.json` returns `reason: no-config`.
- Agent instructions explain when to start with a section slice or a concrete
  symptom and when to link an issue to the documented behavior.

### Upgrading your project

1. Upgrade Lipi with `pipx upgrade lipi`.
2. The rules and templates have changed. Run `lipi init`.

## 1.3.0 — 2026-11-21

- `lipi slice --diff` and `--staged` show the old and new wording of changed
  Markdown sections alongside linked code and tests, in text and JSON. They
  distinguish changed markers from references still pointing at a deleted
  anchor.
- Code trace markers can declare `role=consumes`, `role=produces`, or both
  for a Markdown anchor. `lipi check` reports an invalid role or an invalid
  use of the attribute as T5. Its default level is `error`.
- `lipi slice` accepts `--role consumes` and `--role produces` for a target,
  a Git diff, or staged changes. Results include locations with missing or
  unrecognized roles. A removed link shows its role before the change.

### Upgrading your project

1. Upgrade Lipi with `pipx upgrade lipi`.
2. The rules and templates have changed. Run `lipi init`.

## 1.2.1 — 2026-11-20

- First-time setup calculates the baseline directly in the project. It no longer
  copies the project into a temporary directory. A dry run previews baseline
  creation without calculating it.
- The setup guide explains when to exclude data directories with `.gitignore`
  or `skip_dirs`.

### Upgrading your project

1. Upgrade Lipi with `pipx upgrade lipi`.
2. The rules and templates are unchanged. You can skip `lipi init`.

## 1.2.0 — 2026-11-20

- `lipi check` now reports which managed files `lipi init` would add, update,
  or stop managing. After upgrading Lipi, projects with older rules can see
  these V4 warnings both locally and in CI.
- `lipi slice --diff` and `lipi slice --staged` label related locations when
  multiple targets are affected. JSON location items include all matching
  targets in `matched_targets` with the existing `via` values preserved.
- The setup guide links to a walkthrough for existing projects. Managed
  agent instructions explain when to read a linked assertion and run its test.
- A symlink loop in a repository connection path now reports C1 on Python 3.13
  and later, as it does on earlier supported versions.

### Upgrading your project

1. Upgrade Lipi with `pipx upgrade lipi`.
2. The rules and templates have changed. Run `lipi init`.

If V4 reports unapplied changes from earlier releases, preview them with
`lipi init --dry-run`. Upgrade all checkers before configuring V4 in
`codes`: Lipi 1.1.x rejects that key with C1 (exit code 2).

To switch an existing pipx installation from the default branch or an exact tag to 1.x updates, run `pipx install --force git+https://github.com/lipisutra/lipi@v1` once.

## 1.1.1 — 2026-11-20

- Agent instructions explain when to follow a suggested repository search
  and how to trace a shared contract to the same anchor across components.

### Upgrading your project

1. Upgrade Lipi with `pipx upgrade lipi`.
2. The rules and templates have changed. Run `lipi init`.

## 1.1.0 — 2026-11-20

- A connection can extend its `docs` scope with `page_dirs`. Trace markers,
  slices, and maps use the same set of pages.
- When a local phrase has no match, `lipi slice` suggests commands to search
  connected repositories. JSON clients receive the commands in `suggestions`.
  A title match in a neighbor includes an openable path in text output.

### Upgrading your project

1. Upgrade Lipi with `pipx upgrade lipi`.
2. The rules and templates are unchanged. You can skip `lipi init`.

Update Lipi before adding `page_dirs` to `lipi.json`. Version 1.0.1 reports C1
for this key.

## 1.0.1 — 2026-11-20

- `lipi slice` counts marked test locations and explains how to read them.
  With connected repositories it reports local staleness coverage and how many
  locations have cross-repository links outside that check. The JSON schema remains at version 1.
- The plans shown by `lipi init` and `lipi mv` mention an archive only when it exists.
- `lipi new pln` omits a leading `Plan:` or `План:` from the generated filename.

### Upgrading your project

1. Upgrade Lipi with `pipx upgrade lipi`.
2. The rules and templates are unchanged. You can skip `lipi init`.

## 1.0.0 — First release

- Set up rules and starter files for packages and applications with `lipi init`.
- Check documentation, workflow documents, and links to code. A baseline
  records existing errors so teams can adopt lipi and track outstanding work.
- Use a slice to explore a target or Git diff, and a map to find related code
  and tests. Connect neighboring repositories explicitly.
- Move pages and directories while updating links and trace markers. Import
  existing workflow documents and index work items by status and closure date.
- Audit documentation for staleness and record review marks for individual
  links between code and documentation.
