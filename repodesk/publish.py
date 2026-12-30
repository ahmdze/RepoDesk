from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from .core import CommandError, CommandTimeout, GH_CRED, Git, Manager, Problem, changed, commit_rows, execute, github_slug, is_link, ongoing, safe
from .i18n import t
from .safety import CACHE_EXCLUSIONS, IGNORE_PROPOSAL, scan_history


def gh_env():
    env = {k: v for k, v in os.environ.items() if k == 'GH_CONFIG_DIR' or not k.startswith(('GH_', 'GITHUB_', 'GIT_'))}
    env.update(GH_HOST='github.com', GH_NO_UPDATE_NOTIFIER='1', GH_NO_EXTENSION_UPDATE_NOTIFIER='1')
    return env


@dataclass(frozen=True)
class AccountProfile:
    login: str
    name: str = ''
    company: str = ''
    location: str = ''

    @property
    def url(self):
        return 'https://github.com/' + self.login


class Hub:
    def api(self, endpoint, *args, data=None, timeout=90):
        gh = shutil.which('gh.exe' if os.name == 'nt' else 'gh')
        if not gh:
            raise Problem(t('publish.gh_not_found'))
        env = {**gh_env(), 'GH_PROMPT_DISABLED': '1'}
        return execute([gh, 'api', '--hostname', 'github.com', endpoint, *args], cwd=Path.home(),
                       env=env, data=data, timeout=timeout).stdout.decode('utf-8-sig')

    def signin(self):
        gh = shutil.which('gh.exe' if os.name == 'nt' else 'gh')
        if not gh:
            raise Problem(t('publish.gh_install_to_signin'))
        # Open a real console for the official gh device code. Do not ask for or log credentials.
        flags = subprocess.CREATE_NEW_CONSOLE if os.name == 'nt' else 0
        return subprocess.Popen([gh, 'auth', 'login', '--hostname', 'github.com', '--git-protocol', 'https', '--web'],
                                cwd=Path.home(), env=gh_env(), creationflags=flags)

    def profile(self):
        try:
            data = json.loads(self.api('user', timeout=15))
        except CommandTimeout as e:
            raise Problem(t('publish.github_no_reply')) from e
        except CommandError as e:
            raw = safe(str(e))
            lower = raw.lower()
            if any(x in lower for x in ('401', 'bad credentials', 'gh auth login', 'authentication')):
                hint = t('publish.signin_not_confirmed')
            elif '403' in lower or '429' in lower:
                hint = t('publish.account_refused')
            else:
                hint = t('publish.cannot_connect_gh')
            raise Problem(hint + '\n\n' + raw[:350]) from e
        except (ValueError, UnicodeError) as e:
            raise Problem(t('publish.unreadable_reply')) from e
        if not isinstance(data, dict) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9-]{0,99}', str(data.get('login') or '')):
            raise Problem(t('publish.no_valid_login'))
        def text(key):
            value = data.get(key)
            return ' '.join(safe(value).split())[:120] if isinstance(value, str) else ''
        return AccountProfile(data['login'], text('name'), text('company'), text('location'))

    def user(self):
        return self.profile().login

    def repos(self):
        # jq produces one independently parseable JSON object per repo, across paginated responses.
        raw = self.api('user/repos?affiliation=owner&per_page=100&sort=updated', '--paginate', '--jq',
                       '.[] | {full_name, private, default_branch, archived, description}')
        return [json.loads(line) for line in raw.splitlines() if line.strip()]

    def create(self, options):
        payload = {'name': options.name, 'description': options.description, 'private': options.private,
                   'homepage': options.homepage, 'has_issues': options.issues, 'has_wiki': options.wiki,
                   'auto_init': False}
        endpoint = 'user/repos' if not options.organization else f'orgs/{options.owner}/repos'
        return json.loads(self.api(endpoint, '--method', 'POST', '--input', '-',
                                   data=json.dumps(payload).encode('utf-8')))


@dataclass(frozen=True)
class NewRepo:
    account: str
    owner: str
    organization: bool
    name: str
    description: str = ''
    private: bool = True
    homepage: str = ''
    issues: bool = True
    wiki: bool = False

    @property
    def slug(self):
        return f'{self.owner}/{self.name}'

    def validate(self):
        if github_slug('https://github.com/' + self.slug) != self.slug or len(self.name) > 100:
            raise Problem(t('publish.bad_repo_name'))
        if not self.organization and self.owner.casefold() != self.account.casefold():
            raise Problem(t('publish.choose_own_account'))
        if len(self.description) > 350:
            raise Problem(t('publish.description_too_long'))
        if self.homepage:
            url = urlsplit(self.homepage)
            if url.scheme not in {'http', 'https'} or not url.hostname or url.username or url.password or url.query or url.fragment:
                raise Problem(t('publish.bad_homepage'))
        from .safety import content_reason
        if content_reason((self.description + '\n' + self.homepage).encode('utf-8')):
            raise Problem(t('publish.description_secret'))


RESERVED = re.compile(r'(?i)(?:con|prn|aux|nul|com[0-9]|lpt[0-9])(?:\..*)?$')


def clone_repo(root, slug, folder):
    url = f'https://github.com/{slug}.git'
    if github_slug(url) != slug:
        raise Problem(t('publish.bad_repo_address'))
    if not folder or folder != folder.strip(' .') or re.search(r'[<>:"/\\|?*\x00-\x1f]', folder) or RESERVED.fullmatch(folder):
        raise Problem(t('publish.bad_folder_name'))
    dst = root / folder
    if is_link(root) or not root.is_dir():
        raise Problem(t('publish.bad_projects_folder'))
    if any(x.name.casefold() == folder.casefold() for x in root.iterdir()):
        raise Problem(t('publish.folder_exists'))
    g = Git(root)
    # Verify local URL rewrites without doing a network call first.
    if github_slug(g.text('ls-remote', '--get-url', '--', url)) != slug:
        raise Problem(t('publish.git_rewrites_destination'))
    g.call(*GH_CRED, 'clone', '--no-recurse-submodules', '--', url, str(dst), timeout=600)
    return dst


@dataclass(frozen=True)
class Plan:
    path: Path
    branch: str
    old: str
    tip: str
    candidate: str
    tree: str
    message: str
    remote: str
    url: str
    slug: str
    files: tuple[str, ...]
    history: tuple[tuple[str, str, str, str], ...]
    options: NewRepo | None
    warnings: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class FalsePositiveReview:
    findings: tuple
    approved: frozenset


class Publisher:
    def __init__(self, manager: Manager, hub=None):
        self.manager = manager
        self.hub = hub or Hub()

    def init_local(self, path, branch):
        if is_link(path) or not path.is_dir() or os.path.lexists(path / '.git'):
            raise Problem(t('publish.folder_not_new'))
        g = Git(path)
        if g.call('rev-parse', '--is-inside-work-tree', accepted=(0, 128)).returncode == 0:
            raise Problem(t('publish.nested_repo'))
        if not branch or g.call('check-ref-format', '--branch', branch, accepted=(0, 128)).returncode:
            raise Problem(t('publish.bad_branch_name'))
        g.call('init', f'--initial-branch={branch}')

    @staticmethod
    def write_ignore_proposal(path):
        if is_link(path) or not path.is_dir():
            raise Problem(t('publish.folder_changed_no_ignore'))
        try:
            with (path / '.gitignore').open('x', encoding='utf-8', newline='\n') as f:
                f.write(IGNORE_PROPOSAL)
        except FileExistsError as e:
            raise Problem(t('publish.ignore_exists')) from e

    @staticmethod
    def ensure_clean_index(g, old):
        if g.text('rev-parse', '--is-shallow-repository') == 'true':
            raise Problem(t('publish.shallow_repo'))
        grafts = Path(g.text('rev-parse', '--path-format=absolute', '--git-path', 'info/grafts'))
        if grafts.is_file() and grafts.stat().st_size:
            raise Problem(t('publish.grafts_repo'))
        if ongoing(g):
            raise Problem(t('publish.git_operation_open'))
        if g.call('diff', '--cached', '--quiet', '--', accepted=(0, 1)).returncode:
            raise Problem(t('publish.staged_files'))
        # Assume-unchanged, sparse entries and submodules are not reliable in an app snapshot.
        marked = g.paths('ls-files', '-v', '-z')
        if any(x.startswith('S ') or x[:1].islower() for x in marked):
            raise Problem(t('publish.sparse_checkout'))

    @staticmethod
    def snapshot(g, old):
        with tempfile.TemporaryDirectory(prefix='repodesk-index-') as temp:
            env = {'GIT_INDEX_FILE': str(Path(temp) / 'index')}
            g.call('read-tree', old or '--empty', extra_env=env)
            # Git may otherwise silently ignore paths hidden by skip-worktree/assume-unchanged in the real index.
            g.call('add', '-A', '--', '.', *CACHE_EXCLUSIONS, extra_env=env, timeout=300)
            return g.text('write-tree', extra_env=env)

    def push_destination(self, p):
        g = self.manager.git(p.path)
        urls = g.text('remote', 'get-url', '--push', '--all', p.remote).splitlines()
        if len(urls) != 1 or self.manager.parse_url(urls[0]) != p.slug:
            raise Problem(t('publish.push_destination_mismatch'))
        branch = f'refs/heads/{p.branch}'
        upstream = g.text('config', '--get', f'branch.{p.branch}.merge', accepted=(0, 1))
        if upstream and upstream != branch:
            raise Problem(t('publish.upstream_different_branch'))
        tip = g.oid(f'refs/repodesk/remotes/{p.remote}/{p.branch}')
        if p.head and tip and g.call('merge-base', '--is-ancestor', tip, p.head, accepted=(0, 1)).returncode:
            raise Problem(t('publish.github_has_new_work'))
        return urls[0], tip

    def prepare(self, path, message, options=None, approved=frozenset()):
        p = self.manager.inspect(path, fetch=options is None)
        g = Git(path)
        if p.kind not in {'github', 'git'} or not p.branch or p.conflicts or ongoing(g):
            raise Problem(p.issue or t('publish.no_valid_branch'))
        if options:
            options.validate()
            if p.kind != 'git':
                raise Problem(t('publish.already_linked'))
            if self.hub.user().casefold() != options.account.casefold():
                raise Problem(t('publish.account_changed_choose'))
            urls = g.text('remote').splitlines()
            remote = next((x for x in ('origin', 'github', 'repodesk') if x not in urls), '')
            if not remote:
                raise Problem(t('publish.remote_names_taken'))
            url, tip, slug = f'https://github.com/{options.slug}.git', '', options.slug
        else:
            if p.kind != 'github' or (p.issue and p.issue_code != 'no_remote_branch'):
                raise Problem(p.issue or t('publish.not_linked_github'))
            url, tip = self.push_destination(p)
            remote, slug = p.remote, p.slug
        old = p.head
        self.ensure_clean_index(g, old)
        if message and ('\n' in message or '\r' in message or len(message) > 160):
            raise Problem(t('publish.message_one_line'))
        tree = self.snapshot(g, old)
        prior_tree = g.oid(old + '^{tree}') if old else ''
        if tree != prior_tree:
            if not g.text('ls-tree', tree):
                raise Problem(t('publish.no_files'))
            if not message.strip():
                raise Problem(t('publish.write_message'))
            args = ('-p', old) if old else ()
            candidate = g.text('commit-tree', tree, *args, '-F', '-', data=(message.strip() + '\n').encode('utf-8'))
        else:
            candidate = old
        if not candidate or candidate == tip:
            raise Problem(t('publish.nothing_new'))
        paths_seen = set()
        findings = []
        reports, warnings = scan_history(g, candidate, tip, paths_seen=paths_seen,
                                         ambiguous=findings, approved=approved)
        if reports:
            body = '\n'.join(safe(f'{name}: {reason}') for name, reason in reports[:80])
            more = f'\n+ {len(reports)-80}' if len(reports) > 80 else ''
            raise Problem(t('publish.scan_stopped', body=body, more=more))
        if findings:
            if len(findings) > 30:
                raise Problem(t('publish.too_many_suspects'))
            return FalsePositiveReview(tuple(sorted(findings, key=lambda item: item.key)), approved)
        net = changed(g, tip, candidate) if tip else g.paths('ls-tree', '-r', '--name-only', '-z', candidate)
        files = tuple(sorted(paths_seen.union(net), key=str.casefold))
        history = tuple(commit_rows(g, candidate, *(['^' + tip] if tip else [])))
        return Plan(path, p.branch, old, tip, candidate, tree, message, remote, url, slug, files, history, options, tuple(warnings))

    def apply(self, plan):
        path, remote = plan.path, plan.remote
        store, g = self.manager.store, self.manager.git(path)
        created = False
        try:
            p = self.manager.inspect(path, fetch=plan.options is None)
            if p.head != plan.old or p.branch != plan.branch or p.conflicts or ongoing(g):
                raise Problem(t('publish.changed_since_preview'))
            if not plan.options:
                if p.kind != 'github' or p.remote != plan.remote or p.slug != plan.slug or (p.issue and p.issue_code != 'no_remote_branch'):
                    raise Problem(t('publish.cannot_confirm_destination'))
                if self.push_destination(p) != (plan.url, plan.tip):
                    raise Problem(t('publish.destination_changed'))
            elif p.kind != 'git' or self.hub.user().casefold() != plan.options.account.casefold() or remote in g.text('remote').splitlines():
                raise Problem(t('publish.account_or_link_changed'))
            if plan.options and self.manager.parse_url(g.text('ls-remote', '--get-url', '--', plan.url)) != plan.slug:
                raise Problem(t('publish.git_rewrites_connection'))
            self.ensure_clean_index(g, plan.old)
            if self.snapshot(g, plan.old) != plan.tree or not g.oid(plan.candidate + '^{commit}'):
                raise Problem(t('publish.files_changed_since_preview'))
            if plan.candidate != plan.old:
                # Install only the reviewed commit and adjust the index without touching working files.
                initial = plan.old or '0' * len(plan.candidate)
                g.call('update-ref', '-m', 'RepoDesk: reviewed commit', f'refs/heads/{plan.branch}', plan.candidate, initial)
                try:
                    g.call('read-tree', '--reset', plan.candidate)
                except Problem as e:
                    raise Problem(t('publish.commit_saved_index_failed')) from e
            if plan.options:
                result = self.hub.create(plan.options)
                created = True
                if (str(result.get('full_name', '')).casefold() != plan.slug.casefold() or
                        result.get('private') is not plan.options.private or result.get('size', 0) != 0):
                    raise Problem(t('publish.github_details_differ'))
                g.call('remote', 'add', remote, plan.url)
            if g.branch() != plan.branch or g.oid() != plan.candidate:
                raise Problem(t('publish.local_branch_changed'))
            urls = g.text('remote', 'get-url', '--push', '--all', remote).splitlines()
            if len(urls) != 1 or self.manager.parse_url(urls[0]) != plan.slug:
                raise Problem(t('publish.push_address_changed'))
            creds = GH_CRED if plan.options and not g.use_gh else ()
            ref = f'{plan.candidate}:refs/heads/{plan.branch}'
            # Exact reviewed commit, one destination ref, no follow-tags, mirror, force, or submodule pushes.
            g.call(*creds, '-c', f'remote.{remote}.mirror=false', '-c', 'push.pushOption=', 'push',
                   '--no-follow-tags', '--recurse-submodules=no', '--', remote, ref, timeout=600)
            store.log(t('log.create_and_publish') if plan.options else t('log.publish'), path, t('log.done'))
        except (Problem, OSError, ValueError) as e:
            store.log(t('log.create_and_publish') if plan.options else t('log.publish'), path, t('log.incomplete'))
            if created:
                raise Problem(t('publish.repo_created_unconfirmed', slug=plan.slug, detail=safe(str(e)))) from e
            raise
        return f'https://github.com/{plan.slug}'
