# Contributing to RepoDesk

Thank you for helping improve RepoDesk. Contributions in English or Arabic are
welcome; the interface itself ships in both.

## Development setup

Requirements: Windows, Python 3.10 or newer, and Git.

```powershell
git clone https://github.com/ahmdze/RepoDesk.git
cd RepoDesk
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python app.py
```

## Run the tests

```powershell
python -m unittest discover -s tests
```

Every change should keep the suite green and add a test for new behaviour.

## House rules

- **Safety first.** RepoDesk never runs `git push --force`, `git reset --hard`
  or `git clean`, and never deletes user work. A change that weakens that
  promise will not be merged.
- **Clean, small functions.** Each function does one thing and carries a short
  Arabic comment of one or two lines explaining it. Interfaces stay separated,
  and no hand-written file grows past 1,000 lines.
- **Both languages, always.** User-facing text lives in
  `repodesk/locales/en.json` and `repodesk/locales/ar.json` with identical keys
  and placeholders. Arabic is formal (فصحى), with no dialect. A test enforces
  the parity, so add every new key to both files.
- **Document features.** A feature added, changed or removed is documented in
  `README.md` and `README.ar.md` in the same pull request, with a line in
  `CHANGELOG.md` under *Unreleased*.
- **No secrets, ever.** Never commit tokens, passwords or personal paths. The
  secret scan is part of the product; keep the repository worthy of it.

## Pull requests

1. Fork the repository and branch from `main`.
2. Keep one topic per pull request and describe the user-visible effect.
3. Fill in the pull request template, including the test result.
4. Expect a review focused on safety, both languages, and test coverage.

## Reporting bugs and ideas

Use the issue templates: *Bug report* for something broken, *Feature request*
for something missing. For a security problem, follow [SECURITY.md](SECURITY.md)
instead of opening a public issue.

By contributing, you agree that your contribution is licensed under the
[MIT License](LICENSE) and that you will follow the
[Code of Conduct](CODE_OF_CONDUCT.md).
