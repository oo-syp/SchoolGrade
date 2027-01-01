/* SchoolGrade — веб-интерфейс. Без сторонних библиотек, ES2017 (Chrome 109 / Firefox 115 на Windows 7). */
"use strict";
(function () {
  // ===================================================================== утилиты
  var S = { me: null, year: null };
  var $app = document.getElementById("app");

  function h(tag, attrs) {
    var el = document.createElement(tag);
    if (attrs) for (var k in attrs) {
      var v = attrs[k];
      if (v === null || v === undefined || v === false) continue;
      if (k === "class") el.className = v;
      else if (k === "html") el.innerHTML = v;
      else if (k.slice(0, 2) === "on") el.addEventListener(k.slice(2), v);
      else if (k === "value") el.value = v;
      else if (k === "checked") el.checked = !!v;
      else if (k === "style" && typeof v === "object") Object.assign(el.style, v);
      else el.setAttribute(k, v === true ? "" : v);
    }
    for (var i = 2; i < arguments.length; i++) add(el, arguments[i]);
    return el;
  }
  function add(el, c) {
    if (c === null || c === undefined || c === false) return;
    if (Array.isArray(c)) { c.forEach(function (x) { add(el, x); }); return; }
    el.appendChild(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  function clear(el) { while (el.firstChild) el.removeChild(el.firstChild); return el; }
  function toast(msg, err) {
    var t = h("div", { class: err ? "err" : "" }, msg);
    document.getElementById("toast").appendChild(t);
    setTimeout(function () { t.remove(); }, err ? 6000 : 2500);
  }
  function qs(o) {
    var p = [];
    for (var k in o) if (o[k] !== undefined && o[k] !== null && o[k] !== "") p.push(encodeURIComponent(k) + "=" + encodeURIComponent(o[k]));
    return p.length ? "?" + p.join("&") : "";
  }
  S.rid = 0; // номер текущего перехода: ответы для уже покинутой страницы отбрасываются
  function StaleError() { this.message = "stale"; this.stale = true; }
  async function api(method, url, data) {
    var rid = S.rid;
    var opt = { method: method, headers: { "X-SchoolGrade": "1" }, credentials: "same-origin" };
    if (data !== undefined) { opt.headers["Content-Type"] = "application/json"; opt.body = JSON.stringify(data); }
    var r = await fetch(url, opt);
    var j = null;
    try { j = await r.json(); } catch (e) { j = {}; }
    if (r.status === 401 && url !== "/api/login") { S.me = null; renderLogin(); throw new Error(j.error || "Требуется вход"); }
    if (!r.ok) { var e = new Error(j.error || ("Ошибка " + r.status)); e.status = r.status; throw e; }
    if (method === "GET" && rid !== S.rid) throw new StaleError();
    return j;
  }
  var GET = function (u, p) { return api("GET", u + qs(p || {})); };
  var POST = function (u, d) { return api("POST", u, d || {}); };
  var PUT = function (u, d) { return api("PUT", u, d || {}); };
  var DEL = function (u) { return api("DELETE", u); };
  function safe(fn) {
    return async function () {
      try { return await fn.apply(this, arguments); } catch (e) { if (!e.stale) toast(e.message, true); }
    };
  }
  function download(url, params) { window.location.href = url + qs(params); }
  function fileToB64(file) {
    return new Promise(function (res, rej) {
      var fr = new FileReader();
      fr.onload = function () { res(String(fr.result).split(",")[1]); };
      fr.onerror = rej; fr.readAsDataURL(file);
    });
  }
  function pickFile(accept, multiple) {
    // поле выбора файла должно быть в документе: «висящий» элемент браузер
    // может удалить сборщиком мусора до того, как пользователь выберет файл
    var old = document.getElementById("sg-file-pick");
    if (old) old.remove();
    return new Promise(function (res) {
      var i = h("input", { type: "file", accept: accept, id: "sg-file-pick", style: { display: "none" } });
      if (multiple) i.multiple = true;
      i.onchange = function () { var f = Array.prototype.slice.call(i.files); i.remove(); res(f); };
      document.body.appendChild(i);
      i.click();
    });
  }
  function fmtDate(d) { if (!d) return ""; var p = d.split("-"); return p.length === 3 ? p[2] + "." + p[1] + "." + p[0] : d; }
  // шкала оценивания школы: 10 или 5 баллов (правило grade_scale); уровни берутся с сервера
  function scaleMax() { return (S.me && S.me.scale) || 10; }
  function scaleName() { return scaleMax() === 5 ? "5-балльная система" : "10-балльная система"; }
  function isPointStr(v) { return /^\d{1,2}$/.test(v) && Number(v) >= 1 && Number(v) <= scaleMax(); }
  // 1.7.4: двойная отметка «9/8» — в расчётах две отметки
  function markPts(v) {
    v = String(v || "");
    if (isPointStr(v)) return [Number(v)];
    var m = /^(\d{1,2})\/(\d{1,2})$/.exec(v);
    return m && isPointStr(m[1]) && isPointStr(m[2]) ? [Number(m[1]), Number(m[2])] : [];
  }
  function ptsOf(vals) { var o = []; vals.forEach(function (v) { o = o.concat(markPts(v)); }); return o; }
  function levelOf(n) {
    var L = (S.me && S.me.levels) || [];
    for (var i = 0; i < L.length; i++) if (n >= L[i].range[0] && n <= L[i].range[1]) return L[i];
    return null;
  }
  function lvClass(v) {
    var mp = markPts(v), n = mp.length ? Math.min.apply(null, mp) : parseInt(v, 10);
    if (/^н[буn]?$/.test(v) || v === "н/а" || v === "незач.") return "v-n";
    if (!(n >= 1)) return "";
    var L = levelOf(n);
    return L ? "v-" + L.code : "";
  }
  function sel(options, value, attrs) {
    var s = h("select", attrs || {});
    options.forEach(function (o) {
      var v = Array.isArray(o) ? o[0] : o, t = Array.isArray(o) ? o[1] : o;
      var op = h("option", { value: v }, t);
      if (String(v) === String(value === null || value === undefined ? "" : value)) op.selected = true;
      s.appendChild(op);
    });
    return s;
  }
  function field(label, input, cls) { return h("label", { class: "f " + (cls || "") }, label, input); }
  function modal(title, body, buttons) {
    var bg = h("div", { class: "modal-bg" });
    var close = function () { bg.remove(); };
    var foot = h("footer");
    (buttons || []).forEach(function (b) {
      foot.appendChild(h("button", { class: b.cls || "", onclick: safe(async function () { if ((await b.fn(close)) !== false) close(); }) }, b.text));
    });
    foot.appendChild(h("button", { onclick: close }, "Закрыть"));
    var m = h("div", { class: "modal" }, h("header", null, title, h("a", { href: "javascript:void 0", onclick: close }, SG.ico("xmark"))), h("div", { class: "body" }, body), foot);
    bg.appendChild(m);
    bg.addEventListener("mousedown", function (e) { if (e.target === bg) close(); });
    document.body.appendChild(bg);
    return close;
  }
  function confirmBox(text) { return window.confirm(text); }
  // форма по описанию полей: [{k, label, type, options, wide}]
  function buildForm(fields, data) {
    var inputs = {};
    var f = h("div", { class: "form" });
    fields.forEach(function (d) {
      var v = data[d.k];
      var inp;
      if (d.type === "select") inp = sel(d.options, v);
      else if (d.type === "textarea") inp = h("textarea", { value: v || "" });
      else if (d.type === "check") inp = h("input", { type: "checkbox", checked: v === undefined ? d.def : !!v });
      else if (d.type === "multi") {
        // 2.1: несколько значений из справочника через «;»: поле остаётся свободным, список только подсказывает
        inp = h("input", { value: v || "" });
        var add = sel([["", "+ из справочника…"]].concat((d.options || []).map(function (o) { return [o, o]; })), "", { style: { maxWidth: "190px" } });
        add.onchange = function () {
          if (!add.value) return;
          var cur = inp.value.trim().replace(/[;,\s]+$/, "");
          if (("; " + cur.toLowerCase() + ";").indexOf("; " + add.value.toLowerCase() + ";") < 0) inp.value = cur ? cur + "; " + add.value : add.value;
          add.value = "";
        };
        inputs[d.k] = inp;
        f.appendChild(field(d.label, h("div", { style: { display: "flex", gap: "6px" } }, inp, add), d.wide ? "wide" : ""));
        return;
      }
      else if (d.type === "list") { inp = h("input", { value: v || "", list: "dl-" + d.k }); f.appendChild(h("datalist", { id: "dl-" + d.k }, (d.options || []).map(function (o) { return h("option", { value: o }); }))); }
      else inp = h("input", { type: d.type || "text", value: v === null || v === undefined ? "" : v });
      inputs[d.k] = inp;
      f.appendChild(field(d.label, inp, d.wide ? "wide" : ""));
    });
    f.inputs = inputs;
    f.values = function () {
      var o = {};
      fields.forEach(function (d) { var i = inputs[d.k]; o[d.k] = d.type === "check" ? (i.checked ? 1 : 0) : i.value; });
      return o;
    };
    return f;
  }
  // 2.0: карточка настроек из строк «подпись — элемент» (ширина элемента фиксирована, ничего не скачет)
  function setRow(title, hint, control) {
    return h("div", { class: "set-row" }, h("div", { class: "st" }, h("div", { class: "t1" }, title), hint ? h("div", { class: "t2" }, hint) : null), h("div", { class: "sc" }, control));
  }
  function setCard(icon, title, rows) {
    return h("div", { class: "set-card" }, h("h3", null, SG.ico(icon), title), rows);
  }
  // универсальная таблица отчёта
  function reportTable(rep) {
    var vf = rep.vertical_from, vt = rep.vertical_to;
    var thead = h("tr", null, rep.headers.map(function (x, i) {
      return h("th", { class: (vf !== undefined && i >= vf && i < vt) ? "vert" : "n" }, x);
    }));
    var body = rep.rows.map(function (r) {
      if (r && !Array.isArray(r)) {
        var gr = [h("tr", { class: "grp" }, h("td", { colspan: rep.headers.length }, r.group || ""))];
        if (rep.repeat_headers) gr.push(h("tr", { class: "hdr" }, rep.headers.map(function (x) { return h("th", { class: "n" }, x); })));
        return gr;
      }
      var first = String(r[0] || "") + String(r[1] || "");
      var cls = /ИТОГО|Итого|Средний балл/.test(first) ? "total" : (rep.group_rows && r[0] === "" && r[1]) ? "grp" : "";
      return h("tr", { class: cls }, r.map(function (c, i) {
        var td = h("td", { class: (typeof c === "number" || /^[\d,.\-–]+$|^(н\/а|осв\.|зач\.|незач\.|н\/и|прим\.|уд\.|неуд\.)$/.test(String(c))) ? "n" : "" }, c === null ? "" : c);
        if (vf !== undefined && i >= vf && i < vt && c) td.className += " " + lvClass(String(c));
        return td;
      }));
    });
    var box = h("div", { class: "card report" },
      h("h2", { style: { marginTop: 0 } }, rep.title),
      rep.subtitle ? h("div", { class: "muted", style: { whiteSpace: "pre-line", marginBottom: "10px" } }, rep.subtitle) : null,
      h("div", { class: "tw" }, h("table", { class: "t" }, rep.repeat_headers ? null : h("thead", null, thead), h("tbody", null, body))),
      (rep.footer || []).map(function (f) { return h("div", { class: "hint" }, f); }));
    return box;
  }

  // ===================================================================== вход
  async function boot() {
    try {
      S.me = await GET("/api/me");
      if (window.I18N) I18N.setDefault(S.me.ui_lang);
      if (window.I18N && I18N.setTerms && I18N.setTerms(S.me.terms)) return;   // термины колледжа/ВУЗа/России: страница перезагрузится
      S.year = S.me.current_year;
      if (S.me.user.must_change) return renderChangePassword(true);
      if (!S.me.org_type && S.me.user.can_manage) return renderOrgChooser();
      renderShell();
      route();
      if (!S.me.user.tour_done) setTimeout(function () { startTour(false); }, 600);
      else runHooks("boot");
    } catch (e) {
      if (!S.me) renderLogin();
    }
  }

  // ===================================================================== краткий тур при первом входе (2.0)
  function tourSteps() {
    var u = S.me.user, teach = !u.can_manage, st = [];
    st.push({ title: "Добро пожаловать в SchoolGrade 2.0", text: "Короткое знакомство с программой — пять шагов. Его можно пропустить и открыть снова в «Оформлении»." });
    st.push({ sel: ".side .nav", title: "Меню", text: teach ? "Здесь ваши разделы: журналы, отметки за четверть, тематическое планирование и расписание. Полное меню включается внизу списка." : "Разделы собраны в группы: «Уроки», «Мой класс», «Расписание», «Анализ», «Учреждение», «Управление». Группу можно свернуть щелчком по её названию." });
    st.push({ sel: ".tabbar", title: "Меню на телефоне", text: "Главные разделы внизу экрана, остальные — в пункте «Ещё».", optional: true });
    st.push({ sel: ".spot-btn", title: "Быстрый поиск", text: "Ctrl+K открывает поиск по разделам, классам и учащимся. Там же избранные и недавние разделы." });
    if (u.can_admin) st.push({ sel: ".nav a[href='#/admin']", title: "Администрирование", text: "Пользователи, функции программы, справочники, резервные копии, сертификат и обновления — на вкладках одного раздела." });
    st.push({ sel: ".who a[href='#/help']", title: "Справка и техподдержка", text: "«Как пользоваться» — руководство с поиском. «Техподдержка» открывает форму обращения в СЮП; без интернета её можно открыть на телефоне по QR-коду." });
    st.push({ sel: ".who a[href='#/appearance']", title: "Оформление", text: "Язык (русский или белорусский), тема, размер шрифта и плотность — для этого компьютера." });
    return st;
  }
  function startTour(again) {
    if (!window.TOUR || document.querySelector(".tour-bg")) return;
    TOUR.run(tourSteps(), { onDone: function () {
      if (!again) { S.me.user.tour_done = true; POST("/api/me/tour", {}).catch(function () { }); }
    } });
  }

  // мастер первого запуска (2.0): страна → тип учреждения → название
  function renderOrgChooser() {
    var st = { country: S.me.country || "BY", org: (S.me.org_types[2] || S.me.org_types[0]).code, name: (S.me.school || {})["Наименование"] || "" };
    var step = 0, box = h("form", { class: "box wiz", style: { width: "480px" } });
    function dots() { return h("div", { class: "wiz-dots" }, [0, 1, 2].map(function (i) { return h("i", { class: i === step ? "on" : (i < step ? "done" : "") }); })); }
    function draw() {
      clear(box);
      box.appendChild(dots());
      var body, next = "Далее";
      if (step === 0) {
        box.appendChild(h("h1", null, "Страна"));
        box.appendChild(h("div", { class: "muted" }, "От страны зависят справочники, термины и формы отчётов. Изменить можно позже в «Администрировании»."));
        body = h("div", { class: "wiz-choice" }, [["BY", "Беларусь", "Кодекс об образовании, 10-балльная шкала"], ["RU", "Россия", "Закон № 273-ФЗ, 5-балльная шкала"]].map(function (c) {
          return h("button", { type: "button", class: "wiz-opt" + (st.country === c[0] ? " on" : ""), onclick: function () { st.country = c[0]; draw(); } },
            h("b", null, c[1]), h("span", null, c[2]));
        }));
      } else if (step === 1) {
        box.appendChild(h("h1", null, "Тип учреждения"));
        box.appendChild(h("div", { class: "muted" }, "От типа зависит набор предметов типового учебного плана. Тип можно изменить позже."));
        var s2 = sel(S.me.org_types.map(function (o) { return [o.code, o.name]; }), st.org, { style: { width: "100%", marginTop: "12px" } });
        s2.onchange = function () { st.org = s2.value; };
        body = h("div", null, s2, h("div", { class: "hint", style: { marginTop: "8px" } }, "Для района или города выберите «Отдел (управление) образования»: в этом режиме программа только собирает своды по школам. Колледж и ВУЗ включают группы, курсы, семестры и сессию."));
      } else {
        box.appendChild(h("h1", null, "Название"));
        box.appendChild(h("div", { class: "muted" }, "Как учреждение называется в документах. Остальные сведения заполняются в паспорте учреждения."));
        var nm = h("input", { value: st.name, placeholder: "ГУО «Средняя школа № 1 г. …»", style: { width: "100%", marginTop: "12px" } });
        nm.oninput = function () { st.name = nm.value; };
        body = h("div", null, nm);
        next = "Готово";
        setTimeout(function () { nm.focus(); }, 30);
      }
      box.appendChild(body);
      box.appendChild(h("div", { class: "bar", style: { marginTop: "16px", justifyContent: "space-between" } },
        step ? h("button", { type: "button", onclick: function () { step--; draw(); } }, SG.ico("arrow-left", "mr"), "Назад") : h("span"),
        h("button", { class: "pri", type: "submit" }, next, step < 2 ? SG.ico("arrow-right", "ml") : SG.ico("check", "ml"))));
    }
    box.onsubmit = safe(async function (e) {
      e && e.preventDefault();
      if (step < 2) { step++; draw(); return; }
      await PUT("/api/org_type", { org_type: st.org, country: st.country, name: st.name });
      S.me = await GET("/api/me"); S.year = S.me.current_year;
      if (window.I18N && I18N.setTerms && I18N.setTerms(S.me.terms)) return;
      renderShell(); location.hash = "#/"; route();
    });
    draw();
    clear($app).appendChild(h("div", { class: "login" }, box));
  }
  function deptMode() { return !!(S.me && S.me.department_mode); }
  // 2.0: колледж или ВУЗ (группы, курсы, семестры, сессия)
  function isPro() { return !!(S.me && (S.me.mode === "college" || S.me.mode === "university")); }

  async function renderLogin() {
    var about = {};
    try { about = await GET("/api/about"); } catch (e) { }
    if (window.I18N) I18N.setDefault(about.lang);
    var curLang = window.I18N ? I18N.lang() : "ru";
    var langSw = h("div", { class: "lang-sw", "data-noi18n": "1" }, [["ru", "Русский"], ["be", "Беларуская"]].map(function (x) {
      return h("a", { href: "javascript:void 0", class: curLang === x[0] ? "on" : "", onclick: function () { if (curLang !== x[0]) I18N.set(x[0]); } }, x[1]);
    }));
    var l = h("input", { autofocus: true, autocomplete: "username" }), p = h("input", { type: "password", autocomplete: "current-password" });
    var err = h("div", { class: "bad", style: { minHeight: "20px", marginTop: "8px" } });
    var go = async function (e) {
      e.preventDefault();
      try { await POST("/api/login", { login: l.value, password: p.value }); location.hash = "#/"; boot(); }
      catch (x) { err.textContent = x.message; }
    };
    clear($app).appendChild(h("div", { class: "login" },
      h("form", { class: "box", onsubmit: go },
        h("h1", null, h("img", { src: "icon.svg", alt: "" }), "SchoolGrade"),
        h("div", { class: "muted" }, about.school || "Учёт результатов учебной деятельности"),
        field("Имя пользователя", l), field("Пароль", p), err,
        h("button", { class: "pri", type: "submit", style: { width: "100%", marginTop: "8px", padding: "9px" } }, "Войти"),
        window.I18N ? langSw : null,
        h("div", { class: "foot" }, (about.org || "") , h("br"), "Разработчик: " + (about.author || ""), h("br"), (about.city_year || "") + " · версия " + (about.version || "")))));
  }

  function renderChangePassword(forced) {
    var o = h("input", { type: "password" }), n1 = h("input", { type: "password" }), n2 = h("input", { type: "password" });
    var go = safe(async function (e) {
      e && e.preventDefault();
      if (n1.value !== n2.value) throw new Error("Пароли не совпадают");
      await POST("/api/me/password", { old: o.value, new: n1.value });
      toast("Пароль изменён"); location.hash = "#/"; boot();
    });
    var box = h("form", { class: "box", onsubmit: go }, h("h1", null, "Смена пароля"),
      forced ? h("div", { class: "warn" }, "Перед началом работы задайте собственный пароль (не менее 6 символов).") : null,
      field("Текущий пароль", o), field("Новый пароль", n1), field("Повторите новый пароль", n2),
      h("button", { class: "pri", type: "submit", style: { width: "100%", marginTop: "14px", padding: "9px" } }, "Сохранить"));
    clear($app).appendChild(h("div", { class: "login" }, box));
  }

  // ===================================================================== печать документом (1.7)
  // Печатается не веб-страница, а сформированный документ: белый фон, чёрный текст, без элементов интерфейса.
  var _appCss = null;
  async function appCssText() {
    if (_appCss === null) { try { _appCss = await (await fetch("app.css")).text(); } catch (e) { _appCss = ""; } }
    return _appCss;
  }
  function escHtml(t) { return String(t == null ? "" : t).replace(/[&<>"]/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]; }); }
  var printDoc = safe(async function (opts) {
    opts = opts || {};
    var root = opts.node || $main;
    var clone = root.cloneNode(true);
    // значения полей ввода и списков -> обычный текст
    var o = root.querySelectorAll("input,select,textarea"), c = clone.querySelectorAll("input,select,textarea");
    for (var i = 0; i < o.length && i < c.length; i++) {
      var t = o[i], txt = "";
      if (t.tagName === "SELECT") txt = t.selectedIndex >= 0 ? t.options[t.selectedIndex].text : "";
      else if (t.type === "checkbox" || t.type === "radio") txt = t.checked ? "+" : "";
      else txt = t.value;
      var sp = document.createElement("span"); sp.textContent = txt; sp.className = "pv";
      c[i].parentNode.replaceChild(sp, c[i]);
    }
    Array.prototype.forEach.call(clone.querySelectorAll(".noprint,.bar,.tabs,.pagehead,.hint,.jmode,button,#toast,.tabbar,.legend,.legend2,.chips"), function (n) { if (n.parentNode) n.parentNode.removeChild(n); });
    var wide = 0;
    Array.prototype.forEach.call(clone.querySelectorAll("table"), function (tb) { var r = tb.rows[0]; if (r) wide = Math.max(wide, r.cells.length); });
    var css = await appCssText();
    var title = opts.title || document.title;
    var html = "<!DOCTYPE html><html lang='ru'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>" + escHtml(title) + "</title><style>" + css + "</style><style>" +
      "@page{size:A4 " + (opts.portrait || wide <= 9 ? "portrait" : "landscape") + ";margin:10mm}" +
      "html,body{background:#fff!important;color:#000!important}body{font:12px/1.35 Arial,'Segoe UI',sans-serif;margin:0;padding:10px}" +
      "*{background-image:none!important;box-shadow:none!important;text-shadow:none!important}" +
      ".print-only{display:block!important;margin-bottom:6px}.print-only h2{margin:0 0 2px;font-size:15px}" +
      ".card,.tw{background:none!important;border:0!important;padding:0!important;overflow:visible!important;border-radius:0!important}" +
      "table.t,table.sheet,table.ptp{width:100%;border-collapse:collapse}" +
      "td,th{color:#000!important;background:transparent!important}table.t th,table.sheet th,table.ptp th{background:#eee!important;color:#000!important;position:static!important}" +
      "table.t th,table.t td,table.sheet th,table.sheet td,table.ptp th,table.ptp td{border:1px solid #000!important;padding:2px 4px!important}" +
      ".v-n,.v-low,.v-sat,.v-mid,.v-suf,.v-high,.ok,.bad,.warn,.muted,a{color:#000!important;text-decoration:none!important}" +
      ".pv{font:inherit;color:#000}th.vert{height:110px}" +
      ".dochead{display:flex;gap:8px;padding:8px 0 12px;border-bottom:1px solid #000;margin-bottom:10px}.dochead button{font:14px Arial;padding:7px 16px;border:1px solid #000;background:#fff;color:#000;border-radius:6px;cursor:pointer}" +
      "@media print{.dochead{display:none!important}body{padding:0}}" +
      "</style></head><body><div class='dochead'><button onclick='window.print()'>Печать / сохранить в PDF</button><button onclick='window.close()'>Закрыть</button></div>" + clone.innerHTML + "</body></html>";
    var w = window.open("", "_blank");
    if (w) {
      w.document.open(); w.document.write(html); w.document.close();
      setTimeout(function () { try { w.focus(); w.print(); } catch (e) { } }, 500);
    } else {
      var f = document.createElement("iframe");
      f.style.cssText = "position:fixed;right:0;bottom:0;width:0;height:0;border:0";
      document.body.appendChild(f);
      var d = f.contentWindow.document; d.open(); d.write(html); d.close();
      setTimeout(function () { try { f.contentWindow.focus(); f.contentWindow.print(); } catch (e) { } setTimeout(function () { f.remove(); }, 60000); }, 500);
    }
  });

  // ===================================================================== тема оформления (1.7)
  function themePref() { try { return localStorage.getItem("sg-theme") || "auto"; } catch (e) { return "auto"; } }
  function applyTheme(t) {
    var el = document.documentElement;
    if (t === "light" || t === "dark") el.setAttribute("data-theme", t); else el.removeAttribute("data-theme");
    try { if (t === "auto") localStorage.removeItem("sg-theme"); else localStorage.setItem("sg-theme", t); } catch (e) { }
    var dark = t === "dark" || (t === "auto" && window.matchMedia && matchMedia("(prefers-color-scheme: dark)").matches);
    Array.prototype.forEach.call(document.querySelectorAll("meta[name=theme-color]"), function (m) { m.setAttribute("content", dark ? "#000000" : "#f2f2f7"); m.removeAttribute("media"); });
  }
  // вид программы: «modern» (спокойный, в стиле Apple) или «classic» (как в версии 1.6)
  function designPref() { try { return localStorage.getItem("sg-design") === "classic" ? "classic" : "modern"; } catch (e) { return "modern"; } }
  function applyDesign(d) {
    try { if (d === "classic") localStorage.setItem("sg-design", "classic"); else localStorage.removeItem("sg-design"); } catch (e) { }
    var l = document.getElementById("ios-css"); if (l) l.disabled = d === "classic";
    document.documentElement.setAttribute("data-design", d);
  }
  function fsPref() { try { return localStorage.getItem("sg-fs") || "m"; } catch (e) { return "m"; } }
  function applyFs(v) {
    try { if (v === "m") localStorage.removeItem("sg-fs"); else localStorage.setItem("sg-fs", v); } catch (e) { }
    if (v === "m") document.documentElement.removeAttribute("data-fs"); else document.documentElement.setAttribute("data-fs", v);
  }
  function densePref() { try { return localStorage.getItem("sg-dense") || "normal"; } catch (e) { return "normal"; } }
  function applyDense(v) {
    try { if (v === "normal") localStorage.removeItem("sg-dense"); else localStorage.setItem("sg-dense", v); } catch (e) { }
    if (v === "normal") document.documentElement.removeAttribute("data-dense"); else document.documentElement.setAttribute("data-dense", v);
  }
  // упрощённое меню учителя (2.0): по умолчанию включено у учителей и классных руководителей
  function isTeacherOnly() { var u = S.me && S.me.user; return !!u && !u.can_manage && (u.role === "teacher" || u.role === "classteacher"); }
  function unitOpts(kind) {
    return [["", "—"]].concat((S._units || []).filter(function (x) { return x.kind === kind; }).map(function (x) { return [x.id, x.name]; }));
  }
  async function loadUnits() { if (isPro()) S._units = await GET("/api/units"); return S._units || []; }
  function menuPref() { try { return localStorage.getItem("sg-menu") === "full" ? "full" : "simple"; } catch (e) { return "simple"; } }
  function setMenuPref(v) { try { if (v === "full") localStorage.setItem("sg-menu", "full"); else localStorage.removeItem("sg-menu"); } catch (e) { } }
  var SIMPLE_MENU = ["#/", "#/journal", "#/finals", "#/ktp", "#/session", "#/pulse", "#/clubs", "#/classroom", "#/sheet", "#/behavior", "#/cards", "#/library", "#/schedule", "#/help"];
  function tabletPref() { try { return localStorage.getItem("sg-tablet") === "on" ? "on" : "off"; } catch (e) { return "off"; } }
  function applyTablet(v) {
    try { if (v === "on") localStorage.setItem("sg-tablet", "on"); else localStorage.removeItem("sg-tablet"); } catch (e) { }
    if (v === "on") document.documentElement.setAttribute("data-tablet", "1"); else document.documentElement.removeAttribute("data-tablet");
  }
  function pageAppearance() {
    window.scrollTo(0, 0); clear($main);
    var box = h("div", { class: "card", style: { maxWidth: "640px" } });
    function seg(title, hint, opts, cur, fn) {
      var wrap = h("div", { class: "apr-seg" });
      opts.forEach(function (o) {
        wrap.appendChild(h("button", { type: "button", class: cur() === o[0] ? "pri" : "", onclick: function () {
          fn(o[0]); Array.prototype.forEach.call(wrap.children, function (c, i) { c.className = opts[i][0] === cur() ? "pri" : ""; });
        } }, SG.ico(o[2], "mr"), o[1]));
      });
      return h("div", { style: { marginBottom: "22px" } }, h("h3", { style: { marginTop: 0 } }, title), h("p", { class: "muted" }, hint), wrap);
    }
    box.appendChild(seg("Вид программы", "Новое оформление спокойное и матовое, с нижней панелью вкладок на телефоне. Если оно не подходит, вернитесь к классическому виду — как в версии 1.6. Выбор действует только в этом браузере.",
      [["modern", "Современное", "palette"], ["classic", "Классическое", "table-list"]], designPref, applyDesign));
    box.appendChild(seg("Тема", "Светлая, тёмная или как в системе. Тема работает в современном оформлении.",
      [["auto", "Авто", "circle-half-stroke"], ["light", "Светлая", "sun"], ["dark", "Тёмная", "moon"]], themePref, applyTheme));
    if (window.I18N) {
      var lw = seg("Язык интерфейса · Мова інтэрфейсу", "Меню, кнопки, подсказки, печатные формы и справка. Введённые данные (ФИО, темы уроков, названия) не переводятся.",
        [["ru", "Русский", "language"], ["be", "Беларуская", "language"]], function () { return I18N.lang(); }, function (l) { if (l !== I18N.lang()) I18N.set(l); });
      lw.querySelector(".apr-seg").setAttribute("data-noi18n", "1"); box.appendChild(lw);
    }
    box.appendChild(seg("Размер шрифта", "Крупнее — удобнее на проекторе и для тех, кому мелкий текст читать трудно.",
      [["m", "Обычный", "font"], ["l", "Крупный", "font"], ["xl", "Очень крупный", "font"]], fsPref, applyFs));
    box.appendChild(seg("Плотность", "Компактный вид помещает в таблицы и журнал больше строк.",
      [["normal", "Обычная", "table-list"], ["compact", "Компактная", "table-cells"]], densePref, applyDense));
    box.appendChild(seg("Журнал на планшете", "Крупные ячейки журнала и ввод отметки касанием: нажмите на ячейку и выберите отметку на панели. Выбор действует на этом устройстве.",
      [["off", "Обычный", "table-list"], ["on", "Для планшета", "tablet-screen-button"]], tabletPref, applyTablet));
    if (isTeacherOnly()) box.appendChild(seg("Меню", "Упрощённое меню показывает только разделы для работы учителя. Полное — все разделы с группами.",
      [["simple", "Упрощённое", "list"], ["full", "Полное", "table-list"]], menuPref, function (v) { setMenuPref(v); renderShell(); route(); }));
    if (S.me.user.can_admin && window.I18N) {
      var dl = sel([["ru", "Русский"], ["be", "Беларуская"]], S.me.ui_lang || "ru");
      dl.onchange = safe(async function () { await PUT("/api/ui_lang", { lang: dl.value }); S.me.ui_lang = dl.value; toast("Сохранено"); });
      box.appendChild(h("div", { style: { marginBottom: "22px" } }, h("h3", { style: { marginTop: 0 } }, "Язык по умолчанию для всех"),
        h("p", { class: "muted" }, "Действует для тех, кто не выбрал язык сам — в том числе на странице входа. Задаёт администратор."), dl));
    }
    box.appendChild(h("div", null, h("button", { type: "button", onclick: function () { startTour(true); } }, SG.ico("circle-play", "mr"), "Пройти краткий тур")));
    head("Оформление", "Внешний вид программы на этом устройстве");
    $main.appendChild(box);
  }
  function themeSwitch() {
    var cur = themePref(), box = h("div", { class: "themesw", role: "group", "aria-label": "Тема оформления" });
    [["auto", "Авто", "circle-half-stroke"], ["light", "Светлая", "sun"], ["dark", "Тёмная", "moon"]].forEach(function (x) {
      box.appendChild(h("button", { type: "button", class: cur === x[0] ? "on" : "", onclick: function () {
        applyTheme(x[0]); Array.prototype.forEach.call(document.querySelectorAll(".themesw"), function (b) {
          Array.prototype.forEach.call(b.children, function (c, i) { c.className = ["auto", "light", "dark"][i] === x[0] ? "on" : ""; });
        });
      } }, SG.ico(x[2], "mr"), x[1]));
    });
    return box;
  }

  // ===================================================================== оболочка
  // [адрес, название, доступ, функция (отключаемая администратором)]
  var NAV_SCHOOL = [
    ["", [["#/", "Главная"]]],
    ["Уроки", [["#/journal", "Электронный журнал", "journal", "journal"], ["#/clubs", "Журнал ФЗ и ОпИ", "journal", "clubs"],
      ["#/pulse", "Активность", "pulse", "pulse"], ["#/finals", "Отметки по предмету", null, "finals"],
      ["#/ktp", "Тематическое планирование", null, "ktp"], ["#/session", "Сессия", "pro"]]],
    ["Мой класс", [["#/classroom", "Мой класс", "classroom", "classroom"], ["#/sheet", "Ведомость класса", null, "sheet"],
      ["#/behavior", "Поведение и итоги года", null, "behavior"], ["#/cards", "Табели для родителей", null, "cards"],
      ["#/library", "Учебники и библиотека", "library"]]],
    ["Расписание", [["#/schedule", "Расписание", null, "schedule"], ["#/subs", "Замены", null, "subs"]]],
    ["Анализ", [["#/control", "Контроль накопляемости", null, "control"], ["#/risk", "Прогноз и группа риска", null, "risk"],
      ["#/monitor", "Мониторинг журнала", "manage", "monitor"], ["#/close", "Закрытие периода", null, "finals"], ["#/analysis", "Сравнительный анализ", null, "analysis"],
      ["#/reports", "Отчёты и аналитика", null, "reports"], ["#/debts", "Задолженности по сессии", "pro"], ["#/department", "Передать в отдел образования", "all", "department"]]],
    ["Учреждение", [["#/classes", "Классы и нагрузка"], ["#/students", "Учащиеся"], ["#/staff", "Сотрудники", "manage"], ["#/subjects", "Предметы", "manage"],
      ["#/units", "Факультеты и кафедры", "pro_manage"], ["#/chairload", "Нагрузка кафедры", "chair"],
      ["#/school", "Паспорт учреждения"], ["#/years", "Учебный год", "manage"]]],
    ["Управление", [["#/admin", "Администрирование", "admin"], ["#/rios", "Обмен с РИОС", "rios"]]],
    ["Справка", [["#/help", "Как пользоваться"], ["#/about", "О программе"]]],
  ];
  var NAV_DEPT = [
    ["Отдел образования", [["#/", "Главная"], ["#/department", "Свод по учреждениям"]]],
    ["Настройки", [["#/school", "Сведения об отделе", "manage"], ["#/admin", "Администрирование", "admin"], ["#/about", "О программе"]]],
    ["Справка", [["#/help", "Как пользоваться"]]],
  ];
  var $main;
  // свёрнутые группы меню запоминаются в браузере; по умолчанию свёрнута «Справка»
  function navClosed() {
    try { var v = JSON.parse(localStorage.getItem("sg_nav_closed") || "null"); if (Array.isArray(v)) return v; } catch (e) { /* нет */ }
    return ["Справка"];
  }
  // 2.0: точки подключения модуля v20.js (уведомления, заметки, комментарии, планшет)
  var HOOKS = S.hooks = { shell: [], home: [], adminTabs: [], cell: [], name: [], card: [], boot: [] };
  function runHooks(k) { var args = Array.prototype.slice.call(arguments, 1); (HOOKS[k] || []).forEach(function (f) { try { f.apply(null, args); } catch (e) { console.error(e); } }); }
  function renderShell() {
    var u = S.me.user;
    var nav = h("nav", { class: "nav" });
    var flat = [], groups = [];
    var simple = !deptMode() && isTeacherOnly() && menuPref() === "simple";
    var navSrc = deptMode() ? NAV_DEPT : NAV_SCHOOL;
    if (simple) navSrc = [["", [].concat.apply([], navSrc.map(function (g) { return g[1]; }))]];
    navSrc.forEach(function (g) {
      var items = g[1].filter(function (it) {
        if (simple && SIMPLE_MENU.indexOf(it[0]) < 0) return false;
        // отключённая администратором функция скрыта у всех, включая администратора
        if (it[3] && !featOn(it[3])) return false;
        if (it[2] === "admin") return u.can_admin;
        if (it[2] === "manage") return u.can_manage;
        if (it[2] === "all") return u.can_manage || u.role === "viewer";
        if (it[2] === "journal") return journalOn();
        if (it[2] === "pulse") return true;
        if (isPro() && it[0] === "#/cards") return false;   // табели для родителей — только в школе
        if (it[2] === "pro") return isPro();
        if (it[2] === "pro_manage") return isPro() && u.can_manage;
        if (it[2] === "chair") return isPro() && (u.role === "chair" || u.can_manage || u.role === "viewer");
        if (it[2] === "classroom") return u.can_manage || (u.own_classes || []).length > 0;
        if (it[2] === "rios") return u.can_admin && S.me.country !== "RU" && !isPro();
        if (it[2] === "library") return !!u.library_on && (u.can_manage || u.can_admin || u.role === "workspace" || u.role === "viewer" || (u.own_classes || []).length > 0);
        return true;
      });
      if (!items.length) return;
      groups.push([g[0] || "Главная", items]);
      var box = h("div", { class: "nav-items" });
      items.forEach(function (it) { flat.push(it); box.appendChild(h("a", { href: it[0], "data-r": it[0] }, SG.ico(SG.pageIcon(it[1]) || "circle-info", "nv"), it[1])); });
      if (g[0]) {
        var closed = navClosed().indexOf(g[0]) >= 0;
        var gh = h("button", { type: "button", class: "grp gx" + (closed ? " closed" : ""), "aria-expanded": closed ? "false" : "true" },
          h("span", { class: "gt" }, g[0]), h("span", { class: "cnt" }, String(items.length)), SG.ico("angle-down", "chev"));
        gh.onclick = function () {
          var c = !gh.classList.contains("closed");
          gh.classList.toggle("closed", c); gh.setAttribute("aria-expanded", c ? "false" : "true"); box.hidden = c;
          var list = navClosed().filter(function (x) { return x !== g[0]; }); if (c) list.push(g[0]);
          try { localStorage.setItem("sg_nav_closed", JSON.stringify(list)); } catch (e) { /* приватный режим */ }
        };
        box.hidden = closed;
        nav.appendChild(gh);
      }
      nav.appendChild(box);
    });
    if (isTeacherOnly() && !deptMode())
      nav.appendChild(h("a", { class: "nav-full", href: "javascript:void 0", onclick: function () { setMenuPref(simple ? "full" : "simple"); renderShell(); route(); } },
        SG.ico(simple ? "angles-down" : "angles-up", "nv"), simple ? "Полное меню" : "Упрощённое меню"));
    S.navFlat = flat;
    // нижняя панель вкладок для телефона: до четырёх главных разделов + «Ещё»
    var tabbar = h("nav", { class: "tabbar", "aria-label": "Основные разделы" });
    var want = deptMode() ? ["#/", "#/department"] : ["#/", "#/journal", "#/pulse", "#/sheet", "#/reports"];
    var shortName = { "#/": "Главная", "#/journal": "Журнал", "#/pulse": "Активность", "#/sheet": "Ведомость", "#/reports": "Отчёты", "#/department": "Свод" };
    var tabHrefs = want.filter(function (w) { return flat.some(function (it) { return it[0] === w; }); }).slice(0, 4);
    tabHrefs.forEach(function (w) {
      var it = flat.filter(function (x) { return x[0] === w; })[0];
      tabbar.appendChild(h("a", { href: w, "data-r": w }, SG.ico(SG.pageIcon(it[1]) || "circle-info"), h("span", { class: "lb" }, shortName[w] || it[1])));
    });
    tabbar.appendChild(h("button", { type: "button", "data-more": "1", onclick: function () { moreSheet(groups, tabHrefs); } }, SG.ico("ellipsis"), h("span", { class: "lb" }, "Ещё")));
    var ysel = sel(S.me.years.map(function (y) { return [y.id, y.name + (y.is_current ? " (текущий)" : "")]; }), S.year && S.year.id,
      { style: { width: "100%", marginTop: "6px", background: "#2b4f8c", color: "#fff", border: "0" } });
    ysel.onchange = function () { S.year = S.me.years.filter(function (y) { return String(y.id) === ysel.value; })[0]; route(); };
    $main = h("main", { class: "main" });
    clear($app).appendChild(h("div", { class: "shell" }, tabbar,
      h("aside", { class: "side" },
        h("div", { class: "brand" }, h("img", { src: "icon.svg", alt: "" }), h("div", null, h("b", null, "SchoolGrade"), h("small", null, S.me.school["Наименование"] || "учёт успеваемости"))),
        h("div", { class: "side-tools" }, h("button", { type: "button", class: "spot-btn", onclick: function () { spotlight(); } }, SG.ico("magnifying-glass", "mr"), h("span", null, "Поиск"), h("kbd", null, "Ctrl K")),
          h("span", { class: "notif-slot" })),
        nav,
        u.can_manage && !deptMode() ? h("div", { style: { padding: "8px 12px" } }, h("button", { class: "danger", style: { width: "100%" }, onclick: emergencyDialog }, SG.ico("bullhorn", "mr"), "Экстренное оповещение")) : null,
        h("div", { class: "who" }, h("div", null, u.full_name || u.login), h("div", null, u.role_name),
          S.me.years.length ? ysel : null, themeSwitch(),
          h("div", { style: { marginTop: "8px" } }, h("a", { href: "#/help", style: { fontWeight: "600" } }, SG.ico("circle-question", "nv"), "Как пользоваться"), h("br"),
            h("a", { href: "javascript:void 0", style: { fontWeight: "600" }, onclick: supportDialog }, SG.ico("headset", "nv"), "Техподдержка"), h("br"), h("a", { href: "#/appearance" }, "Оформление"), " · ", h("a", { href: "#/password" }, "Сменить пароль"), " · ",
            h("a", { href: "javascript:void 0", onclick: safe(async function () { await POST("/api/logout"); S.me = null; renderLogin(); }) }, "Выход")))),
      $main));
    runHooks("shell", $app);
  }
  window.addEventListener("hashchange", function () { if (S.me) { route(); runHooks("shell", $app); } });

  // ===================================================================== техподдержка СЮП (2.0)
  function supportUrl() {
    var ab = S.me.about || {};
    return (S.me.support_url || "https://id.syp.by/support.php") + "?from=schoolgrade&ver=" + encodeURIComponent(ab.version || "") + "&bits=" + (ab.bits || 32) +
      "&school=" + encodeURIComponent((S.me.school || {})["Наименование"] || "");
  }
  function supportDialog() {
    var url = supportUrl(), qr = h("div", { class: "sup-qr" });
    try { qr.innerHTML = QR.svg(url, { size: 200, margin: 2 }); } catch (e) { qr.textContent = ""; }
    modal("Техподдержка СЮП", h("div", { class: "sup" },
      h("div", null,
        h("p", { style: { marginTop: 0 } }, "Опишите вопрос или ошибку в форме техподдержки. Версия программы, разрядность и учреждение уже подставлены."),
        h("p", null, h("a", { class: "btn pri", href: url, target: "_blank", rel: "noopener" }, SG.ico("headset", "mr"), "Открыть форму")),
        h("p", { class: "hint" }, "На этом компьютере нет интернета? Отсканируйте код камерой телефона — форма откроется на телефоне."),
        h("p", { class: "hint" }, "SchoolGrade " + ((S.me.about || {}).version || "") + " · " + ((S.me.about || {}).bits || 32) + " бит")),
      qr));
  }

  // ===================================================================== быстрый поиск Ctrl+K (2.0)
  function lsArr(k) { try { var v = JSON.parse(localStorage.getItem(k) || "[]"); return Array.isArray(v) ? v : []; } catch (e) { return []; } }
  function lsArrSet(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) { /* приватный режим */ } }
  function navItemOf(hash) {
    var base = hash.split("?")[0];
    return (S.navFlat || []).filter(function (it) { return it[0] === base; })[0];
  }
  function rememberRecent(hash) {
    var it = navItemOf(hash);
    if (!it || it[0] === "#/") return;
    var r = lsArr("sg_recent").filter(function (x) { return x !== it[0]; });
    r.unshift(it[0]); lsArrSet("sg_recent", r.slice(0, 6));
  }
  function spotlight() {
    if (document.querySelector(".spot-bg")) return;
    var bg = h("div", { class: "spot-bg" });
    var inp = h("input", { type: "search", placeholder: "Раздел, учащийся или класс…", autocomplete: "off", "aria-label": "Быстрый поиск" });
    var list = h("div", { class: "spot-list", role: "listbox" });
    var items = [], cur = 0, seq = 0, classes = null;
    function close() { bg.remove(); document.removeEventListener("keydown", onKey, true); }
    function go(it) { close(); if (it.fn) it.fn(); else location.hash = it.href; }
    function norm(x) { return String(x || "").toLowerCase().replace(/ё/g, "е"); }
    function favs() { return lsArr("sg_fav"); }
    function toggleFav(href, e) {
      e.stopPropagation(); e.preventDefault();
      var f = favs(), i = f.indexOf(href);
      if (i >= 0) f.splice(i, 1); else f.unshift(href);
      lsArrSet("sg_fav", f.slice(0, 12)); draw(inp.value);
    }
    function pageItem(it) { return { icon: SG.pageIcon(it[1]) || "circle-info", title: it[1], sub: "раздел", href: it[0], page: true }; }
    function render(groups) {
      clear(list); items = [];
      groups.forEach(function (g) {
        if (!g[1].length) return;
        list.appendChild(h("div", { class: "spot-h" }, g[0]));
        g[1].forEach(function (it) {
          var idx = items.length; items.push(it);
          var star = it.page ? h("a", { href: "javascript:void 0", class: "spot-star" + (favs().indexOf(it.href) >= 0 ? " on" : ""), title: "В избранное", onclick: function (e) { toggleFav(it.href, e); } }, SG.ico("star")) : null;
          list.appendChild(h("div", { class: "spot-it" + (idx === cur ? " on" : ""), role: "option", onmousemove: function () { if (cur !== idx) { cur = idx; mark(); } }, onclick: function () { go(it); } },
            SG.ico(it.icon, "spot-ic"), h("span", { class: "spot-t" }, it.title), it.sub ? h("span", { class: "spot-s" }, it.sub) : null, star));
        });
      });
      if (!items.length) list.appendChild(h("div", { class: "spot-empty" }, "Ничего не найдено"));
    }
    function mark() { Array.prototype.forEach.call(list.querySelectorAll(".spot-it"), function (e, i) { e.classList.toggle("on", i === cur); if (i === cur) e.scrollIntoView({ block: "nearest" }); }); }
    async function draw(q) {
      var my = ++seq; cur = 0;
      var f = norm(q.trim());
      if (!f) {
        var fv = favs().map(navItemOf).filter(Boolean).map(pageItem);
        var rc = lsArr("sg_recent").filter(function (x) { return favs().indexOf(x) < 0; }).map(navItemOf).filter(Boolean).map(pageItem);
        render([["Избранное", fv], ["Недавние", rc], ["Все разделы", fv.length || rc.length ? [] : (S.navFlat || []).slice(0, 8).map(pageItem)]]);
        return;
      }
      var pages = (S.navFlat || []).filter(function (it) { return norm(it[1]).indexOf(f) >= 0; }).map(pageItem);
      render([["Разделы", pages]]);
      if (f.length < 2 || !S.year) return;
      try {
        if (!classes) classes = await GET("/api/classes", { year_id: yid() });
        var cl = classes.filter(function (c) { return norm(c.name).replace(/[«»"\s]/g, "").indexOf(f.replace(/[«»"\s]/g, "")) === 0; }).slice(0, 5).map(function (c) {
          return { icon: "users", title: c.name + " класс", sub: "журнал класса", href: "#/journal?cid=" + c.id };
        });
        var st = [];
        if (S.me.user.can_manage || S.me.user.role === "viewer" || (S.me.user.own_classes || []).length) {
          var rs = await GET("/api/students", { q: q.trim(), year_id: yid() });
          st = rs.slice(0, 8).map(function (x) {
            return { icon: "user", title: x.last_name + " " + x.first_name, sub: x.grade ? x.grade + " «" + x.letter + "»" : "без класса", fn: function () { studentDialog(x.id, x.class_id, function () { }); } };
          });
        }
        if (my !== seq) return;
        render([["Разделы", pages], ["Классы", cl], ["Учащиеся", st]]);
      } catch (e) { /* нет прав или сети — остаются разделы */ }
    }
    function onKey(e) {
      if (e.key === "Escape") { e.preventDefault(); close(); }
      else if (e.key === "ArrowDown") { e.preventDefault(); if (items.length) { cur = (cur + 1) % items.length; mark(); } }
      else if (e.key === "ArrowUp") { e.preventDefault(); if (items.length) { cur = (cur - 1 + items.length) % items.length; mark(); } }
      else if (e.key === "Enter") { e.preventDefault(); if (items[cur]) go(items[cur]); }
    }
    var tmr = null;
    inp.addEventListener("input", function () { clearTimeout(tmr); tmr = setTimeout(function () { draw(inp.value); }, 140); });
    bg.addEventListener("mousedown", function (e) { if (e.target === bg) close(); });
    document.addEventListener("keydown", onKey, true);
    bg.appendChild(h("div", { class: "spot" }, h("div", { class: "spot-in" }, SG.ico("magnifying-glass", "spot-ic"), inp, h("kbd", null, "Esc")), list,
      h("div", { class: "spot-foot" }, h("span", null, h("kbd", null, "↑"), h("kbd", null, "↓"), " выбор"), h("span", null, h("kbd", null, "Enter"), " открыть"), h("span", null, SG.ico("star"), " — в избранное"))));
    document.body.appendChild(bg);
    draw("");
    setTimeout(function () { inp.focus(); }, 20);
  }
  document.addEventListener("keydown", function (e) {
    if ((e.ctrlKey || e.metaKey) && !e.altKey && (e.key === "k" || e.key === "K" || e.key === "л" || e.key === "Л") && S.me && $main) { e.preventDefault(); spotlight(); }
  });
  // лист «Ещё»: все разделы, учебный год, тема, выход
  function moreSheet(groups, tabHrefs) {
    var u = S.me.user, close;
    var body = h("div", { class: "more-sheet" });
    groups.forEach(function (g) {
      body.appendChild(h("div", { class: "mg" }, g[0]));
      g[1].forEach(function (it) {
        body.appendChild(h("a", { class: "mi", href: it[0], onclick: function () { close(); } }, SG.ico(SG.pageIcon(it[1]) || "circle-info"), it[1]));
      });
    });
    if (S.me.years.length) {
      var ys = sel(S.me.years.map(function (y) { return [y.id, y.name + (y.is_current ? " (текущий)" : "")]; }), S.year && S.year.id);
      ys.onchange = function () { S.year = S.me.years.filter(function (y) { return String(y.id) === ys.value; })[0]; close(); route(); };
      body.appendChild(h("div", { class: "mg" }, "Учебный год")); body.appendChild(ys);
    }
    body.appendChild(h("div", { class: "mg" }, "Оформление")); body.appendChild(themeSwitch());
    body.appendChild(h("a", { class: "mi", href: "#/appearance", onclick: function () { close(); } }, SG.ico("palette"), "Вид программы и тема"));
    body.appendChild(h("div", { class: "mg" }, u.full_name || u.login));
    body.appendChild(h("div", { class: "muted" }, u.role_name));
    body.appendChild(h("a", { class: "mi", href: "#/password", onclick: function () { close(); } }, SG.ico("key"), "Сменить пароль"));
    body.appendChild(h("a", { class: "mi", href: "javascript:void 0", onclick: safe(async function () { close(); await POST("/api/logout"); S.me = null; renderLogin(); }) }, SG.ico("right-from-bracket"), "Выход"));
    close = modal("Разделы", body, []);
  }
  if ("serviceWorker" in navigator && window.isSecureContext) {
    window.addEventListener("load", function () { navigator.serviceWorker.register("sw.js").catch(function () { }); });
  }

  var ROUTES = {};
  function route() {
    if (!$main) return;
    var hash = location.hash || "#/";
    var parts = hash.slice(2).split("?");
    var name = parts[0].split("/")[0];
    var params = {};
    (parts[1] || "").split("&").forEach(function (kv) { if (kv) { var p = kv.split("="); params[decodeURIComponent(p[0])] = decodeURIComponent(p[1] || ""); } });
    var onTab = false;
    Array.prototype.forEach.call(document.querySelectorAll(".nav a,.tabbar a"), function (a) {
      var r = a.getAttribute("data-r");
      var on = (r === "#/" + name || (r === "#/" && name === ""));
      a.className = on ? "on" : "";
      if (on && a.parentNode.className === "tabbar") onTab = true;
    });
    var more = document.querySelector(".tabbar button[data-more]");
    if (more) more.className = onTab ? "" : "on-more";
    window.scrollTo(0, 0);
    clear($main);
    S.rid++;
    var fn = ROUTES[name] || ROUTES[""];
    rememberRecent(hash);
    if (name === "password") return pagePassword();
    if (name === "appearance") return pageAppearance();
    var navIt = null;
    (deptMode() ? NAV_DEPT : NAV_SCHOOL).forEach(function (g) { g[1].forEach(function (it) { if (it[0] === "#/" + name) navIt = it; }); });
    if (navIt && navIt[3] && !featOn(navIt[3])) {
      // прямая ссылка на отключённую функцию ведёт на главную
      toast("Раздел «" + navIt[1] + "» отключён администратором");
      location.replace("#/");
      return;
    }
    if (!deptMode() && !S.year && ["", "about", "help", "years", "school", "admin", "subjects", "staff"].indexOf(name) < 0) {
      $main.appendChild(h("div", { class: "card" }, h("h2", null, "Учебный год не создан"),
        S.me.user.can_manage ? h("a", { href: "#/years" }, "Создайте учебный год") : "Обратитесь к администратору."));
      return;
    }
    safe(fn)(params);
  }
  function setParams(p) {
    var name = (location.hash.slice(2).split("?")[0]);
    history.replaceState(null, "", "#/" + name + qs(p));
  }
  function head(title, sub, right) {
    $main.appendChild(h("div", { class: "pagehead" }, h("div", null, h("h1", null, title), sub ? h("div", { class: "sub" }, sub) : null), right || null));
  }
  function yid() { return S.year ? S.year.id : null; }
  function kindsOf(includeFinal) {
    var sc = (S.year && S.year.scheme) || "quarters";
    var Q = [["q1", "1 четверть"], ["q2", "2 четверть"], ["q3", "3 четверть"], ["q4", "4 четверть"]], Hh = [["h1", "1 полугодие"], ["h2", "2 полугодие"]];
    var k = sc === "halves" ? Hh : Q;
    // у отдельных предметов может быть другой вид аттестации — тогда в списке есть и четверти, и полугодия
    var has = function (kind) { return (S._periods || []).some(function (p) { return p.kind === kind; }); };
    if (sc === "halves" && has("q1")) k = Hh.concat(Q);
    if (sc !== "halves" && has("h1")) k = Q.concat(Hh);
    if (includeFinal) k = k.concat([["year", "Годовая"], ["exam", "Экзамен"], ["final", "Итоговая"]]);
    return k;
  }
  function curKind() {
    var today = new Date().toISOString().slice(0, 10);
    return (S._periods || []).reduce(function (acc, p) { return (p.start_date && p.start_date <= today && p.end_date >= today) ? p.kind : acc; }, kindsOf()[0][0]);
  }
  async function loadPeriods() {
    var ys = await GET("/api/years");
    S.me.years = ys;
    var y = ys.filter(function (x) { return S.year && x.id === S.year.id; })[0];
    S._periods = y ? y.periods : [];
    if (y) S.year = y;
  }
  function pagePassword() { renderChangePassword(false); }
  function journalOn() { return !S.me.features || S.me.features.journal !== false; }
  function featOn(k) { return !S.me.features || S.me.features[k] !== false; }

  // ===================================================================== главная
  ROUTES[""] = async function () {
    var u = S.me.user;
    head("Здравствуйте, " + (u.full_name || u.login), (S.me.school["Наименование"] || "") + (S.year ? " · " + S.year.name + " учебный год" : ""));
    if (u.can_admin && S.me.refs_notice)
      $main.appendChild(h("div", { class: "upd-banner" }, SG.ico("circle-check", "mr"), "Справочник обновлён автоматически: выпуск " + S.me.refs_notice.version + ". ",
        h("a", { href: "#/admin?tab=refs" }, "Подробнее")));
    if (u.can_admin && S.me.refs_pending)
      $main.appendChild(h("div", { class: "upd-banner" }, SG.ico("book-bookmark", "mr"), "Доступно обновление справочника: выпуск " + S.me.refs_pending.version + ". ",
        h("a", { href: "#/admin?tab=refs" }, "Посмотреть и принять")));
    if (deptMode()) {
      var pk = await GET("/api/department/packages");
      $main.appendChild(h("div", { class: "card" }, h("h2", { style: { marginTop: 0 } }, "Режим «Отдел (управление) образования»"),
        h("p", null, "Загружено пакетов от учреждений: " + pk.length + "."),
        h("div", { class: "bar" }, h("a", { class: "btn pri", href: "#/department" }, "Свод по учреждениям"),
          h("a", { class: "btn", href: "#/school" }, "Сведения об отделе"))));
      return;
    }
    if (!S.year) return;
    await loadPeriods();
    runHooks("home", $main);
    var tiles = h("div", { class: "tiles" });
    $main.appendChild(tiles);
    var classes = await GET("/api/classes", { year_id: yid() });
    var mine = await GET("/api/assignments", { year_id: yid(), mine: 1 });
    var nStud = classes.reduce(function (a, c) { return a + c.n; }, 0);
    [[classes.length, "классов доступно"], [nStud, "учащихся в них"], [mine.length, "моих предметов в классах"],
      [kindsOf().filter(function (k) { return k[0] === curKind(); })[0][1], "текущий учебный период"]].forEach(function (t) {
        tiles.appendChild(h("div", { class: "tile" }, h("b", null, t[0]), h("span", null, t[1])));
      });
    var tdSlot = h("div");
    $main.appendChild(tdSlot);
    todayCard().then(function (c) { if (c) tdSlot.appendChild(c); });
    var g = h("div", { class: "grid2" });
    $main.appendChild(g);
    var isClub = function (a) { return a.category && a.category !== "subject"; };
    var jHref = function (a) { return journalOn() ? (isClub(a) && featOn("clubs") ? "#/clubs?aid=" + a.id : "#/journal?cid=" + a.class_id + "&aid=" + a.id) : "#/finals?aid=" + a.id; };
    var c1 = h("div", { class: "card" }, h("h2", { style: { marginTop: 0 } }, journalOn() ? "Мои журналы" : "Мои предметы"));
    if (!mine.length) c1.appendChild(h("div", { class: "muted" }, u.staff_id ? "Нагрузка не назначена." : "Учётная запись не связана с сотрудником — обратитесь к администратору."));
    else c1.appendChild(h("div", { class: "subjgrid homegrid" }, mine.map(function (a) {
      return h("div", { class: "subjcard homecard" },
        h("a", { class: "hc-main", href: jHref(a) }, h("b", null, a.class_name + " · " + a.subject + (a.group_name ? " (" + a.group_name + ")" : "")),
          h("small", null, isClub(a) ? (a.category === "fz" ? "факультативные занятия" : "объединение по интересам") : (a.hours ? a.hours + " ч/нед" : ""))),
        h("div", { class: "hc-links" },
          featOn("finals") ? h("a", { href: "#/finals?aid=" + a.id }, "отметки за периоды") : null,
          featOn("ktp") && !isClub(a) ? h("a", { href: "#/ktp?aid=" + a.id }, "КТП") : null,
          featOn("sheet") ? h("a", { href: "#/sheet?cid=" + a.class_id }, "ведомость") : null));
    })));
    g.appendChild(c1);
    var own = classes.filter(function (c) { return u.own_classes.indexOf(c.id) >= 0; });
    var c2 = h("div", { class: "card" }, h("h2", { style: { marginTop: 0 } }, own.length ? "Мой класс" : "Классы"));
    c2.appendChild(h("div", { class: "subjgrid homegrid" }, (own.length ? own : classes).map(function (c) {
      return h("div", { class: "subjcard homecard" },
        h("a", { class: "hc-main", href: journalOn() && featOn("journal") ? "#/journal?cid=" + c.id : "#/classes?cid=" + c.id },
          h("b", null, c.name + " класс"), h("small", null, c.n + " уч-ся · " + (c.teacher || "кл. рук. не назначен"))),
        h("div", { class: "hc-links" },
          h("a", { href: "#/classes?cid=" + c.id }, "состав"),
          featOn("sheet") ? h("a", { href: "#/sheet?cid=" + c.id }, "ведомость") : null,
          own.length && featOn("classroom") ? h("a", { href: "#/classroom?cid=" + c.id }, "кабинет кл. рук.") : null));
    })));
    g.appendChild(c2);
    if (u.can_admin) GET("/api/update_check").then(function (U) {
      if (U.newer) tiles.parentNode.insertBefore(h("div", { class: "card warnbox" }, "Доступна новая версия SchoolGrade " + U.latest + ". ",
        h("a", { href: U.url, target: "_blank", rel: "noopener" }, "Скачать с GitHub")), tiles);
    }).catch(function () {});
    if (featOn("control")) try {
      var acc = await GET("/api/reports/accumulation", { year_id: yid(), kind: curKind() });
      var tot = Object.keys(acc.counts).reduce(function (a, k) { return a + acc.counts[k]; }, 0);
      if (tot) {
        $main.appendChild(h("div", { class: "card warnbox" }, h("b", null, "Контроль накопляемости отметок: замечаний — " + tot),
          h("div", { class: "hint" }, Object.keys(acc.counts).filter(function (k) { return acc.counts[k]; }).map(function (k) { return acc.issue_names[k] + ": " + acc.counts[k]; }).join(" · ")),
          h("a", { class: "btn", href: "#/control", style: { marginTop: "6px", display: "inline-block" } }, "Подробнее")));
      }
    } catch (e) { /* период не задан — пропустить */ }
    var lg = h("div", { class: "card legend" }, h("b", null, "Уровни результатов учебной деятельности: "),
      S.me.levels.map(function (l) { return ["lv-" + l.code, l.name.toLowerCase() + " " + (l.range[0] === l.range[1] ? l.range[0] : l.range[0] + "–" + l.range[1])]; }).map(function (x) {
        return h("span", null, h("i", { class: x[0] }), x[1]);
      }), h("div", { class: "hint" }, "Специальные отметки: зач. — зачтено, незач. — не зачтено, осв. — освобождён, н/а — не аттестован, н/и — не изучал; в журнале «н» — отсутствовал. Поведение: прим., уд., неуд."));
    $main.appendChild(lg);
  };

  // ===================================================================== календарно-тематическое планирование
  ROUTES.ktp = async function (params) {
    await loadPeriods();
    head("Календарно-тематическое планирование", "Темы уроков по плану учителя; в журнале тема нового урока подставляется автоматически");
    var tab = params.tab || "plan";
    $main.appendChild(h("div", { class: "tabs" }, [["plan", "План по предмету"], ["progress", "Выполнение программы"]].map(function (t) {
      return h("a", { href: "javascript:void 0", class: tab === t[0] ? "on" : "", onclick: function () { params.tab = t[0]; setParams(params); route(); } }, t[1]);
    })));
    if (tab === "progress") {
      var bar0 = h("div", { class: "bar noprint" }, h("span", { class: "sp" }),
        h("button", { onclick: function () { download("/api/reports/ktp_progress", { year_id: yid(), format: "xlsx" }); } }, "Excel"),
        h("button", { onclick: function () { printDoc(); } }, SG.ico("print", "mr"), "Печать"));
      $main.appendChild(bar0);
      $main.appendChild(reportTable(await GET("/api/reports/ktp_progress", { year_id: yid() })));
      return;
    }
    var bar = h("div", { class: "bar" }); $main.appendChild(bar);
    var area = h("div"); $main.appendChild(area);
    bar.appendChild(await assignmentPicker(params, function (v) { params.aid = v; setParams(params); load(); }));
    var K = null, items = [], dirty = false;
    window.onbeforeunload = null;

    function markDirty() { dirty = true; saveBtn && (saveBtn.disabled = false); }
    var saveBtn = null;

    var load = safe(async function () {
      clear(area);
      if (!params.aid) { area.appendChild(h("div", { class: "card muted" }, "Выберите класс и предмет.")); return; }
      K = await GET("/api/assignments/" + params.aid + "/ktp");
      items = K.items.map(function (x) { return Object.assign({}, x); });
      dirty = false;
      render();
    });

    function render() {
      clear(area);
      var a = K.assignment, st = K.stats, edit = K.can_edit;
      saveBtn = h("button", { class: "pri", disabled: !dirty, onclick: safe(save) }, "Сохранить");
      area.appendChild(h("div", { class: "card" },
        h("div", { class: "bar" }, h("b", null, a.class_name + " · " + a.subject + (a.group_name ? " (" + a.group_name + ")" : "")), h("span", { class: "muted" }, a.teacher || ""), h("span", { class: "sp" }),
          h("span", { class: "pill " + (st.items ? "ok" : "warn") }, st.items ? "Тем: " + st.items + ", часов: " + String(st.hours).replace(".", ",") : "КТП не загружено"),
          st.items ? h("span", { class: "pill" }, "Проведено по КТП: " + st.lessons_linked + " из " + st.lessons_total + " уроков в журнале") : null),
        edit ? h("div", { class: "bar", style: { marginTop: "8px" } },
          h("button", { onclick: safe(fromFile) }, "Загрузить из файла…"),
          h("button", { onclick: pasteDialog }, "Вставить текст…"),
          h("button", { onclick: safe(copyDialog) }, "Скопировать из другого класса…"),
          h("button", { onclick: function () { items.push({ topic: "", hours: 1, planned_date: "", homework: "", section: items.length ? items[items.length - 1].section : "", done: [] }); markDirty(); render(); focusLast(); } }, "+ Строка"),
          h("span", { class: "sp" }),
          items.length ? h("button", { title: "Расставить плановые даты по дням недели", onclick: function () { scheduleDialog("dates"); } }, "Расставить даты…") : null,
          items.length && (!S.me.features || S.me.features.journal !== false) ? h("button", { title: "Создать уроки в электронном журнале по расписанию", onclick: function () { scheduleDialog("lessons"); } }, "Уроки в журнал…") : null,
          items.length ? h("button", { onclick: function () { download("/api/assignments/" + params.aid + "/ktp/xlsx"); } }, "Excel") : null,
          saveBtn) : null,
        h("div", { class: "hint" }, "Поддерживаются таблицы Word (.docx), Excel (.xlsx, .xls), CSV и простой список «1. Тема урока». ",
          "Столбцы (№, тема, количество часов, дата, домашнее задание) определяются автоматически; строки-разделы («Раздел 1. …») запоминаются как названия разделов.")));
      if (!items.length) { area.appendChild(h("div", { class: "card muted" }, edit ? "Загрузите КТП из файла, вставьте список тем или скопируйте из другого класса." : "КТП для этого предмета не загружено.")); return; }
      var lastSection = null;
      var rows = [];
      items.forEach(function (it, i) {
        if (it.section && it.section !== lastSection) rows.push(h("tr", { class: "grp" }, h("td", { colspan: 8 }, it.section)));
        lastSection = it.section;
        var inp = function (key, attrs) {
          var e = h("input", Object.assign({ value: it[key] === undefined || it[key] === null ? "" : String(it[key]), disabled: !edit }, attrs || {}));
          e.oninput = function () { it[key] = e.value; markDirty(); };
          return e;
        };
        var isNext = K.next_id && it.id === K.next_id;
        rows.push(h("tr", { class: isNext ? "ktp-next" : "" },
          h("td", { class: "n" }, i + 1),
          h("td", null, inp("topic", { class: "ktp-topic", placeholder: "Тема урока" })),
          h("td", null, inp("hours", { class: "ktp-h", inputmode: "decimal" })),
          h("td", null, (function () {
            var e = inp("planned_date", { type: "date", class: "ktp-d" });
            e.onchange = function () { it.planned_date = e.value; if (placeByDate(it)) { render(); toast("Строка перемещена по дате"); } };
            return e;
          })()),
          h("td", null, inp("homework", { class: "ktp-hw", placeholder: "Домашнее задание" })),
          h("td", { class: "muted", style: { fontSize: "12px" } }, (it.done || []).map(fmtDate).join(", ") + (isNext ? (it.done && it.done.length ? " · " : "") + "следующая" : "")),
          h("td", null, inp("section", { class: "ktp-s", placeholder: "Раздел" })),
          h("td", null, edit ? h("a", { href: "javascript:void 0", title: "Удалить строку", onclick: function () {
            if ((it.done || []).length && !confirmBox("Тема уже использована в журнале (" + it.done.map(fmtDate).join(", ") + "). Удалить строку? Темы уроков в журнале сохранятся.")) return;
            items.splice(i, 1); markDirty(); render();
          } }, SG.ico("xmark")) : null)));
      });
      area.appendChild(h("div", { class: "card tw" }, h("table", { class: "t ktp" },
        h("thead", null, h("tr", null, ["№", "Тема урока", "Часов", "Дата по плану", "Домашнее задание", "Проведено (журнал)", "Раздел", ""].map(function (x) { return h("th", null, x); }))),
        h("tbody", null, rows))));
    }
    /* строка с датой встаёт по хронологии среди строк с датами; строки без даты остаются на местах */
    function placeByDate(it) {
      if (!it.planned_date) return false;
      var from = items.indexOf(it);
      var rest = items.filter(function (x) { return x !== it; });
      var to = rest.length;
      for (var i = 0; i < rest.length; i++) {
        if (rest[i].planned_date && rest[i].planned_date > it.planned_date) { to = i; break; }
      }
      if (to === rest.length) {     // позже всех: сразу после последней строки с более ранней датой
        var lastDated = -1;
        rest.forEach(function (x, i) { if (x.planned_date) lastDated = i; });
        if (lastDated >= 0 && from > lastDated) return false;   // и так стоит после неё
        to = lastDated + 1;
      }
      if (to === from) return false;
      rest.splice(to, 0, it);
      items = rest;
      if (rest[to - 1] && rest[to + 1] && rest[to - 1].section === rest[to + 1].section && it.section !== rest[to - 1].section) it.section = rest[to - 1].section;
      markDirty();
      return true;
    }
    function focusLast() { var l = area.querySelectorAll("input.ktp-topic"); if (l.length) l[l.length - 1].focus(); }

    async function save() {
      K = await PUT("/api/assignments/" + params.aid + "/ktp", { items: items.map(function (x) { return { id: x.id, topic: x.topic, hours: x.hours, planned_date: x.planned_date, homework: x.homework || "", section: x.section, note: x.note || "" }; }) });
      items = K.items.map(function (x) { return Object.assign({}, x); }); dirty = false; render(); toast("КТП сохранено");
    }

    function norm(t) { return String(t || "").toLowerCase().replace(/ё/g, "е").replace(/[^a-zа-я0-9іў]+/g, " ").trim(); }
    function applyParsed(parsed, notes) {
      var hasLinks = items.some(function (x) { return (x.done || []).length; });
      var body = h("div", null,
        h("div", { class: "hint" }, notes.join(". ") + "."),
        h("div", { style: { maxHeight: "50vh", overflow: "auto", marginTop: "8px" } }, h("table", { class: "t" },
          h("thead", null, h("tr", null, ["№", "Раздел", "Тема", "Ч.", "Дата", "Д/з"].map(function (x) { return h("th", null, x); }))),
          h("tbody", null, parsed.slice(0, 400).map(function (x) {
            return h("tr", null, h("td", { class: "n" }, x.num), h("td", { class: "muted" }, x.section || ""), h("td", null, x.topic), h("td", { class: "n" }, String(x.hours).replace(".", ",")), h("td", null, fmtDate(x.planned_date)), h("td", { class: "muted" }, x.homework || ""));
          })))),
        h("p", null, "Найдено уроков: " + parsed.length + "."));
      var btns = [{ text: items.length ? "Заменить текущее КТП" : "Загрузить", cls: "pri", fn: function () {
        // сохранить связи с уроками журнала для совпадающих тем
        var byTopic = {};
        items.forEach(function (x) { if (x.id) byTopic[norm(x.topic)] = byTopic[norm(x.topic)] || x; });
        items = parsed.map(function (p) { var old = byTopic[norm(p.topic)]; delete byTopic[norm(p.topic)]; return Object.assign({ done: old ? old.done : [] }, p, old ? { id: old.id } : {}); });
        markDirty(); render(); toast("Проверьте список и нажмите «Сохранить»");
      } }];
      if (items.length) btns.push({ text: "Добавить в конец", fn: function () { items = items.concat(parsed.map(function (p) { return Object.assign({ done: [] }, p); })); markDirty(); render(); toast("Проверьте список и нажмите «Сохранить»"); } });
      if (hasLinks) body.appendChild(h("div", { class: "hint" }, "При замене связь с уроками журнала сохраняется для тем, которые совпадают по тексту."));
      modal("Загрузка КТП", body, btns);
    }
    async function fromFile() {
      var fs = await pickFile(".docx,.xlsx,.xls,.csv,.txt"); if (!fs.length) return;
      var r = await POST("/api/ktp/parse", { filename: fs[0].name, data: await fileToB64(fs[0]) });
      applyParsed(r.items, r.notes);
    }
    function pasteDialog() {
      var ta = h("textarea", { rows: 14, style: { width: "100%" }, placeholder: "Вставьте сюда таблицу из Word или Excel (Ctrl+V) или список тем, по одной в строке:\n1. Тема первого урока\n2. Тема второго урока (2 ч)" });
      modal("Вставить темы уроков", h("div", null, ta), [{ text: "Распознать", cls: "pri", fn: async function () {
        if (!ta.value.trim()) return false;
        var r = await POST("/api/ktp/parse", { text: ta.value });
        setTimeout(function () { applyParsed(r.items, r.notes); }, 0);
      } }]);
      setTimeout(function () { ta.focus(); }, 50);
    }
    async function copyDialog() {
      var src = await GET("/api/assignments/" + params.aid + "/ktp/sources");
      if (!src.length) { toast("Нет КТП по этому предмету в других классах", true); return; }
      var s = sel(src.map(function (x) { return [x.id, x.title]; }), src[0].id, { style: { width: "100%" } });
      modal("Скопировать КТП", h("div", null, h("p", null, "Источник:"), s, h("div", { class: "hint" }, "Будут скопированы темы, часы, разделы, домашние задания и плановые даты. Даты можно затем поправить или расставить заново («Расставить даты…»).")),
        [{ text: "Скопировать", cls: "pri", fn: async function () {
          var r = await GET("/api/assignments/" + s.value + "/ktp");
          setTimeout(function () { applyParsed(r.items.map(function (x) { return { num: x.num, topic: x.topic, hours: x.hours, planned_date: x.planned_date, homework: x.homework || "", section: x.section }; }), ["Источник: " + s.options[s.selectedIndex].text]); }, 0);
        } }]);
    }

    /* расписание: плановые даты в КТП или уроки в журнале по дням недели */
    function scheduleDialog(mode) {
      if (dirty) { toast("Сначала сохраните КТП", true); return; }
      var lessons = mode === "lessons";
      var key = "sg_ktp_days_" + params.aid;
      var saved = {};
      try { saved = JSON.parse(lsGet(key, "{}")) || {}; } catch (e) { saved = {}; }
      var names = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб"];
      var dayInp = {};
      var daysRow = h("div", { class: "bar" }, names.map(function (n, i) {
        var e = h("input", { type: "number", min: 0, max: 20, value: String((saved.days || {})[i + 1] || 0), style: { width: "56px" } });
        dayInp[i + 1] = e;
        return h("label", { style: { display: "flex", flexDirection: "column", alignItems: "center", gap: "2px" } }, h("b", null, n), e);
      }));
      var today = new Date().toISOString().slice(0, 10);
      var first = items.filter(function (x) { return x.planned_date; })[0];
      var start = h("input", { type: "date", value: lessons ? ((items.some(function (x) { return x.done && x.done.length; }) ? today : yearStart()) || today) : (saved.start || (first ? first.planned_date : "") || today) });
      var end = h("input", { type: "date", value: saved.end || "" });
      var hol = h("input", { type: "text", value: saved.holidays || "01.01, 02.01, 07.01, 08.03, 01.05, 09.05, 03.07, 07.11, 25.12", style: { width: "100%" } });
      var skip = h("input", { type: "checkbox", checked: saved.skip_holidays !== false });
      var fromSel = lessons ? sel([["next", "со следующей непроведённой темы"], ["first", "с первой темы КТП"]], "next") : null;
      var withHw = h("input", { type: "checkbox", checked: true });
      var useSched = h("input", { type: "checkbox", checked: saved.use_schedule !== false && featOn("schedule") });
      var schedRow = featOn("schedule") ? h("label", { style: { display: "block", margin: "6px 0" } }, useSched, " По расписанию уроков (дни и число уроков берутся из раздела «Расписание», с учётом чётных/нечётных недель)") : null;
      var syncDays = function () { Object.keys(dayInp).forEach(function (k) { dayInp[k].disabled = useSched.checked && !!schedRow; }); };
      useSched.onchange = syncDays;
      var prev = h("div", { style: { maxHeight: "40vh", overflow: "auto", marginTop: "10px" } });
      function vals() {
        var days = {};
        Object.keys(dayInp).forEach(function (k) { days[k] = Number(dayInp[k].value) || 0; });
        var v = { mode: mode, days: days, start: start.value, end: end.value, holidays: hol.value, skip_holidays: skip.checked,
                  from: fromSel ? fromSel.value : "first", with_homework: withHw.checked, use_schedule: !!schedRow && useSched.checked };
        lsSet(key, JSON.stringify({ days: days, start: start.value, end: end.value, holidays: hol.value, skip_holidays: skip.checked, use_schedule: useSched.checked }));
        return v;
      }
      var preview = safe(async function () {
        var r = await POST("/api/assignments/" + params.aid + "/ktp/schedule", Object.assign(vals(), { dry_run: true }));
        clear(prev);
        if (r.hint) prev.appendChild(h("div", { class: "warnbox" }, r.hint));
        prev.appendChild(h("p", null, (lessons ? "Будет создано уроков: " : "Получат даты уроков: ") + r.slots.length +
          (r.left ? ". Не хватило дат для " + r.left + " ч КТП — увеличьте период или число уроков в неделю." : ".") +
          (r.skipped_locked ? " Пропущено дней в закрытом периоде: " + r.skipped_locked + "." : "")));
        prev.appendChild(h("table", { class: "t" }, h("thead", null, h("tr", null, ["Дата", "Урок", "Тема", lessons ? "Д/з" : ""].map(function (x) { return h("th", null, x); }))),
          h("tbody", null, r.slots.slice(0, 300).map(function (sl) {
            return h("tr", null, h("td", null, fmtDate(sl.date) + " " + ["", "пн", "вт", "ср", "чт", "пт", "сб", "вс"][new Date(sl.date + "T12:00").getDay() || 7]),
              h("td", { class: "n" }, sl.num), h("td", null, sl.item_num + ". " + sl.topic), h("td", { class: "muted" }, lessons ? sl.homework : ""));
          }))));
        return r;
      });
      var body = h("div", null,
        h("p", { class: "hint" }, lessons ? "В журнале будут созданы уроки с темами и домашними заданиями из КТП. Дни, в которые урок уже есть в журнале, учитываются — дубли не создаются." :
          "Каждой теме КТП будет поставлена плановая дата по расписанию. Темы на несколько часов займут несколько уроков подряд."),
        schedRow, h("b", null, "Сколько уроков в каждый день недели"), daysRow,
        h("div", { class: "form" }, field("С даты", start), field("По дату (пусто — до конца учебного года)", end), fromSel ? field("Начать", fromSel) : null),
        h("label", { style: { display: "block", margin: "8px 0" } }, skip, " Пропускать каникулы (дни вне четвертей / полугодий из настроек года)"),
        field("Праздничные и нерабочие дни (через запятую)", hol, "wide"),
        lessons ? h("label", { style: { display: "block", margin: "8px 0" } }, withHw, " Переносить домашнее задание из КТП") : null,
        h("div", { class: "bar" }, h("button", { onclick: preview }, "Показать предпросмотр")), prev);
      syncDays();
      modal(lessons ? "Создать уроки в журнале по КТП" : "Расставить даты в КТП", body, [{ text: lessons ? "Создать уроки" : "Расставить даты", cls: "pri", fn: async function () {
        var v = vals();
        var r = await POST("/api/assignments/" + params.aid + "/ktp/schedule", Object.assign({}, v, { dry_run: true }));
        if (!r.slots.length) { toast(r.hint || "Нет подходящих дат", true); return false; }
        if (lessons && !confirmBox("Создать в журнале " + r.slots.length + " уроков с " + fmtDate(r.slots[0].date) + " по " + fmtDate(r.slots[r.slots.length - 1].date) + "?")) return false;
        var res = await POST("/api/assignments/" + params.aid + "/ktp/schedule", v);
        toast(lessons ? "Создано уроков: " + res.created : "Даты расставлены: " + res.created + " уроков");
        load();
      } }]);
    }
    load();
  };

  // ===================================================================== табели успеваемости
  function lsGet(k, d) { try { var v = localStorage.getItem(k); return v === null ? d : v; } catch (e) { return d; } }
  function lsSet(k, v) { try { localStorage.setItem(k, v); } catch (e) { /* хранилище недоступно */ } }

  ROUTES.cards = async function (params) {
    await loadPeriods();
    head("Табели успеваемости для родителей", "По два табеля на листе A4 (альбомная ориентация) — после печати разрежьте лист пополам");
    var classes = await GET("/api/classes", { year_id: yid() });
    if (!classes.length) { $main.appendChild(h("div", { class: "card muted" }, "Нет доступных классов.")); return; }
    var own = classes.filter(function (c) { return S.me.user.own_classes.indexOf(c.id) >= 0; });
    var cs = sel(classes.map(function (c) { return [c.id, c.name + " класс"]; }), params.cid || (own[0] || classes[0]).id);
    var ctrl = h("div", { class: "card noprint" });
    var area = h("div", { class: "rcards-wrap" });
    $main.appendChild(h("div", { class: "bar noprint" }, cs, h("span", { class: "sp" }),
      h("button", { class: "pri", onclick: function () { printDoc(); } }, SG.ico("print", "mr"), "Печать")));
    $main.appendChild(ctrl); $main.appendChild(area);
    var data = null, chosenKinds = null, chosenStudents = null;
    var msg = h("textarea", { rows: 2, style: { width: "100%" }, placeholder: "Например: Родительское собрание состоится 20 ноября в 18:00 в кабинете 12." });
    msg.value = lsGet("sg_card_msg", "");
    var showAbs = h("input", { type: "checkbox" }), showAvg = h("input", { type: "checkbox" }), showSign = h("input", { type: "checkbox" });
    showAvg.checked = lsGet("sg_card_avg", "1") === "1"; showSign.checked = lsGet("sg_card_sign", "1") === "1";

    function defaultKinds(all) {
      var cur = curKind(), order = all.map(function (k) { return k.kind; });
      var upto = order.indexOf(cur);
      return all.filter(function (k, i) { return /^(q|h)/.test(k.kind) ? i <= upto : k.kind === "year"; }).map(function (k) { return k.kind; });
    }

    var load = safe(async function () {
      params.cid = cs.value; setParams(params);
      var first = await GET("/api/classes/" + cs.value + "/report_cards");
      chosenKinds = chosenKinds || defaultKinds(first.all_kinds);
      if (!chosenStudents || chosenStudents.cid !== cs.value) chosenStudents = { cid: cs.value, ids: first.students.map(function (s) { return s.id; }) };
      if (showAbs.dataset.init !== "1") { showAbs.checked = first.has_journal; showAbs.dataset.init = "1"; }
      data = first;
      renderCtrl(); renderCards();
    });

    function renderCtrl() {
      clear(ctrl);
      var kb = data.all_kinds.map(function (k) {
        var cb = h("input", { type: "checkbox" }); cb.checked = chosenKinds.indexOf(k.kind) >= 0;
        cb.onchange = function () {
          chosenKinds = data.all_kinds.filter(function (x) { return x.kind === k.kind ? cb.checked : chosenKinds.indexOf(x.kind) >= 0; }).map(function (x) { return x.kind; });
          renderCards();
        };
        return h("label", { class: "chk" }, cb, " " + k.name);
      });
      var sb = data.students.map(function (st) {
        var cb = h("input", { type: "checkbox" }); cb.checked = chosenStudents.ids.indexOf(st.id) >= 0;
        cb.onchange = function () {
          chosenStudents.ids = data.students.filter(function (x) { return x.id === st.id ? cb.checked : chosenStudents.ids.indexOf(x.id) >= 0; }).map(function (x) { return x.id; });
          renderCards();
        };
        return h("label", { class: "chk" }, cb, " " + st.name.split(" ").slice(0, 2).join(" "));
      });
      [showAbs, showAvg, showSign].forEach(function (c) { c.onchange = function () { lsSet("sg_card_avg", showAvg.checked ? "1" : "0"); lsSet("sg_card_sign", showSign.checked ? "1" : "0"); renderCards(); }; });
      msg.oninput = function () { lsSet("sg_card_msg", msg.value); renderCards(); };
      ctrl.appendChild(h("div", null, h("b", null, "Периоды: "), h("span", { class: "chkrow", style: { display: "inline-flex" } }, kb)));
      ctrl.appendChild(h("div", { class: "chkrow" }, h("label", { class: "chk" }, showAvg, " Средний балл"),
        h("label", { class: "chk" }, showAbs, " Пропущено уроков (по журналу)"), h("label", { class: "chk" }, showSign, " Строка для подписи родителей")));
      ctrl.appendChild(h("details", null, h("summary", null, "Учащиеся (" + chosenStudents.ids.length + " из " + data.students.length + ")"),
        h("div", { class: "bar", style: { margin: "6px 0" } },
          h("button", { onclick: function () { chosenStudents.ids = data.students.map(function (x) { return x.id; }); renderCtrl(); renderCards(); } }, "Выбрать всех"),
          h("button", { onclick: function () { chosenStudents.ids = []; renderCtrl(); renderCards(); } }, "Снять выбор")),
        h("div", { class: "chkrow" }, sb)));
      ctrl.appendChild(h("div", { style: { marginTop: "6px" } }, h("b", null, "Сообщение для родителей (печатается во всех табелях):"), msg));
    }

    function card(st) {
      var ks = data.kinds.length ? data.kinds : [];
      ks = data.all_kinds.filter(function (k) { return chosenKinds.indexOf(k.kind) >= 0; });
      var head = h("tr", null, h("th", { class: "subj" }, "Учебный предмет"), ks.map(function (k) { return h("th", null, k.name.replace(" четверть", " четв.").replace(" полугодие", " полуг.")); }));
      var body = st.rows.map(function (r) {
        return h("tr", null, h("td", { class: "subj" }, r.subject), ks.map(function (k) { var v = r.marks[k.kind] || ""; return h("td", { class: "m " + lvClass(v) }, v); }));
      });
      if (showAvg.checked) body.push(h("tr", { class: "sum" }, h("td", { class: "subj" }, "Средний балл"), ks.map(function (k) { return h("td", { class: "m" }, st.avg[k.kind] || ""); })));
      body.push(h("tr", { class: "sum" }, h("td", { class: "subj" }, "Поведение"), ks.map(function (k) { return h("td", { class: "m" }, st.behavior[k.kind] || ""); })));
      if (showAbs.checked) body.push(h("tr", { class: "sum" }, h("td", { class: "subj" }, "Пропущено уроков"), ks.map(function (k) { var v = st.absent[k.kind]; return h("td", { class: "m" }, v === "" || v === undefined ? "" : String(v)); })));
      if (showSign.checked) body.push(h("tr", { class: "sign" }, h("td", { class: "subj" }, "Подпись родителей"), ks.map(function () { return h("td", null, ""); })));
      return h("div", { class: "rcard" },
        h("div", { class: "rc-school" }, data.school),
        h("div", { class: "rc-title" }, "ТАБЕЛЬ УСПЕВАЕМОСТИ"),
        h("div", { class: "rc-who" }, h("b", null, st.name)),
        h("div", { class: "rc-sub" }, (st.gender === "ж" ? "учащаяся " : st.gender === "м" ? "учащийся " : "учащийся(-аяся) ") + data.class + " класса, " + data.year + " учебный год"),
        h("table", { class: "rc-t" }, h("thead", null, head), h("tbody", null, body)),
        msg.value.trim() ? h("div", { class: "rc-msg" }, msg.value.trim()) : null,
        h("div", { class: "rc-foot" }, "Классный руководитель ________________ " + (data.teacher ? data.teacher.split(" ").length > 2 ? data.teacher.split(" ")[0] + " " + data.teacher.split(" ")[1][0] + "." + data.teacher.split(" ")[2][0] + "." : data.teacher : "")));
    }

    function renderCards() {
      clear(area);
      var list = data.students.filter(function (s) { return chosenStudents.ids.indexOf(s.id) >= 0; });
      if (!list.length) { area.appendChild(h("div", { class: "card muted noprint" }, "Не выбрано ни одного учащегося.")); return; }
      if (!chosenKinds.length) { area.appendChild(h("div", { class: "card muted noprint" }, "Выберите хотя бы один период.")); return; }
      for (var i = 0; i < list.length; i += 2) {
        area.appendChild(h("div", { class: "rpage" }, card(list[i]), list[i + 1] ? card(list[i + 1]) : h("div", { class: "rcard empty" })));
      }
    }
    cs.onchange = function () { chosenStudents = null; load(); };
    load();
  };

  // ===================================================================== контроль накопляемости
  ROUTES.control = async function (params) {
    await loadPeriods();
    head("Контроль накопляемости отметок", S.me.user.can_manage || S.me.user.role === "viewer" ? "Все классы и предметы" : "Ваши предметы и ваш класс");
    var qk = kindsOf().filter(function (k) { return /^(q[1-4]|h[12])$/.test(k[0]); });
    var classes = await GET("/api/classes", { year_id: yid() });
    var ks = sel(qk, params.kind || curKind());
    var cs = sel([["", "Все доступные классы"]].concat(classes.map(function (c) { return [c.id, c.name + " класс"]; })), params.cid || "");
    var area = h("div");
    function args() { return { year_id: yid(), kind: ks.value, class_id: cs.value }; }
    var load = safe(async function () {
      params.kind = ks.value; params.cid = cs.value; setParams(params);
      clear(area).appendChild(h("div", { class: "card muted" }, "Проверка…"));
      var r = await GET("/api/reports/accumulation", args());
      clear(area);
      var pills = h("div", { class: "bar" }, Object.keys(r.counts).map(function (k) {
        var n = r.counts[k];
        return h("span", { class: "pill " + (n ? "warn" : "ok") }, r.issue_names[k] + ": " + n);
      }));
      area.appendChild(h("div", { class: "card noprint" }, pills,
        h("div", { class: "hint" }, "«Мало текущих отметок»: пока период идёт, ожидаемое количество растёт пропорционально прошедшим дням; за 10 дней до окончания и позже требуется полный минимум. ",
          "Проверка отметок за период выполняется после окончания периода.")));
      area.appendChild(reportTable(r));
    });
    ks.onchange = load; cs.onchange = load;
    $main.appendChild(h("div", { class: "bar noprint" }, ks, cs, h("span", { class: "sp" }),
      h("button", { onclick: function () { download("/api/reports/accumulation", Object.assign(args(), { format: "xlsx" })); } }, "Excel"),
      h("button", { onclick: function () { printDoc(); } }, SG.ico("print", "mr"), "Печать")));
    $main.appendChild(area);
    load();
  };

  // ===================================================================== выбор предмета-класса
  async function assignmentPicker(params, onPick) {
    var list = await GET("/api/assignments", { year_id: yid(), mine: (S.me.user.can_manage || S.me.user.role === "viewer") ? "" : 1 });
    var extra = [];
    if (!S.me.user.can_manage && S.me.user.own_classes.length) {
      for (var i = 0; i < S.me.user.own_classes.length; i++) {
        var al = await GET("/api/assignments", { class_id: S.me.user.own_classes[i] });
        al.forEach(function (a) { if (!list.some(function (x) { return x.id === a.id; })) { a.class_name = a.class_name || ""; extra.push(a); } });
      }
    }
    var all = list.concat(extra);
    var opts = [["", "— класс и предмет —"]].concat(all.map(function (a) {
      return [a.id, (a.class_name || "") + " — " + a.subject + (a.group_name ? " (" + a.group_name + ")" : "") + (a.teacher ? " · " + a.teacher : "")];
    }));
    var s = sel(opts, params.aid, { style: { minWidth: "360px" } });
    s.onchange = function () { onPick(s.value); };
    return s;
  }

  // ===================================================================== журнал
  // 2.0: журнал без внутренней прокрутки; «На весь экран» убирает меню и заголовки, шапка таблицы закреплена
  function setFull(on) {
    document.body.classList.toggle("jfull", !!on);
    try { sessionStorage.setItem("sg_jfull", on ? "1" : ""); } catch (e) { }
    Array.prototype.forEach.call(document.querySelectorAll(".jfull-btn"), function (b) { b.replaceWith(fullBtn()); });
  }
  function isFull() { return document.body.classList.contains("jfull"); }
  function fullBtn() {
    var on = isFull();
    return h("button", { class: "jfull-btn", title: on ? "Выйти из полноэкранного режима (Esc)" : "Журнал на весь экран: меню и заголовки скрываются", onclick: function () { setFull(!isFull()); } },
      SG.ico(on ? "compress" : "expand", "mr"), on ? "Обычный вид" : "На весь экран");
  }
  document.addEventListener("keydown", function (e) { if (e.key === "Escape" && isFull() && !document.querySelector(".modal-bg,.u-pop")) setFull(false); });
  window.addEventListener("hashchange", function () { if (isFull() && !/^#\/(journal|clubs)/.test(location.hash)) setFull(false); });

  ROUTES.journal = async function (params) {
    if (!journalOn()) {
      head("Электронный журнал");
      $main.appendChild(h("div", { class: "card" }, "Электронный журнал отключён: программа работает в режиме «только ведомости». Отметки за четверти, год, экзамен и итоговые вводятся в ",
        h("a", { href: "#/sheet" }, "ведомости класса"), " или в разделе ", h("a", { href: "#/finals" }, "«Отметки по предмету»"), ". Включить журнал может администратор: «Администрирование → Настройки»."));
      return;
    }
    await loadPeriods();
    head("Электронный журнал", "Сначала выберите класс, затем предмет");
    var kind = params.period || curKind();
    var bar = h("div", { class: "bar" });
    $main.appendChild(bar);
    var area = h("div");
    $main.appendChild(area);
    var classes = await GET("/api/classes", { year_id: yid() });
    var cs = sel([["", "— класс —"]].concat(classes.map(function (c) { return [c.id, c.name + " класс"]; })), params.cid || "");
    var ps = sel(kindsOf(), kind);
    ps.onchange = function () { params.period = ps.value; setParams(params); if (params.aid) load(); };
    bar.appendChild(cs); bar.appendChild(ps);
    var load = safe(async function () {
      clear(area);
      if (params.aid && !params.cid) {   // ссылка вида #/journal?aid=… (с главной страницы)
        var J0 = await GET("/api/journal/" + params.aid, { period: ps.value });
        params.cid = String(J0.assignment.class_id); cs.value = params.cid; setParams(params);
      }
      if (!params.cid) { area.appendChild(h("div", { class: "card muted" }, "Выберите класс.")); return; }
      var asg = await GET("/api/assignments", { class_id: params.cid });
      var clubsN = 0;
      if (featOn("clubs")) asg = asg.filter(function (a) { var c = a.category && a.category !== "subject"; if (c) clubsN++; return !c || String(a.id) === String(params.aid); });
      // предметы класса плиткой
      var grid = h("div", { class: "subjgrid" }, asg.map(function (a) {
        var tag = a.category && a.category !== "subject" ? (a.category === "fz" ? " · ФЗ" : " · ОпИ") : "";
        return h("a", { href: "javascript:void 0", class: "subjcard" + (String(a.id) === String(params.aid) ? " on" : ""),
          onclick: function () { params.aid = a.id; setParams(params); load(); } },
          h("b", null, a.subject + (a.group_name ? " (" + a.group_name + ")" : "")),
          h("small", null, (a.teacher || "—") + tag));
      }));
      area.appendChild(h("div", { class: "card" }, h("h3", { style: { marginTop: 0 } }, "Предметы класса"), asg.length ? grid : h("div", { class: "muted" }, "Классу не назначены предметы."),
        clubsN ? h("div", { class: "hint" }, "Факультативы и объединения по интересам (" + clubsN + ") ведутся в отдельном ", h("a", { href: "#/clubs" }, "журнале ФЗ и ОпИ"), ".") : null));
      if (params.aid && asg.some(function (a) { return String(a.id) === String(params.aid); })) {
        var jarea = h("div"); area.appendChild(jarea);
        var J = await GET("/api/journal/" + params.aid, { period: ps.value });
        if (J.periods && J.periods.length) {   // у предмета может быть свой вид аттестации (полугодия вместо четвертей)
          clear(ps); J.periods.forEach(function (p) { ps.appendChild(h("option", { value: p.kind }, p.name)); });
          ps.value = J.period ? J.period.kind : J.periods[0].kind; params.period = ps.value;
        }
        renderJournal(jarea, J, load);
      }
    });
    cs.onchange = function () { params.cid = cs.value; params.aid = ""; setParams(params); load(); };
    load();
  };

  function renderJournal(area, J, reload) {
    var a = J.assignment, edit = J.can_edit && !J.locked;
    var subD = J.sub_dates || [];
    var canLesson = function (l) { return !J.locked && (J.can_edit || subD.indexOf(l.date) >= 0); };
    var subOnly = !J.can_edit && subD.length > 0 && !J.locked;
    var monthMode = !!J.month;
    var info = h("div", { class: "bar" },
      h("b", null, (J.multi_class ? a.class_name : a.class_name + " класс") + " · " + a.subject + (a.group_name ? " (" + a.group_name + ")" : "")),
      h("span", { class: "muted" }, "учитель: " + (a.teacher || "—") + " · " + a.hours + " ч/нед · " + ({ points: scaleName(), pass: "зачётная система", none: "без отметок" }[a.eval_type] || "")),
      J.period ? h("span", { class: "pill" }, J.period.name + ": " + fmtDate(J.period.start_date) + " – " + fmtDate(J.period.end_date)) : null,
      J.locked ? h("span", { class: "pill bad" }, "период закрыт") : null,
      subOnly ? h("span", { class: "pill warn" }, "замена: " + subD.map(fmtDate).join(", ")) : null,
      h("span", { class: "sp" }),
      edit || subOnly ? h("button", { class: "pri", onclick: function () { lessonDialog(a.id, null, reload, subOnly ? subD : null); } }, "+ Урок") : null,
      !monthMode && J.period && a.eval_type === "points" && (edit || J.can_edit) ? h("button", { title: "Выписка оценок из санатория, больницы и т. п. (по периоду, без привязки к дате урока)", onclick: function () { extractDialog(J, null, reload); } }, SG.ico("file-medical", "mr"), "Выписка оценок") : null,
      J.can_order ? h("button", { title: "Изменить порядок учащихся в этом журнале", onclick: function () { orderDialog(J, reload); } }, SG.ico("up-down", "mr"), "Порядок учащихся") : null,
      a.eval_type === "points" && J.can_dual ? dualToggle(a, reload) : (a.dual ? h("span", { class: "pill", title: "По предмету можно ставить двойные отметки (9/8): в расчётах это две отметки" }, "двойные отметки 9/8") : null),
      J.pcs && PCS && !monthMode && (J.can_edit || subOnly) ? h("button", { title: "Рассадка учащихся по компьютерам: постоянная или на отдельный урок", onclick: function () { PCS.seatDialog(J, reload, null, canLesson); } }, SG.ico("display", "mr"), "Рассадка ПК") : null,
      h("button", { title: "Печать страниц журнала по форме", onclick: function () { printJournal(J); } }, "Печать"),
      fullBtn(),
      edit && a.eval_type === "points" ? h("button", { title: "Записать отметки из файла программы SchoolTest", onclick: safe(function () { return schoolTestMarks(a, reload); }) }, "Отметки SchoolTest") : null,
      monthMode || !featOn("finals") ? null : h("button", { onclick: function () { location.hash = "#/finals?aid=" + a.id; } }, "Отметки за периоды"));
    area.appendChild(info);
    var tabBox = h("div", { class: "tabs" }), body = h("div");
    var curTab = jtab[a.id] || "students";
    function drawTabs() {
      clear(tabBox);
      [["students", "Обучающиеся", "user-group"], ["plan", "Поурочно-тематический план", "list-check"]].forEach(function (t) {
        tabBox.appendChild(h("a", { href: "javascript:void 0", class: curTab === t[0] ? "on" : "", onclick: function () { curTab = t[0]; jtab[a.id] = t[0]; drawTabs(); drawBody(); } }, SG.ico(t[2], "mr"), t[1]));
      });
    }
    function drawBody() {
      clear(body);
      if (curTab === "plan") renderPlan(body, J, reload, { edit: edit, subOnly: subOnly, subD: subD, canLesson: canLesson });
      else { renderStudentsView(body); renderExtracts(body); }
    }
    var narrow = function () { return window.matchMedia && matchMedia("(max-width:820px)").matches; };
    function jmodePref() { try { return localStorage.getItem("sg-jmode") || "table"; } catch (e) { return "table"; } }
    var cardSid = null;
    function renderStudentsView(box) {
      var mode = narrow() ? jmodePref() : "table";
      var sw = h("div", { class: "jmode noprint" });
      [["table", "Таблица", "table-list"], ["card", "Ученик", "user"]].forEach(function (m) {
        sw.appendChild(h("button", { type: "button", class: mode === m[0] ? "on" : "", onclick: function () { try { localStorage.setItem("sg-jmode", m[0]); } catch (e) { } drawBody(); } }, SG.ico(m[2], "mr"), m[1]));
      });
      box.appendChild(sw);
      var inner = h("div"); box.appendChild(inner);
      if (mode === "card") renderCard(inner); else renderStudents(inner);
    }
    // карточка ученика: удобный ввод отметок пальцем на узком экране
    function renderCard(box) {
      var studs = J.students;
      if (!studs.length) { box.appendChild(h("div", { class: "card muted" }, "В классе (группе) нет учащихся.")); return; }
      if (!cardSid || !studs.some(function (s) { return s.id === cardSid; })) cardSid = studs[0].id;
      var idx = function () { return studs.map(function (s) { return s.id; }).indexOf(cardSid); };
      var pick = sel(studs.map(function (s, i) { return [s.id, (i + 1) + ". " + s.name]; }), cardSid);
      var go = function (d) { var i = idx() + d; if (i < 0 || i >= studs.length) return; cardSid = studs[i].id; drawBody(); };
      pick.onchange = function () { cardSid = Number(pick.value); drawBody(); };
      var s = studs[idx()];
      var lessons = J.lessons.slice().reverse();
      var sum = h("div", { class: "sumline" });
      var calc = function () {
        var vals = J.lessons.map(function (l) { return J.marks[l.id + "_" + s.id]; }).filter(Boolean).concat((J.extracts || {})[s.id] || []);
        var pts = ptsOf(vals);
        var avg = pts.length ? (pts.reduce(function (x, y) { return x + y; }, 0) / pts.length) : null;
        clear(sum);
        sum.appendChild(h("span", null, "Отметок: " + pts.length));
        sum.appendChild(h("span", null, "Средний балл: " + (avg === null ? "—" : avg.toFixed(2).replace(".", ","))));
        sum.appendChild(h("span", null, "Пропусков: " + (vals.filter(function (v) { return /^н/.test(v); }).length || 0)));
      };
      var rows = lessons.map(function (l) {
        var key = l.id + "_" + s.id, v = J.marks[key] || "";
        var inp = h("input", { value: v, class: lvClass(v), disabled: !canLesson(l) || !!s.left, maxlength: 6, inputmode: "text", "aria-label": "Отметка " + fmtDate(l.date) });
        inp.addEventListener("focus", function () { inp.select(); });
        inp.addEventListener("change", safe(async function () {
          inp.classList.add("saving");
          try {
            var r = await POST("/api/marks", { items: [{ lesson_id: l.id, student_id: s.id, value: inp.value }] });
            var nv = r.saved[0].value; inp.value = nv; if (nv) J.marks[key] = nv; else delete J.marks[key];
            inp.className = lvClass(nv); calc();
          } catch (e) { inp.value = J.marks[key] || ""; inp.className = lvClass(inp.value); throw e; }
        }));
        return h("div", { class: "row" }, h("div", { class: "dt" }, h("b", null, fmtDate(l.date) + (l.num > 1 ? " (" + l.num + ")" : "")), h("small", null, (l.topic || "—") + (l.work_type ? " · " + l.work_type : ""))), inp);
      });
      calc();
      box.appendChild(h("div", { class: "card scard" },
        h("div", { class: "who" }, h("button", { type: "button", "aria-label": "Предыдущий", disabled: idx() === 0, onclick: function () { go(-1); } }, SG.ico("angle-left")), pick,
          h("button", { type: "button", "aria-label": "Следующий", disabled: idx() === studs.length - 1, onclick: function () { go(1); } }, SG.ico("angle-right"))),
        s.left ? h("div", { class: "muted" }, "Учащийся выбыл — ввод отметок недоступен.") : null, sum,
        rows.length ? rows : h("div", { class: "muted" }, "В этом периоде ещё нет уроков.")));
    }
    function renderExtracts(box) {
      var list = J.extract_list || [];
      if (!list.length) return;
      var nm = {}; J.students.forEach(function (s) { nm[s.id] = s.name; });
      box.appendChild(h("div", { class: "card" }, h("h3", { style: { marginTop: 0 } }, SG.ico("file-medical", "mr"), "Выписки оценок за период (учитываются при выставлении отметки за период)"),
        h("div", { class: "tw" }, h("table", { class: "t" }, h("thead", null, h("tr", null, ["Учащийся", "Учреждение", "Период выписки", "Отметки по предмету", ""].map(function (x) { return h("th", null, x); }))),
          h("tbody", null, list.map(function (e) {
            return h("tr", null, h("td", null, nm[e.student_id] || ""), h("td", null, e.institution), h("td", null, fmtDate(e.date_from) + " – " + fmtDate(e.date_to)),
              h("td", null, e.values.join("  ")),
              h("td", { class: "act" }, J.can_edit ? h("button", { class: "sm", title: "Изменить выписку", "aria-label": "Изменить", onclick: function () { extractDialog(J, e, reload); } }, SG.ico("pen")) : null));
          }))))));
    }
    area.appendChild(tabBox); area.appendChild(body);
    drawTabs(); drawBody();
    function renderStudents(area) {
    if (!J.students.length) { area.appendChild(h("div", { class: "card muted" }, "В классе (группе) нет учащихся.")); return; }
    var lessons = J.lessons;
    var showPc = !!(J.pcs && J.pcs.show);
    var pcOf = function (sid) {
      var p = (J.pcs.seats || {})[sid] || "", ov = [];
      lessons.forEach(function (l) { var x = (J.pcs.lesson || {})[l.id + "_" + sid]; if (x && x !== p) ov.push(fmtDate(l.date) + " — " + x); });
      return { pc: p, ov: ov };
    };
    var tr = h("tr", null, h("th", { class: "num" }, "№"), h("th", { class: "nm" }, "Учащийся"),
      showPc ? h("th", { class: "n pc-col", title: "Номер ПК (постоянная рассадка). Щёлкните, чтобы изменить рассадку" }, "ПК") : null,
      lessons.map(function (l) {
        var d = l.date.split("-");
        return h("th", { class: "ld" + (l.work_type ? " kr" : "") + (l.sub_teacher ? " subl" : ""), title: (l.topic || "") + (l.work_type ? " [" + l.work_type + "]" : "") + (l.homework ? "\nД/з: " + l.homework : "") + (l.sub_teacher ? "\nЗамена: " + l.sub_teacher : ""),
          onclick: function () { if (canLesson(l)) lessonDialog(a.id, l, reload, subOnly ? subD : null); } }, d[2] + "." + d[1], h("small", null, l.sub_teacher ? "зам." : l.work_type ? l.work_type.slice(0, 4) : (l.num > 1 ? "#" + l.num : "")));
      }),
      monthMode ? null : h("th", { class: "n", title: "Количество отметок в баллах" }, "Кол."), monthMode ? null : h("th", { class: "n" }, "Ср."), h("th", { class: "n", title: "Пропуски" }, "Пр."),
      monthMode ? null : h("th", { class: "n", title: "Прогноз отметки за период: среднее арифметическое текущих отметок с математическим округлением. Красным — риск (1–2 или мало отметок)" }, "Прогн."),
      monthMode ? null : h("th", { class: "n" }, J.period ? J.period.name.replace(" четверть", " чет.") : "Итог"));
    var rows = [];
    var inputs = [];
    J.students.forEach(function (s, ri) {
      var cells = [];
      var sumCells = { cnt: h("td", { class: "sum" }), avg: h("td", { class: "sum" }), abs: h("td", { class: "sum" }), sug: h("td", { class: "sum" }) };
      var recalc = function () {
        var vals = lessons.map(function (l) { return J.marks[l.id + "_" + s.id]; }).filter(Boolean).concat((J.extracts || {})[s.id] || []);
        var pts = ptsOf(vals);
        sumCells.cnt.textContent = pts.length || "";
        var avg = pts.length ? pts.reduce(function (x, y) { return x + y; }, 0) / pts.length : null;
        sumCells.avg.textContent = avg === null ? "" : avg.toFixed(2).replace(".", ",");
        sumCells.abs.textContent = vals.filter(function (v) { return /^н/.test(v); }).length || "";
        var need = (a.hours <= 1 ? S.me.rules.min_marks_quarter_1h : S.me.rules.min_marks_quarter);
        var sug = avg === null ? "" : (pts.length < need ? "н/а?" : String(Math.floor(avg + 0.5 + 1e-9)));
        sumCells.sug.textContent = sug; sumCells.sug.className = "sum " + lvClass(sug) + ((sug === "н/а?" || (Number(sug) && Number(sug) <= 2)) ? " risk" : "");
        sumCells.sug.title = pts.length < need && avg !== null ? "Риск: отметок меньше минимума (" + need + ")" : (Number(sug) && Number(sug) <= 2 ? "Риск: низкий уровень" : "");
      };
      lessons.forEach(function (l, ci) {
        var key = l.id + "_" + s.id;
        var v = J.marks[key] || "";
        var inp = h("input", { value: v, class: lvClass(v), disabled: !canLesson(l) || !!s.left, maxlength: 6, "data-r": ri, "data-c": ci,
          title: /^н./.test(v) ? "Отсутствовал " + ((J.reasons || {})[v.charAt(1)] || "") : null });
        inp.addEventListener("focus", function () { inp.select(); });
        inp.addEventListener("change", safe(async function () {
          inp.classList.add("saving");
          try {
            var r = await POST("/api/marks", { items: [{ lesson_id: l.id, student_id: s.id, value: inp.value }] });
            var nv = r.saved[0].value; inp.value = nv; J.marks[key] = nv || undefined; if (!nv) delete J.marks[key];
            inp.className = lvClass(nv); inp.title = /^н./.test(nv) ? "Отсутствовал " + ((J.reasons || {})[nv.charAt(1)] || "") : ""; recalc();
          } catch (e) { inp.value = J.marks[key] || ""; inp.className = lvClass(inp.value); throw e; }
        }));
        inp.addEventListener("keydown", function (e) { navKey(e, inputs, ri, ci); });
        inputs[ri] = inputs[ri] || [];
        inputs[ri][ci] = inp;
        var td = h("td", { class: "c" }, inp);
        runHooks("cell", inp, td, { J: J, l: l, s: s, key: key, canEdit: canLesson(l) && !s.left, reload: reload });
        cells.push(td);
      });
      var fin = (J.finals[s.id + "_" + (J.period ? J.period.kind : "")] || {}).value || "";
      var finInp = h("input", { value: fin, class: lvClass(fin), disabled: !edit || !J.period || !!s.left, title: "Отметка за период — сохраняется в «Итоговые отметки»" });
      finInp.addEventListener("change", safe(async function () {
        var fr = await POST("/api/finals", { items: [{ assignment_id: a.id, student_id: s.id, kind: J.period.kind, value: finInp.value }] });
        if (fr.saved && fr.saved[0]) finInp.value = fr.saved[0].value || "";
        toast("Отметка за период сохранена"); finInp.className = lvClass(finInp.value);
      }));
      recalc();
      var pcCell = null;
      if (showPc) {
        var pi = pcOf(s.id);
        pcCell = h("td", { class: "c pc-col" + (pi.ov.length ? " pc-ov" : ""), title: (pi.pc ? "ПК: " + pi.pc : "ПК не назначен") + (pi.ov.length ? "\nНа отдельных уроках:\n" + pi.ov.join("\n") : ""),
          onclick: function () { if (PCS && (J.can_edit || subOnly)) PCS.seatDialog(J, reload, null, canLesson); } }, pi.pc + (pi.ov.length ? "*" : ""));
      }
      var nmTd;
      rows.push(h("tr", { class: s.left ? "left" : "" }, h("td", { class: "num" }, ri + 1), nmTd = h("td", { class: "nm", title: s.name + (s.pe_group ? " · физкультура: " + s.pe_group : "") + (s.left ? " · выбыл" + (s.date_out ? " " + fmtShort(s.date_out) : "") : "") }, s.name, J.multi_class && s.class ? h("small", { class: "muted", style: { marginLeft: "6px" } }, s.class) : null, s.left ? h("small", { class: "muted", style: { marginLeft: "6px" } }, "(выбыл)") : null), pcCell, cells,
        monthMode ? null : sumCells.cnt, monthMode ? null : sumCells.avg, sumCells.abs, monthMode ? null : sumCells.sug, monthMode ? null : h("td", { class: "fin c" }, finInp)));
      runHooks("name", nmTd, { J: J, s: s });
    });
    area.appendChild(h("div", { class: "tw jr-wrap" }, h("table", { class: "jr" }, h("thead", null, tr), h("tbody", null, rows))));
    area.appendChild(h("div", { class: "hint" }, "Ввод: 1–" + scaleMax() + (a.dual ? ", двойная отметка 9/8 (можно 9.8 или 9,8)" : "") + ", н (отсутствовал), зач, незач, осв. Причина пропуска: нб — по болезни, ну — по уважительной, нн — без уважительной (классный руководитель может указать причину за весь день). Перемещение — стрелки, Enter — вниз. Щелчок по дате — тема урока, д/з, вид работы. ",
      "«Расч.» — предварительная отметка за период (среднее арифметическое, математическое округление; минимум отметок — " + S.me.rules.min_marks_quarter + ", при 1 ч/нед — " + S.me.rules.min_marks_quarter_1h + ")."));
    if (!lessons.length) area.appendChild(h("div", { class: "card muted", style: { marginTop: "10px" } }, monthMode ? "В этом месяце ещё нет занятий. Нажмите «+ Урок»." : "В этом периоде ещё нет уроков. Нажмите «+ Урок»."));
    }
  }
  var jtab = {};
  function orderDialog(J, reload) {
    var list = J.students.slice(), aid = J.assignment.id;
    var box = h("div", { class: "ord" });
    function draw() {
      clear(box);
      list.forEach(function (st, i) {
        var up = h("button", { class: "sm", "aria-label": "Выше", disabled: i === 0, onclick: function () { var t = list[i]; list[i] = list[i - 1]; list[i - 1] = t; draw(); } }, SG.ico("arrow-up"));
        var dn = h("button", { class: "sm", "aria-label": "Ниже", disabled: i === list.length - 1, onclick: function () { var t = list[i]; list[i] = list[i + 1]; list[i + 1] = t; draw(); } }, SG.ico("arrow-down"));
        var top = h("button", { class: "sm", title: "В конец списка", "aria-label": "В конец", disabled: i === list.length - 1, onclick: function () { list.push(list.splice(i, 1)[0]); draw(); } }, SG.ico("angles-down"));
        box.appendChild(h("div", { class: "ordrow" + (st.left ? " left" : "") }, h("span", { class: "num" }, i + 1), h("span", { class: "nm" }, st.name, J.multi_class && st.class ? h("small", { class: "muted" }, "  " + st.class) : null), up, dn, top));
      });
    }
    draw();
    modal("Порядок учащихся в журнале", h("div", null, h("div", { class: "hint", style: { marginBottom: "8px" } }, "Порядок задаётся отдельно для каждого журнала (предмета/группы). Учащиеся, прибывшие в середине года, обычно ставятся в конец списка."), box), [
      { text: "Сохранить порядок", cls: "pri", fn: async function () { await PUT("/api/assignments/" + aid + "/order", { student_ids: list.map(function (x) { return x.id; }) }); toast("Порядок сохранён"); reload(); } },
      { text: "По алфавиту (ФИО)", fn: async function () { if (!confirmBox("Сбросить ручной порядок и расставить учащихся по алфавиту?")) return false; await DEL("/api/assignments/" + aid + "/order"); toast("Список отсортирован по ФИО"); reload(); } }]);
  }
  // выписка оценок из санатория/больницы: учреждение, период и отметки по предметам (несколько отметок через пробел)
  var extractDialog = safe(async function (J, e, reload) {
    var a = J.assignment;
    var asg = (await GET("/api/assignments", { class_id: a.class_id })).filter(function (x) { return x.eval_type === "points" && (!x.category || x.category === "subject"); });
    var cur = null;
    if (e) cur = (await GET("/api/students/" + e.student_id + "/extracts")).items.filter(function (x) { return x.id === e.id; })[0];
    var have = {}; if (cur) cur.subjects.forEach(function (s) { have[s.assignment_id] = s.values.join(" "); });
    var stud = sel(J.students.filter(function (s) { return !s.left; }).map(function (s) { return [s.id, s.name]; }), e ? e.student_id : "");
    if (e) stud.disabled = true;
    var inst = h("input", { value: e ? e.institution : "", placeholder: "Санаторий, больница, лагерь…" });
    var p = J.period || {};
    var df = h("input", { type: "date", value: e ? e.date_from : (p.start_date || "") }), dt = h("input", { type: "date", value: e ? e.date_to : (p.start_date || "") });
    var note = h("input", { value: cur ? cur.note : "", placeholder: "Номер справки, примечание (необязательно)" });
    var inputs = asg.map(function (x) {
      return h("input", { value: have[x.id] !== undefined ? have[x.id] : "", placeholder: "напр. 6 6 5", "data-aid": x.id, style: { width: "130px" } });
    });
    var rows = asg.map(function (x, i) { return h("tr", null, h("td", null, x.subject + (x.group_name ? " (" + x.group_name + ")" : "")), h("td", null, inputs[i])); });
    var collect = function () {
      return { student_id: Number(stud.value), institution: inst.value, date_from: df.value, date_to: dt.value, note: note.value,
        marks: inputs.map(function (i) { return { assignment_id: Number(i.getAttribute("data-aid")), values: i.value }; }).filter(function (m) { return m.values.trim(); }) };
    };
    var btns = [{ text: "Сохранить", cls: "pri", fn: async function () {
      var d = collect();
      if (e) await PUT("/api/extracts/" + e.id, d); else await POST("/api/extracts", d);
      toast("Выписка сохранена"); reload();
    } }];
    if (e) btns.push({ text: "Удалить", cls: "danger", fn: async function () {
      if (!confirmBox("Удалить выписку оценок?")) return false;
      await DEL("/api/extracts/" + e.id); toast("Выписка удалена"); reload();
    } });
    modal(e ? "Выписка оценок" : "Добавить выписку оценок", h("div", null,
      h("div", { class: "hint", style: { marginBottom: "8px" } }, "Оценки из санатория, больницы и т. п. вносятся без даты — только с периодом. Они учитываются при выставлении отметки за период, в который попадает дата «по». По одному предмету можно указать несколько отметок через пробел."),
      h("div", { class: "form" }, field("Учащийся", stud), field("Учреждение", inst), field("Период: с", df), field("по", dt), field("Примечание", note)),
      h("h3", null, "Отметки по предметам"), h("div", { class: "tw" }, h("table", { class: "t" }, h("thead", null, h("tr", null, h("th", null, "Предмет"), h("th", null, "Отметки"))), h("tbody", null, rows)))), btns);
  });
  function fmtShort(d) { var p = d.split("-"); return p[2] + "." + p[1] + "." + p[0]; }
  function renderPlan(area, J, reload, o) {
    var a = J.assignment, lessons = J.lessons.slice().sort(function (x, y) { return x.date < y.date ? -1 : x.date > y.date ? 1 : (x.num || 0) - (y.num || 0); });
    var canAdd = o.edit || o.subOnly;
    var rows = lessons.map(function (l, i) {
      var nxt = lessons[i + 1];
      var act = o.canLesson(l) ? h("td", { class: "act" },
        h("button", { class: "sm", title: "Изменить урок", "aria-label": "Изменить", onclick: function () { lessonDialog(a.id, l, reload, o.subOnly ? o.subD : null); } }, SG.ico("pen")),
        o.edit ? h("button", { class: "sm danger", title: "Удалить урок", "aria-label": "Удалить", onclick: safe(async function () {
          if (!confirmBox("Удалить урок " + fmtShort(l.date) + " вместе со всеми отметками?")) return;
          await DEL("/api/lessons/" + l.id); reload();
        }) }, SG.ico("trash-can")) : null) : h("td");
      return h("tr", null, h("td", { class: "n" }, i + 1), h("td", null, fmtShort(l.date)), h("td", { class: "n" }, l.num || ""),
        h("td", null, l.topic || h("span", { class: "muted" }, "—"), l.work_type ? h("span", { class: "pill", style: { marginLeft: "6px" } }, l.work_type) : null, l.sub_teacher ? h("span", { class: "pill warn", style: { marginLeft: "6px" } }, "замена: " + l.sub_teacher) : null),
        h("td", null, l.homework ? [l.homework, nxt ? h("div", { class: "muted", style: { fontSize: "12px" } }, "на дату " + fmtShort(nxt.date)) : null] : h("span", { class: "muted" }, "—")), act);
    });
    if (canAdd) area.appendChild(h("button", { class: "pri", style: { width: "100%", margin: "0 0 10px", padding: "10px" }, onclick: function () { lessonDialog(a.id, null, reload, o.subOnly ? o.subD : null); } }, "Добавить урок"));
    if (!lessons.length) { area.appendChild(h("div", { class: "card muted" }, "В этом периоде нет уроков.")); return; }
    area.appendChild(h("div", { class: "tw" }, h("table", { class: "ptp" },
      h("thead", null, h("tr", null, h("th", { class: "n" }, "№"), h("th", null, "Дата"), h("th", { class: "n" }, "№ урока"), h("th", null, "Тема урока"), h("th", null, "Домашнее задание"), h("th", null, "Действия"))),
      h("tbody", null, rows))));
  }
  function navKey(e, inputs, r, c) {
    var dr = 0, dc = 0;
    if (e.key === "ArrowDown" || e.key === "Enter") dr = 1; else if (e.key === "ArrowUp") dr = -1;
    else if (e.key === "ArrowRight" && e.target.selectionStart === e.target.value.length) dc = 1;
    else if (e.key === "ArrowLeft" && e.target.selectionStart === 0) dc = -1; else return;
    var t = inputs[r + dr] && inputs[r + dr][c + dc];
    if (t) { e.preventDefault(); if (e.key === "Enter") e.target.blur(); t.focus(); }
  }
  async function lessonDialog(aid, l, reload, onlyDates) {
    var today0 = new Date().toISOString().slice(0, 10);
    var data = l || { date: onlyDates && onlyDates.length && onlyDates.indexOf(today0) < 0 ? onlyDates[onlyDates.length - 1] : today0 };
    var K = null;
    try { K = await GET("/api/assignments/" + aid + "/ktp"); } catch (e) { K = null; }
    var f = buildForm([onlyDates && onlyDates.length ? { k: "date", label: "Дата (замена)", type: "select", options: onlyDates.map(function (d) { return [d, fmtDate(d)]; }) } : { k: "date", label: "Дата", type: "date" }, { k: "work_type", label: "Вид работы", type: "list", options: ["контрольная работа", "самостоятельная работа", "диктант", "изложение", "сочинение", "тест", "лабораторная работа", "практическая работа", "зачёт", "проверочная работа"] },
      { k: "topic", label: "Тема урока", wide: true }, { k: "homework", label: "Домашнее задание", wide: true }], data);
    var ksel = null;
    if (K && K.items.length) {
      var curId = l ? (l.ktp_id || "") : (K.next_id || "");
      ksel = sel([["", "— тема не из КТП —"]].concat(K.items.map(function (it) {
        var used = (it.done || []).filter(function (d) { return !l || d !== l.date || it.id !== l.ktp_id; });
        return [it.id, it.num + ". " + it.topic + (used.length ? "  (использован: " + used.map(fmtDate).join(", ") + ")" : "")];
      })), curId, { style: { width: "100%" } });
      var topicInp = f.inputs.topic;
      var syncTopic = function () {
        var it = K.items.filter(function (x) { return String(x.id) === ksel.value; })[0];
        if (it && topicInp) topicInp.value = it.topic;
        if (it && it.homework && f.inputs.homework && !f.inputs.homework.value) f.inputs.homework.value = it.homework;
      };
      ksel.onchange = syncTopic;
      if (!l && curId) syncTopic();
      f.insertBefore(field("Тема из календарно-тематического планирования", ksel, "wide"), f.firstChild);
    }
    var btns = [{ text: "Сохранить", cls: "pri", fn: async function () {
      var v = f.values();
      if (ksel) v.ktp_id = ksel.value ? Number(ksel.value) : null;
      if (l) await PUT("/api/lessons/" + l.id, v); else await POST("/api/journal/" + aid + "/lessons", v);
      reload();
    } }];
    if (l) btns.push({ text: "Удалить урок", cls: "danger", fn: async function () {
      if (!confirmBox("Удалить урок " + fmtDate(l.date) + " вместе со всеми отметками?")) return false;
      await DEL("/api/lessons/" + l.id); reload();
    } });
    modal(l ? "Урок " + fmtDate(l.date) : "Новый урок", f, btns);
  }

  // ===================================================================== ведомость класса (ввод отметок за период)
  function calcStats(vals) {
    var pts = ptsOf(vals);
    if (!pts.length) return { n: 0, avg: "", kz: "", sou: "", level: "" };
    var sum = 0, good = 0, sou = 0, mn = scaleMax(), W = S.me.sou_weights || {};
    pts.forEach(function (p) { sum += p; if (p >= S.me.rules.kz_min_point) good++; sou += (W[p] || 0); if (p < mn) mn = p; });
    var lv = (levelOf(mn) || { name: "" }).name;
    var f = function (x, d) { return x.toFixed(d).replace(".", ","); };
    return { n: pts.length, avg: f(sum / pts.length, 2), kz: f(good * 100 / pts.length, 1), sou: f(sou / pts.length, 1), level: lv };
  }
  function gridNav(e, grid, r, c) {
    var dr = 0, dc = 0;
    if (e.key === "ArrowDown" || e.key === "Enter") dr = 1; else if (e.key === "ArrowUp") dr = -1;
    else if (e.key === "ArrowRight" && (e.target.tagName === "SELECT" || e.target.selectionStart === e.target.value.length)) dc = 1;
    else if (e.key === "ArrowLeft" && (e.target.tagName === "SELECT" || e.target.selectionStart === 0)) dc = -1;
    else if (e.key === "Tab") return; else return;
    if (e.target.tagName === "SELECT" && dr) return; // стрелки вверх/вниз в списке меняют значение
    var rr = r + dr, cc = c + dc;
    while (grid[rr] && cc >= 0 && cc < grid[rr].length) {
      if (grid[rr][cc]) { e.preventDefault(); if (e.key === "Enter") e.target.blur(); grid[rr][cc].focus(); return; }
      rr += dr; cc += dc;
      if (!dr && !dc) break;
    }
  }

  ROUTES.sheet = async function (params) {
    await loadPeriods();
    head("Ведомость класса", "Отметки за четверть, год, экзамен и итоговые по всем предметам класса");
    var u = S.me.user;
    var classes = await GET("/api/classes", { year_id: yid() });
    var defCls = params.cid || (u.own_classes.filter(function (id) { return classes.some(function (c) { return c.id === id; }); })[0]) || (classes[0] && classes[0].id) || "";
    var cs = sel(classes.map(function (c) { return [c.id, c.name + " класс"]; }), defCls);
    var ks = sel(kindsOf(true), params.kind || curKind());
    var area = h("div");
    var bar = h("div", { class: "bar noprint" }, cs, ks, h("span", { class: "sp" }),
      h("button", { onclick: function () { download("/api/reports/class_sheet", { class_id: cs.value, kind: ks.value, format: "xlsx" }); } }, "Excel"),
      h("button", { onclick: function () { printDoc(); } }, SG.ico("print", "mr"), "Печать"));
    $main.appendChild(bar); $main.appendChild(area);
    if (!classes.length) { area.appendChild(h("div", { class: "card muted" }, "Нет доступных классов.")); return; }
    var load = safe(async function () {
      params.cid = cs.value; params.kind = ks.value; setParams(params);
      var D = await GET("/api/sheet/" + cs.value, { kind: ks.value });
      renderSheet(clear(area), D);
    });
    cs.onchange = load; ks.onchange = load;
    load();
  };

  function renderSheet(area, D) {
    var subs = D.subjects;
    var c = D.class;
    area.appendChild(h("div", { class: "print-only" }, h("h2", null, "Сводная ведомость: " + c.grade + (c.letter ? " «" + c.letter + "»" : "") + " класс, " + D.kind_name.toLowerCase()),
      h("div", null, D.school + " · " + D.year + " учебный год · Классный руководитель: " + (c.teacher || "—"))));
    var info = h("div", { class: "bar noprint" }, h("b", null, c.grade + (c.letter ? " «" + c.letter + "»" : "") + " класс · " + D.kind_name),
      h("span", { class: "muted" }, "классный руководитель: " + (c.teacher || "—")),
      D.locked ? h("span", { class: "pill bad" }, "период закрыт") : null);
    area.appendChild(info);
    if (!D.students.length) { area.appendChild(h("div", { class: "card muted" }, "В классе нет учащихся.")); return; }
    if (!subs.length) { area.appendChild(h("div", { class: "card muted" }, "Классу не назначены предметы (раздел «Классы и нагрузка → Нагрузка»).")); return; }
    var editableSet = {}; D.editable.forEach(function (id) { editableSet[id] = 1; });
    var thr = h("tr", null, h("th", { class: "n" }, "№"), h("th", { class: "nm2" }, "Фамилия, имя"),
      subs.map(function (sb) {
        return h("th", { class: "vert" + (sb.editable ? " ed" : ""), title: sb.name + (sb.teachers.length ? "\nУчитель: " + sb.teachers.join(", ") : "") + (sb.editable ? "" : "\n(только просмотр)") }, sb.short);
      }),
      D.has_behavior ? h("th", { class: "n" }, "Поведение") : null,
      h("th", { class: "n" }, "Ср. балл"), h("th", { class: "n" }, "КЗ %"), h("th", { class: "n" }, "СОУ %"), h("th", { class: "n" }, "Уровень"));
    var grid = [];
    var avgCells = subs.map(function () { return h("td", { class: "n b" }); });
    var colVals = function (j) { return D.students.map(function (s) { var x = D.cells[s.id + "_" + subs[j].subject_id]; return x ? x.value : ""; }); };
    var recalcCol = function (j) { avgCells[j].textContent = calcStats(colVals(j)).avg; };
    var rows = D.students.map(function (s, ri) {
      grid[ri] = [];
      var stCells = { avg: h("td", { class: "n" }), kz: h("td", { class: "n" }), sou: h("td", { class: "n" }), level: h("td", null) };
      var recalcRow = function () {
        var st = calcStats(subs.map(function (sb) { var x = D.cells[s.id + "_" + sb.subject_id]; return x ? x.value : ""; }));
        stCells.avg.textContent = st.avg; stCells.kz.textContent = st.kz; stCells.sou.textContent = st.sou; stCells.level.textContent = st.level;
      };
      var tds = subs.map(function (sb, j) {
        var key = s.id + "_" + sb.subject_id;
        var aid = D.cellaid[key];
        var cur = D.cells[key] ? D.cells[key].value : "";
        if (!aid) return h("td", { class: "n muted", title: "Учащийся не входит в группу по предмету" }, "—");
        if (sb.kinds && sb.kinds.indexOf(D.kind) < 0) { grid[ri][j] = null; return h("td", { class: "n muted", title: "По предмету «" + sb.name + "» другой вид аттестации" }, "—"); }
        if (!editableSet[aid] || D.locked) { grid[ri][j] = null; return h("td", { class: "n " + lvClass(cur) }, cur); }
        var inp = h("input", { value: cur, class: lvClass(cur), maxlength: 6, title: sb.name });
        inp.addEventListener("focus", function () { inp.select(); });
        inp.addEventListener("keydown", function (e) { gridNav(e, grid, ri, j); });
        inp.addEventListener("change", safe(async function () {
          inp.classList.add("saving");
          try {
            var r = await POST("/api/finals", { items: [{ assignment_id: aid, student_id: s.id, kind: D.kind, value: inp.value }] });
            var v = r.saved[0].value;
            inp.value = v; inp.className = lvClass(v);
            if (v) D.cells[key] = { value: v, excused: 0 }; else delete D.cells[key];
            recalcRow(); recalcCol(j);
          } catch (e) { inp.value = cur; inp.className = lvClass(cur); throw e; }
          cur = inp.value;
        }));
        grid[ri][j] = inp;
        return h("td", { class: "c" }, inp);
      });
      var behTd = null;
      if (D.has_behavior) {
        var bv = D.behavior[String(s.id)] || "";
        if (D.can_behavior && !D.locked) {
          var bs = sel([["", ""], ["прим.", "прим."], ["уд.", "уд."], ["неуд.", "неуд."]], bv);
          bs.onchange = safe(async function () { await POST("/api/behavior", { class_id: c.id, student_id: s.id, kind: D.kind, value: bs.value }); });
          bs.addEventListener("keydown", function (e) { gridNav(e, grid, ri, subs.length); });
          grid[ri][subs.length] = bs;
          behTd = h("td", { class: "c" }, bs);
        } else behTd = h("td", { class: "n" }, bv);
      }
      recalcRow();
      return h("tr", null, h("td", { class: "n" }, ri + 1), h("td", { class: "nm2" }, s.name), tds, behTd, stCells.avg, stCells.kz, stCells.sou, stCells.level);
    });
    subs.forEach(function (_, j) { recalcCol(j); });
    var foot = h("tr", { class: "total" }, h("td"), h("td", null, "Средний балл"), avgCells, D.has_behavior ? h("td") : null, h("td"), h("td"), h("td"), h("td"));
    area.appendChild(h("div", { class: "tw" }, h("table", { class: "t sheet" }, h("thead", null, thr), h("tbody", null, rows, foot))));
    area.appendChild(h("div", { class: "hint noprint" }, "Ввод: 1–" + scaleMax() + ", зач., незач., осв., н/а, н/и (можно коротко: зач, незач, осв, на, ни). Перемещение — стрелки, Enter — вниз. ",
      "Заполнять можно столбцы своих предметов; классный руководитель — все предметы своего класса и поведение. Серые столбцы — только просмотр. ",
      "Отметку «н/а по уважительной причине» отмечайте флажком в разделе «Отметки по предмету»."));
  }

  // ===================================================================== итоговые
  ROUTES.finals = async function (params) {
    head("Отметки по предмету", "Отметки за четверти (полугодия), годовые, экзаменационные и итоговые по одному предмету класса");
    var bar = h("div", { class: "bar" }); $main.appendChild(bar);
    var area = h("div"); $main.appendChild(area);
    bar.appendChild(await assignmentPicker(params, function (v) { params.aid = v; setParams(params); load(); }));
    var load = safe(async function () {
      clear(area);
      if (!params.aid) { area.appendChild(h("div", { class: "card muted" }, "Выберите класс и предмет.")); return; }
      var F = await GET("/api/finals/" + params.aid);
      var a = F.assignment;
      var pkinds = F.kinds.filter(function (k) { return /^[qh]\d$/.test(k.kind); }).map(function (k) { return k.kind; });
      var edit = F.can_edit;
      var tb = h("div", { class: "bar" }, h("b", null, a.class_name + " · " + a.subject + (a.group_name ? " (" + a.group_name + ")" : "")), h("span", { class: "muted" }, a.teacher),
        a.eval_type === "points" && F.can_dual ? dualToggle(a, load) : (a.dual ? h("span", { class: "pill" }, "двойные отметки 9/8") : null), h("span", { class: "sp" }));
      if (edit) {
        var ks = sel(F.kinds.filter(function (k) { return /^[qh]\d$|^year$|^final$/.test(k.kind); }).map(function (k) { return [k.kind, k.name]; }), pkinds[0]);
        tb.appendChild(ks);
        tb.appendChild(h("button", { onclick: safe(async function () {
          var items = [];
          F.rows.forEach(function (r) {
            var s = r.suggest[ks.value];
            if (s && s.value && !(r.finals[ks.value] || {}).value) items.push({ assignment_id: a.id, student_id: r.id, kind: ks.value, value: s.value });
          });
          if (!items.length) { toast("Нет пустых ячеек для заполнения"); return; }
          if (!confirmBox("Заполнить " + items.length + " пустых отметок «" + ks.options[ks.selectedIndex].text + "» расчётными значениями? Заполненные вручную отметки не изменятся.")) return;
          await POST("/api/finals", { items: items }); toast("Заполнено: " + items.length); load();
        }) }, "Заполнить расчётными"));
      }
      area.appendChild(tb);
      var thr = h("tr", null, h("th", null, "№"), h("th", null, "Учащийся"), F.kinds.map(function (k) { return h("th", { class: "n" }, k.name, k.locked ? SG.ico("lock", "ml") : null); }));
      var rows = F.rows.map(function (r, i) {
        return h("tr", null, h("td", { class: "n" }, i + 1), h("td", null, r.name), F.kinds.map(function (k) {
          var cur = r.finals[k.kind] || {};
          var sg = r.suggest[k.kind];
          var inp = h("input", { value: cur.value || "", class: lvClass(cur.value || ""), style: { width: "58px", textAlign: "center", fontWeight: "600" },
            disabled: !edit || (k.locked && !F.is_admin), placeholder: sg && sg.value ? sg.value : "" });
          var exc = h("input", { type: "checkbox", checked: !!cur.excused, title: "н/а по уважительной причине (подтверждено документально)", disabled: !edit });
          var save = safe(async function () {
            var fr = await POST("/api/finals", { items: [{ assignment_id: a.id, student_id: r.id, kind: k.kind, value: inp.value, excused: exc.checked }] });
            if (fr.saved && fr.saved[0]) inp.value = fr.saved[0].value || "";
            inp.className = lvClass(inp.value); exc.style.display = inp.value.toLowerCase().indexOf("н") === 0 ? "" : "none";
            if (/^[qh]\d$/.test(k.kind)) load();
          });
          inp.onchange = save; exc.onchange = save;
          exc.style.display = (cur.value === "н/а") ? "" : "none";
          var tip = sg ? ((sg.avg !== null && sg.avg !== undefined ? "среднее " + String(sg.avg).replace(".", ",") : "") + (sg.count !== undefined ? ", отметок: " + sg.count : "") + (sg.reason ? " — " + sg.reason : "")) : "";
          return h("td", { class: "n", title: tip }, inp, exc);
        }));
      });
      area.appendChild(h("div", { class: "tw" }, h("table", { class: "t" }, h("thead", null, thr), h("tbody", null, rows))));
      area.appendChild(h("div", { class: "hint" }, "Серым в пустой ячейке показана расчётная отметка (наведите курсор — среднее и количество отметок). ",
        "Годовая: среднее арифметическое отметок за четверти с математическим округлением; н/а по уважительной причине (флажок) не учитывается, ",
        S.me.rules.unexcused_na_as_zero ? "н/а без уважительной причины приравнивается к 0. " : "", "Итоговая: среднее арифметическое годовой и экзаменационной отметок (двойная отметка — две отметки). ",
        "Допустимо: 1–" + scaleMax() + (a.dual ? ", двойная отметка 9/8 (9.8, 9,8)" : "") + ", зач., незач., осв., н/а, н/и."));
    });
    load();
  };

  // ===================================================================== поведение и итоги года
  ROUTES.behavior = async function (params) {
    head("Поведение и итоги года", "Отметка по поведению за четверть и год, решение педагогического совета");
    var classes = await GET("/api/classes", { year_id: yid() });
    var cs = sel([["", "— класс —"]].concat(classes.map(function (c) { return [c.id, c.name + " класс"]; })), params.cid || (S.me.user.own_classes[0] || ""));
    var bar = h("div", { class: "bar" }, cs); $main.appendChild(bar);
    var area = h("div"); $main.appendChild(area);
    cs.onchange = function () { params.cid = cs.value; setParams(params); load(); };
    var load = safe(async function () {
      clear(area);
      if (!cs.value) return;
      var B = await GET("/api/behavior/" + cs.value);
      var thr = h("tr", null, h("th", null, "№"), h("th", null, "Учащийся"), B.kinds.map(function (k) { return h("th", { class: "n" }, k.name); }), h("th", null, "Итог учебного года"));
      var rows = B.students.map(function (s, i) {
        return h("tr", null, h("td", { class: "n" }, i + 1), h("td", null, s.name), B.kinds.map(function (k) {
          var v = B.values[s.id + "_" + k.kind] || "";
          var se = sel([["", ""], ["прим.", "прим."], ["уд.", "уд."], ["неуд.", "неуд."]], v, { disabled: !B.can_edit });
          se.onchange = safe(async function () { await POST("/api/behavior", { class_id: cs.value, student_id: s.id, kind: k.kind, value: se.value }); toast("Сохранено"); });
          return h("td", { class: "n" }, se);
        }), h("td", null, (function () {
          var se = sel([[""]].concat(S.me.dicts.year_result.map(function (x) { return [x, x]; })), s.year_result, { disabled: !B.can_edit, style: { maxWidth: "300px" } });
          se.onchange = safe(async function () { await POST("/api/classes/" + cs.value + "/result", { student_id: s.id, value: se.value }); toast("Сохранено"); });
          return se;
        })()));
      });
      area.appendChild(h("div", { class: "tw" }, h("table", { class: "t" }, h("thead", null, thr), h("tbody", null, rows))));
      area.appendChild(h("div", { class: "hint" }, "Поведение: «прим.» — примерное, «уд.» — удовлетворительное, «неуд.» — неудовлетворительное. Выставляет классный руководитель. ",
        "«Итог учебного года» используется при переводе учащихся в новый учебный год (раздел «Учебный год»)."));
    });
    load();
  };

  // ===================================================================== отчёты
  var REPORTS = [
    ["builder", "Конструктор отчёта (по выбранным параметрам)", "builder"],
    ["class_sheet", "Сводная ведомость класса (учащиеся × предметы)", "class"],
    ["class_subjects", "Анализ класса по предметам (уровни, КЗ, СОУ)", "class"],
    ["class_students", "Рейтинг учащихся класса", "class"],
    ["attendance", "Пропуски уроков по классу", "class_dates"],
    ["absences", "Пропуски уроков по причинам (болезнь, уважительная, без уважительной)", "class_dates"],
    ["subs", "Учёт замещённых уроков (замены учителей)", "dates"],
    ["students_list", "Список учащихся класса (персональные данные)", "class_only"],
    ["student", "Табель / сведения об учащемся для законных представителей", "student"],
    ["school", "Успеваемость по классам и параллелям учреждения", "all"],
    ["levels_parallel", "Успеваемость по параллелям по уровням (за период или за все периоды)", "levels"],
    ["school_subjects", "Аналитическая информация по предметам (вся школа)", "all"],
    ["parallel", "Аналитика по предметам в параллели", "grade"],
    ["class_summary", "Сводная ведомость успеваемости с анализом (отметки по предметам, показатели, выделяющиеся отметки)", "summary"],
    ["lists", "Списки по уровням (высокий, достаточный, резерв, низкий, н/а)", "all"],
    ["teacher", "Отчёт учителя", "teacher"],
    ["clubs", "Посещаемость факультативов и объединений по интересам", "category"],
  ];
  // «Формирование нового отчёта»: тип, период, классы или параллели, предметы
  async function builderUI(pbar, area, classes, params) {
    var types = [["avg_class", "Средний балл: классы × предметы"], ["avg_student", "Средний балл: учащиеся × предметы"],
      ["quality", "Успеваемость, качество знаний и СОУ по предметам"], ["distribution", "Распределение отметок (1–10) по предметам"], ["teacher", "Учебная деятельность по учителям"]];
    var subjects = (await GET("/api/subjects")).filter(function (x) { return x.active && (!x.category || x.category === "subject"); });
    var t = sel(types, params.btype || "avg_class");
    var per = sel(kindsOf().concat([["custom", "Произвольный период"]]), params.bkind || curKind());
    var p0 = (S._periods || []).filter(function (x) { return x.kind === per.value; })[0] || {};
    var df = h("input", { type: "date" }), dt = h("input", { type: "date" });
    var dbox = h("span", { style: { display: "none" } }, field("с", df), field("по", dt));
    per.onchange = function () { dbox.style.display = per.value === "custom" ? "" : "none"; };
    var by = sel([["classes", "Классам"], ["grades", "Параллелям"]], "classes");
    var selC = {}, selS = {}, selG = {};
    function chips(items, store, label) {
      var box = h("div", { class: "chips" });
      function draw() {
        clear(box);
        items.forEach(function (it) {
          box.appendChild(h("a", { href: "javascript:void 0", class: "chip" + (store[it[0]] ? " on" : ""), onclick: function () { store[it[0]] = !store[it[0]]; draw(); } }, store[it[0]] ? SG.ico("check", "mr") : null, it[1]));
        });
        box.appendChild(h("a", { href: "javascript:void 0", class: "chip all", onclick: function () { var all = items.every(function (i) { return store[i[0]]; }); items.forEach(function (i) { store[i[0]] = !all; }); draw(); } }, "Выбрать все / снять"));
      }
      draw();
      return h("div", { class: "card" }, h("b", null, label), box);
    }
    var grades = []; classes.forEach(function (c) { if (grades.indexOf(c.grade) < 0) grades.push(c.grade); });
    var cBox = h("div"), clsChips = chips(classes.map(function (c) { return [c.id, c.name]; }), selC, "Классы"),
      grChips = chips(grades.map(function (g) { return [g, g + "-е классы"]; }), selG, "Параллели");
    function showBy() { clear(cBox).appendChild(by.value === "grades" ? grChips : clsChips); }
    by.onchange = showBy; showBy();
    var subChips = chips(subjects.map(function (x) { return [x.id, x.name]; }), selS, "Предметы (если не выбрано — все)");
    function ids(o) { return Object.keys(o).filter(function (k) { return o[k]; }).join(","); }
    function args() { return { year_id: yid(), type: t.value, kind: per.value, date_from: df.value, date_to: dt.value, classes: by.value === "classes" ? ids(selC) : "", grades: by.value === "grades" ? ids(selG) : "", subjects: ids(selS) }; }
    var form = h("div", { class: "card" }, h("div", { class: "bar" }, field("Тип отчёта", t), field("Период", per), dbox, field("Сформировать отчёт по", by)));
    pbar.appendChild(form); pbar.appendChild(cBox); pbar.appendChild(subChips);
    pbar.appendChild(h("div", { class: "bar" },
      h("button", { class: "pri", onclick: safe(async function () {
        var a = args(); if (!a.classes && !a.grades) { toast("Выберите классы или параллели"); return; }
        clear(area).appendChild(reportTable(await GET("/api/reports/builder", a)));
      }) }, SG.ico("chart-pie", "mr"), "Сформировать"),
      h("button", { onclick: function () { var a = args(); if (!a.classes && !a.grades) { toast("Выберите классы или параллели"); return; } a.format = "xlsx"; download("/api/reports/builder", a); } }, "Excel"),
      h("button", { onclick: function () { printDoc(); } }, SG.ico("print", "mr"), "Печать")));
  }
  ROUTES.reports = async function (params) {
    head("Отчёты и аналитика", "Все отчёты можно распечатать или выгрузить в Excel");
    var u = S.me.user;
    var avail = REPORTS.filter(function (r) { return (["all", "grade", "category", "levels"].indexOf(r[2]) < 0 || u.can_manage || u.role === "viewer") && (["attendance", "absences"].indexOf(r[0]) < 0 || journalOn()) && (r[0] !== "subs" || featOn("subs")); });
    var type = sel(avail.map(function (r) { return [r[0], r[1]]; }), params.type || avail[0][0]);
    var bar = h("div", { class: "bar" }, type);
    var pbar = h("div", { class: "bar" });
    $main.appendChild(bar); $main.appendChild(pbar);
    var area = h("div"); $main.appendChild(area);
    var classes = await GET("/api/classes", { year_id: yid() });
    await loadPeriods();
    var ctrls = {};
    var build = async function () {
      clear(pbar); clear(area); ctrls = {};
      var waits = [];
      var def = REPORTS.filter(function (r) { return r[0] === type.value; })[0];
      var need = def[2];
      if (need === "builder") { await builderUI(pbar, area, classes, params); return; }
      if (/class/.test(need) || need === "student" || need === "summary") {
        ctrls.class_id = sel(classes.map(function (c) { return [c.id, c.name + " класс"]; }), params.class_id || (u.own_classes[0] || (classes[0] && classes[0].id)));
        pbar.appendChild(ctrls.class_id);
      }
      if (need === "grade") {
        var grades = []; classes.forEach(function (c) { if (grades.indexOf(c.grade) < 0) grades.push(c.grade); });
        ctrls.grade = sel(grades.map(function (g) { return [g, g + "-е классы"]; }), params.grade); pbar.appendChild(ctrls.grade);
      }
      if (need === "teacher" && (u.can_manage || u.role === "viewer")) {
        ctrls.staff_id = h("select"); pbar.appendChild(ctrls.staff_id);
        GET("/api/staff").then(function (st) { st.filter(function (s) { return s.active; }).forEach(function (s) { ctrls.staff_id.appendChild(h("option", { value: s.id }, s.short)); }); if (params.staff_id) ctrls.staff_id.value = params.staff_id; });
      }
      if (need === "student") {
        ctrls.student_id = h("select"); pbar.appendChild(ctrls.student_id);
        var fill = safe(async function () {
          clear(ctrls.student_id);
          (await GET("/api/classes/" + ctrls.class_id.value + "/students")).forEach(function (s) { ctrls.student_id.appendChild(h("option", { value: s.id }, s.last_name + " " + s.first_name)); });
          if (params.student_id) ctrls.student_id.value = params.student_id;
        });
        ctrls.class_id.onchange = fill; waits.push(fill());
      }
      if (need === "class_dates") {
        var p = S._periods.filter(function (x) { return x.kind === curKind(); })[0] || {};
        ctrls.from = h("input", { type: "date", value: params.from || p.start_date || "" }); ctrls.to = h("input", { type: "date", value: params.to || p.end_date || "" });
        pbar.appendChild(field("с", ctrls.from)); pbar.appendChild(field("по", ctrls.to));
      }
      if (need === "dates") {
        var t0 = new Date(); var m0 = t0.toISOString().slice(0, 8) + "01";
        ctrls.from = h("input", { type: "date", value: params.from || m0 }); ctrls.to = h("input", { type: "date", value: params.to || t0.toISOString().slice(0, 10) });
        pbar.appendChild(field("с", ctrls.from)); pbar.appendChild(field("по", ctrls.to));
      }
      if (need === "category") {
        ctrls.category = sel([["fz", "Факультативы (ФЗ)"], ["opi", "Объединения по интересам (ОпИ)"]], params.category || "fz");
        pbar.appendChild(ctrls.category);
      }
      if (["class", "all", "grade", "teacher"].indexOf(need) >= 0) { ctrls.kind = sel(kindsOf(true), params.kind || curKind()); pbar.appendChild(ctrls.kind); }
      if (need === "summary") {
        ctrls.kind = sel(kindsOf(true), params.kind || curKind()); pbar.appendChild(ctrls.kind);
        ctrls.deviation = sel([["1", "отличие от СБ ≥ 1"], ["2", "отличие от СБ ≥ 2"], ["3", "отличие от СБ ≥ 3"], ["0", "не выделять"]], params.deviation || "2");
        ctrls.dir = sel([["both", "ниже и выше"], ["low", "только ниже"]], params.dir || "both");
        ctrls.calc = sel([["1", "расчётная, если итоговой нет"], ["0", "только выставленные"]], params.calc || "1");
        pbar.appendChild(ctrls.deviation); pbar.appendChild(ctrls.dir); pbar.appendChild(ctrls.calc);
      }
      if (need === "levels") { ctrls.kind = sel(kindsOf(true).concat([["all", "Все периоды (сводно)"]]), params.kind || "all"); pbar.appendChild(ctrls.kind); }
      var args = function () { var o = { year_id: yid() }; for (var k in ctrls) o[k] = ctrls[k].value; return o; };
      pbar.appendChild(h("button", { class: "pri", onclick: safe(async function () {
        var a = args(); params = Object.assign({ type: type.value }, a); setParams(params);
        clear(area).appendChild(reportTable(await GET("/api/reports/" + type.value, a)));
      }) }, "Сформировать"));
      pbar.appendChild(h("button", { onclick: function () { download("/api/reports/" + type.value, Object.assign(args(), { format: "xlsx" })); } }, "Excel"));
      pbar.appendChild(h("button", { onclick: function () { printDoc(); } }, SG.ico("print", "mr"), "Печать"));
      await Promise.all(waits);
    };
    type.onchange = function () { params = { type: type.value }; build(); };
    await build();
    if (params.type) pbar.querySelector("button.pri").click();
  };

  // ===================================================================== отдел образования
  ROUTES.department = async function () {
    if (!deptMode()) return deptExportPage();
    head("Свод по учреждениям образования", "Загрузите пакеты .sgdep.json, полученные от школ, — программа построит свод");
    var res = h("div");
    var pk = await GET("/api/department/packages");
    var ks = sel(kindsOf(true), "year");
    var bar = h("div", { class: "bar" },
      h("button", { class: "pri", onclick: safe(async function () {
        var fs = await pickFile(".json", true); if (!fs.length) return;
        var files = [];
        for (var i = 0; i < fs.length; i++) files.push({ filename: fs[i].name, data: await fileToB64(fs[i]) });
        var r = await POST("/api/department/packages", { files: files });
        toast("Загружено пакетов: " + r.added); route();
      }) }, "Загрузить пакеты (.sgdep.json)"),
      ks,
      h("button", { onclick: safe(async function () {
        var r = await GET("/api/department/summary", { kind: ks.value });
        clear(res); r.reports.forEach(function (rep) { res.appendChild(reportTable(rep)); });
      }) }, "Построить свод"),
      h("button", { onclick: function () { download("/api/department/summary", { kind: ks.value, format: "xlsx" }); } }, "Свод в Excel"));
    $main.appendChild(bar);
    var tb = h("table", { class: "t" }, h("thead", null, h("tr", null, ["Учреждение", "Уч. год", "Файл", "Загружен", ""].map(function (x) { return h("th", null, x); }))),
      h("tbody", null, pk.map(function (p) {
        return h("tr", null, h("td", null, h("a", { href: "javascript:void 0", onclick: function () { deptPassport(p.id); } }, p.school)),
          h("td", null, p.year), h("td", { class: "muted" }, p.filename), h("td", null, p.uploaded_at),
          h("td", null, h("button", { class: "sm danger", onclick: safe(async function () { if (!confirmBox("Удалить пакет «" + p.school + "»?")) return; await DEL("/api/department/packages/" + p.id); route(); }) }, "удалить")));
      })));
    $main.appendChild(h("div", { class: "card" }, h("h3", { style: { marginTop: 0 } }, "Загруженные учреждения (" + pk.length + ")"),
      pk.length ? h("div", { class: "tw" }, tb) : h("div", { class: "muted" }, "Пакеты не загружены.")));
    $main.appendChild(res);
  };

  var deptPassport = safe(async function (pid) {
    var d = await GET("/api/department/package/" + pid);
    var body = h("div", null, d.fields.map(function (g) {
      return h("div", null, h("h3", null, g[0]), g[1].map(function (k) {
        return (d.school[k]) ? h("div", null, h("b", null, k + ": "), d.school[k]) : null;
      }));
    }));
    modal("Карточка УО: " + (d.school["Наименование"] || ""), body, []);
  });

  function deptExportPage() {
    head("Передача данных в отдел образования", "Сводные данные без персональных сведений учащихся");
    $main.appendChild(h("div", { class: "card" },
      h("p", null, "Файл содержит паспорт учреждения, педагогических работников и сводную аналитику по классам, параллелям и предметам за все периоды ",
        h("b", null, "без персональных данных учащихся"), "."),
      h("div", { class: "bar" },
        h("button", { class: "pri", onclick: function () { download("/api/export/department", { year_id: yid(), format: "xlsx" }); } }, "Скачать Excel (.xlsx)"),
        h("button", { onclick: function () { download("/api/export/department", { year_id: yid(), format: "json" }); } }, "Скачать пакет для свода (.sgdep.json)")),
      h("div", { class: "hint" }, "Пакет .sgdep.json отправьте в отдел образования: там из пакетов всех школ строится свод по району.")));
  }

  // ===================================================================== классы
  ROUTES.classes = async function (params) {
    var u = S.me.user;
    head("Классы и нагрузка", S.year.name + " учебный год", u.can_manage ? h("button", { class: "pri", onclick: function () { classDialog(null); } }, "+ Класс") : null);
    var classes = await GET("/api/classes", { year_id: yid() });
    var staff = u.can_manage ? await GET("/api/staff") : [];
    var staffOpts = [["", "—"]].concat(staff.filter(function (s) { return s.active; }).map(function (s) { return [s.id, s.short]; }));
    if (u.can_manage) await loadUnits();
    function classDialog(c) {
      var CF = isPro()
        ? [{ k: "grade", label: "Курс", type: "number" }, { k: "letter", label: "Название группы (например, ПИ-21)" }, { k: "faculty_id", label: S.me.unit_names.faculty, type: "select", options: unitOpts("faculty") },
          { k: "teacher_id", label: "Куратор", type: "select", options: staffOpts }, { k: "profile", label: "Специальность" }, { k: "shift", label: "Смена", type: "number" }, { k: "room", label: "Аудитория" }]
        : [{ k: "grade", label: "Параллель (1–11)", type: "number" }, { k: "letter", label: "Буква" }, { k: "teacher_id", label: "Классный руководитель", type: "select", options: staffOpts },
          { k: "profile", label: "Профиль / особенности", type: "list", options: S.me.dicts.class_profiles || [] },
          { k: "class_type", label: "Тип класса", type: "list", options: S.me.dicts.class_types || [] },
          { k: "study_level", label: "Уровень изучения предметов", type: "list", options: S.me.dicts.study_levels || [] },
          { k: "edu_level", label: "Ступень образования", type: "list", options: S.me.dicts.education_levels || [] },
          { k: "shift", label: "Смена", type: "number" }, { k: "room", label: "Кабинет" }];
      var f = buildForm(CF, c || { shift: 1 });
      var b = [{ text: "Сохранить", cls: "pri", fn: async function () {
        var v = f.values(); v.year_id = yid();
        if (c) await PUT("/api/classes/" + c.id, v); else await POST("/api/classes", v);
        route();
      } }];
      if (c && u.can_admin) b.push({ text: "Удалить класс", cls: "danger", fn: async function () {
        if (!confirmBox("Удалить класс " + c.name + " со всей нагрузкой, журналом и отметками? Действие необратимо.")) return false;
        await DEL("/api/classes/" + c.id); params.cid = ""; setParams(params); route();
      } });
      modal(c ? "Класс " + c.name : "Новый класс", f, b);
    }
    var list = h("div", { class: "bar" });
    classes.forEach(function (c) {
      list.appendChild(h("button", { class: String(c.id) === String(params.cid) ? "pri" : "", onclick: function () { params.cid = c.id; setParams(params); route(); } }, c.name + " (" + c.n + ")"));
    });
    $main.appendChild(list);
    if (!classes.length) { $main.appendChild(h("div", { class: "card muted" }, "Классы не созданы.")); return; }
    var c = classes.filter(function (x) { return String(x.id) === String(params.cid); })[0];
    if (!c) { $main.appendChild(h("div", { class: "card muted" }, "Выберите класс.")); return; }
    var tab = params.tab || "students";
    var canEdit = u.can_manage || u.own_classes.indexOf(c.id) >= 0;
    $main.appendChild(h("div", { class: "bar" }, h("h2", { style: { margin: 0 } }, c.name + " класс"), h("span", { class: "muted" }, "Классный руководитель: " + (c.teacher || "не назначен") + (c.profile ? " · " + c.profile : "")),
      h("span", { class: "sp" }), u.can_manage ? h("button", { onclick: function () { classDialog(c); } }, "Свойства класса") : null));
    var tabs = h("div", { class: "tabs" }, [["students", "Учащиеся"], ["load", "Нагрузка (предметы и учителя)"]].map(function (t) {
      return h("a", { href: "javascript:void 0", class: tab === t[0] ? "on" : "", onclick: function () { params.tab = t[0]; setParams(params); route(); } }, t[1]);
    }));
    $main.appendChild(tabs);
    var area = h("div"); $main.appendChild(area);
    if (tab === "students") {
      var studs = await GET("/api/classes/" + c.id + "/students", { all: params.all ? 1 : "" });
      var bar = h("div", { class: "bar" });
      if (canEdit) {
        bar.appendChild(h("button", { class: "pri", onclick: function () { studentDialog(null, c.id, route); } }, "+ Учащийся"));
        bar.appendChild(h("button", { onclick: safe(async function () {
          var all = await GET("/api/students", { year_id: yid(), unassigned: 1 });
          if (!all.length) { toast("Нет учащихся без класса в этом учебном году"); return; }
          var box = h("div", null, all.map(function (s) { return h("label", { style: { display: "block" } }, h("input", { type: "checkbox", value: s.id }), " " + s.last_name + " " + s.first_name + " " + (s.middle_name || "") + " " + (s.birth_date ? "(" + fmtDate(s.birth_date) + ")" : "")); }));
          modal("Зачислить в " + c.name + " класс", box, [{ text: "Зачислить", cls: "pri", fn: async function () {
            var ids = Array.prototype.map.call(box.querySelectorAll("input:checked"), function (i) { return i.value; });
            await POST("/api/classes/" + c.id + "/enroll", { student_ids: ids }); route();
          } }]);
        }) }, "Зачислить из базы"));
        bar.appendChild(h("button", { onclick: function () { pasteDialog(c); } }, "Вставить список ФИО"));
        bar.appendChild(h("button", { onclick: safe(async function () {
          var fs = await pickFile(".xlsx,.csv,.txt");
          if (!fs.length) return;
          var r = await POST("/api/classes/" + c.id + "/import", { filename: fs[0].name, data: await fileToB64(fs[0]) });
          toast("Добавлено учащихся: " + r.added); route();
        }) }, "Импорт из Excel/CSV"));
      }
      bar.appendChild(h("label", null, h("input", { type: "checkbox", checked: !!params.all, onchange: function (e) { params.all = e.target.checked ? 1 : ""; setParams(params); route(); } }), " показать выбывших"));
      area.appendChild(bar);
      var rows = studs.map(function (s, i) {
        return h("tr", { class: s.date_out ? "muted" : "" }, h("td", { class: "n" }, i + 1),
          h("td", null, h("a", { href: "javascript:void 0", onclick: function () { studentDialog(s.id, c.id, route); } }, s.last_name + " " + s.first_name + " " + (s.middle_name || ""))),
          h("td", { class: "n" }, fmtDate(s.birth_date)), h("td", { class: "n" }, s.gender || ""), h("td", null, s.pe_group || ""),
          h("td", null, s.date_out ? "выбыл " + fmtDate(s.date_out) : (s.date_in ? "с " + fmtDate(s.date_in) : "")),
          h("td", null, canEdit && !s.date_out ? h("button", { class: "sm", onclick: function () { leaveDialog(s, c, classes); } }, "Выбытие / перевод") : null,
            " ", h("a", { href: "#/reports?type=student&class_id=" + c.id + "&student_id=" + s.id, style: { fontSize: "12px" } }, "табель")));
      });
      area.appendChild(h("div", { class: "tw" }, h("table", { class: "t" }, h("thead", null, h("tr", null, ["№", "ФИО", "Дата рождения", "Пол", "Группа по физкультуре", "Движение", ""].map(function (x) { return h("th", null, x); }))), h("tbody", null, rows))));
      area.appendChild(h("div", { class: "hint" }, "Импорт: первая строка — заголовки (Фамилия, Имя, Отчество, Дата рождения, Пол, Адрес, Законные представители, Телефон…) либо столбцы по порядку: Фамилия; Имя; Отчество; Дата рождения; Пол."));
    } else {
      var asg = await GET("/api/assignments", { class_id: c.id });
      var subjects = u.can_manage ? await GET("/api/subjects") : [];
      var bar2 = h("div", { class: "bar" });
      if (u.can_manage) bar2.appendChild(h("button", { class: "pri", onclick: function () {
        var box = h("div", { style: { columns: "2" } }, subjects.filter(function (s) { return s.active; }).map(function (s) { return h("label", { style: { display: "block" } }, h("input", { type: "checkbox", value: s.id }), " " + s.name); }));
        var t = sel(staffOpts, ""), hr = h("input", { type: "number", value: 1, step: 0.5, style: { width: "80px" } }), ev = sel([["points", scaleMax() + " баллов"], ["pass", "зачёт"], ["none", "без отметок"]], "points"), gr = h("input", { placeholder: "напр. 1 подгруппа" }), sc = sel([["", "как в учебном году"], ["quarters", "по четвертям"], ["halves", "по полугодиям"]], "");
        modal("Добавить предметы в " + c.name + " класс", h("div", null, h("div", { class: "form" }, field("Учитель", t), field("Часов в неделю", hr), field("Система оценивания", ev), field("Аттестация", sc), field("Группа (подгруппа)", gr)), h("h3", null, "Предметы"), box),
          [{ text: "Добавить", cls: "pri", fn: async function () {
            var ids = Array.prototype.map.call(box.querySelectorAll("input:checked"), function (i) { return i.value; });
            var r = await POST("/api/assignments", { class_id: c.id, subject_ids: ids, teacher_id: t.value, hours: hr.value, eval_type: ev.value, group_name: gr.value, scheme: sc.value });
            toast("Добавлено: " + r.added); route();
          } }]);
      } }, "+ Предметы"));
      if (u.can_manage) bar2.appendChild(h("button", { onclick: safe(async function () {
        if (!confirmBox("Добавить в " + c.name + " класс предметы типового учебного плана для " + c.grade + " параллели? Уже добавленные предметы не дублируются.")) return;
        var r = await POST("/api/classes/" + c.id + "/autoload", {}); toast("Добавлено предметов: " + r.added); route();
      }) }, "Предметы типового плана"));
      area.appendChild(bar2);
      var evName = { points: scaleMax() + " баллов", pass: "зачёт", none: "без отметок", attend: "посещение" };
      var rows2 = asg.map(function (a) {
        return h("tr", null, h("td", null, a.subject + (a.category && a.category !== "subject" ? " [" + (a.category === "fz" ? "ФЗ" : "ОпИ") + "]" : "")), h("td", null, a.group_name || ""), h("td", null, a.teacher || "—"), h("td", { class: "n" }, a.hours),
          h("td", null, (evName[a.eval_type] || a.eval_type) + (a.scheme ? " · " + (a.scheme === "halves" ? "полугодия" : "четверти") : "")), h("td", { class: "n" }, a.n_sub ? a.n_sub + " уч-ся" : "весь класс"),
          h("td", null, journalOn() ? h("a", { href: "#/journal?aid=" + a.id }, "журнал") : h("a", { href: "#/finals?aid=" + a.id }, "отметки"), " ", u.can_manage ? h("button", { class: "sm", onclick: function () { asgDialog(a); } }, "изменить") : null, " ", u.can_manage && !a.n_sub && a.category === "subject" ? h("button", { class: "sm", title: "Разделить предмет на подгруппы (английский, труд, информатика…)", onclick: function () { splitDialog(a); } }, "на подгруппы") : null));
      });
      area.appendChild(h("div", { class: "tw" }, h("table", { class: "t" }, h("thead", null, h("tr", null, ["Предмет", "Группа", "Учитель", "Ч/нед", "Оценивание", "Состав", ""].map(function (x) { return h("th", null, x); }))), h("tbody", null, rows2))));
      var asgDialog = safe(async function (a) {
        var studs = await GET("/api/classes/" + c.id + "/students");
        var mine = {}; (a.student_ids || []).forEach(function (i) { mine[i] = true; });
        var t = sel(staffOpts, a.teacher_id), hr = h("input", { type: "number", value: a.hours, step: 0.5 }), ev = sel([["points", scaleMax() + " баллов"], ["pass", "зачёт"], ["none", "без отметок"]], a.eval_type), gr = h("input", { value: a.group_name || "" }), sc = sel([["", "как в учебном году"], ["quarters", "по четвертям"], ["halves", "по полугодиям"]], a.scheme || "");
        var cnt = h("span", { class: "muted" });
        var boxes = studs.map(function (s) { return h("input", { type: "checkbox", value: s.id, checked: !!mine[s.id] }); });
        var upd = function () { var n = boxes.filter(function (b) { return b.checked; }).length; cnt.textContent = n ? "Отмечено: " + n + " из " + studs.length : "Не отмечено никого — предмет ведётся для всего класса"; };
        boxes.forEach(function (b) { b.onchange = upd; });
        var setAll = function (fn) { studs.forEach(function (s, i) { boxes[i].checked = fn(s, i); }); upd(); };
        var box = h("div", { style: { columns: "2" } }, studs.map(function (s, i) { return h("label", { style: { display: "block" } }, boxes[i], " " + s.last_name + " " + s.first_name); }));
        // «взять состав из другой подгруппы» этого класса
        var others = asg.filter(function (x) { return x.id !== a.id && x.n_sub; });
        var from = others.length ? sel([["", "— взять состав из… —"]].concat(others.map(function (x) { return [x.id, x.subject + " (" + (x.group_name || "подгруппа") + ")"]; })), "") : null;
        if (from) from.onchange = function () {
          var o = others.filter(function (x) { return String(x.id) === from.value; })[0]; if (!o) return;
          var m = {}; o.student_ids.forEach(function (i) { m[i] = true; }); setAll(function (s) { return !!m[s.id]; });
        };
        var tools = h("div", { class: "bar" }, h("button", { type: "button", onclick: function () { setAll(function () { return true; }); } }, "Весь класс"),
          h("button", { type: "button", onclick: function () { setAll(function () { return false; }); } }, "Снять все"),
          h("button", { type: "button", onclick: function () { setAll(function (s, i) { return !boxes[i].checked; }); } }, "Обратить выбор"),
          h("button", { type: "button", onclick: function () { setAll(function (s) { return s.gender === "м"; }); } }, "Мальчики"),
          h("button", { type: "button", onclick: function () { setAll(function (s) { return s.gender === "ж"; }); } }, "Девочки"), from, cnt);
        upd();
        modal(c.name + " · " + a.subject, h("div", null, h("div", { class: "form" }, field("Учитель", t), field("Часов в неделю", hr), field("Система оценивания", ev), field("Аттестация", sc), field("Группа (подгруппа)", gr)),
          h("h3", null, "Состав группы (если не отмечено никого — весь класс)"), tools, box),
          [{ text: "Сохранить", cls: "pri", fn: async function () {
            var ids = boxes.filter(function (b) { return b.checked; }).map(function (b) { return b.value; });
            await PUT("/api/assignments/" + a.id, { teacher_id: t.value, hours: hr.value, eval_type: ev.value, scheme: sc.value, group_name: gr.value, student_ids: (ids.length || a.n_sub) ? ids : undefined }); route();
          } }, { text: "Удалить", cls: "danger", fn: async function () {
            try { await DEL("/api/assignments/" + a.id); }
            catch (e) { if (e.status === 409 && confirmBox(e.message + " Удалить всё равно?")) await api("DELETE", "/api/assignments/" + a.id + "?force=1"); else throw e; }
            route();
          } }]);
      });
      // «Разделить на подгруппы»: все подгруппы предмета за одно действие
      var splitDialog = safe(async function (a) {
        var studs = (await GET("/api/classes/" + c.id + "/students")).slice().sort(function (x, y) { return (x.last_name + x.first_name) < (y.last_name + y.first_name) ? -1 : 1; });
        var N = 2, names = [], teach = [], pick = {}; // pick[studentId] = индекс подгруппы
        studs.forEach(function (s, i) { pick[s.id] = i < studs.length / 2 ? 0 : 1; });
        var host = h("div");
        var others = asg.filter(function (x) { return x.id !== a.id && x.n_sub && x.subject_id !== a.subject_id; });
        var bySubject = {}; others.forEach(function (x) { (bySubject[x.subject] = bySubject[x.subject] || []).push(x); });
        function draw() {
          clear(host);
          var nsel = sel([[2, "2 подгруппы"], [3, "3 подгруппы"], [4, "4 подгруппы"]], N);
          nsel.onchange = function () { N = +nsel.value; studs.forEach(function (s) { if (pick[s.id] >= N) pick[s.id] = N - 1; }); draw(); };
          host.appendChild(h("div", { class: "bar" }, field("Сколько подгрупп", nsel)));
          var cols = [];
          for (var g = 0; g < N; g++) (function (g) {
            names[g] = names[g] || (g + 1) + " подгруппа";
            var ni = h("input", { value: names[g] }); ni.oninput = function () { names[g] = ni.value; };
            var ti = sel(staffOpts, teach[g] !== undefined ? teach[g] : (g === 0 ? a.teacher_id : "")); ti.onchange = function () { teach[g] = ti.value; };
            cols.push(h("div", { class: "form" }, field("Название", ni), field("Учитель", ti), h("div", { class: "muted", id: "sg-cnt-" + g })));
          })(g);
          host.appendChild(h("div", null, cols));
          var quick = h("div", { class: "bar" }, h("b", null, "Распределить:"),
            h("button", { type: "button", onclick: function () { studs.forEach(function (s, i) { pick[s.id] = Math.min(N - 1, Math.floor(i * N / studs.length)); }); draw(); } }, "поровну по алфавиту"),
            h("button", { type: "button", onclick: function () { studs.forEach(function (s, i) { pick[s.id] = i % N; }); draw(); } }, "по очереди"),
            N === 2 ? h("button", { type: "button", onclick: function () { studs.forEach(function (s) { pick[s.id] = s.gender === "ж" ? 1 : 0; }); names[0] = "Мальчики"; names[1] = "Девочки"; draw(); } }, "мальчики / девочки") : null);
          var subs = Object.keys(bySubject);
          if (subs.length) {
            var fs = sel([["", "как в другом предмете…"]].concat(subs.map(function (k) { return [k, k]; })), "");
            fs.onchange = function () {
              var gs = (bySubject[fs.value] || []).slice().sort(function (x, y) { return x.id - y.id; }); if (!gs.length) return;
              N = Math.min(4, Math.max(2, gs.length)); studs.forEach(function (s) { pick[s.id] = N - 1; });
              gs.forEach(function (x, gi) { names[gi] = x.group_name || (gi + 1) + " подгруппа"; x.student_ids.forEach(function (sid) { if (pick[sid] !== undefined && gi < N) pick[sid] = gi; }); });
              draw();
            };
            quick.appendChild(fs);
          }
          host.appendChild(quick);
          var tb = h("div", { style: { columns: "2", maxHeight: "40vh", overflow: "auto" } }, studs.map(function (s) {
            var ss = sel([].concat(Array.apply(null, Array(N)).map(function (_, g) { return [g, names[g] || (g + 1) + " подгруппа"]; })), pick[s.id]);
            ss.style.width = "150px"; ss.onchange = function () { pick[s.id] = +ss.value; recount(); };
            return h("div", { style: { display: "flex", gap: "6px", alignItems: "center", margin: "1px 0" } }, h("span", { style: { flex: 1 } }, s.last_name + " " + s.first_name), ss);
          }));
          host.appendChild(tb);
          recount();
        }
        function recount() { for (var g = 0; g < N; g++) { var e = document.getElementById("sg-cnt-" + g); if (e) e.textContent = "Учащихся: " + studs.filter(function (s) { return pick[s.id] === g; }).length; } }
        draw();
        modal("Разделить на подгруппы · " + a.subject, h("div", null, h("div", { class: "hint" }, "Каждая подгруппа получит свой журнал и своего учителя. Учащиеся делятся без пересечений. Если по предмету уже есть уроки в журнале, они останутся у первой подгруппы."), host),
          [{ text: "Разделить", cls: "pri", fn: async function () {
            var groups = [];
            for (var g = 0; g < N; g++) groups.push({ name: names[g], teacher_id: teach[g] !== undefined ? teach[g] : (g === 0 ? a.teacher_id : ""), student_ids: studs.filter(function (s) { return pick[s.id] === g; }).map(function (s) { return s.id; }) });
            var r = await POST("/api/assignments/" + a.id + "/split", { groups: groups });
            toast("Создано подгрупп: " + r.ids.length + (r.lessons_in_first ? ". Прежние уроки (" + r.lessons_in_first + ") остались у первой подгруппы." : "")); route();
          } }]);
      });
    }
  };

  function pasteDialog(c) {
    var ta = h("textarea", { style: { width: "100%", minHeight: "260px", fontFamily: "Consolas, monospace" },
      placeholder: "Иванов Иван Иванович\nПетрова Анна Сергеевна\nСидоренко Мария" });
    var date = h("input", { type: "date", value: new Date().toISOString().slice(0, 10) });
    var info = h("div", { class: "hint" });
    ta.addEventListener("input", function () {
      var n = ta.value.split(/\r?\n/).filter(function (l) { return l.trim(); }).length;
      info.textContent = n ? "Строк: " + n : "";
    });
    modal("Добавить учащихся в " + c.name + " класс списком", h("div", null,
      h("p", { class: "muted", style: { marginTop: 0 } }, "Вставьте список — по одному учащемуся в строке: Фамилия Имя Отчество (разделитель — пробел). Номера в начале строк («1.», «2)») убираются автоматически. Можно скопировать столбец из Word или Excel."),
      ta, info, h("div", { class: "form", style: { marginTop: "8px" } }, field("Дата зачисления в класс", date))),
      [{ text: "Проверить", fn: async function () {
        var r = await POST("/api/classes/" + c.id + "/import_text", { text: ta.value, preview: 1 });
        var box = h("div", null, h("table", { class: "t" }, h("thead", null, h("tr", null, ["№", "Фамилия", "Имя", "Отчество"].map(function (x) { return h("th", null, x); }))),
          h("tbody", null, r.items.map(function (x, i) { return h("tr", null, h("td", { class: "n" }, i + 1), h("td", null, x.last_name), h("td", null, x.first_name), h("td", null, x.middle_name)); }))));
        modal("Проверка списка (" + r.items.length + ")", box, []);
        return false;
      } }, { text: "Добавить", cls: "pri", fn: async function () {
        var r = await POST("/api/classes/" + c.id + "/import_text", { text: ta.value, date_in: date.value });
        toast("Добавлено учащихся: " + r.added + (r.skipped.length ? ". Пропущены (уже есть в классе): " + r.skipped.join(", ") : ""));
        route();
      } }]);
    setTimeout(function () { ta.focus(); }, 50);
  }

  function leaveDialog(s, c, classes) {
    var date = h("input", { type: "date", value: new Date().toISOString().slice(0, 10) });
    var to = sel([["", "— выбывает из учреждения —"]].concat(classes.filter(function (x) { return x.id !== c.id; }).map(function (x) { return [x.id, "перевод в " + x.name + " класс"]; })), "");
    var reason = h("input", { placeholder: "напр. смена места жительства, приказ № …" });
    var debts = h("div");   // 2.0: долги перед библиотекой из SchoolLibrary
    GET("/api/library/student/" + s.id).then(function (r) {
      var d = r && r.debts; if (!d) return;
      var items = d.textbooks.map(function (b) { return b.title + (b.state === "lost" ? " (утерян, не возмещён)" : ""); })
        .concat(d.overdue.map(function (b) { return b.title + " (срок " + fmtDate(b.due) + ")"; }));
      debts.appendChild(h("div", { class: "warnbox", style: { marginTop: "10px" } }, h("b", null, SG.ico("book", "mr"), "Не сдано в библиотеку: "), items.join("; "),
        r.state && r.state.received ? h("div", { class: "muted" }, "Сведения SchoolLibrary от " + r.state.received) : null));
    }).catch(function () { });
    modal("Выбытие / перевод: " + s.last_name + " " + s.first_name, h("div", null, h("div", { class: "form" }, field("Дата", date), field("Куда", to), field("Основание", reason, "wide")), debts),
      [{ text: "Провести", cls: "pri", fn: async function () {
        await POST("/api/classes/" + c.id + "/leave", { student_id: s.id, date: date.value, to_class_id: to.value, left_school: !to.value, reason: reason.value }); route();
      } }]);
  }

  var STUDENT_FORM = function () {
    var d = S.me.dicts;
    return [{ k: "last_name", label: "Фамилия" }, { k: "first_name", label: "Имя" }, { k: "middle_name", label: "Отчество" },
      { k: "gender", label: "Пол", type: "select", options: [["", ""], ["м", "мужской"], ["ж", "женский"]] }, { k: "birth_date", label: "Дата рождения", type: "date" },
      { k: "personal_no", label: "Идентификационный номер" }, { k: "address", label: "Адрес проживания", wide: true }, { k: "phone", label: "Телефон учащегося" },
      { k: "parents", label: "Законные представители (ФИО, место работы)", wide: true, type: "textarea" }, { k: "parents_phone", label: "Телефоны законных представителей" },
      { k: "family_type", label: "Семья", type: "list", options: d.family_type }, { k: "arrived_from", label: "Откуда прибыл", type: "list", options: d.arrived_from },
      { k: "study_form", label: "Форма получения образования", type: "list", options: d.study_form }, { k: "health_group", label: "Группа здоровья", type: "list", options: d.health_group },
      { k: "pe_group", label: "Группа по физической культуре", type: "list", options: d.pe_group }, { k: "language1", label: "Язык обучения", type: "list", options: d.ilang || [] },
      { k: "foreign1", label: "Иностранный язык 1", type: "list", options: d.foreign || [] }, { k: "foreign2", label: "Иностранный язык 2", type: "list", options: d.foreign || [] }, { k: "social", label: "Социальный статус / льготы", wide: true, type: "multi", options: d.family_traits || [] },
      { k: "dev_disorder", label: "Нарушения развития", type: "list", options: d.development_disorders || [] },
      { k: "disability_group", label: "Группа инвалидности", type: "list", options: d.disability_groups || [] },
      { k: "hobbies", label: "Объединения по интересам, увлечения", wide: true }, { k: "note", label: "Примечание", type: "textarea", wide: true }];
  };
  var studentDialog = safe(async function (sid, cid, after) {
    var data = {}, hist = [], canEdit = true;
    if (sid) { var r = await GET("/api/students/" + sid); data = r.student; hist = r.history; canEdit = r.can_edit; }
    var f = buildForm(visibleForm(STUDENT_FORM()), data);
    var body = h("div", null, f, hist.length ? h("div", null, h("h3", null, "Движение по классам"),
      hist.map(function (x) { return h("div", { class: "muted" }, x.year + ": " + x.class_name + " класс" + (x.date_in ? ", с " + fmtDate(x.date_in) : "") + (x.date_out ? " по " + fmtDate(x.date_out) : "") + (x.note ? " (" + x.note + ")" : "") + (x.year_result ? " — " + x.year_result : "")); })) : null,
      h("div", { class: "hint" }, "Обработка персональных данных осуществляется в соответствии с " + (S.me.country === "RU" ? "Федеральным законом от 27.07.2006 № 152-ФЗ «О персональных данных»" : "Законом Республики Беларусь от 07.05.2021 № 99-З «О защите персональных данных»") + ". Просмотр карточки фиксируется в журнале действий."));
    var btns = canEdit ? [{ text: "Сохранить", cls: "pri", fn: async function () {
      var v = f.values(); if (!v.last_name) throw new Error("Укажите фамилию");
      if (sid) await PUT("/api/students/" + sid, v); else { v.class_id = cid; await POST("/api/students", v); }
      toast("Сохранено"); after && after();
    } }] : [];
    if (sid && isPro()) btns.unshift({ text: "Зачётная книжка", fn: function () { location.hash = "#/recordbook?sid=" + sid; } });
    if (sid && window.SG_EXT20_API && SG_EXT20_API.riosCard && (S.me.user.can_manage || S.me.user.can_admin) && S.me.country !== "RU")
      btns.unshift({ text: "РИОС", fn: function () { SG_EXT20_API.riosCard("students", sid, ((data.last_name || "") + " " + (data.first_name || "")).trim()); return false; } });
    if (sid && HOOKS.card.length) btns.unshift({ text: "Заметки", fn: function () { runHooks("card", sid, ((data.last_name || "") + " " + (data.first_name || "")).trim()); } });
    if (sid && S.me.user.can_admin) btns.push({ text: "Удалить из базы", cls: "danger", fn: async function () {
      if (!confirmBox("Удалить учащегося и ВСЕ его отметки из базы? Для выбывших используйте «Выбытие / перевод».")) return false;
      await DEL("/api/students/" + sid); after && after();
    } });
    modal(sid ? "Личная карточка учащегося" : "Новый учащийся", body, btns);
  });

  // ===================================================================== учащиеся (поиск)
  ROUTES.students = async function (params) {
    head("Учащиеся", "Поиск по всем учащимся учреждения");
    var q = h("input", { placeholder: "Фамилия, имя или идентификационный номер", value: params.q || "", style: { minWidth: "320px" } });
    var area = h("div");
    var go = safe(async function () {
      params.q = q.value; setParams(params);
      var rows = await GET("/api/students", { q: q.value, year_id: yid() });
      clear(area).appendChild(h("div", { class: "tw" }, h("table", { class: "t" }, h("thead", null, h("tr", null, ["ФИО", "Класс", "Дата рождения", "Статус"].map(function (x) { return h("th", null, x); }))),
        h("tbody", null, rows.map(function (s) {
          return h("tr", null, h("td", null, h("a", { href: "javascript:void 0", onclick: function () { studentDialog(s.id, s.class_id, go); } }, s.last_name + " " + s.first_name + " " + (s.middle_name || ""))),
            h("td", null, s.class_name || h("span", { class: "muted" }, "без класса")), h("td", { class: "n" }, fmtDate(s.birth_date)), h("td", null, s.status === "left" ? "выбыл" : "обучается"));
        })))));
      if (!rows.length) area.appendChild(h("div", { class: "muted" }, "Ничего не найдено."));
    });
    q.addEventListener("keydown", function (e) { if (e.key === "Enter") go(); });
    $main.appendChild(h("div", { class: "bar" }, q, h("button", { class: "pri", onclick: go }, "Найти"),
      S.me.user.can_manage ? h("button", { onclick: function () { studentDialog(null, null, go); } }, "+ Учащийся без класса") : null));
    $main.appendChild(area);
    go();
  };

  // ===================================================================== сотрудники
  ROUTES.staff = async function () {
    var d = S.me.dicts;
    var FORM = [{ k: "last_name", label: "Фамилия" }, { k: "first_name", label: "Имя" }, { k: "middle_name", label: "Отчество" },
      { k: "position", label: "Должность", type: "list", options: d.position }, { k: "subjects_text", label: "Преподаваемые предметы" },
      { k: "education", label: "Образование", type: "list", options: d.education }, { k: "category", label: "Квалификационная категория", type: "list", options: d.category },
      { k: "degree", label: "Учёная степень", type: "list", options: d.degree }, { k: "title", label: "Почётное звание" },
      { k: "gender", label: "Пол", type: "select", options: [["", ""], ["м", "мужской"], ["ж", "женский"]] }, { k: "birth_date", label: "Дата рождения", type: "date" },
      { k: "hire_date", label: "Дата приёма на работу", type: "date" }, { k: "phone", label: "Телефон" }, { k: "email", label: "Эл. почта" },
      { k: "pc_skill", label: "Владение ПК", type: "list", options: ["базовое", "уверенное", "продвинутое"] }, { k: "active", label: "Работает", type: "check", def: true },
      { k: "note", label: "Примечание", type: "textarea", wide: true }];
    if (isPro()) { await loadUnits(); FORM.splice(4, 0, { k: "chair_id", label: S.me.unit_names.chair, type: "select", options: unitOpts("chair") }); }
    var dlg = function (s) {
      var f = buildForm(visibleForm(FORM), s || {});
      var b = [{ text: "Сохранить", cls: "pri", fn: async function () { if (s) await PUT("/api/staff/" + s.id, f.values()); else await POST("/api/staff", f.values()); route(); } }];
      if (s && window.SG_EXT20_API && SG_EXT20_API.riosCard && S.me.country !== "RU") b.unshift({ text: "РИОС", fn: function () { SG_EXT20_API.riosCard("staff", s.id, s.last_name + " " + (s.first_name || "")); return false; } });
      if (s) b.push({ text: "Удалить", cls: "danger", fn: async function () { if (!confirmBox("Удалить сотрудника? Лучше снять отметку «Работает».")) return false; await DEL("/api/staff/" + s.id); route(); } });
      modal(s ? "Сотрудник" : "Новый сотрудник", f, b);
    };
    // импорт списка сотрудников из Excel / CSV (1.7.3)
    var importDlg = safe(async function () {
      var st = { file: null, prev: null };
      var info = h("div", { class: "hint" }, "Выберите файл .xlsx, .xls или .csv. Первая строка — заголовки столбцов (Фамилия, Имя, Отчество или ФИО, Должность, Предметы, Образование, Категория, Телефон и др.). Порядок столбцов любой.");
      var out = h("div");
      var upd = h("input", { type: "checkbox" });
      var updRow = h("label", { style: { display: "none", margin: "8px 0" } }, upd, " Дополнить данными из файла тех, кто уже есть в списке (поиск по ФИО; пустые ячейки данные не стирают)");
      var fileBtn = h("button", { onclick: safe(async function () {
        var fs = await pickFile(".xlsx,.xls,.csv,.txt");
        if (!fs.length) return;
        st.file = { filename: fs[0].name, data: await fileToB64(fs[0]) };
        fileName.textContent = fs[0].name;
        var r = await POST("/api/staff/import", st.file);
        st.prev = r;
        out.innerHTML = "";
        var c = r.counts;
        out.appendChild(h("div", { style: { margin: "10px 0", display: "flex", gap: "8px", flexWrap: "wrap" } },
          h("span", { class: "pill" }, "Новых: " + c["new"]), h("span", { class: "pill" }, "Уже есть: " + c.exists),
          h("span", { class: "pill" }, "Повторы в файле: " + c.dup), h("span", { class: "pill" }, "С ошибками: " + c.error)));
        updRow.style.display = c.exists ? "block" : "none";
        if (!r.header) out.appendChild(h("div", { class: "hint" }, "Заголовки столбцов не найдены: список прочитан как «ФИО; Должность; Предметы». Лучше добавьте первую строку с заголовками или скачайте шаблон."));
        var LBL = { "new": "будет добавлен", exists: "уже есть", dup: "повтор — пропущен", error: "ошибка" };
        out.appendChild(h("div", { class: "tw", style: { maxHeight: "340px", overflow: "auto" } }, h("table", { class: "t" },
          h("thead", null, h("tr", null, ["Стр.", "ФИО", "Должность", "Предметы", "Результат"].map(function (x) { return h("th", null, x); }))),
          h("tbody", null, r.rows.map(function (it) {
            var rec = it.rec;
            return h("tr", { class: it.status === "new" ? "" : "muted" }, h("td", { class: "n" }, it.line),
              h("td", null, [rec.last_name, rec.first_name, rec.middle_name].filter(Boolean).join(" ")),
              h("td", null, rec.position || ""), h("td", null, rec.subjects_text || ""),
              h("td", null, LBL[it.status] + (it.msg && it.status !== "exists" ? " (" + it.msg + ")" : ""),
                it.warns && it.warns.length ? h("div", { class: "hint" }, it.warns.join("; ")) : null));
          })))));
        if (r.total > r.rows.length) out.appendChild(h("div", { class: "hint" }, "Показаны первые " + r.rows.length + " из " + r.total + " строк."));
      }) }, "Выбрать файл…");
      var fileName = h("span", { class: "muted", style: { marginLeft: "8px" } }, "");
      modal("Импорт сотрудников из Excel", h("div", null, info,
        h("div", { style: { margin: "10px 0" } }, fileBtn, fileName, " ", h("a", { href: "/api/staff/import/template", style: { marginLeft: "12px" } }, "Скачать шаблон")),
        updRow, out),
        [{ text: "Импортировать", cls: "pri", fn: async function () {
          if (!st.prev) { toast("Сначала выберите файл", true); return false; }
          if (!st.prev.counts["new"] && !(upd.checked && st.prev.counts.exists)) { toast("Нет данных для добавления", true); return false; }
          var r = await POST("/api/staff/import", { filename: st.file.filename, data: st.file.data, commit: true, existing: upd.checked ? "update" : "skip" });
          toast("Добавлено: " + r.added + (r.updated ? ", обновлено: " + r.updated : "") + (r.skipped ? ", пропущено: " + r.skipped : ""));
          route();
        } }]);
    });
    head("Сотрудники", "Педагогические и иные работники", h("div", { style: { display: "flex", gap: "8px", flexWrap: "wrap" } },
      S.me.user.can_manage ? h("button", { onclick: importDlg }, "Импорт из Excel") : null,
      h("button", { class: "pri", onclick: function () { dlg(null); } }, "+ Сотрудник")));
    var rows = await GET("/api/staff");
    $main.appendChild(h("div", { class: "tw" }, h("table", { class: "t" }, h("thead", null, h("tr", null, ["ФИО", "Должность", "Предметы", "Категория", "Образование", "Стаж с", "Статус"].map(function (x) { return h("th", null, x); }))),
      h("tbody", null, rows.map(function (s) {
        return h("tr", { class: s.active ? "" : "muted" }, h("td", null, h("a", { href: "javascript:void 0", onclick: function () { dlg(s); } }, s.last_name + " " + s.first_name + " " + (s.middle_name || ""))),
          h("td", null, s.position), h("td", null, s.subjects_text), h("td", null, s.category), h("td", null, s.education), h("td", { class: "n" }, fmtDate(s.hire_date)), h("td", null, s.active ? "работает" : "уволен"));
      })))));
  };

  // ===================================================================== предметы
  var CAT_NAME = function () { return S.me.categories; };
  async function subjectDelete(s) {
    try { await DEL("/api/subjects/" + s.id); route(); }
    catch (e) {
      if (e.status === 409 && e.message.indexOf("confirm_code:") === 0) {
        var code = e.message.split(":")[1];
        var inp = h("input", { style: { fontSize: "20px", letterSpacing: "4px", textAlign: "center", width: "160px" } });
        modal("Подтверждение удаления", h("div", null,
          h("p", null, "По предмету «" + s.name + "» выставлены отметки. Чтобы удалить предмет вместе со всеми отметками, введите код:"),
          h("div", { style: { fontSize: "26px", fontWeight: "700", letterSpacing: "6px", textAlign: "center", margin: "10px 0" } }, code),
          field("Код подтверждения", inp)),
          [{ text: "Удалить", cls: "danger", fn: async function () {
            if (inp.value.trim() !== code) { toast("Код введён неверно", true); return false; }
            await api("DELETE", "/api/subjects/" + s.id + "?code=" + code); route();
          } }]);
        setTimeout(function () { inp.focus(); }, 50);
      } else throw e;
    }
  }
  ROUTES.subjects = async function () {
    var catOpts = Object.keys(CAT_NAME()).map(function (k) { return [k, CAT_NAME()[k]]; });
    var have = {};
    (await GET("/api/subjects")).forEach(function (x) { have[(x.name || "").toLowerCase()] = 1; });
    var refNames = (S.me.dicts.subjects || []).filter(function (n) { return !have[n.toLowerCase()]; });
    var FORM = [{ k: "name", label: "Название", wide: true, type: "list", options: refNames }, { k: "short", label: "Сокращение (для ведомости)" }, { k: "sort", label: "Порядок", type: "number" },
      { k: "category", label: "Категория", type: "select", options: catOpts },
      { k: "eval_type", label: "Оценивание", type: "select", options: [["points", scaleMax() + " баллов"], ["pass", "зачёт"], ["none", "без отметок"], ["attend", "только посещение (н / выб)"]] },
      { k: "active", label: "Активен", type: "check", def: true }];
    var dlg = function (s) {
      var f = buildForm(FORM, s || { sort: 500, eval_type: "points", category: "subject" });
      var b = [{ text: "Сохранить", cls: "pri", fn: async function () {
        var v = f.values();
        var r = s ? await PUT("/api/subjects/" + s.id, v) : await POST("/api/subjects", v);
        if (r && r.in_refs === false) toast("«" + v.name + "»: нет в справочнике. Предмет сохранён.");
        route();
      } }];
      if (s) b.push({ text: "Удалить", cls: "danger", fn: async function () { await subjectDelete(s); return false; } });
      modal(s ? "Предмет" : "Новый предмет", h("div", null, f,
        h("div", { class: "hint" }, "Факультатив (ФЗ) и объединение по интересам (ОпИ) — только учёт посещения (н / выбыл), в отметки и отчёты успеваемости не входят, занятия можно проводить в каникулы.")), b);
    };
    head("Учебные предметы, факультативы и объединения", "Категории: учебные предметы, ФЗ, ОпИ", h("button", { class: "pri", onclick: function () { dlg(null); } }, "+ Предмет"));
    var rows = await GET("/api/subjects");
    var loose = rows.filter(function (x) { return !x.in_refs && x.active; });
    if (loose.length && S.me.user.can_manage) $main.appendChild(h("div", { class: "upd-banner" }, SG.ico("book-bookmark", "mr"),
      "Предметов, которых нет в справочнике: " + loose.length + ". Название не менялось, на работу программы это не влияет. ",
      h("a", { href: "#", onclick: safe(async function (e) { e.preventDefault(); await bindDialog(); }) }, "Привязать к справочнику")));
    async function bindDialog() {
      var un = (await GET("/api/subjects/unbound")).subjects;
      var all = (S.me.dicts.subjects || []);
      var dl = h("datalist", { id: "dl-bind" }, all.map(function (o) { return h("option", { value: o }); }));
      var inputs = un.map(function (x) { return h("input", { list: "dl-bind", placeholder: "Пункт справочника" }); });
      modal("Привязка предметов к справочнику", h("div", null, dl,
        h("div", { class: "hint" }, "Выберите пункт справочника для предмета; название предмета не изменится. Пустое поле — оставить без привязки."),
        un.map(function (x, i) { return h("div", { class: "form" }, field(x.name, inputs[i], "wide")); })),
        [{ text: "Привязать", cls: "pri", fn: safe(async function () {
          var n = 0;
          for (var i = 0; i < un.length; i++) {
            var nm = (inputs[i].value || "").trim();
            if (!nm) continue;
            await PUT("/api/subjects/" + un[i].id + "/bind", { name: nm }); n++;
          }
          toast("Привязано: " + n); route();
        }) }]);
    }
    $main.appendChild(h("div", { class: "tw" }, h("table", { class: "t" }, h("thead", null, h("tr", null, ["№", "Название", "Сокр.", "Категория", "Оценивание", "Статус"].map(function (x) { return h("th", null, x); }))),
      h("tbody", null, rows.map(function (s, i) {
        return h("tr", { class: s.active ? "" : "muted" }, h("td", { class: "n" }, i + 1), h("td", null, h("a", { href: "javascript:void 0", onclick: function () { dlg(s); } }, s.name)), h("td", null, s.short),
          h("td", null, CAT_NAME()[s.category] || "—"),
          h("td", null, { points: scaleMax() + " баллов", pass: "зачёт", none: "без отметок", attend: "посещение" }[s.eval_type]), h("td", null, s.active ? (s.in_refs ? "" : "нет в справочнике") : "не используется"));
      })))));
  };

  // ===================================================================== паспорт учреждения
  ROUTES.school = async function () {
    var r = await GET("/api/school");
    var can = S.me.user.can_manage;
    head(deptMode() ? "Сведения об отделе (управлении) образования" : "Паспорт учреждения образования", null, can ? h("button", { class: "pri", onclick: safe(async function () {
      var v = {}; Array.prototype.forEach.call($main.querySelectorAll("[data-k]"), function (i) { v[i.getAttribute("data-k")] = i.value; });
      await PUT("/api/school", v); S.me.school = v; toast("Сохранено");
    }) }, "Сохранить") : null);
    r.fields.forEach(function (g) {
      $main.appendChild(h("div", { class: "card" }, h("h2", { style: { marginTop: 0 } }, g[0]), h("div", { class: "form" }, g[1].map(function (k) {
        var dl = { "Тип": "inst_type", "Вид": "inst_kind", "Язык обучения и воспитания": "ilang" }[k];
        var inp = h("input", { "data-k": k, value: r.school[k] || "", disabled: !can });
        if (k === "Виды оборудования" && can && (S.me.dicts.equipment || []).length) {
          var eadd = sel([["", "+ из справочника…"]].concat(S.me.dicts.equipment.map(function (o) { return [o, o]; })), "", { style: { maxWidth: "190px" } });
          eadd.onchange = function () {
            if (!eadd.value) return;
            var cur = inp.value.trim().replace(/[;,\s]+$/, "");
            if (("; " + cur.toLowerCase() + ";").indexOf("; " + eadd.value.toLowerCase() + ";") < 0) inp.value = cur ? cur + "; " + eadd.value : eadd.value;
            eadd.value = "";
          };
          return field(k, h("div", { style: { display: "flex", gap: "6px" } }, inp, eadd));
        }
        if (!dl || !(S.me.dicts[dl] || []).length) return field(k, inp);
        inp.setAttribute("list", "dl-school-" + dl);
        return h("span", { style: { display: "contents" } }, field(k, inp), h("datalist", { id: "dl-school-" + dl }, S.me.dicts[dl].map(function (o) { return h("option", { value: o }); })));
      }))));
    });
  };

  // ===================================================================== учебный год
  ROUTES.years = async function () {
    head("Учебный год", "Учебные годы, сроки четвертей, закрытие периодов, перевод учащихся");
    var ys = await GET("/api/years");
    var ny = h("input", { type: "number", value: new Date().getMonth() >= 7 ? new Date().getFullYear() : new Date().getFullYear() - 1, style: { width: "90px" } });
    var sc = sel([["quarters", "четверти"], ["halves", "полугодия"]], isPro() ? "halves" : "quarters");
    $main.appendChild(h("div", { class: "card" }, h("div", { class: "bar" }, h("b", null, "Новый учебный год, начиная с"), ny, sc,
      h("button", { class: "pri", onclick: safe(async function () { await POST("/api/years", { start_year: ny.value, scheme: sc.value }); S.me = await GET("/api/me"); S.year = S.year || S.me.current_year; renderShell(); route(); }) }, "Создать"))));
    ys.forEach(function (y) {
      var rows = y.periods.map(function (p) {
        var a = h("input", { type: "date", value: p.start_date || "" }), b = h("input", { type: "date", value: p.end_date || "" });
        var lk = h("input", { type: "checkbox", checked: !!p.locked });
        var save = safe(async function () { await PUT("/api/periods/" + p.id, { start_date: a.value, end_date: b.value, locked: lk.checked }); toast("Сохранено"); });
        a.onchange = save; b.onchange = save; lk.onchange = save;
        var dated = /^[qh]\d$/.test(p.kind);
        return h("tr", null, h("td", null, p.name), h("td", null, dated ? a : ""), h("td", null, dated ? b : ""), h("td", null, h("label", null, lk, " закрыт для изменений")));
      });
      var others = ys.filter(function (x) { return x.id !== y.id; });
      var tgt = sel(others.map(function (x) { return [x.id, x.name]; }), others[0] && others[0].id);
      $main.appendChild(h("div", { class: "card" },
        h("div", { class: "bar" }, h("h2", { style: { margin: 0 } }, y.name + " учебный год"), y.is_current ? h("span", { class: "pill" }, "текущий") : h("button", { class: "sm", onclick: safe(async function () { await POST("/api/years/" + y.id + "/current"); S.me = await GET("/api/me"); S.year = S.me.current_year; renderShell(); route(); }) }, "Сделать текущим"), h("span", { class: "muted" }, y.scheme === "halves" ? "полугодия" : "четверти")),
        h("table", { class: "t", style: { maxWidth: "720px" } }, h("thead", null, h("tr", null, ["Период", "Начало", "Окончание", "Блокировка"].map(function (x) { return h("th", null, x); }))), h("tbody", null, rows)),
        others.length ? h("div", { class: "bar", style: { marginTop: "12px" } }, h("span", null, "Перевести учащихся в"), tgt,
          h("button", { onclick: safe(async function () {
            if (!confirmBox("Создать классы и перевести учащихся из " + y.name + " в " + tgt.options[tgt.selectedIndex].text + "? Учащиеся с итогом «оставлен на повторное обучение» останутся в той же параллели, выпускники и выбывшие не переводятся.")) return;
            var r = await POST("/api/years/" + y.id + "/promote", { target_year_id: tgt.value }); toast("Создано классов: " + r.classes + ", переведено учащихся: " + r.students);
          }) }, "Перевод учащихся")) : null));
    });
    $main.appendChild(h("div", { class: "hint" }, "Сроки четвертей устанавливаются ежегодно Министерством образования — проверьте даты. Закрытый период нельзя изменить никому, кроме администратора."));
  };

  // ===================================================================== администрирование
  // ---------------------------------------------------------------- импорт из «Старт ШКОЛА»
  /* ---------------- связь с программой тестирования SchoolTest ---------------- */
  async function schoolTestLink() {
    var st = await GET("/api/schooltest/settings");
    var on = h("input", { type: "checkbox", checked: st.enabled });
    var key = h("input", { type: "text", readonly: true, value: st.key || "", style: { width: "260px", fontFamily: "Consolas,monospace" } });
    var addr = location.protocol + "//" + (/^(127\.|localhost)/.test(location.hostname) ? "IP-адрес-этого-компьютера:" + (location.port || 80) : location.host);
    $main.appendChild(h("div", { class: "card" }, h("h2", { style: { marginTop: 0 } }, "Связь по сети"),
      h("p", null, "SchoolTest — программа тестирования учащихся в локальной сети. При включённой связи SchoolTest получает списки классов и учащихся и записывает отметки за тесты в журнал (урок с видом работы «тест» на дату теста)."),
      h("label", { style: { display: "block", margin: "8px 0" } }, on, " Разрешить SchoolTest подключаться к SchoolGrade"),
      h("div", { class: "bar" }, field("Ключ доступа", key),
        h("button", { onclick: safe(async function () { key.select(); try { document.execCommand("copy"); toast("Ключ скопирован"); } catch (e) {} }) }, "Копировать"),
        h("button", { onclick: safe(async function () {
          if (st.key && !confirmBox("Создать новый ключ? SchoolTest со старым ключом перестанет подключаться.")) return;
          st = await PUT("/api/schooltest/settings", { new_key: true }); key.value = st.key; toast("Новый ключ создан");
        }) }, "Новый ключ")),
      h("div", { class: "hint" }, "В SchoolTest: «Настройки» → «Связь с SchoolGrade» — адрес ", h("b", null, addr), " и этот ключ."),
      h("div", { class: "bar", style: { marginTop: "8px" } }, h("button", { class: "pri", onclick: safe(async function () {
        st = await PUT("/api/schooltest/settings", { enabled: on.checked }); key.value = st.key; toast("Сохранено");
      }) }, "Сохранить"))));
    $main.appendChild(h("div", { class: "card" }, h("h2", { style: { marginTop: 0 } }, "Без сети — файлами"),
      h("p", null, "Списки классов: скачайте файл и загрузите его в SchoolTest («Классы» → «Файл SchoolGrade»). Отметки за тест: в SchoolTest скачайте файл отметок, затем в журнале нужного предмета нажмите «Отметки SchoolTest»."),
      h("button", { onclick: function () { download("/api/schooltest/classes_file"); } }, "Скачать списки классов для SchoolTest")));
  }
  async function schoolTestMarks(a, reload) {
    var fs = await pickFile(".json"); if (!fs.length) return;
    var data = await fileToB64(fs[0]);
    var P = await POST("/api/schooltest/marks_preview", { data: data });
    if (!P.class_found) { toast("Класс «" + P.class_name + "» из файла не найден в текущем учебном году", true); return; }
    if (P.class_id !== a.class_id && !confirmBox("Файл относится к классу " + P.class_name + ", а открыт журнал " + a.class_name + ". Продолжить с классом из файла?")) return;
    var opts = P.assignments.map(function (x) { return [x.id, x.subject + (x.group ? " (" + x.group + ")" : "") + (x.teacher ? " — " + x.teacher : "")]; });
    if (!opts.length) { toast("Нет предметов этого класса, в которые вы можете записать отметки", true); return; }
    var cur = P.assignments.filter(function (x) { return x.id === a.id; })[0] || P.assignments.filter(function (x) { return x.suggest; })[0] || P.assignments[0];
    var asg = sel(opts, cur.id);
    var date = h("input", { type: "date", value: P.date });
    var title = h("input", { type: "text", value: P.title, style: { width: "100%" } });
    var over = h("input", { type: "checkbox" });
    var body = h("div", null,
      h("div", { class: "form" }, field("Предмет", asg, "wide"), field("Дата", date), field("Название работы", title, "wide")),
      h("label", { style: { display: "block", margin: "6px 0" } }, over, " Заменить отметки, если они уже стоят за эту работу"),
      h("table", { class: "t", style: { marginTop: "8px" } }, h("thead", null, h("tr", null, h("th", null, "Учащийся"), h("th", null, "Отметка"))),
        h("tbody", null, P.marks.map(function (m) { return h("tr", null, h("td", null, m.name), h("td", { class: "num" }, String(m.mark))); }))));
    modal("Отметки SchoolTest: " + P.class_name, body, [{ text: "Записать в журнал", cls: "pri", fn: async function () {
      var r = await POST("/api/schooltest/marks_import", { data: data, assignment_id: +asg.value, date: date.value, title: title.value, overwrite: over.checked });
      toast("Записано отметок: " + r.saved + (r.problems.length ? ". Не записаны: " + r.problems.map(function (p) { return p.name + " (" + p.reason + ")"; }).join("; ") : ""), !!r.problems.length);
      if (reload) reload();
    } }]);
  }

  async function startSchoolImport() {
    var st = await GET("/api/import/startschool");
    var box = h("div");
    $main.appendChild(box);
    var opts = { kinds: st.kinds.map(function (k) { return k.kind; }), overwrite: false, passport: true, staff: true, create_teachers: true };
    var previewOk = false;

    function render() {
      clear(box);
      box.appendChild(h("div", { class: "card" },
        h("h2", { style: { marginTop: 0 } }, "Перенос данных из «Старт ШКОЛА»"),
        h("p", null, "Добавьте книги Excel из папки «Старт ШКОЛА»: главную книгу «Старт ШКОЛА.xls» (паспорт учреждения, классы и классные руководители, сотрудники) ",
          "и книги параллелей «Параллель_1.xls» … «Параллель_11.xls» (списки учащихся и отметки за четверти и год). Можно добавить только часть файлов."),
        h("p", { class: "hint" }, "Учащиеся сопоставляются по фамилии и имени, в том числе с небольшими опечатками. Перед импортом можно посмотреть, что изменится; ",
          "перед записью автоматически создаётся резервная копия базы. Отметки переносятся в текущий учебный год."),
        h("div", { class: "bar" },
          h("button", { class: "pri", onclick: safe(addFiles) }, "Добавить файлы…"),
          st.files.length ? h("button", { onclick: safe(async function () { await DEL("/api/import/startschool"); st.files = []; previewOk = false; render(); }) }, "Очистить список") : null),
        st.files.length ? h("table", { class: "t", style: { marginTop: "10px" } },
          h("thead", null, h("tr", null, h("th", null, "Файл"), h("th", null, "Содержимое"))),
          h("tbody", null, st.files.map(function (f) { return h("tr", null, h("td", null, f.file), h("td", null, f.text)); })))
          : h("div", { class: "muted", style: { marginTop: "8px" } }, "Файлы ещё не добавлены.")));
      if (!st.files.length) return;
      var kindBoxes = st.kinds.map(function (k) {
        var cb = h("input", { type: "checkbox" }); cb.checked = opts.kinds.indexOf(k.kind) >= 0;
        cb.onchange = function () { opts.kinds = st.kinds.filter(function (x, i) { return kindBoxes[i].querySelector("input").checked; }).map(function (x) { return x.kind; }); previewOk = false; renderResult(null); };
        return h("label", { class: "chk" }, cb, " " + k.name);
      });
      function flag(key, text) {
        var cb = h("input", { type: "checkbox" }); cb.checked = !!opts[key];
        cb.onchange = function () { opts[key] = cb.checked; previewOk = false; renderResult(null); };
        return h("label", { class: "chk" }, cb, " " + text);
      }
      box.appendChild(h("div", { class: "card" }, h("h3", { style: { marginTop: 0 } }, "Что переносить"),
        h("div", { class: "chkrow" }, kindBoxes),
        h("div", { class: "chkrow" }, flag("overwrite", "Заменять отметки, которые в SchoolGrade уже выставлены и отличаются"),
          flag("passport", "Заполнить пустые поля паспорта учреждения"), flag("staff", "Добавить сотрудников из главной книги"),
          flag("create_teachers", "Добавлять учителей, которых нет среди сотрудников (по фамилии и инициалам)")),
        h("div", { class: "bar", style: { marginTop: "10px" } },
          h("button", { class: "pri", onclick: safe(async function () { renderResult(await POST("/api/import/startschool/preview", opts), true); }) }, "Проверить, что изменится"))));
      resBox = h("div"); box.appendChild(resBox);
    }
    var resBox = null;

    function renderResult(r, isPreview) {
      if (!resBox) return;
      clear(resBox);
      if (!r) return;
      previewOk = !!isPreview;
      var S1 = r.summary;
      var lines = [["Классы", S1.classes_new + " новых, " + S1.classes_existing + " уже есть"],
        ["Учащиеся", S1.students_new + " новых, " + S1.students_matched + " найдено по ФИО" + (S1.students_fuzzy ? ", " + S1.students_fuzzy + " — с исправлением опечаток" : "")],
        ["Сотрудники", S1.staff_new + " новых"], ["Предметы", S1.subjects_new + " новых"],
        ["Нагрузка", S1.assignments_new + " новых предметов в классах" + (S1.groups ? ", " + S1.groups + " групп по иностранному языку" : "")],
        ["Паспорт учреждения", S1.passport_fields + " полей заполнено"]];
      Object.keys(r.marks).forEach(function (k) {
        var m = r.marks[k], kn = (st.kinds.filter(function (x) { return x.kind === k; })[0] || {}).name || k;
        var parts = [m.new + " новых", m.same + " совпадают"];
        if (m.replaced) parts.push(m.replaced + " заменено");
        if (m.diff_kept) parts.push(m.diff_kept + " отличаются (оставлены)");
        if (m.locked) parts.push(m.locked + " в закрытом периоде");
        if (m.new + m.same + m.replaced + m.diff_kept + m.locked) lines.push(["Отметки: " + kn, parts.join(", ")]);
      });
      resBox.appendChild(h("div", { class: "card" },
        h("h3", { style: { marginTop: 0 } }, isPreview ? "Предварительный просмотр (база пока не изменена)" : "Импорт выполнен"),
        r.backup ? h("p", { class: "hint" }, "Резервная копия до импорта: " + r.backup + " (Администрирование → Резервные копии).") : null,
        h("table", { class: "t" }, h("tbody", null, lines.map(function (l) { return h("tr", null, h("th", { style: { textAlign: "left", width: "260px" } }, l[0]), h("td", null, l[1])); }))),
        r.warnings.length ? h("div", { class: "warnbox" }, h("b", null, "Обратите внимание"), h("ul", null, r.warnings.map(function (w) { return h("li", null, w); }))) : null,
        h("h3", null, "По классам"),
        h("table", { class: "t" }, h("thead", null, h("tr", null, ["Класс", "", "Кл. руководитель", "Учащихся в файле", "Новых", "Отметок", "Сопоставлено с исправлением"].map(function (x) { return h("th", null, x); }))),
          h("tbody", null, r.classes.map(function (c) {
            var nm = Object.keys(c.marks).reduce(function (a, k) { return a + c.marks[k]; }, 0);
            return h("tr", null, h("td", null, c.name), h("td", null, h("span", { class: "pill " + (c.status === "новый" ? "warn" : "ok") }, c.status)), h("td", null, c.teacher),
              h("td", { class: "n" }, c.students), h("td", { class: "n" }, c.new_students || ""), h("td", { class: "n" }, nm || ""), h("td", null, c.fuzzy.join("; ")));
          }))),
        r.log.length ? h("details", { style: { marginTop: "10px" } }, h("summary", null, "Подробный протокол (" + r.log.length + ")"),
          h("pre", { class: "log" }, r.log.join("\n"))) : null,
        isPreview ? h("div", { class: "bar", style: { marginTop: "12px" } }, h("button", { class: "pri", onclick: safe(async function () {
          if (!previewOk) { toast("Параметры изменились — проверьте ещё раз"); return; }
          if (!confirmBox("Выполнить импорт? Перед записью будет создана резервная копия базы.")) return;
          var res = await POST("/api/import/startschool/commit", opts);
          st.files = []; render(); renderResult(res, false); toast("Импорт выполнен");
        }) }, "Импортировать")) : null));
      resBox.scrollIntoView({ behavior: "smooth", block: "start" });
    }

    async function addFiles() {
      var fs = await pickFile(".xls", true); if (!fs.length) return;
      var prog = h("div", { class: "pill warn", style: { marginTop: "8px", display: "inline-block" } });
      box.firstChild.appendChild(prog);
      for (var i = 0; i < fs.length; i++) {
        prog.textContent = "Чтение файла " + (i + 1) + " из " + fs.length + ": " + fs[i].name + "…";
        try {
          st = Object.assign(st, await POST("/api/import/startschool/file", { filename: fs[i].name, data: await fileToB64(fs[i]) }));
        } catch (e) { toast(e.message || String(e), true); }
      }
      previewOk = false; render();
    }
    render();
  }

  // ===================================================================== справочники (2.0)
  function refsMergeDialog(list, after) {
    if (!list || !list.length) { if (after) after(); return; }
    var checks = list.map(function (m) { return h("input", { type: "checkbox", checked: true, "data-native": "1" }); });
    modal("Объединить совпадающие пункты", h("div", null,
      h("p", { class: "hint", style: { marginTop: 0 } }, "В новом выпуске общего справочника появились пункты с теми же названиями, что и ваши свои. При объединении данные переходят на общий пункт, а свой удаляется."),
      h("table", { class: "t" }, h("thead", null, h("tr", null, h("th"), h("th", null, "Список"), h("th", null, "Свой пункт"), h("th", null, "Общий пункт"), h("th", null, "Записей"))),
        h("tbody", null, list.map(function (m, i) {
          return h("tr", null, h("td", null, checks[i]), h("td", null, m.list_title), h("td", null, m.custom_name), h("td", null, m.common_name), h("td", { class: "n" }, String(m.used)));
        })))),
      [{ text: "Объединить отмеченные", cls: "pri", fn: async function () {
        for (var i = 0; i < list.length; i++) if (checks[i].checked) await POST("/api/refs/custom/" + encodeURIComponent(list[i].custom_code) + "/replace", { target: list[i].common_code });
        toast("Объединено"); if (after) after();
      } }]);
  }

  async function adminRefs(params) {
    var st = await GET("/api/refs");
    var key = params.list || (st.lists[0] && st.lists[0].key);
    var countryName = (st.countries || {})[st.country] || st.country;
    // состояние справочника и обновления
    var auto = h("input", { type: "checkbox", checked: st.auto_check });
    auto.onchange = safe(async function () { await PUT("/api/refs/settings", { auto_check: auto.checked }); toast("Сохранено"); });
    var inst = h("input", { type: "checkbox", checked: st.auto_install });
    inst.onchange = safe(async function () { await PUT("/api/refs/settings", { auto_install: inst.checked }); toast("Сохранено"); });
    var file = h("input", { type: "file", accept: ".json,application/json", style: { display: "none" } });
    file.onchange = safe(async function () {
      if (!file.files[0]) return;
      var data; try { data = JSON.parse(await file.files[0].text()); } catch (e) { throw new Error("Файл не читается как JSON"); }
      var r = await POST("/api/refs/upload", { data: data });
      toast("Справочник обновлён до выпуска " + r.version);
      refsMergeDialog(r.merge, route); if (!r.merge.length) route();
    });
    var stat = h("div", { class: "set-card" }, h("h3", null, SG.ico("book-bookmark"), "Общий справочник"),
      setRow("Действующий выпуск", (st.source === "update" ? "Обновлён администратором" : "Поставляется с программой") + (st.date ? " · от " + fmtDate(st.date) : ""), h("b", null, st.version)),
      setRow("Страна учреждения", "Показываются пункты для этой страны. Изменить: вкладка «Тип и поля»", h("span", null, countryName)),
      setRow("Проверять обновления раз в сутки", st.last_check ? "Последняя проверка: " + st.last_check + (st.last_error ? " — " + st.last_error : "") : "Нужен доступ в интернет к github.com", auto),
      setRow("Устанавливать автоматически", st.signature_check ? "Новый выпуск с подписью автора ставится сам, в журнале действий остаётся запись. Выпуск без подписи всегда ждёт вашего решения" : "В этой сборке нет ключа проверки подписи, поэтому выпуски ждут вашего решения", inst),
      setRow("Обновить сейчас", "Или загрузите файл school_refs.json, скачанный вручную", h("span", { class: "bar", style: { margin: 0, flexWrap: "nowrap" } },
        h("button", { onclick: safe(async function () {
          var r = await POST("/api/refs/check");
          toast(r.newer ? "Найден выпуск " + r.latest : "Новых выпусков нет"); route();
        }) }, SG.ico("arrows-rotate", "mr"), "Проверить"),
        h("button", { onclick: function () { file.click(); } }, SG.ico("upload", "mr"), "Файл"), file)));
    if (st.notice) $main.appendChild(h("div", { class: "upd-banner" }, SG.ico("circle-check", "mr"),
      "Справочник обновлён автоматически до выпуска " + st.notice.version + ". " +
      (st.notice.merge ? "Свои пункты, совпадающие по названию с общими: " + st.notice.merge + ". Объединять их или нет — решаете вы. " : ""),
      st.notice.merge ? h("a", { href: "#", onclick: safe(async function (e) { e.preventDefault(); var r = await GET("/api/refs/merge"); refsMergeDialog(r.merge, route); }) }, "Показать совпадения") : null, " ",
      h("a", { href: "#", onclick: safe(async function (e) { e.preventDefault(); await POST("/api/refs/notice/dismiss"); S.me = await GET("/api/me"); route(); }) }, "Понятно")));
    $main.appendChild(h("div", { class: "set-grid" }, h("div", null, stat), h("div", null,
      st.pending ? h("div", { class: "set-card upd" }, h("h3", null, SG.ico("circle-info"), "Доступно обновление справочника"),
        h("div", { class: "set-row" }, h("div", { class: "st" }, h("div", { class: "t1" }, "Выпуск " + st.pending.version + (st.pending.date ? " от " + fmtDate(st.pending.date) : "")),
          h("div", { class: "t2" }, (st.pending.signed ? "" : "Выпуск не подписан ключом автора или подпись не прошла проверку, поэтому он не установлен автоматически. Принимайте, только если файл получен из надёжного источника. ") + (st.pending.notes ? st.pending.notes.slice(0, 400) : "Свои пункты и скрытые пункты учреждения сохранятся.")))),
        h("div", { class: "bar", style: { padding: "0 16px 14px" } },
          h("button", { class: "pri", onclick: safe(async function () {
            var r = await POST("/api/refs/accept"); toast("Справочник обновлён до выпуска " + r.version);
            S.me = await GET("/api/me");
            if (r.merge.length) refsMergeDialog(r.merge, route); else route();
          }) }, SG.ico("check", "mr"), "Принять"),
          h("button", { onclick: safe(async function () { await POST("/api/refs/decline"); S.me = await GET("/api/me"); toast("Обновление отклонено"); route(); }) }, SG.ico("xmark", "mr"), "Отклонить")))
      : h("div", { class: "set-card" }, h("h3", null, SG.ico("circle-check"), "Обновлений нет"),
        h("div", { class: "set-row" }, h("div", { class: "st" }, h("div", { class: "t2" },
          "Свои пункты учреждения: " + st.custom_count + ", скрытых общих: " + st.hidden_count + ". Обновление общего справочника их не меняет.")))))));
    // списки
    if (!key) return;
    var ls = sel(st.lists.map(function (l) { return [l.key, l.title + " (" + (l.count - l.hidden + l.custom) + ")"]; }), key);
    ls.onchange = function () { params.list = ls.value; setParams(params); route(); };
    var L = await GET("/api/refs/list/" + key);
    var q = h("input", { type: "search", placeholder: "Поиск в списке", style: { width: "220px" } });
    var showHidden = h("input", { type: "checkbox" });
    var nm = h("input", { placeholder: "Название своего пункта", style: { width: "280px" } });
    var add = h("button", { class: "pri", onclick: safe(async function () {
      await POST("/api/refs/custom", { list: key, name: nm.value }); toast("Пункт добавлен"); route();
    }) }, SG.ico("plus", "mr"), "Добавить свой пункт");
    var tb = h("tbody");
    function replaceDlg(it) {
      var opts = L.items.filter(function (x) { return x.code !== it.code; }).map(function (x) { return [x.code, x.name + (x.custom ? " (свой)" : "") + (x.hidden ? " (скрыт)" : "")]; });
      var s2 = sel(opts, opts[0] && opts[0][0], { style: { width: "100%" } });
      modal("Заменить «" + it.name + "»", h("div", null,
        h("p", { class: "hint", style: { marginTop: 0 } }, "Пункт используется в " + it.used + " записях. Они перейдут на выбранный пункт, а «" + it.name + "» будет удалён."),
        field("Заменить на", s2)),
        [{ text: "Заменить и удалить", cls: "pri", fn: async function () {
          var r = await POST("/api/refs/custom/" + encodeURIComponent(it.code) + "/replace", { target: s2.value });
          toast("Перенесено записей: " + r.moved); route();
        } }]);
    }
    function draw() {
      clear(tb);
      var f = q.value.trim().toLowerCase();
      L.items.filter(function (it) { return (showHidden.checked || !it.hidden) && (!f || it.name.toLowerCase().indexOf(f) >= 0); }).forEach(function (it, i) {
        var acts = h("td", { class: "acts" });
        if (it.custom) {
          acts.appendChild(h("button", { class: "sm", onclick: function () {
            var n2 = h("input", { value: it.name, style: { width: "100%" } });
            modal("Переименовать свой пункт", h("div", null, field("Название", n2),
              h("div", { class: "hint" }, it.used ? "Название изменится и в " + it.used + " записях, где пункт выбран." : "")),
              [{ text: "Сохранить", cls: "pri", fn: async function () {
                await PUT("/api/refs/custom/" + encodeURIComponent(it.code), { name: n2.value }); toast("Сохранено"); route();
              } }]);
          } }, SG.ico("pen", "mr"), "Переименовать"));
          if (it.used) acts.appendChild(h("button", { class: "sm", onclick: function () { replaceDlg(it); } }, SG.ico("right-left", "mr"), "Заменить на…"));
          else acts.appendChild(h("button", { class: "sm danger", onclick: safe(async function () {
            if (!confirmBox("Удалить свой пункт «" + it.name + "»?")) return;
            await DEL("/api/refs/custom/" + encodeURIComponent(it.code)); toast("Удалено"); route();
          }) }, SG.ico("trash-can", "mr"), "Удалить"));
        } else {
          acts.appendChild(h("button", { class: "sm", onclick: safe(async function () {
            await PUT("/api/refs/hidden", { list: key, code: it.code, hidden: !it.hidden }); it.hidden = !it.hidden; draw();
          }) }, SG.ico(it.hidden ? "eye" : "eye-slash", "mr"), it.hidden ? "Показать" : "Скрыть"));
        }
        tb.appendChild(h("tr", { class: it.hidden ? "muted" : "" }, h("td", { class: "n" }, String(i + 1)), h("td", null, it.name, it.short ? h("span", { class: "muted" }, " · " + it.short) : null),
          h("td", null, it.custom ? h("span", { class: "pill ok" }, "свой") : h("span", { class: "muted" }, it.code)),
          h("td", null, it.hidden ? "скрыт" : (it.custom ? (L.tracked ? "записей: " + it.used : "") : "")), acts));
      });
      if (!tb.firstChild) tb.appendChild(h("tr", null, h("td", { colspan: 5, class: "muted" }, "Ничего не найдено")));
    }
    q.oninput = draw; showHidden.onchange = draw;
    $main.appendChild(h("div", { class: "card" },
      h("div", { class: "bar" }, h("b", null, "Список"), ls, q, h("label", { class: "chk-inline" }, showHidden, " показать скрытые")),
      L.description ? h("div", { class: "hint" }, L.description) : null,
      h("div", { class: "bar", style: { marginTop: "10px" } }, nm, add),
      h("div", { class: "hint" }, "Общий пункт удалить нельзя — его можно скрыть. Свой пункт можно удалить, если он нигде не используется; используемый пункт удаляется через «Заменить на…»."),
      h("table", { class: "t" }, h("thead", null, h("tr", null, h("th", { class: "n" }, "№"), h("th", null, "Название"), h("th", null, "Код"), h("th", null, "Состояние"), h("th"))), tb)));
    nm.addEventListener("keydown", function (e) { if (e.key === "Enter") add.click(); });
    draw();
  }

  ROUTES.admin = async function (params) {
    head("Администрирование");
    var tab = params.tab || "users";
    var tabs = [["users", "Пользователи", "users"], ["features", "Функции программы", "toggle-on"], ["rules", "Настройки и правила", "sliders"], ["fields", "Тип и поля", "building-columns"],
      ["refs", "Справочники", "book-bookmark"], ["transfer", "Перенос данных", "right-left"], ["startschool", "Импорт из «Старт ШКОЛА»", "upload", "startschool"], ["schooltest", "Связь с SchoolTest", "link", "schooltest"],
      ["https", "HTTPS и адрес", "certificate"], ["backup", "Резервные копии", "database"], ["audit", "Журнал действий", "clipboard-list"]];
    HOOKS.adminTabs.forEach(function (x) { if (!deptMode() || x.dept) tabs.push([x.id, x.title, x.icon]); });
    if (deptMode()) tabs = tabs.filter(function (t) { return t[0] !== "startschool"; });
    // вкладки отключённых функций не показываются (включить их снова можно во «Функциях программы»)
    tabs = tabs.filter(function (t) { return !t[3] || featOn(t[3]); });
    if (!tabs.some(function (t) { return t[0] === tab; })) tab = "users";
    $main.appendChild(h("div", { class: "tabs" }, tabs.map(function (t) {
      return h("a", { href: "javascript:void 0", class: tab === t[0] ? "on" : "", onclick: function () { params.tab = t[0]; setParams(params); route(); } }, SG.ico(t[2]), t[1]);
    })));
    if (tab === "https") { await tabHttps($main); return; }
    var hookTab = HOOKS.adminTabs.filter(function (x) { return x.id === tab; })[0];
    if (hookTab) { await hookTab.render($main, params); return; }
    if (tab === "users") {
      var users = await GET("/api/users"), staff = await GET("/api/staff");
      await loadUnits();
      var roleOpts = Object.keys(S.me.roles).map(function (k) { return [k, S.me.roles[k]]; });
      var dlg = function (u) {
        var f = buildForm([{ k: "login", label: "Логин" }, { k: "full_name", label: "Имя для отображения" }, { k: "role", label: "Роль", type: "select", options: roleOpts },
          { k: "password", label: u ? "Новый пароль (если нужно сбросить)" : "Пароль", type: "password" },
          { k: "active", label: "Активен", type: "check", def: true }], u || { role: "teacher" });
        if (u) f.querySelector("input").disabled = true;
        // 2.0: подразделение декана (факультет) и заведующего кафедрой
        var unitSel = sel([["", "—"]], u && u.unit_id), unitLbl = field("Подразделение", unitSel);
        var fillUnits = function () {
          var r = f.inputs.role.value, kind = r === "dean" ? "faculty" : r === "chair" ? "chair" : "";
          unitLbl.style.display = kind && isPro() ? "" : "none";
          var cur = unitSel.value || (u && u.unit_id) || "";
          clear(unitSel); unitOpts(kind || "faculty").forEach(function (o) { unitSel.appendChild(h("option", { value: o[0] }, o[1])); });
          unitSel.value = cur;
        };
        f.appendChild(unitLbl); f.inputs.role.addEventListener("change", fillUnits); fillUnits();
        if (!isPro()) Array.prototype.forEach.call(f.inputs.role.options, function (o) { if (o.value === "dean" || o.value === "chair") o.hidden = true; });
        var linked = (u && u.staff_ids) || [];
        var staffBox = h("div", { style: { maxHeight: "180px", overflow: "auto", border: "1px solid #ddd", borderRadius: "5px", padding: "6px", columns: "2" } },
          staff.filter(function (s) { return s.active; }).map(function (s) {
            return h("label", { style: { display: "block" } }, h("input", { type: "checkbox", value: s.id, checked: linked.indexOf(s.id) >= 0 }), " " + s.short);
          }));
        modal(u ? "Пользователь " + u.login : "Новый пользователь", h("div", null, f,
          h("div", { style: { marginTop: "8px" } }, h("b", null, "Сотрудники учётной записи"),
            h("div", { class: "hint" }, "Можно привязать нескольких — например, для общего рабочего места в учительской. По привязанным сотрудникам определяются классное руководство и преподаваемые предметы."), staffBox),
          h("div", { class: "hint" }, "При первом входе пользователь обязан сменить пароль.")),
          [{ text: "Сохранить", cls: "pri", fn: async function () {
            var v = f.values();
            v.unit_id = unitSel.value || null;
            v.staff_ids = Array.prototype.map.call(staffBox.querySelectorAll("input:checked"), function (i) { return +i.value; });
            if (u) await PUT("/api/users/" + u.id, v); else await POST("/api/users", v); route();
          } }].concat(u ? [{ text: "Удалить", cls: "danger", fn: async function () { if (!confirmBox("Удалить пользователя?")) return false; await DEL("/api/users/" + u.id); route(); } }] : []));
      };
      $main.appendChild(h("div", { class: "bar" }, h("button", { class: "pri", onclick: function () { dlg(null); } }, "+ Пользователь"),
        h("button", { onclick: function () {
          var login = h("input", { value: "uchitelskaya" }), pw = h("input", { value: "", placeholder: "задайте пароль" });
          modal("Учётная запись для учительской", h("div", null,
            h("p", null, "Общий аккаунт для одного ПК в учительской: заполняет отметки за четверть, год, экзамен и итоговые и поведение по ", h("b", null, "всем классам"), ", но не может менять списки учащихся и предметы."),
            h("div", { class: "form" }, field("Логин", login), field("Пароль", pw))),
            [{ text: "Создать", cls: "pri", fn: async function () {
              if ((pw.value || "").length < 6) { toast("Пароль не короче 6 символов", true); return false; }
              await POST("/api/users", { login: login.value, password: pw.value, full_name: "Учительская", role: "workspace" });
              toast("Создан аккаунт «Учительская»"); route();
            } }]);
        } }, "+ Аккаунт «Учительская»")));
      $main.appendChild(h("div", { class: "tw" }, h("table", { class: "t" }, h("thead", null, h("tr", null, ["Логин", "Имя", "Роль", "Сотрудники", "Статус"].map(function (x) { return h("th", null, x); }))),
        h("tbody", null, users.map(function (u) {
          var names = (u.staff_ids || []).map(function (id) { var s = staff.filter(function (x) { return x.id === id; })[0]; return s ? s.short : ""; }).filter(Boolean).join(", ");
          return h("tr", { class: u.active ? "" : "muted" }, h("td", null, h("a", { href: "javascript:void 0", onclick: function () { dlg(u); } }, u.login)), h("td", null, u.full_name), h("td", null, S.me.roles[u.role]), h("td", null, names),
            h("td", null, (u.active ? "активен" : "отключён") + (u.must_change ? " · ждёт смены пароля" : "")));
        })))));
      $main.appendChild(h("div", { class: "hint" }, "Роли: администратор — всё; директор/заместитель — все данные, отчёты, закрытие периодов; учительская (общий доступ) — отметки за периоды и поведение по всем классам, без изменения списков и предметов; классный руководитель — свой класс и свои предметы; учитель — свои журналы; только просмотр — отчёты."));
    } else if (tab === "features") {
      var FL = S.me.feature_list || [];
      var st = Object.assign({}, S.me.features);
      var GI = { "Работа": "briefcase", "Анализ": "chart-column", "Администрирование": "gears" };
      var groups = {}, cards = [];
      FL.forEach(function (f) { (groups[f.group] = groups[f.group] || []).push(f); });
      Object.keys(groups).forEach(function (g) {
        cards.push(setCard(GI[g] || "toggle-on", g, groups[g].map(function (f) {
          var c = h("input", { type: "checkbox", checked: st[f.key] !== false });
          c.onchange = function () { st[f.key] = c.checked; };
          return setRow(f.name, f.key === "journal" ? "Без журнала программа работает в режиме «только ведомости»" : null, c);
        })));
      });
      var upd = h("input", { type: "checkbox" });
      try { var U0 = await GET("/api/update_check"); upd.checked = U0.enabled !== false; } catch (e) { upd.checked = true; }
      cards.push(setCard("arrows-rotate", "Обновления", [setRow("Проверять наличие новой версии", "Нужен доступ в интернет; данные учреждения не передаются", upd)]));
      var half = Math.ceil(cards.length / 2);
      $main.appendChild(h("p", { class: "hint", style: { marginTop: 0 } }, "Выключите функции, которыми учреждение не пользуется: пункт исчезнет из меню у всех пользователей, а сама функция будет закрыта. Данные не удаляются — при повторном включении всё вернётся."));
      $main.appendChild(h("div", { class: "set-grid" }, h("div", null, cards.slice(0, 1)), h("div", null, cards.slice(1))));
      $main.appendChild(h("div", { class: "bar" }, h("button", { class: "pri", onclick: safe(async function () {
        S.me.features = await PUT("/api/features", st);
        await PUT("/api/update_check", { enabled: upd.checked });
        toast("Сохранено"); renderShell(); route();
      }) }, SG.ico("floppy-disk", "mr"), "Сохранить")));
    } else if (tab === "fields") {
      (function () {
        var cs = sel([["BY", "Беларусь"], ["RU", "Россия"]], S.me.country || "BY");
        $main.appendChild(h("div", { class: "card" }, h("h2", { style: { marginTop: 0 } }, "Страна"),
          h("div", { class: "bar" }, cs, h("button", { class: "pri", onclick: safe(async function () {
            await PUT("/api/country", { country: cs.value }); S.me = await GET("/api/me"); toast("Сохранено");
            if (window.I18N && I18N.setTerms && I18N.setTerms(S.me.terms)) return;
            renderShell(); route();
          }) }, "Сохранить страну")),
          h("div", { class: "hint" }, "От страны зависят списки справочников (типы учреждений, формы обучения, предметы) и формы отчётов.")));
      })();
      $main.appendChild(h("div", { class: "card" }, h("h2", { style: { marginTop: 0 } }, "Тип организации"),
        h("div", { class: "bar" },
          (function () { var s = sel(S.me.org_types.map(function (o) { return [o.code, o.name]; }), S.me.org_type);
            return h("span", null, s, " ", h("button", { class: "pri", onclick: safe(async function () {
              if (!confirmBox("Изменить тип организации на «" + s.options[s.selectedIndex].text + "»?")) return;
              await PUT("/api/org_type", { org_type: s.value }); S.me = await GET("/api/me");
              if (window.I18N && I18N.setTerms && I18N.setTerms(S.me.terms)) return;
              renderShell(); route();
            }) }, "Сохранить тип")); })()),
        h("div", { class: "hint" }, "От типа зависит набор предметов типового плана и, для отдела образования, особый режим (только своды по школам). Колледж и ВУЗ меняют термины (группа, курс, преподаватель, куратор, семестр) и добавляют факультеты, кафедры и сессию.")));
      (function () {
        var sw = S.me.student_words || {}, ws = sel(Object.keys(sw).map(function (k) { return [k, sw[k]]; }), S.me.student_word || "auto");
        $main.appendChild(h("div", { class: "card" }, h("h2", { style: { marginTop: 0 } }, "Как называть обучающихся"),
          h("div", { class: "bar" }, ws, h("button", { class: "pri", onclick: safe(async function () {
            await PUT("/api/student_word", { word: ws.value }); S.me = await GET("/api/me"); toast("Сохранено");
            if (window.I18N && I18N.setTerms && I18N.setTerms(S.me.terms)) return;
            renderShell(); route();
          }) }, "Сохранить")),
          h("div", { class: "hint" }, "По виду учреждения: школа и колледж в Беларуси — «учащиеся», ВУЗ и учреждения России — «студенты». Название меняется во всём интерфейсе; введённые данные не меняются.")));
      })();
      var hf = S.me.hidden_fields, labels = fieldLabels();
      function hideCard(table, title) {
        var box = h("div", { style: { columns: "3" } }, S.me.hideable[table].map(function (fk) {
          return h("label", { style: { display: "block" } }, h("input", { type: "checkbox", value: fk, checked: hf[table].indexOf(fk) >= 0 }), " " + (labels[fk] || fk));
        }));
        return h("div", { class: "card" }, h("h3", { style: { marginTop: 0 } }, title), box,
          h("div", { class: "bar", style: { marginTop: "8px" } }, h("button", { class: "pri", onclick: safe(async function () {
            var sel2 = Array.prototype.map.call(box.querySelectorAll("input:checked"), function (i) { return i.value; });
            var payload = {}; payload[table] = sel2;
            S.me.hidden_fields = await PUT("/api/hidden_fields", payload); toast("Сохранено");
          }) }, "Сохранить")));
      }
      $main.appendChild(h("div", { class: "card" }, h("h2", { style: { marginTop: 0 } }, "Скрытие ненужных полей"),
        h("div", { class: "hint" }, "Отмеченные поля убираются из карточек учащихся и сотрудников: их не видят и не заполняют другие пользователи. Фамилия скрыта быть не может.")));
      $main.appendChild(hideCard("students", "Поля учащихся"));
      $main.appendChild(hideCard("staff", "Поля сотрудников"));
    } else if (tab === "refs") {
      await adminRefs(params);
    } else if (tab === "startschool") {
      await startSchoolImport();
    } else if (tab === "schooltest") {
      await schoolTestLink();
    } else if (tab === "transfer") {
      $main.appendChild(h("div", { class: "card" }, h("h2", { style: { marginTop: 0 } }, "Перенос всех настроек и оценок на другой сервер"),
        h("p", null, "Экспорт — один файл .sgdb со всеми данными (пароли — необратимый хэш, персональные данные зашифрованы). Импорт заменяет текущую базу (перед этим создаётся резервная копия)."),
        h("div", { class: "bar" },
          h("button", { class: "pri", onclick: function () { download("/api/export/full"); } }, "Экспорт всех данных (.sgdb)"),
          h("button", { onclick: safe(async function () {
            var fs = await pickFile(".sgdb,.db"); if (!fs.length) return;
            if (!confirmBox("Импортировать данные из файла " + fs[0].name + "? Текущая база будет заменена.")) return;
            await POST("/api/backups/restore", { data: await fileToB64(fs[0]) }); toast("Данные импортированы"); boot();
          }) }, "Импорт данных…")),
        h("div", { class: "hint" }, "Файл .sgdb читается только программой SchoolGrade той же или новой версии.")));
    } else if (tab === "rules") {
      var on = journalOn();
      var r = S.me.rules;
      var f = buildForm([{ k: "grade_scale", label: "Система оценивания", type: "select", options: [[10, "10-балльная (Беларусь)"], [5, "5-балльная (Россия)"]] },
        { k: "min_marks_quarter", label: "Минимум текущих отметок", type: "number" },
        { k: "min_marks_quarter_1h", label: "…если предмет 1 час в неделю", type: "number" },
        { k: "kz_min_point", label: "«Качество знаний»", type: "number" },
        { k: "unexcused_na_as_zero", label: "н/а без уважительной причины = 0", type: "check" },
        { k: "show_left_students", label: "Выбывшие в журналах", type: "check" },
        { k: "pc_numbers", label: "Номера ПК учащихся", type: "check", def: true }], r);
      var I = f.inputs;
      var modeBtn = h("button", { class: on ? "" : "pri", onclick: safe(async function () {
        var msg = on ? "Отключить электронный журнал? Учителя будут вводить только отметки за четверти, год, экзамен и итоговые в ведомостях. Уже введённые уроки и текущие отметки сохранятся и вернутся при повторном включении."
          : "Включить электронный журнал (уроки, текущие отметки, пропуски)?";
        if (!confirmBox(msg)) return;
        S.me.features = await PUT("/api/features", { journal: !on }); renderShell(); route();
      }) }, on ? "Только ведомости" : "Включить журнал");
      var save = safe(async function () {
        var rv = f.values(); rv.grade_scale = Number(rv.grade_scale);
        await PUT("/api/rules", rv); S.me = await GET("/api/me"); toast("Сохранено"); route();
      });
      $main.appendChild(h("div", { class: "set-grid" },
        h("div", null,
          setCard("book-open", "Режим работы", [
            setRow(on ? "Электронный журнал включён" : "Только ведомости (журнал отключён)",
              "В режиме «только ведомости» скрыты журнал, ввод уроков и текущих отметок, отчёт о пропусках. Ведомости, отметки по предметам, поведение, отчёты и выгрузка в отдел образования работают как обычно.", modeBtn)]),
          setCard("scale-balanced", "Отметки", [
            setRow("Система оценивания", "Переключайте до начала учебного года: существующие отметки не пересчитываются", I.grade_scale),
            setRow("Минимум текущих отметок за четверть", "Меньше — отметка за четверть не выставляется", I.min_marks_quarter),
            setRow("…если предмет 1 час в неделю", null, I.min_marks_quarter_1h),
            setRow("«Качество знаний»: отметки не ниже", "Балл, начиная с которого отметка считается качественной", I.kz_min_point),
            setRow("н/а без уважительной причины = 0", "При расчёте годовой отметки", I.unexcused_na_as_zero)])),
        h("div", null,
          setCard("book", "Журналы", [
            setRow("Показывать выбывших учащихся", "Серым, без возможности ввода отметок", I.show_left_students),
            setRow("Учёт номеров ПК учащихся", "Рассадка в компьютерных классах и столбец «ПК» в журнале", I.pc_numbers)]),
          h("div", { class: "hint", style: { margin: "0 4px 14px" } }, "Значения по умолчанию соответствуют Правилам проведения аттестации учащихся при освоении содержания образовательных программ общего среднего образования (постановление Министерства образования РБ от 11.07.2022 № 184 с изменениями). ",
            (scaleMax() === 5 ? "СОУ рассчитывается по весам: 5–100%, 4–64%, 3–36%, 2–16%, 1–7%." : "СОУ рассчитывается по весам: 10–100%, 9–96%, 8–90%, 7–74%, 6–55%, 5–45%, 4–40%, 3–32%, 2–20%, 1–12%.")),
          h("div", { class: "bar" }, h("button", { class: "pri", onclick: save }, SG.ico("floppy-disk", "mr"), "Сохранить")))));
    } else if (tab === "backup") {
      var list = await GET("/api/backups");
      $main.appendChild(h("div", { class: "bar" }, h("button", { class: "pri", onclick: safe(async function () { var b = await POST("/api/backups"); toast("Создана копия " + b.name); route(); }) }, "Создать резервную копию"),
        h("button", { onclick: safe(async function () {
          var fs = await pickFile(".db"); if (!fs.length) return;
          if (!confirmBox("Восстановить базу из файла " + fs[0].name + "? Текущие данные будут заменены (перед этим создаётся копия).")) return;
          await POST("/api/backups/restore", { data: await fileToB64(fs[0]) }); toast("База восстановлена"); boot();
        }) }, "Восстановить из файла…"),
        h("button", { onclick: safe(async function () { if (!confirmBox("Загрузить вымышленные демонстрационные данные?")) return; await POST("/api/demo"); toast("Демо-данные загружены"); boot(); }) }, "Загрузить демо-данные")));
      $main.appendChild(h("div", { class: "tw" }, h("table", { class: "t" }, h("thead", null, h("tr", null, ["Файл", "Дата", "Размер", ""].map(function (x) { return h("th", null, x); }))),
        h("tbody", null, list.map(function (b) {
          return h("tr", null, h("td", null, b.name), h("td", null, b.mtime), h("td", { class: "n" }, Math.round(b.size / 1024) + " КБ"),
            h("td", null, h("button", { class: "sm", onclick: function () { download("/api/backups/download", { name: b.name }); } }, "Скачать"), " ",
              h("button", { class: "sm danger", onclick: safe(async function () { if (!confirmBox("Восстановить базу из " + b.name + "? Текущие данные будут заменены.")) return; await POST("/api/backups/restore", { name: b.name }); toast("База восстановлена"); boot(); }) }, "Восстановить")));
        })))));
      $main.appendChild(h("div", { class: "hint" }, "Автоматическая копия создаётся раз в сутки (хранятся последние 30). Регулярно копируйте папку backup на внешний носитель."));
    } else {
      var rows = await GET("/api/audit", { limit: 500 });
      $main.appendChild(h("div", { class: "bar" }, h("button", { onclick: function () { download("/api/audit", { format: "xlsx", limit: 5000 }); } }, "Выгрузить в Excel")));
      $main.appendChild(h("div", { class: "tw" }, h("table", { class: "t" }, h("thead", null, h("tr", null, ["Дата и время", "Пользователь", "IP", "Действие", "Подробности"].map(function (x) { return h("th", null, x); }))),
        h("tbody", null, rows.map(function (r) { return h("tr", null, h("td", null, r.ts), h("td", null, r.login), h("td", null, r.ip), h("td", null, r.action), h("td", { style: { maxWidth: "520px", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }, title: r.details }, r.details)); })))));
    }
  };
  function translit(s) {
    var m = { а: "a", б: "b", в: "v", г: "g", д: "d", е: "e", ё: "e", ж: "zh", з: "z", и: "i", й: "y", к: "k", л: "l", м: "m", н: "n", о: "o", п: "p", р: "r", с: "s", т: "t", у: "u", ф: "f", х: "h", ц: "ts", ч: "ch", ш: "sh", щ: "sch", ъ: "", ы: "y", ь: "", э: "e", ю: "yu", я: "ya", і: "i", ў: "u" };
    return s.toLowerCase().split("").map(function (c) { return m[c] !== undefined ? m[c] : (/[a-z0-9]/.test(c) ? c : ""); }).join("");
  }
  function fieldLabels() {
    return {
      first_name: "Имя", middle_name: "Отчество", gender: "Пол", birth_date: "Дата рождения",
      personal_no: "Идентификационный номер", address: "Адрес проживания", phone: "Телефон",
      arrived_from: "Откуда прибыл", study_form: "Форма получения образования", health_group: "Группа здоровья",
      pe_group: "Группа по физкультуре", language1: "Язык обучения", foreign1: "Иностранный язык 1",
      foreign2: "Иностранный язык 2", family_type: "Семья", parents: "Законные представители",
      parents_phone: "Телефоны законных представителей", social: "Социальный статус", dev_disorder: "Нарушения развития", disability_group: "Группа инвалидности", hobbies: "Увлечения", note: "Примечание",
      position: "Должность", education: "Образование", category: "Квалификационная категория", degree: "Учёная степень",
      title: "Почётное звание", hire_date: "Дата приёма", email: "Эл. почта", pc_skill: "Владение ПК", subjects_text: "Преподаваемые предметы"
    };
  }
  function visibleForm(fields) {
    var hidden = (S.me.hidden_fields || {});
    var hs = (hidden.students || []).concat(hidden.staff || []);
    return fields.filter(function (d) { return hs.indexOf(d.k) < 0; });
  }

  // ===================================================================== о программе
  ROUTES.about = async function () {
    var a = S.me.about;
    head("О программе");
    var updBox = h("p", { class: "muted" }, "Проверка обновлений…");
    GET("/api/update_check").then(function (U) {
      clear(updBox);
      if (U.enabled === false) updBox.textContent = "Проверка обновлений отключена администратором.";
      else if (U.error) updBox.textContent = U.error + ". Установленная версия: " + U.current + ".";
      else if (U.newer) { updBox.className = "warnbox"; updBox.appendChild(h("span", null, "Доступна новая версия " + U.latest + (U.published ? " от " + fmtDate(U.published) : "") + ". ")); updBox.appendChild(h("a", { href: U.url, target: "_blank", rel: "noopener" }, "Скачать")); }
      else updBox.textContent = "Установлена последняя версия (" + U.current + ").";
    }).catch(function () { updBox.textContent = ""; });
    $main.appendChild(h("div", { class: "card about" },
      h("div", { style: { display: "flex", gap: "18px", alignItems: "center" } }, h("img", { src: "icon.svg", style: { width: "72px" } }),
        h("div", null, h("h1", null, a.name + " " + a.version), h("div", { class: "muted" }, "Учёт результатов учебной деятельности учащихся учреждений общего среднего образования Республики Беларусь"))),
      h("h3", null, "Разработчик"),
      h("p", null, a.org), h("p", null, "Разработчик: " + a.author), h("p", null, a.city_year),
      h("h3", null, "Где скачать актуальную версию"),
      h("p", null, "SchoolGrade: ", h("a", { href: "https://github.com/oo-syp/SchoolGrade/releases/latest", target: "_blank", rel: "noopener" }, "github.com/oo-syp/SchoolGrade/releases/latest")),
      h("p", null, "SchoolTest — подсистема тестирования учащихся в локальной сети (передаёт отметки в журнал SchoolGrade): ",
        h("a", { href: "https://github.com/oo-syp/SchoolTest/releases/latest", target: "_blank", rel: "noopener" }, "github.com/oo-syp/SchoolTest/releases/latest")),
      updBox,
      h("h3", null, "Нормативная основа"),
      h("p", null, "Кодекс Республики Беларусь об образовании; Правила проведения аттестации учащихся при освоении содержания образовательных программ общего среднего образования (постановление Министерства образования РБ от 11.07.2022 № 184, с изменениями); нормы оценки результатов учебной деятельности учащихся по учебным предметам; Закон Республики Беларусь «О защите персональных данных» от 07.05.2021 № 99-З."),
      h("h3", null, "Система оценивания"),
      h("p", null, scaleMax() === 5 ? "5-балльная шкала, четыре уровня: низкий (1–2), удовлетворительный (3), достаточный (4), высокий (5). Также:" : "10-балльная шкала, пять уровней: низкий (1–2), удовлетворительный (3–4), средний (5–6), достаточный (7–8), высокий (9–10). Также:",  h("span", null, " зач., незач., осв., н/а, н/и; поведение — прим., уд., неуд.")),
      h("p", { class: "muted" }, "Программа развивает идеи табличного комплекса «Старт ШКОЛА» (ИП Кудласевич В.В., 2005–2006) и не использует его код."),
      h("p", { class: "muted" }, "Значки интерфейса — Font Awesome Free 6 (fontawesome.com), лицензия CC BY 4.0.")));
  };

  // ===================================================================== 1.4: журнал ФЗ и ОпИ (по месяцам, включая каникулы)
  function yearMonths() {
    var y = S.year || {};
    var st = (y.start_date || (new Date().getFullYear() + "-09-01")).slice(0, 7);
    var out = [], yy = +st.slice(0, 4), mm = +st.slice(5, 7);
    var names = ["январь", "февраль", "март", "апрель", "май", "июнь", "июль", "август", "сентябрь", "октябрь", "ноябрь", "декабрь"];
    for (var i = 0; i < 12; i++) {
      out.push([yy + "-" + (mm < 10 ? "0" : "") + mm, names[mm - 1] + " " + yy]);
      mm++; if (mm > 12) { mm = 1; yy++; }
    }
    return out;
  }
  // создание кружка и изменение состава: учащиеся могут быть из любых классов года
  async function clubDialog(cur, done) {
    var R0 = await GET("/api/clubs/roster", { year_id: yid() });
    var subs = (await GET("/api/subjects")).filter(function (x) { return x.category === "fz" || x.category === "opi"; });
    var staff = (await GET("/api/staff")).filter(function (x) { return x.active; });
    if (!cur && !subs.length) { toast("Сначала добавьте предмет категории ФЗ или ОпИ (Данные → Предметы)"); return; }
    var chosen = {}; ((cur && cur.student_ids) || []).forEach(function (i) { chosen[i] = true; });
    var f = buildForm([{ k: "subject_id", label: "Факультатив / объединение по интересам", type: "select", options: subs.map(function (x) { return [x.id, x.name + " (" + (x.category === "fz" ? "ФЗ" : "ОпИ") + ")"]; }), wide: true },
      { k: "group_name", label: "Название группы (необязательно)" },
      { k: "teacher_id", label: "Руководитель", type: "select", options: [["", "— не назначен —"]].concat(staff.map(function (x) { return [x.id, x.short]; })) },
      { k: "hours", label: "Часов в неделю", type: "number" }], cur ? { subject_id: cur.subject_id, group_name: cur.group_name || "", teacher_id: cur.teacher_id || "", hours: cur.hours } : { hours: 1 });
    if (cur) f.inputs.subject_id.disabled = true;
    var cnt = h("b", null);
    var list = h("div", { class: "rost" });
    var qinp = h("input", { type: "search", placeholder: "Поиск по ФИО", style: { width: "100%", marginBottom: "6px" } });
    function recount() { cnt.textContent = Object.keys(chosen).filter(function (k) { return chosen[k]; }).length; }
    function draw() {
      clear(list); var q = qinp.value.trim().toLowerCase();
      R0.classes.forEach(function (c) {
        var st = c.students.filter(function (x) { return !q || x.name.toLowerCase().indexOf(q) >= 0; });
        if (!st.length) return;
        var all = h("input", { type: "checkbox" });
        all.checked = st.every(function (x) { return chosen[x.id]; });
        all.onchange = function () { st.forEach(function (x) { chosen[x.id] = all.checked; }); draw(); recount(); };
        list.appendChild(h("div", { class: "rostcls" }, h("label", null, all, " ", h("b", null, c.name + " класс"), h("span", { class: "muted" }, "  (" + st.length + ")"))));
        st.forEach(function (x) {
          var cb = h("input", { type: "checkbox" }); cb.checked = !!chosen[x.id];
          cb.onchange = function () { chosen[x.id] = cb.checked; recount(); };
          list.appendChild(h("label", { class: "rostst" }, cb, " ", x.name));
        });
      });
    }
    qinp.oninput = draw; draw(); recount();
    modal(cur ? "Состав: " + cur.subject : "Новый кружок / факультатив", h("div", null, f,
      h("div", { style: { margin: "10px 0 4px" } }, "Учащиеся из любых классов. Выбрано: ", cnt), qinp, list), [
      { text: "Сохранить", cls: "pri", fn: async function () {
        var v = f.values(), ids = Object.keys(chosen).filter(function (k) { return chosen[k]; }).map(Number);
        if (!ids.length) throw new Error("Выберите хотя бы одного учащегося");
        if (cur) await PUT("/api/assignments/" + cur.id, { group_name: v.group_name, teacher_id: v.teacher_id || null, hours: v.hours, student_ids: ids });
        else { var r = await POST("/api/clubs?year_id=" + yid(), { subject_id: v.subject_id, group_name: v.group_name, teacher_id: v.teacher_id || null, hours: v.hours, student_ids: ids, year_id: yid() }); location.hash = "#/clubs?aid=" + r.id; }
        toast("Сохранено"); done();
      } }]);
  }
  ROUTES.clubs = async function (params) {
    await loadPeriods();
    head("Журнал факультативов и объединений по интересам", "Учёт посещения по месяцам; занятия можно проводить и в каникулы");
    var all = await GET("/api/assignments", { year_id: yid() });
    var clubs = all.filter(function (a) { return a.category && a.category !== "subject"; });
    var months = yearMonths();
    var now = new Date().toISOString().slice(0, 7);
    var ms = sel(months, params.month || (months.some(function (m) { return m[0] === now; }) ? now : months[0][0]));
    var bar = h("div", { class: "bar" }, h("span", null, "Месяц:"), ms, h("span", { class: "sp" }),
      S.me.user.can_manage ? h("button", { class: "pri", onclick: safe(function () { return clubDialog(null, function () { route(); }); }) }, "Создать кружок / факультатив") : null);
    $main.appendChild(bar);
    var area = h("div");
    $main.appendChild(area);
    if (!clubs.length) { area.appendChild(h("div", { class: "card muted" }, "Факультативы и объединения по интересам не назначены (раздел «Классы и нагрузка», категории ФЗ и ОпИ).")); return; }
    var mine = S.me.user.staff_ids || [];
    clubs.sort(function (a, b) { return (mine.indexOf(b.teacher_id) >= 0) - (mine.indexOf(a.teacher_id) >= 0) || (a.category > b.category ? 1 : -1) || a.class_name.localeCompare(b.class_name, "ru"); });
    var load = safe(async function () {
      clear(area);
      params.month = ms.value; setParams(params);
      var grid = h("div", { class: "subjgrid" }, clubs.map(function (a) {
        return h("a", { href: "javascript:void 0", class: "subjcard" + (String(a.id) === String(params.aid) ? " on" : ""),
          onclick: function () { params.aid = a.id; setParams(params); load(); } },
          h("b", null, a.subject + (a.group_name ? " (" + a.group_name + ")" : "")),
          h("small", null, (a.category === "fz" ? "ФЗ" : "ОпИ") + " · " + a.class_name + " · " + (a.teacher || "—")));
      }));
      area.appendChild(h("div", { class: "card" }, grid));
      var cur = clubs.filter(function (a) { return String(a.id) === String(params.aid); })[0];
      if (cur && S.me.user.can_manage) area.appendChild(h("div", { class: "bar" }, h("button", { onclick: safe(function () { return clubDialog(cur, function () { route(); }); }) }, SG.ico("users-gear", "mr"), "Состав и руководитель: " + cur.subject)));
      if (params.aid && clubs.some(function (a) { return String(a.id) === String(params.aid); })) {
        var jarea = h("div"); area.appendChild(jarea);
        renderJournal(jarea, await GET("/api/journal/" + params.aid, { month: ms.value }), load);
      }
    });
    ms.onchange = load;
    load();
  };

  // ===================================================================== печать журнала по форме
  function printJournal(J) {
    var a = J.assignment, L = J.lessons, per = 25;
    var esc = function (t) { return String(t == null ? "" : t).replace(/[&<>"]/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]; }); };
    var title = esc(a.class_name + " класс · " + a.subject + (a.group_name ? " (" + a.group_name + ")" : "")) + " · учитель: " + esc(a.teacher || "—") +
      " · " + esc(J.period ? J.period.name : (J.month || ""));
    var html = "";
    var chunks = [];
    for (var i = 0; i < Math.max(1, L.length); i += per) chunks.push(L.slice(i, i + per));
    chunks.forEach(function (ch, pi) {
      html += "<div class='pg'><div class='ttl'>" + title + (chunks.length > 1 ? " · лист " + (pi + 1) : "") + "</div><table class='m'><tr><th class='n'>№</th><th class='nm'>Фамилия, имя</th>";
      ch.forEach(function (l) { var d = l.date.split("-"); html += "<th class='d'>" + d[2] + "<br>" + d[1] + "</th>"; });
      for (var k = ch.length; k < per; k++) html += "<th class='d'></th>";
      html += "</tr>";
      J.students.forEach(function (s, ri) {
        html += "<tr><td class='n'>" + (ri + 1) + "</td><td class='nm'>" + esc(s.name) + "</td>";
        ch.forEach(function (l) { html += "<td>" + esc(J.marks[l.id + "_" + s.id] || "") + "</td>"; });
        for (var k = ch.length; k < per; k++) html += "<td></td>";
        html += "</tr>";
      });
      html += "</table></div><div class='pg'><div class='ttl'>" + title + " · содержание</div><table class='t'><tr><th class='dt'>Дата</th><th>Тема урока</th><th class='hw'>Домашнее задание</th></tr>";
      ch.forEach(function (l) {
        html += "<tr><td>" + fmtDate(l.date) + (l.num > 1 ? " (" + l.num + ")" : "") + "</td><td>" + esc(l.topic) + (l.work_type ? " <i>[" + esc(l.work_type) + "]</i>" : "") +
          (l.sub_teacher ? " <i>(замена: " + esc(l.sub_teacher) + ")</i>" : "") + "</td><td>" + esc(l.homework) + "</td></tr>";
      });
      html += "</table></div>";
    });
    var w = window.open("", "_blank");
    if (!w) { toast("Разрешите всплывающие окна для печати", true); return; }
    w.document.write("<!DOCTYPE html><html><head><meta charset='utf-8'><title>Журнал — " + esc(a.class_name + " " + a.subject) + "</title><style>" +
      "@page{size:A4 landscape;margin:10mm}body{font:11px 'Times New Roman',serif;margin:0}.pg{page-break-after:always;padding:4mm}" +
      ".ttl{font-weight:bold;margin-bottom:4px}table{border-collapse:collapse;width:100%}th,td{border:1px solid #000;padding:1px 3px;height:15px}" +
      "th{font-size:10px}td{text-align:center}.nm{text-align:left;width:46mm;white-space:nowrap;overflow:hidden}.n{width:6mm}.d{width:7mm}" +
      ".t td{text-align:left;vertical-align:top}.dt{width:22mm}.hw{width:70mm}@media screen{.pg{border-bottom:2px dashed #999;margin-bottom:10px}}@media print{.noprint{display:none}}" +
      "</style></head><body><div style='padding:6px' class='noprint'><button onclick='window.print()'>Печать</button></div>" + html + "</body></html>");
    w.document.close();
  }

  // ===================================================================== расписание
  var WD = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб"];
  ROUTES.schedule = async function (params) {
    await loadPeriods();
    head("Расписание уроков", "Версии расписания действуют с указанной даты; поддерживаются чётная и нечётная недели");
    var tab = params.tab || "day";
    var u = S.me.user;
    var tabs = [["day", "На день"], ["grid", "Сетка класса"], ["teachers", "Учителя"], ["versions", "Версии, звонки, загрузка"], ["rooms", "Кабинеты"], ["duty", "Дежурство"]];
    if (u.can_manage) tabs.push(["asc", "Импорт aSc"], ["kiosk", "Экраны и оповещение"]);
    $main.appendChild(h("div", { class: "tabs" }, tabs.map(function (t) {
      return h("a", { href: "javascript:void 0", class: tab === t[0] ? "on" : "", onclick: function () { location.hash = "#/schedule?tab=" + t[0]; } }, t[1]);
    })));
    var L = await GET("/api/schedule", { year_id: yid() });
    var area = h("div"); $main.appendChild(area);
    if (!L.versions.length && ["versions", "rooms", "duty", "asc", "kiosk"].indexOf(tab) < 0) {
      area.appendChild(h("div", { class: "card" }, "Расписание ещё не введено. ", L.can_edit ? h("a", { href: "#/schedule?tab=versions" }, "Создайте первую версию расписания") : "Его вводит администрация."));
      return;
    }
    var bells = L.bells || {};
    var bell = function (n) { var b = bells[n]; return b ? b[0] + "–" + b[1] : ""; };
    var classes = await GET("/api/classes", { year_id: yid() });
    if (tab === "rooms") { await tabRooms(area, L); return; }
    if (tab === "duty") { await tabDuty(area, L, classes); return; }
    if (tab === "asc") { await tabAsc(area, L); return; }
    if (tab === "kiosk") { await tabKiosk(area, L, classes); return; }
    var vsel = function (val) { return sel(L.versions.map(function (v) { return [v.id, v.name + " (с " + fmtDate(v.start_date) + (v.end_date ? " по " + fmtDate(v.end_date) : "") + (v.weeks === 2 ? ", 2 недели" : "") + ")"]; }), val || L.versions[L.versions.length - 1].id); };

    if (tab === "day") {
      var date = h("input", { type: "date", value: params.date || new Date().toISOString().slice(0, 10) });
      var who = sel([["school", "Вся школа"], ["mine", "Мои уроки"]].concat(classes.map(function (c) { return ["c" + c.id, c.name + " класс"]; })), params.who || ((u.staff_ids || []).length ? "mine" : "school"));
      var res = h("div");
      await dutyBanner(area);
      if (u.can_manage) await freeRoomsWidget(area);
      area.appendChild(h("div", { class: "bar" }, date, who)); area.appendChild(res);
      var load = safe(async function () {
        params.date = date.value; params.who = who.value; setParams(params);
        var q = { date: date.value };
        if (who.value === "mine") q.staff_id = (u.staff_ids || [])[0];
        if (who.value.charAt(0) === "c") q.class_id = who.value.slice(1);
        var D = await GET("/api/schedule/day", q);
        clear(res);
        var head2 = h("div", { class: "bar" }, h("b", null, ["", "Понедельник", "Вторник", "Среда", "Четверг", "Пятница", "Суббота", "Воскресенье"][D.weekday] + ", " + fmtDate(D.date)),
          D.week ? h("span", { class: "pill" }, D.week === 1 ? "1-я (нечётная) неделя" : "2-я (чётная) неделя") : null,
          D.schedule ? h("span", { class: "muted" }, D.schedule.name) : h("span", { class: "pill warn" }, "на эту дату расписания нет"));
        res.appendChild(head2);
        if (!D.lessons.length) { res.appendChild(h("div", { class: "card muted" }, "Уроков нет.")); return; }
        if (who.value === "school") {
          var cls = []; D.lessons.forEach(function (l) { if (cls.indexOf(l.class_name) < 0) cls.push(l.class_name); });
          cls.sort(function (x, y) { return x.localeCompare(y, "ru", { numeric: true }); });
          var nums = []; D.lessons.forEach(function (l) { if (nums.indexOf(l.lesson_no) < 0) nums.push(l.lesson_no); }); nums.sort(function (x, y) { return x - y; });
          res.appendChild(h("div", { class: "card tw" }, h("table", { class: "t sched" },
            h("thead", null, h("tr", null, h("th", null, "Урок"), cls.map(function (c) { return h("th", null, c); }))),
            h("tbody", null, nums.map(function (n) {
              return h("tr", null, h("td", { class: "n" }, lessonLabel(bells, n)), cls.map(function (c) {
                var ls = D.lessons.filter(function (l) { return l.lesson_no === n && l.class_name === c; });
                return h("td", null, ls.map(function (l) {
                  return h("div", { class: l.sub_teacher ? "subcell" : "" }, h("b", null, l.subject), h("div", { class: "muted", style: { fontSize: "11px" } },
                    (l.sub_teacher ? "замена: " + l.sub_teacher : l.teacher) + (l.room ? " · каб. " + l.room : "")));
                }));
              }));
            })))));
        } else {
          res.appendChild(h("div", { class: "card" }, h("table", { class: "t" }, h("thead", null, h("tr", null, ["Урок", "Время", "Класс", "Предмет", "Учитель", "Каб.", ""].map(function (x) { return h("th", null, x); }))),
            h("tbody", null, D.lessons.map(function (l) {
              return h("tr", { class: l.sub_teacher ? "subrow" : "" }, h("td", { class: "n" }, l.lesson_no), h("td", null, bell(l.lesson_no) || (l.lesson_no + " урок")), h("td", null, l.class_name), h("td", null, l.subject),
                h("td", null, l.sub_teacher ? h("span", null, h("s", { class: "muted" }, l.teacher), " → ", h("b", null, l.sub_teacher)) : l.teacher), h("td", null, l.room),
                h("td", null, journalOn() ? h("a", { href: "#/journal?cid=" + l.class_id + "&aid=" + l.assignment_id }, "журнал") : null));
            })))));
        }
      });
      date.onchange = load; who.onchange = load; load();
    }

    if (tab === "grid") {
      var vs = vsel(params.sid);
      var cs = sel(classes.map(function (c) { return [c.id, c.name + " класс"]; }), params.cid || (u.own_classes[0] || (classes[0] && classes[0].id)));
      var wk = sel([["1", "1-я (нечётная) неделя"], ["2", "2-я (чётная) неделя"]], params.week || "1");
      var res2 = h("div");
      area.appendChild(h("div", { class: "bar" }, vs, cs, wk)); area.appendChild(res2);
      var load2 = safe(async function () {
        params.sid = vs.value; params.cid = cs.value; params.week = wk.value; setParams(params);
        var D = await GET("/api/schedule/" + vs.value + "/class/" + cs.value);
        wk.style.display = D.schedule.weeks === 2 ? "" : "none";
        var week = D.schedule.weeks === 2 ? +wk.value : 1;
        var items = D.items.slice();
        clear(res2);
        var edit = L.can_edit;
        var opts = [["", "—"]].concat(D.assignments.map(function (a) { return [a.id, (a.short || a.subject) + (a.group_name ? " (" + a.group_name + ")" : "") + (a.category !== "subject" ? (a.category === "fz" ? " · ФЗ" : " · ОпИ") : "")]; }));
        var lastBell = Object.keys(bells).reduce(function (m, k) { return Math.max(m, +k); }, 0);
        var maxN = Math.min(20, Math.max(7, items.reduce(function (m, x) { return Math.max(m, x.lesson_no); }, 0) + 1, lastBell, +params.rows || 0));
        var rdl = h("datalist", { id: "rooms-dl" }, (L.classrooms || []).map(function (r) { return h("option", { value: r.short || r.name, label: r.name + " · " + (KIND_NAMES[r.kind] || "") + (r.capacity ? " · " + r.capacity + " мест" : "") }); }));
        var roomId = function (t) { t = (t || "").trim().toLowerCase(); var f = (L.classrooms || []).filter(function (r) { return r.name.toLowerCase() === t || (r.short || "").toLowerCase() === t; })[0]; return f ? f.id : null; };
        var cellFor = function (wd, n) { return items.filter(function (x) { return x.week === week && x.weekday === wd && x.lesson_no === n; }); };
        var tb = h("tbody");
        var counts = h("div", { class: "hint" });
        var recount = function () {
          var c = {};
          items.filter(function (x) { return x.week === week; }).forEach(function (x) { c[x.assignment_id] = (c[x.assignment_id] || 0) + 1; });
          counts.textContent = "Часов в неделю по расписанию / по нагрузке: " + D.assignments.map(function (a) {
            return (a.short || a.subject) + (a.group_name ? " (" + a.group_name + ")" : "") + " " + (c[a.id] || 0) + "/" + String(a.hours).replace(".", ",");
          }).join(" · ");
        };
        for (var n = 0; n <= maxN; n++) {
          (function (n) {
            if (n === 0 && !items.some(function (x) { return x.lesson_no === 0; })) return;
            tb.appendChild(h("tr", null, h("td", { class: "n" }, lessonLabel(bells, n)), WD.map(function (_d, i) {
              var wd = i + 1;
              var cur = cellFor(wd, n);
              var td = h("td", { class: "scell" });
              var draw = function () {
                clear(td);
                cur = cellFor(wd, n);
                var row = function (it) {
                  var s1 = sel(opts, it ? it.assignment_id : "", { disabled: !edit });
                  var room = h("input", { value: it ? it.room || "" : "", placeholder: "каб.", class: "room", list: "rooms-dl", title: "Выберите кабинет из справочника или начните вводить название", disabled: !edit });
                  s1.onchange = function () {
                    if (it && !s1.value) { items.splice(items.indexOf(it), 1); }
                    else if (it) it.assignment_id = +s1.value;
                    else if (s1.value) items.push({ week: week, weekday: wd, lesson_no: n, assignment_id: +s1.value, room: room.value, room_id: roomId(room.value) });
                    dirty = true; draw(); recount();
                  };
                  room.onchange = function () { if (it) { it.room = room.value; it.room_id = roomId(room.value); dirty = true; } };
                  return h("div", { class: "srow" }, s1, room);
                };
                cur.forEach(function (it) { td.appendChild(row(it)); });
                if (!cur.length) td.appendChild(row(null));
                else if (edit) td.appendChild(h("a", { href: "javascript:void 0", class: "muted", style: { fontSize: "11px" }, title: "Второй предмет в это время (деление на группы)", onclick: function () {
                  var free = D.assignments.filter(function (a) { return !cur.some(function (x) { return x.assignment_id === a.id; }); })[0];
                  if (free) { items.push({ week: week, weekday: wd, lesson_no: n, assignment_id: free.id, room: "" }); dirty = true; draw(); recount(); }
                } }, "+ группа"));
              };
              draw();
              return td;
            })));
          })(n);
        }
        var dirty = false;
        res2.appendChild(rdl);
        if (maxN < 20) res2.appendChild(h("div", { class: "bar" }, h("button", { onclick: function () { params.rows = maxN + 3; setParams(params); load2(); } }, "Показать больше уроков (до 20)")));
        res2.appendChild(h("div", { class: "card tw" }, h("table", { class: "t sgrid" }, h("thead", null, h("tr", null, h("th", null, "№"), WD.map(function (d) { return h("th", null, d); }))), tb), counts));
        recount();
        if (D.conflicts.length) res2.appendChild(h("div", { class: "card warnbox" }, h("b", null, "Пересечения: учитель в одно время в разных классах"),
          h("ul", null, D.conflicts.map(function (c) { return h("li", null, (D.schedule.weeks === 2 ? c.week + "-я нед., " : "") + WD[c.weekday - 1] + ", " + c.lesson_no + " урок — " + c.teacher + ": " + c.classes.join(", ")); }))));
        if (edit) res2.appendChild(h("div", { class: "bar" }, h("button", { class: "pri", onclick: safe(async function () {
          var r = await PUT("/api/schedule/" + vs.value + "/class/" + cs.value, { items: items });
          toast("Расписание класса сохранено" + (r.conflicts.length ? ". Есть пересечения учителей!" : "")); load2();
        }) }, "Сохранить"), D.schedule.weeks === 2 ? h("button", { onclick: function () {
          var other = week === 1 ? 2 : 1;
          if (!confirmBox("Заменить расписание " + other + "-й недели копией " + week + "-й?")) return;
          items = items.filter(function (x) { return x.week !== other; }).concat(items.filter(function (x) { return x.week === week; }).map(function (x) { return Object.assign({}, x, { week: other }); }));
          toast("Скопировано — нажмите «Сохранить»");
        } }, "Скопировать в другую неделю") : null));
      });
      vs.onchange = load2; cs.onchange = load2; wk.onchange = load2; load2();
    }

    if (tab === "teachers") {
      var vs3 = vsel(params.sid);
      var res3 = h("div");
      area.appendChild(h("div", { class: "bar" }, vs3, h("button", { onclick: function () { printDoc(); } }, SG.ico("print", "mr"), "Печать"))); area.appendChild(res3);
      var load3 = safe(async function () {
        params.sid = vs3.value; setParams(params);
        var D = await GET("/api/schedule/" + vs3.value + "/teachers");
        clear(res3);
        var weeks = D.schedule.weeks === 2 ? [1, 2] : [1];
        var mxn = 7; D.teachers.forEach(function (t) { Object.keys(t.cells).forEach(function (k) { mxn = Math.max(mxn, +k.split("_")[2]); }); });
        var nums = []; for (var q = 1; q <= mxn; q++) nums.push(q);
        weeks.forEach(function (w) {
          res3.appendChild(h("div", { class: "card tw" }, weeks.length > 1 ? h("h3", { style: { marginTop: 0 } }, w + "-я неделя") : null,
            h("table", { class: "t tgrid" }, h("thead", null, h("tr", null, h("th", { rowspan: 2 }, "Учитель"), h("th", { rowspan: 2 }, "Ч/нед"), WD.map(function (d) { return h("th", { colspan: nums.length }, d); })),
              h("tr", null, WD.map(function () { return nums.map(function (n) { return h("th", { class: "n" }, n); }); }))),
              h("tbody", null, D.teachers.map(function (t) {
                return h("tr", null, h("td", { class: "nm" }, t.name), h("td", { class: "n" }, t.hours), WD.map(function (_d, i) {
                  return nums.map(function (n) { var c = t.cells[w + "_" + (i + 1) + "_" + n]; return h("td", { class: "n" + (c && c.length > 1 ? " conflict" : "") }, c ? c.join(",") : ""); });
                }));
              })))));
        });
      });
      vs3.onchange = load3; load3();
    }

    if (tab === "versions") {
      var card = h("div", { class: "card" }, h("h2", { style: { marginTop: 0 } }, "Версии расписания"));
      card.appendChild(L.versions.length ? h("table", { class: "t" }, h("thead", null, h("tr", null, ["Название", "Действует", "Недель", "Уроков в сетке", ""].map(function (x) { return h("th", null, x); }))),
        h("tbody", null, L.versions.map(function (v) {
          return h("tr", null, h("td", null, v.name), h("td", null, "с " + fmtDate(v.start_date) + (v.end_date ? " по " + fmtDate(v.end_date) : "")), h("td", { class: "n" }, v.weeks), h("td", { class: "n" }, v.items),
            h("td", null, L.can_edit ? [
              h("button", { onclick: function () { location.hash = "#/schedule?tab=grid&sid=" + v.id; } }, "Сетка"), " ",
              h("button", { onclick: function () {
                var f = buildForm([{ k: "name", label: "Название", wide: true }, { k: "start_date", label: "Действует с", type: "date" },
                  { k: "weeks", label: "Чередование", type: "select", options: [[1, "одна неделя"], [2, "две недели (нечётная / чётная)"]] }], { name: v.name, start_date: v.start_date, weeks: v.weeks });
                modal("Версия расписания", h("div", null, f, h("div", { class: "hint" }, "Можно указать любую дату начала, в том числе прошедшую (например, 1 сентября): расписание применится к уже прошедшим дням — по нему можно создать уроки в журнале по КТП и увидеть расписание за прошлые даты.")),
                  [{ text: "Сохранить", cls: "pri", fn: async function () { await PUT("/api/schedule/" + v.id, f.values()); toast("Сохранено"); route(); } }]);
              } }, "Изменить"), " ",
              h("button", { onclick: safe(async function () { await importSched(v); }) }, "Загрузить из Excel"), " ",
              h("button", { class: "danger", onclick: safe(async function () { if (!confirmBox("Удалить версию «" + v.name + "»?")) return; await DEL("/api/schedule/" + v.id); route(); }) }, "Удалить")] : null));
        }))) : h("div", { class: "muted" }, "Версий пока нет."));
      if (L.can_edit) card.appendChild(h("div", { class: "bar", style: { marginTop: "10px" } }, h("button", { class: "pri", onclick: function () {
        var f = buildForm([{ k: "name", label: "Название", wide: true }, { k: "start_date", label: "Действует с", type: "date" },
          { k: "weeks", label: "Чередование", type: "select", options: [[1, "одна неделя"], [2, "две недели (нечётная / чётная)"]] },
          { k: "copy_from", label: "Скопировать сетку из", type: "select", options: [["", "— пустая —"]].concat(L.versions.map(function (v) { return [v.id, v.name]; })) }],
          { start_date: L.versions.length ? new Date().toISOString().slice(0, 10) : (yearStart() || new Date().toISOString().slice(0, 10)), weeks: 1, copy_from: L.versions.length ? L.versions[L.versions.length - 1].id : "" });
        modal("Новая версия расписания", h("div", null, f, h("div", { class: "hint" }, "Новая версия действует с указанной даты; прежние остаются для уже прошедших дат. Для двух недель первая неделя — та, в которую попадает дата начала.")),
          [{ text: "Создать", cls: "pri", fn: async function () { var r = await POST("/api/schedule", Object.assign(f.values(), { year_id: yid() })); location.hash = "#/schedule?tab=grid&sid=" + r.id; } }]);
      } }, "+ Новая версия")));
      area.appendChild(card);
      var bc = h("div", { class: "card" }, h("h2", { style: { marginTop: 0 } }, "Звонки"),
        h("div", { class: "hint" }, "До 20 уроков в день. Неиспользуемые слоты оставьте пустыми. Урок без звонка в сетке показывается как «N урок». " + (L.can_edit ? "" : "Менять звонки могут администратор, директор и завуч.")));
      var binp = {};
      var bt = h("div", { class: "bar" });
      for (var n = 1; n <= 20; n++) {
        (function (n) {
          var b = bells[n] || ["", ""];
          var s1 = h("input", { type: "time", value: b[0], disabled: !L.can_edit }), s2 = h("input", { type: "time", value: b[1], disabled: !L.can_edit });
          binp[n] = [s1, s2];
          bt.appendChild(h("div", { class: "bellrow" }, h("b", null, n + " урок"), s1, "–", s2));
        })(n);
      }
      bc.appendChild(bt);
      if (L.can_edit) bc.appendChild(h("button", { class: "pri", onclick: safe(async function () {
        var o = {}; Object.keys(binp).forEach(function (k) { if (binp[k][0].value && binp[k][1].value) o[k] = [binp[k][0].value, binp[k][1].value]; });
        await PUT("/api/schedule/bells", { bells: o }); toast("Звонки сохранены");
      }) }, "Сохранить звонки"));
      area.appendChild(bc);
    }

    async function importSched(v) {
      var fs = await pickFile(".xlsx,.xls"); if (!fs.length) return;
      var data = await fileToB64(fs[0]);
      var r = await POST("/api/schedule/" + v.id + "/import", { filename: fs[0].name, data: data });
      var body = h("div", null, h("p", null, "Классы: " + r.classes.join(", ") + ". Распознано уроков: " + r.items + "."),
        r.problems.length ? h("div", { class: "warnbox" }, h("b", null, "Не распознано:"), h("ul", null, r.problems.slice(0, 50).map(function (p) { return h("li", null, p); }))) : null,
        h("div", { class: "hint" }, "Формат: строка с названиями классов (5А, 5 «Б» …); слева — день недели и номер урока; в ячейках — предмет (как в нагрузке класса или его сокращение) и, при желании, кабинет. Группы — через «/». Сетка загружаемых классов будет заменена."));
      modal("Загрузка расписания из Excel", body, [{ text: "Загрузить", cls: "pri", fn: async function () {
        await POST("/api/schedule/" + v.id + "/import", { filename: fs[0].name, data: data, commit: true }); toast("Расписание загружено"); route();
      } }]);
    }
  };

  // ===================================================================== замены
  ROUTES.subs = async function (params) {
    await loadPeriods();
    head("Замены учителей", "Заменяющий учитель получает доступ к журналу предмета на дату замены");
    var t0 = new Date(), first = t0.toISOString().slice(0, 8) + "01";
    var from = h("input", { type: "date", value: params.from || first }), to = h("input", { type: "date", value: params.to || "" });
    var area = h("div");
    var D0 = await GET("/api/subs", { from: from.value, to: to.value || "9999-12-31" });
    $main.appendChild(h("div", { class: "bar" }, field("с", from), field("по", to),
      D0.can_edit ? h("button", { class: "pri", onclick: function () { addDialog(); } }, "+ Замена") : null, h("span", { class: "sp" }),
      h("button", { onclick: function () { download("/api/reports/subs", { from: from.value, to: to.value || new Date().toISOString().slice(0, 10), format: "xlsx" }); } }, "Отчёт в Excel"),
      h("a", { class: "btn", href: "#/reports?type=subs" }, "Отчёт за месяц")));
    $main.appendChild(area);
    var load = safe(async function () {
      params.from = from.value; params.to = to.value; setParams(params);
      var D = await GET("/api/subs", { from: from.value, to: to.value || "9999-12-31" });
      clear(area);
      if (!D.items.length) { area.appendChild(h("div", { class: "card muted" }, "Замен за период нет.")); return; }
      area.appendChild(h("div", { class: "card tw" }, h("table", { class: "t" }, h("thead", null, h("tr", null, ["Дата", "Урок", "Класс", "Предмет", "Отсутствовал", "Причина", "Заменял", "Ч.", "В журнале", ""].map(function (x) { return h("th", null, x); }))),
        h("tbody", null, D.items.map(function (s) {
          return h("tr", null, h("td", null, fmtDate(s.date)), h("td", { class: "n" }, s.lesson_no || ""), h("td", null, s.class_name), h("td", null, s.subject), h("td", null, s.absent), h("td", null, s.reason),
            h("td", null, h("b", null, s.substitute)), h("td", { class: "n" }, String(s.hours).replace(".", ",")), h("td", null, s.lessons ? SG.ico("check") : h("a", { href: "#/journal?cid=" + s.class_id + "&aid=" + s.assignment_id }, "открыть")),
            h("td", null, D.can_edit ? h("a", { href: "javascript:void 0", onclick: safe(async function () { if (!confirmBox("Удалить замену?")) return; await DEL("/api/subs/" + s.id); load(); }) }, SG.ico("xmark")) : null));
        })))));
    });
    from.onchange = load; to.onchange = load; load();

    async function addDialog() {
      var staff = (await GET("/api/staff")).filter(function (s) { return s.active; });
      var date = h("input", { type: "date", value: new Date().toISOString().slice(0, 10) });
      var abs = sel([["", "— кто отсутствует —"]].concat(staff.map(function (s) { return [s.id, s.short]; })), "");
      var reason = h("input", { list: "dl-subr", value: "болезнь" });
      var plan = h("div");
      var rows = [];
      var seq = 0;
      var draw = safe(async function () {
        var my = ++seq;
        clear(plan); rows = [];
        if (!abs.value) return;
        var P = await GET("/api/subs/plan", { date: date.value, staff_id: abs.value });
        if (my !== seq) return;
        if (P.lessons.length) {
          plan.appendChild(h("table", { class: "t" }, h("thead", null, h("tr", null, ["Урок", "Класс", "Предмет", "Заменяет"].map(function (x) { return h("th", null, x); }))),
            h("tbody", null, P.lessons.map(function (l) {
              var s1 = sel([["", "— не заменять —"]].concat(l.free.map(function (f) { return [f.id, f.name + (l.same_subject.indexOf(f.id) >= 0 ? " (тот же предмет)" : "")]; })), l.current || "");
              rows.push({ lesson_no: l.lesson_no, assignment_id: l.assignment_id, sel: s1 });
              return h("tr", null, h("td", { class: "n" }, l.lesson_no), h("td", null, l.class_name), h("td", null, l.subject), h("td", null, s1));
            }))));
          plan.appendChild(h("div", { class: "hint" }, "В списке — учителя, свободные на этом уроке по расписанию; сначала — ведущие тот же предмет."));
        } else {
          plan.appendChild(h("div", { class: "hint" }, P.has_schedule ? "По расписанию у учителя нет уроков в этот день — добавьте замену вручную." : "Расписание на эту дату не введено — укажите уроки вручную."));
          var asg = (await GET("/api/assignments", { year_id: yid(), staff_id: abs.value }));
          if (my !== seq) return;
          var addRow = function () {
            var a1 = sel(asg.map(function (a) { return [a.id, a.class_name + " — " + a.subject + (a.group_name ? " (" + a.group_name + ")" : "")]; }));
            var ln = h("input", { type: "number", min: 0, max: 12, value: 1, style: { width: "60px" } });
            var s1 = sel(P.staff.filter(function (s) { return String(s.id) !== abs.value; }).map(function (s) { return [s.id, s.name]; }));
            var r = { ln: ln, a1: a1, sel: s1 };
            rows.push(r);
            tbm.appendChild(h("tr", null, h("td", null, ln), h("td", null, a1), h("td", null, s1)));
          };
          var tbm = h("tbody");
          plan.appendChild(h("table", { class: "t" }, h("thead", null, h("tr", null, ["Урок №", "Класс и предмет", "Заменяет"].map(function (x) { return h("th", null, x); }))), tbm));
          plan.appendChild(h("button", { onclick: addRow }, "+ урок"));
          addRow();
        }
      });
      date.onchange = draw; abs.onchange = draw;
      modal("Замена", h("div", null, h("div", { class: "form" }, field("Дата", date), field("Отсутствует", abs), field("Причина", reason)),
        h("datalist", { id: "dl-subr" }, D0.reasons.map(function (r) { return h("option", { value: r }); })), plan),
        [{ text: "Сохранить", cls: "pri", fn: async function () {
          var items = rows.filter(function (r) { return r.sel.value; }).map(function (r) {
            return { lesson_no: r.ln ? +r.ln.value : r.lesson_no, assignment_id: r.a1 ? +r.a1.value : r.assignment_id, substitute_id: +r.sel.value };
          });
          if (!items.length) { toast("Выберите заменяющих", true); return false; }
          await POST("/api/subs", { date: date.value, absent_id: +abs.value, reason: reason.value, items: items });
          toast("Замены сохранены: " + items.length); load();
        } }]);
    }
  };

  // ===================================================================== кабинет классного руководителя
  ROUTES.classroom = async function (params) {
    await loadPeriods();
    var u = S.me.user;
    var classes = (await GET("/api/classes", { year_id: yid() })).filter(function (c) { return u.can_manage || u.own_classes.indexOf(c.id) >= 0; });
    head("Кабинет классного руководителя");
    if (!classes.length) { $main.appendChild(h("div", { class: "card muted" }, "Вы не назначены классным руководителем.")); return; }
    var cs = sel(classes.map(function (c) { return [c.id, c.name + " класс"]; }), params.cid || (classes.filter(function (c) { return u.own_classes.indexOf(c.id) >= 0; })[0] || classes[0]).id);
    var tab = params.tab || "contacts";
    var tabs = [["contacts", "Учащиеся и родители"], ["social", "Социальный паспорт"], ["chars", "Характеристики"], ["acts", "Внеурочная занятость"], ["abs", "Пропуски"]];
    $main.appendChild(h("div", { class: "bar" }, cs));
    $main.appendChild(h("div", { class: "tabs" }, tabs.map(function (t) {
      return h("a", { href: "javascript:void 0", class: tab === t[0] ? "on" : "", onclick: function () { params.tab = t[0]; params.cid = cs.value; location.hash = "#/classroom" + qs(params); } }, t[1]);
    })));
    cs.onchange = function () { params.cid = cs.value; location.hash = "#/classroom" + qs(params); };
    var area = h("div"); $main.appendChild(area);
    var cid = cs.value;
    var save = function (sid, data) { return PUT("/api/classroom/" + cid + "/student/" + sid, data); };
    var repBtns = function (path, name) {
      return h("div", { class: "bar" }, h("span", { class: "sp" }),
        h("button", { onclick: safe(async function () { var r = await GET("/api/classroom/" + cid + "/" + path); clear(area).appendChild(reportTable(r)); }) }, "Сводная таблица " + name),
        h("button", { onclick: function () { download("/api/classroom/" + cid + "/" + path, { format: "xlsx" }); } }, "Excel"));
    };

    if (tab === "abs") return absTab();
    var C = await GET("/api/classroom/" + cid);
    var edit = C.can_edit;

    if (tab === "contacts") {
      area.appendChild(repBtns("contacts", "контактов"));
      area.appendChild(h("div", { class: "card tw" }, h("table", { class: "t" }, h("thead", null, h("tr", null, ["№", "Учащийся", "Родители (законные представители)", "Телефоны", "Место работы", ""].map(function (x) { return h("th", null, x); }))),
        h("tbody", null, C.students.map(function (s, i) {
          var par = s.parents.length ? s.parents : (s.old_parents || s.old_parents_phone ? [{ relation: "", fio: s.old_parents, phone: s.old_parents_phone, work: "" }] : []);
          return h("tr", null, h("td", { class: "n" }, i + 1), h("td", null, s.name),
            h("td", null, par.map(function (p) { return h("div", null, (p.relation ? p.relation + ": " : "") + (p.fio || "")); })),
            h("td", null, par.map(function (p) { return h("div", null, p.phone || ""); })),
            h("td", { class: "muted" }, par.map(function (p) { return h("div", null, p.work || ""); })),
            h("td", null, edit ? h("button", { onclick: function () { parentsDialog(s, par); } }, "Изменить") : null));
        })))));
    }
    function parentsDialog(s, par) {
      var list = par.map(function (p) { return Object.assign({}, p); });
      if (!list.length) list = [{ relation: "мать" }, { relation: "отец" }];
      var box = h("div");
      var draw = function () {
        clear(box);
        list.forEach(function (p, i) {
          var f = function (k, ph, w) { var e = h("input", { value: p[k] || "", placeholder: ph, style: { width: w } }); e.oninput = function () { p[k] = e.value; }; return e; };
          box.appendChild(h("div", { class: "bar parrow" }, f("relation", "кем приходится", "110px"), f("fio", "ФИО", "220px"), f("phone", "телефон", "140px"), f("work", "место работы, должность", "220px"),
            h("a", { href: "javascript:void 0", onclick: function () { list.splice(i, 1); draw(); } }, SG.ico("xmark"))));
        });
        box.appendChild(h("button", { onclick: function () { list.push({ relation: "" }); draw(); } }, "+ ещё"));
      };
      draw();
      modal("Родители: " + s.name, box, [{ text: "Сохранить", cls: "pri", fn: async function () { await save(s.id, { parents: list }); toast("Сохранено"); route(); } }]);
    }

    if (tab === "social") {
      area.appendChild(repBtns("social", "соцпаспорта"));
      var tb = h("tbody");
      C.students.forEach(function (s, i) {
        var chosen = s.social.slice();
        tb.appendChild(h("tr", null, h("td", { class: "n" }, i + 1), h("td", { class: "nm" }, s.name), C.social_list.map(function (c) {
          var ch = h("input", { type: "checkbox", checked: chosen.indexOf(c.key) >= 0, disabled: !edit });
          ch.onchange = safe(async function () {
            if (ch.checked) chosen.push(c.key); else chosen.splice(chosen.indexOf(c.key), 1);
            await save(s.id, { social: chosen, social_note: s.social_note });
          });
          return h("td", { class: "n" }, ch);
        })));
      });
      area.appendChild(h("div", { class: "card tw" }, h("table", { class: "t social" }, h("thead", null, h("tr", null, h("th", null, "№"), h("th", null, "Учащийся"),
        C.social_list.map(function (c) { return h("th", { class: "vert", title: c.name }, c.name); }))), tb),
        h("div", { class: "hint" }, "Отметки сохраняются сразу. Сведения доступны только классному руководителю и администрации.")));
    }

    if (tab === "chars") {
      area.appendChild(h("div", { class: "card tw" }, h("table", { class: "t" }, h("thead", null, h("tr", null, ["№", "Учащийся", "Характеристика", ""].map(function (x) { return h("th", null, x); }))),
        h("tbody", null, C.students.map(function (s, i) {
          return h("tr", null, h("td", { class: "n" }, i + 1), h("td", null, s.name),
            h("td", { class: "muted" }, s.characteristic ? s.characteristic.slice(0, 120) + (s.characteristic.length > 120 ? "…" : "") : "не заполнена"),
            h("td", { style: { whiteSpace: "nowrap" } }, edit ? h("button", { onclick: function () { charDialog(s); } }, "Изменить") : null, " ",
              s.characteristic ? h("button", { onclick: function () { download("/api/classroom/" + cid + "/characteristic/" + s.id); } }, "Word") : null));
        })))));
    }
    function charDialog(s) {
      var ta = h("textarea", { rows: 18, style: { width: "100%", fontFamily: "'Times New Roman',serif", fontSize: "15px" } });
      ta.value = s.characteristic || ("Учащийся(аяся) " + s.name + " обучается в " + C["class"].name + " классе.\n\nУчебная деятельность: \n\nОтношение к учёбе и труду: \n\nУчастие в жизни класса и учреждения: \n\nВнеурочная занятость: " +
        s.clubs.map(function (x) { return x.name; }).concat(s.activities.map(function (x) { return x.name; })).join(", ") + "\n\nВзаимоотношения со сверстниками и взрослыми: \n\nЛичные качества: ");
      modal("Характеристика: " + s.name, h("div", null, ta, h("div", { class: "hint" }, "Абзацы разделяйте пустой строкой. Документ Word формируется с шапкой и строками для подписей.")),
        [{ text: "Сохранить", cls: "pri", fn: async function () { await save(s.id, { characteristic: ta.value }); toast("Сохранено"); route(); } },
         { text: "Сохранить и скачать Word", fn: async function () { await save(s.id, { characteristic: ta.value }); download("/api/classroom/" + cid + "/characteristic/" + s.id); route(); } }]);
    }

    if (tab === "acts") {
      area.appendChild(repBtns("activities", "занятости"));
      area.appendChild(h("div", { class: "card tw" }, h("table", { class: "t" }, h("thead", null, h("tr", null, ["№", "Учащийся", "В учреждении (ФЗ, ОпИ)", "Вне учреждения", ""].map(function (x) { return h("th", null, x); }))),
        h("tbody", null, C.students.map(function (s, i) {
          return h("tr", null, h("td", { class: "n" }, i + 1), h("td", null, s.name),
            h("td", null, s.clubs.map(function (x) { return h("div", null, x.name + " ", h("span", { class: "muted" }, "(" + x.kind + (x.leader ? ", " + x.leader : "") + ")")); })),
            h("td", null, s.activities.map(function (x) { return h("div", null, x.name + (x.place ? " — " + x.place : "")); })),
            h("td", null, edit ? h("button", { onclick: function () { actsDialog(s); } }, "Изменить") : null));
        }))), h("div", { class: "hint" }, "Факультативы и объединения по интересам учреждения подставляются автоматически по нагрузке (разделу «Классы и нагрузка»).")));
    }
    function actsDialog(s) {
      var list = s.activities.map(function (a) { return Object.assign({}, a); });
      var box = h("div");
      var draw = function () {
        clear(box);
        list.forEach(function (p, i) {
          var f = function (k, ph, w) { var e = h("input", { value: p[k] || "", placeholder: ph, style: { width: w } }); e.oninput = function () { p[k] = e.value; }; return e; };
          box.appendChild(h("div", { class: "bar" }, f("name", "кружок, секция, студия", "200px"), f("place", "где (учреждение)", "180px"), f("leader", "руководитель", "150px"), f("hours", "дни, часы", "110px"),
            h("a", { href: "javascript:void 0", onclick: function () { list.splice(i, 1); draw(); } }, SG.ico("xmark"))));
        });
        box.appendChild(h("button", { onclick: function () { list.push({}); draw(); } }, "+ занятие"));
      };
      if (!list.length) list.push({});
      draw();
      modal("Занятость вне учреждения: " + s.name, box, [{ text: "Сохранить", cls: "pri", fn: async function () { await save(s.id, { activities: list }); toast("Сохранено"); route(); } }]);
    }

    async function absTab() {
      var months = yearMonths(), now = new Date().toISOString().slice(0, 7);
      var ms = sel(months, params.month || now);
      var res = h("div");
      area.appendChild(h("div", { class: "bar" }, ms, h("span", { class: "sp" }),
        h("a", { class: "btn", href: "#/reports?type=absences&class_id=" + cid }, "Отчёт по причинам")));
      area.appendChild(res);
      var load = safe(async function () {
        params.month = ms.value; setParams(params);
        var D = await GET("/api/classroom/" + cid + "/absences", { month: ms.value });
        clear(res);
        var days = D.dates.filter(function (d) { return D.students.some(function (s) { return D.counts[s.id + "_" + d]; }); });
        if (!days.length) { res.appendChild(h("div", { class: "card muted" }, "В этом месяце пропусков нет.")); return; }
        var short = { "б": "Б", "у": "У", "н": "Н" };
        res.appendChild(h("div", { class: "card tw" }, h("table", { class: "t absgrid" }, h("thead", null, h("tr", null, h("th", null, "Учащийся"), days.map(function (d) { return h("th", { class: "n" }, d.slice(8) + "." + d.slice(5, 7)); }))),
          h("tbody", null, D.students.map(function (s) {
            return h("tr", null, h("td", { class: "nm" }, s.name), days.map(function (d) {
              var c = D.counts[s.id + "_" + d], dr = D.days[s.id + "_" + d];
              if (!c) return h("td");
              var tr0 = (c.teacher_reasons || "").split("").filter(function (x) { return x; })[0];
              var lab = dr ? short[dr.reason] : (tr0 ? short[tr0].toLowerCase() : "");
              return h("td", { class: "n abs " + (dr ? "set" : ""), title: c.n + " ур." + (dr ? " — " + D.reasons[dr.reason] + (dr.note ? " (" + dr.note + ")" : "") : tr0 ? " — учитель: " + D.reasons[tr0] : " — причина не указана"),
                onclick: function () { if (D.can_edit) reasonDialog(s, d, dr); } }, c.n + (lab ? " " + lab : ""));
            }));
          }))), h("div", { class: "hint" }, "Число — пропущено уроков за день. Б — по болезни, У — по уважительной, Н — без уважительной (заглавная — указал классный руководитель, строчная — учитель на уроке). Щёлкните по ячейке, чтобы указать причину на весь день.")));
      });
      function reasonDialog(s, d, dr) {
        var rs = sel([["", "— не указана —"]].concat(Object.keys(D0r).map(function (k) { return [k, D0r[k]]; })), dr ? dr.reason : "б");
        var note = h("input", { value: dr ? dr.note || "" : "", placeholder: "справка № …, заявление родителей", style: { width: "100%" } });
        modal(s.name + ", " + fmtDate(d), h("div", null, field("Причина отсутствия (для всех уроков дня)", rs), field("Документ / примечание", note)),
          [{ text: "Сохранить", cls: "pri", fn: async function () { await PUT("/api/classroom/" + cid + "/absences", { student_id: s.id, date: d, reason: rs.value, note: note.value }); load(); } }]);
      }
      var D0r = { "б": "по болезни", "у": "по уважительной причине", "н": "без уважительной причины" };
      ms.onchange = load; load();
    }
  };

  // ===================================================================== прогноз и группа риска, мониторинг
  ROUTES.risk = async function (params) {
    await loadPeriods();
    head("Прогноз и группа риска", "Ожидаемые отметки за период по текущим отметкам и учащиеся, которым нужно внимание");
    var classes = await GET("/api/classes", { year_id: yid() });
    var ks = sel(kindsOf(), params.kind || curKind());
    var cs = sel([["", "Все доступные классы"]].concat(classes.map(function (c) { return [c.id, c.name + " класс"]; })), params.class_id || "");
    var all = h("input", { type: "checkbox", checked: params.all === "1" });
    var area = h("div");
    var args = function () { return { year_id: yid(), kind: ks.value, class_id: cs.value, all: all.checked ? 1 : "" }; };
    $main.appendChild(h("div", { class: "bar" }, ks, cs, h("label", null, all, " показать всех (не только риск)"),
      h("button", { class: "pri", onclick: safe(go) }, "Сформировать"), h("button", { onclick: function () { download("/api/reports/risk", Object.assign(args(), { format: "xlsx" })); } }, "Excel"),
      h("button", { onclick: function () { printDoc(); } }, SG.ico("print", "mr"), "Печать")));
    $main.appendChild(area);
    async function go() { var a = args(); params = Object.assign({}, a); setParams(params); clear(area).appendChild(reportTable(await GET("/api/reports/risk", a))); }
    safe(go)();
  };
  ROUTES.monitor = async function (params) {
    await loadPeriods();
    head("Мониторинг заполнения журнала", "Уроки без темы, домашнего задания и отметок; отставание от расписания");
    var t = new Date(), wk = new Date(t.getTime() - 6 * 864e5);
    var from = h("input", { type: "date", value: params.from || wk.toISOString().slice(0, 10) }), to = h("input", { type: "date", value: params.to || t.toISOString().slice(0, 10) });
    var classes = await GET("/api/classes", { year_id: yid() });
    var cs = sel([["", "Все классы"]].concat(classes.map(function (c) { return [c.id, c.name + " класс"]; })), params.class_id || "");
    var all = h("input", { type: "checkbox", checked: params.all === "1" });
    var area = h("div");
    var args = function () { return { year_id: yid(), from: from.value, to: to.value, class_id: cs.value, all: all.checked ? 1 : "" }; };
    $main.appendChild(h("div", { class: "bar" }, field("с", from), field("по", to), cs, h("label", null, all, " все нагрузки"),
      h("button", { class: "pri", onclick: safe(go) }, "Сформировать"), h("button", { onclick: function () { download("/api/reports/monitor", Object.assign(args(), { format: "xlsx" })); } }, "Excel"),
      h("button", { onclick: function () { printDoc(); } }, SG.ico("print", "mr"), "Печать"),
      h("a", { class: "btn", href: "#/monitor_teachers" }, SG.ico("users", "mr"), "Сводка по учителям за неделю")));
    $main.appendChild(area);
    async function go() { var a = args(); params = Object.assign({}, a); setParams(params); clear(area).appendChild(reportTable(await GET("/api/reports/monitor", a))); }
    safe(go)();
  };

  // ===================================================================== сравнительный анализ
  ROUTES.analysis = async function (params) {
    await loadPeriods();
    head("Сравнительный анализ", "Средний балл и качество знаний по отметкам за периоды — по годам, четвертям, учителям, классам и параллелям");
    var grp = sel([["parallel", "по параллелям"], ["class", "по классам"], ["teacher", "по учителям"], ["subject", "по предметам"], ["school", "учреждение в целом"]], params.group || "parallel");
    var metric = sel([["avg", "Средний балл"], ["kz", "Качество знаний, %"]], params.metric || "avg");
    var kinds = sel([["q1,q2,q3,q4,h1,h2,year", "Четверти (полугодия) и год"], ["year", "Только годовые"]], params.kinds || "q1,q2,q3,q4,h1,h2,year");
    var subj = h("select");
    var area = h("div");
    $main.appendChild(h("div", { class: "bar" }, grp, metric, kinds, subj, h("button", { class: "pri", onclick: safe(go) }, "Показать"),
      h("button", { onclick: function () { download("/api/reports/analysis", Object.assign(args(), { format: "xlsx" })); } }, "Excel"), h("button", { onclick: function () { printDoc(); } }, SG.ico("print", "mr"), "Печать")));
    $main.appendChild(area);
    var first = true;
    function args() { return { group: grp.value, kinds: kinds.value, subject_id: subj.value, metric: metric.value }; }
    async function go() {
      var a = args(); params = Object.assign({}, a); setParams(params);
      var D = await GET("/api/reports/analysis", a);
      if (first) { first = false; subj.appendChild(h("option", { value: "" }, "Все предметы")); D.subjects.forEach(function (s) { subj.appendChild(h("option", { value: s.id }, s.name)); }); subj.value = params.subject_id || ""; }
      clear(area);
      if (!D.columns.length || !D.rows.length) { area.appendChild(h("div", { class: "card muted" }, "Нет отметок за периоды для сравнения.")); return; }
      var m = metric.value;
      area.appendChild(h("div", { class: "card" }, chart(D, m)));
      area.appendChild(h("div", { class: "card tw" }, h("table", { class: "t" }, h("thead", null, h("tr", null, h("th", null, ""), D.columns.map(function (c) { return h("th", { class: "n" }, c.label); }))),
        h("tbody", null, D.rows.map(function (r) {
          return h("tr", null, h("td", { class: "nm" }, r.name), r.values.map(function (v, i) {
            var prev = i ? r.values[i - 1][m] : null, cur = v[m];
            var arrow = prev != null && cur != null ? (cur > prev + 0.001 ? " ▲" : cur < prev - 0.001 ? " ▼" : "") : "";
            return h("td", { class: "n" + (arrow === " ▲" ? " up" : arrow === " ▼" ? " down" : ""), title: v.n ? "отметок: " + v.n : "" }, cur == null ? "" : String(cur).replace(".", ",") + arrow);
          }));
        }))), h("div", { class: "hint" }, "▲/▼ — изменение по сравнению с предыдущим периодом. Качество знаний — доля отметок " + D.kz_min + " и выше.")));
    }
    function chart(D, m) {
      var W = 900, H = 320, L = 46, R = 60, T = 14, B = 90;
      var cols = D.columns, rows = D.rows.slice(0, 10);
      var vals = []; rows.forEach(function (r) { r.values.forEach(function (v) { if (v[m] != null) vals.push(v[m]); }); });
      var lo = m === "avg" ? Math.max(0, Math.floor(Math.min.apply(null, vals)) - 1) : 0, hi = m === "avg" ? Math.min(10, Math.ceil(Math.max.apply(null, vals)) + 1) : 100;
      var x = function (i) { return L + (cols.length === 1 ? (W - L - R) / 2 : i * (W - L - R) / (cols.length - 1)); };
      var y = function (v) { return T + (H - T - B) * (1 - (v - lo) / (hi - lo || 1)); };
      var palette = ["#1f3a68", "#c9862b", "#2e8b57", "#b03a2e", "#6a4c93", "#1b9aaa", "#8d6e63", "#e07a5f", "#3d405b", "#81b29a"];
      var svg = '<svg viewBox="0 0 ' + W + ' ' + H + '" width="100%" style="max-height:320px" xmlns="http://www.w3.org/2000/svg" font-family="Segoe UI,Arial" font-size="11">';
      for (var g = 0; g <= 4; g++) { var gv = lo + (hi - lo) * g / 4, gy = y(gv); svg += '<line x1="' + L + '" x2="' + (W - R) + '" y1="' + gy + '" y2="' + gy + '" stroke="#e3e8ef"/><text x="' + (L - 6) + '" y="' + (gy + 4) + '" text-anchor="end" fill="#667">' + (Math.round(gv * 10) / 10) + '</text>'; }
      cols.forEach(function (c, i) { svg += '<text transform="translate(' + x(i) + ',' + (H - B + 12) + ') rotate(25)" fill="#556">' + c.label.replace(/&/g, "&amp;") + '</text>'; });
      rows.forEach(function (r, ri) {
        var col = palette[ri % palette.length], pts = [];
        r.values.forEach(function (v, i) { if (v[m] != null) pts.push([x(i), y(v[m])]); });
        if (pts.length > 1) svg += '<polyline fill="none" stroke="' + col + '" stroke-width="2" points="' + pts.map(function (p) { return p.join(","); }).join(" ") + '"/>';
        pts.forEach(function (p) { svg += '<circle cx="' + p[0] + '" cy="' + p[1] + '" r="3" fill="' + col + '"/>'; });
      });
      svg += "</svg>";
      var legend = h("div", { class: "legend2" }, rows.map(function (r, ri) { return h("span", null, h("i", { style: { background: palette[ri % palette.length] } }), r.name); }));
      var box = h("div"); box.innerHTML = svg; box.appendChild(legend);
      if (D.rows.length > 10) box.appendChild(h("div", { class: "hint" }, "На графике — первые 10 строк; все значения — в таблице."));
      return box;
    }
    safe(go)();
  };

  // ===================================================================== главная: сегодня по расписанию и замены
  async function todayCard() {
    var u = S.me.user;
    if (!featOn("schedule") || !(u.staff_ids || []).length) return null;
    var D;
    try { D = await GET("/api/schedule/day", { staff_id: u.staff_ids[0] }); } catch (e) { return null; }
    if (!D.schedule && !D.lessons.length) return null;
    var bells = D.bells || {};
    return h("div", { class: "card" }, h("h2", { style: { marginTop: 0 } }, "Сегодня, " + fmtDate(D.date)),
      D.lessons.length ? h("div", { class: "subjgrid homegrid" }, D.lessons.map(function (l) {
        return h("a", { class: "subjcard" + (l.mine_sub ? " subcard" : ""), href: "#/journal?cid=" + l.class_id + "&aid=" + l.assignment_id },
          h("b", null, l.lesson_no + " урок · " + l.class_name), h("small", null, l.subject + (l.room ? " · каб. " + l.room : "") + (bells[l.lesson_no] ? " · " + bells[l.lesson_no][0] : "")),
          l.mine_sub ? h("small", { class: "warn" }, "замена за " + l.teacher) : (l.sub_teacher ? h("small", { class: "muted" }, "вас заменяет " + l.sub_teacher) : null));
      })) : h("div", { class: "muted" }, "Сегодня уроков по расписанию нет."));
  }

  // ===================================================================== 1.5: кабинеты, дежурство, киоски, импорт aSc, HTTPS
  function yearStart() {
    var ps = (S._periods || []).filter(function (p) { return p.start_date; }).map(function (p) { return p.start_date; }).sort();
    return ps[0] || "";
  }
  var KIND_NAMES = { regular: "Обычный", gym: "Спортзал", computer: "Компьютерный класс", hall: "Актовый зал" };
  function lessonLabel(bells, n) {
    var b = bells[n];
    return b ? h("span", null, n, h("div", { class: "muted", style: { fontSize: "11px" } }, b[0] + "–" + b[1])) : (n + " урок");
  }
  function addMsg(box, text, cls) { box.appendChild(h("div", { class: cls || "hint" }, text)); }

  async function dutyBanner(area) {
    var d = await GET("/api/duty/today");
    if (d.text) area.appendChild(h("div", { class: "card", style: { background: "#fff8e1", borderColor: "#ffd54a", fontWeight: "600" } }, SG.ico("flag", "mr"), d.text));
  }

  // «Свободный кабинет прямо сейчас»
  async function freeRoomsWidget(area) {
    var card = h("div", { class: "card" }), body = h("div"), tab = "now";
    var tabs = h("div", { class: "tabs", style: { marginBottom: "8px" } });
    function draw(R) {
      clear(tabs); clear(body);
      [["now", "Свободны сейчас"], ["next", "Свободны на следующем уроке"]].forEach(function (t) {
        tabs.appendChild(h("a", { href: "javascript:void 0", class: tab === t[0] ? "on" : "", onclick: function () { tab = t[0]; draw(R); } }, t[1]));
      });
      if (!R.has_bells) { addMsg(body, "Звонки не заданы — задайте их на вкладке «Версии, звонки, загрузка».", "warnbox"); return; }
      if (!R.has_schedule) { addMsg(body, "На эту дату нет действующей версии расписания.", "warnbox"); return; }
      var S0 = R[tab];
      if (!S0) { addMsg(body, tab === "now" ? (R.note || "Сейчас уроков нет.") : "Больше уроков по звонкам сегодня нет."); return; }
      body.appendChild(h("div", { class: "muted", style: { marginBottom: "6px" } }, S0.lesson_no + " урок · " + S0.start + "–" + S0.end + " · время сервера " + R.time));
      if (!S0.free.length) addMsg(body, "Свободных кабинетов нет.");
      body.appendChild(h("div", { style: { display: "flex", flexWrap: "wrap", gap: "6px" } }, S0.free.map(function (r) {
        return h("span", { class: "pill", title: r.kind_name + (r.capacity ? ", мест: " + r.capacity : "") }, h("b", null, r.short || r.name), " · " + r.kind_name + (r.capacity ? " · " + r.capacity + " мест" : ""));
      })));
      if (S0.busy.length) body.appendChild(h("details", { style: { marginTop: "6px" } }, h("summary", { class: "muted" }, "Заняты (" + S0.busy.length + ")"),
        h("div", { class: "muted" }, S0.busy.map(function (r) { return (r.short || r.name) + " — " + r.by; }).join("; "))));
    }
    var load = safe(async function () { draw(await GET("/api/rooms/free")); });
    card.appendChild(h("div", { class: "bar" }, h("h2", { style: { margin: 0 } }, "Свободные кабинеты"), h("span", { class: "sp" }), h("button", { onclick: load }, "Обновить")));
    card.appendChild(tabs); card.appendChild(body); area.appendChild(card);
    await load();
    var iv = setInterval(function () { if (!document.body.contains(card)) clearInterval(iv); else load(); }, 60000);
  }

  // справочник кабинетов
  async function tabRooms(area, L) {
    var D = await GET("/api/classrooms");
    var kinds = Object.keys(D.kinds).map(function (k) { return [k, D.kinds[k]]; });
    function dlg(r) {
      var name = h("input", { value: r ? r.name : "" }), short = h("input", { value: r ? r.short : "", maxlength: 20 }), cap = h("input", { type: "number", min: 0, value: r ? r.capacity : 0 });
      var kind = sel(kinds, r ? r.kind : "regular"), act = h("input", { type: "checkbox", checked: r ? !!r.active : true });
      modal(r ? "Кабинет " + r.name : "Новый кабинет", h("div", { class: "form" }, field("Название", name), field("Короткое название (в сетке)", short), field("Вместимость", cap), field("Тип", kind),
        h("label", { style: { display: "block", margin: "4px 0" } }, act, " Используется")), [{ text: "Сохранить", cls: "pri", fn: async function () {
          var body = { name: name.value, short: short.value, capacity: +cap.value || 0, kind: kind.value, active: act.checked ? 1 : 0 };
          if (r) await PUT("/api/classrooms/" + r.id, body); else await POST("/api/classrooms", body);
          route();
        } }]);
    }
    area.appendChild(h("div", { class: "bar" }, h("h2", { style: { margin: 0 } }, "Кабинеты"), h("span", { class: "sp" }),
      D.can_edit ? h("button", { class: "pri", onclick: function () { dlg(null); } }, "+ Кабинет") : null));
    area.appendChild(h("div", { class: "card tw" }, h("table", { class: "t" },
      h("thead", null, h("tr", null, ["ID", "Название", "Кратко", "Вместимость", "Тип", ""].map(function (x) { return h("th", null, x); }))),
      h("tbody", null, D.items.length ? D.items.map(function (r) {
        return h("tr", { class: r.active ? "" : "muted" }, h("td", { class: "n" }, r.id), h("td", null, r.name), h("td", null, r.short), h("td", { class: "n" }, r.capacity || ""), h("td", null, r.kind_name),
          h("td", null, PCS && S.me.rules.pc_numbers !== false ? [h("button", { title: "План кабинета: расстановка ПК, столов, доски — для рассадки учащихся", onclick: function () { PCS.planDialog(r, route); } }, SG.ico("display", "mr"), r.has_plan ? "План" : (D.can_edit ? "Нарисовать план" : "План")), " "] : null,
            D.can_edit ? [h("button", { onclick: function () { dlg(r); } }, "Изменить"), " ", h("button", { class: "danger", onclick: safe(async function () {
            if (!confirmBox("Удалить кабинет «" + r.name + "»? В сетке расписания останется его текстовое название.")) return; await DEL("/api/classrooms/" + r.id); route();
          }) }, "Удалить")] : null));
      }) : h("tr", null, h("td", { colspan: 6, class: "muted" }, "Кабинетов пока нет. Добавьте их здесь или загрузите расписание из aSc — кабинеты добавятся автоматически.")))),
      h("div", { class: "hint" }, "В сетке расписания кабинет выбирается из этого списка (можно набирать название для поиска). Кнопка «План» — визуальная схема кабинета с компьютерами: по ней учителя рассаживают учащихся по ПК.")));
  }

  // дежурство классов
  async function tabDuty(area, L, classes) {
    var D = await GET("/api/duty", { year_id: yid() });
    if (D.today) area.appendChild(h("div", { class: "card", style: { background: "#fff8e1", fontWeight: "600" } }, "" + D.today));
    if (D.can_edit) {
      var cs = sel(classes.map(function (c) { return [c.id, c.name + " класс"]; }), ""), a = h("input", { type: "date", value: new Date().toISOString().slice(0, 10) }), b = h("input", { type: "date" }), pl = h("input", { placeholder: "Локация: 1 этаж, столовая…", style: { minWidth: "220px" } });
      var week = function () {
        var d = a.value ? new Date(a.value) : new Date(), wd = (d.getDay() + 6) % 7, m = new Date(d.getTime() - wd * 86400000), s = new Date(m.getTime() + 6 * 86400000);
        a.value = m.toISOString().slice(0, 10); b.value = s.toISOString().slice(0, 10);
      };
      area.appendChild(h("div", { class: "card" }, h("h2", { style: { marginTop: 0 } }, "Назначить дежурный класс"),
        h("div", { class: "bar" }, field("Класс", cs), field("с", a), field("по", b), field("Локация", pl),
          h("button", { onclick: week, title: "Подставить понедельник–воскресенье недели выбранной даты" }, "На неделю"),
          h("button", { class: "pri", onclick: safe(async function () {
            await POST("/api/duty", { class_id: +cs.value, start_date: a.value, end_date: b.value || a.value, place: pl.value }); toast("Дежурство назначено"); route();
          }) }, "Назначить"))));
    }
    area.appendChild(h("div", { class: "card tw" }, h("table", { class: "t" }, h("thead", null, h("tr", null, ["Класс", "Период", "Локация", ""].map(function (x) { return h("th", null, x); }))),
      h("tbody", null, D.items.length ? D.items.map(function (r) {
        return h("tr", { class: r.active ? "subrow" : "" }, h("td", null, r.class_name), h("td", null, fmtDate(r.start_date) + (r.end_date !== r.start_date ? " — " + fmtDate(r.end_date) : "")), h("td", null, r.place),
          h("td", null, r.active ? h("span", { class: "pill" }, "сейчас") : null, D.can_edit ? h("button", { class: "danger", onclick: safe(async function () { await DEL("/api/duty/" + r.id); route(); }) }, "Удалить") : null));
      }) : h("tr", null, h("td", { colspan: 4, class: "muted" }, "Дежурства не назначены.")))),
      h("div", { class: "hint" }, "Плашка «Сегодня дежурит: …» показывается в общем расписании и на экране /kiosk/school.")));
  }

  // экстренное оповещение
  function emergencyForm(done) {
    var text = h("textarea", { rows: 3, style: { width: "100%" }, placeholder: "Например: Внимание! Эвакуация. Покиньте здание через ближайший выход." });
    var bg = h("input", { type: "color", value: "#c62828" }), mins = h("input", { type: "number", min: 1, max: 720, value: 5, style: { width: "80px" } });
    var presets = h("span", null, [["#c62828", "красный"], ["#ef6c00", "оранжевый"], ["#1565c0", "синий"], ["#2e7d32", "зелёный"], ["#000000", "чёрный"]].map(function (p) {
      return h("button", { type: "button", style: { background: p[0], color: "#fff", margin: "0 2px" }, onclick: function () { bg.value = p[0]; } }, p[1]);
    }));
    var st = h("div", { class: "hint" });
    GET("/api/alert").then(function (r) { st.textContent = (r.alert ? "Сейчас на экранах: «" + r.alert.text + "». " : "Оповещение не активно. ") + "Подключено экранов: " + r.screens + "."; }).catch(function () {});
    return h("div", null, field("Текст оповещения", text), h("div", { class: "bar" }, field("Цвет фона", bg), presets, field("Показывать, минут", mins)), st,
      h("div", { class: "bar" }, h("button", { class: "danger", onclick: safe(async function () {
        if (!text.value.trim()) { toast("Введите текст", true); return; }
        if (!confirmBox("Перекрыть расписание на ВСЕХ экранах школы этим сообщением?")) return;
        var r = await POST("/api/alert", { text: text.value, bg: bg.value, minutes: +mins.value || 5 }); toast("Оповещение отправлено на экранов: " + r.screens); if (done) done();
      }) }, "Отправить на все экраны"), h("button", { onclick: safe(async function () { await DEL("/api/alert"); toast("Оповещение снято"); if (done) done(); }) }, "Снять оповещение")));
  }
  function emergencyDialog() { modal("Экстренное оповещение", emergencyForm(null), []); }

  async function tabKiosk(area, L, classes) {
    var K = await GET("/api/kiosk"), staff = await GET("/api/staff"), rooms = L.classrooms || [];
    var base = location.origin;
    area.appendChild(h("div", { class: "card" }, h("h2", { style: { marginTop: 0 } }, "Экстренное оповещение"),
      h("div", { class: "hint" }, "Сообщение мгновенно перекрывает расписание на всех публичных экранах (технология Server-Sent Events). Экран возвращается к расписанию по окончании времени или по кнопке «Снять»."), emergencyForm(null)));
    var link = function (path, label) { return h("div", null, h("a", { href: path, target: "_blank" }, label), " ", h("span", { class: "muted" }, base + path)); };
    var enable = h("input", { type: "checkbox", checked: K.enabled, disabled: !S.me.user.can_admin });
    enable.onchange = safe(async function () { await PUT("/api/kiosk", { enabled: enable.checked }); toast(enable.checked ? "Экраны включены" : "Экраны отключены"); });
    area.appendChild(h("div", { class: "card" }, h("h2", { style: { marginTop: 0 } }, "Публичные экраны (киоски)"),
      h("div", { class: "hint" }, "Адреса открываются без пароля — для телевизоров и мониторов в холлах. Данные обновляются каждые 30 секунд (кэш сервера — " + K.ttl + " с). Откройте адрес в браузере на ТВ и включите полноэкранный режим (F11). Лучше использовать адрес по имени компьютера, например " + base + "."),
      h("label", { style: { display: "block", margin: "4px 0" } }, enable, " Публичные экраны включены (отключить может администратор)"),
      h("div", null, link("/kiosk/school", "Вся школа")),
      h("details", null, h("summary", null, "По классам (" + classes.length + ")"), classes.map(function (c) { return link("/kiosk/class/" + c.id, c.name + " класс"); })),
      h("details", null, h("summary", null, "По учителям"), staff.filter(function (s) { return s.active; }).map(function (s) { return link("/kiosk/teacher/" + s.id, s.short); })),
      h("details", null, h("summary", null, "По кабинетам"), rooms.length ? rooms.map(function (r) { return link("/kiosk/room/" + r.id, "Кабинет " + r.name); }) : h("div", { class: "muted" }, "Сначала заполните справочник кабинетов."))));
  }

  // мастер импорта aSc Timetables
  async function tabAsc(area, L) {
    var box = h("div"); area.appendChild(box);
    function step1() {
      clear(box);
      box.appendChild(h("div", { class: "card" }, h("h2", { style: { marginTop: 0 } }, "Импорт расписания из aSc Timetables (XML)"),
        h("ol", { class: "muted" }, h("li", null, "В aSc Timetables: «Файл → Экспорт → XML» (формат 2024.24.1 и совместимые)."), h("li", null, "Загрузите файл — программа проверит его и сопоставит классы, учителей, предметы и кабинеты."),
          h("li", null, "Результат сохраняется как НОВАЯ версия расписания; действующее расписание не изменяется.")),
        h("button", { class: "pri", onclick: safe(async function () {
          var fs = await pickFile(".xml"); if (!fs.length) return;
          var up = await POST("/api/schedule/asc/upload", { filename: fs[0].name, data: await fileToB64(fs[0]) });
          step2(up);
        }) }, "Выбрать XML-файл…")));
    }
    function step2(up) {
      clear(box);
      box.appendChild(h("div", { class: "card" }, h("h2", { style: { marginTop: 0 } }, "Шаг 2. Проверка файла"),
        h("div", null, "Версия формата: " + (up.version || "—") + " · карточек уроков: " + up.counts.cards + " · классов: " + up.counts.classes + ", учителей: " + up.counts.teachers + ", предметов: " + up.counts.subjects + ", кабинетов: " + up.counts.rooms),
        h("div", null, up.cycle === 2 ? "Расписание на две недели (чётная/нечётная)." : "Расписание на одну неделю."),
        up.warnings.length ? h("div", { class: "warnbox" }, h("b", null, "Внимание:"), h("ul", null, up.warnings.map(function (w) { return h("li", null, w); }))) : h("div", { class: "pill" }, "Замечаний нет"),
        h("div", { class: "bar" }, h("button", { onclick: step1 }, "Другой файл"), h("button", { class: "pri", onclick: function () { step3(up); } }, "Далее: сопоставление"))));
    }
    function step3(up) {
      clear(box);
      var sg = up.sg, maps = { classes: {}, teachers: {}, subjects: {}, rooms: {} };
      function section(title, key, list, opts, extra) {
        var unm = list.filter(function (x) { return !x.sg_id && !(key === "rooms"); }).length;
        return h("div", { class: "card" }, h("h3", { style: { marginTop: 0 } }, title + " (" + list.length + ")", unm ? h("span", { class: "pill warn", style: { marginLeft: "8px" } }, "не найдено: " + unm) : null),
          h("div", { style: { maxHeight: "300px", overflow: "auto" } }, h("table", { class: "t" }, h("tbody", null, list.map(function (x) {
            var def = x.sg_id || (key === "rooms" ? "new" : "");
            var s = sel(opts, def); maps[key][x.asc_id] = s;
            return h("tr", null, h("td", null, x.name + (x.short && x.short !== x.name ? " (" + x.short + ")" : "")), h("td", null, "→"), h("td", null, s), extra ? h("td", { class: "muted" }, extra(x)) : null);
          })))));
      }
      var optC = [["", "— пропустить —"]].concat(sg.classes.map(function (c) { return [c.id, c.name]; }));
      var optT = [["", "— не назначать —"]].concat(sg.staff.map(function (c) { return [c.id, c.name]; }));
      var optS = [["", "— пропустить —"]].concat(sg.subjects.map(function (c) { return [c.id, c.name]; }));
      var optR = [["", "— без кабинета —"], ["new", "+ добавить в справочник"]].concat(sg.rooms.map(function (c) { return [c.id, c.name]; }));
      var nm = h("input", { value: up.name, style: { width: "320px" } }), sd = h("input", { type: "date", value: up.start_date });
      var ib = h("input", { type: "checkbox", checked: !up.bells_exist }), ar = h("input", { type: "checkbox", checked: true });
      var shift = h("input", { type: "number", value: 0, min: -5, max: 5, style: { width: "60px" } });
      var out = h("div");
      function payload(dry) {
        var m = {}; Object.keys(maps).forEach(function (k) { m[k] = {}; Object.keys(maps[k]).forEach(function (a) { m[k][a] = maps[k][a].value; }); });
        return { token: up.token, mapping: m, start_date: sd.value, name: nm.value, import_bells: ib.checked, add_rooms: ar.checked, shift: +shift.value || 0, dry_run: dry };
      }
      box.appendChild(h("div", { class: "card" }, h("h2", { style: { marginTop: 0 } }, "Шаг 3. Сопоставление"),
        h("div", { class: "hint" }, "Совпадения найдены автоматически — проверьте и поправьте вручную то, что не найдено. Уроки пропущенных классов и предметов не загружаются.")));
      box.appendChild(section("Классы", "classes", up.classes, optC));
      box.appendChild(section("Предметы", "subjects", up.subjects, optS));
      box.appendChild(section("Учителя", "teachers", up.teachers, optT));
      box.appendChild(section("Кабинеты", "rooms", up.rooms, optR, function (x) { return KIND_NAMES[x.kind] + (x.capacity ? ", " + x.capacity + " мест" : ""); }));
      box.appendChild(h("div", { class: "card" }, h("h3", { style: { marginTop: 0 } }, "Новая версия расписания"),
        h("div", { class: "bar" }, field("Название", nm), field("Действует с", sd)),
        h("label", { style: { display: "block", margin: "4px 0" } }, ar, " Добавить отсутствующие кабинеты в справочник"),
        h("label", { style: { display: "block", margin: "4px 0" } }, ib, " Загрузить звонки из aSc (заменит текущие)"),
        h("label", { class: "f" }, "Сдвиг номеров уроков (если в aSc нулевой урок идёт как «1»): ", shift),
        out, h("div", { class: "bar" }, h("button", { onclick: step2.bind(null, up) }, "Назад"), h("button", { onclick: safe(async function () {
          var r = await POST("/api/schedule/asc/apply", payload(true)); clear(out);
          out.appendChild(h("div", { class: "card" }, h("b", null, "Будет загружено уроков: " + r.items + " (классов: " + r.classes + ")"),
            r.rooms_new.length ? h("div", null, "Новые кабинеты: " + r.rooms_new.map(function (x) { return x.name; }).join(", ")) : null,
            r.problems.length ? h("div", { class: r.overflow ? "warnbox" : "hint" }, h("ul", null, r.problems.slice(0, 80).map(function (p) { return h("li", null, p); }))) : h("div", { class: "pill" }, "Замечаний нет")));
        }) }, "Проверить"), h("button", { class: "pri", onclick: safe(async function () {
          var r = await POST("/api/schedule/asc/apply", payload(false));
          clear(box);
          box.appendChild(h("div", { class: "card" }, h("h2", { style: { marginTop: 0 } }, "Готово: версия расписания создана"), h("div", null, "Загружено уроков: " + r.items + ", добавлено кабинетов: " + r.rooms_added),
            r.problems.length ? h("div", { class: r.overflow ? "warnbox" : "hint" }, h("b", null, "Замечания:"), h("ul", null, r.problems.slice(0, 80).map(function (p) { return h("li", null, p); }))) : null,
            h("div", { class: "bar" }, h("button", { class: "pri", onclick: function () { location.hash = "#/schedule?tab=grid&sid=" + r.id; } }, "Открыть сетку"), h("button", { onclick: step1 }, "Загрузить ещё"))));
        }) }, "Создать версию расписания"))));
    }
    step1();
  }

  // HTTPS и адрес программы (Администрирование)
  async function tabHttps(host) {
    var D = await GET("/api/https");
    var box = h("div"); host.appendChild(box);
    var urls = h("div", { class: "card" }, h("h2", { style: { marginTop: 0 } }, "Адрес программы"),
      h("div", { class: "hint" }, "Сообщите пользователям адрес по имени компьютера — он не меняется при смене IP-адреса."),
      D.urls.map(function (u, i) { return h("div", { style: { fontFamily: "Consolas, monospace", fontWeight: i === 0 ? "700" : "400" } }, u); }));
    box.appendChild(urls);
    var years = sel([["0", "Бессрочный (по умолчанию)"], ["1", "1 год"], ["2", "2 года"], ["5", "5 лет"], ["10", "10 лет"]], "0");
    var names = h("input", { placeholder: "дополнительные имена через пробел, например journal.school.local", style: { width: "100%" } });
    var newca = h("input", { type: "checkbox" });
    var info = D.has_server ? h("div", null,
      h("div", null, "Корневой сертификат школы: ", h("b", null, D.ca ? D.ca.subject : "—"), D.ca ? " · действует до " + (D.ca.not_after === "unlimited" ? "бессрочно" : D.ca.not_after) : ""),
      h("div", null, "Сертификат сервера: имена " + D.server.dns.join(", ") + " · до " + (D.server.not_after === "unlimited" ? "бессрочно" : D.server.not_after)),
      D.server.covers_host ? null : h("div", { class: "warnbox" }, "В сертификате нет имени этого компьютера (" + D.host + ") — выпустите сертификат заново."),
      D.server.expired ? h("div", { class: "warnbox" }, "Срок действия сертификата истёк.") : null,
      D.ca ? h("div", { class: "muted", style: { fontFamily: "Consolas, monospace", fontSize: "11px", wordBreak: "break-all" } }, "SHA-256 корневого: " + D.ca.sha256) : null) : h("div", { class: "muted" }, "Сертификат ещё не создан.");
    var en = h("input", { type: "checkbox", checked: D.enabled, disabled: !D.has_server });
    en.onchange = safe(async function () { await POST("/api/https/enable", { enabled: en.checked }); toast(en.checked ? "HTTPS включён на порту " + D.port : "HTTPS отключён"); route(); });
    box.appendChild(h("div", { class: "card" }, h("h2", { style: { marginTop: 0 } }, "Сертификат безопасности (HTTPS)"),
      h("div", { class: "hint" }, "Программа создаёт собственный корневой сертификат школы и сертификат сервера для адреса https://" + D.host.toUpperCase() + ":" + D.port + ". HTTP и HTTPS работают на одном порту одновременно. Тот же комплект можно импортировать в SchoolTest (на этот же или другой сервер школы)."),
      info,
      h("div", { class: "bar" }, field("Срок действия", years), h("label", { style: { display: "block", margin: "4px 0" } }, newca, " Создать новый корневой сертификат (потребует повторной установки на всех ПК)")), names,
      h("div", { class: "bar" }, h("button", { class: "pri", onclick: safe(async function () {
        if (D.has_ca && newca.checked && !confirmBox("Новый корневой сертификат придётся заново установить на всех компьютерах. Продолжить?")) return;
        toast("Создание ключей — подождите несколько секунд…");
        await POST("/api/https/generate", { years: +years.value, names: names.value, new_ca: newca.checked }); toast("Сертификат создан"); route();
      }) }, D.has_server ? "Перевыпустить сертификат" : "Создать сертификат"),
        h("label", { style: { display: "block", margin: "4px 0" } }, en, " Включить HTTPS"))));
    box.appendChild(h("div", { class: "card" }, h("h2", { style: { marginTop: 0 } }, "Установка на компьютеры школы"),
      h("ol", null, h("li", null, "Скачайте корневой сертификат: ", h("a", { href: "/ca.cer" }, "schoolca.cer"), " (или откройте http://" + D.host.toUpperCase() + ":" + D.port + "/ca.cer на нужном ПК)."),
        h("li", null, "Откройте файл → «Установить сертификат» → «Локальный компьютер» → «Поместить в следующее хранилище» → «Доверенные корневые центры сертификации»."),
        h("li", null, "Перезапустите браузер и откройте https://" + D.host.toUpperCase() + ":" + D.port + ". Для массовой установки используйте install_ca.bat из комплекта экспорта (от имени администратора) или групповую политику.")),
      h("div", { class: "hint" }, "Устанавливайте только schoolca.cer. Закрытые ключи (*.key) никому не передавайте.")));
    box.appendChild(h("div", { class: "card" }, h("h2", { style: { marginTop: 0 } }, "Экспорт и импорт"),
      h("div", { class: "hint" }, "Комплект (ZIP) подходит для SchoolGrade и SchoolTest: корневой сертификат, сертификат сервера и ключи. При импорте на другой компьютер сертификат сервера автоматически выпускается заново для его имени из того же корневого — на ПК пользователей ничего переустанавливать не нужно. Можно импортировать и собственный сертификат: файлы .crt/.pem + .key."),
      h("div", { class: "bar" }, h("button", { disabled: !D.has_server, onclick: function () { download("/api/https/export", { keys: 1 }); } }, "Экспорт с ключами (в тайне!)"),
        h("button", { disabled: !D.has_server, onclick: function () { download("/api/https/export", { keys: 0 }); } }, "Экспорт без ключей"),
        h("button", { onclick: safe(async function () {
          var fs = await pickFile(".zip,.crt,.cer,.pem,.key", true); if (!fs.length) return;
          var files = []; for (var i = 0; i < fs.length; i++) files.push({ name: fs[i].name, data: await fileToB64(fs[i]) });
          var r = await POST("/api/https/import", { files: files });
          toast("Сертификат импортирован" + ((r.warnings || []).length ? ". " + r.warnings.join(" ") : "")); route();
        }) }, "Импорт…"),
        D.has_server ? h("button", { class: "danger", onclick: safe(async function () { if (!confirmBox("Удалить сертификат с этого компьютера?")) return; await DEL("/api/https"); route(); }) }, "Удалить") : null)));
  }

    // ===================================================================== 1.5.1: «Как пользоваться» (руководство по вкладкам, поиск)
  function helpBlock(b) {
    if (typeof b === "string") return h("p", null, b);
    if (b.ol) return h("ol", null, b.ol.map(function (x) { return h("li", null, x); }));
    if (b.ul) return h("ul", null, b.ul.map(function (x) { return h("li", null, x); }));
    if (b.note) return h("div", { class: "help-note" }, h("b", null, "Совет. "), b.note);
    if (b.warn) return h("div", { class: "warnbox" }, h("b", null, "Важно. "), b.warn);
    if (b.go) return h("p", null, h("a", { href: b.go[0] }, "→ " + b.go[1]));
    return null;
  }
  function helpText(b) {
    if (typeof b === "string") return b;
    return [].concat(b.ol || [], b.ul || [], b.note || [], b.warn || [], b.go ? [b.go[1]] : []).join(" ");
  }
  var HELP_ICONS = { college: "graduation-cap", start: "rocket", journal: "book-open", ktp: "list-check", classes: "school", teacher: "chalkboard-user", schedule: "calendar-days", analysis: "chart-pie", admin: "gears", network: "network-wired", kiosk: "display", pulse: "bolt", tests: "square-check", faq: "circle-question" };
  ROUTES.help = async function (params) {
    var H = (window.I18N && I18N.lang() === "be" && window.SG_HELP_BE) || window.SG_HELP || [];
    head("Как пользоваться", "Руководство пользователя SchoolGrade — по разделам (вкладки) и с поиском по всему тексту");
    var q = h("input", { type: "search", placeholder: "Поиск: например, «подгруппы», «пароль», «КТП»", value: params.q || "", style: { width: "320px" } });
    $main.appendChild(h("div", { class: "bar" }, q));
    var tab = params.tab || H[0].id;
    var tabsBox = h("div", { class: "tabs" }), area = h("div", { class: "help" });
    $main.appendChild(tabsBox); $main.appendChild(area);
    function sectionCard(cat, sec, hl) {
      var id = "help-" + cat.id + "-" + H.indexOf(cat) + "-" + cat.sections.indexOf(sec);
      return h("div", { class: "card help-sec", id: id }, h("h3", null, SG.ico(HELP_ICONS[cat.id] || "circle-info"), sec.title, hl ? h("span", { class: "muted", style: { fontWeight: "400" } }, "  · " + cat.title) : null), sec.body.map(helpBlock));
    }
    function draw() {
      clear(tabsBox); clear(area);
      var term = q.value.trim().toLowerCase();
      if (term) {
        var found = 0;
        H.forEach(function (cat) { cat.sections.forEach(function (sec) {
          var text = (sec.title + " " + sec.body.map(helpText).join(" ")).toLowerCase();
          if (text.indexOf(term) >= 0) { found++; area.appendChild(sectionCard(cat, sec, true)); }
        }); });
        if (!found) area.appendChild(h("div", { class: "card muted" }, "Ничего не найдено. Попробуйте другое слово или откройте раздел по вкладкам (очистите поиск)."));
        else area.insertBefore(h("div", { class: "muted", style: { marginBottom: "8px" } }, "Найдено разделов: " + found), area.firstChild);
        return;
      }
      H.forEach(function (c) {
        tabsBox.appendChild(h("a", { href: "javascript:void 0", class: tab === c.id ? "on" : "", onclick: function () { tab = c.id; params.tab = c.id; setParams(params); draw(); window.scrollTo(0, 0); } }, SG.ico(HELP_ICONS[c.id] || "circle-info"), c.title));
      });
      var cat = H.filter(function (c) { return c.id === tab; })[0] || H[0];
      area.appendChild(h("div", { class: "muted", style: { marginBottom: "8px" } }, "Для кого: " + cat.who));
      if (cat.sections.length > 3) {
        area.appendChild(h("div", { class: "card help-toc" }, h("b", null, "В этом разделе: "), cat.sections.map(function (sec, i) {
          return h("a", { href: "javascript:void 0", style: { marginRight: "14px", display: "inline-block" }, onclick: function () {
            var el = area.querySelectorAll(".help-sec")[i]; if (el && el.scrollIntoView) el.scrollIntoView({ behavior: "smooth", block: "start" }); } }, sec.title);
        })));
      }
      cat.sections.forEach(function (sec) { var sc = sectionCard(cat, sec, false); if (cat.id === "college") sc.setAttribute("data-noterms", "1"); area.appendChild(sc); });
    }
    q.oninput = function () { params.q = q.value; setParams(params); draw(); };
    draw();
  };

  var PCS = window.SG_PCS ? window.SG_PCS({ h: h, clear: clear, toast: toast, GET: GET, PUT: PUT, safe: safe, sel: sel, field: field, confirmBox: confirmBox }) : null;
  function dualToggle(a, reload) {
    var cb = h("input", { type: "checkbox", checked: !!a.dual });
    cb.onchange = safe(async function () {
      var on = cb.checked;
      if (!on && !confirmBox("Выключить двойные отметки по предмету «" + a.subject + "»? Уже выставленные двойные отметки сохранятся и будут учитываться в расчётах, новые ставить будет нельзя.")) { cb.checked = true; return; }
      var r = await PUT("/api/assignments/" + a.id + "/dual", { dual: on });
      toast(on ? "Двойные отметки включены: вводите 9/8, 9.8 или 9,8" : "Двойные отметки выключены" + (r.kept ? " (сохранено выставленных: " + r.kept + ")" : ""));
      if (reload) reload();
    });
    return h("label", { class: "pill", title: "Разрешить двойные отметки (например, 9/8) по этому предмету. В расчётах — две отметки. Переключают администратор, заместитель директора, классный руководитель" }, cb, " двойные отметки 9/8");
  }
  if (window.SG_COLLEGE) window.SG_COLLEGE({ S: S, h: h, clear: clear, toast: toast, GET: GET, POST: POST, PUT: PUT, DEL: DEL, safe: safe, sel: sel,
    field: field, modal: modal, head: head, setParams: setParams, ROUTES: ROUTES, confirmBox: confirmBox, route: route, yid: yid, isPro: isPro,
    buildForm: buildForm, loadUnits: loadUnits, unitOpts: unitOpts, printDoc: typeof printDoc === "function" ? printDoc : null, getMain: function () { return $main; } });
  if (window.SG_V20) window.SG_V20({ S: S, h: h, clear: clear, toast: toast, GET: GET, POST: POST, PUT: PUT, DEL: DEL, safe: safe, sel: sel, field: field,
    modal: modal, head: head, setParams: setParams, ROUTES: ROUTES, confirmBox: confirmBox, route: route, yid: yid, reportTable: reportTable,
    download: download, kindsOf: kindsOf, curKind: curKind, loadPeriods: loadPeriods, fmtDate: fmtDate, getMain: function () { return $main; } });
  if (window.SG_EXT20) window.SG_EXT20({ S: S, h: h, clear: clear, toast: toast, GET: GET, POST: POST, PUT: PUT, DEL: DEL, safe: safe, sel: sel, field: field,
    modal: modal, head: head, setParams: setParams, ROUTES: ROUTES, confirmBox: confirmBox, route: route, reportTable: reportTable,
    download: download, fmtDate: fmtDate, pickFile: pickFile, fileToB64: fileToB64, getMain: function () { return $main; } });
  if (window.SG_PULSE) window.SG_PULSE({ S: S, h: h, clear: clear, toast: toast, GET: GET, POST: POST, PUT: PUT, DEL: DEL, safe: safe, sel: sel, field: field,
    modal: modal, head: head, setParams: setParams, ROUTES: ROUTES, confirmBox: confirmBox, getMain: function () { return $main; } });
  boot();
})();
