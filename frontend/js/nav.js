/* SCRUM-69 (round 3): behaviour for the shared patient menu.
   - only one menu group is open at a time
   - a click outside or the Escape key closes it
   - every Logout link clears the stored sign-in and returns to the login page */
(function () {
    "use strict";

    // UAT (SCRUM-68): every patient page loads this file, so it also guards
    // the page. With no sign-in the page is replaced by the login page, also
    // when the browser shows it again from its back/forward cache.
    function signedIn() {
        try {
            return !!localStorage.getItem("access_token");
        } catch (error) {
            return false;
        }
    }

    function guard() {
        if (!signedIn()) window.location.replace("login.html");
    }

    guard();
    window.addEventListener("pageshow", guard);

    function groups() {
        return Array.prototype.slice.call(document.querySelectorAll(".app-nav .nav-group"));
    }

    function closeAll(except) {
        groups().forEach(function (group) {
            if (group !== except) group.removeAttribute("open");
        });
    }

    function init() {
        groups().forEach(function (group) {
            group.addEventListener("toggle", function () {
                if (group.open) closeAll(group);
            });
        });

        document.addEventListener("click", function (event) {
            if (!event.target.closest(".app-nav .nav-group")) closeAll(null);
        });

        document.addEventListener("keydown", function (event) {
            if (event.key === "Escape") closeAll(null);
        });

        document.querySelectorAll("[data-nav-logout]").forEach(function (link) {
            link.addEventListener("click", function (event) {
                event.preventDefault();
                ["access_token", "session_token", "user", "dietrx_user"].forEach(function (key) {
                    localStorage.removeItem(key);
                });
                window.location.replace("login.html");
            });
        });
    }

    // ------------------------------------------------------------------ //
    // Notification bell (alerts): a bell with an unread badge on every
    // patient page. Every minute it checks the reminder/safety feed. A new
    // alert rings the bell, plays a short tone, vibrates a phone, shows an
    // in-page pop-up and, when the patient allowed it, a system notification
    // (desktop / phone browser) even when DietRx is in a background tab.
    // ------------------------------------------------------------------ //
    var BELL_POLL_MS = 60000;
    var SEEN_KEY = "dietrx_bell_seen";
    var ICONS = { MEAL: "🍽️", WATER: "💧", MEDICATION: "💊", EXERCISE: "🏃", GOAL: "🎯" };
    var bell = null, audioCtx = null, firstLoad = true, pollTimer = null, stopped = false;

    function apiBase() {
        return typeof API_BASE_URL !== "undefined" ? API_BASE_URL : window.location.origin;
    }

    function pad(n) { return (n < 10 ? "0" : "") + n; }
    function localDate() { var d = new Date(); return d.getFullYear() + "-" + pad(d.getMonth() + 1) + "-" + pad(d.getDate()); }
    function localTime() { var d = new Date(); return pad(d.getHours()) + ":" + pad(d.getMinutes()); }

    function esc(text) {
        return String(text == null ? "" : text).replace(/[&<>"']/g, function (c) {
            return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
        });
    }

    function readSeen() {
        try { return JSON.parse(localStorage.getItem(SEEN_KEY) || "[]"); } catch (e) { return []; }
    }
    function writeSeen(ids) {
        try { localStorage.setItem(SEEN_KEY, JSON.stringify(ids.slice(-300))); } catch (e) { /* storage full or blocked */ }
    }

    function iconFor(item) {
        if (item.category === "SAFETY") return item.severity === "HIGH" ? "⚠️" : "🛡️";
        return ICONS[item.reminder_type] || "🔔";
    }

    function bellRequest(path, options) {
        var headers = { "Content-Type": "application/json" };
        var token = localStorage.getItem("access_token");
        if (token) headers.Authorization = "Bearer " + token;
        var init = Object.assign({ headers: headers, dietrxQuiet: true }, options || {});
        return fetch(apiBase() + path, init).then(function (res) {
            if (res.status === 401 || res.status === 403) { stopped = true; throw new Error("signed out"); }
            if (!res.ok) throw new Error("HTTP " + res.status);
            return res.json();
        });
    }

    function buildBell() {
        var nav = document.querySelector(".site-header nav.app-nav");
        if (!nav || nav.querySelector("[data-nav-bell]")) return null;
        var wrap = document.createElement("div");
        wrap.className = "nav-bell";
        wrap.setAttribute("data-nav-bell", "");
        wrap.innerHTML =
            '<button type="button" class="nav-bell-btn" aria-label="Notifications" aria-haspopup="true" aria-expanded="false">' +
            '<svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true"><path fill="currentColor" d="M12 22a2.5 2.5 0 0 0 2.45-2h-4.9A2.5 2.5 0 0 0 12 22Zm7-6V11a7 7 0 0 0-5.5-6.84V3.5a1.5 1.5 0 0 0-3 0v.66A7 7 0 0 0 5 11v5l-1.7 1.7A1 1 0 0 0 4 19.4h16a1 1 0 0 0 .7-1.7Z"/></svg>' +
            '<span class="nav-bell-badge" hidden>0</span></button>' +
            '<div class="nav-bell-panel" role="dialog" aria-label="Notifications" hidden>' +
            '<div class="nb-head"><strong>Notifications</strong><span class="nb-sub">Today</span></div>' +
            '<div class="nb-permission" hidden><p>Get an alert on this device when a reminder or safety warning is due.</p>' +
            '<button type="button" class="nb-allow">🔔 Turn on alerts</button></div>' +
            '<ul class="nb-list"><li class="nb-empty">Checking…</li></ul>' +
            '<a class="nb-all" href="notifications.html">See all reminders →</a></div>';
        var logout = nav.querySelector("[data-nav-logout]");
        nav.insertBefore(wrap, logout || null);

        var toasts = document.createElement("div");
        toasts.className = "nb-toasts";
        toasts.setAttribute("aria-live", "assertive");
        document.body.appendChild(toasts);
        return { wrap: wrap, btn: wrap.querySelector(".nav-bell-btn"), badge: wrap.querySelector(".nav-bell-badge"),
                 panel: wrap.querySelector(".nav-bell-panel"), list: wrap.querySelector(".nb-list"),
                 perm: wrap.querySelector(".nb-permission"), toasts: toasts };
    }

    function updatePermissionBox() {
        if (!bell) return;
        var supported = "Notification" in window;
        var box = bell.perm;
        if (!supported) { box.hidden = true; return; }
        if (Notification.permission === "default") {
            box.hidden = false;
        } else if (Notification.permission === "denied") {
            box.hidden = false;
            box.innerHTML = "<p>Alerts are blocked for this site. Allow notifications in the browser's site settings to get them.</p>";
        } else {
            box.hidden = true;
        }
    }

    function setOpen(open) {
        bell.panel.hidden = !open;
        bell.btn.setAttribute("aria-expanded", open ? "true" : "false");
        if (open) { closeAll(null); updatePermissionBox(); loadFeed(); }
    }

    function unlockAudio() {
        if (audioCtx) return;
        var Ctx = window.AudioContext || window.webkitAudioContext;
        if (Ctx) { try { audioCtx = new Ctx(); } catch (e) { audioCtx = null; } }
    }

    function chime(urgent) {
        if (!audioCtx) return;
        try {
            var notes = urgent ? [880, 660, 880] : [784, 1047];
            notes.forEach(function (freq, i) {
                var o = audioCtx.createOscillator(), g = audioCtx.createGain();
                var t = audioCtx.currentTime + i * 0.18;
                o.type = "sine"; o.frequency.value = freq;
                g.gain.setValueAtTime(0.0001, t);
                g.gain.exponentialRampToValueAtTime(0.18, t + 0.02);
                g.gain.exponentialRampToValueAtTime(0.0001, t + 0.16);
                o.connect(g); g.connect(audioCtx.destination);
                o.start(t); o.stop(t + 0.17);
            });
        } catch (e) { /* sound is optional */ }
    }

    function systemNotify(title, body, tag) {
        if (!("Notification" in window) || Notification.permission !== "granted") return;
        try {
            var n = new Notification(title, { body: body || "", tag: tag, icon: "../assets/images/dietrx-logo.png" });
            n.onclick = function () { window.focus(); window.location.href = "notifications.html"; n.close(); };
        } catch (e) { /* some phones only allow notifications from an installed app */ }
    }

    function toast(item) {
        var el = document.createElement("div");
        el.className = "nb-toast" + (item.category === "SAFETY" ? " is-safety" : "");
        el.innerHTML = '<span class="nb-toast-icon">' + iconFor(item) + '</span><div><strong>' + esc(item.title) + '</strong>' +
            (item.message ? '<p>' + esc(item.message) + '</p>' : '') +
            '<div class="nb-toast-actions"><button type="button" data-ack="' + item.event_id + '" data-action="DONE">✓ Done</button>' +
            '<a href="notifications.html">Open</a></div></div><button type="button" class="nb-toast-x" aria-label="Close">×</button>';
        bell.toasts.appendChild(el);
        var remove = function () { el.classList.add("out"); setTimeout(function () { el.remove(); }, 250); };
        el.querySelector(".nb-toast-x").addEventListener("click", remove);
        el.querySelector("[data-ack]").addEventListener("click", function () { ack(item.event_id, "DONE").then(remove); });
        setTimeout(remove, item.category === "SAFETY" ? 15000 : 9000);
    }

    function ring(urgent) {
        bell.btn.classList.remove("ringing");
        void bell.btn.offsetWidth; // restart the animation
        bell.btn.classList.add("ringing");
        chime(urgent);
        if (navigator.vibrate) { try { navigator.vibrate(urgent ? [250, 120, 250, 120, 250] : [200, 100, 200]); } catch (e) { /* ignore */ } }
    }

    function alertNew(items) {
        var seen = readSeen();
        var fresh = items.filter(function (i) { return !i.acknowledged_at && seen.indexOf(i.event_id) === -1; });
        if (fresh.length) {
            var urgent = fresh.some(function (i) { return i.category === "SAFETY"; });
            ring(urgent);
            if (fresh.length > 2) {
                systemNotify(fresh.length + " new DietRx alerts", fresh.map(function (i) { return i.title; }).slice(0, 4).join(" · "), "dietrx-batch");
            } else {
                fresh.forEach(function (i) { systemNotify(i.title, i.message, "dietrx-" + i.event_id); });
            }
            // show pop-ups for new alerts (on the first check of a page, only the latest two)
            (firstLoad ? fresh.slice(0, 2) : fresh).forEach(toast);
        }
        writeSeen(seen.concat(fresh.map(function (i) { return i.event_id; })));
    }

    function render(data) {
        var items = (data && data.items) || [];
        var unread = items.filter(function (i) { return !i.acknowledged_at; });
        var urgent = unread.some(function (i) { return i.category === "SAFETY"; });
        bell.badge.hidden = unread.length === 0;
        bell.badge.textContent = unread.length > 9 ? "9+" : String(unread.length);
        bell.btn.classList.toggle("has-unread", unread.length > 0);
        bell.btn.classList.toggle("is-urgent", urgent);
        bell.btn.setAttribute("aria-label", unread.length ? "Notifications, " + unread.length + " unread" : "Notifications");
        var base = document.title.replace(/^\(\d+\+?\)\s*/, "");
        document.title = unread.length ? "(" + unread.length + ") " + base : base;

        if (!items.length) {
            bell.list.innerHTML = '<li class="nb-empty">🌿 All clear. Reminders appear here when their time comes.</li>';
            return;
        }
        bell.list.innerHTML = items.slice(0, 6).map(function (i) {
            var done = !!i.acknowledged_at;
            return '<li class="nb-item' + (done ? " is-done" : "") + (i.category === "SAFETY" ? " is-safety" : "") + '">' +
                '<span class="nb-icon">' + iconFor(i) + '</span><div class="nb-body"><strong>' + esc(i.title) + '</strong>' +
                (i.message ? '<p>' + esc(i.message) + '</p>' : '') +
                (done ? '<small>' + esc((i.ack_action || "DONE").toLowerCase()) + '</small>' :
                    '<div class="nb-actions"><button type="button" data-ack="' + i.event_id + '" data-action="DONE">✓ Done</button>' +
                    '<button type="button" data-ack="' + i.event_id + '" data-action="DISMISSED">Dismiss</button></div>') +
                '</div></li>';
        }).join("");
    }

    function ack(id, action) {
        return bellRequest("/api/notifications/events/" + id + "/ack", { method: "POST", body: JSON.stringify({ action: action }) })
            .then(loadFeed).catch(function () { /* keep the bell quiet on errors */ });
    }

    function loadFeed() {
        if (!bell || stopped || !localStorage.getItem("access_token")) return Promise.resolve();
        return bellRequest("/api/notifications/feed?client_date=" + localDate() + "&client_time=" + localTime())
            .then(function (data) { render(data); alertNew(data.items || []); firstLoad = false; })
            .catch(function () {
                if (firstLoad) bell.list.innerHTML = '<li class="nb-empty">Notifications are not available right now.</li>';
            });
    }

    function initBell() {
        bell = buildBell();
        if (!bell) return;
        bell.btn.addEventListener("click", function (event) {
            event.stopPropagation();
            unlockAudio();
            setOpen(bell.panel.hidden);
        });
        bell.panel.addEventListener("click", function (event) {
            event.stopPropagation();
            var b = event.target.closest("[data-ack]");
            if (b) ack(b.dataset.ack, b.dataset.action);
            if (event.target.closest(".nb-allow") && "Notification" in window) {
                Notification.requestPermission().then(function () {
                    updatePermissionBox();
                    if (Notification.permission === "granted") systemNotify("DietRx alerts are on", "You will be alerted when a reminder or safety warning is due.", "dietrx-on");
                });
            }
        });
        document.addEventListener("click", function () { if (bell && !bell.panel.hidden) setOpen(false); });
        document.addEventListener("keydown", function (event) { if (event.key === "Escape" && bell && !bell.panel.hidden) setOpen(false); });
        // browsers allow sound only after the person has interacted with the page
        ["pointerdown", "keydown"].forEach(function (type) { document.addEventListener(type, unlockAudio, { once: true }); });
        document.addEventListener("visibilitychange", function () { if (!document.hidden) loadFeed(); });
        loadFeed();
        pollTimer = setInterval(loadFeed, BELL_POLL_MS);
    }

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", function () { init(); initBell(); });
    } else {
        init();
        initBell();
    }
})();
