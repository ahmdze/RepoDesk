"""تدفقات الحساب والنشر في الواجهة: حساب GitHub والمستودعات والمراجعة قبل النشر."""
from __future__ import annotations

import os
import re
from pathlib import Path

from PySide6.QtCore import QTimer, Qt
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QFileDialog,
                              QFormLayout, QFrame, QHBoxLayout, QHeaderView, QInputDialog, QLabel,
                              QLineEdit, QMessageBox, QPushButton, QScrollArea, QTabWidget,
                              QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from .core import Problem, is_link, safe
from .i18n import t
from .publish import FalsePositiveReview, NewRepo, clone_repo
from .safety import IGNORE_PROPOSAL
from .widgets import (CENTER, PATH_ROLE, RIGHT, CheckItem, SortItem, button, commit_table,
                      dialog, field, label, list_table, msg, status, textbox)


# أساليب النشر والحساب لنافذة RepoDesk الرئيسية، بلا حالة خاصة بها.
class PublishFlow:
    def account(self):
        d, col = dialog(self, t('main.github_account'), t('account.subtitle'), (690, 460))
        panel = QFrame()
        panel.setObjectName('card')
        info = QVBoxLayout(panel)
        info.setContentsMargins(16, 10, 16, 12)
        heading = label(t('account.fetching'), 'eyebrow')
        detail = label('', 'muted', True)
        detail.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        info.addWidget(heading)
        info.addWidget(detail)
        col.addWidget(panel)
        use = QCheckBox(t('account.use_gh'))
        use.setChecked(bool(self.store.state.get('use_gh')))
        col.addWidget(use)
        col.addWidget(label(t('account.switch_hint'), 'muted', True))
        col.addStretch()
        buttons = QHBoxLayout()
        def signin():
            if self.login_process and self.login_process.poll() is None:
                msg(d, t('account.signin_title'), t('account.signin_open'))
                return
            if os.name != 'nt':
                msg(d, t('account.signin_title'), t('account.signin_terminal'))
                return
            try:
                self.login_process = self.hub.signin()
                heading.setText(t('account.signin_window_open'))
                detail.setText(t('account.finish_then_refresh'))
            except (OSError, Problem) as e:
                msg(d, t('account.signin_failed'), e)
        def check():
            if self.is_busy or not d.isVisible():
                return
            heading.setText(t('account.fetching'))
            detail.clear()
            refresh.setEnabled(False)
            sign.setEnabled(False)
            old_status = self.status_line.text()
            def done(profile=None, error=''):
                refresh.setEnabled(True)
                sign.setEnabled(True)
                self.status_line.setText(old_status)
                if error:
                    heading.setText(t('account.not_confirmed'))
                    detail.setText(safe(error))
                    return
                heading.setText(t('account.signed_in'))
                lines = [t('account.username', login=profile.login), t('account.name', name=profile.name or t('account.name_unset'))]
                if profile.company:
                    lines.append(t('account.company', company=profile.company))
                if profile.location:
                    lines.append(t('account.location', location=profile.location))
                lines.append(profile.url)
                detail.setText(safe('\n'.join(lines)))
            self.work(t('account.checking'), lambda _: self.hub.profile(), done,
                      lambda error: done(error=error))
        sign = button(t('account.open_signin'), signin)
        refresh = button(t('account.refresh_details'), check, True)
        buttons.addWidget(refresh)
        buttons.addWidget(sign)
        buttons.addStretch()
        buttons.addWidget(button(t('common.close'), d.accept))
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
        self.work(t('remote.fetching'), lookup, lambda found: self.remote_list(*found))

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
        d, col = dialog(self, t('remote.title'), t('remote.subtitle', user=safe(user)))
        table = QTableWidget(len(missing), 4)
        table.setHorizontalHeaderLabels([t('remote.column_repo'), t('remote.column_privacy'), t('remote.column_default_branch'), t('remote.column_description')])
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.verticalHeader().setVisible(False)
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        table.setAlternatingRowColors(True)
        for i, row in enumerate(missing):
            values = [row['full_name'], t('common.private') if row['private'] else t('common.public'), row.get('default_branch') or '·', row.get('description') or '·']
            for j, v in enumerate(values):
                table.setItem(i, j, QTableWidgetItem(safe(v)))
        col.addWidget(table, 1)
        if not missing:
            col.addWidget(label(t('remote.none_missing'), 'muted'))
        bar = QHBoxLayout()
        def clone():
            i = table.currentRow()
            if i < 0:
                return
            slug = missing[i]['full_name']
            folder, yes = QInputDialog.getText(d, t('clone.title'), t('clone.folder_name'), text=slug.split('/')[-1])
            root = self.root
            if root and (self.mode.currentData() == 'single' or any(p.path == root for p in self.items)):
                root = root.parent
            if yes and root and msg(d, t('clone.title'), t('clone.confirm', slug=slug, path=root / folder), True):
                d.accept()
                def cloned(path):
                    msg(self, t('clone.done_title'), str(path))
                    if root == self.root:
                        self.refresh_project(path, fetch=True)
                    else:
                        self.status_line.setText(t('clone.done_to', path=safe(str(path))))
                self.work(t('clone.working'), lambda _: clone_repo(root, slug, folder), cloned)
        btn = button(t('clone.button'), clone, True)
        btn.setEnabled(bool(missing))
        if missing:
            table.selectRow(0)
        bar.addWidget(btn)
        bar.addStretch()
        bar.addWidget(button(t('common.close'), d.reject))
        col.addLayout(bar)
        d.exec()

    def publish_current(self):
        p = self.select_row()
        if not p:
            return
        if p.kind in {'git', 'plain'}:
            self.work(t('publish.reading_account'), lambda _: self.hub.user(),
                      lambda user: self.new_repo(p, user),
                      lambda error: msg(self, t('publish.account_required'), t('publish.signin_first', error=error)))
            return
        self.work(t('publish.checking_latest'), lambda _: self.manager.inspect(p.path, fetch=True),
                  self.sync_before_push)

    def sync_before_push(self, p):
        self.upsert_rows([p])
        if p.conflicts or (p.issue and p.issue_code != 'no_remote_branch'):
            msg(self, t('publish.not_started'), p.issue or t('publish.conflict_files', files='\n'.join(p.conflicts)))
            return
        if p.behind:
            if not msg(self, t('publish.update_before_title'),
                       t('publish.update_before_confirm', branch=p.branch, behind=p.behind), True):
                self.status_line.setText(t('publish.cancelled'))
                return
            def sync(_):
                self.manager.update(p.path, self.manager.update_key(p))
                return self.manager.inspect(p.path)
            def synced(fresh):
                self.upsert_rows([fresh], clear_checks=True)
                self.existing_message(fresh)
            self.work(t('publish.updating_before'), sync, synced,
                      lambda error: (msg(self, t('publish.not_started'), error), self.refresh_project(p.path, fetch=True)))
            return
        self.existing_message(p)

    def existing_message(self, p):
        d, col = dialog(self, t('publish.prepare_title'), t('publish.destination_branch', slug=safe(p.slug), branch=safe(p.branch)), (760, 500))
        col.addWidget(label(t('publish.prepare_note'), 'muted', True))
        if not p.tip:
            col.addWidget(label(t('publish.branch_not_on_github'), 'warning', True))
        col.addWidget(textbox(p.local or [t('publish.no_new_local_files')]), 1)
        form = QFormLayout()
        note = field(maxlen=160)
        note.setPlaceholderText(t('publish.message_placeholder'))
        form.addRow(t('publish.message_label'), note)
        col.addLayout(form)
        row = QHBoxLayout()
        row.addWidget(button(t('publish.scan_preview'), d.accept, True))
        row.addWidget(button(t('common.cancel'), d.reject))
        col.addLayout(row)
        if d.exec() == QDialog.DialogCode.Accepted:
            self.prepare_publish(p, note.text().strip())
        else:
            self.status_line.setText(t('publish.cancelled'))

    def new_repo(self, p, user, run_dialog=True):
        d, col = dialog(self, t('newrepo.title'), t('newrepo.subtitle'), (790, 615))
        form = QFormLayout()
        form.setVerticalSpacing(5)
        org = QCheckBox(t('newrepo.in_organization'))
        owner = field(user, ltr=True, maxlen=100)
        owner.setEnabled(False)
        org.toggled.connect(owner.setEnabled)
        name = field(re.sub(r'[^A-Za-z0-9_.-]', '-', p.path.name).strip(' .-'), ltr=True, maxlen=100)
        privacy = QComboBox()
        privacy.addItem(t('newrepo.private_option'), True)
        privacy.addItem(t('newrepo.public_option'), False)
        desc = field(maxlen=350)
        site = field(ltr=True, maxlen=250)
        site.setPlaceholderText('https://')
        branch = field(p.branch or 'main', ltr=True, maxlen=100)
        branch.setEnabled(p.kind == 'plain')
        desc.setPlaceholderText(t('newrepo.description_placeholder'))
        note = field(t('newrepo.first_commit_message') if p.kind == 'plain' or p.local else '', maxlen=160)
        note.setPlaceholderText(t('newrepo.message_placeholder'))
        issues, wiki = QCheckBox('Issues'), QCheckBox('Wiki')
        issues.setChecked(True)
        flags = QHBoxLayout()
        flags.addWidget(issues)
        flags.addWidget(wiki)
        flags.addStretch()
        for caption, widget in [(t('newrepo.where'), org), (t('newrepo.owner'), owner), (t('newrepo.repo_name'), name),
                                (t('newrepo.privacy'), privacy), (t('newrepo.description_optional'), desc), (t('newrepo.homepage_optional'), site),
                                (t('newrepo.local_branch'), branch), (t('newrepo.github_features'), flags), (t('newrepo.commit_message'), note)]:
            form.addRow(caption, widget)
        col.addLayout(form)
        warning = label(t('newrepo.private_warning'), 'warning', True)
        privacy.currentIndexChanged.connect(lambda i: warning.setText(
            t('newrepo.public_warning') if i else t('newrepo.private_warning')))
        col.addWidget(warning)
        add_ignore = QCheckBox(t('newrepo.add_ignore'))
        if not os.path.lexists(p.path / '.gitignore'):
            ignore_row = QHBoxLayout()
            ignore_row.addWidget(add_ignore)
            ignore_row.addWidget(button(t('newrepo.show_proposal'), lambda: msg(d, t('newrepo.ignore_proposal_title'), IGNORE_PROPOSAL)))
            col.addLayout(ignore_row)
        if p.kind == 'plain':
            col.addWidget(label(t('newrepo.init_next'), 'muted', True))
        col.addStretch()
        row = QHBoxLayout()
        def advance():
            options = NewRepo(user, owner.text().strip() if org.isChecked() else user, org.isChecked(), name.text().strip(),
                              desc.text().strip(), privacy.currentData(), site.text().strip(), issues.isChecked(), wiki.isChecked())
            try:
                options.validate()
            except (ValueError, Problem) as e:
                msg(d, t('newrepo.review_details'), e)
                return
            d.accept()
            self.prepare_publish(p, note.text().strip(), options, branch.text().strip(), add_ignore=add_ignore.isChecked())
        row.addWidget(button(t('publish.scan_preview'), advance, True))
        row.addWidget(button(t('common.cancel'), d.reject))
        col.addLayout(row)
        if run_dialog and d.exec() != QDialog.DialogCode.Accepted:
            self.status_line.setText(t('newrepo.cancelled'))
        return d

    def prepare_publish(self, p, message, options=None, branch='', add_ignore=False, approved=frozenset(), retry=False):
        def prepare(_):
            if options and p.kind == 'plain' and not retry:
                self.publisher.init_local(p.path, branch)
            if options and add_ignore:
                self.publisher.write_ignore_proposal(p.path)
            return self.publisher.prepare(p.path, message, options, approved=approved)
        def failed(error):
            msg(self, t('publish.failed_to_start'), error)
            self.refresh_project(p.path, fetch=options is None)
        def ready(result):
            if isinstance(result, FalsePositiveReview):
                self.false_positive_dialog(p, message, options, branch, result)
            else:
                self.review_publish(result)
        self.work(t('publish.scanning_history'), prepare, ready, failed)

    def false_positive_dialog(self, p, message, options, branch, review):
        d, col = dialog(self, t('falsepos.title'), t('falsepos.subtitle'), (805, 630))
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        checks = QWidget()
        stack = QVBoxLayout(checks)
        boxes = []
        for finding in review.findings:
            stack.addWidget(label(safe(f'{finding.path}  |  {finding.oid[:12]}'), 'eyebrow', True))
            for line, fragment in finding.locations:
                stack.addWidget(label(safe(t('falsepos.line', line=line, fragment=fragment)), 'muted', True))
            box = QCheckBox(t('falsepos.confirm_example'))
            stack.addWidget(box)
            boxes.append(box)
        stack.addStretch()
        scroll.setWidget(checks)
        col.addWidget(scroll, 1)
        bar = QHBoxLayout()
        go = button(t('falsepos.rescan'), d.accept, True)
        go.setEnabled(False)
        for b in boxes:
            b.toggled.connect(lambda _: go.setEnabled(all(box.isChecked() for box in boxes)))
        bar.addWidget(go)
        bar.addWidget(button(t('common.cancel'), d.reject))
        col.addLayout(bar)
        if d.exec() == QDialog.DialogCode.Accepted and go.isEnabled():
            approved = review.approved.union(finding.key for finding in review.findings)
            self.prepare_publish(p, message, options, branch, approved=approved, retry=True)
        else:
            self.status_line.setText(t('publish.cancelled_nothing'))

    def review_publish(self, plan, run_dialog=True):
        d, col = dialog(self, t('review.title'), t('review.destination_branch', slug=safe(plan.slug), branch=safe(plan.branch)))
        options = plan.options
        if options:
            privacy = t('common.private') if options.private else t('review.public_anyone')
            col.addWidget(label(t('review.create_repo', privacy=privacy, account=safe(options.account)), 'warning', True))
            parts = [t('review.description', description=options.description or t('review.no_description')),
                     t('review.homepage', homepage=options.homepage or t('review.no_homepage')),
                     'Issues: ' + (t('common.on') if options.issues else t('common.off')),
                     'Wiki: ' + (t('common.on') if options.wiki else t('common.off'))]
            col.addWidget(label(safe('    |    '.join(parts)), 'muted', True))
        col.addWidget(label(t('review.scan_note'), 'muted', True))
        if plan.warnings:
            col.addWidget(label(t('review.warnings_note'), 'warning', True))
        tabs = QTabWidget()
        tabs.addTab(list_table([t('common.file_path')], [(x,) for x in plan.files]), t('review.files', count=len(plan.files)))
        tabs.addTab(commit_table(plan.history, t('review.no_new_commits')), t('review.commits_tab'))
        if plan.warnings:
            tabs.addTab(list_table([t('review.warning_file'), t('review.warning_reason')], plan.warnings), t('review.warnings', count=len(plan.warnings)))
            tabs.setCurrentIndex(2)
        col.addWidget(tabs, 1)
        agree = QCheckBox(t('review.agree'))
        if options and not options.private:
            agree.setText(t('review.agree_public'))
        col.addWidget(agree)
        accept_warnings = QCheckBox(t('review.agree_warnings'))
        if plan.warnings:
            col.addWidget(accept_warnings)
        bar = QHBoxLayout()
        go = button(t('review.create_and_publish') if options else t('review.publish_to_github'), d.accept, True)
        go.setEnabled(False)
        def verify_checks():
            go.setEnabled(agree.isChecked() and (not plan.warnings or accept_warnings.isChecked()))
        agree.toggled.connect(verify_checks)
        accept_warnings.toggled.connect(verify_checks)
        bar.addWidget(go)
        bar.addStretch()
        bar.addWidget(button(t('common.cancel'), d.reject))
        col.addLayout(bar)
        if not run_dialog:
            return d
        if d.exec() == QDialog.DialogCode.Accepted and go.isEnabled():
            def failed(error):
                msg(self, t('publish.unconfirmed'), error)
                self.refresh_project(plan.path, fetch=True)
            self.work(t('publish.rechecking'), lambda _: self.publisher.apply(plan),
                      lambda url: (msg(self, t('publish.done_title'), url), self.refresh_project(plan.path, fetch=True)), failed)
        else:
            self.status_line.setText(t('publish.cancelled_nothing'))
        return d

