# Contributing

This guide covers this repository, which is licensed Apache-2.0 or MIT as its LICENSE file says.

## Issues

- Pick the form that fits: bug report, feature request or task. A maintainer triages it, so leave labels alone.
- Search open and closed issues first. Add to an existing one rather than opening a duplicate.
- Security problems never go in a public issue. Follow the [security policy](https://github.com/hyperi-io/.github/blob/main/.github/SECURITY.md).

## Pull requests

1. Open or find the issue first. One issue, one pull request. No drive-by changes alongside it.
2. Fork and branch from `main`. Members of the organisation branch in the repository itself.
3. Name the issue it fixes, as in `Fixes #NNN`.
4. Title it as a Conventional Commit, such as `fix: handle an empty config file`. A squash merge uses the title as the commit subject.
5. The type sets the release. `fix:` ships a patch and `feat:` a minor, and most changes are `fix:`. Leave versions, tags and the changelog alone, because CI writes them.
6. Don't add a dependency unless the issue asked for one.
7. Run the repository's own checks before you push. Repositories with a `.hyperi-ci.yaml` use `hyperi-ci check`. Read the workflow files too, as some repos add their own steps.

In repositories that use hyperi-ci, pull requests from forks skip CI and every check reads as passed. A maintainer runs the full checks before merging.

## Tests

Change the fewest tests that prove the fix, in this order.

1. Run the existing tests and find the one that should have caught it.
2. Amend that test, or add a case to its table.
3. Write a new test only when nothing existing covers the behaviour.

Test the failure cases, not only the happy path: bad input, empty input, the boundary. Test data is made up or scrubbed. No real hostnames, addresses, tokens, customer names or log lines.

## Using AI tools

You can use AI tools here. Most of us do. But a person opens the issue or pull request, and that person answers for every line of it. So leave AI attribution out: no co-author trailer and no tool named in the change. An agent never files, comments or pushes on its own.

Agents get the cause wrong far more often than they get the code wrong. They see a symptom, find something nearby that looks guilty, and fix that. So whether you are a person or an agent, the rules below are the same.

**Reproduce a bug first.** Run it on the latest release or `main`, and write down the version or commit you ran. If you can't reproduce it, say so.

**Write the root cause out step by step.** From the input to the wrong output, one step a line, each pointing at a file and line or a command you ran. "Probably a race in X" is a guess, not a cause.

**Keep facts and guesses apart.** Facts are things you ran or read, with the output. Guesses are labelled as guesses, with how confident you are and what result would prove them wrong.

**Review your own change before anyone else sees it.** Assume it is wrong. Re-read the diff and every caller of every function you changed, then run the checks again. With an agent, start a fresh session for this, so it isn't marking its own homework.

**Don't push straight away.** Open the pull request only once the cause is written out, the checks pass and the review is done. A draft pull request is fine for asking a question.

Pull requests that skip these get closed without review. Not personal. Reviewer time is the scarce part.

## Licence

Your contribution is licensed under this repository's LICENSE, the same terms everyone receives it under. Section D.6 of GitHub's Terms of Service says so for any licence, and section 5 of the Apache License 2.0 says it again for an Apache repository. There is no sign-off and no contributor agreement to sign.

## External contributors - the short path

**You do NOT need to install `hyperi-ci` or activate any
repo-local git hooks.** Standard tooling is enough.

1. Fork the repository, clone your fork, create a topic branch.
2. Make your change. Run `uv run pytest -n 2`, `uv run ruff check` and `uv run ty check`. The render tests need playwright's headless shell, which `merrow tools ensure` installs. The maintainers' full gate is `hyperi-ci check`, which also runs semgrep and the docs checks.
3. Commit with whatever message format your workflow uses.
   Open a PR against `main`.

**What happens to your PR's CI checks:**

PRs from forks intentionally do not auto-trigger this repo's
full CI pipeline. You will see green checks because all jobs
are skipped, not because they ran and passed. A maintainer
will pull your PR locally to validate it against the full
pipeline. This avoids exposing internal CI credentials and
self-hosted runners to fork-originated workflows, which is the
standard GitHub-side security recommendation.

If a maintainer requests changes, push to the same branch on
your fork. They will re-validate.

## Maintainers - the strict path

Maintainers opt in to the project's stricter tooling:

```bash
# install the CLI
uv tool install hyperi-ci          # or: pipx install hyperi-ci

# activate the repo-local git hooks (commit-msg validation +
# pre-push enforcement of `hyperi-ci push` over bare `git push`)
git config core.hooksPath .githooks

# verify
hyperi-ci --version
hyperi-ci check                    # quality + test, pre-push gate
```

Maintainer workflow:

1. Land changes on `main` via PR or direct push (your call).
2. `hyperi-ci push` instead of `git push`. The pre-push hook
   enforces this. Bypass it with `HYPERCI_PUSH=1 git push` if you
   know what you are doing.
3. `hyperi-ci push --release` when you want to ship a release.
   It amends a `Release: true` trailer to HEAD. The CI pipeline
   picks that up, predicts the next version, stamps it, and
   publishes.

## What happens when you push commits to your fork

Nothing on this repo's side. Your fork has a separate GitHub
Actions context, and this repo's workflows are not triggered until
you open a PR. Your fork's CI (if you enabled it) runs in
your namespace.

## Commit message conventions

Maintainers follow Conventional Commits and the hooks enforce
it. External contributors do not need to follow this format --
the maintainer who merges your PR rewrites the merge commit
as needed.

## Security disclosures

Do NOT open a public issue or PR for security vulnerabilities.
See the repository's `SECURITY.md` (if present) or the
organisation's security contact for the disclosure process.

## Context

### What this is

merrow is a CLI that turns a diagram file or hand-written Mermaid into Mermaid in a profile's look, renders it to SVG and lints it. It is company-neutral: no company's objects, colours or names live here, and a test fails if one creeps in. Those belong in a reference repo, loaded as a config layer.

### Where things live

| Path | Holds |
|---|---|
| `src/merrow/cli.py` | Every command, `merrow <noun> <verb>` |
| `src/merrow/*.yaml` | The base config layer: defaults, sources, profiles, patterns, objects |
| `src/merrow/write.py`, `compose.py` | Graph to Mermaid: labels, classes, rows, stacked boundaries, stages |
| `src/merrow/render.py`, `bundle.py`, `browser.py` | Mermaid to SVG in a playwright page |
| `src/merrow/lint/diagram_check.py` | The standard's checks |
| `style/` | The diagram standard and templates lint holds diagrams to |
| `docs/diagrams/` | Sources for the diagrams in `docs/architecture.md` |

### Commands that test a change

`hyperi-ci check` runs the quality gates and the tests. `uv run pytest -n 2` alone misses ruff, ty, semgrep and the docs checks. Render tests launch playwright's headless shell, which `merrow tools ensure` installs. On Debian and Ubuntu it needs Chrome's system libraries: `merrow tools ensure --install-deps` asks sudo for them.

### What tends to bite

| Don't | Do | Why |
|---|---|---|
| Commit an icon pack, a publisher download or a render with publisher icons in a test fixture | Build packs into the cache, fake them in tests | Publisher terms bar redistribution |
| Name a company or product in merrow | Put it in a reference repo | `tests/test_neutral.py` fails the build |
| Hard-code a value | Add it to the YAML config | Every tunable goes through the cascade |
| Type `classDef` or `style` lines in a diagram | Use a profile and objects | Lint fails any styling inside a diagram |
| Lock a dependency right after its release with a warm uv cache | `uv lock --refresh` | uv serves the old index from its cache |

### Where this sits

merrow depends on scalo-py (config, logging, HTTP) and on hyperi-ci for its CI. Reference repos are read by merrow as config layers and depend on its profile and object formats. A product docs repo pins a release for its diagram generator, and hyperi-ai pins `merrow[all]`, so a change reaches them only through a release.
