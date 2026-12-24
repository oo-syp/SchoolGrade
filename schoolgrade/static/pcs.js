/* SchoolGrade 1.7.4 — номера ПК учащихся: план кабинета (визуальный редактор) и рассадка по ПК.
   Подключается из app.js через window.SG_PCS(api). ES2017, без библиотек. */
"use strict";
window.SG_PCS = function (A) {
  var h = A.h, GET = A.GET, PUT = A.PUT, toast = A.toast, clear = A.clear, safe = A.safe, sel = A.sel, confirmBox = A.confirmBox;
  var KINDS = {
    pc: { name: "ПК учащегося", ico: "display", w: 1, h: 1 },
    teacher: { name: "ПК учителя", ico: "person-chalkboard", w: 1.5, h: 1 },
    desk: { name: "Стол / парта", ico: "table-cells", w: 2, h: 1 },
    board: { name: "Доска", ico: "chalkboard-user", w: 4, h: 0.5 },
    door: { name: "Дверь", ico: "door-open", w: 1, h: 0.5 },
    window: { name: "Окно", ico: "sun", w: 2, h: 0.5 },
    cabinet: { name: "Шкаф", ico: "box-archive", w: 1, h: 1 }
  };
  var ORDER = ["pc", "teacher", "desk", "board", "door", "window", "cabinet"];

  function ico(n, c) { return window.SG && SG.ico ? SG.ico(n, c) : null; }
  function dialog(title, body, buttons, cls) {
    var bg = h("div", { class: "modal-bg" });
    var close = function () { bg.remove(); document.removeEventListener("keydown", esc); };
    var esc = function (e) { if (e.key === "Escape") close(); };
    var foot = h("footer");
    (buttons || []).forEach(function (b) {
      foot.appendChild(h("button", { class: b.cls || "", onclick: safe(async function () { if ((await b.fn(close)) !== false) close(); }) }, b.text));
    });
    foot.appendChild(h("button", { onclick: close }, "Закрыть"));
    bg.appendChild(h("div", { class: "modal " + (cls || "pc-modal") }, h("header", null, title, h("a", { href: "javascript:void 0", onclick: close }, ico("xmark"))),
      h("div", { class: "body" }, body), foot));
    document.addEventListener("keydown", esc);
    document.body.appendChild(bg);
    return close;
  }
  function snap(v) { return Math.round(v * 2) / 2; }
  function clamp(v, lo, hi) { return Math.max(lo, Math.min(hi, v)); }
  function fmtDate(d) { var p = (d || "").split("-"); return p.length === 3 ? p[2] + "." + p[1] : d; }
  function initials(name) {
    var p = String(name || "").split(/\s+/);
    return p[0] + (p[1] ? " " + p[1].charAt(0) + "." : "");
  }
  function nextLabel(items, prefix) {
    var used = {}; items.forEach(function (o) { used[o.label] = 1; });
    for (var i = 1; i < 1000; i++) if (!used[prefix + i]) return prefix + i;
    return prefix;
  }

  // ------------------------------------------------------------------ отрисовка плана
  // opts: {cell, selected, onPick(item), onDrag(item, x, y), labelsFor(item) -> [строки]}
  function drawPlan(box, plan, opts) {
    clear(box);
    var cell = opts.cell || 40;
    var canvas = h("div", { class: "pc-plan", style: { width: plan.w * cell + "px", height: plan.h * cell + "px", backgroundSize: cell + "px " + cell + "px" } });
    (plan.items || []).forEach(function (it, idx) {
      var people = opts.labelsFor ? opts.labelsFor(it) : [];
      var el = h("div", { class: "pc-it pc-" + it.t + (opts.selected === idx ? " on" : "") + (people.length ? " busy" : ""),
        title: (KINDS[it.t] || {}).name + (it.label ? ": " + it.label : "") + (people.length ? "\n" + people.join("\n") : ""),
        style: { left: it.x * cell + "px", top: it.y * cell + "px", width: it.w * cell + "px", height: it.h * cell + "px" } },
        (it.t === "pc" || it.t === "teacher") ? ico(KINDS[it.t].ico) : null,
        it.label ? h("b", null, it.label) : (it.t !== "pc" && it.t !== "teacher" && it.w * it.h >= 1 ? h("small", null, KINDS[it.t].name) : null),
        people.length ? h("small", { class: "who" }, people.length > 2 ? people.slice(0, 2).join(", ") + " +" + (people.length - 2) : people.join(", ")) : null);
      if (opts.onPick || opts.onDrag) {
        el.addEventListener("pointerdown", function (e) {
          e.preventDefault();
          if (opts.onPick) opts.onPick(idx, it);
          if (!opts.onDrag) return;
          var sx = e.clientX, sy = e.clientY, ox = it.x, oy = it.y, moved = false;
          try { el.setPointerCapture(e.pointerId); } catch (er) { /* старый браузер */ }
          var move = function (ev) {
            var nx = clamp(snap(ox + (ev.clientX - sx) / cell), 0, plan.w - it.w), ny = clamp(snap(oy + (ev.clientY - sy) / cell), 0, plan.h - it.h);
            if (nx !== it.x || ny !== it.y) { moved = true; it.x = nx; it.y = ny; el.style.left = nx * cell + "px"; el.style.top = ny * cell + "px"; }
          };
          var up = function () { el.removeEventListener("pointermove", move); el.removeEventListener("pointerup", up); el.removeEventListener("pointercancel", up); if (moved) opts.onDrag(idx, it); };
          el.addEventListener("pointermove", move); el.addEventListener("pointerup", up); el.addEventListener("pointercancel", up);
        });
      }
      canvas.appendChild(el);
    });
    box.appendChild(canvas);
    return canvas;
  }
  function cellFor(plan, maxW) { return clamp(Math.floor((maxW || 760) / plan.w), 22, 48); }

  // ------------------------------------------------------------------ редактор плана кабинета
  var planDialog = safe(async function (room, onSaved) {
    var D = await GET("/api/classrooms/" + room.id + "/plan");
    var plan = D.plan && D.plan.w ? JSON.parse(JSON.stringify(D.plan)) : { w: 12, h: 8, items: [] };
    var cur = -1, edit = D.can_edit;
    var wIn = h("input", { type: "number", min: 4, max: 40, value: plan.w, style: { width: "64px" } });
    var hIn = h("input", { type: "number", min: 4, max: 30, value: plan.h, style: { width: "64px" } });
    var prefix = h("input", { value: "ПК-", maxlength: 12, style: { width: "80px" }, title: "Начало подписи новых ПК: ПК-1, ПК-2… (можно, например, INF1-)" });
    var canvasBox = h("div", { class: "pc-canvas" }), side = h("div", { class: "pc-side" });
    function resize() {
      plan.w = clamp(snap(+wIn.value || 12), 4, 40); plan.h = clamp(snap(+hIn.value || 8), 4, 30);
      plan.items.forEach(function (o) { o.w = Math.min(o.w, plan.w); o.h = Math.min(o.h, plan.h); o.x = clamp(o.x, 0, plan.w - o.w); o.y = clamp(o.y, 0, plan.h - o.h); });
      redraw();
    }
    wIn.onchange = resize; hIn.onchange = resize;
    function free(w, hh) {
      for (var y = 0; y <= plan.h - hh; y += 0.5) for (var x = 0; x <= plan.w - w; x += 0.5) {
        var hit = plan.items.some(function (o) { return x < o.x + o.w && x + w > o.x && y < o.y + o.h && y + hh > o.y; });
        if (!hit) return { x: x, y: y };
      }
      return { x: 0, y: 0 };
    }
    function add(t) {
      var k = KINDS[t], p = free(k.w, k.h);
      var it = { t: t, x: p.x, y: p.y, w: k.w, h: k.h, label: t === "pc" ? nextLabel(plan.items, prefix.value) : (t === "teacher" ? "Учитель" : "") };
      plan.items.push(it); cur = plan.items.length - 1; redraw();
    }
    function perimeter() {
      var n = parseInt(window.prompt("Сколько ПК расставить по периметру (вдоль стен, кроме стены с доской)?", "15"), 10);
      if (!(n > 0)) return;
      if (plan.items.some(function (o) { return o.t === "pc"; }) && !confirmBox("Убрать ПК учащихся с плана и расставить заново?")) return;
      plan.items = plan.items.filter(function (o) { return o.t !== "pc"; });
      var spots = [], x, y;
      for (y = 1.5; y <= plan.h - 1; y += 1) spots.push([0, y]);              // левая стена
      for (x = 1; x <= plan.w - 2; x += 1) spots.push([x, plan.h - 1]);        // задняя стена
      for (y = plan.h - 2; y >= 1.5; y -= 1) spots.push([plan.w - 1, y]);      // правая стена
      if (n > spots.length) { toast("По периметру помещается не больше " + spots.length + " ПК — увеличьте размер кабинета", true); n = spots.length; }
      var step = spots.length / n;
      for (var i = 0; i < n; i++) {
        var s = spots[Math.floor(i * step)];
        plan.items.push({ t: "pc", x: s[0], y: s[1], w: 1, h: 1, label: prefix.value + (i + 1) });
      }
      if (!plan.items.some(function (o) { return o.t === "board"; })) plan.items.push({ t: "board", x: Math.max(0, plan.w / 2 - 2), y: 0, w: Math.min(4, plan.w), h: 0.5, label: "" });
      cur = -1; redraw();
    }
    function rows() {
      var t = window.prompt("Рядов × ПК в ряду (например, 3x5)", "3x5"); if (!t) return;
      var m = /(\d+)\s*[x×хX*]\s*(\d+)/.exec(t); if (!m) { toast("Введите, например, 3x5", true); return; }
      var r = +m[1], c = +m[2];
      if (plan.items.some(function (o) { return o.t === "pc"; }) && !confirmBox("Убрать ПК учащихся с плана и расставить заново?")) return;
      plan.items = plan.items.filter(function (o) { return o.t !== "pc"; });
      var need = Math.max(plan.w, c * 1.5 + 1), needH = Math.max(plan.h, r * 2 + 2);
      plan.w = Math.min(40, snap(need)); plan.h = Math.min(30, snap(needH)); wIn.value = plan.w; hIn.value = plan.h;
      var k = 1;
      for (var i = 0; i < r; i++) for (var j = 0; j < c; j++)
        plan.items.push({ t: "pc", x: snap(1 + j * 1.5), y: snap(2 + i * 2), w: 1, h: 1, label: prefix.value + (k++) });
      cur = -1; redraw();
    }
    function renum() {
      var pcs = plan.items.filter(function (o) { return o.t === "pc"; });
      pcs.sort(function (a, b) { return a.y - b.y || a.x - b.x; }).forEach(function (o, i) { o.label = prefix.value + (i + 1); });
      redraw();
    }
    function redraw() {
      drawPlan(canvasBox, plan, { cell: cellFor(plan, 760), selected: cur,
        onPick: function (idx) { if (cur !== idx) { cur = idx; drawSide(); markSel(); } },
        onDrag: edit ? function () { drawSide(); } : null });
      drawSide();
    }
    function markSel() {
      var els = canvasBox.querySelectorAll(".pc-it");
      for (var i = 0; i < els.length; i++) els[i].classList.toggle("on", i === cur);
    }
    function drawSide() {
      clear(side);
      var pcs = plan.items.filter(function (o) { return o.t === "pc" || o.t === "teacher"; }).length;
      side.appendChild(h("div", { class: "muted" }, "Компьютеров на плане: " + pcs));
      var it = plan.items[cur];
      if (!it) { side.appendChild(h("p", { class: "hint" }, edit ? "Щёлкните объект, чтобы изменить подпись и размер; перетаскивайте объекты мышью или пальцем." : "Только просмотр.")); return; }
      var lab = h("input", { value: it.label, maxlength: 20, disabled: !edit });
      lab.oninput = function () { it.label = lab.value; var el = canvasBox.querySelectorAll(".pc-it")[cur]; if (el) { var b = el.querySelector("b"); if (b) b.textContent = lab.value; } };
      lab.onchange = redraw;
      var iw = h("input", { type: "number", min: 0.5, max: 40, step: 0.5, value: it.w, disabled: !edit, style: { width: "64px" } });
      var ih = h("input", { type: "number", min: 0.5, max: 30, step: 0.5, value: it.h, disabled: !edit, style: { width: "64px" } });
      iw.onchange = ih.onchange = function () { it.w = clamp(snap(+iw.value || 1), 0.5, plan.w); it.h = clamp(snap(+ih.value || 1), 0.5, plan.h); it.x = clamp(it.x, 0, plan.w - it.w); it.y = clamp(it.y, 0, plan.h - it.h); redraw(); };
      var isPc = it.t === "pc" || it.t === "teacher";
      var net = isPc ? h("input", { value: it.net || "", maxlength: 63, disabled: !edit, placeholder: "например, KAB12-PC05" }) : null;
      if (net) net.oninput = function () { it.net = net.value.replace(/[^\w.\-]+/g, ""); };
      side.appendChild(h("div", { class: "form" },
        A.field("Объект", h("b", null, (KINDS[it.t] || {}).name)),
        A.field(isPc ? "Обозначение ПК" : "Подпись", lab),
        isPc ? A.field("Сетевое имя (необязательно)", net) : null,
        isPc ? h("p", { class: "hint" }, "Имя компьютера в сети: SchoolTest сверит, за каким ПК ученик проходил тест.") : null,
        A.field("Ширина × глубина (клеток)", h("span", null, iw, " × ", ih))));
      if (edit) side.appendChild(h("div", { class: "bar" },
        h("button", { onclick: function () { var c = JSON.parse(JSON.stringify(it)); var p = free(c.w, c.h); c.x = p.x; c.y = p.y; if (c.t === "pc") c.label = nextLabel(plan.items, prefix.value); plan.items.push(c); cur = plan.items.length - 1; redraw(); } }, ico("copy", "mr"), "Копия"),
        h("button", { onclick: function () { var t = it.w; it.w = Math.min(it.h, plan.w); it.h = Math.min(t, plan.h); it.x = clamp(it.x, 0, plan.w - it.w); it.y = clamp(it.y, 0, plan.h - it.h); redraw(); } }, ico("rotate", "mr"), "Повернуть"),
        h("button", { class: "danger", onclick: function () { plan.items.splice(cur, 1); cur = -1; redraw(); } }, ico("trash-can", "mr"), "Удалить")));
    }
    var tools = edit ? h("div", { class: "bar pc-tools" }, ORDER.map(function (t) {
      return h("button", { onclick: function () { add(t); }, title: "Добавить: " + KINDS[t].name }, ico(KINDS[t].ico, "mr"), KINDS[t].name);
    })) : null;
    var tools2 = edit ? h("div", { class: "bar" }, h("span", null, "Размер кабинета (клеток): "), wIn, " × ", hIn,
      h("span", null, " Подпись новых ПК: "), prefix,
      h("button", { onclick: perimeter }, ico("layer-group", "mr"), "По периметру…"),
      h("button", { onclick: rows }, ico("table-cells", "mr"), "Рядами…"),
      h("button", { onclick: renum, title: "Пронумеровать ПК учащихся слева направо, сверху вниз" }, ico("list-ol", "mr"), "Перенумеровать"),
      h("button", { class: "danger", onclick: function () { if (confirmBox("Очистить план кабинета?")) { plan.items = []; cur = -1; redraw(); } } }, "Очистить")) : null;
    redraw();
    dialog("План кабинета: " + room.name, h("div", null, tools, tools2,
      h("div", { class: "pc-wrap" }, h("div", { class: "pc-scroll" }, canvasBox), side),
      h("div", { class: "hint" }, "Вверху плана — стена с доской. Обозначения ПК — свободные (ПК-1, А3, INF1-1…); их выбирают при рассадке учащихся. Один ПК можно назначить нескольким учащимся.")),
      edit ? [{ text: "Сохранить план", cls: "pri", fn: async function () {
        var r = await PUT("/api/classrooms/" + room.id + "/plan", { plan: plan.items.length ? plan : null });
        toast("План сохранён: ПК — " + r.pcs); if (onSaved) onSaved();
      } }] : []);
  });

  // ------------------------------------------------------------------ рассадка учащихся
  // J — данные журнала; lessonId — сразу открыть рассадку на урок
  var seatDialog = safe(async function (J, reload, lessonId, canLesson) {
    var a = J.assignment;
    var lessons = (J.lessons || []).filter(function (l) { return canLesson ? canLesson(l) : true; });
    var st = { mode: lessonId ? String(lessonId) : "perm", room: null, D: null, pick: null, values: {}, dirty: {} };
    var modeSel = sel([["perm", "Постоянная рассадка (на все уроки)"]].concat(lessons.slice().reverse().map(function (l) {
      return [String(l.id), "Только на урок " + fmtDate(l.date) + (l.num > 1 ? " (" + l.num + ")" : "") + (l.topic ? " — " + l.topic.slice(0, 40) : "")];
    })), st.mode);
    var roomSel = h("select");
    var planBox = h("div", { class: "pc-canvas" }), list = h("div", { class: "pc-list" }), info = h("div", { class: "hint" });
    var dl = h("datalist", { id: "pc-dl-" + a.id });
    async function load(roomId) {
      var q = {}; if (st.mode !== "perm") q.lesson_id = st.mode; if (roomId) q.room_id = roomId;
      st.D = await GET("/api/assignments/" + a.id + "/pcs", q);
      st.values = {}; st.dirty = {};
      var D = st.D, lessonSeats = D.lesson ? D.lesson.seats : {};
      D.students.forEach(function (s) { st.values[s.id] = st.mode === "perm" ? (D.seats[s.id] || "") : (lessonSeats[s.id] || ""); });
      clear(roomSel);
      roomSel.appendChild(h("option", { value: "" }, "— кабинет не выбран —"));
      D.rooms.forEach(function (r) { roomSel.appendChild(h("option", { value: r.id }, r.name + (r.has_plan ? "" : " (нет плана)"))); });
      roomSel.value = D.room ? D.room.id : "";
      clear(dl);
      (D.plan.items || []).forEach(function (o) { if ((o.t === "pc" || o.t === "teacher") && o.label) dl.appendChild(h("option", { value: o.label })); });
      draw();
    }
    function canEdit() { return st.mode === "perm" ? st.D.can_edit : (st.D.lesson && st.D.lesson.can_edit); }
    function eff(sid) { return st.values[sid] || (st.mode !== "perm" ? (st.D.seats[sid] || "") : ""); }
    function draw() {
      var D = st.D;
      var who = {};
      D.students.forEach(function (s) { var p = eff(s.id); if (p) (who[p] = who[p] || []).push(initials(s.name)); });
      if (D.plan && D.plan.w) {
        drawPlan(planBox, D.plan, { cell: cellFor(D.plan, 560), selected: st.pickIdx,
          labelsFor: function (it) { return who[it.label] || []; },
          onPick: canEdit() ? function (idx, it) { if (it.t !== "pc" && it.t !== "teacher") return; st.pick = it.label; st.pickIdx = idx; draw(); } : null });
      } else {
        clear(planBox);
        planBox.appendChild(h("div", { class: "muted", style: { padding: "12px" } }, D.room ? "У кабинета «" + D.room.name + "» ещё нет плана. Обозначения ПК можно ввести вручную или нарисовать план кнопкой «План кабинета»." :
          "Выберите кабинет. Без плана обозначения ПК вводятся вручную."));
      }
      clear(info);
      info.appendChild(document.createTextNode(canEdit() ? (st.pick ? "Выбран ПК «" + st.pick + "»: щёлкните учащегося, чтобы посадить его за этот ПК. " : "Щёлкните ПК на плане, затем учащегося — или введите обозначение в поле. ") +
        "За одним ПК могут сидеть несколько учащихся." + (st.mode !== "perm" ? " На уроке пустое поле — как в постоянной рассадке (показана серым)." : "") : "Изменять рассадку может учитель предмета (на уроке — и заменяющий учитель) или администрация."));
      clear(list);
      D.students.forEach(function (s, i) {
        var inp = h("input", { value: st.values[s.id] || "", list: "pc-dl-" + a.id, maxlength: 20, disabled: !canEdit(), style: { width: "110px" },
          placeholder: st.mode !== "perm" ? (D.seats[s.id] || "") : "" });
        inp.onchange = function () { st.values[s.id] = inp.value.trim(); st.dirty[s.id] = 1; draw(); };
        var row = h("div", { class: "pc-row" + (st.pick && eff(s.id) === st.pick ? " on" : "") },
          h("span", { class: "n" }, i + 1), h("a", { href: "javascript:void 0", class: "nm", onclick: function () {
            if (!st.pick || !canEdit()) { inp.focus(); return; }
            st.values[s.id] = st.values[s.id] === st.pick ? "" : st.pick; st.dirty[s.id] = 1; draw();
          } }, s.name), inp);
        list.appendChild(row);
      });
    }
    modeSel.onchange = safe(async function () {
      if (Object.keys(st.dirty).length && !confirmBox("Несохранённые изменения рассадки будут потеряны. Продолжить?")) { modeSel.value = st.mode; return; }
      st.mode = modeSel.value; st.pick = null; st.pickIdx = -1; await load(roomSel.value);
    });
    roomSel.onchange = safe(async function () { st.pick = null; st.pickIdx = -1; await load(roomSel.value || 0); if (st.mode === "perm") st.roomChanged = true; });
    function autoFill() {
      var labels = (st.D.plan.items || []).filter(function (o) { return o.t === "pc" && o.label; })
        .map(function (o) { return o.label; })
        .sort(function (p, q) { return p.localeCompare(q, "ru", { numeric: true }); });
      if (!labels.length) { toast("На плане кабинета нет ПК учащихся", true); return; }
      var busy = {}; st.D.students.forEach(function (s) { if (eff(s.id)) busy[eff(s.id)] = 1; });
      var freeL = labels.filter(function (l) { return !busy[l]; }), k = 0;
      st.D.students.forEach(function (s) {
        if (eff(s.id)) return;
        var l = freeL.length ? freeL[k++ % freeL.length] : labels[k++ % labels.length];
        st.values[s.id] = l; st.dirty[s.id] = 1;
      });
      draw();
    }
    // 2.0: печать рассадки — план кабинета на листе A4 (альбомный), у каждого ПК фамилия и инициалы
    function printSeats() {
      var D = st.D, who = {};
      D.students.forEach(function (s) { var p = eff(s.id); if (p) (who[p] = who[p] || []).push(initials(s.name)); });
      var esc = function (x) { return String(x == null ? "" : x).replace(/[&<>"]/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]; }); };
      var lessonTxt = st.mode === "perm" ? "постоянная рассадка" : ("урок " + modeSel.options[modeSel.selectedIndex].text.replace(/^Только на урок /, ""));
      var html = "<!DOCTYPE html><html><head><meta charset='utf-8'><title>Рассадка</title><style>@page{size:A4 landscape;margin:10mm}" +
        "body{font:12px Arial,sans-serif;margin:0}h1{font-size:16px;margin:0 0 4px}.sub{margin-bottom:8px;color:#333}" +
        ".plan{position:relative;border:1.5px solid #000;margin-bottom:10px}.it{position:absolute;border:1px solid #555;box-sizing:border-box;padding:2px;overflow:hidden;font-size:10px}" +
        ".pc b{display:block;font-size:11px}.board{background:#ddd}.lst{columns:3;font-size:11px}</style></head><body>";
      html += "<h1>Рассадка по ПК: " + esc(a.class_name) + " · " + esc(a.subject) + (a.group_name ? " (" + esc(a.group_name) + ")" : "") + "</h1>";
      html += "<div class='sub'>Кабинет: " + esc(D.room ? D.room.name : "—") + " · " + esc(lessonTxt) + " · дата печати: " + new Date().toLocaleDateString("ru-RU") + "</div>";
      if (D.plan && D.plan.w) {
        var k = Math.min(1050 / D.plan.w, 520 / D.plan.h);
        html += "<div class='plan' style='width:" + Math.round(D.plan.w * k) + "px;height:" + Math.round(D.plan.h * k) + "px'>";
        D.plan.items.forEach(function (it) {
          var names = (it.t === "pc" || it.t === "teacher") ? (who[it.label] || []) : [];
          html += "<div class='it " + it.t + "' style='left:" + Math.round(it.x * k) + "px;top:" + Math.round(it.y * k) + "px;width:" + Math.round(it.w * k) + "px;height:" + Math.round(it.h * k) + "px'>" +
            (it.label ? "<b>" + esc(it.label) + "</b>" : (KINDS[it.t] && it.w * it.h >= 1 ? esc(KINDS[it.t].name) : "")) + names.map(esc).join("<br>") + "</div>";
        });
        html += "</div>";
      }
      html += "<div class='lst'>" + D.students.map(function (s, i) { return (i + 1) + ". " + esc(s.name) + " — " + esc(eff(s.id) || "—"); }).join("<br>") + "</div>";
      html += "<script>window.onload=function(){window.print()}<\/script></body></html>";
      var w = window.open("", "_blank");
      if (!w) { toast("Разрешите всплывающие окна для печати", true); return; }
      w.document.open(); w.document.write(html); w.document.close();
    }
    await load(0);
    dialog("Рассадка по ПК: " + a.class_name + " · " + a.subject + (a.group_name ? " (" + a.group_name + ")" : ""), h("div", null, dl,
      h("div", { class: "bar" }, modeSel, h("span", null, "Кабинет:"), roomSel,
        h("button", { onclick: autoFill, title: "Посадить учащихся без ПК за свободные ПК по порядку" }, ico("wand-magic-sparkles", "mr"), "Заполнить по порядку"),
        h("button", { onclick: function () { st.D.students.forEach(function (s) { if (st.values[s.id]) { st.values[s.id] = ""; st.dirty[s.id] = 1; } }); draw(); } }, "Очистить"),
        h("button", { onclick: printSeats, title: "План кабинета с фамилиями на листе A4" }, ico("print", "mr"), "Печать"),
        h("button", { title: "Нарисовать или изменить план кабинета", onclick: function () { if (st.D.room) planDialog(st.D.room, function () { load(st.D.room.id); }); else toast("Сначала выберите кабинет", true); } }, ico("pen", "mr"), "План кабинета")),
      info, h("div", { class: "pc-wrap" }, h("div", { class: "pc-scroll" }, planBox), list)),
      [{ text: "Сохранить", cls: "pri", fn: async function () {
        if (!canEdit()) return;
        var seats = {}; Object.keys(st.dirty).forEach(function (sid) { seats[sid] = st.values[sid] || ""; });
        if (st.mode === "perm") {
          var body = { seats: seats }; if (st.roomChanged || (st.D.room && st.D.room.id !== st.D.assignment.pc_room_id)) body.room_id = roomSel.value || null;
          await PUT("/api/assignments/" + a.id + "/pcs", body);
        } else await PUT("/api/lessons/" + st.mode + "/pcs", { seats: seats });
        toast("Рассадка сохранена"); if (reload) reload();
      } }]);
  });

  return { planDialog: planDialog, seatDialog: seatDialog, drawPlan: drawPlan };
};
