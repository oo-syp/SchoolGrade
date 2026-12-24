/* SchoolGrade 2.0 — белорусский язык интерфейса.
   Перевод делается на уровне страницы: текст элементов, подсказки (title), заполнители (placeholder) и aria-label
   сверяются со словарём window.SG_BE (i18n_be.js, «русская строка → беларуская»). Сначала ищется точное совпадение,
   затем известные фразы внутри составной строки («Перенесено записей: 5»). Введённые данные (поля ввода,
   ФИО, названия предметов, отметки) не переводятся. Язык выбирается в «Оформлении» и на странице входа и хранится
   в браузере; по умолчанию — язык, заданный администратором.
   I18N.html(строка) — перевод готового HTML (окна печати). */
(function () {
  "use strict";
  // Общий файл SchoolGrade и SchoolTest. В SchoolTest до него задаются I18N_KEY, I18N_DICT, I18N_PHRASES
  // и I18N_LIVE (язык меняется без перезагрузки: берётся из ST.lang при каждом переводе).
  var KEY = window.I18N_KEY || "sg_lang";
  var DICT = window.I18N_DICT || window.SG_BE || {};
  var LIVE = typeof window.I18N_LIVE === "function" ? window.I18N_LIVE : null;
  var lang0 = "ru";
  try { lang0 = localStorage.getItem(KEY) || localStorage.getItem(KEY + "_def") || "ru"; } catch (e) { /* приватный режим */ }
  if (lang0 !== "be") lang0 = "ru";
  function curLang() { return LIVE ? (LIVE() === "be" ? "be" : "ru") : lang0; }
  var CYR = /[А-Яа-яЁё]/;
  var cache = Object.create(null);
  var phraseRx = null, phraseKeys = null;

  function buildPhrases() {
    if (phraseRx) return;
    // фразы внутри составных строк — только фрагменты (строки, которые программа склеивает с числами и именами);
    // целые строки переводятся лишь при точном совпадении, чтобы не трогать введённые пользователем тексты
    phraseKeys = (window.I18N_PHRASES || window.SG_BE_P || []).filter(function (k) { return DICT[k] !== undefined && k.indexOf("<") < 0; })
      .sort(function (a, b) { return b.length - a.length; });
    var esc = phraseKeys.map(function (k) { return k.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"); });
    phraseRx = new RegExp("(?<![А-Яа-яЁёA-Za-z])(?:" + esc.join("|") + ")(?![А-Яа-яЁёA-Za-z])", "g");
  }
  function tr(text) {
    if (curLang() !== "be" || !text || !CYR.test(text)) return text;
    if (text in cache) return cache[text];
    var m = /^(\s*)([\s\S]*?)(\s*)$/.exec(text), core = m[2], out;
    var cnt = /^([\s\S]+?)( \(\d+\)|:)$/.exec(core);  // «Типы классов (10)», «Класс:»
    if (DICT[core] !== undefined) out = m[1] + DICT[core] + m[3];
    else if (cnt && DICT[cnt[1]] !== undefined) out = m[1] + DICT[cnt[1]] + cnt[2] + m[3];
    else {
      buildPhrases();
      out = text.replace(phraseRx, function (p) { return DICT[p] !== undefined ? DICT[p] : p; })
        .replace(/(\d) из (\d)/g, "$1 з $2");
    }
    cache[text] = out;
    return out;
  }
  function trHtml(html) {
    if (curLang() !== "be" || !html) return html;
    buildPhrases();
    // только текст между тегами и значения title/placeholder
    return String(html).replace(/>([^<]+)</g, function (all, txt) { return ">" + tr(txt) + "<"; })
      .replace(/(title|placeholder|aria-label)=(["'])([^"']*)\2/g, function (all, a, q, v) { return a + "=" + q + tr(v) + q; });
  }

  var SKIP = { SCRIPT: 1, STYLE: 1, TEXTAREA: 1, INPUT: 1, CODE: 1, PRE: 1 };
  var ATTRS = ["title", "placeholder", "aria-label"];
  function skipEl(el) {
    for (var e = el; e && e.nodeType === 1; e = e.parentNode) {
      if (SKIP[e.tagName] || e.isContentEditable || e.hasAttribute("data-noi18n") || (e.classList && e.classList.contains("katex"))) return true;
    }
    return false;
  }
  function doText(n) {
    var v = n.nodeValue;
    if (!v || !CYR.test(v)) return;
    var t = tr(v);
    if (t !== v) n.nodeValue = t;
  }
  function doEl(el) {
    for (var i = 0; i < ATTRS.length; i++) {
      var v = el.getAttribute(ATTRS[i]);
      if (v && CYR.test(v)) { var t = tr(v); if (t !== v) el.setAttribute(ATTRS[i], t); }
    }
  }
  // у полей ввода переводятся только подсказки (placeholder, title), но не значение
  var FIELD = { INPUT: 1, TEXTAREA: 1 };
  function walk(root) {
    if (root.nodeType === 3) { if (root.parentNode && !skipEl(root.parentNode)) doText(root); return; }
    if (root.nodeType !== 1) return;
    if (FIELD[root.tagName]) { if (!root.parentNode || !skipEl(root.parentNode)) doEl(root); return; }
    if (skipEl(root)) return;
    doEl(root);
    var w = document.createTreeWalker(root, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT, {
      acceptNode: function (n) {
        if (n.nodeType === 1) {
          if (FIELD[n.tagName]) { if (!n.hasAttribute("data-noi18n")) doEl(n); return NodeFilter.FILTER_REJECT; }
          return (SKIP[n.tagName] || n.hasAttribute("data-noi18n") || n.isContentEditable || (n.classList && n.classList.contains("katex"))) ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT;
        }
        return NodeFilter.FILTER_ACCEPT;
      }
    });
    var n;
    while ((n = w.nextNode())) { if (n.nodeType === 3) doText(n); else doEl(n); }
  }
  function start() {
    if (!LIVE) { document.documentElement.lang = lang0; if (lang0 !== "be") return; }
    walk(document.body);
    if (document.title) document.title = tr(document.title);
    new MutationObserver(function (ms) {
      for (var i = 0; i < ms.length; i++) {
        var m = ms[i];
        if (m.type === "childList") for (var j = 0; j < m.addedNodes.length; j++) walk(m.addedNodes[j]);
        else if (m.type === "characterData") { if (m.target.parentNode && !skipEl(m.target.parentNode)) doText(m.target); }
        else if (m.type === "attributes" && m.target.nodeType === 1 && (FIELD[m.target.tagName] ? !skipEl(m.target.parentNode) : !skipEl(m.target))) doEl(m.target);
      }
    }).observe(document.body, { childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: ATTRS });
    // окна печати: переводим HTML, который программа пишет в новое окно
    var ow = window.open;
    window.open = function () {
      var w = ow.apply(window, arguments);
      try {
        if (w && w.document) {
          var dw = w.document.write.bind(w.document);
          w.document.write = function (s) { return dw(trHtml(s)); };
        }
      } catch (e) { /* другое окно */ }
      return w;
    };
    var confirm0 = window.confirm, alert0 = window.alert, prompt0 = window.prompt;
    window.confirm = function (s) { return confirm0.call(window, tr(String(s))); };
    window.alert = function (s) { return alert0.call(window, tr(String(s))); };
    window.prompt = function (s, d) { return prompt0.call(window, tr(String(s)), d); };
  }
  window.I18N = {
    lang: curLang,
    set: function (l) { try { localStorage.setItem(KEY, l === "be" ? "be" : "ru"); } catch (e) { /* нет */ } location.reload(); },
    // язык по умолчанию, заданный администратором: применяется, если человек не выбрал язык сам
    setDefault: function (l) {
      l = l === "be" ? "be" : "ru";
      try {
        if (localStorage.getItem(KEY)) return;
        var old = localStorage.getItem(KEY + "_def") || "ru";
        localStorage.setItem(KEY + "_def", l);
        if (old !== l && lang0 !== l) location.reload();
      } catch (e) { /* нет */ }
    },
    chosen: function () { try { return localStorage.getItem(KEY) || ""; } catch (e) { return ""; } },
    tr: tr, html: trHtml
  };
  if (document.body) start(); else document.addEventListener("DOMContentLoaded", start);
})();
