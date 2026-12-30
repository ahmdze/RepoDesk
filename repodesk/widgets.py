"""عناصر واجهة مشتركة: ثوابت وجداول وحوارات ومساعدات عرض."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, QTimer, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QFormLayout,
                              QFrame, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMessageBox,
                              QPlainTextEdit, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout)

from .core import safe
from .i18n import is_rtl, language, t


RTL = Qt.LayoutDirection.RightToLeft
LTR = Qt.LayoutDirection.LeftToRight
RIGHT = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignAbsolute
CENTER = Qt.AlignmentFlag.AlignCenter
PATH_ROLE = Qt.ItemDataRole.UserRole
SORT_ROLE = Qt.ItemDataRole.UserRole + 1


class SortItem(QTableWidgetItem):
    def __lt__(self, other):
        a, b = self.data(SORT_ROLE), other.data(SORT_ROLE)
        if isinstance(a, int) and isinstance(b, int):
            return a < b
        return self.text().casefold() < other.text().casefold()


class CheckItem(SortItem):
    def __lt__(self, other):
        return self.checkState().value < other.checkState().value



# اتجاه بداية النص حسب اللغة الحالية: يمين للعربية ويسار للإنجليزية.
def start_align():
    side = Qt.AlignmentFlag.AlignRight if is_rtl() else Qt.AlignmentFlag.AlignLeft
    return side | Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignAbsolute


def label(text, name='', wrap=False):
    out = QLabel(text)
    out.setTextFormat(Qt.TextFormat.PlainText)
    out.setObjectName(name)
    out.setWordWrap(wrap)
    out.setAlignment(start_align())
    return out


def button(text, fn, primary=False, tip=''):
    b = QPushButton(text)
    b.setAutoDefault(False)
    b.clicked.connect(fn)
    b.setToolTip(tip or text)
    if primary:
        b.setObjectName('primary')
    return b


def textbox(lines):
    t = QPlainTextEdit()
    t.setReadOnly(True)
    t.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
    t.setPlainText(safe('\n'.join(str(x) for x in lines)))
    return t


def list_table(headers, rows, empty=None):
    empty = t('common.no_items') if empty is None else empty
    table = QTableWidget(len(rows), len(headers))
    table.setHorizontalHeaderLabels(headers)
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setAlternatingRowColors(True)
    table.setWordWrap(True)
    table.setShowGrid(True)
    table.verticalHeader().setVisible(False)
    head = table.horizontalHeader()
    for i in range(len(headers) - 1):
        head.setSectionResizeMode(i, QHeaderView.ResizeMode.Interactive)
        table.setColumnWidth(i, (96, 165, 170)[min(i, 2)])
    if len(headers) == 2:
        table.setColumnWidth(0, 260)
    head.setSectionResizeMode(len(headers) - 1, QHeaderView.ResizeMode.Stretch)
    for i, row in enumerate(rows):
        for j, value in enumerate(row):
            cell = SortItem(safe(str(value)))
            cell.setTextAlignment(start_align() if j == len(headers) - 1 else CENTER)
            cell.setToolTip(safe(str(value)))
            table.setItem(i, j, cell)
    if not rows:
        table.setRowCount(1)
        if len(headers) > 1:
            table.setSpan(0, 0, 1, len(headers))
        cell = QTableWidgetItem(empty)
        cell.setTextAlignment(start_align())
        cell.setForeground(QColor('#435E77'))
        table.setItem(0, 0, cell)
    # QTableWidget computes the wrapped height from current column widths.
    table.verticalHeader().setMinimumSectionSize(35)
    resize = QTimer(table)
    resize.setSingleShot(True)
    resize.timeout.connect(table.resizeRowsToContents)
    head.sectionResized.connect(lambda *_: resize.start(40))
    resize.start(0)
    head.setSortIndicator(-1, Qt.SortOrder.AscendingOrder)
    table.setSortingEnabled(True)
    head.setToolTip(t('common.sort_hint'))
    return table


def commit_table(rows, empty):
    rows = [row if not isinstance(row, str) else ('·', '·', '·', row) for row in rows]
    return list_table([t('commit.column_commit'), t('commit.column_author'), t('commit.column_time'), t('commit.column_subject')], rows, empty)


def dialog(parent, title, subtitle, size=(850, 560)):
    d = QDialog(parent)
    d.setLayoutDirection(RTL if is_rtl() else LTR)
    d.setWindowTitle(title)
    d.resize(*size)
    layout = QVBoxLayout(d)
    layout.setContentsMargins(24, 22, 24, 18)
    layout.setSpacing(12)
    layout.addWidget(label(title, 'title'))
    if subtitle:
        layout.addWidget(label(subtitle, 'muted', True))
    return d, layout


def msg(parent, title, text, ask=False):
    box = QMessageBox(parent)
    box.setLayoutDirection(RTL if is_rtl() else LTR)
    box.setWindowTitle(title)
    box.setTextFormat(Qt.TextFormat.PlainText)
    body = safe(str(text))
    if len(body) > 640 or body.count('\n') > 8:
        d, col = dialog(parent, title, '', (790, 500))
        col.addWidget(textbox(body.splitlines()))
        bar = QHBoxLayout()
        if ask:
            bar.addWidget(button(t('common.continue'), d.accept, True))
            bar.addWidget(button(t('common.cancel'), d.reject))
        else:
            bar.addWidget(button(t('common.close'), d.accept))
        col.addLayout(bar)
        return d.exec() == QDialog.DialogCode.Accepted
    box.setText(body)
    if ask:
        go = box.addButton(t('common.continue'), QMessageBox.ButtonRole.AcceptRole)
        cancel = box.addButton(t('common.cancel'), QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(cancel)
        box.setEscapeButton(cancel)
        box.exec()
        return box.clickedButton() == go
    box.addButton(t('common.close'), QMessageBox.ButtonRole.AcceptRole)
    box.exec()
    return False


def field(value='', *, ltr=False, maxlen=32767):
    line = QLineEdit(value)
    if ltr:
        line.setLayoutDirection(LTR)
        line.setAlignment(Qt.AlignmentFlag.AlignLeft)
    line.setMaxLength(maxlen)
    line.setClearButtonEnabled(True)
    return line


class Signals(QObject):
    success = Signal(object)
    failed = Signal(str)
    progress = Signal(object)


class Job(QRunnable):
    def __init__(self, fn):
        super().__init__()
        self.fn = fn
        self.sig = Signals()

    def run(self):
        try:
            result = self.fn(self.sig.progress.emit)
        except Exception as e:
            error = safe(str(e))
            self.sig.failed.emit(error or t('job.error'))
        else:
            self.sig.success.emit(result)


# مفتاح حالة المشروع دون نص، حتى تتبع الحالة اللغة المختارة دائماً.
def status_key(p):
    if p.conflicts:
        return 'conflict'
    if p.issue_title:
        return 'issue_title'
    if p.issue:
        return 'needs_review'
    if p.remote_state == 'pending':
        return 'waiting_github'
    if p.kind == 'git' and p.branch and not p.head:
        return 'no_commit_yet'
    if p.behind and p.ahead:
        return 'needs_merge'
    if p.behind:
        return 'behind'
    if p.ahead:
        return 'unpublished'
    if p.kind == 'github':
        return 'up_to_date'
    return 'local_only'


def status(p):
    return p.issue_title if status_key(p) == 'issue_title' else t('status.' + status_key(p))


def kind_label(kind):
    return t('kind.' + kind)


TINT = {'conflict': '#9A2E40', 'needs_review': '#88500B', 'needs_merge': '#88500B',
        'behind': '#80500B', 'unpublished': '#315C9B', 'up_to_date': '#096B64'}


# يعيد مسار دليل المساعدة بلغة الواجهة الحالية، ويرجع إلى الدليل الآخر إن غاب الملف.
def help_guide_path(root=None):
    base = Path(root) if root is not None else Path(__file__).resolve().parent.parent
    preferred = base / ('README_AR.txt' if language() == 'ar' else 'README_EN.txt')
    other = base / ('README_EN.txt' if language() == 'ar' else 'README_AR.txt')
    return preferred if preferred.is_file() or not other.is_file() else other
