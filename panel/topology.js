/*
 * Topoloji kartı (WP05, Berkan). Yalnız sözleşmede dondurulmuş simülasyon yüklerini okur:
 * PlatformSample (kind, group, x_cm, y_cm), LinkChange (a, b, state), SatcomState (state, endpoint).
 * İmleçteki görünüm, her platformun imleçten önceki SON örneğidir; ara değer (interpolation)
 * üretilmez. Bağlantı ve SATCOM durumu imleçten önceki son değişikliktir. Çizim kuralı demo
 * planından (s. 6): bağlantı açıkken yeşil, kapalıyken kesik kırmızı; SATCOM, soyut uç noktaya
 * (payload.endpoint, ör. SUP-EP) giden çizgidir ve kesintide gri kesiktir. Uç noktanın yeri
 * coğrafi değildir, sahnenin üstüne konur. Güven/durum halkaları
 * çizilmez: TrustState yükü ve durum adları sözleşmede henüz dondurulmadı (açık karar 3–4).
 * Grup renkleri geçicidir; kaynak plandaki renkler repoda yok.
 */
(function (global) {
  "use strict";

  var doc = global.document;
  var Panel = global.TulparPanel;
  var SVG = "http://www.w3.org/2000/svg";
  var W = 640, H = 380, PAD = 28, TOP = 40;  // TOP: soyut SATCOM uç noktası için üst boşluk
  var GROUP_COLORS = ["#3b6ea8", "#b86b2a", "#4f8a4b", "#7a5aa6", "#8a6d3b"];  // geçici, sırayla
  var index = null;

  function $(id) { return doc.getElementById(id); }

  function el(name, attrs, text) {
    var node = doc.createElementNS(SVG, name);
    Object.keys(attrs).forEach(function (k) { node.setAttribute(k, String(attrs[k])); });
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function lastAtOrBefore(list, t) {  // list t'ye göre sıralı; ikili arama
    var lo = 0, hi = list.length;
    while (lo < hi) { var mid = (lo + hi) >> 1; if (list[mid].t <= t) lo = mid + 1; else hi = mid; }
    return lo ? list[lo - 1] : null;
  }

  function isNum(v) { return typeof v === "number" && isFinite(v); }

  function build(events) {
    var samples = {}, links = {}, satcom = {}, groups = [];
    var minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity;
    events.forEach(function (e) {
      var p = e.payload;
      if (e.type === "PlatformSample" && e.subject !== null && isNum(p.x_cm) && isNum(p.y_cm)) {
        (samples[e.subject] = samples[e.subject] || []).push({ t: e.t, x: p.x_cm, y: p.y_cm, group: String(p.group), kind: String(p.kind) });
        if (groups.indexOf(String(p.group)) < 0) groups.push(String(p.group));
        minX = Math.min(minX, p.x_cm); maxX = Math.max(maxX, p.x_cm);
        minY = Math.min(minY, p.y_cm); maxY = Math.max(maxY, p.y_cm);
      } else if (e.type === "LinkChange" && typeof p.a === "string" && typeof p.b === "string") {
        var key = p.a + "|" + p.b;
        (links[key] = links[key] || []).push({ t: e.t, a: p.a, b: p.b, state: String(p.state) });
      } else if (e.type === "SatcomState" && e.subject !== null) {
        (satcom[e.subject] = satcom[e.subject] || []).push({ t: e.t, state: String(p.state), endpoint: p.endpoint });
      }
    });
    groups.sort();
    if (minX === Infinity) return null;
    var spanX = Math.max(maxX - minX, 1), spanY = Math.max(maxY - minY, 1);
    var scale = Math.min((W - 2 * PAD) / spanX, (H - 2 * PAD - TOP) / spanY);
    return {
      samples: samples, links: links, satcom: satcom, groups: groups,
      px: function (x) { return PAD + (x - minX) * scale; },
      py: function (y) { return H - PAD - (y - minY) * scale; },  // kuzey yukarı
      spanKm: (spanX / 100000).toFixed(1)
    };
  }

  function colorOf(group) {
    var i = index.groups.indexOf(group);
    return GROUP_COLORS[i % GROUP_COLORS.length];
  }

  function render(state) {
    var box = $("topology");
    box.replaceChildren();
    var legend = $("topology-legend");
    legend.replaceChildren();
    if (!index) {
      var msg = doc.createElement("p");
      msg.className = "muted";
      msg.textContent = Panel.events().length ? "Bu replay'de PlatformSample yok." : "Replay yüklenmedi.";
      box.appendChild(msg);
      return;
    }
    var t = state.cursor;
    var svg = el("svg", { viewBox: "0 0 " + W + " " + H, role: "img", "aria-label": "Topoloji, imleç " + Panel.formatTime(t) });
    var pos = {};
    Object.keys(index.samples).forEach(function (pid) {
      var s = lastAtOrBefore(index.samples[pid], t);
      if (s) pos[pid] = s;
    });
    var up = 0, down = 0;
    Object.keys(index.links).forEach(function (key) {
      var l = lastAtOrBefore(index.links[key], t);
      if (!l || !pos[l.a] || !pos[l.b]) return;
      var isUp = l.state === "up";
      if (isUp) up += 1; else down += 1;
      svg.appendChild(el("line", {
        x1: index.px(pos[l.a].x), y1: index.py(pos[l.a].y), x2: index.px(pos[l.b].x), y2: index.py(pos[l.b].y),
        "class": isUp ? "link up" : "link down"
      }));
    });
    var satLines = [], endpoint = null, ex = W / 2, ey = 18;
    Object.keys(index.satcom).sort().forEach(function (gw) {
      var s = lastAtOrBefore(index.satcom[gw], t);
      if (!s) return;
      satLines.push(gw + " " + (s.state === "up" ? "açık" : "kesik"));
      if (typeof s.endpoint === "string") endpoint = s.endpoint;
      if (pos[gw]) {
        svg.appendChild(el("line", { x1: index.px(pos[gw].x), y1: index.py(pos[gw].y), x2: ex, y2: ey,
          "class": s.state === "up" ? "satcom up" : "satcom down" }));
      }
    });
    if (satLines.length) {
      svg.appendChild(el("rect", { x: ex - 34, y: ey - 11, width: 68, height: 20, rx: 3, "class": "endpoint" }));
      svg.appendChild(el("text", { x: ex, y: ey + 3, "text-anchor": "middle", "class": "endpoint-label" },
        endpoint || "SATCOM"));
    }
    Object.keys(pos).sort().forEach(function (pid) {
      var node = pos[pid], x = index.px(node.x), y = index.py(node.y);
      var selected = state.observer === pid;
      var shape = node.kind === "USV"
        ? el("rect", { x: x - 6, y: y - 6, width: 12, height: 12 })
        : el("circle", { cx: x, cy: y, r: 6 });
      shape.setAttribute("fill", colorOf(node.group));
      shape.setAttribute("class", selected ? "node selected" : "node");
      var title = el("title", {}, pid + " · " + node.kind + " · grup " + node.group + " · örnek " + Panel.formatTime(node.t));
      shape.appendChild(title);
      svg.appendChild(shape);
      svg.appendChild(el("text", { x: x + 8, y: y + 3, "class": "label" }, pid));
    });
    box.appendChild(svg);

    index.groups.forEach(function (g) {
      var item = doc.createElement("span");
      var sw = doc.createElement("i");
      sw.className = "swatch";
      sw.style.background = colorOf(g);
      item.append(sw, doc.createTextNode("Grup " + g));
      legend.appendChild(item);
    });
    var info = doc.createElement("span");
    info.textContent = "● İHA ■ İDA · bağlantı açık " + up + " / kapalı " + down +
      " · SATCOM soyut uç nokta (" + (satLines.length ? satLines.join(", ") : "durum yok") + ")" +
      " · genişlik ~" + index.spanKm + " km · son örnek gösterilir, ara değer yok · grup renkleri geçici";
    legend.appendChild(info);
  }

  function init() {
    Panel.on(function (state, changed) {
      if (changed.result) index = build(Panel.events());
      if (changed.result || changed.cursor || changed.observer) render(state);
    });
    render(Panel.get());
  }

  doc.addEventListener("DOMContentLoaded", init);
})(window);
