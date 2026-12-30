Project Notebook (RepoDesk) 1.3.0 | Operating Guide

First run on Windows
  1) Unzip RepoDesk into its own folder (preferably outside your projects folder).
  2) Make sure Python 3.10 to 3.15 and Git for Windows are installed. A recent Git is preferred (2.38 or newer, so it can check for conflicts before merging).
  3) Double-click Start.bat. The first run needs an internet connection to download the interface library into a .venv environment inside the program folder.
  4) Choose your projects folder, such as D:\Programming, or choose a single project folder. Scanning starts automatically, and the folder is saved and scanned on every later launch.
  5) The interface language is English by default, with a language switcher to Arabic in the top bar. The Help button opens the guide in the current interface language.

Scanning and updating
  • "Automatic" recognizes a Git folder or a project with a known marker file. If it does not recognize it, switch to "The folder itself". "Folders inside it" shows the folder's direct children. The program does not follow shortcuts or junctions.
  • Projects appear one by one. Local scanning first (up to 6 at a time), then connecting to GitHub (up to 4 at a time). You can stop the rest and keep the results already shown. If a Git request is running, stopping waits for it to return or time out.
  • Search by project name or filter by link and status. Click any column title to sort. Filters do not clear your selection marks; the update confirmation lists the names even for selected projects hidden by filters.
  • After an update, publish or undo, the program re-reads only that project's row. "Rescan" scans the whole set.
  • If Git does not trust a folder owner on Windows, "Details" shows the reason. "Trust this folder only" adds the path to safe.directory in your account after your confirmation. Use it only if you know the folder and trust its files and Git settings.
  • "Details" shows change authors, local time and description in a table, together with tables of files, local edits and conflicts. It shows the latest 120 commits for preview.
  • Tick the projects you want and press "Update selected". The program verifies the latest state before updating. If it changed since the last scan, it shows a warning so you can review it again.
  • If you have a local commit and a new remote commit, the program merges them only if Git predicts a clean merge. Conflicts, overlapping changes, or ignored files that would be overwritten all stop it. It never uses git clean, reset --hard, or force push.
  • "Undo last update" is inside "Details". It rolls back the local branch only, provided the branch has not changed and no commit or new edits have landed on it. It does not undo anything published to GitHub.
  • "Run project" looks for Start.bat in the project root. Review its path before approving and make sure you know what it does. The program never runs it on its own.

GitHub account and cloning repositories
  • Checking existing repositories normally uses the sign-in already stored in Git or SSH. Supported links are direct HTTPS or SSH on github.com.
  • If you want your account, cloning, or creating a repository, install GitHub CLI from https://cli.github.com/ . From "GitHub account", open the official sign-in and complete the device code in the browser. Never enter your password or the code inside the program or in a chat.
  • The "GitHub account" dialog fetches the username and name from the current session, and explains the reason if the account is not confirmed. After signing in, press "Refresh details".
  • From the same account dialog you can enable the GitHub CLI account credential for HTTPS links inside the program. If account or organization permissions are not enough, GitHub refuses the request.
  • "My GitHub projects" shows your personal account repositories not linked to folders inside the chosen projects folder. If a copy of the repository exists elsewhere on the device, the program does not know about it. Choose a repository and a new folder, then confirm the clone.

Publishing
  • In "Review publish": if GitHub is ahead, the program offers to update the branch first. It does not publish if the branches conflict. It shows the publish destination, your own branch name, the file list and the commits. It publishes only if you confirm your approval and press "Publish to GitHub".
  • A description is required if you want to save your new changes in a commit. Already staged files must be committed or unstaged using Git before rescanning.
  • If Git asks for the commit author name and email, set them on the project with your usual account. The program does not change identity settings.
  • In "Publish a new project": choose private or public; private is the default. Choose the name, the account or organization (if you have creation permission), the description, the homepage, Issues, Wiki, and the first branch name if the folder is new. Git initialization precedes the preview for a plain folder; nothing is created on GitHub except after your final approval.
  • Publishing includes modified, non-ignored Git files (except known caches) and commits not yet on the remote branch. Review the list before approving. If you do not want a new file, keep it out of the publish before the preview (for example by adding it to .gitignore if it is not tracked in Git).
  • Before a first publish, if there is no .gitignore, you can see a cache suggestion and approve creating it locally. The program excludes known Python caches even without an ignore file. If a cache is recorded in the history that will be published, scanning stops until you review it in Git.
  • If a possible textual match turns out to be an example, not credentials, you can review the file name and line number and allow it for this version only. The value stays hidden, and known keys, tokens and databases stay blocked.
  • The secret scan runs on this computer. It stops on database files, keys and known token patterns even if the files were deleted from the latest commit and remain in the history that will be published. Images, fonts and Windows-encoded text files are not blocked for their format alone. The program also searches for known tokens inside binary data without opening the files.
  • Large files, archives and formats whose inner content cannot be scanned (including Git LFS files) appear in a separate warnings list. Review them and approve them if you know what they contain. GitHub warns above 50 MiB, and the program blocks plain Git above 100 MiB per file, matching the GitHub limit. Source: https://docs.github.com/en/repositories/working-with-files/managing-large-files/about-large-files-on-github
  • The scan is not a guarantee that it found every secret. If a live token was ever copied to GitHub, revoking the token at its source is required; deleting the file is not enough.
  • If a publish or repository creation is not confirmed because of the network or an error, review the account and repository before retrying. The commit may be saved locally, or the repository created with the publish incomplete. If GitHub has something new, there is no force push.

Version limits
  • During an update, publish or undo, do not edit the same project from VS Code or another Git window until the operation finishes.
  • This version is tested on its author's Windows machine. Git operations were checked against local test repositories, and the real interface was reviewed on Linux. Still, try it first on a trial copy of a project, especially before publishing and undoing.
  • Folder settings and the operations log are stored locally in %LOCALAPPDATA%\RepoDesk. The program itself stores no token and no password; GitHub CLI handles account authentication.
