/* Собственный счётчик событий: без cookie и идентификаторов посетителя.
 *
 * Отправляет на /api/beat только название события, страницу, категорию источника
 * (yandex / google / direct / internal / other) и короткую метку (id примера, канал связи,
 * страница-источник). Сервер лишь увеличивает суммарный счётчик за день: IP и User-Agent
 * не сохраняются, связать события одного посетителя нельзя.
 *
 * В браузере счётчик хранит только два значения: флаг отключения nt (localStorage) и метку первого
 * входа ft (sessionStorage, живёт до закрытия вкладки): откуда пришли в эту сессию, например google
 * или utm-avito. Метка нужна, чтобы оплату и выдачу файла можно было отнести к источнику, а не к
 * внутренней странице. Идентификатора посетителя в ней нет. См. /privacy/.
 */
(function (w, d) {
  "use strict";

  var ENDPOINT = "/api/beat";
  var FUNNEL = { preview_generated: 1, start_order: 1, payment_started: 1, download_success: 1, prefill: 1 };
  var SAFE = /^[A-Za-z0-9\/._-]{0,64}$/;

  // Метка кампании из ?utm_source=...: только короткое слово (avito, telegram, vk), остальные UTM не читаем.
  // Ничего не сохраняется: метка живёт в этой загрузке страницы и уходит вместе с событиями и заказом.
  var UTM_RE = /^[a-z0-9_-]{1,24}$/;
  function utmLabel() {
    try {
      var v = new URLSearchParams(w.location.search).get("utm_source");
      v = v ? v.toLowerCase() : "";
      return UTM_RE.test(v) ? "utm-" + v : "";
    } catch (e) { return ""; }
  }

  function classify() {
    var ref = d.referrer;
    if (!ref) return { source: "direct", entry: "direct" };
    var url;
    try { url = new URL(ref); } catch (e) { return { source: "other", entry: "other" }; }
    var host = url.hostname;
    if (host === w.location.hostname) {
      var path = url.pathname;
      return { source: "internal", entry: SAFE.test(path) ? path : "internal" };
    }
    if (/(^|\.)(yandex|ya)\.(ru|com|by|kz|uz)$/.test(host)) return { source: "yandex", entry: "yandex" };
    if (/(^|\.)google\./.test(host)) return { source: "google", entry: "google" };
    return { source: "other", entry: "other" };
  }

  var origin = classify();
  var utm = utmLabel();
  // Метка кампании важнее реферера: источник (категория) остаётся прежним, а метка входа становится utm-<имя>.
  if (utm) origin.entry = utm;

  // Первый вход (first-touch) в sessionStorage, ключ ft: метка источника, с которым открыта вкладка.
  // Внешний переход, прямой заход или UTM перезаписывают её; переходы по сайту её сохраняют, и тогда
  // метка входа = ft + страница-источник (google/razmery-bannerov/). Если не влезает в 64 знака, только ft.
  function readFirstTouch() {
    try {
      var v = w.sessionStorage.getItem("ft");
      return v && SAFE.test(v) ? v : "";
    } catch (e) { return ""; }
  }
  function writeFirstTouch(v) {
    try { w.sessionStorage.setItem("ft", v); } catch (e) { /* хранилище недоступно: работаем без метки */ }
  }

  // Не считаем роботов и автоматизацию, а также тех, кто включил «Не отслеживать» (DNT) или
  // Global Privacy Control. Владелец отключает счётчик у себя, открыв любую страницу с ?notrack=1:
  // в localStorage остаётся флаг nt (только он, больше счётчик ничего не сохраняет).
  var ROBOT = /bot|crawl|spider|slurp|headless|lighthouse|pagespeed|inspectiontool|googleother|facebookexternalhit|preview/i;

  function optedOut() {
    try {
      if (/[?&]notrack=1(&|$)/.test(w.location.search)) w.localStorage.setItem("nt", "1");
      return w.localStorage.getItem("nt") === "1";
    } catch (e) { return false; }
  }

  var nav = w.navigator || {};
  var disabled = ROBOT.test(nav.userAgent || "") || nav.webdriver === true ||
    nav.doNotTrack === "1" || w.doNotTrack === "1" || nav.globalPrivacyControl === true || optedOut();

  if (!disabled) {
    if (origin.source !== "internal" || utm) {
      writeFirstTouch(origin.entry);
    } else {
      var ft = readFirstTouch();
      if (ft) {
        var composed = ft + origin.entry;
        origin.entry = SAFE.test(composed) && composed.length <= 64 ? composed : ft;
      }
    }
  }

  function track(event, detail) {
    if (disabled) return;
    try {
      if (detail === undefined) detail = FUNNEL[event] ? origin.entry : "";
      var body = JSON.stringify({ event: event, page: w.location.pathname, source: origin.source, detail: String(detail) });
      if (navigator.sendBeacon) {
        navigator.sendBeacon(ENDPOINT, new Blob([body], { type: "application/json" }));
      } else {
        fetch(ENDPOINT, { method: "POST", headers: { "Content-Type": "application/json" }, body: body, keepalive: true });
      }
    } catch (e) { /* статистика не должна ломать страницу */ }
  }

  w.track = track;
  // Метка входа уходит вместе с заказом, чтобы сервер сам посчитал оплату и выдачу файла.
  w.trackEntry = function () { return disabled ? "" : origin.entry; };

  d.addEventListener("click", function (e) {
    var el = e.target.closest && e.target.closest("[data-track]");
    if (el) track(el.getAttribute("data-track"), el.getAttribute("data-track-detail") || "");
  });

  track("pageview", utm);
})(window, document);
