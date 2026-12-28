from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from threading import Event

from PySide6.QtCore import QObject, QRunnable, QThreadPool, QTimer, Qt, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFont, QFontDatabase
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QComboBox, QDialog,
                              QFileDialog, QFormLayout, QFrame, QGridLayout, QHBoxLayout, QHeaderView,
                              QInputDialog, QLabel, QLineEdit, QMainWindow, QMessageBox, QPlainTextEdit,
                              QProgressBar, QPushButton, QScrollArea, QTabWidget, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from .core import Manager, Problem, Store, is_link, safe
from .publish import FalsePositiveReview, Hub, NewRepo, Publisher, clone_repo
from .safety import IGNORE_PROPOSAL
from .style import STYLE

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



def label(text, name='', wrap=False):
    out = QLabel(text)
    out.setTextFormat(Qt.TextFormat.PlainText)
    out.setObjectName(name)
    out.setWordWrap(wrap)
    out.setAlignment(RIGHT)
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


def list_table(headers, rows, empty='ماكو عناصر.'):
    t = QTableWidget(len(rows), len(headers))
    t.setHorizontalHeaderLabels(headers)
    t.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    t.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    t.setAlternatingRowColors(True)
    t.setWordWrap(True)
    t.setShowGrid(True)
    t.verticalHeader().setVisible(False)
    head = t.horizontalHeader()
    for i in range(len(headers) - 1):
        head.setSectionResizeMode(i, QHeaderView.ResizeMode.Interactive)
        t.setColumnWidth(i, (96, 165, 170)[min(i, 2)])
    if len(headers) == 2:
        t.setColumnWidth(0, 260)
    head.setSectionResizeMode(len(headers) - 1, QHeaderView.ResizeMode.Stretch)
    for i, row in enumerate(rows):
        for j, value in enumerate(row):
            cell = SortItem(safe(str(value)))
            cell.setTextAlignment(RIGHT if j == len(headers) - 1 else CENTER)
            cell.setToolTip(safe(str(value)))
            t.setItem(i, j, cell)
    if not rows:
        t.setRowCount(1)
        if len(headers) > 1:
            t.setSpan(0, 0, 1, len(headers))
        cell = QTableWidgetItem(empty)
        cell.setTextAlignment(RIGHT)
        cell.setForeground(QColor('#435E77'))
        t.setItem(0, 0, cell)
    # QTableWidget computes the wrapped height from current column widths.
    t.verticalHeader().setMinimumSectionSize(35)
    resize = QTimer(t)
    resize.setSingleShot(True)
    resize.timeout.connect(t.resizeRowsToContents)
    head.sectionResized.connect(lambda *_: resize.start(40))
    resize.start(0)
    head.setSortIndicator(-1, Qt.SortOrder.AscendingOrder)
    t.setSortingEnabled(True)
    head.setToolTip('اضغط على اسم العمود حتى ترتّب الجدول.')
    return t


def commit_table(rows, empty):
    rows = [row if not isinstance(row, str) else ('·', '·', '·', row) for row in rows]
    return list_table(['الـ commit', 'صاحب التغيير', 'التاريخ والوقت (محلي)', 'الوصف'], rows, empty)


def dialog(parent, title, subtitle, size=(850, 560)):
    d = QDialog(parent)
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
    box.setWindowTitle(title)
    box.setTextFormat(Qt.TextFormat.PlainText)
    body = safe(str(text))
    if len(body) > 640 or body.count('\n') > 8:
        d, col = dialog(parent, title, '', (790, 500))
        col.addWidget(textbox(body.splitlines()))
        bar = QHBoxLayout()
        if ask:
            bar.addWidget(button('متابعة', d.accept, True))
            bar.addWidget(button('إلغاء', d.reject))
        else:
            bar.addWidget(button('إغلاق', d.accept))
        col.addLayout(bar)
        return d.exec() == QDialog.DialogCode.Accepted
    box.setText(body)
    if ask:
        go = box.addButton('متابعة', QMessageBox.ButtonRole.AcceptRole)
        cancel = box.addButton('إلغاء', QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(cancel)
        box.setEscapeButton(cancel)
        box.exec()
        return box.clickedButton() == go
    box.addButton('إغلاق', QMessageBox.ButtonRole.AcceptRole)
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
            self.sig.failed.emit(error or 'صار خطأ أثناء العملية.')
        else:
            self.sig.success.emit(result)


def status(p):
    if p.conflicts:
        return 'تعارض'
    if p.issue_title:
        return p.issue_title
    if p.issue:
        return 'يحتاج مراجعة'
    if p.remote_state == 'pending':
        return 'بانتظار GitHub'
    if p.kind == 'git' and p.branch and not p.head:
        return 'بعده بلا commit'
    if p.behind and p.ahead:
        return 'يحتاج دمج'
    if p.behind:
        return 'متأخر'
    if p.ahead:
        return 'شغل مو مرفوع'
    if p.kind == 'github':
        return 'محدّث'
    return 'محلي فقط'


KIND = {'plain': 'مجلد عادي', 'git': 'Git محلي', 'github': 'GitHub', 'bad': 'غير مقروء'}
TINT = {'تعارض': '#9A2E40', 'يحتاج مراجعة': '#88500B', 'يحتاج دمج': '#88500B',
        'متأخر': '#80500B', 'شغل مو مرفوع': '#315C9B', 'محدّث': '#096B64'}


class Window(QMainWindow):
    def __init__(self, store=None, manager=None, hub=None, autostart=True):
        super().__init__()
        self.setWindowTitle('RepoDesk | دفتر المشاريع')
        self.setMinimumSize(950, 680)
        self.resize(1190, 760)
        self.store = store or Store()
        self.manager = manager or Manager(self.store)
        self.hub = hub or Hub()
        self.publisher = Publisher(self.manager, self.hub)
        self.root = Path(self.store.state['root']) if self.store.state.get('root') else None
        self.items = []
        self.projects_by_path = {}
        self.selected_paths = set()
        self.is_busy = False
        self.scan_cancel = None
        self.full_scan = False
        self.item_indexes = {}
        self.login_process = None
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(1)
        self.build()
        if autostart and self.root and self.root.is_dir():
            QTimer.singleShot(150, self.scan)

    def build(self):
        area = QWidget()
        base = QVBoxLayout(area)
        base.setContentsMargins(30, 19, 30, 19)
        base.setSpacing(8)
        self.setCentralWidget(area)
        top = QHBoxLayout()
        top.addWidget(label('REPO DESK    /    GitHub على حاسوبك', 'eyebrow'))
        top.addStretch()
        top.addWidget(button('المساعدة', self.help))
        self.account_btn = button('حساب GitHub', self.account)
        top.addWidget(self.account_btn)
        base.addLayout(top)
        base.addWidget(label('دفتر المشاريع', 'headline'))
        base.addWidget(label('شوف حالة مشاريعك وحدّث اللي تختاره. الرفع ما يبدأ إلا بعد المعاينة والتأكيد.', 'muted', True))
        picker = QHBoxLayout()
        self.pick = button('اختار مجلد', self.choose, True)
        picker.addWidget(self.pick)
        self.root_text = label(safe(str(self.root)) if self.root else 'بعدك ما اخترت مجلد المشاريع', 'muted')
        self.root_text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        picker.addWidget(self.root_text, 1)
        self.mode = QComboBox()
        for text, value in [('تلقائي', 'auto'), ('المجلد نفسه', 'single'), ('المجلدات اللي بداخله', 'children')]:
            self.mode.addItem(text, value)
        self.mode.setCurrentIndex(max(0, self.mode.findData(self.store.state.get('scan_mode'))))
        self.mode.setToolTip('إذا البرنامج ما ميّز نوع المجلد، اختار «المجلد نفسه» أو «المجلدات اللي بداخله».')
        self.mode.currentIndexChanged.connect(self.mode_changed)
        picker.addWidget(self.mode)
        self.scan_btn = button('أعد الفحص', self.scan, tip='افحص المجلدات المباشرة وجيب آخر حالة من GitHub.')
        picker.addWidget(self.scan_btn)
        base.addLayout(picker)
        cards = QHBoxLayout()
        self.metrics = []
        for title in ('المشاريع', 'متّصلة بـ GitHub', 'بيها تحديثات', 'تعارضات'):
            panel = QFrame()
            panel.setObjectName('card')
            v = QVBoxLayout(panel)
            v.setContentsMargins(16, 3, 16, 5)
            v.setSpacing(1)
            value = label('0', 'metricNumber')
            value.setAlignment(RIGHT)
            self.metrics.append(value)
            v.addWidget(value)
            v.addWidget(label(title, 'muted'))
            cards.addWidget(panel)
        base.addLayout(cards)
        controls = QHBoxLayout()
        controls.addWidget(label('المشاريع المحلية', 'title'))
        controls.addStretch()
        self.github_btn = button('مشاريعي على GitHub', self.browse_remote)
        controls.addWidget(self.github_btn)
        self.log_btn = button('سجل العمليات', self.activity)
        controls.addWidget(self.log_btn)
        base.addLayout(controls)
        filters = QHBoxLayout()
        self.name_filter = field(maxlen=160)
        self.name_filter.setPlaceholderText('ابحث باسم المشروع…')
        self.name_filter.setAccessibleName('ابحث باسم المشروع')
        filters.addWidget(self.name_filter, 1)
        self.kind_filter = QComboBox()
        self.kind_filter.addItem('كل أنواع الربط', '')
        for key in ('github', 'git', 'plain', 'bad'):
            self.kind_filter.addItem(KIND[key], key)
        self.kind_filter.setAccessibleName('نوع الربط')
        filters.addWidget(self.kind_filter)
        self.status_filter = QComboBox()
        for caption, key in [('كل الحالات', ''), ('متأخر', 'behind'), ('شغل مو مرفوع', 'ahead'),
                             ('تعارض', 'conflict'), ('محدّث', 'current'), ('يحتاج مراجعة', 'review')]:
            self.status_filter.addItem(caption, key)
        self.status_filter.setAccessibleName('حالة المشروع')
        filters.addWidget(self.status_filter)
        self.filtered_count = label('0 من 0', 'muted')
        filters.addWidget(self.filtered_count)
        filters.addWidget(button('امسح الفلاتر', self.reset_filters))
        base.addLayout(filters)
        self.table = QTableWidget(0, 8)
        self.table.setHorizontalHeaderLabels(['اختيار', 'المشروع', 'الربط', 'الفرع الحالي', 'الحالة', 'للرفع', 'للسحب', 'ملفات محلية'])
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(35)
        head = self.table.horizontalHeader()
        head.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        head.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        head.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        self.table.itemSelectionChanged.connect(self.refresh_actions)
        self.table.itemChanged.connect(self.checked_changed)
        head.setSortIndicator(-1, Qt.SortOrder.AscendingOrder)
        self.table.setSortingEnabled(True)
        head.setToolTip('اضغط على اسم العمود حتى ترتّب الجدول.')
        for signal in (self.name_filter.textChanged, self.kind_filter.currentIndexChanged,
                       self.status_filter.currentIndexChanged):
            signal.connect(self.apply_filters)
        self.table.cellDoubleClicked.connect(lambda *_: self.show_details())
        self.table.model().layoutChanged.connect(self.apply_filters)
        base.addWidget(self.table, 1)
        # A single row for common actions; rarer actions in Details.
        foot = QHBoxLayout()
        self.update_btn = button('حدّث المختارة', self.update_selected, True)
        self.detail_btn = button('التفاصيل', self.show_details)
        self.open_btn = button('افتح المجلد', self.open_folder)
        self.code_btn = button('VS Code', self.open_editor)
        self.run_btn = button('شغّل المشروع', self.run_project, tip='يشغّل Start.bat بعد ما تأكد المسار.')
        self.action_btn = button('الرفع', self.publish_current)
        for b in (self.update_btn, self.detail_btn, self.action_btn, self.open_btn, self.code_btn, self.run_btn):
            foot.addWidget(b)
        foot.addStretch()
        base.addLayout(foot)
        self.status_line = label('اختار مجلد المشاريع حتى يبدأ الفحص.', 'muted')
        self.status_line.setWordWrap(True)
        base.addWidget(self.status_line)
        self.scan_panel = QWidget()
        scan_bar = QHBoxLayout(self.scan_panel)
        scan_bar.setContentsMargins(0, 0, 0, 0)
        self.scan_meter = QProgressBar()
        self.scan_meter.setLayoutDirection(LTR)
        self.scan_meter.setFormat('\u202A%v / %m\u202C')
        scan_bar.addWidget(self.scan_meter, 1)
        self.cancel_btn = button('أوقف الفحص', self.cancel_scan)
        scan_bar.addWidget(self.cancel_btn)
        base.addWidget(self.scan_panel)
        self.scan_panel.hide()
        self.refresh_actions()

    def closeEvent(self, event):
        if self.scan_cancel is not None:
            self.cancel_scan()
            event.ignore()
        elif self.is_busy:
            msg(self, 'عملية قيد التنفيذ', 'انتظر العملية الحالية تخلص قبل لا تسكّر البرنامج.')
            event.ignore()
        else:
            event.accept()

    def choose(self):
        path = QFileDialog.getExistingDirectory(self, 'اختار مشروع واحد أو مجلد المشاريع', str(self.root or Path.home()))
        if not path:
            return
        self.root = Path(path).absolute()
        self.store.state['root'] = str(self.root)
        self.store.save()
        self.root_text.setText(safe(str(self.root)))
        self.scan()

    def mode_changed(self):
        self.store.state['scan_mode'] = self.mode.currentData()
        self.store.save()
        if self.root:
            self.scan()

    def project_at(self, row):
        cell = self.table.item(row, 1) if row >= 0 else None
        return self.projects_by_path.get(cell.data(PATH_ROLE)) if cell else None

    def select_row(self):
        row = self.table.currentRow()
        return self.project_at(row) if row >= 0 and not self.table.isRowHidden(row) else None

    def checked(self):
        return [p for p in self.items if p.can_update and str(p.path) in self.selected_paths]

    def checked_changed(self, cell):
        if cell.column() != 0:
            return
        project = self.projects_by_path.get(cell.data(PATH_ROLE))
        if project is not None and project.can_update and cell.checkState() == Qt.CheckState.Checked:
            self.selected_paths.add(str(project.path))
        elif project is not None:
            self.selected_paths.discard(str(project.path))
        self.refresh_actions()

    def reset_filters(self):
        self.name_filter.clear()
        self.kind_filter.setCurrentIndex(0)
        self.status_filter.setCurrentIndex(0)

    def matches_filter(self, p):
        name = self.name_filter.text().strip().casefold()
        kind = self.kind_filter.currentData()
        wanted = self.status_filter.currentData()
        return ((not name or name in p.path.name.casefold()) and (not kind or p.kind == kind) and
                (not wanted or {
                    'behind': p.behind > 0 and not p.remote_state,
                    'ahead': p.ahead > 0 and not p.remote_state,
                    'conflict': bool(p.conflicts),
                    'current': status(p) == 'محدّث',
                    'review': bool(p.issue) or p.kind == 'bad',
                }.get(wanted, False)))

    def apply_filters(self, *_):
        first = -1
        visible = 0
        for row in range(self.table.rowCount()):
            p = self.project_at(row)
            show = p is not None and self.matches_filter(p)
            self.table.setRowHidden(row, not show)
            if show:
                if first == -1:
                    first = row
                visible += 1
        self.filtered_count.setText(f'{visible} من {self.table.rowCount()}')
        if first >= 0 and self.select_row() is None:
            self.table.setCurrentCell(first, 1)
        self.refresh_actions()

    def refresh_actions(self, *_):
        p = self.select_row()
        active = not self.is_busy
        self.mode.setEnabled(active)
        checked = self.checked()
        hidden = sum(not self.matches_filter(item) for item in checked)
        self.update_btn.setEnabled(active and bool(checked))
        self.update_btn.setText(f'حدّث المختارة ({len(checked)})' if checked else 'حدّث المختارة')
        self.update_btn.setToolTip(f'المختارة: {len(checked)}، مخفية بالفلاتر: {hidden}. راجع الأسماء قبل التحديث.' if checked else 'حدّث المشاريع اللي أشّرت عليها.')
        self.pick.setEnabled(active)
        self.scan_btn.setEnabled(active and self.root is not None)
        self.github_btn.setEnabled(active and self.root is not None and self.full_scan)
        self.account_btn.setEnabled(active)
        self.log_btn.setEnabled(active)
        self.detail_btn.setEnabled(active and p is not None)
        self.open_btn.setEnabled(active and p is not None)
        self.code_btn.setEnabled(active and p is not None)
        works = p and p.kind != 'bad' and not p.conflicts and (p.kind != 'github' or bool(p.branch))
        self.action_btn.setEnabled(active and bool(works))
        self.action_btn.setText('ارفع مشروع جديد' if p and p.kind in {'git', 'plain'} else 'راجع الرفع')
        self.run_btn.setEnabled(active and bool(p and self.launcher(p)))

    def work(self, title, fn, done, failure=None):
        if self.is_busy:
            return
        self.is_busy = True
        self.refresh_actions()
        self.status_line.setText(title)
        job = self._job = Job(fn)
        job.sig.progress.connect(self.job_progress, Qt.ConnectionType.QueuedConnection)
        # Bound slots on the main application thread, queued explicitly.
        self._done, self._failure = done, failure
        job.sig.success.connect(self.job_ok, Qt.ConnectionType.QueuedConnection)
        job.sig.failed.connect(self.job_fail, Qt.ConnectionType.QueuedConnection)
        self.pool.start(job)

    def job_ok(self, result):
        done = self._done
        self.is_busy = False
        self.refresh_actions()
        done(result)

    def job_fail(self, reason):
        failure = self._failure
        self.is_busy = False
        self.refresh_actions()
        self.status_line.setText('العملية ما اكتملت.')
        if failure:
            failure(reason)
        else:
            msg(self, 'العملية ما اكتملت', reason)

    def job_progress(self, progress):
        if isinstance(progress, str):
            self.status_line.setText(progress)
            return
        phase, done, total, project = progress
        if project is not None:
            self.upsert_rows([project])
        if self.scan_cancel and not self.scan_cancel.is_set():
            title = 'فحص الملفات المحلية' if phase == 'local' else 'التحقق من GitHub'
            self.scan_meter.setRange(0, max(1, total))
            self.scan_meter.setValue(done)
            self.status_line.setText(f'{title}: {done} من {total}')

    def upsert_rows(self, projects, clear_checks=False):
        self.table.blockSignals(True)
        self.table.setSortingEnabled(False)
        real_rows = {str(p.path): i for i in range(self.table.rowCount())
                     if (p := self.project_at(i)) is not None}
        for project in projects:
            key = str(project.path)
            i = self.item_indexes.get(key)
            if i is None:
                self.item_indexes[key] = len(self.items)
                self.items.append(project)
                row = self.table.rowCount()
                self.table.insertRow(row)
                real_rows[key] = row
            else:
                self.items[i] = project
                row = real_rows[key]
            self.projects_by_path[key] = project
            if clear_checks or not project.can_update:
                self.selected_paths.discard(key)
            self.paint_row(row, project)
        self.table.setSortingEnabled(True)
        self.table.blockSignals(False)
        self.apply_filters()
        self.paint_counts()

    def refresh_project(self, path, *, fetch=False, note='تحدّث سطر المشروع.'):
        def done(project):
            self.upsert_rows([project], clear_checks=True)
            self.status_line.setText(note + '  ' + safe(project.path.name))
        self.work('جاري قراءة حالة المشروع…', lambda _: self.manager.inspect(path, fetch=fetch), done)

    def cancel_scan(self):
        if self.scan_cancel is None or self.scan_cancel.is_set():
            return
        self.scan_cancel.set()
        self.cancel_btn.setEnabled(False)
        self.status_line.setText('الفحص دا يوقف. ما راح يبدأ فحص جديد؛ ننتظر طلبات Git الشغّالة تخلص.')

    def scan(self):
        if self.is_busy:
            return
        if self.root is None:
            return
        if not shutil.which('git'):
            msg(self, 'Git غير مثبت', 'ثبّت Git for Windows، وسكّر البرنامج وافتحه من جديد.')
            return
        root, mode, cancel = self.root, self.mode.currentData(), Event()
        self.scan_cancel = cancel
        self.full_scan = False
        self.item_indexes = {}
        self.items = []
        self.projects_by_path = {}
        self.selected_paths.clear()
        self.table.setRowCount(0)
        self.apply_filters()
        self.paint_counts()
        self.scan_meter.setRange(0, 0)
        self.cancel_btn.setEnabled(True)
        self.scan_panel.show()

        def finished(items):
            self.scan_cancel = None
            self.scan_panel.hide()
            self.full_scan = not cancel.is_set()
            self.render(items)
            if cancel.is_set():
                self.status_line.setText(f'توقف الفحص. ظهرت {len(items)} نتيجة جزئية؛ أعد الفحص حتى تكملها.')

        def failed(error):
            self.scan_cancel = None
            self.scan_panel.hide()
            self.refresh_actions()
            msg(self, 'الفحص ما اكتمل', error)

        self.work('جاري قراءة المجلد…', lambda emit: self.manager.scan(
            root, mode=mode, events=lambda *event: emit(event), cancel=cancel), finished, failed)

    def paint_row(self, i, p):
        ck = CheckItem()
        ck.setData(PATH_ROLE, str(p.path))
        if p.can_update and not self.is_busy:
            ck.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsUserCheckable)
            ck.setCheckState(Qt.CheckState.Checked if str(p.path) in self.selected_paths else Qt.CheckState.Unchecked)
        else:
            ck.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            ck.setText('·')
            ck.setTextAlignment(CENTER)
        self.table.setItem(i, 0, ck)
        st = status(p)
        if p.other:
            st += ' • فرع ثاني'
        known = p.kind == 'github' and not p.remote_state and not p.conflicts and (not p.issue or bool(p.tip))
        row = [p.path.name or str(p.path), KIND[p.kind], p.branch or '·', st,
               str(p.ahead) if known else '·', str(p.behind) if known else '·', str(len(p.local)) if p.kind != 'bad' else '·']
        for col, value in enumerate(row, 1):
            cell = SortItem(safe(value))
            if col == 1:
                cell.setData(PATH_ROLE, str(p.path))
            if col in (5, 6, 7):
                cell.setData(SORT_ROLE, int(value) if value != '·' else -1)
            cell.setTextAlignment(RIGHT if col in (1, 4) else CENTER)
            if col == 4:
                cell.setForeground(QColor(TINT.get(status(p), '#88500B' if p.issue else '#435E77')))
                cell.setToolTip(safe(p.issue or ', '.join(p.conflicts) or ', '.join(p.other) or st))
            self.table.setItem(i, col, cell)

    def paint_counts(self):
        counts = (len(self.items), sum(p.kind == 'github' for p in self.items),
                  sum(p.behind > 0 and not p.remote_state for p in self.items),
                  sum(bool(p.conflicts) for p in self.items))
        for metric, count in zip(self.metrics, counts):
            metric.setText(str(count))
        return counts

    def render(self, items):
        prior = self.select_row()
        prior_path = prior.path if prior else None
        self.table.blockSignals(True)
        self.table.setSortingEnabled(False)
        self.items = items
        self.projects_by_path = {str(p.path): p for p in items}
        self.item_indexes = {str(p.path): i for i, p in enumerate(items)}
        self.selected_paths.intersection_update(str(p.path) for p in items if p.can_update)
        self.table.setRowCount(len(items))
        for i, p in enumerate(items):
            self.paint_row(i, p)
        self.table.setSortingEnabled(True)
        self.table.blockSignals(False)
        if prior_path is not None:
            for i in range(self.table.rowCount()):
                if self.project_at(i).path == prior_path:
                    self.table.setCurrentCell(i, 1)
                    break
        self.apply_filters()
        counts = self.paint_counts()
        needs = sum(p.can_update for p in items)
        unknown = sum(bool(p.remote_state or p.kind == 'bad' or
                           (p.kind == 'github' and p.issue and not p.tip)) for p in items)
        summary = f'الفحص خلص. {counts[2]} بيها جديد على GitHub؛ {needs} تگدر تحدّثها من هنا.'
        self.status_line.setText(summary + (f'  {unknown} بدون نتيجة مؤكدة.' if unknown else ''))
        self.refresh_actions()

    def update_selected(self):
        selected = self.checked()
        hidden = sum(not self.matches_filter(p) for p in selected)
        suffix = f' (منها {hidden} مخفية بالفلاتر)' if hidden else ''
        if not selected or not msg(self, 'تحديث المشاريع', f'تحدّث هاي المشاريع{suffix}؟\n\n' + '\n'.join(p.path.name for p in selected), True):
            return
        def update(progress):
            reports, updated = [], []
            for p in selected:
                progress('جاري التحديث: ' + safe(p.path.name))
                try:
                    self.manager.update(p.path, self.manager.update_key(p))
                except (Problem, OSError) as e:
                    reports.append(p.path.name + ': ' + safe(str(e)))
                    updated.append(self.manager.inspect(p.path, fetch=True))
                else:
                    reports.append(p.path.name + ': تم التحديث')
                    updated.append(self.manager.inspect(p.path))
            return reports, updated

        def done(result):
            reports, updated = result
            self.upsert_rows(updated, clear_checks=True)
            self.status_line.setText(f'قرينا حالة {len(updated)} من المشاريع اللي اخترتها فقط.')
            msg(self, 'نتيجة التحديث', '\n\n'.join(reports))

        self.work('جاري التحديث…', update, done)

    def show_details(self):
        p = self.select_row()
        if not p or self.is_busy:
            return
        self.work('جاري فتح التفاصيل…', lambda _: self.manager.news(p), lambda result: self.details(p, *result))

    def details(self, p, commits, files, run_dialog=True):
        subtitle = '' if p.kind == 'bad' else f'{KIND[p.kind]}   |   {p.slug or "محلي"}   |   فرع: {p.branch or "·"}'
        d, col = dialog(self, safe(p.path.name), subtitle)
        summary = status(p) if p.remote_state or p.kind != 'github' else f'{status(p)}     •     {p.behind} للسحب     •     {p.ahead} للرفع'
        col.addWidget(label(summary, 'eyebrow'))
        if p.kind == 'git' and p.branch and not p.head:
            col.addWidget(label('Git متهيّئ، بس ماكو أول commit. ارفع كمشروع جديد حتى تعاين أول commit، أو سوّيه بـ Git إذا تريد.', 'muted', True))
        if p.other:
            col.addWidget(label('فروع ثانية بيها commits أحدث حسب تاريخها: ' + safe(', '.join(p.other[:12])), 'warning', True))
        if p.kind == 'bad':
            col.addWidget(textbox([p.issue]), 1)
            actions = QHBoxLayout()
            if p.ownership_blocked:
                def trust():
                    if msg(d, 'ثقة Git لهذا المجلد فقط',
                           f'مالك هذا المجلد يختلف عن حساب Windows الحالي. وافق فقط إذا تعرف المجلد وتثق بملفات وإعدادات Git مالتَه. '
                           f'راح نضيف هذا المسار وحده إلى إعداد safe.directory لحسابك:\n\n{p.path}', True):
                        d.accept()
                        self.work('جاري إضافة ثقة Git للمجلد…', lambda _: self.manager.trust_directory(p.path),
                                  lambda _: self.refresh_project(p.path, fetch=True))
                actions.addWidget(button('ثق بهذا المجلد فقط', trust, True))
            actions.addStretch()
            actions.addWidget(button('إغلاق', d.reject))
            col.addLayout(actions)
            if run_dialog:
                d.exec()
            return d
        tabs = QTabWidget()
        if p.issue:
            tabs.addTab(textbox([p.issue]), 'سبب المشكلة والحل')
        pending = bool(p.remote_state)
        tabs.addTab(commit_table(commits, 'ما تأكدت حالة GitHub بعد.' if pending else 'ماكو commits جديدة على هذا الفرع.'), f'شنو الجديد ({len(commits)})' if not pending else 'شنو الجديد')
        tabs.addTab(list_table(['مسار الملف'], [(x,) for x in files], 'ما تأكدت حالة GitHub بعد.' if pending else 'ماكو ملفات جاية من GitHub.'), f'ملفات التحديث ({len(files)})' if not pending else 'ملفات التحديث')
        tabs.addTab(list_table(['مسار الملف'], [(x,) for x in p.local], 'ماكو تعديلات محلية ظاهرة.'), f'الشغل المحلي ({len(p.local)})')
        tabs.addTab(list_table(['مسار الملف'], [(x,) for x in p.conflicts], 'ماكو تعارض معروف حسب فحص Git.'), f'التعارضات ({len(p.conflicts)})')
        col.addWidget(tabs, 1)
        actions = QHBoxLayout()
        def undo():
            if msg(d, 'رجوع عن آخر تحديث', 'هذا يرجّع آخر تحديث محلياً فقط. ما يغيّر GitHub. تكمل؟', True):
                d.accept()
                self.work('جاري الرجوع…', lambda _: self.manager.undo(p.path),
                          lambda _: (msg(self, 'تم الرجوع', 'رجّعت آخر تحديث محلياً.'), self.refresh_project(p.path)),
                          lambda error: (msg(self, 'الرجوع ما اكتمل', error), self.refresh_project(p.path)))
        b = button('رجّع آخر تحديث', undo)
        b.setEnabled(self.manager.undo_allowed(p))
        actions.addWidget(b)
        actions.addStretch()
        actions.addWidget(button('إغلاق', d.reject))
        col.addLayout(actions)
        if run_dialog:
            d.exec()
        return d

    def open_folder(self):
        p = self.select_row()
        if p and not QDesktopServices.openUrl(QUrl.fromLocalFile(str(p.path))):
            msg(self, 'فتح المجلد', 'ما گدرت أفتح المجلد.')

    def open_editor(self):
        p = self.select_row()
        if p and not QDesktopServices.openUrl(QUrl('vscode://file' + QUrl.fromLocalFile(str(p.path)).path(QUrl.ComponentFormattingOption.FullyEncoded))):
            msg(self, 'VS Code', 'ما گدرت أفتحه. تأكد VS Code مثبت أو افتح المجلد منه.')

    @staticmethod
    def launcher(p):
        f = p.path / 'Start.bat'
        return f if not is_link(p.path) and f.is_file() and not is_link(f) else None

    def run_project(self):
        p = self.select_row()
        f = self.launcher(p) if p else None
        if not f:
            return
        if os.name != 'nt':
            msg(self, 'تشغيل المشروع', 'تشغيل Start.bat مخصص لويندوز.')
            return
        if msg(self, 'تشغيل مشروع', f'شغّل هذا الملف على حاسوبك؟\n{f}\nشغّله فقط إذا تعرف شيسوي.', True) and self.launcher(p):
            try:
                cmd = Path(os.environ.get('SystemRoot', r'C:\Windows')) / 'System32' / 'cmd.exe'
                subprocess.Popen([str(cmd), '/d', '/c', r'.\Start.bat'], cwd=p.path,
                                 creationflags=subprocess.CREATE_NEW_CONSOLE)
            except OSError as e:
                msg(self, 'ما اشتغل المشروع', e)

    def help(self):
        readme = Path(__file__).resolve().parent.parent / 'README_AR.txt'
        if readme.is_file():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(readme)))
        else:
            msg(self, 'المساعدة', 'اختار مجلد المشاريع. علّم على المشاريع المتأخرة واضغط «حدّث المختارة».')

    def activity(self):
        entries = self.store.activity()
        d, col = dialog(self, 'سجل العمليات', 'آخر 350 محاولة تحديث أو رفع أو رجوع. السجل يبقى على هذا الحاسوب.')
        col.addWidget(textbox([f'{x["time"]}    |    {x["action"]}    |    {x["project"]}    |    {x["result"]}'
                               for x in entries] or ['السجل بعده فارغ.']), 1)
        col.addWidget(button('إغلاق', d.reject))
        d.exec()

    def account(self):
        d, col = dialog(self, 'حساب GitHub', 'الحساب الفعّال على github.com حسب تسجيل دخول GitHub CLI.', (690, 460))
        panel = QFrame()
        panel.setObjectName('card')
        info = QVBoxLayout(panel)
        info.setContentsMargins(16, 10, 16, 12)
        heading = label('جاري جلب تفاصيل الحساب…', 'eyebrow')
        detail = label('', 'muted', True)
        detail.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        info.addWidget(heading)
        info.addWidget(detail)
        col.addWidget(panel)
        use = QCheckBox('خلي البرنامج يستخدم حساب GitHub CLI للروابط HTTPS همين')
        use.setChecked(bool(self.store.state.get('use_gh')))
        col.addWidget(use)
        col.addWidget(label('إذا تحتاج تبدّل الحساب أو تسجّل، افتح تسجيل الدخول الرسمي. استخدم رمز الجهاز على موقع GitHub فقط.', 'muted', True))
        col.addStretch()
        buttons = QHBoxLayout()
        def signin():
            if self.login_process and self.login_process.poll() is None:
                msg(d, 'تسجيل الدخول', 'نافذة تسجيل الدخول مفتوحة. كمّل الخطوات هناك.')
                return
            if os.name != 'nt':
                msg(d, 'تسجيل الدخول', 'بهذا النظام شغّل gh auth login من الطرفية.')
                return
            try:
                self.login_process = self.hub.signin()
                heading.setText('نافذة تسجيل الدخول مفتوحة')
                detail.setText('كمّل الخطوات هناك وبعدها اضغط «حدّث التفاصيل».')
            except (OSError, Problem) as e:
                msg(d, 'تعذّر تسجيل الدخول', e)
        def check():
            if self.is_busy or not d.isVisible():
                return
            heading.setText('جاري جلب تفاصيل الحساب…')
            detail.clear()
            refresh.setEnabled(False)
            sign.setEnabled(False)
            old_status = self.status_line.text()
            def done(profile=None, error=''):
                refresh.setEnabled(True)
                sign.setEnabled(True)
                self.status_line.setText(old_status)
                if error:
                    heading.setText('ما تأكد الحساب')
                    detail.setText(safe(error))
                    return
                heading.setText('الحساب المسجّل')
                lines = [f'اسم المستخدم: {profile.login}', f'الاسم: {profile.name or "ما محدّد"}']
                if profile.company:
                    lines.append(f'الجهة: {profile.company}')
                if profile.location:
                    lines.append(f'الموقع: {profile.location}')
                lines.append(profile.url)
                detail.setText(safe('\n'.join(lines)))
            self.work('جاري التأكد من الحساب…', lambda _: self.hub.profile(), done,
                      lambda error: done(error=error))
        sign = button('افتح تسجيل الدخول', signin)
        refresh = button('حدّث التفاصيل', check, True)
        buttons.addWidget(refresh)
        buttons.addWidget(sign)
        buttons.addStretch()
        buttons.addWidget(button('إغلاق', d.accept))
        col.addLayout(buttons)
        QTimer.singleShot(0, d, check)
        d.exec()
        self.store.state['use_gh'] = use.isChecked()
        self.store.save()

    def browse_remote(self):
        if not self.root:
            return
        def lookup(_):
            return self.hub.user(), self.hub.repos(), self.local_slugs()
        self.work('جاري جلب قائمة مستودعات الحساب…', lookup, lambda found: self.remote_list(*found))

    def local_slugs(self):
        local = {p.slug.casefold() for p in self.items if p.slug}
        # Include all recognised fetch remotes, not only the one used for sync.
        for p in self.items:
            if p.kind != 'github':
                continue
            g = self.manager.git(p.path)
            try:
                for r in g.text('remote').splitlines():
                    if not r.startswith('-'):
                        for url in g.text('remote', 'get-url', '--all', r).splitlines():
                            slug = self.manager.parse_url(url)
                            if slug:
                                local.add(slug.casefold())
            except Problem:
                continue
        return local

    def remote_list(self, user, projects, local):
        missing = [x for x in projects if x['full_name'].casefold() not in local]
        d, col = dialog(self, 'مشاريعك على GitHub', f'الحساب: {safe(user)}   |   هاي المستودعات مو مربوطة بأي مشروع داخل المجلد المختار.')
        t = QTableWidget(len(missing), 4)
        t.setHorizontalHeaderLabels(['المستودع', 'الخصوصية', 'الفرع الافتراضي', 'الوصف'])
        t.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        t.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        t.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        t.verticalHeader().setVisible(False)
        t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        t.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        t.setAlternatingRowColors(True)
        for i, row in enumerate(missing):
            values = [row['full_name'], 'خاص' if row['private'] else 'عام', row.get('default_branch') or '·', row.get('description') or '·']
            for j, v in enumerate(values):
                t.setItem(i, j, QTableWidgetItem(safe(v)))
        col.addWidget(t, 1)
        if not missing:
            col.addWidget(label('ماكو مستودعات مفقودة ضمن الحساب والمجلد الحاليين.', 'muted'))
        bar = QHBoxLayout()
        def clone():
            i = t.currentRow()
            if i < 0:
                return
            slug = missing[i]['full_name']
            folder, yes = QInputDialog.getText(d, 'تنزيل المشروع', 'اسم المجلد الجديد:', text=slug.split('/')[-1])
            root = self.root
            if root and (self.mode.currentData() == 'single' or any(p.path == root for p in self.items)):
                root = root.parent
            if yes and root and msg(d, 'تنزيل المشروع', f'نزّل {slug} داخل:\n{root / folder}', True):
                d.accept()
                def cloned(path):
                    msg(self, 'التنزيل تم', str(path))
                    if root == self.root:
                        self.refresh_project(path, fetch=True)
                    else:
                        self.status_line.setText('التنزيل تم إلى: ' + safe(str(path)))
                self.work('جاري تنزيل المشروع…', lambda _: clone_repo(root, slug, folder), cloned)
        btn = button('نزّل المختار', clone, True)
        btn.setEnabled(bool(missing))
        if missing:
            t.selectRow(0)
        bar.addWidget(btn)
        bar.addStretch()
        bar.addWidget(button('إغلاق', d.reject))
        col.addLayout(bar)
        d.exec()

    def publish_current(self):
        p = self.select_row()
        if not p:
            return
        if p.kind in {'git', 'plain'}:
            self.work('جاري قراءة حساب GitHub…', lambda _: self.hub.user(),
                      lambda user: self.new_repo(p, user),
                      lambda error: msg(self, 'حساب GitHub مطلوب', 'من زر «حساب GitHub» افتح تسجيل الدخول أولاً.\n\n' + error))
            return
        self.work('جاري التحقق من آخر نسخة على GitHub…', lambda _: self.manager.inspect(p.path, fetch=True),
                  self.sync_before_push)

    def sync_before_push(self, p):
        self.upsert_rows([p])
        if p.conflicts or (p.issue and p.issue != 'الفرع الحالي ما إله مقابل على GitHub.'):
            msg(self, 'ما بلشنا الرفع', p.issue or 'التحديث يتعارض ويّا هاي الملفات:\n' + '\n'.join(p.conflicts))
            return
        if p.behind:
            if not msg(self, 'حدّث قبل الرفع', f'فرع {p.branch} بيه {p.behind} commit جديدة على GitHub. '
                       'نسحبها هسه محلياً، وبعدها تشوف معاينة الرفع. ما ينرفع شي بهذه الخطوة.', True):
                self.status_line.setText('الرفع ملغي.')
                return
            def sync(_):
                self.manager.update(p.path, self.manager.update_key(p))
                return self.manager.inspect(p.path)
            def synced(fresh):
                self.upsert_rows([fresh], clear_checks=True)
                self.existing_message(fresh)
            self.work('جاري التحديث قبل الرفع…', sync, synced,
                      lambda error: (msg(self, 'ما بلشنا الرفع', error), self.refresh_project(p.path, fetch=True)))
            return
        self.existing_message(p)

    def existing_message(self, p):
        d, col = dialog(self, 'جهّز الرفع', f'الوجهة: {safe(p.slug)}   |   الفرع الحالي: {safe(p.branch)}', (760, 500))
        col.addWidget(label('البرنامج يراجع الـ commits غير المرفوعة والتعديلات المحلية الظاهرة. راجع القائمة قبل التأكيد.', 'muted', True))
        if not p.tip:
            col.addWidget(label('هذا الفرع ما موجود على GitHub. إذا تأكد الرفع، ينشئ فرع بنفس اسم فرعك الحالي.', 'warning', True))
        col.addWidget(textbox(p.local or ['ماكو ملفات محلية جديدة. ممكن أكو commits تنتظر الرفع.']), 1)
        form = QFormLayout()
        note = field(maxlen=160)
        note.setPlaceholderText('مثلاً: ترتيب شاشة الإعدادات')
        form.addRow('وصف التعديلات الجديدة', note)
        col.addLayout(form)
        row = QHBoxLayout()
        row.addWidget(button('افحص واعرض المعاينة', d.accept, True))
        row.addWidget(button('إلغاء', d.reject))
        col.addLayout(row)
        if d.exec() == QDialog.DialogCode.Accepted:
            self.prepare_publish(p, note.text().strip())
        else:
            self.status_line.setText('الرفع ملغي.')

    def new_repo(self, p, user, run_dialog=True):
        d, col = dialog(self, 'أنشئ مستودع جديد', 'أنت تحدد اسم المستودع ومن يگدر يشوفه. ما ننشئ شي قبل المعاينة والتأكيد.', (790, 615))
        form = QFormLayout()
        form.setVerticalSpacing(5)
        org = QCheckBox('أنشئه ضمن منظمة بدل حسابي الشخصي')
        owner = field(user, ltr=True, maxlen=100)
        owner.setEnabled(False)
        org.toggled.connect(owner.setEnabled)
        name = field(re.sub(r'[^A-Za-z0-9_.-]', '-', p.path.name).strip(' .-'), ltr=True, maxlen=100)
        privacy = QComboBox()
        privacy.addItem('خاص (Private)', True)
        privacy.addItem('عام (Public)', False)
        desc = field(maxlen=350)
        site = field(ltr=True, maxlen=250)
        site.setPlaceholderText('https://')
        branch = field(p.branch or 'main', ltr=True, maxlen=100)
        branch.setEnabled(p.kind == 'plain')
        desc.setPlaceholderText('وصف مختصر يظهر على GitHub')
        note = field('أول رفع للمشروع' if p.kind == 'plain' or p.local else '', maxlen=160)
        note.setPlaceholderText('سطر واحد، إذا أكو تعديلات بعد ما محفوظة')
        issues, wiki = QCheckBox('Issues'), QCheckBox('Wiki')
        issues.setChecked(True)
        flags = QHBoxLayout()
        flags.addWidget(issues)
        flags.addWidget(wiki)
        flags.addStretch()
        for caption, widget in [('وين يننشأ', org), ('المالك', owner), ('اسم المستودع', name),
                                ('الخصوصية', privacy), ('الوصف (اختياري)', desc), ('موقع المشروع (اختياري)', site),
                                ('الفرع المحلي', branch), ('خصائص GitHub', flags), ('وصف الـ commit', note)]:
            form.addRow(caption, widget)
        col.addLayout(form)
        warning = label('خاص: الأشخاص اللي عندهم صلاحية يگدرون يشوفونه.', 'warning', True)
        privacy.currentIndexChanged.connect(lambda i: warning.setText(
            'عام: أي شخص يگدر يشوف وينسخ ملفات وتاريخ الفرع المرفوع.' if i else 'خاص: الأشخاص اللي عندهم صلاحية يگدرون يشوفونه.'))
        col.addWidget(warning)
        add_ignore = QCheckBox('أنشئ ملف .gitignore مقترح للكاش قبل المعاينة')
        if not os.path.lexists(p.path / '.gitignore'):
            ignore_row = QHBoxLayout()
            ignore_row.addWidget(add_ignore)
            ignore_row.addWidget(button('شوف المقترح', lambda: msg(d, 'محتوى ملف .gitignore المقترح', IGNORE_PROPOSAL)))
            col.addLayout(ignore_row)
        if p.kind == 'plain':
            col.addWidget(label('الخطوة الجاية تهيّئ Git محلياً حتى يصير الفحص؛ ما تنشئ مستودع على GitHub.', 'muted', True))
        col.addStretch()
        row = QHBoxLayout()
        def advance():
            options = NewRepo(user, owner.text().strip() if org.isChecked() else user, org.isChecked(), name.text().strip(),
                              desc.text().strip(), privacy.currentData(), site.text().strip(), issues.isChecked(), wiki.isChecked())
            try:
                options.validate()
            except (ValueError, Problem) as e:
                msg(d, 'راجع تفاصيل المستودع', e)
                return
            d.accept()
            self.prepare_publish(p, note.text().strip(), options, branch.text().strip(), add_ignore=add_ignore.isChecked())
        row.addWidget(button('افحص واعرض المعاينة', advance, True))
        row.addWidget(button('إلغاء', d.reject))
        col.addLayout(row)
        if run_dialog and d.exec() != QDialog.DialogCode.Accepted:
            self.status_line.setText('إنشاء المستودع ملغي.')
        return d

    def prepare_publish(self, p, message, options=None, branch='', add_ignore=False, approved=frozenset(), retry=False):
        def prepare(_):
            if options and p.kind == 'plain' and not retry:
                self.publisher.init_local(p.path, branch)
            if options and add_ignore:
                self.publisher.write_ignore_proposal(p.path)
            return self.publisher.prepare(p.path, message, options, approved=approved)
        def failed(error):
            msg(self, 'الرفع ما بدأ', error)
            self.refresh_project(p.path, fetch=options is None)
        def ready(result):
            if isinstance(result, FalsePositiveReview):
                self.false_positive_dialog(p, message, options, branch, result)
            else:
                self.review_publish(result)
        self.work('جاري فحص تاريخ الرفع والملفات على حاسوبك…', prepare, ready, failed)

    def false_positive_dialog(self, p, message, options, branch, review):
        d, col = dialog(self, 'راجع نتائج فحص الأسرار',
                        'الرفع متوقف. وافق بس إذا تعرف أن القيمة مثال مو بيانات دخول. كل موافقة لهذا الإصدار من الملف فقط؛ المفاتيح والرموز المعروفة وقواعد البيانات تبقى ممنوعة.', (805, 630))
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        checks = QWidget()
        stack = QVBoxLayout(checks)
        boxes = []
        for finding in review.findings:
            stack.addWidget(label(safe(f'{finding.path}  |  {finding.oid[:12]}'), 'eyebrow', True))
            for line, fragment in finding.locations:
                stack.addWidget(label(safe(f'السطر {line}: {fragment}'), 'muted', True))
            box = QCheckBox('تأكدت أن هاي القيمة مثال وما بيها سر')
            stack.addWidget(box)
            boxes.append(box)
        stack.addStretch()
        scroll.setWidget(checks)
        col.addWidget(scroll, 1)
        bar = QHBoxLayout()
        go = button('أعد الفحص بهاي الاستثناءات', d.accept, True)
        go.setEnabled(False)
        for b in boxes:
            b.toggled.connect(lambda _: go.setEnabled(all(box.isChecked() for box in boxes)))
        bar.addWidget(go)
        bar.addWidget(button('إلغاء', d.reject))
        col.addLayout(bar)
        if d.exec() == QDialog.DialogCode.Accepted and go.isEnabled():
            approved = review.approved.union(finding.key for finding in review.findings)
            self.prepare_publish(p, message, options, branch, approved=approved, retry=True)
        else:
            self.status_line.setText('الرفع ملغي. ما انرفع شي.')

    def review_publish(self, plan, run_dialog=True):
        d, col = dialog(self, 'معاينة الرفع', f'الوجهة: {safe(plan.slug)}   |   الفرع: {safe(plan.branch)}')
        options = plan.options
        if options:
            privacy = 'خاص' if options.private else 'عام، أي شخص يگدر يشوفه'
            col.addWidget(label(f'إنشاء مستودع {privacy} بحساب {safe(options.account)}', 'warning', True))
            parts = [f'الوصف: {options.description or "بلا وصف"}', f'الموقع: {options.homepage or "بلا رابط"}',
                     'Issues: ' + ('مفعّل' if options.issues else 'مطفي'), 'Wiki: ' + ('مفعّل' if options.wiki else 'مطفي')]
            col.addWidget(label(safe('    |    '.join(parts)), 'muted', True))
        col.addWidget(label('الفحص المحلي ما لگى أسرار معروفة. هذا مو ضمان. راجع الملفات قبل الرفع.', 'muted', True))
        if plan.warnings:
            col.addWidget(label('أكو ملفات كبيرة أو محتواها الداخلي ما انفحص بالكامل. راجع تبويب التنبيهات.', 'warning', True))
        tabs = QTabWidget()
        tabs.addTab(list_table(['مسار الملف'], [(x,) for x in plan.files]), f'الملفات ({len(plan.files)})')
        tabs.addTab(commit_table(plan.history, 'ماكو commits جديدة.'), 'الـ commits')
        if plan.warnings:
            tabs.addTab(list_table(['الملف', 'سبب التنبيه'], plan.warnings), f'التنبيهات ({len(plan.warnings)})')
            tabs.setCurrentIndex(2)
        col.addWidget(tabs, 1)
        agree = QCheckBox('راجعت الوجهة والملفات وأوافق على الرفع إلى GitHub')
        if options and not options.private:
            agree.setText('أوافق على نشر الملفات وتاريخ الفرع بمستودع عام')
        col.addWidget(agree)
        accept_warnings = QCheckBox('راجعت التنبيهات وأوافق على رفع هالملفات')
        if plan.warnings:
            col.addWidget(accept_warnings)
        bar = QHBoxLayout()
        go = button('أنشئ وارفع' if options else 'ارفع إلى GitHub', d.accept, True)
        go.setEnabled(False)
        def verify_checks():
            go.setEnabled(agree.isChecked() and (not plan.warnings or accept_warnings.isChecked()))
        agree.toggled.connect(verify_checks)
        accept_warnings.toggled.connect(verify_checks)
        bar.addWidget(go)
        bar.addStretch()
        bar.addWidget(button('إلغاء', d.reject))
        col.addLayout(bar)
        if not run_dialog:
            return d
        if d.exec() == QDialog.DialogCode.Accepted and go.isEnabled():
            def failed(error):
                msg(self, 'الرفع ما تأكّد', error)
                self.refresh_project(plan.path, fetch=True)
            self.work('جاري إعادة التحقق ثم الرفع…', lambda _: self.publisher.apply(plan),
                      lambda url: (msg(self, 'تم الرفع', url), self.refresh_project(plan.path, fetch=True)), failed)
        else:
            self.status_line.setText('الرفع ملغي. ما انرفع شي.')
        return d


def make_app():
    app = QApplication(sys.argv)
    app.setApplicationName('RepoDesk')
    app.setLayoutDirection(RTL)
    font_file = Path(__file__).with_name('fonts') / 'Cairo.ttf'
    if font_file.is_file():
        QFontDatabase.addApplicationFont(str(font_file))
    fonts = set(QFontDatabase.families())
    for family in ('Cairo', 'Noto Sans Arabic UI', 'Segoe UI', 'Noto Sans Arabic', 'Tahoma'):
        if family in fonts:
            app.setFont(QFont(family, 11))
            break
    app.setStyle('Fusion')
    app.setStyleSheet(STYLE)
    return app


def main():
    from PySide6.QtCore import QLockFile
    app = make_app()
    store = Store()
    lock = QLockFile(str(store.path / 'app.lock'))
    lock.setStaleLockTime(0)
    if not lock.tryLock(0):
        msg(None, 'دفتر المشاريع', 'البرنامج مفتوح بنافذة ثانية. استخدمها أو سكّرها أولاً.')
        return 1
    win = Window(store)
    win.show()
    return app.exec()
