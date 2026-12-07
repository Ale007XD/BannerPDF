"""Подготовка к мультиязычности: язык страницы, hreflang, sitemap, надпись на превью (docs/I18N.md).

Пока публикуется только русский: без переводов разметка и sitemap не отличаются от прежних.
"""
import importlib.util
import sys
from pathlib import Path

WEB = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WEB / "seo"))
spec = importlib.util.spec_from_file_location("build_pages_i18n", WEB / "seo" / "build_pages.py")
bp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bp)

from web.api.services import banner_generator as bg  # noqa: E402

PAGE = next(p for p in bp.PAGES if not p.get("nocta"))


def test_russian_page_without_translations_has_no_hreflang():
    html = bp.render(PAGE)
    assert '<html lang="ru">' in html and 'content="ru_RU"' in html
    assert "hreflang" not in html


def test_page_with_alternates_links_all_versions_and_x_default():
    p = {**PAGE, "alternates": {"en": "/en/banner-sizes/"}}
    html = bp.render(p)
    assert f'hreflang="ru" href="{bp.SITE}/{PAGE["slug"]}/"' in html
    assert f'hreflang="en" href="{bp.SITE}/en/banner-sizes/"' in html
    assert f'hreflang="x-default" href="{bp.SITE}/{PAGE["slug"]}/"' in html


def test_english_page_gets_lang_and_locale():
    html = bp.render({**PAGE, "lang": "en", "alternates": {"ru": f"/{PAGE['slug']}/"}})
    assert '<html lang="en">' in html and 'content="en_US"' in html


def test_sitemap_has_no_xhtml_namespace_without_translations():
    xml = bp.sitemap_xml(bp.PAGES)
    assert "xhtml" not in xml
    assert (WEB / "frontend" / "sitemap.xml").read_text(encoding="utf-8") == xml


def test_sitemap_lists_alternates_for_translated_pages():
    xml = bp.sitemap_xml([{**PAGE, "alternates": {"en": "/en/x/"}}])
    assert 'xmlns:xhtml="http://www.w3.org/1999/xhtml"' in xml
    assert f'hreflang="en" href="{bp.SITE}/en/x/"' in xml


def test_watermark_text_follows_language_and_defaults_to_russian():
    assert bg._watermark_text("ru", "https://bannerbot.ru") == "Сделано за 3 минуты в bannerbot.ru"
    assert bg._watermark_text("en", "https://bannerbot.online") == "Made in 3 minutes at bannerbot.online"
    for bad in (None, "", "de", 5):
        assert bg._watermark_text(bad, "bannerbot.ru") == "Сделано за 3 минуты в bannerbot.ru"
