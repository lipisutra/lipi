# Where to start

| Task | Start here |
| --- | --- |
| Set up lipi in a project | [Setup guide](SETUP.md) |
| Use commands or change project settings | [Commands](docs/en/commands.md) and [settings](docs/en/settings.md) |
| Understand the rules and their rationale | [Rules](docs/en/rules.md) |
| Change lipi itself | Development instructions in [English](.agents/README.md) or [русский](.agents/ru/README.md) |
| Propose a field, relationship, or attribute that authors enter by hand | [Design questions for manual input](.agents/README.md#manual-input) |

Read the sections relevant to your task. Both [English](docs/en/README.md) and [Russian](docs/ru/README.md) documentation are available.
Follow the [managed lipi rules](.agents/lipi/README.md) when editing documentation and workflow files.

Set an ADR to `accepted` only when the user explicitly accepts the decision.
Their approval to start a plan moves it to `in progress`. Set it to `completed`
only when they explicitly accept the result.

## Verification and reflection <a id="verification-and-reflection"></a>

**During development**, run targeted tests for the changed behavior, affected
commands and edited examples. Check changed messages in English and Russian.

- For localization changes run
  `python3 -m unittest tests.test_interface_language tests.test_init.LocalizedTemplatesTest`.
- For managed template changes run `lipi init`, then verify that
  `lipi init --dry-run` proposes no changes.
- When preserving command output, compare text and JSON with the latest release
  on the same committed example with the new feature unused. A regression test
  against output captured from the tag is sufficient.
- Add platform-specific tests to the corresponding release checks. Use isolated
  language profiles and temporary projects outside the clone. Clean them up
  afterwards, using `git worktree remove` for worktrees.

**Before a commit**, run `lipi index` if workflow headers changed, then
`lipi audit`. It includes the ordinary `lipi check`. Run a separate check
when testing a specific mode such as `--staged`. Reuse targeted test results
after edits limited to the release date, work item statuses or results,
or generated workflow indexes.

**For a release**, follow the [release procedure](.agents/README.md#release).
Push the candidate before tagging. Verify the required checks on its exact
commit. Run the full suite locally only on explicit request or to replace a
required job lost to an infrastructure failure. Keep the same OS and Python
series for a replacement and record the reason and result. Manual CI runs
require an explicit request except for the single timing retry described
in the release procedure. Respect any tighter limits in the user's request.

Occasionally look back at how a task went. If a step wasted time or a check missed a
problem, tell the user what happened and discuss one concrete improvement before adopting it.
