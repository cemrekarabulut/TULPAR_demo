/* Read-only v0.3 projection. Keep each observer's events separate. A correction
 * becomes visible at its replay time, never backdated to the affected window. */
(function (global) {
  "use strict";
  const Panel = global.TulparPanel;
  const get = id => document.getElementById(id);
  const node = (tag, value, cls) => {
    const el = document.createElement(tag);
    if (value != null) el.textContent = String(value);
    if (cls) el.className = cls;
    return el;
  };
  const signed = new Intl.NumberFormat("en", {signDisplay: "exceptZero", useGrouping: false});
  const states = ["Trusted", "Watch", "Restricted", "Quarantined"];
  let platforms = [], changes = [], trust = new Map(), observer = "";

  function trustAt(row, col) {
    if (row === col) return "self";
    const event = trust.get(row)?.get(col);
    return event ? event.payload.new : "Trusted";
  }
  function rebuild(events) {
    const ids = new Set(), claims = new Set();
    changes = [];
    for (const e of events) {
      if (e.type === "PlatformSample") ids.add(e.subject);
      if (["TrustState", "ChannelState", "HistoryCorrection", "LlrUpdate", "ClaimClass"].includes(e.type)) {
        changes.push(e);
        if (["LlrUpdate", "ClaimClass"].includes(e.type) ||
            (e.type === "HistoryCorrection" && e.payload.kind === "claim")) claims.add(e.subject);
      }
    }
    platforms = Array.from(ids).filter(Boolean);
    const select = get("claim-select");
    select.replaceChildren(...Array.from(claims).filter(Boolean).sort().map(id => new Option(id, id)));
    select.disabled = !select.length;
    const first = Array.from(claims).find(id => /^C1(-|$)/.test(id));
    if (first) select.value = first;
    const picker = get("local-observer");
    picker.replaceChildren(...platforms.map(id => new Option(id, id)));
    picker.disabled = !platforms.length;
  }

  function matrix() {
    const table = get("trust-matrix");
    table.replaceChildren();
    get("matrix-size").textContent = platforms.length ? platforms.length + " × " + platforms.length : "";
    if (!platforms.length) return;
    const head = table.createTHead().insertRow();
    head.append(node("th", "↓ / →"));
    for (const id of platforms) head.append(node("th", id));
    const body = table.createTBody();
    for (const row of platforms) {
      const tr = body.insertRow();
      const name = node("th");
      const pick = node("button", row);
      pick.type = "button";
      pick.addEventListener("click", () => choose(row));
      name.append(pick);
      tr.append(name);
      if (row === observer) tr.className = "focused";
      for (const col of platforms) {
        const value = trustAt(row, col), e = trust.get(row)?.get(col);
        const td = tr.insertCell();
        td.dataset.observer = row;
        td.dataset.subject = col;
        td.dataset.state = value;
        td.title = row + " → " + col + " · " + value + (e ? " · " + Panel.formatTime(e.t) : "");
        td.setAttribute("aria-label", td.title);
        td.textContent = value === "self" ? "·" : value === "Quarantined" ? "×" : "";
      }
    }
  }

  function plot(value, thresholds) {
    const axis = get("llr-axis");
    axis.replaceChildren();
    const limits = Object.entries(thresholds || {}).filter(([, n]) => Number.isFinite(n));
    // Axis ticks are visual references. Only the named policy values get threshold markers.
    const ticks = new Set([-7000, -4000, 0, 4000, 7000]);
    limits.forEach(([, n]) => ticks.add(n));
    const extent = Math.max(12500, Math.abs(value), ...Array.from(ticks, Math.abs));
    const pct = n => (50 + n / extent * 46) + "%";
    const bar = node("div", null, "llr-bar");
    bar.style.left = pct(Math.min(0, value));
    bar.style.width = (Math.abs(value) / extent * 46) + "%";
    axis.append(bar);
    for (const n of ticks) {
      const marker = limits.find(([, v]) => v === n);
      const line = node("span", n > 0 ? "+" + n : n, marker ? "tick limit" : "tick");
      line.style.left = pct(n);
      if (marker) line.title = marker[0] + " = " + n;
      axis.append(line);
    }
  }

  function llr(events) {
    const id = get("claim-select").value;
    let result = null, label, thresholds, correction;
    for (const e of events) {
      if (e.subject !== id) continue;
      const p = e.payload;
      if (e.type === "LlrUpdate") {
        result = p;
        label = p.class;
        thresholds = p.thresholds;
        correction = null;
      } else if (e.type === "ClaimClass") {
        label = p.new;
        thresholds = p.thresholds;
      } else if (e.type === "HistoryCorrection" && p.kind === "claim") {
        result = p.new;
        label = result?.class;
        correction = p;
      }
    }
    const has = Number.isFinite(result?.llr);
    get("llr-content").hidden = !has;
    get("llr-empty").hidden = has;
    get("llr-value").textContent = has ? result.llr : "—";
    get("claim-class").textContent = label || "";
    get("llr-axis").replaceChildren();
    const list = get("contributions");
    list.replaceChildren();
    get("correction").textContent = "";
    get("thresholds").textContent = "";
    if (!has) return;
    plot(result.llr, thresholds);
    if (thresholds) get("thresholds").textContent = Object.entries(thresholds)
      .map(([k, v]) => k + " " + v).join("   ·   ");
    if (correction) get("correction").textContent = "Düzeltme   " +
      (correction.old?.llr ?? "—") + " → " + result.llr;
    if (!Array.isArray(result.contributions)) return;
    for (const item of result.contributions) {
      if (!item || !Array.isArray(item.root)) continue;
      const row = node("li");
      row.append(node("span", item.root.join(" / ")), node("span", item.modality || "—", "muted"),
        node("b", signed.format(item.llr)));
      if (Array.isArray(item.records)) row.title = item.records.join(", ");
      list.append(row);
    }
  }

  function render(state) {
    observer = state.observer || (platforms.includes("UAV-1") ? "UAV-1" : platforms[0]);
    get("local-observer").value = observer || "";
    trust = new Map();
    const local = [], channels = new Map();
    for (const e of changes) {
      if (e.t > state.cursor) break;
      const p = e.payload;
      const history = e.type === "HistoryCorrection";
      if (e.type === "TrustState" || (history && p.kind === "trust")) {
        if (!trust.has(e.observer)) trust.set(e.observer, new Map());
        trust.get(e.observer).set(e.subject, e);
      }
      if (e.observer !== observer) continue;
      local.push(e);
      if (e.type === "ChannelState" || (history && p.kind === "channel")) {
        channels.set(e.subject + " / " + p.channel, e);
      }
    }
    const box = get("channel-list");
    box.replaceChildren();
    if (!channels.size) box.append(node("span", "Henüz kanal değişimi yok.", "muted"));
    for (const [name, e] of channels) {
      const p = e.payload, line = node("div", null, "channel-line");
      line.append(node("b", name), node("span", p.old + " → " + p.new),
        node("span", Panel.formatTime(e.t).slice(0, 5) + " · " + p.reason, "muted"));
      box.append(line);
    }
    matrix();
    llr(local);
  }

  function choose(id) {
    const filter = get("observer-filter");
    if (Array.from(filter.options).some(o => o.value === id)) {
      filter.value = id;
      filter.dispatchEvent(new Event("change"));
    } else Panel.set({ observer: id });
  }
  global.TulparDecisions = Object.freeze({ ring: id => trustAt(observer, id) });
  document.addEventListener("DOMContentLoaded", () => {
    const legend = get("trust-legend");
    for (const value of [...states, "self"]) {
      const item = node("span", value);
      item.dataset.state = value;
      legend.append(item);
    }
    get("local-observer").addEventListener("change", e => choose(e.target.value));
    get("claim-select").addEventListener("change", () => render(Panel.get()));
    Panel.on((state, changed) => {
      if (changed.result) rebuild(Panel.events());
      if (changed.result || changed.cursor || changed.observer) render(state);
    });
    rebuild([]);
    render(Panel.get());
  });
})(window);
