/*
 * Koşu A = Koşu B rozeti (WP05, Berkan; demo planı s. 8, kabul T01).
 * WP04'ün (engine.audit, sözleşme v0.2) her koşunun klasörüne yazdığı manifest.json dosyalarını
 * salt okunur açar ve karar özetlerini (decision_digest.value) karşılaştırır. Panel özeti yeniden
 * hesaplamaz; replay'den ayrı bir girdi olduğu için RunId'nin yüklü replay ile aynı olduğu da
 * gösterilir. Ağ isteği veya dosya yazma yoktur.
 */
(function (global) {
  "use strict";

  var FORMAT = "tulpar-demo-manifest/1";
  var DIGEST_RE = /^[0-9a-f]{64}$/;
  var doc = global.document;
  var Panel = global.TulparPanel;
  var manifests = [];  // { name, runId, status, digest } veya { name, error }

  function $(id) { return doc.getElementById(id); }

  /** Manifest baytlarını katı UTF-8 ile çözer ve gerekli alanları denetler. */
  function parseManifest(buffer, name) {
    var text;
    try {
      text = new TextDecoder("utf-8", { fatal: true, ignoreBOM: false }).decode(buffer);
    } catch (err) {
      return { name: name, error: "dosya UTF-8 metin değil" };
    }
    var m;
    try { m = JSON.parse(text); } catch (err) { return { name: name, error: "geçerli JSON değil" }; }
    if (m === null || typeof m !== "object" || Array.isArray(m)) return { name: name, error: "nesne değil" };
    if (m.format !== FORMAT) return { name: name, error: "biçim " + FORMAT + " değil" };
    var d = m.decision_digest;
    if (!d || d.algorithm !== "sha256" || typeof d.value !== "string" || !DIGEST_RE.test(d.value)) {
      return { name: name, error: "decision_digest.value 64 haneli sha256 değil" };
    }
    return { name: name, runId: m.run_id == null ? null : String(m.run_id),
             status: m.status == null ? null : String(m.status), digest: d.value };
  }

  /** Rozet durumu: { state: "none"|"single"|"equal"|"differ"|"error", text, title }. */
  function compare(list, replayRunId) {
    if (!list.length) return { state: "none", text: "", title: "" };
    var bad = list.filter(function (m) { return m.error; });
    if (bad.length) {
      return { state: "error", text: "Manifest okunamadı",
               title: bad.map(function (m) { return m.name + ": " + m.error; }).join("\n") };
    }
    var notes = [];
    list.forEach(function (m) {
      if (m.status !== "COMPLETE") notes.push(m.name + ": durum " + m.status + " (tamamlanmamış koşu)");
      if (replayRunId !== null && m.runId !== replayRunId) notes.push(m.name + ": RunId " + m.runId + ", yüklü replay " + replayRunId);
    });
    var title = list.map(function (m) { return m.name + " · " + m.runId + " · " + m.digest; }).concat(notes).join("\n");
    var short = list[0].digest.slice(0, 8);
    if (list.length === 1) {
      return { state: "single", text: "Karar özeti " + short + " · tek koşu", title: title + "\nKarşılaştırma için ikinci koşunun manifest'ini de seçin." };
    }
    var same = list.every(function (m) { return m.digest === list[0].digest; });
    var complete = notes.length === 0;
    if (same && complete) return { state: "equal", text: "Koşu A = Koşu B · " + short, title: title };
    return { state: "differ", text: same ? "Özet aynı, uyarı var" : "Koşu A ≠ Koşu B", title: title };
  }

  function replayRunId() {
    var r = Panel.get().result;
    return r && r.ok && r.runEnd && r.runEnd.run_id != null ? String(r.runEnd.run_id) : null;
  }

  function render() {
    var badge = $("ab-badge");
    var c = compare(manifests, replayRunId());
    badge.hidden = c.state === "none";
    badge.className = "ab-badge " + c.state;
    badge.textContent = c.text;
    badge.title = c.title;
  }

  function onFiles(files) {
    var list = Array.from(files);
    if (!list.length) return;
    var results = new Array(list.length), left = list.length;
    list.forEach(function (file, i) {
      var reader = new FileReader();
      reader.onload = function () { results[i] = parseManifest(reader.result, file.name); done(); };
      reader.onerror = function () { results[i] = { name: file.name, error: "dosya okunamadı" }; done(); };
      reader.readAsArrayBuffer(file);
    });
    function done() {
      left -= 1;
      if (left === 0) { manifests = results; render(); }
    }
  }

  function init() {
    $("manifest-input").addEventListener("change", function (ev) {
      var files = ev.target.files;
      onFiles(files);
      ev.target.value = "";
    });
    Panel.on(function (state, changed) { if (changed.result) render(); });
    render();
  }

  global.TulparRuns = Object.freeze({ parseManifest: parseManifest, compare: compare });
  doc.addEventListener("DOMContentLoaded", init);
})(window);
