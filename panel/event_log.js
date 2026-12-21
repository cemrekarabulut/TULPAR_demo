/*
 * Genel olay listesi ve dosya seçimi (WP05, Berkan).
 * Yalnız ayrıştırılmış replay'i gösterir: süzme ve sayfalama görüntü durumudur, olay değiştirilmez.
 * Ağ isteği, canlı bağlantı veya komut gönderme yoktur.
 */
(function (global) {
  "use strict";

  var PAGE_SIZE = 200;
  var doc = global.document;
  var state = { result: null, filtered: [], page: 0 };

  function $(id) { return doc.getElementById(id); }

  function formatTime(ms) {
    var total = Math.floor(ms / 1000);
    var mm = String(Math.floor(total / 60)).padStart(2, "0");
    var ss = String(total % 60).padStart(2, "0");
    var rest = String(ms % 1000).padStart(3, "0");
    return mm + ":" + ss + "." + rest;
  }

  function cell(text, className) {
    var td = doc.createElement("td");
    td.textContent = text;  // innerHTML kullanılmaz; dosya içeriği metin olarak gösterilir
    if (className) td.className = className;
    return td;
  }

  function showProblems(title, problems) {
    var box = $("problems");
    box.replaceChildren();
    if (!problems.length) { box.hidden = true; return; }
    var heading = doc.createElement("strong");
    heading.textContent = title;
    var list = doc.createElement("ul");
    problems.forEach(function (p) {
      var li = doc.createElement("li");
      li.textContent = p;
      list.appendChild(li);
    });
    box.append(heading, list);
    box.hidden = false;
  }

  function fillTypeFilter(events) {
    var select = $("type-filter");
    var types = Array.from(new Set(events.map(function (e) { return e.type; }))).sort();
    select.replaceChildren();
    var all = doc.createElement("option");
    all.value = "";
    all.textContent = "Tüm türler (" + types.length + ")";
    select.appendChild(all);
    types.forEach(function (type) {
      var opt = doc.createElement("option");
      opt.value = type;
      opt.textContent = type;
      select.appendChild(opt);
    });
    select.disabled = events.length === 0;
    $("text-filter").disabled = events.length === 0;
  }

  function applyFilter() {
    var events = state.result && state.result.ok ? state.result.events : [];
    var type = $("type-filter").value;
    var needle = $("text-filter").value.trim().toLowerCase();
    state.filtered = events.filter(function (e) {
      if (type && e.type !== type) return false;
      if (!needle) return true;
      return [e.observer, e.subject, JSON.stringify(e.payload)].some(function (v) {
        return v !== null && String(v).toLowerCase().indexOf(needle) >= 0;
      });
    });
    state.page = 0;
    render();
  }

  function render() {
    var body = $("event-rows");
    body.replaceChildren();
    var pages = Math.max(1, Math.ceil(state.filtered.length / PAGE_SIZE));
    var start = state.page * PAGE_SIZE;
    state.filtered.slice(start, start + PAGE_SIZE).forEach(function (e) {
      var tr = doc.createElement("tr");
      tr.append(
        cell(String(e.seq), "num"),
        cell(formatTime(e.t), "num"),
        cell(e.type),
        cell(e.observer === null ? "—" : e.observer),
        cell(e.subject === null ? "—" : e.subject),
        cell(JSON.stringify(e.payload), "payload")
      );
      body.appendChild(tr);
    });
    $("page-info").textContent = state.filtered.length
      ? "Sayfa " + (state.page + 1) + " / " + pages + " · " + state.filtered.length + " olay"
      : "Gösterilecek olay yok";
    $("prev-page").disabled = state.page === 0;
    $("next-page").disabled = state.page >= pages - 1;
  }

  function showResult(result) {
    state.result = result;
    var summary = $("summary");
    $("test-only").hidden = !result.testOnly;
    if (result.ok) {
      var events = result.events;
      summary.textContent = result.sourceName + " · " + events.length + " olay · " +
        formatTime(events[0].t) + " – " + formatTime(events[events.length - 1].t);
      showProblems("", []);
    } else {
      summary.textContent = result.sourceName + " açılamadı";
      showProblems("Dosya okunamadı. Hiçbir olay gösterilmiyor:", result.problems);
    }
    fillTypeFilter(result.ok ? result.events : []);
    applyFilter();
  }

  function onFileChosen(file) {
    if (!file) return;
    var reader = new FileReader();
    reader.onload = function () {
      // Baytlar katı UTF-8 ile çözülür; readAsText bozuk baytları sessizce U+FFFD yapardı.
      showResult(global.TulparReplay.parseBytes(reader.result, file.name));
    };
    reader.onerror = function () {
      showResult({ ok: false, sourceName: file.name, testOnly: false, events: [],
                   problems: ["dosya okunamadı (" + (reader.error && reader.error.name) + ")"] });
    };
    reader.readAsArrayBuffer(file);
  }

  function init() {
    $("file-input").addEventListener("change", function (ev) {
      var file = ev.target.files[0];
      // Alan sıfırlanır; aynı dosya düzenlenip yeniden seçildiğinde de "change" gelir.
      ev.target.value = "";
      onFileChosen(file);
    });
    $("type-filter").addEventListener("change", applyFilter);
    $("text-filter").addEventListener("input", applyFilter);
    $("prev-page").addEventListener("click", function () { state.page -= 1; render(); });
    $("next-page").addEventListener("click", function () { state.page += 1; render(); });
    fillTypeFilter([]);
    render();
  }

  global.TulparEventLog = Object.freeze({ showResult: showResult, formatTime: formatTime });
  doc.addEventListener("DOMContentLoaded", init);
})(window);
