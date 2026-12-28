"""Capture the real Qt windows populated by throwaway local Git repositories."""
import argparse
import tempfile
import zipfile
from pathlib import Path

from repodesk.gui import Window, make_app
from repodesk.publish import NewRepo
from test_workflows import Local, git


def save(app, widget, dest):
    widget.show()
    app.processEvents()
    assert widget.grab().save(str(dest)), f'Failed to save {dest}'
    widget.hide()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('destination', type=Path)
    out = parser.parse_args().destination
    out.mkdir(exist_ok=True, parents=True)
    app = make_app()
    with tempfile.TemporaryDirectory(prefix='rd-demo-') as tmp:
        f = Local(Path(tmp))
        _, remote, desktop = f.model('Study-Notes')
        f.push(remote, 'docs/guide.md', '# دليل الاستخدام\nترتيب تعليمات التشغيل.\n')
        f.push(remote, 'README.md', '# Study Notes\nمصدر تجريبي.\n')
        _, remote_conflict, desktop_conflict = f.model('Task-Board')
        f.push(remote_conflict, 'base.txt', 'Edit from the remote repository\n')
        (desktop_conflict / 'base.txt').write_text('Local edit on this computer\n')
        _, _, ahead = f.model('Photo-Index')
        f.commit(ahead, 'guide.txt', 'Sample guide', 'Add photo index guide')
        _, _, _ = f.model('Workshop-Tools')
        local = f.root / 'Daily-Notes'
        local.mkdir()
        (local / 'README.md').write_text('# Daily Notes\n')
        (f.root / 'ملفات تجريبية').mkdir()
        window = Window(f.store, manager=f.manager, autostart=False)
        window.root = f.root
        window.root_text.setText('D:\\Programming  (مثال تجريبي)')
        window.show()
        items = f.manager.scan(f.root)
        window.render(items)
        idx = next(i for i, p in enumerate(items) if p.path == desktop)
        window.table.setCurrentCell(idx, 1)
        from PySide6.QtCore import Qt
        window.table.item(idx, 0).setCheckState(Qt.CheckState.Checked)
        save(app, window, out / 'RepoDesk-01-Projects.png')
        window.show()
        p = items[idx]
        d = window.details(p, *f.manager.news(p), run_dialog=False)
        save(app, d, out / 'RepoDesk-02-Whats-new.png')
        pnew = next(p for p in items if p.path == local)
        d = window.new_repo(pnew, 'example-user', run_dialog=False)
        save(app, d, out / 'RepoDesk-03-New-repo.png')
        p = items[next(i for i, p in enumerate(items) if p.path == ahead)]
        (ahead / 'checklist.txt').write_text('Third item\n')
        with zipfile.ZipFile(ahead / 'resources.zip', 'w', compression=zipfile.ZIP_DEFLATED) as z:
            z.writestr('notes.txt', 'Example resources')
        plan = window.publisher.prepare(p.path, 'Add sample checklist')
        d = window.review_publish(plan, run_dialog=False)
        save(app, d, out / 'RepoDesk-04-Push-review.png')
        print('Rendered:', sorted(x.name for x in out.glob('RepoDesk-*.png')))


if __name__ == '__main__':
    main()
