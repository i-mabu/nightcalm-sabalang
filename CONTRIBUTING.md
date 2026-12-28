# Contributing Guide

[English](CONTRIBUTING.md) | [日本語](CONTRIBUTING.ja.md)

## Issues and pull requests

- Create one issue per small topic. Split large work into small topics,
  open an issue for each, and link the child issues from the parent issue,
  which keeps only the overall picture.
- As work progresses, add memo comments to the issue at each milestone:
  progress, decisions and their reasons, verification results, and
  remaining work. Before closing an issue, comment the outcome (commits,
  tests/CI, anything unverified) so the issue alone tells the story.
- Use the issue templates (bug report / feature request / task).
  Labels: type `bug` / `enhancement` / `task` / `documentation`,
  priority `priority: high` / `priority: low`,
  state `blocked` / `needs decision`.
- Keep pull requests small and scoped to one issue; link it with
  `Closes #<number>`. Write verification results in the pull request
  and merge only with CI green.
- Commit messages are in English
  [Conventional Commits](https://www.conventionalcommits.org/) format
  and commits are GPG-signed.
- Never write secrets or personal information in issues or pull
  requests; mask them first.

## Updating dependencies and the SabaLang version

- The SabaLang version lives in `sabalang-version.txt`; the actual
  code is pinned by commit in `requirements.lock.txt`, and
  transitive dependencies are pinned there too. Do not hard-code
  another pin in CI or the READMEs; `scripts/check_dependencies.py`
  fails CI on drift.
- To bump SabaLang, first pass the prototype tests (all
  `saba check` files and `saba test .`) against the new version,
  then raise `sabalang-version.txt`, the lock commit pin, and the
  README version mentions in the same change. Never raise the pin
  to a version whose tests fail; fix SabaLang or adapt the
  prototype first.
- Dependency updates are proposed by Dependabot pull requests
  (minor/patch grouped, major separate). Merge only when CI
  (tests, lock consistency, dependency audit) is green.
- Audit ignores are allowed one at a time, only when no fix exists
  (or a dependency cap makes the fix unusable), with the reason
  and check date (currently Pillow 13.0.0 CVE-2026-137940,
  checked 2026-12-27: the fixed 13.1.0 is not yet released on
  PyPI, and this codebase does not use ImageMath. Once 13.1.0 is
  published, bump the lock and remove the ignore. PyNaCl 1.5.0
  PYSEC-2026-1448 / PYSEC-2026-3002 are also ignored because
  their fix 1.6.2 conflicts with discord.py[voice]'s
  PyNaCl<1.6 cap; rechecked 2026-12-28, it also conflicts
  with the SabaLang pin and cannot resolve, so Dependabot
  ignores pynacl >=1.6 as well).
- To roll back, revert the bump commit so the version file, lock,
  and READMEs return together.
