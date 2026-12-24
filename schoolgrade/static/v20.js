/* SchoolGrade 2.0, этап 7 — центр уведомлений, комментарии к отметкам, заметки об ученике, чек-лист закрытия периода,
   сводка мониторинга по учителям, журнал входов, проверка готовности, «Что нового», журнал на планшете.
   Подключается из app.js через window.SG_V20(api). ES2017, без библиотек. */
"use strict";
window.SG_V20 = function (A) {
  var h = A.h, S = A.S, GET = A.GET, POST = A.POST, PUT = A.PUT, DEL = A.DEL, toast = A.toast, clear = A.clear, safe = A.safe;
  var sel = A.sel, field = A.field, modal = A.modal, head = A.head, ROUTES = A.ROUTES, HOOKS = S.hooks;
  function main() { return A.getMain(); }
  function ico(n, c) { return window.SG && SG.ico ? SG.ico(n, c) : ""; }
  var fmtDate = A.fmtDate;

  // ================================================================ центр уведомлений
  var NT = { items: [], t: 0, open: false };
  async function loadNotes(force) {
    if (!force && Date.now() - NT.t < 60000) return NT.items;
    try { var r = await GET("/api/notifications"); NT.items = r.items || []; NT.t = Date.now(); } catch (e) { /* без связи */ }
    return NT.items;
  }
  function bell(slot) {
    clear(slot);
    var n = NT.items.length;
    var b = h("button", { type: "button", class: "bell-btn" + (n ? " has" : ""), title: "Уведомления", "aria-label": "Уведомления: " + n, onclick: function (e) { e.stopPropagation(); panel(slot); } },
      ico("bell"), n ? h("span", { class: "bell-n" }, n > 99 ? "99+" : String(n)) : null);
    slot.appendChild(b);
  }
  function noteRow(it, after) {
    var acts = h("div", { class: "nt-acts" },
      it.event !== "msg" ? h("button", { class: "sm", title: "Напомнить позже", onclick: function (e) { e.stopPropagation(); snoozeMenu(it, e.currentTarget, after); } }, ico("clock")) : null,
      h("button", { class: "sm", title: it.event === "msg" ? "Прочитано" : "Скрыть, пока причина не изменится", onclick: safe(async function (e) {
        e.stopPropagation(); await POST("/api/notifications/dismiss", { id: it.id, sig: it.sig }); NT.t = 0; await loadNotes(true); after();
      }) }, ico(it.event === "msg" ? "check" : "xmark")));
    return h("div", { class: "nt-row " + (it.level || ""), onclick: function () { if (it.link) location.hash = it.link.replace(/^#/, "#"); closePanel(); } },
      h("div", { class: "nt-txt" }, it.text, it.from ? h("small", { class: "muted" }, " — " + it.from) : null), acts);
  }
  function snoozeMenu(it, anchor, after) {
    var m = h("div", { class: "nt-snooze" });
    [["hour", "Через час"], ["day", "Завтра"], ["week", "Через неделю"]].forEach(function (x) {
      m.appendChild(h("button", { class: "sm", onclick: safe(async function (e) {
        e.stopPropagation(); await POST("/api/notifications/snooze", { id: it.id, "for": x[0] }); NT.t = 0; await loadNotes(true); after();
      }) }, x[1]));
    });
    anchor.parentNode.appendChild(m);
  }
  var $panel = null;
  function closePanel() { if ($panel) { $panel.remove(); $panel = null; } }
  function panel(slot) {
    if ($panel) { closePanel(); return; }
    $panel = h("div", { class: "nt-panel", onclick: function (e) { e.stopPropagation(); } });
    function draw() {
      clear($panel);
      $panel.appendChild(h("div", { class: "nt-head" }, h("b", null, "Уведомления"), h("span", { class: "sp" }),
        S.me.user.can_manage ? h("a", { href: "#/admin?tab=notify", onclick: closePanel }, "Настроить") : null));
      if (!NT.items.length) $panel.appendChild(h("div", { class: "muted", style: { padding: "12px" } }, "Новых уведомлений нет."));
      NT.items.forEach(function (it) { $panel.appendChild(noteRow(it, function () { draw(); refreshBells(); })); });
    }
    draw();
    document.body.appendChild($panel);
    var r = slot.getBoundingClientRect();
    $panel.style.top = Math.round(r.bottom + 6) + "px";
    $panel.style.left = Math.round(Math.min(r.left, window.innerWidth - 380)) + "px";
  }
  document.addEventListener("click", closePanel);
  function refreshBells() { Array.prototype.forEach.call(document.querySelectorAll(".notif-slot"), bell); }
  HOOKS.shell.push(function () { loadNotes(false).then(refreshBells); refreshBells(); });
  setInterval(function () { if (S.me) loadNotes(true).then(refreshBells); }, 5 * 60000);

  HOOKS.home.push(function (box) {
    var card = h("div", { class: "card attn", style: { display: "none" } });
    box.appendChild(card);
    loadNotes(true).then(function (items) {
      refreshBells();
      if (!items.length) return;
      card.style.display = "";
      card.appendChild(h("h2", { style: { marginTop: 0 } }, ico("triangle-exclamation", "mr"), "Требует внимания"));
      var list = h("div");
      card.appendChild(list);
      function draw() { clear(list); NT.items.slice(0, 12).forEach(function (it) { list.appendChild(noteRow(it, function () { draw(); refreshBells(); if (!NT.items.length) card.style.display = "none"; })); }); }
      draw();
      if (items.length > 12) card.appendChild(h("div", { class: "hint" }, "Ещё " + (items.length - 12) + " — в колокольчике вверху меню."));
    });
  });

  // настройки событий (Администрирование → Уведомления)
  HOOKS.adminTabs.push({ id: "notify", title: "Уведомления", icon: "bell", render: async function (box) {
    var D = await GET("/api/notify/rules");
    var who = { teacher: "Учителю", classteacher: "Классному руководителю", manage: "Администрации" };
    var rows = D.events.map(function (e) {
      var on = h("input", { type: "checkbox", checked: e.on });
      var ins = e.params.map(function (p) { var i = h("input", { type: "number", min: 1, max: 1000, value: e.values[p.k] == null ? "" : e.values[p.k], style: { width: "80px" } }); i.dataset.k = p.k; return field(p.label, i); });
      var tr = h("tr", null, h("td", null, h("label", null, on, " ", e.name)), h("td", null, who[e.who]), h("td", null, ins.length ? h("div", { class: "bar" }, ins) : h("span", { class: "muted" }, "без порога")));
      tr._e = e; tr._on = on; tr._ins = ins;
      return tr;
    });
    box.appendChild(h("div", { class: "card" }, h("h2", { style: { marginTop: 0 } }, "Центр уведомлений"),
      h("p", { class: "muted" }, "Уведомления видны в колокольчике вверху меню и в блоке «Требует внимания» на главной. Событие проверяется, только когда оно включено и заданы все его пороги: значений по умолчанию нет. Уведомление пропадает само, когда причина устранена."),
      h("div", { class: "tw" }, h("table", { class: "t" }, h("thead", null, h("tr", null, h("th", null, "Событие"), h("th", null, "Кому"), h("th", null, "Порог"))), h("tbody", null, rows))),
      S.me.user.can_admin ? h("div", { class: "bar" }, h("button", { class: "pri", onclick: safe(async function () {
        var ev = {};
        rows.forEach(function (tr) {
          var x = { on: tr._on.checked };
          tr._ins.forEach(function (lb) { var i = lb.querySelector("input"); x[i.dataset.k] = i.value; });
          ev[tr._e.id] = x;
        });
        await PUT("/api/notify/rules", { events: ev }); toast("Сохранено"); NT.t = 0;
      }) }, "Сохранить")) : null));
  } });

  // ================================================================ «Что нового» — только администратору, один раз на версию
  HOOKS.boot.push(safe(async function () {
    if (!S.me.user.can_admin) return;
    var W = await GET("/api/whatsnew");
    if (!W.show) return;
    var c = W.changes[0];
    modal("Что нового в SchoolGrade " + c.version, h("div", null, h("ul", null, c.items.map(function (x) { return h("li", null, x); })),
      h("div", { class: "hint" }, "Этот список показывается только администратору один раз после обновления. Его можно открыть снова в «О программе».")),
      [{ text: "Понятно", cls: "pri", fn: async function () { await POST("/api/whatsnew/seen", {}); } }]);
  }));
  var aboutOrig = ROUTES.about;
  if (aboutOrig) ROUTES.about = async function (p) {
    await aboutOrig(p);
    var W = await GET("/api/whatsnew");
    main().appendChild(h("div", { class: "card" }, h("h2", { style: { marginTop: 0 } }, "Что нового"),
      W.changes.map(function (c) { return h("div", null, h("b", null, "Версия " + c.version), h("ul", null, c.items.map(function (x) { return h("li", null, x); }))); })));
  };

  // ================================================================ комментарии к отметкам и журнал на планшете
  var TPL = null;
  async function templates() { if (!TPL) TPL = await GET("/api/comment_templates"); return TPL; }
  var commentDialog = safe(async function (ctx, inp) {
    var T = await templates();
    var key = ctx.key, J = ctx.J;
    var cur = (J.comments || {})[key] || "";
    var ta = h("textarea", { rows: 3, maxlength: 300, style: { width: "100%" } }, cur);
    var chips = h("div", { class: "chips" });
    T.common.concat(T.mine).forEach(function (t) {
      chips.appendChild(h("button", { type: "button", class: "sm", onclick: function () { ta.value = ta.value ? ta.value.replace(/\s+$/, "") + "; " + t : t; ta.focus(); } }, t));
    });
    var mineIn = h("input", { placeholder: "Свой шаблон", maxlength: 120 });
    modal("Комментарий к отметке «" + inp.value + "» — " + ctx.s.name + ", " + fmtDate(ctx.l.date), h("div", null,
      h("p", { class: "muted", style: { marginTop: 0 } }, "Комментарий видят только автор отметки и администратор. Он не печатается и не выгружается."),
      ta, h("div", { style: { margin: "8px 0 4px" } }, h("b", null, "Шаблоны")), chips,
      h("div", { class: "bar" }, mineIn, h("button", { class: "sm", onclick: safe(async function () {
        var v = mineIn.value.trim(); if (!v) return;
        T.mine = T.mine.concat([v]); await PUT("/api/comment_templates", { mine: T.mine });
        chips.appendChild(h("button", { type: "button", class: "sm", onclick: function () { ta.value = ta.value ? ta.value + "; " + v : v; } }, v)); mineIn.value = "";
      }) }, ico("plus", "mr"), "Добавить в мои шаблоны"))),
      [{ text: "Сохранить", cls: "pri", fn: async function () {
        var r = await PUT("/api/marks/comment", { lesson_id: ctx.l.id, student_id: ctx.s.id, comment: ta.value });
        J.comments = J.comments || {};
        if (r.comment) J.comments[key] = r.comment; else delete J.comments[key];
        markCell(inp, inp.parentNode, ctx);
      } }, cur ? { text: "Удалить комментарий", cls: "danger", fn: async function () {
        await PUT("/api/marks/comment", { lesson_id: ctx.l.id, student_id: ctx.s.id, comment: "" });
        delete J.comments[key]; markCell(inp, inp.parentNode, ctx);
      } } : null].filter(Boolean));
  });
  function markCell(inp, td, ctx) {
    var c = (ctx.J.comments || {})[ctx.key];
    td.classList.toggle("has-cmt", !!c);
    if (c) td.title = "Комментарий: " + c; else td.removeAttribute("title");
  }
  function tablet() { return document.documentElement.getAttribute("data-tablet") === "1"; }
  var $pad = null;
  function closePad() { if ($pad) { $pad.remove(); $pad = null; } }
  function pad(inp, ctx) {
    closePad();
    var scale = (S.me.rules && S.me.rules.grade_scale) || 10;
    var vals = [];
    for (var i = 1; i <= scale; i++) vals.push(String(i));
    vals = vals.concat(["н", "зач", "незач", "осв"]);
    $pad = h("div", { class: "mark-pad", onclick: function (e) { e.stopPropagation(); } });
    $pad.appendChild(h("div", { class: "mp-head" }, h("b", null, ctx.s.name), h("span", { class: "muted" }, " · " + fmtDate(ctx.l.date)), h("span", { class: "sp" }),
      h("button", { class: "sm", "aria-label": "Закрыть", onclick: closePad }, ico("xmark"))));
    var grid = h("div", { class: "mp-grid" });
    function put(v) { inp.value = v; inp.dispatchEvent(new Event("change")); closePad(); }
    vals.forEach(function (v) { grid.appendChild(h("button", { type: "button", class: "mp-b " + (/^\d+$/.test(v) ? "lv" + v : ""), onclick: function () { put(v); } }, v)); });
    grid.appendChild(h("button", { type: "button", class: "mp-b danger", onclick: function () { put(""); } }, ico("eraser", "mr"), "Очистить"));
    $pad.appendChild(grid);
    if (inp.value) $pad.appendChild(h("button", { type: "button", class: "sm", style: { marginTop: "6px" }, onclick: function () { closePad(); commentDialog(ctx, inp); } }, ico("comment", "mr"), "Комментарий"));
    document.body.appendChild($pad);
  }
  document.addEventListener("click", closePad);
  HOOKS.cell.push(function (inp, td, ctx) {
    markCell(inp, td, ctx);
    if (!ctx.canEdit) return;
    var open = function (e) {
      if (!inp.value) { toast("Сначала поставьте отметку — комментарий относится к ней", true); return; }
      if (e) e.preventDefault();
      commentDialog(ctx, inp);
    };
    inp.addEventListener("contextmenu", function (e) { e.preventDefault(); open(e); });
    inp.addEventListener("dblclick", function (e) { if (inp.value) open(e); });
    var lt = null;
    inp.addEventListener("touchstart", function () { lt = setTimeout(function () { lt = null; if (!tablet()) open(); }, 650); }, { passive: true });
    inp.addEventListener("touchend", function () { if (lt) clearTimeout(lt); });
    inp.addEventListener("click", function (e) {
      if (!tablet()) return;
      e.stopPropagation(); inp.blur(); pad(inp, ctx);
    });
    if (tablet()) inp.setAttribute("inputmode", "none");
  });

  // ================================================================ заметки об ученике
  var notesDialog = safe(async function (sid, name, after) {
    var D = await GET("/api/students/" + sid + "/notes");
    var list = h("div", { class: "notes" });
    function draw() {
      clear(list);
      if (!D.items.length) list.appendChild(h("div", { class: "muted" }, "Заметок пока нет."));
      D.items.forEach(function (n) {
        list.appendChild(h("div", { class: "note " + (n.shared ? "shared" : "personal") },
          h("div", { class: "note-h" }, h("span", { class: "pill" + (n.shared ? " ok" : "") }, n.shared ? "общая" : "личная"), h("b", null, n.author),
            h("span", { class: "muted" }, " · " + A.fmtDate((n.updated_at || "").slice(0, 10)) + " " + (n.updated_at || "").slice(11, 16)), h("span", { class: "sp" }),
            n.can_edit ? h("button", { class: "sm", title: "Изменить", onclick: function () { edit(n); } }, ico("pen")) : null,
            n.can_edit ? h("button", { class: "sm danger", title: "Удалить", onclick: safe(async function () {
              if (!A.confirmBox("Удалить заметку?")) return; await DEL("/api/notes/" + n.id); await reload();
            }) }, ico("trash-can")) : null),
          h("div", { class: "note-t" }, n.text)));
      });
    }
    async function reload() { D = await GET("/api/students/" + sid + "/notes"); draw(); if (after) after(); }
    function edit(n) {
      ta.value = n ? n.text : ""; shared.checked = n ? n.shared : false; shared.disabled = !!(n && !n.mine); editing = n; ta.focus();
      saveBtn.textContent = n ? "Сохранить изменения" : "Добавить заметку";
    }
    var editing = null;
    var ta = h("textarea", { rows: 3, maxlength: 4000, style: { width: "100%" }, placeholder: "Например: хорошо работает в паре, лучше спрашивать устно" });
    var shared = h("input", { type: "checkbox" });
    var saveBtn = h("button", { class: "pri", onclick: safe(async function () {
      if (!ta.value.trim()) return;
      if (editing) await PUT("/api/notes/" + editing.id, { text: ta.value, shared: shared.checked });
      else await POST("/api/students/" + sid + "/notes", { text: ta.value, shared: shared.checked });
      edit(null); await reload(); toast("Сохранено");
    }) }, "Добавить заметку");
    draw();
    modal("Заметки: " + name, h("div", null,
      h("p", { class: "muted", style: { marginTop: 0 } }, "Личную заметку видите только вы. Общую — учителя, которые ведут у класса, и классный руководитель. Заметки сохраняются при переводе в другой класс, не печатаются и не выгружаются."),
      D.left ? h("div", { class: "hint" }, "Учащийся выбыл: заметки видит только администратор.") : null,
      list, h("div", { class: "card", style: { marginTop: "10px" } }, ta,
        h("div", { class: "bar" }, D.can_shared ? h("label", null, shared, " общая (видят учителя класса)") : null, h("span", { class: "sp" }), saveBtn))), []);
  });
  HOOKS.name.push(function (td, ctx) {
    var has = (ctx.J.noted || []).indexOf(ctx.s.id) >= 0;
    var b = h("button", { type: "button", class: "note-ic" + (has ? " on" : ""), title: has ? "Есть заметки об учащемся" : "Заметки об учащемся", onclick: function (e) {
      e.stopPropagation(); notesDialog(ctx.s.id, ctx.s.name, function () { b.classList.add("on"); });
    } }, ico("note-sticky"));
    td.appendChild(b);
  });
  HOOKS.card.push(function (sid, name) { notesDialog(sid, name); });

  // ================================================================ чек-лист закрытия периода
  ROUTES.close = async function (params) {
    await A.loadPeriods();
    head("Закрытие периода", "Что проверить перед закрытием четверти (полугодия) или года");
    var ks = A.kindsOf().concat([["year", "Учебный год"]]);
    var k = sel(ks, params.kind || A.curKind());
    var area = h("div");
    main().appendChild(h("div", { class: "bar" }, k, h("button", { class: "pri", onclick: safe(go) }, "Проверить")));
    main().appendChild(area);
    k.onchange = safe(go);
    async function go() {
      params.kind = k.value; A.setParams(params);
      var D = await GET("/api/close", { year_id: A.yid(), kind: k.value });
      clear(area);
      area.appendChild(h("div", { class: "card" }, h("div", { class: "bar" }, h("b", null, "Выполнено " + D.done + " из " + D.total), h("div", { class: "progress", style: { flex: "1" } },
        h("i", { style: { width: Math.round(100 * D.done / Math.max(1, D.total)) + "%" } }))),
        D.items.map(function (it) {
          var mark = it.auto ? h("span", { class: "ck " + (it.ok ? "ok" : "bad") }, ico(it.ok ? "circle-check" : "triangle-exclamation")) :
            h("input", { type: "checkbox", checked: it.ok, disabled: !D.can_manual, onchange: safe(async function (e) {
              await PUT("/api/close/manual", { year_id: A.yid(), kind: D.kind, id: it.id, done: e.target.checked }); go();
            }) });
          return h("div", { class: "ck-row" + (it.ok ? " ok" : "") }, mark, h("div", { class: "ck-t" },
            h("div", null, it.link && !it.ok ? h("a", { href: it.link }, it.title) : it.title, it.auto ? null : h("small", { class: "muted" }, "  (отмечается вручную)")),
            it.details.length ? h("ul", { class: "ck-d" }, it.details.map(function (d) { return h("li", null, d); }), it.more ? h("li", { class: "muted" }, "и ещё " + it.more) : null) : null));
        }),
        D.can_items ? h("div", { class: "bar", style: { marginTop: "10px" } }, h("button", { onclick: function () { itemsDialog(D, go); } }, ico("list-check", "mr"), "Свои пункты")) : null));
    }
    safe(go)();
  };
  function itemsDialog(D, after) {
    var custom = D.items.filter(function (i) { return i.custom; });
    var ta = h("textarea", { rows: 6, style: { width: "100%" }, placeholder: "Каждый пункт с новой строки" }, custom.map(function (i) { return i.title; }).join("\n"));
    modal("Свои пункты чек-листа", h("div", null, h("p", { class: "muted" }, "Ручные пункты для всех периодов, например «Протокол педсовета подписан»."), ta),
      [{ text: "Сохранить", cls: "pri", fn: async function () {
        var lines = ta.value.split("\n").map(function (x) { return x.trim(); }).filter(Boolean);
        await PUT("/api/close/items", { items: lines.map(function (t) { var old = custom.filter(function (c) { return c.title === t; })[0]; return { id: old ? old.id : null, title: t }; }) });
        after();
      } }]);
  }

  // ================================================================ сводка мониторинга по учителям
  ROUTES.monitor_teachers = async function (params) {
    head("Сводка по учителям за неделю", "Темы, отметки и пропуски по всем нагрузкам учителя; напоминание уходит в его центр уведомлений");
    var t = new Date(), wk = new Date(t.getTime() - 6 * 864e5);
    var from = h("input", { type: "date", value: params.from || wk.toISOString().slice(0, 10) }), to = h("input", { type: "date", value: params.to || t.toISOString().slice(0, 10) });
    var area = h("div");
    var args = function () { return { year_id: A.yid(), from: from.value, to: to.value }; };
    main().appendChild(h("div", { class: "bar" }, field("с", from), field("по", to), h("button", { class: "pri", onclick: safe(go) }, "Сформировать"),
      h("button", { onclick: function () { A.download("/api/reports/monitor_teachers", Object.assign(args(), { format: "xlsx" })); } }, "Excel"),
      h("a", { class: "btn", href: "#/monitor" }, "← Мониторинг журнала")));
    main().appendChild(area);
    async function go() {
      var a = args(); A.setParams(a);
      var rep = await GET("/api/reports/monitor_teachers", a);
      clear(area).appendChild(A.reportTable(rep));
      var trs = area.querySelectorAll("tbody tr");
      rep.teachers.forEach(function (tch, i) {
        var tr = trs[i]; if (!tr || !tch.issues.length) return;
        tr.appendChild(h("td", null, h("button", { class: "sm", onclick: function () { remind(tch); } }, ico("bell", "mr"), "Напомнить")));
      });
    }
    function remind(tch) {
      var ta = h("textarea", { rows: 3, maxlength: 300, style: { width: "100%" } }, "Пожалуйста, заполните журнал: " + tch.issues.join(", ") + ".");
      modal("Напоминание: " + tch.name, h("div", null, h("p", { class: "muted" }, "Учитель увидит напоминание в колокольчике и на главной."), ta),
        [{ text: "Отправить", cls: "pri", fn: async function () { await POST("/api/notify/remind", { staff_id: tch.staff_id, text: ta.value, link: "#/journal" }); toast("Напоминание отправлено"); } }]);
    }
    safe(go)();
  };

  // ================================================================ журнал входов
  HOOKS.adminTabs.push({ id: "logins", title: "Журнал входов", icon: "user-shield", dept: true, render: async function (box, params) {
    var t = new Date(), m = new Date(t.getTime() - 30 * 864e5);
    var from = h("input", { type: "date", value: m.toISOString().slice(0, 10) }), to = h("input", { type: "date", value: t.toISOString().slice(0, 10) });
    var kind = sel([["all", "Все события"], ["suspicious", "Только подозрительные"], ["fail", "Неверные пароли"], ["newip", "Вход с нового компьютера"],
      ["mass", "Массовые изменения"], ["delete", "Удаления"], ["login", "Входы"]], "suspicious");
    var who = h("input", { placeholder: "Логин", style: { width: "140px" } });
    var area = h("div");
    var args = function () { return { from: from.value, to: to.value, kind: kind.value, login: who.value }; };
    box.appendChild(h("div", { class: "bar" }, field("с", from), field("по", to), kind, who, h("button", { class: "pri", onclick: safe(go) }, "Показать"),
      h("button", { onclick: function () { A.download("/api/logins", Object.assign(args(), { format: "xlsx" })); } }, "Excel")));
    box.appendChild(area);
    var KN = { fail: ["Неверный пароль", "bad"], newip: ["Новый компьютер", "warn"], login: ["Вход", ""], mass: ["Массовое изменение", "warn"], delete: ["Удаление", "warn"], password: ["Пароль", ""] };
    async function go() {
      var D = await GET("/api/logins", args());
      clear(area);
      area.appendChild(h("div", { class: "hint" }, "Подозрительных событий за период: " + D.suspicious + ". Подробный список всех действий — во вкладке «Журнал действий»."));
      area.appendChild(D.items.length ? h("div", { class: "tw" }, h("table", { class: "t" }, h("thead", null, h("tr", null, ["Время", "Логин", "Компьютер (IP)", "Событие", "Подробности"].map(function (x) { return h("th", null, x); }))),
        h("tbody", null, D.items.map(function (x) {
          return h("tr", null, h("td", null, x.ts), h("td", null, x.login), h("td", null, x.ip), h("td", null, h("span", { class: "pill " + (KN[x.kind] || ["", ""])[1] }, (KN[x.kind] || [x.kind])[0])), h("td", null, x.note));
        })))) : h("div", { class: "card muted" }, "Событий нет."));
    }
    safe(go)();
  } });

  // ================================================================ проверка готовности
  HOOKS.adminTabs.push({ id: "ready", title: "Проверка готовности", icon: "stethoscope", render: async function (box) {
    var area = h("div");
    box.appendChild(h("div", { class: "bar" }, h("button", { class: "pri", onclick: safe(go) }, ico("arrows-rotate", "mr"), "Всё ли работает? Проверить")));
    box.appendChild(area);
    var IC = { ok: ["circle-check", "ok"], warn: ["triangle-exclamation", "warn"], bad: ["triangle-exclamation", "bad"], info: ["circle-info", "info"] };
    async function go() {
      var D = await GET("/api/readiness");
      clear(area).appendChild(h("div", { class: "card" }, D.checks.map(function (c) {
        var i = IC[c.state] || IC.info;
        return h("div", { class: "ck-row" }, h("span", { class: "ck " + i[1] }, ico(i[0])), h("div", { class: "ck-t" }, h("div", null, h("b", null, c.title), " — ", c.text),
          c.fix ? h("div", { class: "hint" }, c.fix) : null));
      })));
    }
    safe(go)();
  } });
};
