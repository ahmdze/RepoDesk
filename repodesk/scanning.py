"""Bounded, two-phase scan. The UI sees local rows before remote requests start."""
from concurrent.futures import FIRST_COMPLETED, CancelledError, ThreadPoolExecutor, wait
from pathlib import Path
from threading import Event, Lock

from .core import SCAN_CANCEL, Problem, Project, is_link, project_error

PROJECT_FILES = {'start.bat', 'package.json', 'pyproject.toml', 'requirements.txt',
                 'setup.py', 'pubspec.yaml', 'cargo.toml', 'go.mod', 'pom.xml',
                 'build.gradle', 'build.gradle.kts', 'cmakelists.txt', 'composer.json',
                 'gemfile', 'makefile', 'dockerfile', 'project.godot'}
PROJECT_SUFFIXES = {'.sln', '.slnx', '.csproj', '.vbproj', '.fsproj', '.xcodeproj', '.uproject'}


def folders(root: Path, mode: str):
    if is_link(root) or not root.is_dir():
        raise Problem('المجلد مفقود أو رابط لمجلد ثاني. اختار المسار الحقيقي.')
    if mode == 'single':
        return [root]
    entries = list(root.iterdir())
    children = sorted((p for p in entries if not p.name.startswith('.') and
                       not is_link(p) and p.is_dir()), key=lambda p: (p.name.casefold(), p.name))
    if mode == 'auto' and (not children or any(
            p.name.casefold() == '.git' or
            (p.name.casefold() in PROJECT_FILES and p.is_file()) or
            p.suffix.casefold() in PROJECT_SUFFIXES for p in entries)):
        return [root]
    return children


def concurrent_phase(items, task, limit, cancel):
    """No queued backlog; on cancel, stop submitting and drain only active work."""
    source = iter(items)
    pending = set()
    def in_context(item):
        token = SCAN_CANCEL.set(cancel)
        try:
            return task(item)
        except CancelledError:
            return None
        finally:
            SCAN_CANCEL.reset(token)
    with ThreadPoolExecutor(max_workers=limit) as pool:
        def schedule():
            while len(pending) < limit and not cancel.is_set():
                item = next(source, None)
                if item is None:
                    break
                pending.add(pool.submit(in_context, item))
        schedule()
        while pending:
            done, pending = wait(pending, return_when=FIRST_COMPLETED)
            for fut in done:
                result = fut.result()
                if result is not None:
                    yield result
            schedule()


def scan_projects(manager, root, *, mode='auto', events=None, cancel=None):
    emit = events or (lambda *_: None)
    cancel = cancel or Event()
    paths = folders(root, mode)
    rows = {}

    def local(path):
        if cancel.is_set():
            return None
        try:
            return manager.inspect_local(path)
        except (OSError, Problem) as e:
            title, detail = project_error(e)
            return Project(path, 'bad', issue=detail, issue_title=title)

    emit('local', 0, len(paths), None)
    for n, p in enumerate(concurrent_phase(paths, local, 6, cancel), 1):
        rows[p.path] = p
        emit('local', n, len(paths), p)
    remote_rows = [rows[path] for path in paths if path in rows and rows[path].remote_state == 'pending']
    if remote_rows and not cancel.is_set():
        # Linked worktrees can share refs. Never fetch those in parallel.
        locks = {p.common_dir: Lock() for p in remote_rows}

        def remote(p):
            with locks[p.common_dir]:
                if cancel.is_set():
                    return None
                return manager.inspect_remote(p, timeout=20)

        emit('remote', 0, len(remote_rows), None)
        for n, p in enumerate(concurrent_phase(remote_rows, remote, 4, cancel), 1):
            rows[p.path] = p
            emit('remote', n, len(remote_rows), p)
    return [rows[path] for path in paths if path in rows]
