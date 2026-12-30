from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from repodesk.core import Git, Manager, Problem, Store, github_slug
from repodesk.publish import NewRepo, Publisher, clone_repo
from repodesk.safety import MIB, content_reason, warning_for


def git(cwd, *args, check=True, env=None):
    p = subprocess.run(['git', '-C', str(cwd), *args], check=check, stdout=subprocess.PIPE,
                       stderr=subprocess.PIPE, text=True, env=env)
    return p.stdout.strip()


class Local:
    def __init__(self, here):
        self.here = here
        self.repos = here / 'remotes'
        self.root = here / 'Projects'
        self.server = here / 'Peer'
        for d in (self.repos, self.root, self.server):
            d.mkdir()
        self.store = Store(here / 'state')
        self.manager = Manager(self.store, self.route)

    def route(self, url):
        dest = Path(url)
        return 'test/' + dest.stem if dest.parent == self.repos and dest.name.endswith('.git') else github_slug(url)

    def ident(self, path):
        git(path, 'config', 'user.name', 'Sample Author')
        git(path, 'config', 'user.email', 'sample@example.invalid')

    def model(self, name='toolbox'):
        bare = self.repos / (name + '.git')
        git(self.repos, 'init', '--bare', '-b', 'main', str(bare))
        peer = self.server / name
        git(self.server, 'clone', str(bare), str(peer))
        self.ident(peer)
        (peer / 'base.txt').write_text('base\n')
        (peer / 'notes.txt').write_text('note\n')
        (peer / '.gitignore').write_text('keep/\n.env\n')
        git(peer, 'add', '.')
        git(peer, 'commit', '-m', 'Initial')
        git(peer, 'push', '-u', 'origin', 'main')
        home = self.root / name
        git(self.root, 'clone', str(bare), str(home))
        self.ident(home)
        return bare, peer, home

    def commit(self, path, file, content, message='Edit sample'):
        p = path / file
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, 'utf-8')
        git(path, 'add', '-f', '--', file)
        git(path, 'commit', '-m', message)
        return git(path, 'rev-parse', 'HEAD')

    def push(self, peer, file, content):
        commit = self.commit(peer, file, content)
        git(peer, 'push')
        return commit


class Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='rd-fixture-')
        self.addCleanup(self.temp.cleanup)
        self.world = Local(Path(self.temp.name))
        self.m = self.world.manager

    def model(self):
        return self.world.model()

    def test_classification_and_true_github_urls(self):
        _, _, home = self.model()
        local = self.world.root / 'محلي عادي'
        plain = self.world.root / 'Photos'
        local.mkdir()
        plain.mkdir()
        git(local, 'init', '-b', 'main')
        rows = {p.path: p for p in self.m.scan(self.world.root)}
        self.assertEqual((rows[home].kind, rows[local].kind, rows[plain].kind), ('github', 'git', 'plain'))
        for good in ('https://github.com/Owner/Repo.git', 'ssh://git@github.com/Owner/Repo.git', 'git@github.com:Owner/Repo.git'):
            self.assertEqual(github_slug(good), 'Owner/Repo')
        for bad in ('https://github.com.evil.invalid/Owner/Repo.git', 'https://github.com@evil.invalid/Owner/Repo.git',
                    'https://' 'a:b' '@github.com/a/b', 'file:///github.com/a/b', 'git@github.com:a/..', 'https://github.com/a/b?x=1'):
            self.assertIsNone(github_slug(bad))

    def test_fastforward_keeps_unrelated_edits_and_undo(self):
        _, peer, home = self.model()
        old = git(home, 'rev-parse', 'HEAD')
        head = self.world.push(peer, 'ملف جديد.txt', 'remote\n')
        (home / 'notes.txt').write_text('my working notes')
        (home / '.env').write_text('local only')
        (home / 'untracked.txt').write_text('local extra')
        p = self.m.inspect(home, fetch=True)
        self.assertTrue(p.can_update, p.issue)
        commits, files = self.m.news(p)
        self.assertTrue('Sample Author' in commits[0])
        self.assertEqual(files, ['ملف جديد.txt'])
        self.m.update(home, self.m.update_key(p))
        self.assertEqual(git(home, 'rev-parse', 'HEAD'), head)
        self.assertEqual((home / '.env').read_text(), 'local only')
        self.assertEqual((home / 'untracked.txt').read_text(), 'local extra')
        self.assertEqual((home / 'notes.txt').read_text(), 'my working notes')
        with self.assertRaises(Problem):
            self.m.undo(home)
        (home / 'notes.txt').write_text('note\n')
        (home / 'untracked.txt').unlink()
        self.m.undo(home)
        self.assertEqual(git(home, 'rev-parse', 'HEAD'), old)
        self.assertEqual((home / '.env').read_text(), 'local only')
        self.assertFalse((home / 'ملف جديد.txt').exists())
        self.assertGreaterEqual(len(self.world.store.activity()), 3)

    def test_overwrite_checks_for_tracked_ignored_and_untracked(self):
        _, peer, home = self.model()
        self.world.commit(peer, 'base.txt', 'upstream')
        self.world.commit(peer, 'keep/ignored.txt', 'upstream')
        self.world.commit(peer, 'Plain.txt', 'upstream')
        self.world.push(peer, 'asset', 'incoming flat path')
        (home / 'keep').mkdir()
        (home / 'keep/ignored.txt').write_text('private ignored work')
        (home / 'plain.txt').write_text('case collision')
        (home / 'asset').mkdir()
        (home / 'asset/local.txt').write_text('not tracked')
        (home / 'base.txt').write_text('my local edit')
        p = self.m.inspect(home, fetch=True)
        self.assertEqual(set(p.conflicts), {'base.txt', 'keep/ignored.txt', 'Plain.txt', 'asset'})
        self.assertFalse(p.can_update)
        with self.assertRaises(Problem):
            self.m.update(home)
        self.assertEqual((home / 'asset/local.txt').read_text(), 'not tracked')
        self.assertEqual((home / 'keep/ignored.txt').read_text(), 'private ignored work')

    def test_existing_merge_conflict_and_no_worktree_changes(self):
        _, peer, home = self.model()
        self.world.push(peer, 'base.txt', 'remote opposing change\n')
        local = self.world.commit(home, 'base.txt', 'local opposing change\n')
        p = self.m.inspect(home, fetch=True)
        if Git(home).call('merge-tree', '--write-tree', p.head, p.tip, accepted=(0, 1, 128, 129)).returncode in (128, 129):
            self.assertIn('2.38', p.issue)
        else:
            self.assertIn('base.txt', p.conflicts)
        self.assertEqual((p.ahead, p.behind), (1, 1))
        self.assertFalse(p.can_update)
        self.assertEqual(git(home, 'rev-parse', 'HEAD'), local)
        self.assertFalse((home / '.git/MERGE_HEAD').exists())

    def test_clean_divergence_merge_or_old_version_block(self):
        _, peer, home = self.model()
        self.world.push(peer, 'remote.txt', 'remote\n')
        local = self.world.commit(home, 'local.txt', 'local\n')
        p = self.m.inspect(home, fetch=True)
        if not p.can_update:
            self.assertIn('2.38', p.issue)
            return
        self.m.update(home, self.m.update_key(p))
        self.assertEqual(len(git(home, 'rev-list', '--parents', '-n1', 'HEAD').split()), 3)
        self.assertEqual((home / 'remote.txt').read_text(), 'remote\n')
        self.m.undo(home)
        self.assertEqual(git(home, 'rev-parse', 'HEAD'), local)
        self.assertFalse((home / 'remote.txt').exists())

    def test_stale_review_and_second_branch_warning(self):
        _, peer, home = self.model()
        self.world.push(peer, 'first.txt', 'one')
        p = self.m.inspect(home, fetch=True)
        self.world.push(peer, 'second.txt', 'two')
        with self.assertRaisesRegex(Problem, 'changed since the last scan'):
            self.m.update(home, self.m.update_key(p))
        self.assertFalse((home / 'first.txt').exists())
        git(peer, 'switch', '-c', 'feature')
        (peer / 'another.txt').write_text('another')
        git(peer, 'add', '.')
        env = {**os.environ, 'GIT_COMMITTER_DATE': '2035-01-02T00:00:00Z', 'GIT_AUTHOR_DATE': '2035-01-02T00:00:00Z'}
        git(peer, 'commit', '-m', 'Separate feature', env=env)
        git(peer, 'push', '-u', 'origin', 'feature')
        self.assertIn('feature', self.m.inspect(home, fetch=True).other)

    def test_push_review_is_no_upload_and_apply_pushes_exact_same_branch(self):
        bare, peer, home = self.model()
        previous = git(home, 'rev-parse', 'HEAD')
        (home / 'Local notes.txt').write_text('safe draft')
        (home / '.env').write_text('private unpublished')
        pub = Publisher(self.m)
        result = pub.prepare(home, 'Add local notes')
        self.assertEqual(result.files, ('Local notes.txt',))
        self.assertEqual(git(home, 'rev-parse', 'HEAD'), previous)
        self.assertEqual(git(bare, 'rev-parse', 'HEAD'), previous)
        pub.apply(result)
        self.assertEqual(git(home, 'rev-parse', 'HEAD'), result.candidate)
        self.assertEqual(git(bare, 'rev-parse', 'HEAD'), result.candidate)
        self.assertEqual(git(home, 'status', '--short'), '')
        self.assertEqual((home / '.env').read_text(), 'private unpublished')

    def test_reject_changed_worktree_or_remote_after_publish_review(self):
        bare, peer, home = self.model()
        previous = git(home, 'rev-parse', 'HEAD')
        (home / 'local.txt').write_text('original')
        pub = Publisher(self.m)
        plan = pub.prepare(home, 'Safe notes')
        (home / 'local.txt').write_text('edited after preview')
        with self.assertRaises(Problem):
            pub.apply(plan)
        self.assertEqual(git(bare, 'rev-parse', 'HEAD'), previous)
        self.assertEqual(git(home, 'rev-parse', 'HEAD'), previous)
        (home / 'local.txt').write_text('original')
        other = self.world.push(peer, 'peer.txt', 'new remote')
        with self.assertRaises(Problem):
            pub.apply(plan)
        self.assertEqual(git(bare, 'rev-parse', 'HEAD'), other)

    def test_blocks_historical_secrets_even_when_deleted(self):
        bare, _, home = self.model()
        previous = git(bare, 'rev-parse', 'HEAD')
        self.world.commit(home, 'example.txt', 'token = "' + 'ghp_' + 'X' * 36 + '"\n')
        git(home, 'rm', 'example.txt')
        git(home, 'commit', '-m', 'Remove unsafe file')
        with self.assertRaisesRegex(Problem, 'example.txt') as e:
            Publisher(self.m).prepare(home, '')
        self.assertNotIn('ghp_', str(e.exception))
        self.assertEqual(git(bare, 'rev-parse', 'HEAD'), previous)

    def test_blocks_db_and_binaries_with_secrets_and_staged_changes(self):
        _, _, home = self.model()
        (home / 'test.sqlite3').write_bytes(b'SQLite format 3\x00')
        (home / 'file.opaque').write_bytes(b'\x00\xff' + b'ghp_' + b'Z' * 36 + b'\x00')
        with self.assertRaises(Problem) as e:
            Publisher(self.m).prepare(home, 'Files')
        self.assertIn('test.sqlite3', str(e.exception))
        self.assertIn('file.opaque', str(e.exception))
        git(home, 'add', 'base.txt')
        (home / 'base.txt').write_text('partial')
        git(home, 'add', 'base.txt')
        with self.assertRaisesRegex(Problem, 'staged'):
            Publisher(self.m).prepare(home, 'Files')
        self.assertEqual(git(home, 'diff', '--cached', '--name-only'), 'base.txt')

    def test_normal_assets_arabic_ansi_and_sql_migrations_can_push(self):
        import struct
        import zlib
        _, _, home = self.model()
        def chunk(tag, data):
            return struct.pack('!I', len(data)) + tag + data + struct.pack('!I', zlib.crc32(tag + data))
        png = (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('!2I5B', 1, 1, 8, 6, 0, 0, 0))
               + chunk(b'IDAT', zlib.compress(b'\x00\xff\x00\x00\xff')) + chunk(b'IEND', b''))
        (home / 'brand.png').write_bytes(png)
        (home / 'ui-strings.txt').write_bytes('نص عربي تجريبي من ويندوز'.encode('cp1256'))
        (home / 'schema.sql').write_text('CREATE TABLE sample (name text);\n')
        # Exercise a regular >2 MiB asset without asking GitHub.
        (home / 'logo.ttf').write_bytes(b'\x00\x01\x00\x00' + b'X' * (3 * MIB))
        pub = Publisher(self.m)
        plan = pub.prepare(home, 'Add assets')
        self.assertEqual(set(plan.files), {'brand.png', 'ui-strings.txt', 'schema.sql', 'logo.ttf'})
        self.assertFalse(plan.warnings)
        pub.apply(plan)

    def test_unscannable_files_and_large_files_are_review_warnings(self):
        _, _, home = self.model()
        import zipfile
        with zipfile.ZipFile(home / 'sample.zip', 'w', compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr('readme.txt', 'Example ' * 100)
        (home / 'receipt.data').write_bytes(b'\0\xffF')
        (home / 'extra.png').write_bytes(b'version https://git-lfs.github.com/spec/v1\n')
        with (home / 'big.file').open('wb') as f:
            f.truncate(51 * MIB)
        plan = Publisher(self.m).prepare(home, 'Review warnings')
        self.assertEqual(set(plan.files), {'sample.zip', 'receipt.data', 'extra.png', 'big.file'})
        self.assertEqual({name for name, _ in plan.warnings}, set(plan.files))
        self.assertTrue(any(name == 'big.file' and '50 MiB' in warning for name, warning in plan.warnings))

    def test_github_hard_file_limit_and_disguised_database(self):
        _, _, home = self.model()
        with (home / 'huge.data').open('wb') as f:
            f.truncate(100 * MIB + 1)
        (home / 'disguised.png').write_bytes(b'SQLite format 3\0')
        with self.assertRaises(Problem) as e:
            Publisher(self.m).prepare(home, 'Block risky files')
        self.assertIn('100 MiB', str(e.exception))
        self.assertIn('disguised.png', str(e.exception))

    def test_push_cannot_use_other_destination_or_upstream_branch(self):
        _, _, home = self.model()
        pub = Publisher(self.m)
        git(home, 'config', 'branch.main.merge', 'refs/heads/another')
        with self.assertRaisesRegex(Problem, 'tracks a branch with a different name'):
            pub.prepare(home, '')
        git(home, 'config', 'branch.main.merge', 'refs/heads/main')
        git(home, 'remote', 'set-url', '--push', 'origin', 'https://github.com/sample/Other.git')
        with self.assertRaisesRegex(Problem, 'publish destination is not the same'):
            pub.prepare(home, '')

    def test_local_init_and_new_repository_preview_without_actual_github(self):
        class FakeHub:
            def user(self):
                return 'sample'
            def create(self, options):
                self.called = options
                # A mismatched visibility is a test double; no external asset is created.
                return {'full_name': options.slug, 'private': not options.private, 'size': 0}
        hub = FakeHub()
        local = self.world.root / 'new local'
        local.mkdir()
        publisher = Publisher(self.m, hub)
        publisher.init_local(local, 'development')
        self.world.ident(local)
        (local / 'intro.txt').write_text('Hello')
        opts = NewRepo('sample', 'sample', False, 'example', private=False, homepage='https://example.invalid/', issues=False)
        plan = publisher.prepare(local, 'Initial commit', opts)
        self.assertFalse(hasattr(hub, 'called'))
        self.assertEqual((plan.branch, plan.files, plan.options.private), ('development', ('intro.txt',), False))
        self.assertEqual(git(local, 'remote'), '')
        with self.assertRaisesRegex(Problem, 'publishing was not confirmed'):
            publisher.apply(plan)
        self.assertIs(hub.called, opts)
        self.assertEqual(git(local, 'remote'), '')

    def test_mock_api_then_first_push_to_private_bare_repo(self):
        remote = self.world.repos / 'new-private.git'
        parent = self.world.repos
        class FakeHub:
            def user(self):
                return 'test'
            def create(self, options):
                self.called = options
                git(parent, 'init', '--bare', '-b', 'development', str(remote))
                return {'private': options.private, 'full_name': options.slug, 'size': 0}
        hub = FakeHub()
        local = self.world.root / 'local source'
        local.mkdir()
        publisher = Publisher(self.m, hub)
        publisher.init_local(local, 'development')
        self.world.ident(local)
        git(local, f'config', f'url.{remote}.insteadOf', 'https://github.com/test/new-private.git')
        (local / 'hello.txt').write_text('Hello')
        options = NewRepo('test', 'test', False, 'new-private', private=True)
        plan = publisher.prepare(local, 'Initial commit', options)
        self.assertFalse(remote.exists())
        publisher.apply(plan)
        self.assertEqual(git(remote, 'rev-parse', 'HEAD'), plan.candidate)
        self.assertEqual(git(remote, 'show', 'HEAD:hello.txt'), 'Hello')
        self.assertEqual(git(local, 'remote'), 'origin')
        self.assertTrue(hub.called.private)

    def test_new_repo_blocks_scan_before_create_and_invalid_clone(self):
        local = self.world.root / 'new local'
        local.mkdir()
        hub = type('Hub', (), {'user': lambda self: 'sample', 'create': lambda *args: self.fail('must not create')})()
        publisher = Publisher(self.m, hub)
        publisher.init_local(local, 'main')
        nested = local / 'nested'
        nested.mkdir()
        with self.assertRaises(Problem):
            publisher.init_local(nested, 'main')
        self.world.ident(local)
        (local / 'data.sqlite').write_bytes(b'SQLite format 3\x00')
        with self.assertRaisesRegex(Problem, 'data.sqlite'):
            publisher.prepare(local, 'Initial commit', NewRepo('sample', 'sample', False, 'example'))
        with self.assertRaises(Problem):
            clone_repo(self.world.root, 'sample/example', 'new local')
        with self.assertRaises(Problem):
            clone_repo(self.world.root, 'sample/example', 'CON.txt')
        self.assertIn('Git LFS', warning_for('asset.png', '100644', b'version https://git-lfs.github.com/spec/v1\n', True))


if __name__ == '__main__':
    unittest.main()
