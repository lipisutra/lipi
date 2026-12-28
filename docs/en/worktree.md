# Share document numbers across Git worktrees

Connect checkouts of the same project to give each document type one
numbering sequence across those checkouts. Use a version of Lipi with
worktree support in each checkout.

## Connect the project roots <a id="connect"></a>

Make the first connection before anyone starts allocating numbers in parallel.
From one project root, pass the path to the same project in another Git worktree.

```bash
lipi worktree connect ../parallel
lipi worktree list
lipi new iss "First" bug
```

If neither checkout has used an issue number, this creates `ISS-001`.
Running `lipi new iss "Second" bug` in `../parallel` then creates `ISS-002`,
even before the first issue is committed. Repeating `connect` is safe.
Run `lipi worktree help` for usage.

Both project roots must share the same Git common directory and have the
same relative path from their respective worktree roots. For example,
`one/app` can connect to `two/app` in the same Git repository. A separate
clone, even with the same remote, has its own sequence. Membership follows
the physical project path across branch changes. A replacement checkout of
the same project at that path inherits membership.
If Git was initialized with `--separate-git-dir`, Lipi needs the local
`core.worktree` setting to verify the primary checkout before connecting it.

Each member needs its own `lipi.json`. The settings file and the paths used
for numbering must be inside the project and free of symlink components.
An external workflow directory and `--config` are available in standalone
mode only. This group is independent of [repository connections](settings.md#repos).

## What reserves a number <a id="allocation"></a>

Lipi stores the group and a maximum for each document type under `lipi/`
in the Git common directory. A lock serializes changes to membership and
number allocation. For each new number, Lipi uses the greater of the saved
maximum and the numbers in member checkouts. It reserves the number before
creating the file, so an interrupted write can leave a gap.

In other members Lipi reads only path settings and the names of files and
directories. It scans all years, `<workflow>/history/` and `history/` at the
project root, ignored names, uncommitted documents, and `.agents/lipi-feedback/`
for issue numbers. A missing directory contributes no numbers. The scan stays
local and skips symbolic links and nested repositories. New decisions use the
naming convention of the checkout that creates them.

Shared allocation applies to [`new`](commands.md#new) and to new issues in
the destination project for [`collect`](commands.md#friction). Each command
refreshes only its local index. `check`, `slice`, and `map` skip the group
scan. [W2](codes.md#w2) still checks duplicate IDs in the current tree.
Resolve existing duplicates and their references by hand. The scan covers
names present on disk. Git history, staged-only files, and paths omitted by a
sparse checkout are outside its scope. Manual numbering and `migrate` assign
IDs independently of the group.

## Inspect membership and recover <a id="recover"></a>

`lipi worktree list` reports whether the current checkout is a member and
shows saved absolute project paths, availability, and problems it finds.
The output follows the interface language. In a Git project, `list` exits
with 0 even when a member is unavailable. A damaged registry or a command
used outside Git produces an error and exit code 2.

Only members can allocate numbers while the group is active. To add a
checkout, run `lipi worktree connect <path-to-member>` from its project root.
To remove a checkout, run `lipi worktree disconnect <path>` with the saved
path from `list`. This also works after that directory disappears. To handle
a move, disconnect the old path and connect the new one. Disconnecting only
changes membership. A single remaining member still uses shared allocation.
After the last removal the checkouts are independent again, and each uses
the saved group maximum as a lower bound when choosing its next ID.

Allocation stops with code 2 if a member is unavailable, a scan is incomplete,
the registry is damaged, or the lock times out. For an unavailable member,
restore access or explicitly disconnect its saved path. If `new` creates
a document and fails to refresh its index, use the reported ID and path
and run `lipi index` to repair the index.
