/*
 * Üst şerit, zaman kaydırıcısı ve yer imleri (WP05, Berkan).
 * Üst şerit RunId, senaryo ve koşu durumunu yalnız RunEnd olayından okur. İmleç ve yer imleri
 * görüntü durumudur; replay'e veya başka bir dosyaya yazılmaz.
 * Plan yer imleri, SIMDIS ile panelin ortak kullandığı anlardır (TULPAR 3 günlük demo planı,
 * 14.12.2026, s. 7). Yalnız zaman işaretidir; o anda ne görüneceği replay'den okunur.
 * Manuel yer imleri bu sayfa açıkken tutulur.
 */
(function (global) {
  "use strict";

  var doc = global.document;
  var Panel = global.TulparPanel;
  var STEP_MS = global.TulparReplay.WINDOW_MS;
  var PLAN_BOOKMARKS = [
    { label: "K1", t: 340000 },   // 05:40
    { label: "K2", t: 840000 },   // 14:00
    { label: "K2", t: 1025000 },  // 17:05
    { label: "K3", t: 1380000 },  // 23:00
    { label: "K3", t: 1530000 },  // 25:30
    { label: "K3", t: 1620000 }   // 27:00
  ];

  function $(id) { return doc.getElementById(id); }

  function field(label, value) {
    var span = doc.createElement("span");
    var b = doc.createElement("b");
    b.textContent = label + " ";
    span.append(b, doc.createTextNode(value));
    return span;
  }

  function bounds() {
    var events = Panel.events();
    return events.length ? [events[0].t, events[events.length - 1].t] : [0, 0];
  }

  function renderRunBar(state) {
    var bar = $("run-bar");
    bar.replaceChildren();
    var r = state.result;
    if (!r || !r.ok) { bar.append(field("RunId", "—")); return; }
    var end = r.runEnd;
    bar.append(
      field("RunId", end && end.run_id != null ? String(end.run_id) : "RunEnd yok"),
      field("Senaryo", end && end.scenario_id != null ? String(end.scenario_id) : "—"),
      field("Durum", end && end.status != null ? String(end.status) : "—"),
      field("Pencere", end && end.windows != null ? String(end.windows) : "—"),
      field("Olay", String(r.events.length))
    );
    if (end && Array.isArray(end.missing) && end.missing.length) {
      bar.append(field("Eksik", end.missing.length + " madde (koşu tamamlanmamış)"));
    }
  }

  function renderCursor(state) {
    var b = bounds();
    var slider = $("cursor");
    slider.min = String(b[0]);
    slider.max = String(b[1]);
    slider.value = String(state.cursor);
    $("plan-bookmarks").querySelectorAll("button").forEach((btn, i) => {
      btn.setAttribute("aria-current", String(PLAN_BOOKMARKS[i].t === state.cursor));
    });
    var window_ = Math.floor(state.cursor / STEP_MS);
    var shown = Panel.events().length ? global.TulparReplay.indexAt(Panel.events(), state.cursor) : 0;
    var r = state.result;
    // Sınırdaki an sonraki pencereye aittir; RunEnd anında açık pencere yoktur, "koşu sonu" yazılır.
    var atRunEnd = r && r.ok && r.runEnd && state.cursor >= r.events[r.events.length - 1].t;
    $("cursor-label").textContent = Panel.formatTime(state.cursor) +
      (atRunEnd ? " · koşu sonu" : " · pencere " + window_) + " · " + shown + " olay gerçekleşmiş";
    var disabled = !Panel.events().length;
    ["cursor", "to-start", "step-back", "step-fwd", "to-end", "bookmark-add"].forEach(function (id) { $(id).disabled = disabled; });
  }

  function renderBookmarks(state) {
    var list = $("bookmark-list");
    list.replaceChildren();
    state.bookmarks.forEach(function (t, i) {
      var li = doc.createElement("li");
      var go = doc.createElement("button");
      go.type = "button";
      go.textContent = "Y" + (i + 1) + " " + Panel.formatTime(t);
      go.addEventListener("click", function () { Panel.set({ cursor: t }); });
      var del = doc.createElement("button");
      del.type = "button";
      del.textContent = "×";
      del.title = "Yer imini kaldır";
      del.addEventListener("click", function () {
        Panel.set({ bookmarks: state.bookmarks.filter(function (_, j) { return j !== i; }) });
      });
      li.append(go, del);
      list.appendChild(li);
    });
  }

  function renderPlanBookmarks() {
    var list = $("plan-bookmarks");
    list.replaceChildren();
    var b = bounds(), has = Panel.events().length > 0;
    PLAN_BOOKMARKS.forEach(function (m) {
      var li = doc.createElement("li");
      var go = doc.createElement("button");
      go.type = "button";
      go.className = "plan";
      go.textContent = m.label + " " + Panel.formatTime(m.t).slice(0, 5);
      go.disabled = !has || m.t < b[0] || m.t > b[1];  // replay bu anı kapsamıyorsa atlanamaz
      go.addEventListener("click", function () { Panel.set({ cursor: m.t }); });
      li.appendChild(go);
      list.appendChild(li);
    });
  }

  function moveTo(t) {
    var b = bounds();
    Panel.set({ cursor: Math.min(b[1], Math.max(b[0], t)) });
  }

  function init() {
    $("cursor").addEventListener("input", function (ev) { moveTo(Number(ev.target.value)); });
    $("to-start").addEventListener("click", function () { moveTo(bounds()[0]); });
    $("to-end").addEventListener("click", function () { moveTo(bounds()[1]); });
    $("step-back").addEventListener("click", function () { moveTo(Panel.get().cursor - STEP_MS); });
    $("step-fwd").addEventListener("click", function () { moveTo(Panel.get().cursor + STEP_MS); });
    $("bookmark-add").addEventListener("click", function () {
      var s = Panel.get();
      if (s.bookmarks.indexOf(s.cursor) >= 0) return;
      Panel.set({ bookmarks: s.bookmarks.concat([s.cursor]).sort(function (a, b) { return a - b; }) });
    });
    Panel.on(function (state, changed) {
      if (changed.result) { renderRunBar(state); renderPlanBookmarks(); }
      if (changed.result || changed.cursor) renderCursor(state);
      if (changed.result || changed.bookmarks) renderBookmarks(state);
    });
    renderPlanBookmarks();
    renderRunBar(Panel.get());
    renderCursor(Panel.get());
  }

  doc.addEventListener("DOMContentLoaded", init);
})(window);
