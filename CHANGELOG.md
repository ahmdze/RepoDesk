# Changelog

All notable changes to RepoDesk are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/).

## [Unreleased]

## [1.3.0] - 2026-12-30

### Added

- English interface, now the default, with an instant English/Arabic switcher
  that flips LTR/RTL and remembers the choice. All interface text lives in
  `repodesk/locales/en.json` and `repodesk/locales/ar.json`.
- English user guide (`README_EN.txt`); the Help button opens the guide in the
  interface language.
- Creative `README.md` with a full Arabic counterpart (`README.ar.md`),
  MIT license, and repository badges.

### Changed

- Arabic interface and guide rewritten in formal Arabic (فصحى) throughout.
- `gui.py` split into `widgets.py` (shared interface elements) and
  `publish_ui.py` (account and publishing flows), with no behaviour change.

## [1.2.0] - 2026-12-28

### Added

- First public version: scan a folder of local Git projects, see each
  project's state at a glance, update the selected projects safely, and
  publish to GitHub with review and a secret scan — never force, reset or
  clean. Arabic RTL interface with a detailed Arabic guide.

[Unreleased]: https://github.com/ahmdze/RepoDesk/compare/v1.3.0...HEAD
[1.3.0]: https://github.com/ahmdze/RepoDesk/releases/tag/v1.3.0
