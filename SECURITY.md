# Security Policy

## Supported versions

Only the latest release of RepoDesk receives security fixes.

## Reporting a vulnerability

Please do **not** open a public issue for a security problem.

Report it privately through GitHub: open the repository's **Security** tab and
choose **Report a vulnerability**. Include what you found, the steps to
reproduce it, and the effect you observed. You will get a reply as soon as the
maintainer can manage, and credit in the changelog if you would like it.

## Scope notes

RepoDesk works on your own machine, with your own Git and GitHub sign-in. It
never stores your GitHub password or token, never force-pushes, never resets
or cleans a working tree, and scans outgoing changes for secrets before
publishing. Reports that show a way around any of those promises are treated
as high priority.
