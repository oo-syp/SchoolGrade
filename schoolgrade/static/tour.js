/* Краткий тур при первом входе (2.0). Общий для SchoolGrade и SchoolTest.
   TOUR.run(steps, {onDone}) — steps: [{sel: "CSS-селектор" | null, title: "...", text: "..."}].
   Шаг без sel (или с элементом, которого нет на экране) показывается окном по центру.
   Подсветка — вырез в затемнении вокруг элемента; Esc или «Пропустить» завершает тур. */
(function () {
  "use strict";
  function el(tag, cls, txt) { var e = document.createElement(tag); if (cls) e.className = cls; if (txt != null) e.textContent = txt; return e; }
  function visible(n) {
    if (!n) return false;
    var r = n.getBoundingClientRect();
    return r.width > 0 && r.height > 0 && getComputedStyle(n).visibility !== "hidden";
  }
  function find(sel) {
    if (!sel) return null;
    var list = document.querySelectorAll(sel);
    for (var i = 0; i < list.length; i++) if (visible(list[i])) return list[i];
    return null;
  }
  function run(steps, opt) {
    opt = opt || {};
    steps = (steps || []).filter(function (s) { return !s.sel || s.optional !== true || find(s.sel); });
    if (!steps.length) return;
    var i = 0;
    var bg = el("div", "tour-bg"), hole = el("div", "tour-hole"), pop = el("div", "tour-pop");
    pop.setAttribute("role", "dialog"); pop.setAttribute("aria-modal", "true");
    bg.appendChild(hole); bg.appendChild(pop);
    document.body.appendChild(bg);
    function close(done) {
      document.removeEventListener("keydown", onKey, true);
      window.removeEventListener("resize", draw);
      bg.remove();
      if (opt.onDone) opt.onDone(done);
    }
    function onKey(e) {
      if (e.key === "Escape") { e.preventDefault(); close(false); }
      else if (e.key === "ArrowRight" || e.key === "Enter") { e.preventDefault(); next(); }
      else if (e.key === "ArrowLeft") { e.preventDefault(); prev(); }
    }
    function next() { if (i < steps.length - 1) { i++; draw(); } else close(true); }
    function prev() { if (i > 0) { i--; draw(); } }
    function draw() {
      var s = steps[i], t = find(s.sel);
      pop.innerHTML = "";
      var head = el("div", "tour-h");
      head.appendChild(el("b", null, s.title || ""));
      head.appendChild(el("span", "tour-n", (i + 1) + " / " + steps.length));
      pop.appendChild(head);
      var p = el("div", "tour-t"); p.textContent = s.text || ""; pop.appendChild(p);
      var bar = el("div", "tour-b");
      var skip = el("button", "tour-skip", i < steps.length - 1 ? "Пропустить" : ""); skip.type = "button";
      skip.onclick = function () { close(false); };
      var back = el("button", null, "Назад"); back.type = "button"; back.onclick = prev; back.disabled = i === 0;
      var fw = el("button", "pri", i < steps.length - 1 ? "Далее" : "Начать работу"); fw.type = "button"; fw.onclick = next;
      if (i < steps.length - 1) bar.appendChild(skip); else bar.appendChild(el("span"));
      var r = el("span", "tour-r"); r.appendChild(back); r.appendChild(fw); bar.appendChild(r);
      pop.appendChild(bar);
      if (t) {
        try { t.scrollIntoView({ block: "nearest" }); } catch (e) { /* старый браузер */ }
        var V = window.UI && UI.view ? UI.view() : { w: window.innerWidth, h: window.innerHeight, rect: function (x) { return x.getBoundingClientRect(); } };
        var rc = V.rect(t), pad = 6, VW = V.w, VH = V.h;
        hole.style.display = "block";
        hole.style.left = (rc.left - pad) + "px"; hole.style.top = (rc.top - pad) + "px";
        hole.style.width = (rc.width + pad * 2) + "px"; hole.style.height = (rc.height + pad * 2) + "px";
        bg.classList.remove("center");
        var pw = Math.min(340, VW - 24);
        pop.style.width = pw + "px";
        var ph = pop.offsetHeight || 160;
        var left = rc.right + 14, top = rc.top;
        if (left + pw > VW - 12) { left = Math.max(12, Math.min(rc.left, VW - pw - 12)); top = rc.bottom + 14; }
        if (top + ph > VH - 12) top = Math.max(12, rc.top - ph - 14);
        if (top < 12) top = 12;
        pop.style.left = left + "px"; pop.style.top = top + "px";
      } else {
        hole.style.display = "none";
        bg.classList.add("center");
        pop.style.left = ""; pop.style.top = ""; pop.style.width = "";
      }
      fw.focus();
    }
    document.addEventListener("keydown", onKey, true);
    window.addEventListener("resize", draw);
    draw();
  }
  window.TOUR = { run: run };
})();
