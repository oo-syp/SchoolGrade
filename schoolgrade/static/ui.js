/* SchoolGrade / SchoolTest 2.0 — элементы интерфейса: выпадающие списки с поиском, календарь с ручным
   вводом даты, переключатели. Общий файл обеих программ.
   Работает поверх обычных <select> и <input type="date">: исходный элемент остаётся в документе (скрытым),
   поэтому код страниц по-прежнему читает .value и слушает change. Иконки Font Awesome (window.SG_ICONS).
   Только ES5 + Promise: Chrome 109 на Windows 7. Отключить для одного поля: атрибут data-native. */
"use strict";
(function () {
  var NS = "http://www.w3.org/2000/svg";
  var MONTHS = ["Январь", "Февраль", "Март", "Апрель", "Май", "Июнь", "Июль", "Август", "Сентябрь", "Октябрь", "Ноябрь", "Декабрь"];
  var MONTHS_BE = ["Студзень", "Люты", "Сакавік", "Красавік", "Травень", "Чэрвень", "Ліпень", "Жнівень", "Верасень", "Кастрычнік", "Лістапад", "Снежань"];
  var DOW = ["пн", "вт", "ср", "чт", "пт", "сб", "вс"];
  var DOW_BE = ["пн", "аў", "ср", "чц", "пт", "сб", "нд"];
  var T = {
    ru: { search: "Поиск", none: "Ничего не найдено", today: "Сегодня", clear: "Очистить", choose: "— выберите —", bad: "Дата в формате дд.мм.гггг" },
    be: { search: "Пошук", none: "Нічога не знойдзена", today: "Сёння", clear: "Ачысціць", choose: "— выберыце —", bad: "Дата ў фармаце дд.мм.гггг" }
  };
  function lang() { return (document.documentElement.getAttribute("lang") || "ru").slice(0, 2) === "be" ? "be" : "ru"; }
  function t(k) { return T[lang()][k]; }

  function ico(name, cls) {
    var span = document.createElement("span");
    span.className = "ic" + (cls ? " " + cls : "");
    span.setAttribute("aria-hidden", "true");
    var def = (window.SG_ICONS || {})[name];
    if (!def) return span;
    var svg = document.createElementNS(NS, "svg");
    svg.setAttribute("viewBox", def[0]);
    svg.setAttribute("focusable", "false");
    (Array.isArray(def[1]) ? def[1] : [def[1]]).forEach(function (d) {
      var p = document.createElementNS(NS, "path");
      p.setAttribute("d", d); p.setAttribute("fill", "currentColor"); svg.appendChild(p);
    });
    span.appendChild(svg);
    return span;
  }
  function el(tag, cls, text) { var e = document.createElement(tag); if (cls) e.className = cls; if (text !== undefined) e.textContent = text; return e; }
  function fire(node, type) { var ev = document.createEvent("HTMLEvents"); ev.initEvent(type, true, false); node.dispatchEvent(ev); }
  function norm(s) { return String(s || "").toLowerCase().replace(/ё/g, "е").replace(/\s+/g, " ").trim(); }

  // ---------------------------------------------------------------- общее всплывающее окно
  var pop = null;
  function closePop() {
    if (!pop) return;
    var p = pop; pop = null;
    p.node.remove();
    if (p.onclose) p.onclose();
    document.removeEventListener("mousedown", outside, true);
    window.removeEventListener("resize", closePop);
    document.removeEventListener("scroll", onScroll, true);
  }
  function outside(e) { if (pop && !pop.node.contains(e.target) && !pop.anchor.contains(e.target)) closePop(); }
  function onScroll(e) { if (pop && !pop.node.contains(e.target)) place(); }
  // масштаб «Размер шрифта» делается через zoom у <html>: координаты getBoundingClientRect и style.left/top
  // в разных версиях Chrome считаются по-разному, поэтому коэффициент измеряется на пробном элементе
  var _zk = { z: 0 };
  function view() {
    var z = parseFloat(getComputedStyle(document.documentElement).zoom) || 1;
    if (_zk.z !== z) {
      var t = document.createElement("div");
      t.style.cssText = "position:fixed;left:100px;top:0;width:10px;height:10px;visibility:hidden;pointer-events:none";
      document.body.appendChild(t);
      var m = t.getBoundingClientRect().left;
      t.remove();
      _zk = { z: z, k: m > 0 ? 100 / m : 1 };
    }
    var k = _zk.k;
    return { k: k, w: window.innerWidth / z, h: window.innerHeight / z,
      rect: function (el) { var r = el.getBoundingClientRect(); return { left: r.left * k, top: r.top * k, right: r.right * k, bottom: r.bottom * k, width: r.width * k, height: r.height * k }; } };
  }
  function place() {
    if (!pop) return;
    var V = view(), r = V.rect(pop.anchor), n = pop.node;
    var w = Math.max(r.width, pop.minW || 0);
    n.style.minWidth = w + "px";
    var h = n.offsetHeight, below = V.h - r.bottom - 8, above = r.top - 8;
    var top = (below >= h || below >= above) ? r.bottom + 6 : Math.max(8, r.top - h - 6);
    var left = Math.min(r.left, V.w - n.offsetWidth - 8);
    n.style.top = Math.round(top) + "px"; n.style.left = Math.round(Math.max(8, left)) + "px";
    if (below < h && below >= above) n.style.maxHeight = Math.max(160, below - 6) + "px";
  }
  function openPop(anchor, node, opts) {
    closePop();
    node.classList.add("u-pop");
    document.body.appendChild(node);
    pop = { anchor: anchor, node: node, onclose: opts && opts.onclose, minW: opts && opts.minW };
    place();
    setTimeout(function () { document.addEventListener("mousedown", outside, true); }, 0);
    window.addEventListener("resize", closePop);
    document.addEventListener("scroll", onScroll, true);
  }

  // ---------------------------------------------------------------- выпадающий список
  function enhanceSelect(s) {
    if (s._u || s.multiple || s.size > 1 || s.hasAttribute("data-native") || s.closest(".u-pop")) return;
    s._u = true;
    var btn = el("button", "u-dd");
    btn.type = "button";
    var lab = el("span", "u-dd-t");
    btn.appendChild(lab); btn.appendChild(ico("chevron-down", "u-dd-c"));
    // ширина и стили, заданные полю, переносим на кнопку
    if (s.style.width) btn.style.width = s.style.width;
    if (s.style.minWidth) btn.style.minWidth = s.style.minWidth;
    if (s.style.maxWidth) btn.style.maxWidth = s.style.maxWidth;
    if (s.style.marginTop) btn.style.marginTop = s.style.marginTop;
    if (s.style.flex) btn.style.flex = s.style.flex;
    if (s.title) btn.title = s.title;
    if (s.className) btn.className += " " + s.className;
    s.classList.add("u-hidden");
    s.tabIndex = -1;
    s.parentNode.insertBefore(btn, s.nextSibling);
    function refresh() {
      var o = s.options[s.selectedIndex];
      lab.textContent = o ? o.text : "";
      btn.classList.toggle("u-ph", !o || o.value === "");
      btn.disabled = s.disabled;
      btn.hidden = s.hidden || s.style.display === "none";
    }
    s._uRefresh = refresh;
    s.addEventListener("change", refresh);
    new MutationObserver(refresh).observe(s, { childList: true, subtree: true, attributes: true, attributeFilter: ["disabled", "hidden", "style"] });
    refresh();
    function open() {
      if (btn.disabled) return;
      var box = el("div", "u-menu"), q = null, list = el("div", "u-list"), items = [], cur = -1;
      var many = s.options.length > 8;
      if (many) {
        var qw = el("div", "u-q"); qw.appendChild(ico("magnifying-glass"));
        q = el("input"); q.type = "text"; q.placeholder = t("search"); q.setAttribute("autocomplete", "off");
        qw.appendChild(q); box.appendChild(qw);
      }
      box.appendChild(list);
      function build(filter) {
        list.textContent = ""; items = []; cur = -1;
        var f = norm(filter);
        var nodes = s.children;
        function add(o) {
          if (o.hidden) return;
          if (f && norm(o.text).indexOf(f) < 0) return;
          var it = el("div", "u-o" + (o.selected ? " sel" : "") + (o.disabled ? " dis" : ""));
          if (f) {
            var tx = o.text, i = norm(tx).indexOf(f);
            it.appendChild(document.createTextNode(tx.slice(0, i)));
            it.appendChild(el("mark", "", tx.slice(i, i + f.length)));
            it.appendChild(document.createTextNode(tx.slice(i + f.length)));
          } else it.textContent = o.text || "\u2014";
          if (o.selected) it.appendChild(ico("check", "u-ok"));
          it._o = o;
          if (!o.disabled) it.addEventListener("mousedown", function (e) { e.preventDefault(); choose(o); });
          list.appendChild(it); items.push(it);
          if (o.selected) cur = items.length - 1;
        }
        for (var i = 0; i < nodes.length; i++) {
          var n = nodes[i];
          if (n.tagName === "OPTGROUP") {
            var before = items.length, g = el("div", "u-g", n.label);
            list.appendChild(g);
            for (var j = 0; j < n.children.length; j++) add(n.children[j]);
            if (items.length === before) g.remove();
          } else add(n);
        }
        if (!items.length) list.appendChild(el("div", "u-none", t("none")));
        mark();
      }
      function mark() {
        items.forEach(function (it, i) { it.classList.toggle("act", i === cur); });
        if (items[cur]) { var it = items[cur]; if (it.offsetTop < list.scrollTop) list.scrollTop = it.offsetTop; else if (it.offsetTop + it.offsetHeight > list.scrollTop + list.clientHeight) list.scrollTop = it.offsetTop + it.offsetHeight - list.clientHeight; }
      }
      function choose(o) {
        var changed = !o.selected;
        o.selected = true; closePop(); refresh(); btn.focus();
        if (changed) { fire(s, "input"); fire(s, "change"); }
      }
      function key(e) {
        if (e.key === "ArrowDown") { cur = Math.min(items.length - 1, cur + 1); mark(); e.preventDefault(); }
        else if (e.key === "ArrowUp") { cur = Math.max(0, cur - 1); mark(); e.preventDefault(); }
        else if (e.key === "Enter") { if (items[cur] && !items[cur]._o.disabled) choose(items[cur]._o); e.preventDefault(); }
        else if (e.key === "Escape" || e.key === "Tab") { closePop(); btn.focus(); if (e.key === "Escape") e.preventDefault(); }
      }
      build("");
      openPop(btn, box, { onclose: function () { btn.classList.remove("open"); } });
      btn.classList.add("open");
      if (q) { q.addEventListener("input", function () { build(q.value); place(); }); q.addEventListener("keydown", key); setTimeout(function () { q.focus(); }, 0); }
      else { box.tabIndex = -1; box.addEventListener("keydown", key); setTimeout(function () { box.focus(); }, 0); }
      mark();
    }
    btn.addEventListener("click", function () { if (pop && pop.anchor === btn) closePop(); else open(); });
    btn.addEventListener("keydown", function (e) {
      if (e.key === "ArrowDown" || e.key === "ArrowUp" || e.key === " " || e.key === "Enter") { e.preventDefault(); open(); }
    });
    // фокус, выставленный кодом на скрытый select, переносим на кнопку
    s.addEventListener("focus", function () { btn.focus(); });
  }

  // ---------------------------------------------------------------- дата: поле дд.мм.гггг + календарь
  function iso2ru(v) { var m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(v || ""); return m ? m[3] + "." + m[2] + "." + m[1] : ""; }
  function ru2iso(v) {
    v = String(v || "").trim().replace(/[\/\-,]/g, ".");
    var m = /^(\d{1,2})\.(\d{1,2})\.(\d{2}|\d{4})$/.exec(v);
    if (!m) { m = /^(\d{2})(\d{2})(\d{4})$/.exec(v.replace(/\./g, "")); if (!m) return null; }
    var d = +m[1], mo = +m[2], y = +m[3];
    if (y < 100) y += 2000;
    var dt = new Date(y, mo - 1, d);
    if (dt.getFullYear() !== y || dt.getMonth() !== mo - 1 || dt.getDate() !== d) return null;
    return y + "-" + ("0" + mo).slice(-2) + "-" + ("0" + d).slice(-2);
  }
  function enhanceDate(inp) {
    if (inp._u || inp.hasAttribute("data-native") || inp.closest(".u-pop")) return;
    inp._u = true;
    var wrap = el("span", "u-date");
    var txt = el("input", "u-date-i");
    txt.type = "text"; txt.placeholder = "дд.мм.гггг"; txt.setAttribute("inputmode", "numeric"); txt.setAttribute("autocomplete", "off");
    txt.maxLength = 10;
    var b = el("button", "u-date-b"); b.type = "button"; b.tabIndex = -1; b.appendChild(ico("calendar-days"));
    wrap.appendChild(txt); wrap.appendChild(b);
    if (inp.style.width) wrap.style.width = inp.style.width;
    if (inp.style.marginTop) wrap.style.marginTop = inp.style.marginTop;
    if (inp.title) txt.title = inp.title;
    inp.classList.add("u-hidden"); inp.tabIndex = -1;
    inp.parentNode.insertBefore(wrap, inp.nextSibling);
    function refresh() { if (document.activeElement !== txt) txt.value = iso2ru(inp.value); txt.disabled = b.disabled = inp.disabled; wrap.classList.remove("bad"); }
    inp._uRefresh = refresh;
    inp.addEventListener("change", refresh);
    new MutationObserver(refresh).observe(inp, { attributes: true, attributeFilter: ["disabled", "value"] });
    refresh();
    function commit(iso) {
      if (iso === inp.value) { refresh(); return; }
      if (iso && inp.min && iso < inp.min) iso = inp.min;
      if (iso && inp.max && iso > inp.max) iso = inp.max;
      inp.value = iso; refresh(); fire(inp, "input"); fire(inp, "change");
    }
    // автоматические точки при вводе: 01092026 → 01.09.2026
    txt.addEventListener("input", function () {
      var v = txt.value.replace(/[^\d.]/g, "");
      if (/^\d{3,}$/.test(v)) v = v.slice(0, 2) + "." + v.slice(2, 4) + (v.length > 4 ? "." + v.slice(4, 8) : "");
      else if (/^\d{1,2}\.\d{3,}$/.test(v)) { var p = v.split("."); v = p[0] + "." + p[1].slice(0, 2) + "." + p[1].slice(2, 6); }
      if (v !== txt.value) txt.value = v;
      wrap.classList.remove("bad");
    });
    txt.addEventListener("blur", function () {
      if (pop && pop.anchor === wrap) return;
      var v = txt.value.trim();
      if (!v) { commit(""); return; }
      var iso = ru2iso(v);
      if (iso) commit(iso); else { wrap.classList.add("bad"); txt.title = t("bad"); }
    });
    txt.addEventListener("keydown", function (e) {
      if (e.key === "Enter") { var iso = ru2iso(txt.value); if (iso) { commit(iso); closePop(); } else if (txt.value) wrap.classList.add("bad"); }
      else if (e.key === "ArrowDown" && e.altKey) { e.preventDefault(); openCal(); }
      else if (e.key === "Escape") closePop();
    });
    function openCal() {
      if (txt.disabled) return;
      var sel = ru2iso(txt.value) || inp.value || "";
      var base = sel ? new Date(sel + "T00:00:00") : new Date();
      var y = base.getFullYear(), m = base.getMonth();
      var box = el("div", "u-cal");
      function draw() {
        box.textContent = "";
        var hd = el("div", "u-cal-h");
        var pv = el("button", "u-cal-n"); pv.type = "button"; pv.appendChild(ico("angle-left"));
        var nx = el("button", "u-cal-n"); nx.type = "button"; nx.appendChild(ico("angle-right"));
        var ttl = el("span", "u-cal-t", (lang() === "be" ? MONTHS_BE : MONTHS)[m] + " " + y);
        pv.onmousedown = function (e) { e.preventDefault(); m--; if (m < 0) { m = 11; y--; } draw(); };
        nx.onmousedown = function (e) { e.preventDefault(); m++; if (m > 11) { m = 0; y++; } draw(); };
        hd.appendChild(pv); hd.appendChild(ttl); hd.appendChild(nx); box.appendChild(hd);
        var g = el("div", "u-cal-g");
        (lang() === "be" ? DOW_BE : DOW).forEach(function (d, i) { g.appendChild(el("b", i > 4 ? "we" : "", d)); });
        var first = new Date(y, m, 1), shift = (first.getDay() + 6) % 7;
        var start = new Date(y, m, 1 - shift);
        var today = new Date(); today.setHours(0, 0, 0, 0);
        for (var i = 0; i < 42; i++) {
          var d = new Date(start.getFullYear(), start.getMonth(), start.getDate() + i);
          if (i >= 35 && d.getMonth() !== m) break;
          var iso = d.getFullYear() + "-" + ("0" + (d.getMonth() + 1)).slice(-2) + "-" + ("0" + d.getDate()).slice(-2);
          var c = el("button", "u-d", String(d.getDate())); c.type = "button";
          if (d.getMonth() !== m) c.classList.add("x");
          if ((i % 7) > 4) c.classList.add("we");
          if (d.getTime() === today.getTime()) c.classList.add("td");
          if (iso === sel) c.classList.add("sel");
          if ((inp.min && iso < inp.min) || (inp.max && iso > inp.max)) c.disabled = true;
          (function (iso) { c.onmousedown = function (e) { e.preventDefault(); closePop(); commit(iso); txt.focus(); }; })(iso);
          g.appendChild(c);
        }
        box.appendChild(g);
        var ft = el("div", "u-cal-f");
        var tb = el("button", "", t("today")); tb.type = "button";
        tb.onmousedown = function (e) { e.preventDefault(); var n = new Date(); closePop(); commit(n.getFullYear() + "-" + ("0" + (n.getMonth() + 1)).slice(-2) + "-" + ("0" + n.getDate()).slice(-2)); };
        var cb = el("button", "", t("clear")); cb.type = "button";
        cb.onmousedown = function (e) { e.preventDefault(); closePop(); commit(""); };
        ft.appendChild(tb); if (!inp.required) ft.appendChild(cb);
        box.appendChild(ft);
      }
      draw();
      openPop(wrap, box, { minW: 0, onclose: function () { wrap.classList.remove("open"); } });
      wrap.classList.add("open");
    }
    b.addEventListener("click", function () { if (pop && pop.anchor === wrap) closePop(); else openCal(); });
    inp.addEventListener("focus", function () { txt.focus(); });
  }

  // ---------------------------------------------------------------- переключатели
  // Флажок в форме (label.f) и в строке настройки (.set-row) выглядит как переключатель.
  function enhanceCheck(c) {
    if (c._u || c.hasAttribute("data-native")) return;
    c._u = true;
    if (c.closest("label.f, label.chk, .set-row, .feat-row") && !c.closest("table")) c.classList.add("u-sw");
  }

  // программное присваивание value тоже обновляет оформление
  function hook(proto, prop) {
    var d = Object.getOwnPropertyDescriptor(proto, prop);
    if (!d || !d.set) return;
    Object.defineProperty(proto, prop, {
      configurable: true, enumerable: d.enumerable, get: d.get,
      set: function (v) { d.set.call(this, v); if (this._uRefresh) this._uRefresh(); }
    });
  }
  hook(HTMLSelectElement.prototype, "value");
  hook(HTMLSelectElement.prototype, "selectedIndex");
  hook(HTMLInputElement.prototype, "value");
  hook(HTMLSelectElement.prototype, "disabled");
  hook(HTMLInputElement.prototype, "disabled");
  hook(HTMLOptionElement.prototype, "selected");

  // отступ между иконкой и текстом кнопки: CSS-правило с :only-child не видит текстовые узлы,
  // поэтому иконке, за которой идёт текст, добавляется класс mr
  function icoGap(ic) {
    if (ic.classList.contains("mr") || ic.classList.contains("nv")) return;
    for (var n = ic.nextSibling; n; n = n.nextSibling) {
      if (n.nodeType === 1 || (n.nodeType === 3 && /\S/.test(n.nodeValue))) { ic.classList.add("mr"); return; }
    }
  }
  function scanIco(root) {
    if (root.parentNode && root.classList && root.classList.contains("ic") && root === root.parentNode.firstElementChild &&
        (root.parentNode.tagName === "BUTTON" || (root.parentNode.tagName === "A" && root.parentNode.classList.contains("btn")))) icoGap(root);
    Array.prototype.forEach.call(root.querySelectorAll("button>.ic:first-child,a.btn>.ic:first-child"), icoGap);
  }
  function scan(root) {
    if (!root || !root.querySelectorAll) return;
    scanIco(root);
    if (root.tagName === "SELECT") enhanceSelect(root);
    else if (root.tagName === "INPUT") { if (root.type === "date") enhanceDate(root); else if (root.type === "checkbox") enhanceCheck(root); }
    Array.prototype.forEach.call(root.querySelectorAll("select"), enhanceSelect);
    Array.prototype.forEach.call(root.querySelectorAll("input[type=date]"), enhanceDate);
    Array.prototype.forEach.call(root.querySelectorAll("input[type=checkbox]"), enhanceCheck);
  }
  var queued = [];
  function flush() { var q = queued; queued = []; q.forEach(function (n) { if (n.isConnected) scan(n); }); }
  function start() {
    scan(document.body);
    new MutationObserver(function (ms) {
      ms.forEach(function (m) { Array.prototype.forEach.call(m.addedNodes, function (n) { if (n.nodeType === 1) queued.push(n); }); });
      if (queued.length) (window.requestAnimationFrame || setTimeout)(flush);
    }).observe(document.body, { childList: true, subtree: true });
    document.addEventListener("keydown", function (e) { if (e.key === "Escape" && pop) closePop(); });
  }
  window.UI = { view: view, ico: ico, closePop: closePop, scan: scan, iso2ru: iso2ru, ru2iso: ru2iso };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start); else start();
})();
