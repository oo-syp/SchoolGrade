/* Иконки интерфейса (Font Awesome Free 6, данные — icons_data.js). Эмодзи не используются.
   SG.ico("bolt") — элемент <span class="ic"><svg…></span>.
   SG.decorate(root) — расставляет иконки по подписям кнопок, заголовков и полей форм (вызывается автоматически при изменении страницы). */
"use strict";
(function () {
  var NS = "http://www.w3.org/2000/svg";
  var D = window.SG_ICONS || {};

  function ico(name, cls) {
    var span = document.createElement("span");
    span.className = "ic" + (cls ? " " + cls : "");
    span.setAttribute("aria-hidden", "true");
    var def = D[name];
    if (!def) return span;
    var svg = document.createElementNS(NS, "svg");
    svg.setAttribute("viewBox", def[0]);
    svg.setAttribute("focusable", "false");
    (Array.isArray(def[1]) ? def[1] : [def[1]]).forEach(function (d) {
      var p = document.createElementNS(NS, "path");
      p.setAttribute("d", d);
      p.setAttribute("fill", "currentColor");
      svg.appendChild(p);
    });
    span.appendChild(svg);
    return span;
  }

  // ---- пункты меню и заголовки страниц: по названию
  var PAGES = {
    "Главная": "house", "Ведомость класса": "table-list", "Электронный журнал": "book-open", "Активность": "bolt",
    "Журнал ФЗ и ОпИ": "people-group", "Отметки по предмету": "pen-to-square", "Поведение и итоги года": "clipboard-check",
    "Табели для родителей": "id-card", "Тематическое планирование": "list-check", "Сессия": "graduation-cap", "Задолженности по сессии": "triangle-exclamation", "Факультеты и кафедры": "building-columns", "Нагрузка кафедры": "briefcase", "Зачётная книжка": "book", "Расписание": "calendar-days", "Замены": "right-left",
    "Мой класс": "chalkboard-user", "Контроль накопляемости": "gauge-high", "Прогноз и группа риска": "triangle-exclamation",
    "Мониторинг журнала": "eye", "Закрытие периода": "clipboard-check", "Учебники и библиотека": "book-open", "Обмен с РИОС": "right-left", "Сводка по учителям за неделю": "users", "Сравнительный анализ": "chart-column", "Отчёты и аналитика": "chart-pie",
    "Передать в отдел образования": "paper-plane", "Классы и нагрузка": "school", "Учащиеся": "user-group", "Сотрудники": "user-tie",
    "Предметы": "book", "Паспорт учреждения": "building-columns", "Учебный год": "calendar", "Администрирование": "gears",
    "О программе": "circle-info", "Как пользоваться": "circle-question", "Свод по учреждениям": "building-columns",
    "Сведения об отделе": "building-columns", "Сведения об отделе (управлении) образования": "building-columns",
    "Паспорт учреждения образования": "building-columns", "Журнал факультативов и объединений по интересам": "people-group",
    "Электронный журнал": "book-open", "Ведомость класса": "table-list", "Смена пароля": "key"
  };
  // ---- общие правила: по тексту кнопки/заголовка (первое совпадение)
  var RULES = [
    [/^\+\s*/, "plus"], [/удал|очистить|убрать|стереть/i, "trash-can"], [/печат/i, "print"], [/excel|xlsx/i, "file-excel"],
    [/pdf/i, "file-pdf"], [/скачать|экспорт|выгруз/i, "download"], [/загрузить|импорт|прикрепить/i, "upload"],
    [/сохран|применить|записать/i, "floppy-disk"], [/добавить|создать|новый|новая|новое|новую/i, "plus"], [/измен|редакт|правк|переименов/i, "pen"],
    [/^назад|вернуться/i, "arrow-left"], [/закрыть период|заблокир/i, "lock"], [/открыть период|разблокир/i, "lock-open"],
    [/закрыть|отмена|отменить/i, "xmark"], [/найти|поиск|проверить|проверка/i, "magnifying-glass"], [/копировать|копир/i, "copy"],
    [/обновить|пересчит|повторить|перезапуст/i, "arrows-rotate"], [/^войти/i, "right-to-bracket"], [/^выход|выйти/i, "right-from-bracket"],
    [/экстренн|оповещ/i, "bullhorn"], [/резервн|копия|копии/i, "database"], [/сертификат|https/i, "certificate"],
    [/подгрупп|разделить/i, "people-arrows"], [/показать|открыть|смотреть|просмотр/i, "eye"], [/отправить|передать/i, "paper-plane"],
    [/завершить/i, "flag-checkered"], [/продолжить|далее/i, "arrow-right"], [/пароль/i, "key"], [/сделать текущим/i, "circle-check"],
    [/перевод|перевести/i, "right-left"], [/сменить/i, "key"], [/по алфавиту|сортиров/i, "arrow-down-a-z"], [/порядок/i, "up-down"]
  ];
  var HEADS = [
    [/общие данные/i, "circle-info"], [/контакт/i, "phone"], [/оснащ/i, "display"],
    [/паспорт|сведения об|учреждени|школ|наименован/i, "building-columns"], [/пароль|безопасност|вход/i, "key"],
    [/сертификат|https/i, "certificate"], [/резерв|копи|восстанов/i, "database"], [/пользовател|учётн|роли/i, "users-gear"],
    [/сеть|адрес|порт|служб|автозапуск|автозагрузк/i, "network-wired"], [/звонк|время уроков/i, "bell"], [/кабинет/i, "door-open"],
    [/киоск|экран/i, "display"], [/правил|аттестац|оценк/i, "scale-balanced"], [/функци/i, "toggle-on"], [/журнал действий|аудит|история/i, "clipboard-list"],
    [/настройк|параметр/i, "sliders"], [/импорт/i, "file-import"], [/экспорт/i, "file-export"], [/отчёт|отчет|аналитик|статистик/i, "chart-pie"],
    [/дежурств/i, "user-shield"], [/замен/i, "right-left"], [/кту|ктп|тематич|поурочн/i, "list-check"], [/поведен/i, "clipboard-check"],
    [/учащ|ученик|обучающ/i, "user-group"], [/сотрудник|учител|педагог/i, "user-tie"], [/предмет|нагрузк/i, "book"], [/класс/i, "school"],
    [/расписан/i, "calendar-days"], [/год|период|четверт|полугод/i, "calendar"], [/тест|schooltest/i, "square-check"], [/справк|руководств|вопрос/i, "circle-question"],
    [/оповещ|сообщен/i, "bullhorn"], [/активн/i, "bolt"], [/риск|предупрежд|внимани/i, "triangle-exclamation"], [/архив/i, "folder-open"]
  ];
  var FIELDS = [
    [/наименован|название|полное/i, "building-columns"], [/адрес/i, "location-dot"], [/телефон|факс/i, "phone"], [/mail|почт/i, "envelope"],
    [/сайт|www|интернет/i, "globe"], [/директор|руководител|начальник/i, "user-tie"], [/заместител|завуч/i, "user-group"], [/унп|код|номер|№|индекс/i, "hashtag"],
    [/язык/i, "language"], [/дата|срок|год/i, "calendar"], [/фио|фамилия|имя|отчество|логин|пользовател/i, "user"], [/пароль/i, "key"],
    [/класс/i, "school"], [/предмет/i, "book"], [/учител|педагог|сотрудник/i, "user-tie"], [/кабинет/i, "door-open"], [/время|час/i, "clock"],
    [/порт/i, "network-wired"], [/тема|темы/i, "list-check"], [/домашн/i, "pen-to-square"], [/тип|вид|категор/i, "tag"], [/поиск/i, "magnifying-glass"]
  ];

  function pick(rules, text) {
    for (var i = 0; i < rules.length; i++) if (rules[i][0].test(text)) return rules[i][1];
    return "";
  }
  function put(el, name, stripPlus) {
    if (!name || !D[name] || el.getAttribute("data-ico")) return;
    el.setAttribute("data-ico", name);
    if (stripPlus) {          // «+ Урок» → иконка «плюс» + «Урок»
      for (var n = el.firstChild; n; n = n.nextSibling) {
        if (n.nodeType === 3 && /\S/.test(n.nodeValue)) { n.nodeValue = n.nodeValue.replace(/^\s*\+\s*/, ""); break; }
      }
    }
    el.insertBefore(ico(name, "mr"), el.firstChild);
  }
  function plainText(el) {
    var t = "";
    for (var n = el.firstChild; n; n = n.nextSibling) {
      if (n.nodeType === 3) t += n.nodeValue;
      else if (n.nodeType === 1 && !n.classList.contains("ic") && !/^(INPUT|SELECT|TEXTAREA|DATALIST)$/.test(n.tagName)) t += n.textContent;
    }
    return t.replace(/\s+/g, " ").trim();
  }

  function decorate(root) {
    root = root || document.body;
    if (!root.querySelectorAll) return;
    // кнопки и действия-ссылки
    Array.prototype.forEach.call(root.querySelectorAll("button, a.btn, .bar > a, .tabs > a"), function (b) {
      if (b.getAttribute("data-ico") || b.getAttribute("data-noico") || b.querySelector(".ic") || b.classList.contains("nav-x")) return;
      var t = plainText(b);
      if (!t || t.length > 60) { return; }
      var name = pick(RULES, t);
      if (!name && b.closest(".tabs")) name = "";
      put(b, name, /^\+/.test(t));
    });
    // заголовки карточек и страниц
    Array.prototype.forEach.call(root.querySelectorAll(".card > h2, .card > h3, .card h3, .modal header, .pagehead h1, .login h1, .box h1"), function (e) {
      if (e.getAttribute("data-ico") || e.querySelector(".ic") || e.closest(".help-sec")) return;
      var t = plainText(e);
      if (!t || t.length > 90) return;
      var name = PAGES[t] || pick(HEADS, t);
      put(e, name);
    });
    // подписи полей форм (паспорт, настройки)
    Array.prototype.forEach.call(root.querySelectorAll("label.f"), function (l) {
      if (l.getAttribute("data-ico") || l.querySelector(":scope > .ic")) return;
      var t = plainText(l);
      if (!t || t.length > 70) return;
      var name = pick(FIELDS, t);
      if (name) {
        l.setAttribute("data-ico", name);
        var tn = null;
        for (var n = l.firstChild; n; n = n.nextSibling) if (n.nodeType === 3 && /\S/.test(n.nodeValue)) { tn = n; break; }
        if (tn) { var w = document.createElement("span"); w.className = "lt"; l.insertBefore(w, tn); w.appendChild(ico(name, "fld mr")); w.appendChild(tn); }
        else l.insertBefore(ico(name, "fld mr"), l.firstChild);
      }
    });
  }

  var timer = null;
  function schedule() {
    if (timer) return;
    timer = setTimeout(function () { timer = null; decorate(document.body); }, 30);
  }
  function start() {
    if (window.MutationObserver) new MutationObserver(schedule).observe(document.body, { childList: true, subtree: true });
    schedule();
  }
  window.SG = { ico: ico, decorate: decorate, pageIcon: function (t) { return PAGES[t] || ""; } };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start); else start();
})();
