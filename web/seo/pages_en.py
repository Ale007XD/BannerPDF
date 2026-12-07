"""Английские SEO-страницы (/en/<slug>/). Подключаются из build_pages.py.

Тексты переведены вручную, а не машинно: это отдельные страницы, а не подстановка слов.
Числа считаются тем же кодом, что и на русских страницах (люверсы, высота букв), плюс футы и дюймы.
Заказ с этих страниц не оформляется: кнопка ведёт в английский конструктор с бесплатным превью.
"""
import math

MM_PER_FT = 304.8
SIZES_EN = [("3×3 m", 3000, 3000), ("3×2 m", 3000, 2000), ("2×2 m", 2000, 2000), ("2×1 m", 2000, 1000),
            ("1.5×1 m", 1500, 1000), ("1×1 m", 1000, 1000), ("1.5×0.5 m", 1500, 500), ("1×0.5 m", 1000, 500)]


def _grommets(w, h, step):
    return 2 * (math.ceil(w / step) + math.ceil(h / step))


def _ft(mm):
    return f"{mm / MM_PER_FT:.1f}"


def build(table, SITE_TOK):
    """Возвращает (страницы, токены). table передаётся из build_pages, чтобы разметка таблиц была одна."""

    def sizes():
        return table(["Size", "mm", "ft (approx.)", "Area, m²", "Grommets, 50 cm step", "Grommets, 30 cm step"],
                     [[n, f"{w}×{h}", f"{_ft(w)}×{_ft(h)}", f"{w * h / 1e6:g}", _grommets(w, h, 500), _grommets(w, h, 300)]
                      for n, w, h in SIZES_EN])

    def dist():
        return table(["Distance, m", "Distance, ft", "Comfortable: capital letter height, mm", "Reading limit, mm"],
                     [[d, round(d * 3.28084), round(d / 120 * 1000), round(d / 300 * 1000)] for d in (5, 10, 20, 30, 50, 100)])

    calc = """<div class="calc"><label>Distance to the banner, m <input id="d" type="number" value="20" min="1"></label>
<p id="o1"></p>
<label>Banner width, mm <input id="w" type="number" value="2000" min="100" max="3000"></label>
<label>Characters in the longest line <input id="n" type="number" value="12" min="1"></label>
<label>Font <select id="f"><option value="1.17">Golos Text / Tenor Sans</option>
<option value="1.56">Fira Sans Cond / PT Sans Narrow</option>
<option value="1.09">Caveat (handwritten)</option></select></label>
<p id="o2"></p></div>
<script>(function(){var $=function(i){return document.getElementById(i)};function r(){
var d=+$('d').value||1;$('o1').textContent='Capital letter height: comfortable from '+Math.round(d/0.12)+' mm, reading limit about '+Math.round(d/0.3)+' mm.';
var u=(+$('w').value||100)-60,n=+$('n').value||1,k=+$('f').value,c=k*u/n;
$('o2').textContent='A line '+u+' mm wide fits capitals up to ~'+Math.round(c)+' mm tall, comfortable to read from '+Math.round(c*0.12)+' m.';}
['d','w','n','f'].forEach(function(i){$(i).addEventListener('input',r)});r();})();</script>"""

    check = table(["Requirement", "In the constructor's file"],
                  [["CMYK color, no RGB", "Yes"], ["Fonts as outlines", "Yes"], ["Scale 1:1", "Yes, the page size equals the banner size"],
                   ["Safe margin", "30 mm from the edge"], ["Bleed / hem allowance", "No"], ["Embedded color profile", "No"]])

    pay = table(["Where the card was issued", "What usually works"],
                [["Russia", "Cards of Russian banks"],
                 ["Belarus", "Belkart; Mir cards of local banks"],
                 ["Tajikistan", "Korti Milli; Mir cards of local banks"],
                 ["Armenia, Kazakhstan, Kyrgyzstan", "Mir cards issued by banks of these countries (YooKassa keeps a list of partner banks)"],
                 ["Abkhazia, South Ossetia", "APRA, Express Pay"],
                 ["Anywhere else", "International Visa and Mastercard are not named in YooKassa's list"]])

    tok = {"{{SIZES_EN}}": sizes, "{{DIST_EN}}": dist, "{{CALC_EN}}": lambda: calc, "{{CHECK_EN}}": lambda: check, "{{PAY_EN}}": lambda: pay}

    pages = [
        dict(slug="en/banner-sizes", lang="en", title="Banner sizes: standard formats, area and grommets",
             desc="Standard banner sizes from 1×0.5 to 3×3 m in millimetres and feet: area and the number of grommets at 30 and 50 cm spacing. Custom size: 100 to 3000 mm per side.",
             h1="Banner sizes: which one to choose", related=["en/text-height-by-distance", "en/grommets-and-hem", "en/print-file-requirements"],
             lead="The constructor has eight standard formats and a custom size from 100 to 3000 mm per side. The price of the PDF does not depend on the size.",
             sections=[("Standard formats", ["{{SIZES_EN}}", "The number of grommets follows a simple rule: along each side a whole number of segments no longer than the step, corners shared. Your print shop decides the real layout. Feet are rounded."]),
                       ("How to choose", ["The service limit is 3000 mm per side. A 3×6 m banner cannot be made as one file here: it is made from two panels or in another editor.",
                                          "For the same text, the wider the banner, the larger the letters: the width limits the size, not the height. See the calculator on the page about text height."])],
             faq=[("Which comes first, width or height?", "Width first, height second: a 3×2 m banner is 3000 mm wide and 2000 mm high. The constructor uses the same order."),
                  ("Can I make a non-standard size?", "Yes, any value from 100 to 3000 mm per side. The PDF costs 299 RUB; see <a href=\"/en/payment-methods/\">payment methods</a>."),
                  ("Are hem and grommets included in the size?", "The PDF page size equals the banner size and has no allowances. Ask your print shop whether the hem is added to the size or included in it.")]),
        dict(slug="en/text-height-by-distance", lang="en", title="Text height on a banner by distance: table and calculator",
             desc="What letter height a banner needs to be readable from 10, 20 or 50 metres. A table, a calculator and the maximum height by banner width.",
             h1="Text height on a banner by viewing distance", related=["en/banner-sizes", "en/print-file-requirements"],
             lead="Two rules of thumb: text is comfortable to read at about 25 mm of capital height per 3 m of distance, and the reading limit is about 1 mm per 0.3 m. These are guidelines, not a standard: the result depends on the font, contrast and lighting.",
             sections=[("Table", ["{{DIST_EN}}"]),
                       ("Calculator", ["{{CALC_EN}}", "The second result is an estimate: the capital height as a share of line width per character is taken as 1.17 for ordinary sans-serif fonts, 1.56 for narrow ones and 1.09 for Caveat (in capitals)."]),
                       ("For a moving viewer", ["Beside a road the text has to be read in a couple of seconds. At 60 km/h (about 17 m/s) that is roughly 35 to 50 m: a comfortable letter height is 300 to 400 mm, so there must be few lines."])],
             faq=[("Why does a long phone number come out small?", "A line is limited by the banner width: the more characters, the smaller the type. Shorten the text or use a wider banner.")]),
        dict(slug="en/grommets-and-hem", lang="en", title="Banner grommets and hem: spacing, count and what the file contains",
             desc="How many grommets a 2×1, 3×2 or other banner needs at 30 and 50 cm spacing, and how the hem relates to the layout size.",
             h1="Banner grommets and hem", related=["en/banner-sizes", "en/print-file-requirements"],
             lead="Grommets and hem are made by the print shop after printing. They are not in the PDF from the constructor: the page size equals the banner size and the text keeps 30 mm from the edge.",
             sections=[("How many grommets", ["{{SIZES_EN}}", "A spacing of 30 to 50 cm is most common; for windy places choose the smaller one. This is a guideline, the print shop decides."]),
                       ("Hem", ["The hem is usually welded or glued around the perimeter. Before ordering, ask whether it is included in the stated size or added on top, otherwise the banner will be smaller than intended."])],
             faq=[("Where are grommets placed?", "Around the perimeter, usually in the corners and at equal spacing along the sides.")]),
        dict(slug="en/print-file-requirements", lang="en", title="Banner print file requirements: a checklist",
             desc="What a banner file needs for the print shop: CMYK, outlined fonts, 1:1 scale, margins. What the constructor's PDF has and what it does not.",
             h1="Banner print file requirements", related=["en/banner-sizes", "en/text-height-by-distance", "en/grommets-and-hem"],
             lead="A print shop accepts a PDF when the color is CMYK, fonts are outlined and the page size equals the banner size. The checklist below shows which of these the constructor's file has.",
             sections=[("Checklist", ["{{CHECK_EN}}"]),
                       ("What the file does not have", ["No hem or trim allowance, no embedded color profile and no raster images. Ink values are set directly, so the final color conversion is decided by the print shop's RIP. Requirements differ between print shops: ask yours before ordering."]),
                       ("How to check a PDF", ["Fonts: the pdffonts command prints an empty table if the text is outlined. Size: open the document properties in Acrobat and compare with the banner size."])],
             faq=[("Do I need PDF/X?", "It depends on the print shop. Ask which format it accepts.")]),
        dict(slug="en/payment-methods", lang="en", title="Paying for the banner PDF: which cards work",
             desc="Which cards can pay for the 299 RUB banner PDF: cards issued in Russia, Mir, Belkart, Korti Milli, APRA and Express Pay. International Visa and Mastercard are not accepted yet.",
             h1="Paying for the banner PDF: which cards work", related=["en/banner-sizes", "en/print-file-requirements"],
             lead="The preview is free; only the PDF file is paid, 299 RUB, regardless of size. Payment goes through YooKassa, and its list of accepted cards is limited.",
             sections=[("Which cards are accepted", ["According to YooKassa it accepts cards issued in Russia, Mir cards of banks in some countries, and Belkart, Korti Milli, Express Pay and APRA.", "{{PAY_EN}}",
                                                      "This is a guideline: the list of banks changes and the exact answer depends on your bank. If a payment fails, try another card or contact us."]),
                       ("What is not accepted", ["International Visa and Mastercard cards are not named in YooKassa's list, so they cannot be used now. The preview stays free. The checkout page is in Russian."]),
                       ("How to check in advance", ["The simplest way is to try: build the layout and go to the payment screen. Money is not charged until the payment is confirmed, and the file is issued right after payment. For other ways to pay, <a href=\"https://t.me/ale007xd\">write to us</a>."])],
             faq=[("Can I pay from Kazakhstan or Armenia?", "If you have a Mir card issued by a bank on YooKassa's partner list, the payment should go through. The list changes, so we cannot promise the result in advance."),
                  ("Can I pay with a Visa or Mastercard issued outside Russia?", "Not now: such cards are not named in YooKassa's list.")]),
    ]
    return pages, tok
