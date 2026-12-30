from __future__ import annotations

import json
import os
import shutil
import tempfile
import time
import unittest
from concurrent.futures import CancelledError
from pathlib import Path
from threading import Event, Lock
from unittest.mock import patch

from repodesk.core import CommandError, CommandTimeout, Git, Manager, Problem, Project, Store
from repodesk.publish import FalsePositiveReview, Hub, NewRepo, Plan, Publisher, gh_env
from repodesk.scanning import folders
from test_workflows import Local, git


class DummyAccount:
    def user(self):
        return 'test'


class RepoDeskV12(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.world = Local(self.root)
        self.manager = self.world.manager

    def test_selected_repo_and_plain_folder_modes(self):
        project = self.world.root / 'مشروع'
        (project / 'assets').mkdir(parents=True)
        (project / 'pyproject.toml').touch()
        self.assertEqual(folders(project, 'auto'), [project])
        self.assertEqual(folders(project, 'children'), [project / 'assets'])
        (project / 'pyproject.toml').unlink()
        self.assertEqual(folders(project, 'single'), [project])
        git(project, 'init', '-b', 'main')
        self.assertEqual(folders(project, 'auto'), [project])
        row, = self.manager.scan(project)
        self.assertEqual((row.path, row.kind, row.branch, row.head), (project, 'git', 'main', ''))
        self.assertFalse(row.issue)

    def test_scan_skip_links(self):
        real = self.world.root / 'real'
        real.mkdir()
        try:
            link = self.world.root / 'linked'
            link.symlink_to(real, target_is_directory=True)
        except OSError:
            self.skipTest('Symlinks unavailable')
        self.assertEqual(folders(self.world.root, 'children'), [real])
        with self.assertRaises(Problem):
            folders(link, 'single')

    def test_54_rows_bound_concurrency_sorted_and_local_first(self):
        paths = [self.world.root / f'P{n:02}' for n in range(54)]
        for path in paths:
            path.mkdir()
        lock = Lock()
        active = [0, 0]
        peak = [0, 0]
        def task(phase, value):
            with lock:
                active[phase] += 1
                peak[phase] = max(active[phase], peak[phase])
            time.sleep(0.012)
            with lock:
                active[phase] -= 1
            return value
        def local(path):
            return task(0, Project(path, kind='github', common_dir=str(path), remote_state='pending'))
        def remote(row, timeout):
            self.assertEqual(timeout, 20)
            return task(1, Project(row.path, kind='github'))
        events = []
        with patch.object(self.manager, 'inspect_local', side_effect=local), patch.object(self.manager, 'inspect_remote', side_effect=remote):
            result = self.manager.scan(self.world.root, events=lambda *e: events.append(e))
        self.assertEqual([row.path for row in result], paths)
        self.assertEqual(len(events), 110)
        self.assertTrue(all(e[0] == 'local' for e in events[:55]))
        self.assertTrue(all(e[0] == 'remote' for e in events[55:]))
        self.assertEqual(events[54][1:3], (54, 54))
        self.assertEqual(events[-1][1:3], (54, 54))
        self.assertTrue(2 <= peak[0] <= 6)
        self.assertTrue(2 <= peak[1] <= 4)

    def test_cancel_stops_scheduling_and_never_starts_remote_phase(self):
        for n in range(60):
            (self.world.root / f'Repo{n}').mkdir()
        stop = Event()
        def local(path):
            time.sleep(0.012)
            return Project(path, kind='github', remote_state='pending')
        def event(phase, done, total, project):
            if done == 1:
                stop.set()
        with patch.object(self.manager, 'inspect_local', side_effect=local) as read, patch.object(self.manager, 'inspect_remote') as fetch:
            results = self.manager.scan(self.world.root, events=event, cancel=stop)
        self.assertLessEqual(read.call_count, 6)
        fetch.assert_not_called()
        self.assertTrue(results and all(p.remote_state == 'pending' and not p.can_update for p in results))

    def test_linked_worktrees_never_fetch_concurrently(self):
        for n in range(8):
            (self.world.root / f'Repo{n}').mkdir()
        locked = Lock()
        def remote(row, timeout):
            self.assertTrue(locked.acquire(blocking=False))
            try:
                time.sleep(.015)
                return row
            finally:
                locked.release()
        with patch.object(self.manager, 'inspect_local', side_effect=lambda p: Project(p, 'github', remote_state='pending', common_dir='shared')), patch.object(self.manager, 'inspect_remote', side_effect=remote) as fetch:
            self.manager.scan(self.world.root)
        self.assertEqual(fetch.call_count, 8)

    def test_ownership_problem_and_targeted_config_write(self):
        folder = self.world.root / 'Owned by another Windows user'
        folder.mkdir()
        (folder / '.git').mkdir()
        with patch.object(Git, 'text', side_effect=CommandError('fatal: detected dubious ownership in repository')):
            project = self.manager.inspect_local(folder)
        self.assertTrue(project.ownership_blocked)
        self.assertEqual(project.kind, 'bad')
        self.assertIn('does not trust', project.issue_title)
        with patch.object(self.manager, 'inspect_local', return_value=project), patch.object(Git, 'paths', return_value=[]), patch.object(Git, 'call') as call:
            self.manager.trust_directory(folder)
        call.assert_called_once_with('config', '--global', '--add', 'safe.directory', folder.as_posix())
        with patch.object(self.manager, 'inspect_local', return_value=Project(folder)), patch.object(Git, 'call') as call:
            with self.assertRaises(Problem):
                self.manager.trust_directory(folder)
        call.assert_not_called()

    def test_account_json_and_config_path_preserved(self):
        hub = Hub()
        with patch('repodesk.publish.shutil.which', return_value='/example/gh'), patch('repodesk.publish.execute') as execute:
            execute.return_value.stdout = json.dumps({'login': 'test-user', 'name': 'اسم تجريبي', 'company': 'Demo Lab', 'location': None, 'email': 'do-not-use'}, ensure_ascii=False).encode('utf-8-sig')
            with patch.dict(os.environ, {'GH_CONFIG_DIR': '/chosen/config', 'GH_' + 'TO' + 'KEN': 'sample'}):
                profile = hub.profile()
                self.assertEqual(gh_env()['GH_CONFIG_DIR'], '/chosen/config')
                self.assertNotIn('GH_TOKEN', gh_env())
            self.assertEqual(profile.name, 'اسم تجريبي')
            self.assertEqual(profile.url, 'https://github.com/test-user')
            self.assertNotIn('do-not-use', str(profile))
            self.assertEqual(execute.call_args.kwargs['timeout'], 15)
            self.assertEqual(execute.call_args.args[0][-1], 'user')
        for error, expected in [(CommandTimeout('timeout'), '15 seconds'), (CommandError('HTTP 401'), 'Sign-in was not confirmed'), (CommandError('HTTP 403'), 'refused')]:
            with patch.object(hub, 'api', side_effect=error), self.assertRaisesRegex(Problem, expected):
                hub.profile()
        with patch.object(hub, 'api', return_value='[]'), self.assertRaises(Problem):
            hub.profile()

    def test_own_source_after_running_and_ignore_proposal(self):
        src = Path(__file__).resolve().parents[1]
        dst = self.world.root / 'RepoDesk'
        shutil.copytree(src, dst, ignore=shutil.ignore_patterns('.git', '.venv'))
        import py_compile
        py_compile.compile(str(dst / 'repodesk' / 'core.py'), doraise=True)
        (dst / '.venv').mkdir()
        (dst / '.venv' / 'test.txt').write_text('not for Git')
        p = Publisher(self.manager, DummyAccount())
        p.init_local(dst, 'main')
        self.world.ident(dst)
        opts = NewRepo('test', 'test', False, 'RepoDesk')
        plan = p.prepare(dst, 'Initial', opts)
        self.assertIsInstance(plan, Plan)
        self.assertIn('.gitignore', plan.files)
        self.assertFalse(any('__pycache__' in f or '.venv' in f for f in plan.files))
        self.assertFalse(plan.warnings)
        bare = self.world.root / 'NoIgnore'
        (bare / '__pycache__').mkdir(parents=True)
        (bare / '__pycache__' / 'a.pyc').write_bytes(b'inert cache')
        (bare / 'README.txt').write_text('example')
        p.init_local(bare, 'main')
        self.world.ident(bare)
        self.assertEqual(p.prepare(bare, 'Initial', opts).files, ('README.txt',))
        p.write_ignore_proposal(bare)
        self.assertIn('__pycache__/', (bare / '.gitignore').read_text())
        with self.assertRaises(Problem):
            p.write_ignore_proposal(bare)

    def test_ambiguous_exception_is_exact_and_never_overrides_known_token(self):
        p = Publisher(self.manager, DummyAccount())
        folder = self.world.root / 'Demo'
        folder.mkdir()
        p.init_local(folder, 'main')
        self.world.ident(folder)
        opts = NewRepo('test', 'test', False, 'Demo')
        path = folder / 'fixture.txt'
        path.write_text('Example\n' + 'password' + ' = ' + '"walkthrough-value"\n')
        review = p.prepare(folder, 'Initial', opts)
        self.assertIsInstance(review, FalsePositiveReview)
        self.assertEqual(review.findings[0].locations[0][0], 2)
        self.assertNotIn('walkthrough-value', str(review))
        allow = frozenset([review.findings[0].key])
        plan = p.prepare(folder, 'Initial', opts, approved=allow)
        self.assertIsInstance(plan, Plan)
        self.assertTrue(plan.warnings)
        path.write_text('Another example\n' + 'password' + ' = ' + '"different-example"\n')
        self.assertIsInstance(p.prepare(folder, 'Initial', opts, approved=allow), FalsePositiveReview)
        path.write_text('ghp_' + 'B' * 36 + '\n')
        with self.assertRaises(Problem):
            p.prepare(folder, 'Initial', opts, approved=allow)
