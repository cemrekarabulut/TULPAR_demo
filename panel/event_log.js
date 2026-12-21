/*
 * Dosya seçimi, hata kutusu ve genel olay listesi (WP05, Berkan).
 * Yalnız ayrıştırılmış replay'i gösterir: süzme ve sayfalama görüntü durumudur, olay değiştirilmez.
 * Gözlemci süzgeci yalnız o gözlemcinin olaylarını gösterir; bir gözlemcinin sonucu başka satırlara
 * kopyalanmaz. Ağ isteği, canlı bağlantı veya komut gönderme yoktur.
 * İmza rozeti WP04'ün (sözleşme v0.3) sonuç olaylarından gelir: RecordAccepted/RecordRejected
 * (record_id, reason) ve CommandVerified/CommandRejected (signers, reason). Panel imzayı yeniden
 * doğrulamaz; kayıt yalnız ML-DSA-87 doğrulamasından geçtikten sonra depoya kabul edilir.
 */
(function (global) {
  "use strict";

  var PAGE_SIZE = 200;
  var NO_OBSERVER = "\u0000none";  // gözlemcisi null olan olaylar için seçenek değeri
  var doc = global.document;
  var Panel = global.TulparPanel;
  var view = { filtered: [], page: 0, open: null };  // open: ham JSON'u açık olayın seq'i

  function $(id) { return doc.getElementById(id); }

  function cell(text, className) {
    var td = doc.createElement("td");
    td.textContent = text;  // innerHTML kullanılmaz; dosya içeriği metin olarak gösterilir
    if (className) td.className = className;
    return td;
  }

  var DIGEST_CHARS = 8;  // kayıt özetinin gösterilen ilk karakterleri (demo planı s. 8)

  function shortId(id) { return typeof id === "string" ? id.slice(0, DIGEST_CHARS) : "?"; }

  /** İmza sonucu rozeti; WP04 olayı değilse null. */
  function signatureBadge(e) {
    var p = e.payload, text = null, ok = true;
    if (e.type === "RecordAccepted") text = "ML-DSA-87 doğrulandı · " + shortId(p.record_id);
    else if (e.type === "RecordRejected") { text = "✗ " + p.reason + " · " + shortId(p.record_id); ok = false; }
    else if (e.type === "CommandVerified") text = "ML-DSA-87 · " + (Array.isArray(p.signers) ? p.signers.join("+") : "?");
    else if (e.type === "CommandRejected") { text = "✗ " + p.reason; ok = false; }
    if (text === null) return null;
    var span = doc.createElement("span");
    span.className = "sig-badge " + (ok ? "ok" : "bad");
    span.textContent = text;
    return span;
  }

  function option(value, text) {
    var opt = doc.createElement("option");
    opt.value = value;
    opt.textContent = text;
    return opt;
  }

  function typeCell(e) {
    var td = cell(e.type);
    var badge = signatureBadge(e);
    if (badge) td.append(" ", badge);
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

  function fillFilters(events) {
    var types = Array.from(new Set(events.map(function (e) { return e.type; }))).sort();
    var select = $("type-filter");
    select.replaceChildren(option("", "Tüm türler (" + types.length + ")"));
    types.forEach(function (type) { select.appendChild(option(type, type)); });

    var observers = Array.from(new Set(events.map(function (e) { return e.observer; })
      .filter(function (o) { return o !== null; }))).sort();
    var obs = $("observer-filter");
    obs.replaceChildren(option("", "Tüm gözlemciler (" + observers.length + ")"));
    if (events.some(function (e) { return e.observer === null; })) obs.appendChild(option(NO_OBSERVER, "Gözlemcisiz olaylar"));
    observers.forEach(function (o) { obs.appendChild(option(o, o)); });

    var empty = events.length === 0;
    ["type-filter", "text-filter", "observer-filter", "window-only"].forEach(function (id) { $(id).disabled = empty; });
  }

  function applyFilter() {
    var events = Panel.events();
    var type = $("type-filter").value;
    var observer = $("observer-filter").value;
    var needle = $("text-filter").value.trim().toLowerCase();
    var w = global.TulparReplay.WINDOW_MS;
    var windowStart = Math.floor(Panel.get().cursor / w) * w;
    var windowOnly = $("window-only").checked;
    view.filtered = events.filter(function (e) {
      if (type && e.type !== type) return false;
      if (observer === NO_OBSERVER ? e.observer !== null : observer && e.observer !== observer) return false;
      if (windowOnly && (e.t < windowStart || e.t >= windowStart + w)) return false;
      if (!needle) return true;
      return [e.observer, e.subject, JSON.stringify(e.payload)].some(function (v) {
        return v !== null && String(v).toLowerCase().indexOf(needle) >= 0;
      });
    });
    view.page = 0;
    render();
  }

  function render() {
    var body = $("event-rows");
    body.replaceChildren();
    var pages = Math.max(1, Math.ceil(view.filtered.length / PAGE_SIZE));
    var start = view.page * PAGE_SIZE;
    view.filtered.slice(start, start + PAGE_SIZE).forEach(function (e) {
      var tr = doc.createElement("tr");
      var open = view.open === e.seq;
      tr.className = "event" + (open ? " open" : "");
      tr.tabIndex = 0;
      tr.setAttribute("aria-expanded", open ? "true" : "false");
      tr.title = "Ham JSON için tıklayın";
      tr.append(
        cell(String(e.seq), "num"),
        cell(Panel.formatTime(e.t), "num"),
        typeCell(e),
        cell(e.observer === null ? "—" : e.observer),
        cell(e.subject === null ? "—" : e.subject),
        cell((e.type === "RecordAccepted" || e.type === "RecordRejected") ? shortId(e.payload.record_id) :
          e.type === "DigestMismatch" ? shortId(e.payload.peer_digest) : "—", "num"),
        cell(JSON.stringify(e.payload), "payload")
      );
      var toggle = function () { view.open = open ? null : e.seq; render(); };
      tr.addEventListener("click", toggle);
      tr.addEventListener("keydown", function (ev) { if (ev.key === "Enter") toggle(); });
      body.appendChild(tr);
      if (open) {
        // Ham JSON: replay satırı olduğu gibi, yalnız metin olarak (innerHTML yok).
        var detail = doc.createElement("tr");
        detail.className = "raw";
        var td = doc.createElement("td");
        td.colSpan = 7;
        var pre = doc.createElement("pre");
        pre.textContent = JSON.stringify(e, null, 2);
        td.appendChild(pre);
        detail.appendChild(td);
        body.appendChild(detail);
      }
    });
    $("page-info").textContent = view.filtered.length
      ? "Sayfa " + (view.page + 1) + " / " + pages + " · " + view.filtered.length + " olay"
      : "Gösterilecek olay yok";
    $("prev-page").disabled = view.page === 0;
    $("next-page").disabled = view.page >= pages - 1;
  }

  function showResult(result) {
    var summary = $("summary");
    $("test-only").hidden = !result.testOnly;
    if (result.ok) {
      var events = result.events;
      summary.textContent = result.sourceName + " · " + events.length + " olay · " +
        Panel.formatTime(events[0].t) + " – " + Panel.formatTime(events[events.length - 1].t);
      showProblems("", []);
    } else {
      summary.textContent = result.sourceName + " açılamadı";
      showProblems("Dosya okunamadı. Hiçbir olay gösterilmiyor:", result.problems);
    }
    fillFilters(result.ok ? result.events : []);
    var last = result.ok ? result.events[result.events.length - 1].t : 0;
    // Yeni dosya: imleç koşu sonunda, gözlemci ve yer imleri sıfır. Kartlar bu durumdan beslenir.
    Panel.set({ result: result, cursor: last, observer: "", bookmarks: [] });
    applyFilter();
  }

  let readSerial = 0;
  function onFileChosen(file) {
    if (!file) return;
    const serial = ++readSerial;
    var reader = new FileReader();
    reader.onload = function () {
      if (serial !== readSerial) return;
      // Baytlar katı UTF-8 ile çözülür; readAsText bozuk baytları sessizce U+FFFD yapardı.
      showResult(global.TulparReplay.parseBytes(reader.result, file.name));
    };
    reader.onerror = function () {
      if (serial !== readSerial) return;
      showResult({ ok: false, sourceName: file.name, testOnly: false, events: [], runEnd: null,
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
    $("window-only").addEventListener("change", applyFilter);
    $("observer-filter").addEventListener("change", function () {
      var v = $("observer-filter").value;
      Panel.set({ observer: v === NO_OBSERVER ? "" : v });
      applyFilter();
    });
    $("prev-page").addEventListener("click", function () { view.page -= 1; render(); });
    $("next-page").addEventListener("click", function () { view.page += 1; render(); });
    Panel.on(function (state, changed) {
      if (changed.cursor && $("window-only").checked) applyFilter();
    });
    fillFilters([]);
    render();
  }

  global.TulparEventLog = Object.freeze({ showResult: showResult, formatTime: Panel.formatTime });
  doc.addEventListener("DOMContentLoaded", init);
})(window);
