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

- For wording changes in documentation or contributor instructions, run `lipi check` and
  `lipi audit`. If a test checks an edited example, run that test too.
- For wording changes in managed templates, also run `lipi init` and verify that a
  subsequent `lipi init --dry-run` proposes no changes.
- During development, test the changed behavior and the commands that use it. Check
  changed messages in English and Russian. Run `lipi index` when workflow headers change.
- When a change promises to preserve existing command output, compare text and JSON with
  the latest release tag on the same committed example with the new feature unused.
  A regression test that checks that case against output captured from the tag is sufficient.
- Create temporary test projects outside the clone. After the check, remove the files
  you created for the experiment and use `git worktree remove` for any worktree you created.
- For localization changes, run
  `python3 -m unittest tests.test_interface_language tests.test_init.LocalizedTemplatesTest`.
  Those tests exercise both languages. Check the affected messages in both languages too.
- Before tagging, run `lipi check`, `lipi audit` and `python3 -m unittest tests.test_release`.
  Run the full local suite (`python3 -m unittest discover -s tests`) only on explicit
  request or to replace a required CI job lost to an infrastructure failure.
  Use English by default. The release workflow also runs the full suite in
  Russian if `src/lipi/i18n.py` changed since the last release or no previous
  release tag is available. Count a successful CI run.
  Use isolated profiles so tests leave the user's language setting intact.
  Results still count after changes limited to the release date, work item statuses
  or results, or the generated workflow index.
- Quick checks run only on pushes to `master` and pull requests. They cover
  Git diffs and messages in both languages. Pushing `vX.Y.Z` starts the
  [release matrix](.agents/README.md#release). Moving `v1` does not trigger CI.
  Start CI manually only on explicit request.
  Ubuntu 24.04 runs the full English suite once on current Python. Only that
  run sets `LIPI_TEST_TIMING=1` for the six CLI budgets. The Python 3.9
  installation check and targeted macOS tests are also required. Add a focused
  test to the corresponding job when changing platform- or version-specific code.
  Windows runs quick portability checks on a best-effort basis and never blocks release.
- If infrastructure prevents a required job from running, repeat only that job on
  the same tag, OS and Python series. Record the failure and replacement result.
  A failing test requires investigation. Wait for all required checks before
  publishing or moving the major tag.

Occasionally look back at how a task went. If a step wasted time or a check missed a
problem, tell the user what happened and discuss one concrete improvement before adopting it.
