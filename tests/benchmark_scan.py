"""Repeatable 54-local-clone benchmark. Supply the v1.1 core.py as the baseline."""
import importlib.util
import statistics
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

from repodesk import core
from test_workflows import git


def load_base(file):
    spec = importlib.util.spec_from_file_location('repodesk_baseline', file)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def main(baseline):
    old = load_base(baseline)
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        start = root / 'source'
        start.mkdir()
        git(start, 'init', '-b', 'main')
        git(start, 'config', 'user.name', 'Benchmark fixture')
        git(start, 'config', 'user.email', 'fixture@example.invalid')
        (start / 'README.txt').write_text('Benchmark fixture\n')
        git(start, 'add', '.')
        git(start, 'commit', '-m', 'Initial')
        remote = root / 'remote.git'
        git(root, 'clone', '--bare', str(start), str(remote))
        scope = root / 'projects'
        scope.mkdir()
        for n in range(54):
            git(root, 'clone', str(remote), str(scope / f'project-{n:02}'))
        for latency in [0, 0.12]:
            print(f'Latency added per fetch: {latency:.2f}s')
            for module, name in [(old, 'v1.1'), (core, 'v1.2')]:
                manager = module.Manager(module.Store(root / name), lambda url: 'fixture/project' if url == str(remote) else None)
                times = []
                first = []
                real = module.Git.call
                def simulated(g, *args, **kwargs):
                    if 'fetch' in args and latency:
                        time.sleep(latency)
                    return real(g, *args, **kwargs)
                for _ in range(3):
                    for path in scope.iterdir():
                        if git(path, 'show-ref', '--verify', 'refs/repodesk/remotes/origin/main', check=False):
                            git(path, 'update-ref', '-d', 'refs/repodesk/remotes/origin/main')
                    t0 = time.perf_counter()
                    with patch.object(module.Git, 'call', simulated):
                        if module is core:
                            def event(phase, n, total, p):
                                if phase == 'local' and n == 1:
                                    first.append(time.perf_counter() - t0)
                            rows = manager.scan(scope, events=event)
                        else:
                            rows = manager.scan(scope)
                            first.append(time.perf_counter() - t0)
                    times.append(time.perf_counter() - t0)
                    assert len(rows) == 54 and all(p.kind == 'github' and not p.issue for p in rows)
                print(f'{name} median total {statistics.median(times):.3f}s; first visible row {statistics.median(first):.3f}s; runs: {times}')


if __name__ == '__main__':
    main(sys.argv[1])
