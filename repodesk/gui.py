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
from .i18n import is_rtl, language, set_language, t
from .publish import FalsePositiveReview, Hub, NewRepo, Publisher, clone_repo
from .safety import IGNORE_PROPOSAL
from .style import STYLE

from .publish_ui import PublishFlow
from .widgets import (CENTER, LTR, PATH_ROLE, RIGHT, RTL, SORT_ROLE, TINT, CheckItem, Job,
                      Signals, SortItem, button, commit_table, dialog, field, help_guide_path,
                      kind_label, label, list_table, msg, start_align, status, status_key, textbox)


class Window(QMainWindow, PublishFlow):
    def __init__(self, store=None, manager=None, hub=None, autostart=True):
        super().__init__()
        self.store = store or Store()
        set_language(self.store.state.get('language'))
        self.setWindowTitle(t('app.title'))
        self.setLayoutDirection(RTL if is_rtl() else LTR)
        self.setMinimumSize(950, 680)
        self.resize(1190, 760)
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
        top.addWidget(label(t('main.eyebrow'), 'eyebrow'))
        top.addStretch()
        self.lang_combo = QComboBox()
        self.lang_combo.addItem('English', 'en')
        self.lang_combo.addItem('العربية', 'ar')
        self.lang_combo.setCurrentIndex(max(0, self.lang_combo.findData(language())))
        self.lang_combo.setAccessibleName(t('main.language'))
        self.lang_combo.setToolTip(t('main.language_tip'))
        self.lang_combo.currentIndexChanged.connect(self.language_changed)
        top.addWidget(self.lang_combo)
        top.addWidget(button(t('main.help'), self.help))
        self.account_btn = button(t('main.github_account'), self.account)
        top.addWidget(self.account_btn)
        base.addLayout(top)
        base.addWidget(label(t('main.headline'), 'headline'))
        base.addWidget(label(t('main.subtitle'), 'muted', True))
        picker = QHBoxLayout()
        self.pick = button(t('main.choose_folder'), self.choose, True)
        picker.addWidget(self.pick)
        self.root_text = label(safe(str(self.root)) if self.root else t('main.no_folder_yet'), 'muted')
        self.root_text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        picker.addWidget(self.root_text, 1)
        self.mode = QComboBox()
        for text, value in [(t('main.mode_auto'), 'auto'), (t('main.mode_single'), 'single'), (t('main.mode_children'), 'children')]:
            self.mode.addItem(text, value)
        self.mode.setCurrentIndex(max(0, self.mode.findData(self.store.state.get('scan_mode'))))
        self.mode.setToolTip(t('main.mode_tip'))
        self.mode.currentIndexChanged.connect(self.mode_changed)
        picker.addWidget(self.mode)
        self.scan_btn = button(t('main.rescan'), self.scan, tip=t('main.rescan_tip'))
        picker.addWidget(self.scan_btn)
        base.addLayout(picker)
        cards = QHBoxLayout()
        self.metrics = []
        for title in (t('main.metric_projects'), t('main.metric_connected'), t('main.metric_updates'), t('main.metric_conflicts')):
            panel = QFrame()
            panel.setObjectName('card')
            v = QVBoxLayout(panel)
            v.setContentsMargins(16, 3, 16, 5)
            v.setSpacing(1)
            value = label('0', 'metricNumber')
            value.setAlignment(start_align())
            self.metrics.append(value)
            v.addWidget(value)
            v.addWidget(label(title, 'muted'))
            cards.addWidget(panel)
        base.addLayout(cards)
        controls = QHBoxLayout()
        controls.addWidget(label(t('main.local_projects'), 'title'))
        controls.addStretch()
        self.github_btn = button(t('main.my_github_projects'), self.browse_remote)
        controls.addWidget(self.github_btn)
        self.log_btn = button(t('main.activity_log'), self.activity)
        controls.addWidget(self.log_btn)
        base.addLayout(controls)
        filters = QHBoxLayout()
        self.name_filter = field(maxlen=160)
        self.name_filter.setPlaceholderText(t('main.search_placeholder'))
        self.name_filter.setAccessibleName(t('main.search_name'))
        filters.addWidget(self.name_filter, 1)
        self.kind_filter = QComboBox()
        self.kind_filter.addItem(t('main.all_link_types'), '')
        for key in ('github', 'git', 'plain', 'bad'):
            self.kind_filter.addItem(kind_label(key), key)
        self.kind_filter.setAccessibleName(t('main.link_type'))
        filters.addWidget(self.kind_filter)
        self.status_filter = QComboBox()
        for caption, key in [(t('main.all_statuses'), ''), (t('status.behind'), 'behind'), (t('status.unpublished'), 'ahead'),
                             (t('status.conflict'), 'conflict'), (t('status.up_to_date'), 'current'), (t('status.needs_review'), 'review')]:
            self.status_filter.addItem(caption, key)
        self.status_filter.setAccessibleName(t('main.project_status'))
        filters.addWidget(self.status_filter)
        self.filtered_count = label(t('main.count_of', visible=0, total=0), 'muted')
        filters.addWidget(self.filtered_count)
        filters.addWidget(button(t('main.clear_filters'), self.reset_filters))
        base.addLayout(filters)
        self.table = QTableWidget(0, 8)
        self.table.setHorizontalHeaderLabels([t('main.column_select'), t('main.column_project'), t('main.column_link'), t('main.column_branch'), t('main.column_status'), t('main.column_to_publish'), t('main.column_to_pull'), t('main.column_local_files')])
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
        head.setToolTip(t('common.sort_hint'))
        for signal in (self.name_filter.textChanged, self.kind_filter.currentIndexChanged,
                       self.status_filter.currentIndexChanged):
            signal.connect(self.apply_filters)
        self.table.cellDoubleClicked.connect(lambda *_: self.show_details())
        self.table.model().layoutChanged.connect(self.apply_filters)
        base.addWidget(self.table, 1)
        # A single row for common actions; rarer actions in Details.
        foot = QHBoxLayout()
        self.update_btn = button(t('main.update_selected'), self.update_selected, True)
        self.detail_btn = button(t('main.details'), self.show_details)
        self.open_btn = button(t('main.open_folder'), self.open_folder)
        self.code_btn = button('VS Code', self.open_editor)
        self.run_btn = button(t('main.run_project'), self.run_project, tip=t('main.run_project_tip'))
        self.action_btn = button(t('main.publish'), self.publish_current)
        for b in (self.update_btn, self.detail_btn, self.action_btn, self.open_btn, self.code_btn, self.run_btn):
            foot.addWidget(b)
        foot.addStretch()
        base.addLayout(foot)
        self.status_line = label(t('main.choose_to_start'), 'muted')
        self.status_line.setWordWrap(True)
        base.addWidget(self.status_line)
        self.scan_panel = QWidget()
        scan_bar = QHBoxLayout(self.scan_panel)
        scan_bar.setContentsMargins(0, 0, 0, 0)
        self.scan_meter = QProgressBar()
        self.scan_meter.setLayoutDirection(LTR)
        self.scan_meter.setFormat('\u202A%v / %m\u202C')
        scan_bar.addWidget(self.scan_meter, 1)
        self.cancel_btn = button(t('main.stop_scan'), self.cancel_scan)
        scan_bar.addWidget(self.cancel_btn)
        base.addWidget(self.scan_panel)
        self.scan_panel.hide()
        self.refresh_actions()

    # يبدّل لغة الواجهة فوراً ويعيد بناء الشاشة الرئيسية مع حفظ المشاريع والفلاتر والاختيار.
    def language_changed(self):
        code = self.lang_combo.currentData()
        if code == language() or self.is_busy:
            return
        items, selected = self.items, set(self.selected_paths)
        name = self.name_filter.text()
        kind, wanted = self.kind_filter.currentData(), self.status_filter.currentData()
        current = self.select_row()
        set_language(code)
        self.store.state['language'] = code
        self.store.save()
        app = QApplication.instance()
        if app is not None:
            app.setLayoutDirection(RTL if is_rtl() else LTR)
        self.setLayoutDirection(RTL if is_rtl() else LTR)
        self.setWindowTitle(t('app.title'))
        old = self.centralWidget()
        self.build()
        if old is not None:
            old.deleteLater()
        self.selected_paths = selected
        self.name_filter.setText(name)
        self.kind_filter.setCurrentIndex(max(0, self.kind_filter.findData(kind)))
        self.status_filter.setCurrentIndex(max(0, self.status_filter.findData(wanted)))
        if items:
            self.render(items)
            if current is not None:
                for row in range(self.table.rowCount()):
                    if self.project_at(row).path == current.path:
                        self.table.setCurrentCell(row, 1)
                        break
        elif self.root:
            self.status_line.setText(t('main.ready_rescan'))
        self.refresh_actions()

    def closeEvent(self, event):
        if self.scan_cancel is not None:
            self.cancel_scan()
            event.ignore()
        elif self.is_busy:
            msg(self, t('main.operation_running'), t('main.wait_operation_finish'))
            event.ignore()
        else:
            event.accept()

    def choose(self):
        path = QFileDialog.getExistingDirectory(self, t('main.choose_project_or_folder'), str(self.root or Path.home()))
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
                    'current': status_key(p) == 'up_to_date',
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
        self.filtered_count.setText(t('main.count_of', visible=visible, total=self.table.rowCount()))
        if first >= 0 and self.select_row() is None:
            self.table.setCurrentCell(first, 1)
        self.refresh_actions()

    def refresh_actions(self, *_):
        p = self.select_row()
        active = not self.is_busy
        self.mode.setEnabled(active)
        self.lang_combo.setEnabled(active)
        checked = self.checked()
        hidden = sum(not self.matches_filter(item) for item in checked)
        self.update_btn.setEnabled(active and bool(checked))
        self.update_btn.setText(t('main.update_selected_count', count=len(checked)) if checked else t('main.update_selected'))
        self.update_btn.setToolTip(t('main.update_selected_tip', count=len(checked), hidden=hidden) if checked else t('main.update_selected_tip_none'))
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
        self.action_btn.setText(t('main.publish_new_project') if p and p.kind in {'git', 'plain'} else t('main.review_publish'))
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
        self.status_line.setText(t('main.operation_incomplete'))
        if failure:
            failure(reason)
        else:
            msg(self, t('main.operation_incomplete'), reason)

    def job_progress(self, progress):
        if isinstance(progress, str):
            self.status_line.setText(progress)
            return
        phase, done, total, project = progress
        if project is not None:
            self.upsert_rows([project])
        if self.scan_cancel and not self.scan_cancel.is_set():
            title = t('scan.local_phase') if phase == 'local' else t('scan.github_phase')
            self.scan_meter.setRange(0, max(1, total))
            self.scan_meter.setValue(done)
            self.status_line.setText(t('scan.progress', title=title, done=done, total=total))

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

    def refresh_project(self, path, *, fetch=False, note=None):
        note = t('main.row_refreshed') if note is None else note
        def done(project):
            self.upsert_rows([project], clear_checks=True)
            self.status_line.setText(note + '  ' + safe(project.path.name))
        self.work(t('main.reading_project'), lambda _: self.manager.inspect(path, fetch=fetch), done)

    def cancel_scan(self):
        if self.scan_cancel is None or self.scan_cancel.is_set():
            return
        self.scan_cancel.set()
        self.cancel_btn.setEnabled(False)
        self.status_line.setText(t('scan.stopping'))

    def scan(self):
        if self.is_busy:
            return
        if self.root is None:
            return
        if not shutil.which('git'):
            msg(self, t('main.git_not_installed'), t('main.install_git'))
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
                self.status_line.setText(t('scan.stopped_partial', count=len(items)))

        def failed(error):
            self.scan_cancel = None
            self.scan_panel.hide()
            self.refresh_actions()
            msg(self, t('scan.incomplete'), error)

        self.work(t('scan.reading_folder'), lambda emit: self.manager.scan(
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
            st += ' • ' + t('status.other_branch')
        known = p.kind == 'github' and not p.remote_state and not p.conflicts and (not p.issue or bool(p.tip))
        row = [p.path.name or str(p.path), kind_label(p.kind), p.branch or '·', st,
               str(p.ahead) if known else '·', str(p.behind) if known else '·', str(len(p.local)) if p.kind != 'bad' else '·']
        for col, value in enumerate(row, 1):
            cell = SortItem(safe(value))
            if col == 1:
                cell.setData(PATH_ROLE, str(p.path))
            if col in (5, 6, 7):
                cell.setData(SORT_ROLE, int(value) if value != '·' else -1)
            cell.setTextAlignment(start_align() if col in (1, 4) else CENTER)
            if col == 4:
                cell.setForeground(QColor(TINT.get(status_key(p), '#88500B' if p.issue else '#435E77')))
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
        summary = t('scan.summary', fresh=counts[2], needs=needs)
        self.status_line.setText(summary + (t('scan.unknown_suffix', unknown=unknown) if unknown else ''))
        self.refresh_actions()

    def update_selected(self):
        selected = self.checked()
        hidden = sum(not self.matches_filter(p) for p in selected)
        suffix = t('update.hidden_suffix', hidden=hidden) if hidden else ''
        if not selected or not msg(self, t('update.title'), t('update.confirm', suffix=suffix, names='\n'.join(p.path.name for p in selected)), True):
            return
        def update(progress):
            reports, updated = [], []
            for p in selected:
                progress(t('update.progress', name=safe(p.path.name)))
                try:
                    self.manager.update(p.path, self.manager.update_key(p))
                except (Problem, OSError) as e:
                    reports.append(p.path.name + ': ' + safe(str(e)))
                    updated.append(self.manager.inspect(p.path, fetch=True))
                else:
                    reports.append(t('update.done_report', name=p.path.name))
                    updated.append(self.manager.inspect(p.path))
            return reports, updated

        def done(result):
            reports, updated = result
            self.upsert_rows(updated, clear_checks=True)
            self.status_line.setText(t('update.reread_count', count=len(updated)))
            msg(self, t('update.result_title'), '\n\n'.join(reports))

        self.work(t('update.working'), update, done)

    def show_details(self):
        p = self.select_row()
        if not p or self.is_busy:
            return
        self.work(t('details.opening'), lambda _: self.manager.news(p), lambda result: self.details(p, *result))

    def details(self, p, commits, files, run_dialog=True):
        subtitle = '' if p.kind == 'bad' else t('details.subtitle', kind=kind_label(p.kind), slug=p.slug or t('common.local'), branch=p.branch or '·')
        d, col = dialog(self, safe(p.path.name), subtitle)
        summary = status(p) if p.remote_state or p.kind != 'github' else t('details.summary', status=status(p), behind=p.behind, ahead=p.ahead)
        col.addWidget(label(summary, 'eyebrow'))
        if p.kind == 'git' and p.branch and not p.head:
            col.addWidget(label(t('details.no_first_commit'), 'muted', True))
        if p.other:
            col.addWidget(label(t('details.other_branches', branches=safe(', '.join(p.other[:12]))), 'warning', True))
        if p.kind == 'bad':
            col.addWidget(textbox([p.issue]), 1)
            actions = QHBoxLayout()
            if p.ownership_blocked:
                def trust():
                    if msg(d, t('details.trust_title'), t('details.trust_confirm', path=p.path), True):
                        d.accept()
                        self.work(t('details.trusting'), lambda _: self.manager.trust_directory(p.path),
                                  lambda _: self.refresh_project(p.path, fetch=True))
                actions.addWidget(button(t('details.trust_button'), trust, True))
            actions.addStretch()
            actions.addWidget(button(t('common.close'), d.reject))
            col.addLayout(actions)
            if run_dialog:
                d.exec()
            return d
        tabs = QTabWidget()
        if p.issue:
            tabs.addTab(textbox([p.issue]), t('details.issue_tab'))
        pending = bool(p.remote_state)
        tabs.addTab(commit_table(commits, t('details.github_unconfirmed') if pending else t('details.no_new_commits')), t('details.whats_new_count', count=len(commits)) if not pending else t('details.whats_new'))
        tabs.addTab(list_table([t('common.file_path')], [(x,) for x in files], t('details.github_unconfirmed') if pending else t('details.no_incoming_files')), t('details.update_files_count', count=len(files)) if not pending else t('details.update_files'))
        tabs.addTab(list_table([t('common.file_path')], [(x,) for x in p.local], t('details.no_local_edits')), t('details.local_work', count=len(p.local)))
        tabs.addTab(list_table([t('common.file_path')], [(x,) for x in p.conflicts], t('details.no_known_conflict')), t('details.conflicts', count=len(p.conflicts)))
        col.addWidget(tabs, 1)
        actions = QHBoxLayout()
        def undo():
            if msg(d, t('undo.title'), t('undo.confirm'), True):
                d.accept()
                self.work(t('undo.working'), lambda _: self.manager.undo(p.path),
                          lambda _: (msg(self, t('undo.done_title'), t('undo.done_text')), self.refresh_project(p.path)),
                          lambda error: (msg(self, t('undo.failed_title'), error), self.refresh_project(p.path)))
        b = button(t('undo.button'), undo)
        b.setEnabled(self.manager.undo_allowed(p))
        actions.addWidget(b)
        actions.addStretch()
        actions.addWidget(button(t('common.close'), d.reject))
        col.addLayout(actions)
        if run_dialog:
            d.exec()
        return d

    def open_folder(self):
        p = self.select_row()
        if p and not QDesktopServices.openUrl(QUrl.fromLocalFile(str(p.path))):
            msg(self, t('main.open_folder'), t('main.open_folder_failed'))

    def open_editor(self):
        p = self.select_row()
        if p and not QDesktopServices.openUrl(QUrl('vscode://file' + QUrl.fromLocalFile(str(p.path)).path(QUrl.ComponentFormattingOption.FullyEncoded))):
            msg(self, 'VS Code', t('main.vscode_failed'))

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
            msg(self, t('run.title'), t('run.windows_only'))
            return
        if msg(self, t('run.confirm_title'), t('run.confirm', path=f), True) and self.launcher(p):
            try:
                cmd = Path(os.environ.get('SystemRoot', r'C:\Windows')) / 'System32' / 'cmd.exe'
                subprocess.Popen([str(cmd), '/d', '/c', r'.\Start.bat'], cwd=p.path,
                                 creationflags=subprocess.CREATE_NEW_CONSOLE)
            except OSError as e:
                msg(self, t('run.failed_title'), e)

    def help(self):
        readme = help_guide_path()
        if readme.is_file():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(readme)))
        else:
            msg(self, t('main.help'), t('help.fallback'))

    def activity(self):
        entries = self.store.activity()
        d, col = dialog(self, t('main.activity_log'), t('activity.subtitle'))
        col.addWidget(textbox([f'{x["time"]}    |    {x["action"]}    |    {x["project"]}    |    {x["result"]}'
                               for x in entries] or [t('activity.empty')]), 1)
        col.addWidget(button(t('common.close'), d.reject))
        d.exec()


def make_app():
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName('RepoDesk')
    app.setLayoutDirection(RTL if is_rtl() else LTR)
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
    store = Store()
    set_language(store.state.get('language'))
    app = make_app()
    lock = QLockFile(str(store.path / 'app.lock'))
    lock.setStaleLockTime(0)
    if not lock.tryLock(0):
        msg(None, t('main.headline'), t('app.already_open'))
        return 1
    win = Window(store)
    win.show()
    return app.exec()
