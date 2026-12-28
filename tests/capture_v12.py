"""Visual QA screenshots with seeded sample data, never a live account."""
import argparse
import tempfile
import time
import zipfile
from pathlib import Path

from PySide6.QtCore import QEventLoop, QTimer, Qt
from PySide6.QtWidgets import QDialog, QLabel

from repodesk.core import CommandError, Project, project_error
from repodesk.gui import Window, make_app
from repodesk.publish import AccountProfile, NewRepo
from test_workflows import Local


def grab(widget, location):
    assert widget.grab().save(str(location)), location


def main(out):
    out.mkdir(exist_ok=True, parents=True)
    app = make_app()
    with tempfile.TemporaryDirectory(prefix='rd12-demo-') as tmp:
        f = Local(Path(tmp))
        _, peer, desktop = f.model('Study-Notes')
        f.push(peer, 'README.md', '# Study Notes\nRecord revised notes.\n')
        f.push(peer, 'docs/guide.md', '# دليل الاستخدام\nترتيب تعليمات التشغيل.\n')
        f.commit(peer, 'docs/examples.txt', 'Examples\n', 'رتّب أمثلة التسجيل وخطوات تشغيل المشروع لأول مرة، ووضّح شلون ترجع الإعدادات القديمة إذا احتجت')
        from test_workflows import git
        git(peer, 'push', 'origin', 'main')
        (desktop / 'local-draft.md').write_text('local notes\n')
        _, _, ahead = f.model('Photo-Index')
        f.commit(ahead, 'guide.txt', 'Sample guide', 'Add photo index guide')
        with zipfile.ZipFile(ahead / 'resources.zip', 'w') as z:
            z.writestr('notes.txt', 'Example resources')
        sample = f.root / 'Local-Notes'
        sample.mkdir()
        (sample / 'README.md').write_text('test\n')
        w = Window(f.store, manager=f.manager, autostart=False)
        w.root = f.root
        w.root_text.setText('D:\\Programming  (مثال تجريبي)')
        w.show()
        app.processEvents()
        w.render(f.manager.scan(f.root))
        for i in range(w.table.rowCount()):
            if w.project_at(i).path == desktop:
                w.table.item(i, 0).setCheckState(Qt.CheckState.Checked)
        w.kind_filter.setCurrentIndex(w.kind_filter.findData('github'))
        w.table.sortItems(1, Qt.SortOrder.AscendingOrder)
        app.processEvents()
        grab(w, out / 'RepoDesk-v1.2-Filters.png')
        w.reset_filters()
        p = next(p for p in w.items if p.path == desktop)
        d = w.details(p, *f.manager.news(p), run_dialog=False)
        d.resize(920, 600)
        d.show()
        loop = QEventLoop()
        QTimer.singleShot(150, loop.quit)
        loop.exec()
        grab(d, out / 'RepoDesk-v1.2-Details.png')
        d.close()
        plan = w.publisher.prepare(ahead, 'Add sample checklist')
        d = w.review_publish(plan, run_dialog=False)
        d.show()
        app.processEvents()
        grab(d, out / 'RepoDesk-v1.2-Push-preview.png')
        d.close()
        title, error = project_error(CommandError('fatal: detected dubious ownership in repository at D:/Programming/Demo-Library'))
        bad = Project(Path('D:/Programming/Demo-Library'), kind='bad', issue=error, issue_title=title, ownership_blocked=True)
        d = w.details(bad, [], [], run_dialog=False)
        d.show()
        app.processEvents()
        grab(d, out / 'RepoDesk-v1.2-Ownership.png')
        d.close()
        class MockHub:
            def profile(self):
                return AccountProfile('demo-repodesk', 'حساب تجريبي', 'Demo Studio', 'Baghdad')
        w.hub = MockHub()
        timer = QTimer()
        def capture_account():
            for d in w.findChildren(QDialog):
                if d.isVisible() and any('demo-repodesk' in x.text() for x in d.findChildren(QLabel)):
                    grab(d, out / 'RepoDesk-v1.2-Account.png')
                    d.accept()
        timer.timeout.connect(capture_account)
        timer.start(20)
        w.account()
        timer.stop()
        for n in range(48):
            (f.root / f'Sample-{n + 1:02}').mkdir()
        inspect = f.manager.inspect_local
        def slow(path):
            time.sleep(.065)
            return inspect(path)
        f.manager.inspect_local = slow
        loop = QEventLoop()
        def capture_progress():
            if w.is_busy and 10 <= w.table.rowCount() < 30 and w.scan_panel.isVisible():
                grab(w, out / 'RepoDesk-v1.2-Scan.png')
                timer.stop()
                w.cancel_scan()
            elif not w.is_busy:
                timer.stop()
                loop.quit()
        timer.timeout.disconnect(capture_account)
        timer.timeout.connect(capture_progress)
        w.scan()
        timer.start(20)
        QTimer.singleShot(3000, loop.quit)
        loop.exec()
        w.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('destination', type=Path)
    main(parser.parse_args().destination)
