/*
 * Komut şeridi (WP05, Berkan): komut × alıcı tablosu ve SATCOM kesinti bandı (demo planı s. 7).
 * Yalnız sözleşmede dondurulmuş yükler okunur: CommandIssued (command_id, recipients, source),
 * alıcı bazlı CommandDelivered (observer = alıcı; command_id, gateway), SatcomState (state) ve
 * RunEnd.undelivered_commands. "Ulaşmadı" bilgisi koşu sonunda bilinir; imleç koşu sonuna gelmeden
 * gösterilmez. Doğrulama hücresi WP04'ün (engine.crypto, sözleşme v0.2) alıcı bazlı olaylarını okur:
 * CommandVerified (command_id, signers) ve CommandRejected (command_id, reason, signers); panel
 * imzayı yeniden doğrulamaz, yalnız sonucu gösterir. Uygulama hücresi boş kalır: CommandApplied ve
 * TaskStatus yükleri sözleşmede henüz dondurulmadı, panel bunları tahmin etmez. Komutlar önceden
 * tanımlı senaryo girdileridir (scripted_demo), canlı insan kararı değildir.
 */
(function (global) {
  "use strict";

  var doc = global.document;
  var Panel = global.TulparPanel;
  var index = null;

  function $(id) { return doc.getElementById(id); }

  function td(text, className, title) {
    var c = doc.createElement("td");
    c.textContent = text;
    if (className) c.className = className;
    if (title) c.title = title;
    return c;
  }

  /** SATCOM kesinti aralıkları: en az bir ağ geçidinin kapalı olduğu süreler, birleştirilmiş. */
  function outages(events, endT) {
    var down = {}, open = 0, start = null, spans = [];
    events.forEach(function (e) {
      if (e.type !== "SatcomState" || e.subject === null) return;
      var p = e.payload, isDown = p.state !== "up";
      if (isDown && !down[e.subject]) { down[e.subject] = true; open += 1; if (open === 1) start = e.t; }
      if (!isDown && down[e.subject]) { delete down[e.subject]; open -= 1; if (open === 0) spans.push([start, e.t]); }
    });
    if (open > 0) spans.push([start, endT]);
    return spans;
  }

  function build(events, runEnd) {
    var commands = {}, order = [], hasChecks = false;
    events.forEach(function (e) {
      var p = e.payload;
      if (e.type === "CommandIssued" && typeof p.command_id === "string") {
        if (!commands[p.command_id]) order.push(p.command_id);
        commands[p.command_id] = { id: p.command_id, t: e.t, source: String(p.source),
          recipients: Array.isArray(p.recipients) ? p.recipients.map(String) : [], deliveries: {}, checks: {} };
      }
    });
    events.forEach(function (e) {
      var p = e.payload;
      if (e.type === "CommandDelivered" && commands[p.command_id] && e.observer !== null) {
        commands[p.command_id].deliveries[e.observer] = { t: e.t, gateway: p.gateway };
      }
      if ((e.type === "CommandVerified" || e.type === "CommandRejected") && commands[p.command_id] && e.observer !== null) {
        hasChecks = true;
        commands[p.command_id].checks[e.observer] = { t: e.t, ok: e.type === "CommandVerified",
          signers: Array.isArray(p.signers) ? p.signers.map(String) : [],
          reason: e.type === "CommandRejected" ? String(p.reason) : null };
      }
    });
    var undelivered = {};
    if (runEnd && Array.isArray(runEnd.undelivered_commands)) {
      runEnd.undelivered_commands.forEach(function (s) { undelivered[String(s)] = true; });
    }
    var startT = events.length ? events[0].t : 0, endT = events.length ? events[events.length - 1].t : 0;
    return { commands: order.map(function (id) { return commands[id]; }), undelivered: undelivered,
             startT: startT, endT: endT, outages: outages(events, endT), hasChecks: hasChecks };
  }

  function renderBand(state) {
    var band = $("satcom-band");
    band.replaceChildren();
    var span = Math.max(index.endT - index.startT, 1);
    var pct = function (t) { return ((t - index.startT) / span * 100) + "%"; };
    index.outages.forEach(function (o) {
      var seg = doc.createElement("div");
      seg.className = "band-outage";
      seg.style.left = pct(o[0]);
      seg.style.width = ((o[1] - o[0]) / span * 100) + "%";
      seg.title = "SATCOM kesintisi " + Panel.formatTime(o[0]) + "–" + Panel.formatTime(o[1]);
      band.appendChild(seg);
    });
    index.commands.forEach(function (c) {
      var tick = doc.createElement("div");
      tick.className = "band-command";
      tick.style.left = pct(c.t);
      tick.title = c.id + " " + Panel.formatTime(c.t);
      band.appendChild(tick);
    });
    var cursor = doc.createElement("div");
    cursor.className = "band-cursor";
    cursor.style.left = pct(Math.min(Math.max(state.cursor, index.startT), index.endT));
    band.appendChild(cursor);
    $("satcom-band-label").textContent = index.outages.length
      ? "SATCOM kesintisi: " + index.outages.map(function (o) { return Panel.formatTime(o[0]) + "–" + Panel.formatTime(o[1]); }).join(", ") +
        " · çizgiler: komutların verilme anları"
      : "Bu replay'de SATCOM kesintisi yok · çizgiler: komutların verilme anları";
  }

  function render(state) {
    var body = $("command-rows");
    body.replaceChildren();
    var hasData = index && index.commands.length;
    $("command-table").hidden = !hasData;
    $("satcom-band-wrap").hidden = !index;
    $("command-empty").textContent = hasData ? "" : (Panel.events().length ? "Bu replay'de CommandIssued yok." : "Replay yüklenmedi.");
    if (!index) return;
    renderBand(state);
    if (!hasData) return;
    var t = state.cursor, atEnd = t >= index.endT;
    index.commands.forEach(function (c) {
      c.recipients.forEach(function (r, i) {
        var tr = doc.createElement("tr");
        if (c.t > t) tr.className = "future";
        if (state.observer === r) tr.className += " selected";
        if (i === 0) {
          var head = td(c.id + " · " + Panel.formatTime(c.t) + (c.t > t ? " · henüz verilmedi" : ""), "command-id",
            "kaynak " + c.source + (c.source === "scripted_demo" ? " (önceden tanımlı senaryo komutu)" : ""));
          head.rowSpan = c.recipients.length;
          tr.appendChild(head);
        }
        var d = c.deliveries[r], delivery;
        if (c.t > t) delivery = td("—", "cell pending");
        else if (d && d.t <= t) delivery = td("✓ " + Panel.formatTime(d.t) + " · " + d.gateway, "cell delivered");
        else if (atEnd && index.undelivered[c.id + "->" + r]) delivery = td("ulaşmadı", "cell undelivered");
        else delivery = td("yolda", "cell pending");
        var check = c.checks[r], verification;
        if (check && check.t <= t) {
          var who = check.signers.length ? check.signers.join("+") : "imzacı yok";
          verification = check.ok
            ? td("✓ " + who, "cell verified", "ML-DSA-87 ile iki operatör imzası doğrulandı · " + Panel.formatTime(check.t))
            : td("✗ " + check.reason, "cell rejected", "reddedildi · imzacılar: " + who + " · " + Panel.formatTime(check.t));
          if (!check.ok) tr.className += " rejected";
        } else if (!index.hasChecks) verification = td("veri yok", "cell awaiting", "bu replay'de CommandVerified/CommandRejected yok");
        else if (d && d.t <= t) verification = td("bekleniyor", "cell pending", "teslim edildi; doğrulama pencere sonunda");
        else verification = td("—", "cell pending");
        tr.append(td(r), delivery, verification, td("bekleniyor", "cell awaiting", "CommandApplied yükü sözleşmede dondurulmadı"));
        body.appendChild(tr);
      });
    });
  }

  function init() {
    Panel.on(function (state, changed) {
      if (changed.result) index = state.result && state.result.ok ? build(state.result.events, state.result.runEnd) : null;
      if (changed.result || changed.cursor || changed.observer) render(state);
    });
    render(Panel.get());
  }

  doc.addEventListener("DOMContentLoaded", init);
})(window);
