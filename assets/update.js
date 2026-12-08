/* Mahalaxmi Agro Services: "A new version is ready" for phones that keep the app open or installed.
 *
 * What it does
 *   - asks /version.json (a few bytes, never cached) when the page opens, now and then while the page is
 *     visible, when the phone comes back online and when the app is brought back to the front;
 *   - when the answer differs from the version this page was loaded with, shows a bar: "A new version is
 *     ready. [Update now] [Later]". Nothing reloads by itself, so nobody loses a half-written bill;
 *   - window.mahCheckUpdate() is what the "Check for updates" buttons call: it says "You have the latest
 *     version" or shows the bar.
 * It is plain JavaScript on purpose: it still works when an old copy of the app and the new server no longer
 * understand each other.
 * serve.py gives every page <meta name="app-version"> and writes /version.json when the server starts.
 */
(function () {
  "use strict";
  if (window.mahCheckUpdate) return;

  var TEXTS = /*texts*/{
    "mr": {
      "checking": "तपासत आहे…",
      "latest": "तुमच्याकडे नवीनतम आवृत्ती आहे.",
      "error": "तपासता आले नाही. इंटरनेट पाहा आणि पुन्हा प्रयत्न करा.",
      "ready": "नवीन आवृत्ती तयार आहे.",
      "hint": "चालू काम जतन करा, मग अपडेट करा.",
      "now": "अपडेट करा",
      "later": "नंतर"
    },
    "hi": {
      "checking": "जाँच रहे हैं…",
      "latest": "आपके पास नवीनतम संस्करण है।",
      "error": "जाँच नहीं हो सकी। इंटरनेट देखें और फिर कोशिश करें।",
      "ready": "नया संस्करण तैयार है।",
      "hint": "चालू काम सेव करें, फिर अपडेट करें।",
      "now": "अपडेट करें",
      "later": "बाद में"
    },
    "en": {
      "checking": "Checking…",
      "latest": "You have the latest version.",
      "error": "Could not check. Check your internet and try again.",
      "ready": "A new version is ready.",
      "hint": "Save your work, then update.",
      "now": "Update now",
      "later": "Later"
    }
  }/*end*/;

  var CFG = window.MAH_UPDATE || {};
  var FIRST_MS = CFG.first || 8000;      // first quiet check after the page opens
  var EVERY_MS = CFG.every || 600000;    // then every 10 minutes while the page is visible
  var GAP_MS = CFG.gap || 120000;        // coming back to the page re-checks when the last check is older than this
  var ID = /^[A-Za-z0-9._-]{1,64}$/;

  var meta = document.querySelector('meta[name="app-version"]');
  var loaded = meta && ID.test(meta.getAttribute("content") || "") ? meta.getAttribute("content") : "";
  var dismissed = "", lastCheck = 0, busy = null, bar = null, toast = null, toastTimer = null;

  function lang() {
    try {
      var raw = window.localStorage.getItem("mah_lang") || "";
      try { raw = JSON.parse(raw); } catch (e) { /* stored as plain text */ }
      if (raw === "hi" || raw === "en" || raw === "mr") return raw;
    } catch (e) { /* storage blocked */ }
    return "mr";
  }
  function say(key) { return (TEXTS[lang()] || TEXTS.mr)[key]; }

  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text) n.textContent = text;
    return n;
  }

  function hideToast() {
    clearTimeout(toastTimer);
    if (toast && toast.parentNode) toast.parentNode.removeChild(toast);
    toast = null;
  }
  function showToast(text, sticky) {
    hideToast();
    toast = el("div", "upd-toast", text);
    toast.id = "upd-toast";
    toast.setAttribute("role", "status");
    toast.setAttribute("aria-live", "polite");
    document.body.appendChild(toast);
    if (!sticky) toastTimer = setTimeout(hideToast, 5000);
  }

  function hideBar() {
    if (bar && bar.parentNode) bar.parentNode.removeChild(bar);
    bar = null;
    document.body.classList.remove("upd-open");
  }
  function showBar(version) {
    hideBar();
    bar = el("div", "upd-bar");
    bar.id = "upd-bar";
    bar.setAttribute("role", "status");
    var text = el("div", "upd-text");
    text.appendChild(el("b", "", say("ready")));
    text.appendChild(el("span", "", say("hint")));
    var actions = el("div", "upd-actions");
    var now = el("button", "btn btn-gold btn-sm", say("now"));
    now.type = "button"; now.id = "upd-now";
    now.addEventListener("click", function () { window.location.reload(); });
    var later = el("button", "btn btn-line btn-sm", say("later"));
    later.type = "button"; later.id = "upd-later";
    later.addEventListener("click", function () { dismissed = version; hideBar(); });
    actions.appendChild(now);
    actions.appendChild(later);
    bar.appendChild(text);
    bar.appendChild(actions);
    document.body.appendChild(bar);
    document.body.classList.add("upd-open");  // room under the page so the bar never covers the last lines or buttons
  }

  function fetchVersion() {
    var ctl = typeof AbortController === "function" ? new AbortController() : null;
    var timer = setTimeout(function () { if (ctl) ctl.abort(); }, 10000);
    return fetch("/version.json?t=" + Date.now(), { cache: "no-store", signal: ctl ? ctl.signal : undefined, headers: { "Accept": "application/json" } })
      .then(function (r) {
        clearTimeout(timer);
        if (!r.ok) throw new Error("http " + r.status);
        return r.json();
      })
      .then(function (j) {
        var v = j && typeof j.version === "string" ? j.version : "";
        if (!ID.test(v)) throw new Error("bad version");
        return v;
      }, function (e) { clearTimeout(timer); throw e; });
  }

  /* manual = the person pressed "Check for updates": say something either way. Resolves "new", "latest" or "error". */
  function check(manual) {
    if (busy) return busy;
    if (manual) showToast(say("checking"), true);
    busy = fetchVersion().then(function (v) {
      lastCheck = Date.now();
      if (!loaded) loaded = v;  // a page without the meta tag: the first answer is the starting point
      if (v !== loaded) {
        hideToast();
        if (manual || dismissed !== v) showBar(v);
        return "new";
      }
      hideBar();
      if (manual) showToast(say("latest") + " (" + loaded + ")");
      return "latest";
    }).catch(function () {
      if (manual) showToast(say("error"));
      return "error";
    }).then(function (result) { busy = null; return result; });
    return busy;
  }

  window.mahCheckUpdate = function () { return check(true); };

  setTimeout(function () { check(false); }, FIRST_MS);
  setInterval(function () { if (document.visibilityState !== "hidden") check(false); }, EVERY_MS);
  document.addEventListener("visibilitychange", function () {
    if (document.visibilityState === "visible" && Date.now() - lastCheck > GAP_MS) check(false);
  });
  window.addEventListener("online", function () { check(false); });
})();
