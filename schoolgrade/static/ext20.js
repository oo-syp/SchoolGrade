/* SchoolGrade 2.0, этап 8 — обмен с SchoolLibrary (учебники и долги) и с РИОС (шаблоны xlsx).
   Подключается из app.js через window.SG_EXT20(api). ES2017, без библиотек. */
"use strict";
window.SG_EXT20 = function (A) {
  var h = A.h, S = A.S, GET = A.GET, POST = A.POST, PUT = A.PUT, toast = A.toast, clear = A.clear, safe = A.safe;
  var sel = A.sel, field = A.field, modal = A.modal, head = A.head, ROUTES = A.ROUTES, HOOKS = S.hooks, fmtDate = A.fmtDate;
  function main() { return A.getMain(); }
  function ico(n, c) { return window.SG && SG.ico ? SG.ico(n, c) : ""; }
  function dt(s) { return s ? fmtDate(String(s).slice(0, 10)) + (String(s).length > 10 ? " " + String(s).slice(11, 16) : "") : ""; }
  window.SG_EXT20_API = {};

  // ================================================================ SchoolLibrary: администрирование
  function stateLine(st) {
    if (!st || !st.received) return h("span", { class: "muted" }, "Сведений из SchoolLibrary ещё не было.");
    return h("span", null, "Последние сведения: ", h("b", null, dt(st.received)), st.via === "file" ? " (из файла)" : " (по сети)",
      " — учащихся: " + (st.students || 0) + (st.unknown ? ", не найдено в SchoolGrade: " + st.unknown : ""));
  }
  HOOKS.adminTabs.push({ id: "library", title: "Связь с SchoolLibrary", icon: "book", render: async function (box) {
    var st = await GET("/api/library/settings");
    var on = h("input", { type: "checkbox", checked: st.enabled });
    var key = h("input", { type: "text", readonly: true, value: st.key || "", style: { width: "260px", fontFamily: "Consolas,monospace" } });
    var addr = location.protocol + "//" + (/^(127\.|localhost)/.test(location.hostname) ? "IP-адрес-этого-компьютера:" + (location.port || 80) : location.host);
    var stBox = h("div", { class: "hint" }, stateLine(st.state));
    box.appendChild(h("div", { class: "card" }, h("h2", { style: { marginTop: 0 } }, "Связь по сети"),
      h("p", null, "SchoolLibrary — программа для библиотеки школы. При включённой связи она получает списки специалистов, классов и учащихся (с выбывшими и переводами) и присылает сведения о выданных учебниках и задолженностях. Их видят классные руководители, «Учительская» и администрация в разделе «Учебники и библиотека»."),
      h("p", { class: "muted" }, "Не передаются: адрес, телефон, личный номер, здоровье, семья, льготы, причина выбытия, отметки."),
      h("label", { style: { display: "block", margin: "8px 0" } }, on, " Разрешить SchoolLibrary подключаться к SchoolGrade"),
      h("div", { class: "bar" }, field("Ключ доступа", key),
        h("button", { onclick: function () { key.select(); try { document.execCommand("copy"); toast("Ключ скопирован"); } catch (e) { } } }, ico("copy", "mr"), "Копировать"),
        h("button", { onclick: safe(async function () {
          if (!A.confirmBox("Создать новый ключ? SchoolLibrary со старым ключом перестанет подключаться.")) return;
          st = await PUT("/api/library/settings", { new_key: true }); key.value = st.key; toast("Новый ключ создан");
        }) }, ico("key", "mr"), "Новый ключ")),
      h("div", { class: "hint" }, "В SchoolLibrary: «Настройки» → «Связь с SchoolGrade» — адрес ", h("b", null, addr), " и этот ключ. Номер этой установки: ", h("code", null, st.source_id)),
      st.last_people ? h("div", { class: "hint" }, "SchoolLibrary последний раз запрашивала списки: " + dt(st.last_people)) : null,
      stBox,
      h("div", { class: "bar", style: { marginTop: "8px" } }, h("button", { class: "pri", onclick: safe(async function () {
        st = await PUT("/api/library/settings", { enabled: on.checked }); key.value = st.key; toast("Сохранено");
      }) }, ico("floppy-disk", "mr"), "Сохранить"))));
    var ly = sel([["2", "выбывшие за текущий и прошлый год"], ["3", "за 3 года"], ["5", "за 5 лет"], ["10", "за 10 лет"]], "2");
    box.appendChild(h("div", { class: "card" }, h("h2", { style: { marginTop: 0 } }, "Без сети — файлами"),
      h("p", null, "Списки: скачайте файл и загрузите его в SchoolLibrary. Сведения о выдаче: в SchoolLibrary сохраните файл .slloans.json и загрузите его сюда — прежние сведения будут заменены целиком."),
      h("div", { class: "bar" }, ly,
        h("button", { onclick: function () { A.download("/api/library/people_file", { left_years: ly.value }); } }, ico("download", "mr"), "Скачать списки для SchoolLibrary"),
        h("button", { onclick: safe(async function () {
          var fs = await A.pickFile(".json"); if (!fs.length) return;
          var r = await POST("/api/library/loans_file", { data: await A.fileToB64(fs[0]) });
          toast("Загружено: учащихся " + r.saved + (r.unknown.length ? ", не найдено в SchoolGrade: " + r.unknown.length : ""));
          st = await GET("/api/library/settings"); clear(stBox).appendChild(stateLine(st.state));
        }) }, ico("upload", "mr"), "Загрузить сведения из SchoolLibrary"))));
  } });

  // ================================================================ SchoolLibrary: учебники класса
  function booksCell(list) {
    if (!list.length) return "";
    return h("div", { class: "lib-books" }, list.map(function (b) {
      return h("div", { class: "lib-b " + (b.state || "od") }, b.title,
        b.state === "lost" ? h("span", { class: "pill bad" }, "утерян") : b.state === "missing" ? h("span", { class: "pill" }, "не выдан") : b.state === "own" ? h("span", { class: "pill" }, "свой") : null,
        b.due && !b.state ? h("span", { class: "muted" }, " срок " + fmtDate(b.due)) : null);
    }));
  }
  ROUTES.library = async function (params) {
    var C = await GET("/api/library/classes");
    head("Учебники и библиотека", "Выданные учебники и долги учащихся по сведениям SchoolLibrary. Изменить их можно только в SchoolLibrary.");
    var cs = sel(C.classes.map(function (c) { return [c.id, c.name]; }), params.cid || (C.classes[0] && C.classes[0].id));
    var only = h("input", { type: "checkbox", checked: params.debts === "1" });
    var area = h("div");
    main().appendChild(h("div", { class: "bar" }, C.classes.length > 1 ? cs : h("b", null, C.classes[0] ? C.classes[0].name : ""),
      h("label", null, only, " только с долгами"), h("span", { class: "sp" }), h("span", { class: "hint", style: { margin: 0 } }, stateLine(C.state))));
    main().appendChild(area);
    cs.onchange = only.onchange = safe(go);
    async function go() {
      params.cid = cs.value; params.debts = only.checked ? "1" : ""; A.setParams(params);
      var D = await GET("/api/library/class/" + cs.value);
      var rows = D.students.filter(function (s) { return !only.checked || s.lost || s.overdue.length || s.missing; });
      if (!D.state || !D.state.received) { clear(area).appendChild(h("div", { class: "card" }, "Сведений из SchoolLibrary ещё нет. Попросите библиотекаря отправить их или загрузите файл в «Администрирование → Связь с SchoolLibrary».")); return; }
      var tot = { issued: 0, missing: 0, lost: 0, od: 0 };
      D.students.forEach(function (s) { tot.issued += s.issued; tot.missing += s.missing; tot.lost += s.lost; tot.od += s.overdue.length; });
      clear(area).appendChild(h("div", { class: "bar" },
        h("span", { class: "pill" }, "Выдано учебников: " + tot.issued), h("span", { class: "pill" }, "Не выдано: " + tot.missing),
        h("span", { class: "pill" + (tot.lost ? " bad" : "") }, "Утеряно: " + tot.lost), h("span", { class: "pill" + (tot.od ? " bad" : "") }, "Просрочено книг: " + tot.od)));
      area.appendChild(h("div", { class: "card", style: { padding: 0, overflow: "auto" } }, h("table", { class: "t lib-t" },
        h("thead", null, h("tr", null, ["№", "Учащийся", "Выдано", "Учебники", "Не выдано / утеряно", "Просроченные книги"].map(function (x) { return h("th", null, x); }))),
        h("tbody", null, rows.length ? rows.map(function (s, i) {
          var issued = s.textbooks.filter(function (b) { return b.state === "issued" || b.state === "own"; });
          var bad = s.textbooks.filter(function (b) { return b.state === "missing" || b.state === "lost"; });
          return h("tr", { class: s.lost || s.overdue.length ? "row-warn" : "" }, h("td", null, String(i + 1)), h("td", null, s.name), h("td", { class: "c" }, String(s.issued)),
            h("td", null, booksCell(issued)), h("td", null, booksCell(bad)), h("td", null, booksCell(s.overdue)));
        }) : h("tr", null, h("td", { colspan: 6, class: "muted" }, only.checked ? "Долгов нет." : "В классе нет учащихся."))))));
    }
    if (C.classes.length) safe(go)(); else main().appendChild(h("div", { class: "card" }, "Нет доступных классов."));
  };

  // ================================================================ РИОС: карточка (поля, которых нет в обычной карточке)
  function riosInput(f, v) {
    v = v || "";
    if (f.type === "bool") return sel([["", "—"], ["Да", "Да"], ["Нет", "Нет"]], v);
    if (f.type === "date") return h("input", { type: "date", value: v });
    if (f.type === "int") return h("input", { type: "number", min: 0, value: v, style: { width: "100px" } });
    if (f.type === "list" && f.options.length && f.options.length <= 40) return sel([["", "—"]].concat(f.options.map(function (o) { return [o, o]; })), v);
    if (f.type === "list") {
      var id = "rl-" + Math.random().toString(36).slice(2);
      var i = h("input", { value: v, list: id });
      return h("span", null, i, h("datalist", { id: id }, f.options.map(function (o) { return h("option", { value: o }); })));
    }
    return h("input", { value: v });
  }
  function inputOf(el) { return el.tagName === "SPAN" ? el.querySelector("input") : el; }
  window.SG_EXT20_API.riosCard = safe(async function (kind, id, name) {
    var D = await GET("/api/rios/card/" + kind + "/" + id);
    var uid = h("input", { value: D.uid, disabled: !D.can_edit_uid, placeholder: "присваивается в РИОС", style: { width: "330px", fontFamily: "Consolas,monospace" } });
    var inputs = {}, groups = {}, order = [];
    D.fields.forEach(function (f) {
      if (!groups[f.group]) { groups[f.group] = h("div", { class: "form" }); order.push(f.group); }
      var el = riosInput(f, D.values[f.key]); inputs[f.key] = el;
      groups[f.group].appendChild(field(f.label, el, f.label.length > 38 ? "wide" : ""));
    });
    var body = h("div", null,
      h("div", { class: "hint" }, "Сведения для РИОС, которых нет в обычной карточке. Остальное (ФИО, дата рождения, пол и т. п.) берётся из карточки. Хранятся в зашифрованном виде."),
      h("div", { class: "form" }, field("Уникальный ID в РИОС", uid, "wide")),
      order.map(function (g) { return h("details", { class: "rios-grp", open: order.indexOf(g) === 0 }, h("summary", null, g), groups[g]); }));
    modal("РИОС: " + name, body, [{ text: "Сохранить", cls: "pri", fn: async function () {
      var vals = {};
      Object.keys(inputs).forEach(function (k) { vals[k] = inputOf(inputs[k]).value; });
      var payload = { values: vals };
      if (D.can_edit_uid) payload.uid = uid.value.trim();
      await PUT("/api/rios/card/" + kind + "/" + id, payload); toast("Сохранено");
    } }]);
  });

  // ================================================================ РИОС: мастер обмена
  function confirmModal(title, text, okText) {
    return new Promise(function (res) {
      var done = false;
      var close = modal(title, h("div", null, text), [{ text: okText, cls: "pri", fn: function () { done = true; res(true); } }]);
      var obs = new MutationObserver(function () { if (!document.body.contains(bgOf)) { obs.disconnect(); if (!done) res(false); } });
      var bgOf = document.body.lastElementChild; obs.observe(document.body, { childList: true });
    });
  }
  async function importDialog(step, after) {
    var fs = await A.pickFile(".xlsx"); if (!fs.length) return;
    var P = await POST("/api/rios/preview", { tpl: step.tpl, data: await A.fileToB64(fs[0]) });
    var manual = {}, skip = {}, create = {};
    var cnt = { uid: 0, fio: 0, none: 0, conflict: 0, changes: 0 };
    P.rows.forEach(function (r) { if (r.conflict) cnt.conflict++; else if (!r.match) cnt.none++; else if (r.how === "uid") cnt.uid++; else cnt.fio++; cnt.changes += r.changes.length; });
    var all = P.people.map(function (p) { return [p.id, p.name + (p.birth ? ", " + fmtDate(p.birth) : "") + (p.cls ? ", " + p.cls : "")]; });
    var tb = h("tbody", null, P.rows.map(function (r) {
      var who;
      if (r.match) who = h("div", null, r.match.name, h("div", { class: "muted" }, (r.match.birth ? fmtDate(r.match.birth) + " · " : "") + (r.match.cls || "") + " · " + ({ uid: "по ID", fio_birth: "по ФИО и дате рождения", fio: "по ФИО" }[r.how] || "")));
      else {
        var cands = r.candidates.map(function (c) { return [c.id, "★ " + c.name + (c.birth ? ", " + fmtDate(c.birth) : "") + (c.cls ? ", " + c.cls : "")]; });
        var opts = [["", "— не сопоставлять —"]];
        if (!r.conflict) opts.push(["new", "+ Создать в SchoolGrade"]);
        var s = sel(opts.concat(cands, all), "");
        var clsBox = h("div", { hidden: true });
        if (P.kind === "students" && !r.conflict) {
          // РИОС знает только параллель: класс выбирается вручную, классы этой параллели — первыми
          var same = P.classes.filter(function (c) { return String(c.grade) === String(r.grade); });
          var other = P.classes.filter(function (c) { return String(c.grade) !== String(r.grade); });
          var cs = sel([["", same.length || other.length ? "— выберите класс —" : "нет классов в текущем году"]].concat(
            same.map(function (c) { return [c.id, "★ " + c.name]; }), other.map(function (c) { return [c.id, c.name]; })), same.length === 1 ? String(same[0].id) : "");
          cs.onchange = function () { if (cs.value) create[r.row] = +cs.value; else delete create[r.row]; };
          if (same.length === 1) create[r.row] = same[0].id;
          clsBox.appendChild(h("div", { class: "muted" }, "Класс" + (r.grade ? " (в РИОС " + r.grade + "-я параллель)" : "") + ":"));
          clsBox.appendChild(cs);
        }
        s.onchange = function () {
          if (s.value === "new") manual[r.row] = "new"; else if (s.value) manual[r.row] = +s.value; else delete manual[r.row];
          clsBox.hidden = s.value !== "new";
        };
        who = h("div", null, s, clsBox, r.conflict ? h("div", { class: "bad-text" }, r.conflict) : h("div", { class: "muted" }, "не найден — выберите вручную или создайте"));
      }
      var inc = h("input", { type: "checkbox", checked: true, onchange: function () { if (inc.checked) delete skip[r.row]; else skip[r.row] = 1; } });
      return h("tr", { class: r.match ? "" : "row-warn" }, h("td", null, inc), h("td", { class: "c" }, String(r.row)),
        h("td", null, r.fio, h("div", { class: "muted" }, (r.birth ? fmtDate(r.birth) + " · " : "") + (r.uid || "без ID"))), h("td", null, who),
        h("td", null, r.match ? (r.changes.length ? h("div", { class: "rios-ch" }, r.changes.map(function (c) {
          return h("div", null, h("b", null, c.label + ": "), c.old ? h("s", { class: "muted" }, String(c.old)) : null, c.old ? " → " : "", String(c.new));
        })) : h("span", { class: "muted" }, "без изменений")) : h("span", { class: "muted" }, "после сопоставления")));
    }));
    var body = h("div", null,
      h("div", { class: "bar" }, h("span", { class: "pill" }, "Найдено по ID: " + cnt.uid), h("span", { class: "pill" }, "По ФИО: " + cnt.fio),
        h("span", { class: "pill" + (cnt.none ? " bad" : "") }, "Не найдено: " + cnt.none), cnt.conflict ? h("span", { class: "pill bad" }, "Конфликты: " + cnt.conflict) : null,
        h("span", { class: "pill" }, "Изменений: " + cnt.changes)),
      P.mismatch.length ? h("div", { class: "warnbox" }, h("b", null, ico("triangle-exclamation", "mr"), "Параллель в РИОС не совпадает с классом в SchoolGrade (класс не меняется):"),
        h("ul", null, P.mismatch.map(function (m) { return h("li", null, m.fio + ": в РИОС " + m.rios + "-я параллель, в SchoolGrade — " + m.sg); }))) : null,
      h("div", { class: "hint" }, "Пустые ячейки файла ничего не стирают. Снимите отметку у строки, чтобы её пропустить. Для не найденных выберите человека вручную (звёздочкой отмечены похожие) или «Создать в SchoolGrade»."),
      h("div", { class: "tw", style: { maxHeight: "52vh", overflow: "auto" } }, h("table", { class: "t rios-t" },
        h("thead", null, h("tr", null, ["", "Стр.", "В файле РИОС", "В SchoolGrade", "Что изменится"].map(function (x) { return h("th", null, x); }))), tb)));
    modal("Загрузка из РИОС: " + P.name + (P.kind === "staff" ? " (работники)" : " (обучающиеся)"), body, [{ text: "Заменить значения…", cls: "pri", fn: async function () {
      var live = P.rows.filter(function (r) { return !skip[r.row]; });
      var noCls = P.kind === "students" ? live.filter(function (r) { return manual[r.row] === "new" && !create[r.row]; }) : [];
      if (noCls.length) { toast("Выберите класс для создаваемых учащихся: " + noCls.map(function (r) { return r.fio; }).join(", ")); return false; }
      var n = live.filter(function (r) { return r.match || (manual[r.row] && manual[r.row] !== "new"); }).length;
      var nNew = live.filter(function (r) { return manual[r.row] === "new"; }).length;
      var ok = await confirmModal("Вы уверены?", "Значения в карточках SchoolGrade будут заменены значениями из файла РИОС (людей: " + n + ")." +
        (nNew ? " Будут созданы новые " + (P.kind === "staff" ? "специалисты" : "учащиеся") + ": " + nNew + "." : "") +
        " Отменить замену нельзя — при необходимости сначала сделайте резервную копию.", "Да, заменить");
      if (!ok) return false;
      var r = await POST("/api/rios/apply", { token: P.token, confirm: true, manual: manual, skip: Object.keys(skip), create: create });
      toast("Обновлено карточек: " + r.saved + (r.created ? ", создано: " + r.created : "") + ", значений: " + r.fields); after();
    } }]);
  }
  ROUTES.rios = async function (params) {
    head("Обмен с РИОС", "Шаблоны «Информационного ядра РИОС» для обучающихся и работников — в обе стороны");
    var tab = params.tab === "staff" ? "staff" : params.tab === "departed" ? "departed" : "students";
    var tabs = h("div", { class: "apr-seg" }, [["students", "Обучающиеся"], ["staff", "Работники"], ["departed", "Выбывшие и уволенные"]].map(function (t) {
      return h("button", { class: tab === t[0] ? "pri" : "", onclick: function () { params.tab = t[0]; A.setParams(params); A.route(); } }, t[1]);
    }));
    main().appendChild(h("div", { class: "bar" }, tabs));
    var area = h("div"); main().appendChild(area);
    if (tab === "departed") return departed(area, params);
    var D = await GET("/api/rios");
    var K = D[tab];
    area.appendChild(h("div", { class: "card" },
      h("p", { style: { marginTop: 0 } }, "В РИОС шаблоны загружаются по порядку: сначала ", h("b", null, "стартовый"), " (создаёт людей), затем каждый базовый. Скачав шаблон из РИОС, загрузите его сюда: SchoolGrade запомнит ", h("b", null, "Уникальный ID"), " каждого человека и дальше будет сопоставлять по нему."),
      h("div", { class: "bar" }, h("span", { class: "pill" }, (tab === "staff" ? "Работают: " : "Обучаются: ") + K.total), h("span", { class: "pill" + (K.with_uid < K.total ? " bad" : "") }, "С Уникальным ID: " + K.with_uid + " из " + K.total)),
      tab === "students" ? h("div", { class: "hint" }, "РИОС хранит только параллель, без буквы класса: выгружается параллель, а при загрузке класс в SchoolGrade не меняется — несовпадения показываются списком.") : null));
    K.steps.forEach(function (st, i) {
      var onlyNew = h("input", { type: "checkbox", checked: K.with_uid > 0 });
      area.appendChild(h("div", { class: "card rios-step" },
        h("div", { class: "rs-n" }, String(i + 1)),
        h("div", { class: "rs-b" }, h("h3", { "data-ico": "none" }, st.name, h("span", { class: "muted" }, " · строк: " + st.rows)),
          h("div", { class: "muted" }, [st.exported ? "выгружен " + dt(st.exported) : "ещё не выгружался", st.imported ? "загружен из РИОС " + dt(st.imported) + (st.imported_people != null ? " (обновлено карточек: " + st.imported_people + (st.created_people ? ", создано: " + st.created_people : "") + ")" : "") : ""].filter(Boolean).join(" · ")),
          st.mismatch && st.mismatch.length ? h("div", { class: "bad-text" }, "Несовпадений параллели: " + st.mismatch.length + " (при последней проверке)") : null,
          h("div", { class: "bar", style: { marginTop: "8px" } },
            h("button", { onclick: function () { A.download("/api/rios/export", { tpl: st.tpl, only_new: i === 0 && onlyNew.checked ? "1" : "" }); } }, ico("download", "mr"), "Скачать для РИОС"),
            h("button", { onclick: safe(function () { return importDialog(st, function () { A.route(); }); }) }, ico("upload", "mr"), "Загрузить из РИОС"),
            i === 0 ? h("label", null, onlyNew, " только люди без Уникального ID") : null))));
    });
    area.appendChild(h("div", { class: "hint" }, "Сведения, которых нет в обычной карточке (гражданство, ступень, воинский учёт и т. п.), заполняются кнопкой «РИОС» в карточке учащегося или специалиста — или приходят из РИОС при загрузке."));
  };
  async function departed(area, params) {
    var since = h("input", { type: "date", value: params.since || "" });
    var box = h("div");
    area.appendChild(h("div", { class: "bar" }, field("с даты", since), h("button", { class: "pri", onclick: safe(go) }, "Показать"),
      h("button", { onclick: function () { A.download("/api/rios/departed", { since: since.value, format: "xlsx" }); } }, ico("file-excel", "mr"), "Excel")));
    area.appendChild(h("div", { class: "hint" }, "В шаблонах РИОС выбытия и увольнения нет: дату и причину вносят в карточку человека в РИОС вручную. Дата и причина увольнения специалиста — в его карточке, кнопка «РИОС»."));
    area.appendChild(box);
    async function go() {
      params.since = since.value; A.setParams(params);
      var D = await GET("/api/rios/departed", { since: since.value });
      if (!since.value) since.value = D.since;
      clear(box).appendChild(D.rows.length ? A.reportTable(D) : h("div", { class: "card" }, "Нет выбывших и уволенных с " + fmtDate(D.since) + "."));
    }
    await go();
  }
};
