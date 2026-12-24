/* SchoolGrade 2.0 — колледж и ВУЗ: факультеты и кафедры, нагрузка кафедры, сессия (ведомости, пересдачи),
   задолженности, зачётная книжка. Подключается из app.js через window.SG_COLLEGE(api). ES2017, без библиотек.
   Тексты пишутся «вузовскими» словами; в колледже слова «факультет», «кафедра» заменяет i18n.js (terms.py). */
"use strict";
window.SG_COLLEGE = function (A) {
  var h = A.h, S = A.S, GET = A.GET, POST = A.POST, PUT = A.PUT, DEL = A.DEL, toast = A.toast, clear = A.clear, safe = A.safe;
  var sel = A.sel, field = A.field, modal = A.modal, head = A.head, ROUTES = A.ROUTES, route = A.route;
  function main() { return A.getMain(); }
  function ico(n, c) { return window.SG && SG.ico ? SG.ico(n, c) : ""; }
  function fmtDate(d) { return d ? d.slice(8, 10) + "." + d.slice(5, 7) + "." + d.slice(0, 4) : ""; }
  function notPro() {
    if (A.isPro()) return false;
    main().appendChild(h("div", { class: "card" }, h("h2", { style: { marginTop: 0 } }, "Раздел для колледжей и ВУЗов"),
      h("p", null, "Включается, если в «Администрирование → Поля и страна» выбран тип организации «Колледж» или «Университет / институт / академия».")));
    return true;
  }
  function printBtn(node, title, portrait) {
    return h("button", { onclick: function () { if (A.printDoc) A.printDoc({ node: node, title: title, portrait: portrait }); else window.print(); } }, ico("print", "mr"), "Печать");
  }

  // ------------------------------------------------------------------ факультеты и кафедры
  ROUTES.units = async function () {
    if (notPro()) return;
    var un = S.me.unit_names, can = S.me.user.can_manage;
    head("Факультеты и кафедры", "Группы привязываются к факультету, преподаватели — к кафедре");
    var units = await A.loadUnits(), staff = (await GET("/api/staff")).filter(function (s) { return s.active; });
    var staffOpts = [["", "—"]].concat(staff.map(function (s) { return [s.id, s.short]; }));
    function dlg(kind, u) {
      var f = A.buildForm([{ k: "name", label: "Название", wide: true }, { k: "short", label: "Сокращение" },
        { k: "head_staff_id", label: kind === "faculty" ? "Декан" : "Заведующий кафедрой", type: "select", options: staffOpts },
        { k: "sort", label: "Порядок", type: "number" }], u || { sort: 100 });
      var b = [{ text: "Сохранить", cls: "pri", fn: async function () {
        var v = f.values(); v.kind = kind;
        if (!v.name) throw new Error("Укажите название");
        if (u) await PUT("/api/units/" + u.id, v); else await POST("/api/units", v);
        route();
      } }];
      if (u && S.me.user.can_admin) b.push({ text: "Удалить", cls: "danger", fn: async function () {
        if (!A.confirmBox("Удалить «" + u.name + "»? Группы, преподаватели и пользователи останутся, но без подразделения.")) return false;
        await DEL("/api/units/" + u.id); route();
      } });
      modal(u ? u.name : (kind === "faculty" ? "Новый факультет" : "Новая кафедра"), f, b);
    }
    [["faculty", un.faculties, "building-columns", "Групп"], ["chair", un.chairs, "users", "Преподавателей"]].forEach(function (g) {
      var list = units.filter(function (u) { return u.kind === g[0]; });
      main().appendChild(h("div", { class: "card" },
        h("div", { class: "bar", style: { justifyContent: "space-between" } }, h("h2", { style: { margin: 0 } }, ico(g[2], "mr"), g[1]),
          can ? h("button", { class: "pri", onclick: function () { dlg(g[0], null); } }, ico("plus", "mr"), "Добавить") : null),
        list.length ? h("div", { class: "tw" }, h("table", { class: "t" },
          h("thead", null, h("tr", null, ["Название", "Сокр.", g[0] === "faculty" ? "Декан" : "Заведующий кафедрой", g[3]].map(function (x) { return h("th", null, x); }))),
          h("tbody", null, list.map(function (u) {
            return h("tr", null, h("td", null, can ? h("a", { href: "javascript:void 0", onclick: function () { dlg(g[0], u); } }, u.name) : u.name),
              h("td", null, u.short || ""), h("td", null, u.head || "—"), h("td", { class: "n" }, String(g[0] === "faculty" ? u.n_groups : u.n_staff)));
          })))) : h("div", { class: "muted" }, "Пока не добавлено.")));
    });
    main().appendChild(h("div", { class: "hint" }, "Группу привязывают к факультету в «Классы и нагрузка» (карточка группы), преподавателя к кафедре — в «Сотрудники». " +
      "Декану и заведующему кафедрой назначают роль и подразделение в «Администрирование → Пользователи»: декан работает со всеми группами факультета как куратор, " +
      "заведующий кафедрой видит журналы и нагрузку преподавателей кафедры."));
  };

  // ------------------------------------------------------------------ нагрузка кафедры
  ROUTES.chairload = async function (params) {
    if (notPro()) return;
    var u = S.me.user, units = (await A.loadUnits()).filter(function (x) { return x.kind === "chair"; });
    var unit = params.unit || (u.role === "chair" ? u.unit_id : (units[0] && units[0].id));
    head("Нагрузка кафедры", S.year ? S.year.name + " учебный год" : "");
    if (!unit) { main().appendChild(h("div", { class: "muted" }, "Кафедры не созданы.")); return; }
    var bar = h("div", { class: "bar noprint" });
    if (u.role !== "chair") {
      var us = sel(units.map(function (x) { return [x.id, x.name]; }), unit);
      us.onchange = function () { params.unit = us.value; A.setParams(params); route(); };
      bar.appendChild(us);
    }
    var d = await GET("/api/chair_load", { unit_id: unit, year_id: A.yid() });
    var box = h("div", { class: "card" }, h("h2", { style: { marginTop: 0 } }, d.unit.name || ""),
      h("div", { class: "muted" }, "Всего: " + d.total + " ч в неделю, преподавателей: " + d.staff.length),
      h("div", { class: "tw" }, h("table", { class: "t" }, h("thead", null, h("tr", null, ["Преподаватель", "Должность", "Дисциплина", "Группа", "Часов в неделю"].map(function (x) { return h("th", null, x); }))),
        h("tbody", null, d.staff.map(function (s) {
          var rows = s.items.length ? s.items : [{ subject: "—", class_name: "", hours: "" }];
          return rows.map(function (it, i) {
            return h("tr", null, i ? h("td") : h("td", { rowspan: rows.length }, h("b", null, s.name), h("div", { class: "muted small" }, "итого " + s.hours + " ч")),
              i ? null : h("td", { rowspan: rows.length }, s.position), h("td", null, it.subject + (it.group ? " (" + it.group + ")" : "")),
              h("td", null, it.items === undefined && it.id ? h("a", { href: "#/journal?aid=" + it.id }, it.class_name) : it.class_name), h("td", { class: "n" }, String(it.hours)));
          });
        })))));
    bar.appendChild(printBtn(box, "Нагрузка кафедры", true));
    main().appendChild(bar); main().appendChild(box);
  };

  // ------------------------------------------------------------------ сессия
  async function classesFor() {
    var cl = await GET("/api/classes", { year_id: A.yid() });
    var own = S.me.user.own_classes || [];
    if (!S.me.user.can_manage && S.me.user.role !== "viewer" && S.me.user.role !== "workspace") {
      // преподаватель: группы, где он ведёт дисциплины, и свои (кураторство, деканат)
      return cl;
    }
    return cl.sort(function (a, b) { return (own.indexOf(b.id) >= 0) - (own.indexOf(a.id) >= 0); });
  }
  ROUTES.session = async function (params) {
    if (notPro()) return;
    if (params.item) return sheet(params);
    head("Сессия", "Экзамены, зачёты и дифференцированные зачёты, ведомости и пересдачи");
    var cl = await classesFor();
    if (!cl.length) { main().appendChild(h("div", { class: "muted" }, "Нет доступных групп.")); return; }
    var cid = params.cid || cl[0].id, half = params.half || "h1";
    var cs = sel(cl.map(function (c) { return [c.id, c.name]; }), cid), hs = sel([["h1", "1 семестр"], ["h2", "2 семестр"]], half);
    cs.onchange = hs.onchange = function () { params.cid = cs.value; params.half = hs.value; A.setParams(params); route(); };
    main().appendChild(h("div", { class: "bar noprint" }, cs, hs, h("a", { href: "#/debts?cid=" + cid, class: "btn" }, ico("triangle-exclamation", "mr"), "Задолженности")));
    var d = await GET("/api/session", { class_id: cid, half: half });
    var formOpts = [["", "— нет —"]].concat(Object.keys(d.forms).map(function (k) { return [k, d.forms[k]]; }));
    var tb = h("tbody");
    d.items.forEach(function (it) {
      var row = h("tr");
      var f = sel(formOpts, it.item ? it.item.form : ""), dt = h("input", { type: "date", value: it.item ? it.item.date || "" : "" });
      var ex = h("input", { value: it.item ? it.item.examiner || "" : "", placeholder: it.teacher || "Экзаменатор", style: { width: "160px" } });
      [f, dt, ex].forEach(function (x) { x.disabled = !d.can_plan; });
      var save = safe(async function () {
        await PUT("/api/session/item", { assignment_id: it.assignment_id, half: half, form: f.value, date: dt.value, examiner: ex.value });
        toast("Сохранено"); route();
      });
      if (d.can_plan) { f.onchange = save; dt.onchange = save; ex.onchange = save; }
      var status = it.item ? h("span", null, it.done + " из " + d.students, it.debts ? h("span", { class: "bad" }, " · задолженностей: " + it.debts) : null,
        it.item.closed ? h("span", { class: "muted" }, " · закрыта") : null) : h("span", { class: "muted" }, "—");
      row.appendChild(h("td", null, h("b", null, it.subject), h("div", { class: "muted small" }, it.teacher || "")));
      row.appendChild(h("td", null, f)); row.appendChild(h("td", null, dt)); row.appendChild(h("td", null, ex));
      row.appendChild(h("td", null, status));
      row.appendChild(h("td", null, it.item ? h("a", { href: "#/session?item=" + it.item.id, class: "btn" + (it.can_edit ? " pri" : "") }, ico(it.can_edit ? "pen" : "eye", "mr"), "Ведомость") : null));
      tb.appendChild(row);
    });
    main().appendChild(h("div", { class: "card" }, h("h2", { style: { marginTop: 0 } }, d.class_name + " · " + d.half_name),
      h("div", { class: "tw" }, h("table", { class: "t" }, h("thead", null, h("tr", null, ["Дисциплина", "Форма контроля", "Дата", "Экзаменатор", "Ведомость заполнена", ""].map(function (x) { return h("th", null, x); }))), tb)),
      h("div", { class: "hint" }, d.can_plan ? "Форму контроля и дату назначают администрация и декан. Положительная отметка на экзамене — от " + d.pass_point + " из " + d.scale + "; «н/я» — неявка." :
        "Форму контроля и дату назначает деканат. Ведомость по своей дисциплине заполняет преподаватель.")));
  };

  async function sheet(params) {
    var d = await GET("/api/session/item/" + params.item);
    head("Ведомость: " + d.subject, d.class_name + " · " + d.half_name + " · " + d.form_name,
      h("a", { href: "#/session?cid=" + "&half=" + d.item.half, class: "btn", onclick: function (e) { e.preventDefault(); history.back(); } }, ico("arrow-left", "mr"), "Назад"));
    var vals = d.values, edits = {};
    var dl = h("datalist", { id: "dl-sess" }, vals.map(function (v) { return h("option", { value: v }); }));
    function cell(r, att) {
      var cur = r.attempts[att] || {};
      var prev = att > 1 ? (r.attempts[att - 1] || {}) : null;
      var allowed = att === 1 || (prev && prev.value && isDebt(prev.value));
      if (!d.can_edit || (!allowed && !cur.value)) return h("td", { class: "n" + (cur.value && isDebt(cur.value) ? " bad" : "") }, cur.value || "", cur.date && att > 1 ? h("div", { class: "muted small" }, fmtDate(cur.date)) : null);
      var inp = h("input", { value: cur.value || "", list: "dl-sess", style: { width: "92px", textAlign: "center" } });
      inp.oninput = function () { edits[r.student_id + ":" + att] = { student_id: r.student_id, attempt: att, value: inp.value }; };
      return h("td", { class: "n" }, inp);
    }
    function isDebt(v) {
      if (v === "н/я" || v === "не зачтено") return true;
      return d.item.form !== "credit" && /^\d+$/.test(v) && +v < d.pass_point;
    }
    var tb = h("tbody", null, d.rows.map(function (r, i) {
      return h("tr", { class: r.left ? "muted" : "" }, h("td", { class: "n" }, i + 1),
        h("td", null, h("a", { href: "#/recordbook?sid=" + r.student_id }, r.name), r.left ? " (выбыл)" : ""),
        cell(r, 1), cell(r, 2), cell(r, 3), h("td", { class: "n" + (r.debt ? " bad" : "") }, h("b", null, r.final || "")));
    }));
    var stats = { ok: 0, debt: 0, none: 0 };
    d.rows.forEach(function (r) { if (!r.final) stats.none++; else if (r.debt) stats.debt++; else stats.ok++; });
    var box = h("div", { class: "card" },
      h("div", { class: "print-only" }, h("div", null, d.school), h("h2", null, "Ведомость: " + d.form_name.toLowerCase()),
        h("div", null, "Дисциплина: " + d.subject + ". Группа: " + d.class_name + ". " + d.half_name + "."),
        h("div", null, "Экзаменатор: " + (d.item.examiner || d.teacher || "") + (d.item.date ? ". Дата: " + fmtDate(d.item.date) : ""))),
      h("div", { class: "tw" }, h("table", { class: "t" },
        h("thead", null, h("tr", null, ["№", "ФИО", "Основная сдача", "Пересдача 1", "Пересдача 2", "Итог"].map(function (x) { return h("th", null, x); }))), tb)),
      h("div", { class: "muted", style: { marginTop: "8px" } }, "Сдали: " + stats.ok + ", задолженностей: " + stats.debt + ", не заполнено: " + stats.none),
      h("div", { class: "print-only", style: { marginTop: "24px" } }, "Экзаменатор ____________________        Декан ____________________"),
      dl);
    var bar = h("div", { class: "bar noprint" });
    if (d.can_edit) bar.appendChild(h("button", { class: "pri", onclick: safe(async function () {
      var list = Object.keys(edits).map(function (k) { return edits[k]; });
      if (!list.length) { toast("Изменений нет"); return; }
      await PUT("/api/session/item/" + d.item.id + "/marks", { marks: list }); toast("Сохранено"); route();
    }) }, ico("floppy-disk", "mr"), "Сохранить"));
    if (d.can_close) bar.appendChild(h("button", { onclick: safe(async function () {
      if (!d.item.closed && !A.confirmBox("Закрыть ведомость? После закрытия изменения вносит только администрация.")) return;
      await POST("/api/session/item/" + d.item.id + "/close", { closed: !d.item.closed }); route();
    }) }, ico(d.item.closed ? "lock-open" : "lock", "mr"), d.item.closed ? "Открыть ведомость" : "Закрыть ведомость"));
    bar.appendChild(printBtn(box, "Ведомость " + d.subject, true));
    main().appendChild(bar);
    main().appendChild(h("div", { class: "hint noprint" }, d.item.form === "credit" ? "Ввод: «зачтено», «не зачтено» или «н/я» (можно коротко: зач, незач, ня)." :
      "Ввод: отметка от 1 до " + (d.values.length - 1) + " или «н/я». Положительная — от " + d.pass_point + ". Пересдача открывается после неудовлетворительного результата или неявки." +
      (d.item.closed ? " Ведомость закрыта." : "")));
    main().appendChild(box);
  }

  // ------------------------------------------------------------------ задолженности
  ROUTES.debts = async function (params) {
    if (notPro()) return;
    head("Задолженности по сессии", S.year ? S.year.name + " учебный год" : "");
    var cl = await classesFor();
    var cs = sel([["", "Все доступные группы"]].concat(cl.map(function (c) { return [c.id, c.name]; })), params.cid || "");
    var hs = sel([["", "Оба семестра"], ["h1", "1 семестр"], ["h2", "2 семестр"]], params.half || "");
    cs.onchange = hs.onchange = function () { params.cid = cs.value; params.half = hs.value; A.setParams(params); route(); };
    var d = await GET("/api/session/debts", { year_id: A.yid(), class_id: params.cid || "", half: params.half || "" });
    var box = h("div", { class: "card" }, h("div", { class: "print-only" }, h("h2", null, "Задолженности по итогам сессии")),
      d.rows.length ? h("div", { class: "tw" }, h("table", { class: "t" },
        h("thead", null, h("tr", null, ["Группа", "Студент", "Дисциплина", "Форма", "Семестр", "Результат", ""].map(function (x) { return h("th", null, x); }))),
        h("tbody", null, d.rows.map(function (r) {
          return h("tr", null, h("td", null, r.class_name), h("td", null, h("a", { href: "#/recordbook?sid=" + r.student_id }, r.student)), h("td", null, r.subject),
            h("td", null, r.form), h("td", null, r.half), h("td", { class: "n bad" }, r.value, h("div", { class: "muted small" }, r.attempt)),
            h("td", null, h("a", { href: "#/session?item=" + r.item_id }, "ведомость")));
        })))) : h("div", { class: "ok" }, "Задолженностей нет."));
    main().appendChild(h("div", { class: "bar noprint" }, cs, hs, printBtn(box, "Задолженности по сессии")));
    main().appendChild(box);
  };

  // ------------------------------------------------------------------ зачётная книжка
  ROUTES.recordbook = async function (params) {
    if (notPro()) return;
    if (!params.sid) { head("Зачётная книжка"); main().appendChild(h("div", { class: "muted" }, "Откройте карточку студента и нажмите «Зачётная книжка».")); return; }
    var d = await GET("/api/students/" + params.sid + "/record_book");
    head("Зачётная книжка", d.student, h("button", { onclick: function () { history.back(); } }, ico("arrow-left", "mr"), "Назад"));
    var box = h("div", null, h("div", { class: "print-only" }, h("h2", null, "Зачётная книжка: " + d.student)));
    if (!d.terms.length) box.appendChild(h("div", { class: "muted" }, "Сессий пока не было."));
    d.terms.forEach(function (t) {
      box.appendChild(h("div", { class: "card" }, h("h3", { style: { marginTop: 0 } }, t.year + " · " + t.course + " курс · " + t.half + " · " + t.class_name),
        h("div", { class: "tw" }, h("table", { class: "t" }, h("thead", null, h("tr", null, ["Дисциплина", "Форма контроля", "Часов в неделю", "Отметка", "Дата", "Экзаменатор"].map(function (x) { return h("th", null, x); }))),
          h("tbody", null, t.lines.map(function (l) {
            return h("tr", null, h("td", null, l.subject), h("td", null, l.form), h("td", { class: "n" }, String(l.hours || "")),
              h("td", { class: "n" + (l.debt ? " bad" : "") }, h("b", null, l.value || "—"), l.attempt > 1 ? h("div", { class: "muted small" }, "пересдача " + (l.attempt - 1)) : null),
              h("td", { class: "n" }, fmtDate(l.date)), h("td", null, l.examiner || ""));
          }))))));
    });
    main().appendChild(h("div", { class: "bar noprint" }, printBtn(box, "Зачётная книжка " + d.student, true)));
    main().appendChild(box);
  };
};
