import json
import os
import string
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from repodesk import i18n
from repodesk.core import Manager, Project, Store
from repodesk.i18n import load_language, set_language, t


class LanguageFiles(unittest.TestCase):
    def setUp(self):
        self.addCleanup(set_language, 'en')

    def test_locale_files_have_identical_keys_and_placeholders(self):
        ar, en = load_language('ar'), load_language('en')
        self.assertEqual(set(ar), set(en))
        self.assertGreater(len(ar), 300)
        formatter = string.Formatter()
        for key in ar:
            self.assertTrue(ar[key] and en[key], key)
            ar_params = {f for _, f, _, _ in formatter.parse(ar[key]) if f}
            en_params = {f for _, f, _, _ in formatter.parse(en[key]) if f}
            self.assertEqual(ar_params, en_params, key)

    def test_english_is_default_and_unknown_language_falls_back(self):
        self.assertEqual(set_language(None), 'en')
        self.assertEqual(t('main.headline'), 'Project Notebook')
        self.assertEqual(set_language('xx'), 'en')
        self.assertEqual(i18n.language(), 'en')

    def test_arabic_texts_are_fusha_wording(self):
        set_language('ar')
        self.assertEqual(t('main.headline'), 'دفتر المشاريع')
        self.assertEqual(t('core.no_remote_branch'), 'لا يوجد للفرع الحالي مقابل على GitHub.')
        self.assertEqual(t('main.update_selected'), 'حدّث المحددة')

    def test_missing_key_falls_back_to_english_then_shows_key(self):
        set_language('ar')
        i18n._cache['ar'] = {k: v for k, v in load_language('ar').items() if k != 'main.headline'}
        try:
            self.assertEqual(t('main.headline'), 'Project Notebook')
        finally:
            i18n._cache.pop('ar', None)
        self.assertEqual(t('no.such.key'), 'no.such.key')

    def test_backend_messages_follow_language(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp))
            manager = Manager(store)
            self.assertEqual(i18n.language(), 'en')
            missing = manager.inspect_local(Path(tmp) / 'missing')
            self.assertIn('missing or is a link', missing.issue)
            store.state['language'] = 'ar'
            manager = Manager(store)
            self.assertEqual(i18n.language(), 'ar')
            missing = manager.inspect_local(Path(tmp) / 'missing')
            self.assertEqual(missing.issue, 'المجلد مفقود أو رابط إلى مجلد آخر.')

    def test_old_settings_without_language_default_to_english(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            (path / 'settings.json').write_text(json.dumps({'root': 'D:/Projects'}), encoding='utf-8')
            store = Store(path)
            Manager(store)
            self.assertEqual(i18n.language(), 'en')


    def test_help_guide_follows_language_with_fallback(self):
        from repodesk.gui import help_guide_path
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'README_EN.txt').write_text('en', encoding='utf-8')
            (root / 'README_AR.txt').write_text('ar', encoding='utf-8')
            set_language('en')
            self.assertEqual(help_guide_path(root).name, 'README_EN.txt')
            set_language('ar')
            self.assertEqual(help_guide_path(root).name, 'README_AR.txt')
            (root / 'README_AR.txt').unlink()
            self.assertEqual(help_guide_path(root).name, 'README_EN.txt')


class LanguageSwitcher(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from repodesk.gui import make_app
        cls.app = make_app()

    def setUp(self):
        from repodesk.gui import Window
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.addCleanup(set_language, 'en')
        self.store = Store(Path(self.temp.name))
        self.win = Window(self.store, autostart=False)
        self.addCleanup(self.win.close)
        self.win.show()

    def test_default_english_ltr_and_switch_to_arabic_rtl_persists(self):
        from PySide6.QtCore import Qt
        self.assertEqual(i18n.language(), 'en')
        self.assertEqual(self.win.layoutDirection(), Qt.LayoutDirection.LeftToRight)
        self.assertEqual(self.win.update_btn.text(), 'Update selected')
        self.assertEqual(self.win.table.horizontalHeaderItem(1).text(), 'Project')
        project = Project(Path(self.temp.name) / 'Demo', 'github', branch='main', behind=1)
        self.win.render([project])
        self.win.table.item(0, 0).setCheckState(Qt.CheckState.Checked)
        self.assertEqual(self.win.checked(), [project])

        self.win.lang_combo.setCurrentIndex(self.win.lang_combo.findData('ar'))

        self.assertEqual(i18n.language(), 'ar')
        self.assertEqual(self.win.layoutDirection(), Qt.LayoutDirection.RightToLeft)
        self.assertEqual(self.win.update_btn.text(), 'حدّث المحددة (1)')
        self.assertEqual(self.win.table.horizontalHeaderItem(1).text(), 'المشروع')
        self.assertEqual(self.win.checked(), [project])
        saved = json.loads((Path(self.temp.name) / 'settings.json').read_text(encoding='utf-8'))
        self.assertEqual(saved['language'], 'ar')

        from repodesk.gui import Window
        reopened = Window(Store(Path(self.temp.name)), autostart=False)
        self.addCleanup(reopened.close)
        self.assertEqual(i18n.language(), 'ar')
        self.assertEqual(reopened.update_btn.text(), 'حدّث المحددة')

        reopened.lang_combo.setCurrentIndex(reopened.lang_combo.findData('en'))
        self.assertEqual(reopened.update_btn.text(), 'Update selected')
        self.assertEqual(reopened.layoutDirection(), Qt.LayoutDirection.LeftToRight)


if __name__ == '__main__':
    unittest.main()
