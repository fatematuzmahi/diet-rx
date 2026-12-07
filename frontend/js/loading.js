/* DietRx: loading feedback on every page.
   - A thin green bar at the top and a "Loading..." chip appear while any request
     to the server takes longer than a moment (so a slow click never looks frozen).
   - The button that started the work shows a small spinner until it finishes.
   - Opening another page shows a soft overlay with a spinner until it loads.
   Load this file in <head>, before the page's own scripts. Requests made with
   { dietrxQuiet: true } (background checks such as the bell) show nothing. */
(function () {
    "use strict";
    if (window.__dietrxLoading) return;
    window.__dietrxLoading = true;

    var SHOW_AFTER_MS = 200;
    var css = [
        ".ld-topbar{position:fixed;top:0;left:0;right:0;height:3px;z-index:9999;overflow:hidden;opacity:0;transition:opacity .2s;pointer-events:none}",
        ".ld-topbar.on{opacity:1}",
        ".ld-topbar::before{content:'';position:absolute;top:0;bottom:0;left:-40%;width:40%;background:linear-gradient(90deg,transparent,#1f8f5f,#46b37a,transparent);animation:ld-slide 1.1s ease-in-out infinite}",
        "@keyframes ld-slide{to{left:100%}}",
        ".ld-chip{position:fixed;right:18px;bottom:18px;z-index:9999;display:flex;align-items:center;gap:10px;padding:10px 16px;border-radius:999px;background:#ffffff;color:#17543a;font:600 14px/1 Arial,sans-serif;box-shadow:0 8px 24px rgba(20,70,45,.18);opacity:0;transform:translateY(8px);transition:opacity .2s,transform .2s;pointer-events:none}",
        ".ld-chip.on{opacity:1;transform:none}",
        ".ld-spin{width:18px;height:18px;border-radius:50%;border:2.5px solid #cfe9db;border-top-color:#1f8f5f;animation:ld-rot .7s linear infinite;flex:none}",
        "@keyframes ld-rot{to{transform:rotate(360deg)}}",
        ".ld-busy{position:relative;pointer-events:none;opacity:.85}",
        ".ld-busy::after{content:'';display:inline-block;width:14px;height:14px;margin-left:8px;vertical-align:-2px;border-radius:50%;border:2px solid currentColor;border-right-color:transparent;animation:ld-rot .7s linear infinite}",
        ".ld-page{position:fixed;inset:0;z-index:9998;display:flex;align-items:center;justify-content:center;background:rgba(246,250,247,.55);backdrop-filter:blur(1.5px);opacity:0;transition:opacity .15s;pointer-events:none}",
        ".ld-page.on{opacity:1;pointer-events:auto}",
        ".ld-page .ld-spin{width:42px;height:42px;border-width:4px}",
        "@media (prefers-reduced-motion:reduce){.ld-topbar::before,.ld-spin,.ld-busy::after{animation-duration:2.5s}}"
    ].join("");

    var inflight = 0, showTimer = null, bar, chip, overlay, pageTimer = null;
    var lastPress = { el: null, at: 0 };
    var busyButtons = [];

    function build() {
        if (bar) return;
        var style = document.createElement("style");
        style.textContent = css;
        document.head.appendChild(style);
        bar = document.createElement("div");
        bar.className = "ld-topbar";
        chip = document.createElement("div");
        chip.className = "ld-chip";
        chip.setAttribute("role", "status");
        chip.setAttribute("aria-live", "polite");
        chip.innerHTML = '<span class="ld-spin" aria-hidden="true"></span><span>Loading…</span>';
        overlay = document.createElement("div");
        overlay.className = "ld-page";
        overlay.setAttribute("aria-hidden", "true");
        overlay.innerHTML = '<span class="ld-spin"></span>';
        document.body.appendChild(bar);
        document.body.appendChild(chip);
        document.body.appendChild(overlay);
    }

    function ready(fn) {
        if (document.body) fn(); else document.addEventListener("DOMContentLoaded", fn);
    }

    function showBusy() {
        ready(function () {
            build();
            if (inflight > 0) { bar.classList.add("on"); chip.classList.add("on"); }
        });
    }

    function clearButtons() {
        busyButtons.forEach(function (b) { b.classList.remove("ld-busy"); b.removeAttribute("aria-busy"); });
        busyButtons = [];
    }

    function markButton(el) {
        if (!el || busyButtons.indexOf(el) !== -1) return;
        el.classList.add("ld-busy");
        el.setAttribute("aria-busy", "true");
        busyButtons.push(el);
    }

    function started() {
        inflight += 1;
        if (lastPress.el && Date.now() - lastPress.at < 600) markButton(lastPress.el);
        if (!showTimer) showTimer = setTimeout(function () { showTimer = null; showBusy(); }, SHOW_AFTER_MS);
    }

    function finished() {
        inflight = Math.max(0, inflight - 1);
        if (inflight > 0) return;
        if (showTimer) { clearTimeout(showTimer); showTimer = null; }
        if (bar) { bar.classList.remove("on"); chip.classList.remove("on"); }
        clearButtons();
    }

    if (window.fetch) {
        var realFetch = window.fetch.bind(window);
        window.fetch = function (input, init) {
            if (init && init.dietrxQuiet) return realFetch(input, init);
            started();
            var p;
            try { p = realFetch(input, init); } catch (e) { finished(); throw e; }
            return p.then(function (r) { finished(); return r; }, function (e) { finished(); throw e; });
        };
    }

    // Remember which button was pressed, so the request it starts can mark it.
    document.addEventListener("click", function (event) {
        var btn = event.target.closest && event.target.closest("button, .button, [role=button], input[type=submit]");
        if (btn) { lastPress.el = btn; lastPress.at = Date.now(); }

        var link = event.target.closest && event.target.closest("a[href]");
        if (!link || event.defaultPrevented || event.button !== 0) return;
        if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
        if (link.target && link.target !== "_self") return;
        if (link.hasAttribute("download")) return;
        var href = link.getAttribute("href") || "";
        if (!href || href.charAt(0) === "#" || /^(mailto:|tel:|javascript:)/i.test(href)) return;
        var url;
        try { url = new URL(link.href, window.location.href); } catch (e) { return; }
        if (url.origin !== window.location.origin) return;
        if (url.pathname === window.location.pathname && url.hash) return;
        // a page change is starting: show the overlay if it takes a moment
        clearTimeout(pageTimer);
        pageTimer = setTimeout(function () {
            if (event.defaultPrevented) return; // a script handled the click itself
            build();
            overlay.classList.add("on");
        }, 120);
    }, true);

    document.addEventListener("submit", function (event) {
        if (event.submitter) { lastPress.el = event.submitter; lastPress.at = Date.now(); }
    }, true);

    // Back/forward cache: a page shown again must not keep the old overlay or spinners.
    window.addEventListener("pageshow", function (event) {
        clearTimeout(pageTimer);
        if (overlay) overlay.classList.remove("on");
        if (event.persisted) { inflight = 0; finished(); }
    });
})();
