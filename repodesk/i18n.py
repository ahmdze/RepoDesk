"""تحميل نصوص الواجهة من ملفات JSON؛ إضافة لغة جديدة تعني ملفاً جديداً فقط."""
from __future__ import annotations

import json
from pathlib import Path

LOCALES_DIR = Path(__file__).resolve().parent / 'locales'
DEFAULT_LANGUAGE = 'en'
_cache: dict[str, dict[str, str]] = {}
_language = DEFAULT_LANGUAGE


# يعيد أكواد اللغات المتوفرة من أسماء ملفات JSON داخل مجلد locales.
def available_languages() -> tuple[str, ...]:
    return tuple(sorted(p.stem for p in LOCALES_DIR.glob('*.json')))


# يحمّل قاموس لغة واحدة من ملفها ويخزّنه مؤقتاً؛ اللغة المجهولة ترجع للإنجليزية.
def load_language(code: str) -> dict[str, str]:
    if code not in available_languages():
        code = DEFAULT_LANGUAGE
    if code not in _cache:
        with (LOCALES_DIR / f'{code}.json').open(encoding='utf-8') as f:
            _cache[code] = json.load(f)
    return _cache[code]


# يضبط اللغة الحالية للبرنامج كله؛ القيمة غير المعروفة تعني الإنجليزية الافتراضية.
def set_language(code: str | None) -> str:
    global _language
    _language = code if code in available_languages() else DEFAULT_LANGUAGE
    load_language(_language)
    return _language


# يعيد كود اللغة الحالية المضبوطة للبرنامج.
def language() -> str:
    return _language


# يعيد اتجاه التخطيط المناسب للغة الحالية: العربية من اليمين وغيرها من اليسار.
def is_rtl() -> bool:
    return _language == 'ar'


# يترجم مفتاحاً باللغة الحالية مع تنسيق المعاملات؛ الغائب يرجع للإنجليزية ثم للمفتاح نفسه ظاهراً.
def t(key: str, **params) -> str:
    text = load_language(_language).get(key)
    if text is None:
        text = load_language(DEFAULT_LANGUAGE).get(key, key)
    return text.format(**params) if params else text
