import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from PySide6.QtCore import QEventLoop, QTimer, Qt
from PySide6.QtWidgets import QCheckBox, QPushButton

from repodesk.core import Project, Store
from repodesk.gui import Window, make_app
from repodesk.publish import NewRepo


class UITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = make_app()

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.win = Window(Store(Path(self.temp.name)), autostart=False)
        self.addCleanup(self.win.close)
        self.win.show()

    def test_scan_results_update_only_checked_and_browse(self):
        ready = Project(Path(self.temp.name) / 'Ready', 'github', branch='main', behind=1)
        blocked = Project(Path(self.temp.name) / 'Blocked', 'github', branch='main', behind=1, conflicts=['file'])
        self.win.render([ready, blocked])
        self.win.table.setCurrentCell(0, 1)
        self.assertTrue(self.win.detail_btn.isEnabled())
        self.assertFalse(self.win.update_btn.isEnabled())
        self.win.table.item(0, 0).setCheckState(Qt.CheckState.Checked)
        self.assertTrue(self.win.update_btn.isEnabled())
        self.assertEqual(self.win.checked(), [ready])

    def test_final_public_confirmation_is_off_by_default(self):
        public = NewRepo('test', 'test', False, 'demo', private=False)
        plan = SimpleNamespace(slug='test/demo', branch='main', options=public, files=['README.md'], history=['Initial commit'], warnings=())
        d = self.win.review_publish(plan, run_dialog=False)
        proceed = next(b for b in d.findChildren(QPushButton) if b.text() == 'Create and publish')
        checkbox = d.findChild(QCheckBox)
        self.assertFalse(proceed.isEnabled())
        self.assertIn('public', checkbox.text())
        checkbox.setChecked(True)
        self.assertTrue(proceed.isEnabled())
        checkbox.setChecked(False)
        self.assertFalse(proceed.isEnabled())

    def test_push_warnings_require_acknowledgement_separate_from_push(self):
        plan = SimpleNamespace(slug='test/demo', branch='main', options=None, files=['archive.zip'],
                               history=['Initial commit'], warnings=(('archive.zip', 'Opaque'),))
        d = self.win.review_publish(plan, run_dialog=False)
        go = next(b for b in d.findChildren(QPushButton) if b.text() == 'Publish to GitHub')
        destination, warnings = d.findChildren(QCheckBox)
        destination.setChecked(True)
        self.assertFalse(go.isEnabled())
        warnings.setChecked(True)
        self.assertTrue(go.isEnabled())

    def test_worker_delivers_results_to_gui(self):
        loop = QEventLoop()
        results = []
        def done(data):
            results.append(data)
            loop.quit()
        self.win.work('test', lambda _: 'done', done)
        self.assertTrue(self.win.is_busy)
        QTimer.singleShot(1500, loop.quit)
        loop.exec()
        self.assertEqual(results, ['done'])
        self.assertFalse(self.win.is_busy)

    def test_account_automatically_loads_when_clicked(self):
        from repodesk.publish import AccountProfile
        profile = AccountProfile('demo-user', 'اسم ظاهر', 'Demo', 'Baghdad')
        class FakeHub:
            calls = 0
            def profile(self):
                self.calls += 1
                return profile
        self.win.hub = FakeHub()
        from PySide6.QtWidgets import QDialog, QLabel
        result = []
        def check():
            dialogs = [d for d in self.win.findChildren(QDialog) if d.isVisible()]
            if not dialogs:
                return
            d = dialogs[0]
            labels = [x.text() for x in d.findChildren(QLabel)]
            if any('demo-user' in text for text in labels):
                result.extend(labels)
                d.accept()
        tick = QTimer()
        tick.timeout.connect(check)
        tick.start(15)
        watchdog = QTimer()
        watchdog.setSingleShot(True)
        watchdog.timeout.connect(lambda: [d.reject() for d in self.win.findChildren(QDialog) if d.isVisible()])
        watchdog.start(1500)
        self.win.account_btn.click()
        tick.stop()
        watchdog.stop()
        self.assertEqual(self.win.hub.calls, 1)
        self.assertTrue(any('اسم ظاهر' in text for text in result))

    def test_details_use_tables_and_unreadable_row_has_only_error(self):
        from PySide6.QtWidgets import QPlainTextEdit, QTabWidget, QTableWidget
        p = Project(Path(self.temp.name) / 'Demo', 'github', branch='main', behind=1,
                    local=['notes.txt'], conflicts=['file.txt'])
        d = self.win.details(p, [('a1b2c3', 'محرر', '2026-12-28  23:05', 'A longer title ' * 12)],
                             ['src/main.py'], run_dialog=False)
        tables = d.findChildren(QTableWidget)
        self.assertEqual(len(tables), 4)
        commits = d.findChild(QTabWidget).widget(0)
        self.assertEqual(commits.columnCount(), 4)
        self.assertEqual(commits.item(0, 1).text(), 'محرر')
        self.assertTrue(commits.wordWrap() and commits.showGrid())
        bad = Project(p.path, 'bad', issue='خطأ الملكية وكيف تصلحه', ownership_blocked=True)
        d = self.win.details(bad, [], [], run_dialog=False)
        self.assertIsNone(d.findChild(QTabWidget))
        self.assertEqual(d.findChild(QPlainTextEdit).toPlainText(), bad.issue)
        self.assertTrue(any('Trust this folder' in b.text() for b in d.findChildren(QPushButton)))

    def test_gui_streams_rows_and_cancel_button_stops_remaining(self):
        import time
        root = Path(self.temp.name) / 'Projects'
        root.mkdir()
        for n in range(54):
            (root / f'Sample-{n:02}').mkdir()
        self.win.root = root
        original = self.win.manager.inspect_local
        def slow(path):
            time.sleep(.035)
            return original(path)
        self.win.manager.inspect_local = slow
        loop = QEventLoop()
        samples = []
        def check():
            if not self.win.is_busy:
                loop.quit()
            elif self.win.table.rowCount() > 0 and not samples:
                samples.append((self.win.table.rowCount(), self.win.scan_meter.maximum(), self.win.cancel_btn.isEnabled()))
                self.win.cancel_btn.click()
        tick = QTimer()
        tick.timeout.connect(check)
        tick.start(8)
        self.win.scan()
        QTimer.singleShot(2500, loop.quit)
        loop.exec()
        tick.stop()
        self.assertFalse(self.win.is_busy)
        self.assertEqual(len(samples), 1)
        self.assertTrue(samples[0][0] < 54 and samples[0][1:] == (54, True))
        self.assertIn('Scan stopped', self.win.status_line.text())

    def test_sort_search_filters_preserve_exact_checked_project(self):
        root = Path(self.temp.name)
        one = Project(root / 'Zeta', 'github', branch='main', behind=2)
        two = Project(root / 'Alpha', 'github', branch='main', ahead=5, behind=10)
        plain = Project(root / 'Notes', 'plain')
        broken = Project(root / 'Broken', 'bad', issue='git error')
        self.win.render([one, two, plain, broken])
        self.win.table.item(0, 0).setCheckState(Qt.CheckState.Checked)
        self.win.table.sortItems(1, Qt.SortOrder.AscendingOrder)
        self.assertEqual([self.win.project_at(i).path.name for i in range(4)], ['Alpha', 'Broken', 'Notes', 'Zeta'])
        self.assertEqual(self.win.checked(), [one])
        self.win.table.sortItems(6, Qt.SortOrder.DescendingOrder)
        self.assertEqual([self.win.project_at(i).path.name for i in range(2)], ['Alpha', 'Zeta'])
        self.win.name_filter.setText('Alp')
        self.assertEqual(self.win.filtered_count.text(), '1 of 4')
        self.assertEqual(self.win.select_row(), two)
        self.assertEqual(self.win.checked(), [one])
        self.assertIn('1', self.win.update_btn.toolTip())
        self.win.reset_filters()
        self.win.kind_filter.setCurrentIndex(self.win.kind_filter.findData('bad'))
        self.assertEqual(self.win.select_row(), broken)
        self.win.reset_filters()
        self.win.status_filter.setCurrentIndex(self.win.status_filter.findData('ahead'))
        self.assertEqual(self.win.select_row(), two)
        self.assertEqual(self.win.checked(), [one])
        self.win.reset_filters()
        row = next(i for i in range(4) if self.win.project_at(i) == one)
        self.assertEqual(self.win.table.item(row, 0).checkState(), Qt.CheckState.Checked)

    def test_update_only_touches_and_refreshes_checked_rows(self):
        from unittest.mock import patch
        root = Path(self.temp.name)
        one = Project(root / 'Zulu', 'github', branch='main', behind=2)
        two = Project(root / 'Alpha', 'github', branch='main', behind=4)
        three = Project(root / 'Third', 'github', branch='main', behind=1)
        done_one = Project(one.path, 'github', branch='main')
        done_three = Project(three.path, 'github', branch='main')
        self.win.render([one, two, three])
        original = self.win.table.item(1, 1)
        for row in (0, 2):
            self.win.table.item(row, 0).setCheckState(Qt.CheckState.Checked)
        with patch('repodesk.gui.msg', return_value=True), patch.object(self.win.manager, 'update') as pull, \
                patch.object(self.win.manager, 'inspect', side_effect=[done_one, done_three]) as inspect, \
                patch.object(self.win.manager, 'scan') as scan:
            self.win.update_selected()
            loop = QEventLoop()
            tick = QTimer()
            tick.timeout.connect(lambda: loop.quit() if not self.win.is_busy else None)
            tick.start(10)
            QTimer.singleShot(1500, loop.quit)
            loop.exec()
            tick.stop()
        self.assertEqual([c.args[0] for c in pull.call_args_list], [one.path, three.path])
        self.assertEqual([c.args[0] for c in inspect.call_args_list], [one.path, three.path])
        scan.assert_not_called()
        self.assertIs(original, self.win.table.item(1, 1))
        self.assertEqual(self.win.checked(), [])
        self.assertEqual(self.win.projects_by_path[str(two.path)].behind, 4)

    def test_single_project_refresh_does_not_scan_or_replace_neighbors(self):
        from unittest.mock import patch
        root = Path(self.temp.name)
        one = Project(root / 'First', 'github', branch='main', ahead=2)
        two = Project(root / 'Second', 'github', branch='main', behind=4)
        self.win.render([one, two])
        self.win.table.item(1, 0).setCheckState(Qt.CheckState.Checked)
        second_cell = self.win.table.item(1, 1)
        with patch.object(self.win.manager, 'inspect', return_value=Project(one.path, 'github', branch='main')) as inspect, \
                patch.object(self.win.manager, 'scan') as scan:
            self.win.refresh_project(one.path, fetch=True)
            loop = QEventLoop()
            tick = QTimer()
            tick.timeout.connect(lambda: loop.quit() if not self.win.is_busy else None)
            tick.start(10)
            QTimer.singleShot(1500, loop.quit)
            loop.exec()
            tick.stop()
        inspect.assert_called_once_with(one.path, fetch=True)
        scan.assert_not_called()
        self.assertIs(second_cell, self.win.table.item(1, 1))
        self.assertEqual(self.win.checked(), [two])
