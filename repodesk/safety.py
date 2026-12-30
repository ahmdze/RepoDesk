from __future__ import annotations

import codecs
import re
from dataclasses import dataclass
from pathlib import PurePosixPath

from .core import Problem
from .i18n import t

MIB = 1024 * 1024
LARGE_BLOB = 10 * MIB
GITHUB_WARN_BLOB = 50 * MIB
GITHUB_MAX_BLOB = 100 * MIB
RULES = (
    ('safety.private_key', re.compile(rb'-----BE' rb'GIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----|PuTTY-User-' rb'Key-File:', re.I)),
    ('safety.github_token', re.compile(rb'\b(?:gh[pousr]_[A-Za-z0-9_]{12,}|github_pat_[A-Za-z0-9_]{12,})\b')),
    ('safety.service_token', re.compile(rb'\b(?:AKIA[A-Z0-9]{16}|ASIA[A-Z0-9]{16}|AIza[\w-]{35}|xox[baprs]-[\w-]{10,}|sk-(?:proj-|live_)?[A-Za-z0-9_-]{20,}|rk_live_[A-Za-z0-9]{16,})\b')),
    ('safety.session_token', re.compile(rb'\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{10,}\b')),
    ('safety.url_with_credentials', re.compile(rb'\b(?:https?|postgres(?:ql)?|mysql|mongodb(?:\+srv)?|redis|amqp)://[^\s:/@]{1,160}:[^\s/@]{1,160}@', re.I)),
)
ASSIGNMENT = re.compile(rb'''(?ix)\b[\w.-]{0,64}(?:password|passwd|secret|token|api[-_ ]?key|client[-_ ]?secret)\b["']?\s{0,16}[:=]\s{0,16}(?:["']\s{0,8}(?!example|placeholder|changeme|your[-_]|dummy|\$|<|\{)[^\s"']{5,150}["']|(?!example|placeholder|changeme|your[-_]|dummy|true\b|false\b|null\b|none\b)[A-Za-z0-9_-]{8,150}(?=\s*(?:$|[#\r\n])))''')
DATABASE_TEXT = re.compile(rb'(?im)^[ \t]{0,20}(?:--[ \t]*(?:MySQL dump|MariaDB dump|PostgreSQL database dump|SQLite dump)|COPY[ \t]+[^\n]{1,200}[ \t]+FROM[ \t]+stdin\b)')
SQL_INSERT = re.compile(rb'(?im)^[ \t]{0,20}INSERT[ \t]+INTO\b')
DB_SUFFIX = {'.db', '.db3', '.s3db', '.sqlite', '.sqlite3', '.sqlite-wal', '.sqlite-shm', '.mdb', '.accdb',
             '.dump', '.bak', '.dbf', '.rdb', '.duckdb', '.kdbx', '.bson', '.ndf', '.mdf', '.ldf', '.realm'}
KEY_SUFFIX = {'.pem', '.key', '.p12', '.pfx', '.jks', '.keystore', '.ppk', '.gpg'}
ENV_CONFIG = {'.npmrc', '.pypirc', '.netrc', '_netrc', '.git-credentials', '.gitconfig', '.htpasswd', 'id_rsa',
              'id_ed25519', 'credentials.json', 'secrets.json', 'service-account.json', 'token.json', '.gitmodules'}
ARCHIVE = {'.zip', '.7z', '.rar', '.gz', '.bz2', '.xz', '.tar', '.jar', '.apk', '.whl', '.docx', '.xlsx', '.pptx',
           '.pdf', '.iso', '.msi', '.exe', '.dll', '.pyd', '.bin', '.dmg', '.deb', '.rpm'}
DATABASE_SIGNATURES = (b'SQLite format 3\0', b'PGDMP', b'\x00\x01\x00\x00Standard Jet DB',
                       b'\x00\x01\x00\x00Standard ACE DB', b'\x03\xd9\xa2\x9a\x67\xfb\x4b\xb5')
ASSET_SIGNATURES = ((b'\x89PNG\r\n\x1a\n', {'.png'}), (b'\xff\xd8\xff', {'.jpg', '.jpeg', '.jpe'}),
                    (b'GIF8', {'.gif'}), (b'\x00\x00\x01\x00', {'.ico'}), (b'\x00\x00\x02\x00', {'.cur'}),
                    (b'OTTO', {'.otf'}), (b'\x00\x01\x00\x00', {'.ttf'}), (b'ttcf', {'.ttc'}),
                    (b'wOFF', {'.woff'}), (b'wOF2', {'.woff2'}), (b'RIFF', {'.webp', '.wav', '.avi'}),
                    (b'fLaC', {'.flac'}), (b'ID3', {'.mp3'}), (b'OggS', {'.ogg', '.ogv', '.opus'}))


CACHE_FOLDERS = ('__pycache__', '.venv', '.pytest_cache', '.mypy_cache', '.ruff_cache')
CACHE_FILES = ('*.py[co]', '.DS_Store', 'Thumbs.db')
IGNORE_PROPOSAL = '\n'.join([*(x + '/' for x in CACHE_FOLDERS), *CACHE_FILES, ''])
CACHE_EXCLUSIONS = tuple(f':(glob,icase,exclude)**/{x}/**' for x in CACHE_FOLDERS) + tuple(
    f':(glob,icase,exclude)**/{x}' for x in CACHE_FILES)


@dataclass(frozen=True)
class AmbiguousFinding:
    path: str
    oid: str
    locations: tuple[tuple[int, str], ...]

    @property
    def key(self):
        return self.path, self.oid


def generated_cache(path):
    return (any(piece in CACHE_FOLDERS for piece in path.parts[:-1]) or
            path.suffix in {'.pyc', '.pyo'} or path.name in {'.ds_store', 'thumbs.db'})


def filename_reason(name, mode):
    path = PurePosixPath(name.lower())
    if generated_cache(path):
        return t('safety.cache_file')
    if mode == '160000' or path.name == '.gitmodules':
        return t('safety.submodule')
    if path.name.startswith('.env') and path.name not in {'.env.example', '.env.sample', '.env.template'}:
        return t('safety.env_file')
    if path.suffix in DB_SUFFIX or re.search(r'\.(?:db|sqlite3?)-(?:journal|wal|shm)$', path.name):
        return t('safety.database_file')
    if path.suffix in KEY_SUFFIX or path.name in ENV_CONFIG or (set(path.parts[:-1]) & {'secrets', '.ssh', '.aws'}
                                                            and path.name != 'readme.md'):
        return t('safety.key_file')
    return ''


def text_data(data):
    # ASCII credential keywords survive unchanged in UTF-8 and Windows-1256. Decode BOM text too.
    if data.startswith((codecs.BOM_UTF32_LE, codecs.BOM_UTF32_BE)):
        encoding = 'utf-32'
    elif data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        encoding = 'utf-16'
    else:
        encoding = ''
    if encoding:
        try:
            return data.decode(encoding).encode('utf-8')
        except UnicodeError:
            return None
    # At least these single byte controls point to binary, not ANSI Arabic text.
    if re.search(rb'[\x00-\x08\x0b\x0e-\x1f]', data):
        return None
    try:
        data.decode('utf-8-sig')
        return data
    except UnicodeError:
        try:
            return data.decode('cp1256').encode('utf-8')
        except UnicodeError:
            return None


def content_scan(data):
    if data.startswith(DATABASE_SIGNATURES) or re.match(rb'^REDIS[0-9]{4}', data) or data[8:12] == b'DUCK':
        return t('safety.database_content'), False
    plain = text_data(data)
    # Raw byte matching finds recognisable tokens even in binary metadata and most legacy encodings.
    pattern_data = data if plain is None else plain
    for label, regex in RULES:
        if regex.search(pattern_data):
            return t(label), plain is not None
    if plain is not None and DATABASE_TEXT.search(plain):
        return t('safety.database_dump'), True
    if plain is not None and ASSIGNMENT.search(plain):
        return t('safety.credentials_in_file'), True
    return '', plain is not None


def content_reason(data):
    return content_scan(data)[0]


def warning_for(name, mode, data, is_text):
    suffix = PurePosixPath(name.lower()).suffix
    if mode == '120000':
        return t('safety.symlink')
    if suffix == '.sql' and sum(1 for _ in SQL_INSERT.finditer(data)) >= 25:
        return t('safety.sql_inserts')
    if data.startswith(b'version https://git-lfs.github.com/spec/'):
        return t('safety.lfs_pointer')
    if suffix in ARCHIVE or data.startswith((b'PK\x03\x04', b'\x1f\x8b', b'7z\xbc\xaf\x27\x1c', b'%PDF-', b'Rar!', b'MZ')):
        return t('safety.archive')
    if not is_text and not any(suffix in exts and data.startswith(magic) for magic, exts in ASSET_SIGNATURES):
        return t('safety.unknown_format')
    return ''


def parse_diff(entries):
    it = iter(entries)
    for header in it:
        if not header.startswith(':'):
            continue
        _, mode, _, oid, status = header[1:].split()
        name = next(it)
        if not status.startswith('D'):
            yield name, mode, oid


def scan_history(g, head, exclude='', *, paths_seen=None, ambiguous=None, approved=frozenset()):
    pending = g.text('rev-list', '--max-count=2001', head, *(['^' + exclude] if exclude else [])).splitlines()
    if len(pending) > 2000:
        raise Problem(t('safety.history_too_large'))
    baseline = {}
    if exclude:
        for line in g.paths('ls-tree', '-r', '-z', exclude):
            meta, _, name = line.partition('\t')
            baseline[name] = tuple(meta.split()[::2])
    entries = set()
    reports, warnings = set(), set()
    for oid in pending:
        reason = content_reason(g.call('show', '-s', '--format=%B', oid).stdout)
        if reason:
            reports.add((oid[:12], t('safety.commit_message_reason', reason=reason)))
        raw = g.paths('diff-tree', '-r', '-m', '--raw', '--no-renames', '--no-abbrev', '--root', '--no-commit-id', '-z', oid)
        for name, mode, blob in parse_diff(raw):
            if baseline.get(name) != (mode, blob):
                if paths_seen is not None:
                    paths_seen.add(name)
                entries.add((name, mode, blob))
        if len(entries) > 25000:
            raise Problem(t('safety.too_many_files'))
    checks = {}
    for name, mode, oid in sorted(entries):
        reason = filename_reason(name, mode)
        if reason:
            reports.add((name, reason))
        else:
            checks.setdefault(oid, []).append((name, mode))
    if checks:
        oids = '\n'.join(checks).encode('ascii') + b'\n'
        meta = g.call('cat-file', '--batch-check', data=oids).stdout.decode('ascii').splitlines()
        if len(meta) != len(checks):
            raise Problem(t('safety.scan_incomplete'))
        chunks, size = [], 0

        def scan_blob(oid, n, data):
            reason, is_text = content_scan(data)
            matches = ()
            too_many = False
            if reason == t('safety.credentials_in_file') and ambiguous is not None:
                plain = text_data(data)
                numbered = []
                for hit in ASSIGNMENT.finditer(plain):
                    if len(numbered) >= 20:
                        too_many = True
                        break
                    position = hit.start()
                    number = plain.count(b'\n', 0, position) + 1
                    fragment = re.split(rb'[:=]', hit.group(), maxsplit=1)[0].decode('utf-8', 'replace').strip()
                    numbered.append((number, t('safety.hidden_value', fragment=fragment)))
                matches = tuple(numbered)
            for name, mode in checks[oid]:
                if matches and not too_many and mode != '120000':
                    finding = AmbiguousFinding(name, oid, matches)
                    if finding.key not in approved:
                        ambiguous.append(finding)
                    else:
                        warnings.add((name, t('safety.exception_this_version', oid=oid[:12],
                                      lines=', '.join(str(line) for line, _ in matches))))
                elif reason:
                    reports.add((name, reason))
                    continue
                warning = warning_for(name, mode, data, is_text)
                if warning:
                    warnings.add((name, warning))
                if n > GITHUB_WARN_BLOB:
                    warnings.add((name, t('safety.over_github_warn', size=f'{n / MIB:.1f}')))
                elif n >= LARGE_BLOB:
                    warnings.add((name, t('safety.large_file', size=f'{n / MIB:.1f}')))

        def flush():
            if not chunks:
                return
            query = ('\n'.join(oid for oid, _ in chunks) + '\n').encode('ascii')
            buffer = g.call('cat-file', '--batch', data=query).stdout
            pos = 0
            for oid, n in chunks:
                end = buffer.index(b'\n', pos)
                if buffer[pos:end].split() != [oid.encode('ascii'), b'blob', str(n).encode('ascii')]:
                    raise Problem(t('safety.scan_incomplete'))
                pos = end + 1
                scan_blob(oid, n, buffer[pos:pos+n])
                pos += n + 1
            if pos != len(buffer):
                raise Problem(t('safety.scan_incomplete'))
            chunks.clear()

        for expected, line in zip(checks, meta):
            parts = line.split()
            if len(parts) != 3 or parts[0] != expected or parts[1] != 'blob':
                raise Problem(t('safety.file_scan_incomplete'))
            oid, n = parts[0], int(parts[2])
            if n > GITHUB_MAX_BLOB:
                reports.update((name, t('safety.over_github_max', size=f'{n / MIB:.1f}')) for name, _ in checks[oid])
                continue
            if n > 8 * MIB:
                flush()
                size = 0
                data = g.call('cat-file', 'blob', oid, timeout=120).stdout
                if len(data) != n:
                    raise Problem(t('safety.scan_incomplete'))
                scan_blob(oid, n, data)
                del data
                continue
            if size + n > 8 * MIB or len(chunks) >= 512:
                flush()
                size = 0
            chunks.append((oid, n))
            size += n
        flush()
    return sorted(reports), sorted(warnings)
