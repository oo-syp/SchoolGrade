/* SchoolGrade 2.0 — офлайн-кэш интерфейса. Данные (/api/*) всегда берутся с сервера школы и не кэшируются. */
var CACHE = "schoolgrade-ui-v2.0.0";
var SHELL = ["./", "index.html", "app.css", "ios.css", "ui.css", "ui.js", "qr.js", "app.js", "college.js", "v20.js", "ext20.js", "pulse.js", "pcs.js", "icons.js", "icons_data.js", "help.js", "help_be.js", "i18n.js", "i18n_be.js", "tour.js",
  "manifest.webmanifest", "icon.svg", "icon-192.png", "icon-512.png", "apple-touch-icon.png"];
self.addEventListener("install", function (e) {
  e.waitUntil(caches.open(CACHE).then(function (c) { return Promise.all(SHELL.map(function (u) { return c.add(u).catch(function () { }); })); }).then(function () { return self.skipWaiting(); }));
});
self.addEventListener("activate", function (e) {
  e.waitUntil(caches.keys().then(function (ks) {
    return Promise.all(ks.filter(function (k) { return k.indexOf("schoolgrade-ui-") === 0 && k !== CACHE; }).map(function (k) { return caches.delete(k); }));
  }).then(function () { return self.clients.claim(); }));
});
self.addEventListener("fetch", function (e) {
  var req = e.request, url = new URL(req.url);
  if (req.method !== "GET" || url.origin !== location.origin) return;
  if (url.pathname.indexOf("/api/") === 0 || url.pathname.indexOf("/kiosk") === 0) return;   // данные — только с сервера
  // интерфейс: сначала сеть (чтобы обновления приходили сразу), при отсутствии сети — кэш
  e.respondWith(fetch(req).then(function (r) {
    if (r && r.ok) { var copy = r.clone(); caches.open(CACHE).then(function (c) { c.put(req, copy); }); }
    return r;
  }).catch(function () {
    return caches.match(req).then(function (m) { return m || caches.match("index.html"); });
  }));
});
