/* voronin.app consent banner for analytics (Google Analytics 4, Consent Mode v2, basic mode).
 *
 *   <script defer src="/static/consent.js" data-ga="G-XXXXXXX" data-privacy="https://id.voronin.app/privacy"></script>
 *   optional: data-voice="ty" (lol: «ти»), data-domain="voronin.app" (shared choice, default on *.voronin.app),
 *             data-path="/characters/:id" + data-title="Лист персонажа" (template instead of the real path and
 *             title, for pages with ids or names in them), data-pageview="manual"
 *             (no automatic page view: the SPA sends page_view itself on every route, see docs/guide/analytics.md)
 *
 * Until the person chooses «Дозволити аналітику», gtag.js is NOT loaded: no request goes to Google.
 * The choice is a cookie `vo_consent=granted|denied` on .voronin.app for 365 days, so one answer
 * covers every site of the family. «Лише необхідні» after a grant removes the _ga cookies.
 * Any element with [data-consent-open] reopens the banner (the footer link «Налаштування cookies»).
 * Styles: css/components.css («Consent»). window.VoConsent = { get, open, set, page, event }:
 * SPAs call VoConsent.page("/e/:id", "Картка") on every route and VoConsent.event("entry_publish", {kind}).
 */
(function () {
  "use strict";
  var NAME = "vo_consent", DAYS = 365;
  var me = document.currentScript || document.querySelector("script[data-ga][src*='consent']");
  var cfg = me ? me.dataset : {};
  var host = location.hostname;
  var domain = cfg.domain || (/(^|\.)voronin\.app$/.test(host) ? "voronin.app" : "");
  var TEXT = {
    vy: { text: "Сайти voronin.app рахують відвідування через Google Analytics, щоб знати, що корисне. Cookies аналітики ставимо лише з вашої згоди; вибір діє на всіх сайтах voronin.app рік.",
          more: "Політика конфіденційності", yes: "Дозволити аналітику", no: "Лише необхідні", label: "Згода на аналітику" },
    ty: { text: "Сайти voronin.app рахують відвідування через Google Analytics, щоб знати, що корисне. Cookies аналітики ставимо лише з твоєї згоди; вибір діє на всіх сайтах voronin.app рік.",
          more: "Політика конфіденційності", yes: "Дозволити аналітику", no: "Лише необхідні", label: "Згода на аналітику" }
  };
  var t = TEXT[cfg.voice === "ty" ? "ty" : "vy"];

  function read() {
    var m = document.cookie.match(/(?:^|; )vo_consent=(granted|denied)/);
    return m ? m[1] : null;
  }
  function cookie(name, value, maxAge) {
    document.cookie = name + "=" + value + "; max-age=" + maxAge + "; path=/; SameSite=Lax" +
      (location.protocol === "https:" ? "; Secure" : "") + (domain ? "; domain=" + domain : "");
  }
  function dropGa() {
    document.cookie.split("; ").forEach(function (c) {
      var n = c.split("=")[0];
      if (n === "_ga" || n.indexOf("_ga_") === 0) {
        cookie(n, "", 0);
        document.cookie = n + "=; max-age=0; path=/";
      }
    });
  }
  var loaded = false, fields = {};
  function loadGa() {
    if (loaded || !cfg.ga) return;
    loaded = true;
    window.dataLayer = window.dataLayer || [];
    window.gtag = window.gtag || function () { window.dataLayer.push(arguments); };
    window.gtag("consent", "default", { ad_storage: "denied", ad_user_data: "denied", ad_personalization: "denied", analytics_storage: "granted" });
    window.gtag("js", new Date());
    // page_location / page_title / page_referrer are what every later event carries (dl / dt / dr),
    // so they must never carry ids or names. data-path / data-title give a template («/characters/:id»,
    // «Лист персонажа»); in manual mode (SPA) the defaults are «/» and the site's name until the service
    // calls VoConsent.page(template, title). The referrer is cut to its origin.
    var manual = cfg.pageview === "manual";
    var ref = "";
    try { ref = document.referrer ? new URL(document.referrer).origin + "/" : ""; } catch (e) { ref = ""; }
    // `set` (not config) is what every later event, including the automatic enhanced-measurement ones
    // (page_view, scroll, click, view_search_results, form_*, file_download), reads dl / dt / dr from.
    fields = {
      page_location: location.origin + (cfg.path || (manual ? "/" : location.pathname)),
      page_title: cfg.title || (manual || cfg.path ? location.hostname : document.title),
      page_referrer: ref
    };
    window.gtag("set", fields);
    // The Google tag may ignore on-page config (stream setting «Ignore duplicate instances of on-page
    // configuration»), so the first page view is sent as an explicit event with the fields, not by config.
    window.gtag("config", cfg.ga, {
      allow_google_signals: false, allow_ad_personalization_signals: false, send_page_view: false
    });
    if (!manual) window.gtag("event", "page_view", fields);
    var s = document.createElement("script");
    s.async = true;
    s.src = "https://www.googletagmanager.com/gtag/js?id=" + encodeURIComponent(cfg.ga);
    document.head.appendChild(s);
  }
  function apply(v) {
    if (v === "granted") loadGa();
    else {
      if (typeof window.gtag === "function") window.gtag("consent", "update", { analytics_storage: "denied" });
      dropGa();
    }
    document.dispatchEvent(new CustomEvent("vo:consent", { detail: v }));
  }

  var box = null, lastFocus = null;
  function build() {
    box = document.createElement("section");
    box.className = "vo-consent";
    box.setAttribute("aria-label", t.label);
    box.hidden = true;
    var p = document.createElement("p");
    p.className = "vo-consent-text";
    p.textContent = t.text + " ";
    if (cfg.privacy) {
      var a = document.createElement("a");
      a.className = "vo-link";
      a.href = cfg.privacy;
      a.textContent = t.more;
      p.appendChild(a);
      p.appendChild(document.createTextNode("."));
    }
    var row = document.createElement("div");
    row.className = "vo-actions";
    [["granted", t.yes], ["denied", t.no]].forEach(function (b) {
      var btn = document.createElement("button");
      btn.type = "button";
      btn.className = "vo-btn vo-btn-secondary";
      btn.textContent = b[1];
      btn.addEventListener("click", function () { set(b[0]); });
      row.appendChild(btn);
    });
    box.appendChild(p);
    box.appendChild(row);
    document.body.appendChild(box);
  }
  function open() {
    if (!box) build();
    lastFocus = document.activeElement;
    box.hidden = false;
    var first = box.querySelector("button");
    if (first) first.focus();
  }
  function close() {
    if (box) box.hidden = true;
    if (lastFocus && lastFocus.focus) lastFocus.focus();
  }
  function set(v) {
    cookie(NAME, v, DAYS * 86400);
    apply(v);
    close();
  }

  // SPA helpers: page() re-sets (gtag "set") the fields every later event inherits (template path + generic
  // title) and sends page_view with them; event() sends only after consent, with the same fields passed
  // explicitly. Both do nothing before consent. Checked against real collect hits (dl / dt / dr).
  function page(path, title) {
    if (read() !== "granted" || !cfg.ga || typeof window.gtag !== "function") return;
    fields = { page_location: location.origin + path, page_title: title || location.hostname, page_referrer: "" };
    window.gtag("set", fields);
    window.gtag("event", "page_view", fields);
  }
  function event(name, params) {
    if (read() !== "granted" || typeof window.gtag !== "function") return;
    window.gtag("event", name, Object.assign({}, fields, params || {}));
  }
  window.VoConsent = { get: read, open: open, set: set, page: page, event: event };
  function init() {
    document.addEventListener("click", function (e) {
      var el = e.target.closest && e.target.closest("[data-consent-open]");
      if (el) { e.preventDefault(); open(); }
    });
    var v = read();
    if (v) apply(v); else open();
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
