from __future__ import annotations

import json
import os
import re
import shutil
import stat
import subprocess
import tempfile
import unicodedata
from contextvars import ContextVar
from concurrent.futures import CancelledError
from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit

from .i18n import set_language, t

class Problem(RuntimeError):
    pass

class CommandError(Problem):
    pass


class CommandTimeout(CommandError):
    pass


def project_error(error, network=False):
    detail = safe(str(error))
    lower = detail.lower()
    if isinstance(error, CommandTimeout):
        title = t('core.err_timeout_github') if network else t('core.err_git_slow')
        fix = t('core.fix_check_connection') if network else t('core.fix_close_git')
    elif 'dubious ownership' in lower or 'safe.directory' in lower:
        title, fix = t('core.err_ownership'), t('core.fix_ownership')
    elif isinstance(error, PermissionError) or any(x in lower for x in ('permission denied', 'access is denied', 'winerror 5')):
        title, fix = t('core.err_access_denied'), t('core.fix_access_denied')
    elif any(x in lower for x in ('not a git repository', 'invalid gitfile', 'not a git work tree', 'gitdir', 'must be run in a work tree')):
        title, fix = t('core.err_bad_git_link'), t('core.fix_bad_git_link')
    elif network:
        title, fix = t('core.err_github_check'), t('core.fix_github_check')
    else:
        title, fix = t('core.err_project_scan'), t('core.fix_project_scan')
    return title, safe(f'{title}. {fix}' + ('\n\n' + t('core.git_details', detail=detail) if detail else ''))

# Keep Git errors useful without leaking credentials embedded in Git output.
def safe(text: str) -> str:
    text = re.sub(r'(?i)(https?://)[^/\s@]+@', r'\1[hidden]@', text)
    text = re.sub(r'(?i)\b(?:gh[pousr]_[\w]+|github_pat_[\w]+|ghs_[\w]+|Bearer\s+[^\s]+)', '[hidden]', text)
    return ''.join(c for c in text if c in '\n\t' or (unicodedata.category(c) not in {'Cc', 'Cf', 'Cs'}))


def execute(argv, cwd=None, *, env=None, accepted=(0,), timeout=90, data=None):
    try:
        flags = subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
        p = subprocess.run(argv, cwd=cwd, env=env, input=data, stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, timeout=timeout, creationflags=flags)
    except FileNotFoundError as e:
        raise CommandError(t('core.not_found', name=argv[0])) from e
    except subprocess.TimeoutExpired as e:
        raise CommandTimeout(t('core.timed_out')) from e
    except OSError as e:
        raise CommandError(safe(str(e))) from e
    if p.returncode not in accepted:
        detail = safe((p.stderr or p.stdout).decode('utf-8', 'replace')).strip()
        raise CommandError(detail[:2400] or f'{argv[0]} exit {p.returncode}')
    return p


GH_CRED = ('-c', 'credential.https://github.com.helper=',
           '-c', 'credential.https://github.com.helper=!gh auth git-credential')


SCAN_CANCEL = ContextVar('scan_cancel', default=None)


class Git:
    def __init__(self, path: Path, use_gh=False):
        self.path = path
        self.use_gh = use_gh

    def call(self, *args, accepted=(0,), extra_env=None, timeout=90, data=None, quiet_index=False):
        cancel = SCAN_CANCEL.get()
        if cancel is not None:
            if cancel.is_set():
                raise CancelledError()
            timeout = min(timeout, 20)
        env = {k: v for k, v in os.environ.items() if k == 'GH_CONFIG_DIR' or not k.startswith(('GIT_', 'GH_', 'GITHUB_'))}
        env.update(GIT_TERMINAL_PROMPT='0', GIT_NO_REPLACE_OBJECTS='1', GCM_INTERACTIVE='never', LC_ALL='C.UTF-8')
        if quiet_index:
            env['GIT_OPTIONAL_LOCKS'] = '0'
        env.update(extra_env or {})
        return execute(['git', '-c', 'core.quotepath=false', '-c', 'protocol.ext.allow=never',
                        '-c', 'fetch.recurseSubmodules=false', '-c', 'submodule.recurse=false',
                        '-C', str(self.path), *(GH_CRED if self.use_gh else ()), *args], env=env, accepted=accepted, timeout=timeout, data=data)

    def text(self, *args, **kw):
        return self.call(*args, **kw).stdout.decode('utf-8', 'replace').rstrip('\r\n')

    def paths(self, *args, **kw):
        return [x.decode('utf-8', 'surrogateescape') for x in self.call(*args, **kw).stdout.split(b'\0') if x]

    def oid(self, ref='HEAD'):
        return self.text('rev-parse', '--verify', '--quiet', ref, accepted=(0, 1, 128))

    def branch(self):
        return self.text('symbolic-ref', '--quiet', '--short', 'HEAD', accepted=(0, 1, 128))


def github_slug(url: str) -> str | None:
    scp = re.fullmatch(r'git@github\.com:([\w.-]+/[\w.-]+)', url, re.ASCII | re.I)
    if scp:
        path = scp[1]
    else:
        try:
            u = urlsplit(url)
            if not ((u.scheme == 'https' and u.netloc.lower() == 'github.com') or
                    (u.scheme == 'ssh' and u.netloc.lower() == 'git@github.com')) or u.query or u.fragment:
                return None
            path = u.path.removeprefix('/').removesuffix('/')
        except ValueError:
            return None
    if path.lower().endswith('.git'):
        path = path[:-4]
    if re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9_.-]+', path) and path.split('/')[1] not in {'.', '..'}:
        return path
    return None


def is_link(path: Path) -> bool:
    try:
        info = path.lstat()
        return stat.S_ISLNK(info.st_mode) or bool(getattr(info, 'st_file_attributes', 0) & 0x400)
    except (FileNotFoundError, NotADirectoryError):
        return False


@dataclass
class Project:
    path: Path
    kind: str = 'plain'
    branch: str = ''
    remote: str = ''
    slug: str = ''
    target: str = ''
    head: str = ''
    tip: str = ''
    ahead: int = 0
    behind: int = 0
    local: list[str] = field(default_factory=list)
    conflicts: list[str] = field(default_factory=list)
    other: list[str] = field(default_factory=list)
    issue: str = ''
    merge_tree: str = ''
    common_dir: str = ''
    issue_title: str = ''
    ownership_blocked: bool = False
    issue_code: str = ''
    remote_state: str = ''

    @property
    def can_update(self):
        return self.kind == 'github' and self.behind > 0 and not self.issue and not self.conflicts and not self.remote_state


class Store:
    def __init__(self, path=None):
        self.path = path or Path(os.getenv('LOCALAPPDATA') or Path.home() / '.local' / 'state') / 'RepoDesk'
        self.path.mkdir(parents=True, exist_ok=True)
        self.file = self.path / 'settings.json'
        try:
            self.state = json.loads(self.file.read_text(encoding='utf-8'))
            if not isinstance(self.state, dict):
                self.state = {}
        except (ValueError, OSError):
            self.state = {}

    def save(self):
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=self.path, delete=False) as f:
            json.dump(self.state, f, ensure_ascii=False, indent=2)
        Path(f.name).replace(self.file)

    def log(self, action, path, outcome):
        entry = {'time': datetime.now().astimezone().isoformat(timespec='seconds'), 'action': action,
                 'project': path.name, 'result': outcome}
        with (self.path / 'activity.jsonl').open('a', encoding='utf-8') as f:
            f.write(json.dumps(entry, ensure_ascii=False) + '\n')

    def activity(self):
        journal = self.path / 'activity.jsonl'
        if not journal.exists():
            return []
        with journal.open('r', encoding='utf-8') as f:
            from collections import deque
            return [json.loads(line) for line in deque(f, maxlen=350)][::-1]


def path_key(path):
    return tuple(unicodedata.normalize('NFC', x).casefold().rstrip(' .') for x in path.split('/'))


def overlaps(one, two):
    result = set()
    # All prefixes of local paths (including the path itself), plus exact paths.
    keys = {path_key(p) for p in one}
    parents = {k[:i] for k in keys for i in range(1, len(k) + 1)}
    for p in two:
        key = path_key(p)
        if key in parents or any(key[:i] in keys for i in range(1, len(key) + 1)):
            result.add(p)
    return sorted(result)


def changed(g, a, b):
    return g.paths('diff', '--no-ext-diff', '--no-renames', '--name-only', '-z', a, b, '--')


def protection(g, before, after):
    delta = changed(g, before, after)
    # Include ignored directories via filesystem shape, and ignored/untracked files via Git.
    loose = g.paths('ls-files', '-z', '--others')
    work = g.paths('diff', '--no-ext-diff', '--no-renames', '--ignore-submodules=none', '--name-only', '-z', '--', quiet_index=True)
    work += g.paths('diff', '--cached', '--no-ext-diff', '--no-renames', '--ignore-submodules=none', '--name-only', '-z', before, '--', quiet_index=True)
    work += [x[2:] for x in g.paths('ls-files', '-v', '-z') if x.startswith('S ') or x[:1].islower()]
    problems = set(overlaps([*work, *loose], delta))
    tracked = set(g.paths('ls-files', '-z'))
    for name in delta:
        parts = PurePosixPath(name).parts
        for n in range(1, len(parts) + 1):
            piece = '/'.join(parts[:n])
            candidate = g.path.joinpath(*parts[:n])
            if is_link(candidate):
                problems.add(name)
                break
            if piece not in tracked and os.path.lexists(candidate):
                if n == len(parts) or not candidate.is_dir():
                    problems.add(name)
                    break
    return sorted(problems)


def ongoing(g):
    gd = Path(g.text('rev-parse', '--absolute-git-dir'))
    return any((gd / x).exists() for x in ('MERGE_HEAD', 'CHERRY_PICK_HEAD', 'REVERT_HEAD', 'rebase-apply',
                                             'rebase-merge', 'sequencer', 'BISECT_START'))


def commit_rows(g, *revisions):
    raw = g.call('log', '-z', '--format=%h%x00%an%x00%aI%x00%s', '-n', '120', *revisions).stdout
    if not raw:
        return []
    fields = raw.removesuffix(b'\0').decode('utf-8', 'replace').split('\0')
    if len(fields) % 4:
        raise Problem(t('core.commit_details_incomplete'))
    result = []
    for commit, author, timestamp, subject in zip(*[iter(fields)] * 4):
        try:
            timestamp = datetime.fromisoformat(timestamp).astimezone().strftime('%Y-%m-%d  %H:%M')
        except ValueError:
            pass
        result.append((commit, author, timestamp, subject))
    return result


class Manager:
    def __init__(self, store, parse_url=github_slug):
        self.store = store
        set_language(store.state.get('language'))
        self.parse_url = parse_url

    def git(self, path):
        return Git(path, use_gh=self.store.state.get('use_gh', False))

    def scan(self, root, *, mode='auto', events=None, cancel=None):
        from .scanning import scan_projects
        return scan_projects(self, root, mode=mode, events=events, cancel=cancel)

    def inspect_local(self, path):
        p = Project(path)
        if is_link(path) or not path.is_dir():
            p.kind, p.issue = 'bad', t('core.folder_missing_link')
            return p
        if not os.path.lexists(path / '.git'):
            return p
        try:
            g = self.git(path)
            top, common = g.text('rev-parse', '--path-format=absolute', '--show-toplevel', '--git-common-dir').splitlines()
            if Path(top).resolve() != path.resolve():
                raise Problem(t('core.not_project_root'))
            p.common_dir = os.path.normcase(str(Path(common).resolve()))
            p.kind = 'git'
            p.branch, p.head = g.branch(), g.oid()
            raw = self.local_status(g)
            p.local = [x[3:] for x in raw]
            p.conflicts = sorted({x[3:] for x in raw if x[:2] in {'DD', 'AU', 'UD', 'UA', 'DU', 'AA', 'UU'}})
            remotes = []
            for r in g.text('remote').splitlines():
                if r.startswith('-'):
                    continue
                urls = g.text('remote', 'get-url', '--all', r).splitlines()
                if len(urls) == 1 and (slug := self.parse_url(urls[0])):
                    remotes.append((r, slug))
            preferred = g.text('config', '--get', f'branch.{p.branch}.remote', accepted=(0, 1)) if p.branch else ''
            if remotes:
                p.kind = 'github'
                p.remote, p.slug = min(remotes, key=lambda x: (x[0] != preferred, x[0] != 'origin', x[0]))
            if ongoing(g) or p.conflicts:
                p.issue = t('core.git_operation_open')
                return p
            if p.kind != 'github':
                return p
            if not p.branch:
                p.issue = t('core.no_active_branch')
                return p
            scope = f'refs/repodesk/remotes/{p.remote}/'
            tracking = g.text('config', '--get', f'branch.{p.branch}.merge', accepted=(0, 1)) if preferred == p.remote else ''
            name = tracking.removeprefix('refs/heads/') if tracking.startswith('refs/heads/') else p.branch
            p.target = scope + name
            p.remote_state = 'pending'
        except (Problem, OSError, ValueError) as e:
            p.issue_title, p.issue = project_error(e)
            p.ownership_blocked = 'dubious ownership' in str(e).casefold()
            p.kind = 'bad'
        return p

    def inspect(self, path, fetch=False):
        return self.inspect_remote(self.inspect_local(path), fetch=fetch)

    def inspect_remote(self, local, fetch=True, timeout=45):
        if local.remote_state != 'pending':
            return local
        p = replace(local, remote_state='', conflicts=list(local.conflicts), other=[])
        g = self.git(p.path)
        scope = f'refs/repodesk/remotes/{p.remote}/'
        try:
            if fetch:
                # Fetch only into app-owned refs, without changing local branches or files.
                g.call('-c', 'gc.auto=0', '-c', 'maintenance.auto=false', 'fetch', '--prune',
                       '--no-tags', '--no-write-fetch-head', '--no-recurse-submodules', '--refmap=',
                       '--', p.remote, f'+refs/heads/*:{scope}*', timeout=timeout)
        except (Problem, OSError) as e:
            p.issue_title, p.issue = project_error(e, network=True)
            p.remote_state = 'unverified'
            return p
        try:
            p.tip = g.oid(p.target)
            compared = p.tip or p.head
            if not compared:
                p.issue, p.issue_code = t('core.no_remote_branch'), 'no_remote_branch'
                return p
            if not p.head:
                p.issue = t('core.no_first_commit')
                return p
            reference_time = int(g.text('show', '-s', '--format=%ct', compared))
            for line in g.text('for-each-ref', '--sort=-committerdate', '--format=%(committerdate:unix) %(refname)', scope).splitlines():
                ts, _, ref = line.partition(' ')
                if ref != p.target and int(ts) > reference_time:
                    if g.call('merge-base', '--is-ancestor', ref, compared, accepted=(0, 1)).returncode == 1:
                        p.other.append(ref.removeprefix(scope))
            if not p.tip:
                p.issue, p.issue_code = t('core.no_remote_branch'), 'no_remote_branch'
                p.ahead = int(g.text('rev-list', '--count', p.head))
                return p
            p.ahead, p.behind = map(int, g.text('rev-list', '--left-right', '--count', f'{p.head}...{p.tip}').split())
            if p.behind:
                target_tree = p.tip
                if p.ahead:
                    if not g.text('merge-base', p.head, p.tip, accepted=(0, 1)):
                        p.issue = t('core.unrelated_history')
                        return p
                    result = g.call('merge-tree', '--write-tree', '--name-only', '-z', p.head, p.tip, accepted=(0, 1, 128, 129))
                    if result.returncode in (128, 129):
                        p.issue = t('core.git_too_old')
                        return p
                    parts = result.stdout.split(b'\0')
                    if result.returncode == 1:
                        for el in parts[1:]:
                            if not el:
                                break
                            p.conflicts.append(el.decode('utf-8', 'replace'))
                        if not p.conflicts:
                            p.issue = t('core.merge_conflict_predicted')
                    else:
                        target_tree = p.merge_tree = parts[0].decode('ascii')
                p.conflicts.extend(protection(g, p.head, target_tree))
                if p.ahead and not p.conflicts and self.tracked_local(g):
                    p.issue = t('core.local_edits_before_merge')
        except (Problem, OSError, ValueError) as e:
            p.issue_title, p.issue = project_error(e)
            p.remote_state = 'unverified'
        p.conflicts = sorted(set(p.conflicts))
        return p

    @staticmethod
    def tracked_local(g):
        return g.call('status', '--porcelain=v1', '--ignore-submodules=none', '-z', '-uno', quiet_index=True).stdout

    @staticmethod
    def local_status(g):
        return g.paths('status', '--porcelain=v1', '--ignore-submodules=none', '-z', '--no-renames', '-uall', quiet_index=True)

    def trust_directory(self, path):
        path = Path(path)
        if not path.is_absolute() or is_link(path) or not path.is_dir() or path.resolve() != path:
            raise Problem(t('core.path_changed_link'))
        exact = path.as_posix()
        if any(c in exact for c in '*\r\n') or not self.inspect_local(path).ownership_blocked:
            raise Problem(t('core.ownership_error_gone'))
        git = Git(Path.home())
        values = git.paths('config', '--global', '--null', '--get-all', 'safe.directory', accepted=(0, 1))
        if exact not in values:
            git.call('config', '--global', '--add', 'safe.directory', exact)

    def news(self, p):
        if not p.behind or not p.tip or not p.head or p.remote_state or p.kind == 'bad':
            return [], []
        g = Git(p.path)
        commits = commit_rows(g, f'{p.head}..{p.tip}')
        base = g.text('merge-base', p.head, p.tip, accepted=(0, 1)) or p.head
        return commits, changed(g, base, p.tip)

    def update(self, path, expected=None):
        try:
            p, g = self.inspect(path, fetch=True), self.git(path)
            if expected and (p.head, p.tip, p.branch, p.remote, p.slug) != expected:
                raise Problem(t('core.changed_since_scan'))
            if not p.can_update:
                raise Problem(p.issue or (t('core.conflicting_files', files=', '.join(p.conflicts)) if p.conflicts else t('core.no_update_available')))
            # Reject a case/path collision before checkout. Git also refuses ignored overwrites natively.
            args = ('--no-ff', '--no-edit', '-s', 'ort') if p.ahead else ('--ff-only',)
            try:
                g.call('-c', 'merge.autostash=false', 'merge',
                       '--no-overwrite-ignore', *args, p.tip)
            except Problem as e:
                gitdir = Path(g.text('rev-parse', '--absolute-git-dir'))
                if (gitdir / 'MERGE_HEAD').exists():
                    try:
                        g.call('merge', '--abort')
                    except Problem as abort:
                        raise Problem(t('core.merge_abort_failed')) from abort
                raise e
            after = g.oid()
            undo = self.store.state.setdefault('undo', {})
            undo[str(path.resolve())] = {'before': p.head, 'after': after, 'branch': p.branch}
            self.store.save()
            self.store.log(t('log.update'), path, t('log.done'))
        except (Problem, OSError) as e:
            self.store.log(t('log.update'), path, t('log.incomplete'))
            raise e
        return after

    @staticmethod
    def update_key(p):
        return p.head, p.tip, p.branch, p.remote, p.slug

    def undo_allowed(self, p):
        rec = self.store.state.get('undo', {}).get(str(p.path.resolve()))
        return bool(rec and p.head == rec['after'] and p.branch == rec['branch'] and not p.local and not p.conflicts)

    def undo(self, path):
        try:
            p = self.inspect(path)
            g = Git(path)
            if not self.undo_allowed(p) or ongoing(g):
                raise Problem(t('core.cannot_undo'))
            key = str(path.resolve())
            r = self.store.state['undo'][key]
            affected = protection(g, r['after'], r['before'])
            if affected:
                raise Problem(t('core.undo_conflicts', files=', '.join(affected)))
            if g.oid() != r['after'] or g.branch() != r['branch']:
                raise Problem(t('core.branch_changed_no_undo'))
            g.call('reset', '--keep', r['before'])
            del self.store.state['undo'][key]
            self.store.save()
            self.store.log(t('log.undo'), path, t('log.done_locally'))
        except (Problem, OSError):
            self.store.log(t('log.undo'), path, t('log.incomplete'))
            raise
