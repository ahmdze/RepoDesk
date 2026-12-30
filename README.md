<div align="center">

![RepoDesk — your Git projects, one safe desk](docs/assets/banner.png)

</div>

<div align="center">

# RepoDesk

**دفتر المشاريع — every project on your disk, one calm desk.**

Scan a folder full of Git projects, see what changed, update safely, and
publish to GitHub — without a single `force`, `reset --hard`, or `clean`.

[![Release](https://img.shields.io/github/v/release/ahmdze/RepoDesk)](https://github.com/ahmdze/RepoDesk/releases/latest)
[![Downloads](https://img.shields.io/github/downloads/ahmdze/RepoDesk/total)](https://github.com/ahmdze/RepoDesk/releases)
[![License: MIT](https://img.shields.io/github/license/ahmdze/RepoDesk)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](#quick-start)
[![Windows](https://img.shields.io/badge/Windows-desktop-0078D6?logo=windows&logoColor=white)](#quick-start)
[![English / العربية](https://img.shields.io/badge/English%20%2F%20%D8%A7%D9%84%D8%B9%D8%B1%D8%A8%D9%8A%D8%A9-JSON%20locales-0E7C66)](#faq)

[العربية](README.ar.md) · [Detailed Arabic guide](README_AR.txt) · [License](LICENSE)

[Why RepoDesk](#why-repodesk) · [Features](#features) ·
[Quick start](#quick-start) · [Safety rules](#safety-rules) ·
[GitHub account](#github-account) · [Honest limits](#honest-limits) ·
[FAQ](#faq) · [For developers](#for-developers)

</div>

![RepoDesk main window in English, with sample projects](docs/assets/screenshot-en.png)

<details>
<summary><b>Table of contents</b></summary>

- [Why RepoDesk](#why-repodesk)
- [Features](#features)
- [Quick start](#quick-start)
- [How a scan works](#how-a-scan-works)
- [Updating projects](#updating-projects)
- [Publishing to GitHub](#publishing-to-github)
- [Safety rules](#safety-rules)
- [GitHub account](#github-account)
- [Honest limits](#honest-limits)
- [FAQ](#faq)
- [For developers](#for-developers)
- [About](#about)
- [Contributing](#contributing)
- [License](#license)

</details>

## Why RepoDesk

When you keep dozens of projects in one folder, the daily questions are
always the same: *Which ones changed? Which are behind GitHub? Which have
local commits I never pushed? Did I leave a secret in something I'm about
to publish?*

RepoDesk answers all of them from one window — English by default, with a
language switcher to Arabic — and with a simple promise: **it shows you everything first, and it never does anything
destructive.** No force push. No `reset --hard`. No `git clean`. If a merge
is not provably clean, RepoDesk stops and tells you why instead of guessing.

## Features

| | |
|---|---|
| **Folder scan** | Point it at your projects folder (or one project). It detects Git repositories and known project files, never follows shortcuts or junctions, and remembers the folder for next time. |
| **Live status table** | Search by name, filter by link and state, sort by any column. Your selection survives filtering — and the confirmation dialog names every selected project, even the hidden ones. |
| **Project details** | Commit authors, local times and messages, changed files, local edits and conflicts, plus the latest 120 commits for preview. |
| **Safe batch update** | Tick the projects, press update. RepoDesk re-checks the latest state first, merges only when Git predicts a clean merge, and stops on conflicts or files that would be overwritten. |
| **Undo last update** | Roll back the local branch after an update — only if the branch hasn't moved and nothing new was committed or edited since. |
| **Publish review** | Before anything reaches GitHub you see the destination, the branch, the file list and the commits. Nothing is pushed until you tick approval and press the button. |
| **New project publishing** | Publish a local folder as a new repository: private by default, with name, owner or organization, description, homepage, Issues, Wiki and first-branch name. Nothing is created on GitHub before your final approval. |
| **Secret scan** | A local scan blocks database files, keys and known token patterns — even ones deleted from the latest commit but still present in the history being pushed. |
| **Clone what's missing** | "My projects on GitHub" lists your personal repositories that aren't linked to a folder yet, and clones the one you choose into a new folder. |
| **Run a project** | Finds `Start.bat` in a project root and shows you its path for review before running. It never runs anything on its own. |
| **Two languages** | English by default, with a language switcher to Arabic that flips the whole interface to its proper direction. |

## Quick start

**[Download the latest release](https://github.com/ahmdze/RepoDesk/releases/latest)**
(`RepoDesk-1.3.0.zip`), unzip it, and double-click `Start.bat`.

Requirements:

- Windows
- Python 3.10 – 3.15
- Git for Windows (2.38 or newer recommended, so RepoDesk can predict merge
  conflicts before merging)
- Internet on first run only, to install the UI library
  (`PySide6-Essentials`) into a `.venv` inside the program folder
- Optional: [GitHub CLI](https://cli.github.com/) for account sign-in,
  cloning and creating repositories

Then:

1. Unzip RepoDesk into its own folder, preferably outside your projects
   folder.
2. Double-click `Start.bat`. The first run prepares the `.venv`
   automatically.
3. Choose your projects folder (for example `D:\Programming`) or a single
   project folder. The scan starts on its own, and the folder is remembered
   on every later launch.

## How a scan works

- **Auto** mode recognizes a Git folder or a project with a known marker
  file. If it doesn't recognize your folder, switch to **the folder itself**,
  or **folders inside it** to list its direct children.
- Projects appear one by one: local checks first (up to 6 at a time), then
  GitHub checks (up to 4 at a time). You can stop the rest and keep the
  results already shown; a Git request already in flight finishes or times
  out first.
- After an update, publish or undo, only that project's row is re-read.
  **Rescan** checks the whole set again.
- If Git distrusts a folder's owner on Windows, **Details** shows the
  reason. "Trust this folder only" adds the path to `safe.directory` under
  your account, after your confirmation — use it only for folders you know
  and trust.

## Updating projects

Tick the projects you want and press **Update selected**. RepoDesk verifies
the latest state before touching anything; if a project changed since the
last scan, it warns you so you can look again.

If you have a local commit and a new remote commit, RepoDesk merges only
when Git predicts a clean merge. Conflicts, overlapping changes, or ignored
files that would be overwritten stop the update. It never runs `git clean`,
`reset --hard`, or a force push.

**Undo last update** lives in **Details**. It rolls back the local branch
only, and only if the branch is unchanged and no new commits or edits landed
since. It does not undo anything already pushed to GitHub.

## Publishing to GitHub

**Review publish** shows the destination, your branch name, the file list
and the commits. If GitHub is ahead, it offers to update your branch first;
diverged branches are never pushed. Nothing leaves your machine until you
tick the approval box and press **Push to GitHub**.

- A commit message is required when publishing new local changes. Already
  staged files must be committed or unstaged in Git before rescanning.
- If Git asks for a commit name and email, set them on the project with your
  usual account. RepoDesk never changes your identity settings.
- Publishing includes modified, non-ignored files (except known caches) and
  commits not yet on the remote branch. Review the list; keep a new file
  out by excluding it before the preview, for example via `.gitignore`.
- If there is no `.gitignore` before a first publish, RepoDesk can propose
  one for caches and create it locally with your approval. Known Python
  caches are excluded even without an ignore file; a cache already recorded
  in the history being pushed stops the scan for your review.
- Large files, archives and formats whose contents can't be scanned
  (including Git LFS files) appear in a separate warnings list for your
  approval. GitHub warns above 50 MiB; RepoDesk blocks plain Git files
  above 100 MiB, matching
  [GitHub's limit](https://docs.github.com/en/repositories/working-with-files/managing-large-files/about-large-files-on-github).
- If a publish or repository creation can't be confirmed because of a
  network error, check your account and repository before retrying: the
  commit may be saved locally, or the repository created with the push
  incomplete. If GitHub has something new, there is no force push. Ever.

## Safety rules

- **Secret scan runs on your machine.** It stops on database files, keys
  and known token patterns — including ones deleted from the latest commit
  but still in the history being pushed — and looks for known tokens inside
  binary data too. Images, fonts and Windows-encoded text files are not
  blocked for their format alone.
- A possible textual match that is really an example can be reviewed by
  file name and line number and allowed for that publish only; the value
  stays hidden, and known keys, tokens and databases stay blocked.
- The scan is not a guarantee that every secret was found. If a live token
  was ever pushed to GitHub, revoke it at the source — deleting the file is
  not enough.
- RepoDesk stores no token and no password. Settings and the operations log
  live locally in `%LOCALAPPDATA%\RepoDesk`; GitHub CLI handles account
  authentication.

## GitHub account

Checking existing repositories normally uses the sign-in already stored in
Git or SSH. Supported remotes are direct HTTPS or SSH URLs on github.com.

For your account, cloning and creating repositories, install
[GitHub CLI](https://cli.github.com/), then open the official sign-in from
**GitHub account** inside RepoDesk and complete the device code in your
browser. Never type your password or the code into the program or a chat.

The account window shows your username and name from the current session,
and explains the reason if the account can't be confirmed. From the same
window you can enable GitHub CLI credentials for HTTPS remotes inside
RepoDesk; if your account or organization permissions aren't enough, GitHub
refuses the request.

## Honest limits

- While an update, publish or undo is running, don't edit the same project
  from VS Code or another Git window until it finishes.
- Version 1.2 is tested on the author's Windows machine. Git operations were
  also exercised against local test repositories, and the real interface was
  reviewed on Linux. Still, try it first on a copy of a project, especially
  before publishing and undoing.
- "My projects on GitHub" only knows about the folder you chose. A clone
  living elsewhere on the disk is invisible to it.

## FAQ

**Does RepoDesk store my GitHub password or token?**
No. It stores neither. Git uses your existing sign-in or SSH, and GitHub CLI
handles account authentication.

**Can it force-push or hard-reset my project?**
No. Those operations don't exist in RepoDesk. When a merge isn't provably
clean, it stops and explains.

**What happens if a secret is found in an old commit?**
The publish stops, even if the file was deleted later, because the history
being pushed still contains it. Remove it from history and revoke the
secret at its source.

**What language is the interface?**
English by default, with a language switcher to Arabic that changes the
whole interface. The detailed operating guide is in Arabic.

## For developers

```
app.py              entry point
Start.bat           Windows launcher (prepares .venv on first run)
repodesk/
  core.py           scanning and Git operations
  publish.py        publish and new-repository workflows
  safety.py         secret and large-file scanning
  scanning.py       folder discovery
  gui.py            main window
  widgets.py        shared interface elements
  publish_ui.py     account and publishing flows
  i18n.py           interface languages (JSON)
  locales/          en.json · ar.json
  style.py          interface styling
tests/              workflow, UI and v1.2 test suites
```

Run the tests from the repository root:

```powershell
.venv\Scripts\python.exe -m unittest discover -s tests
```

## Contributing

Bug reports, ideas and pull requests are welcome in English or Arabic. Start
with [CONTRIBUTING.md](CONTRIBUTING.md) and the
[Code of Conduct](CODE_OF_CONDUCT.md); security problems go through
[SECURITY.md](SECURITY.md), and every notable change is recorded in
[CHANGELOG.md](CHANGELOG.md).

## About

RepoDesk is built by **Ahmed Zeyad** with Muse, as part of the ADMH family
of tools — born from keeping dozens of projects in one folder and wanting
one honest desk to watch over them.

## License

RepoDesk is released under the [MIT License](LICENSE).
