"""Подготовка к мультиязычности: язык страницы, hreflang, sitemap, надпись на превью (docs/I18N.md).

Пока публикуется только русский: без переводов разметка и sitemap не отличаются от прежних.
"""
import importlib.util
import re
import sys
from pathlib import Path

WEB = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WEB / "seo"))
spec = importlib.util.spec_from_file_location("build_pages_i18n", WEB / "seo" / "build_pages.py")
bp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bp)

from web.api.services import banner_generator as bg  # noqa: E402

PAGE = next(p for p in bp.PAGES if not p.get("nocta") and not p.get("alternates") and p.get("lang", "ru") == "ru")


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


def test_sitemap_links_only_translated_pages():
    xml = bp.sitemap_xml(bp.PAGES)
    assert (WEB / "frontend" / "sitemap.xml").read_text(encoding="utf-8") == xml
    blocks = xml.split("<url>")[1:]
    translated = [b for b in blocks if "xhtml:link" in b]
    expected = {f"{bp.SITE}/", f"{bp.SITE}/en/"}
    for ru, en in bp.TRANSLATIONS.items():
        expected |= {f"{bp.SITE}/{ru}/", f"{bp.SITE}/{en}/"}
    assert {re.search(r"<loc>([^<]*)</loc>", b).group(1) for b in translated} == expected


def test_sitemap_lists_alternates_for_translated_pages():
    xml = bp.sitemap_xml([{**PAGE, "alternates": {"en": "/en/x/"}}])
    assert 'xmlns:xhtml="http://www.w3.org/1999/xhtml"' in xml
    assert f'hreflang="en" href="{bp.SITE}/en/x/"' in xml


def test_watermark_text_follows_language_and_defaults_to_russian():
    assert bg._watermark_text("ru", "https://bannerbot.ru") == "Сделано за 3 минуты в bannerbot.ru"
    assert bg._watermark_text("en", "https://bannerbot.online") == "Made in 3 minutes at bannerbot.online"
    for bad in (None, "", "de", 5):
        assert bg._watermark_text(bad, "bannerbot.ru") == "Сделано за 3 минуты в bannerbot.ru"


# ---------------------------------------------------------------------------
# Английская страница /en/ (только превью) и страница оплаты из других стран
# ---------------------------------------------------------------------------
FRONT = WEB / "frontend"
EN = (FRONT / "en" / "index.html").read_text(encoding="utf-8")
EN_JS = (FRONT / "en" / "constructor.js").read_text(encoding="utf-8")
CYR = re.compile(r"[А-Яа-яЁё]")


def test_english_page_has_no_russian_except_marked_language_switch():
    for n, line in enumerate(EN.split("\n"), 1):
        if CYR.search(line):
            assert 'lang="ru"' in line, f"en/index.html:{n}: {line.strip()[:80]}"


def test_english_page_declares_language_and_alternates_reciprocally():
    assert '<html lang="en">' in EN and 'content="en_US"' in EN
    root = (FRONT / "index.html").read_text(encoding="utf-8")
    for html in (EN, root):
        assert 'hreflang="ru" href="https://bannerbot.ru/"' in html
        assert 'hreflang="en" href="https://bannerbot.ru/en/"' in html
        assert 'hreflang="x-default" href="https://bannerbot.ru/"' in html
    assert '<link rel="canonical" href="https://bannerbot.ru/en/" />' in EN


def test_english_page_does_not_offer_checkout_or_promise_international_cards():
    assert "buy-btn" not in EN and "yookassa-widget" not in EN and "app.js" not in EN
    text = re.sub(r"<[^>]+>", " ", EN)
    assert "not accepted yet" in text
    for word in ("guarantee", "any print shop", "worldwide"):
        assert word not in text.lower()


def test_english_page_price_matches_the_code():
    from web.api.services.payment import SITE_PDF_PRICE
    assert f"{SITE_PDF_PRICE} RUB" in EN


def test_english_script_sends_english_lang_and_only_russian_color_keys():
    assert 'lang: "en"' in EN_JS
    code = re.sub(r"/\*.*?\*/", "", EN_JS, flags=re.S)  # комментарии не считаем
    cyr_lines = [ln for ln in code.split("\n") if CYR.search(ln)]
    allowed = ("COLOR_LABEL", 'c.name === "Белый"', '.replace(" м", " m")')  # контракт API и перевод единицы
    assert all(any(a in ln for a in allowed) for ln in cyr_lines), cyr_lines


def test_english_color_labels_cover_every_api_color():
    from web.api.services.config import COLORS
    for name in COLORS:
        assert f'"{name}"' in EN_JS, name


def test_english_page_is_in_sitemap_and_links_to_russian_legal_pages():
    assert "https://bannerbot.ru/en/" in (FRONT / "sitemap.xml").read_text(encoding="utf-8")
    assert 'href="/privacy/"' in EN and 'href="/requisites.html"' in EN


def test_payment_countries_page_is_hedged_and_in_sitemap():
    html = (FRONT / "oplata-iz-drugih-stran" / "index.html").read_text(encoding="utf-8")
    assert "список банков" in html and "меняется" in html
    for word in ("гарантир", "любой картой", "любыми картами"):
        assert word not in html.lower().replace("гарантировать результат заранее нельзя", "")
    assert "/oplata-iz-drugih-stran/" in (FRONT / "sitemap.xml").read_text(encoding="utf-8")
    assert "Visa" in html and "не названы" in html


# ---------------------------------------------------------------------------
# Английские SEO-страницы (/en/<slug>/) и гео-страницы оплаты
# ---------------------------------------------------------------------------
EN_PAGES = [p for p in bp.PAGES if p.get("lang") == "en"]
GEO_PAGES = [p for p in bp.PAGES if p["slug"] in bp.GEO_SLUGS]


def _html(slug):
    return (FRONT / slug / "index.html").read_text(encoding="utf-8")


def test_every_english_page_is_pure_english_and_generated():
    assert len(EN_PAGES) == len(bp.TRANSLATIONS)
    for p in EN_PAGES:
        html = _html(p["slug"])
        assert not CYR.search(html), p["slug"]
        assert '<html lang="en">' in html and 'content="en_US"' in html
        assert 'href="/en/"' in html  # кнопка ведёт в английский конструктор, а не на русский заказ


def test_translations_are_reciprocal_and_x_default_is_russian():
    for ru, en in bp.TRANSLATIONS.items():
        for slug in (ru, en):
            html = _html(slug)
            assert f'hreflang="ru" href="{bp.SITE}/{ru}/"' in html, slug
            assert f'hreflang="en" href="{bp.SITE}/{en}/"' in html, slug
            assert f'hreflang="x-default" href="{bp.SITE}/{ru}/"' in html, slug


def test_english_tables_use_the_same_numbers_as_the_russian_ones():
    ru, en = _html("razmery-bannerov"), _html("en/banner-sizes")
    for w, h in ((3000, 2000), (1500, 500)):
        for step in (500, 300):
            n = bp.eyelets(w, h, step)
            assert f"<td>{n}</td>" in ru and f"<td>{n}</td>" in en
    assert "9.8×6.6" in en  # 3×2 м в футах


def test_english_pages_do_not_sell_or_promise():
    for p in EN_PAGES:
        text = re.sub(r"<[^>]+>", " ", _html(p["slug"])).lower()
        for word in ("guarantee", "worldwide", "any card", "any print shop"):
            assert word not in text, (p["slug"], word)


def test_geo_pages_are_distinct_hedged_and_listed():
    assert len(GEO_PAGES) == 6
    assert len({p["title"] for p in GEO_PAGES}) == len({p["desc"] for p in GEO_PAGES}) == len({p["h1"] for p in GEO_PAGES}) == 6
    sitemap = (FRONT / "sitemap.xml").read_text(encoding="utf-8")
    hub = _html("oplata-iz-drugih-stran")
    for p in GEO_PAGES:
        html = _html(p["slug"])
        assert f"/{p['slug']}/" in sitemap and f'href="/{p["slug"]}/"' in hub
        assert "меняется" in html and "не названы" in html
        low = html.lower()
        assert "гарантир" not in low.replace("это ориентир, а не гарантия", "")
        assert "Visa" in html


def test_geo_pages_mention_only_cards_from_the_known_matrix():
    wanted = {"oplata-iz-belarusi": "Белкарт", "oplata-iz-tadzhikistana": "Корти Милли",
              "oplata-iz-abhazii-i-yuzhnoj-osetii": "АПРА", "oplata-iz-kazahstana": "«Мир»",
              "oplata-iz-armenii": "«Мир»", "oplata-iz-kirgizii": "«Мир»"}
    for slug, card in wanted.items():
        assert card in _html(slug), slug
    assert "Белкарт" not in _html("oplata-iz-kazahstana")
