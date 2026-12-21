/*
 * Genel, salt okunur replay JSONL ayrıştırıcısı (WP05, Berkan).
 * viewer/replay_reader.py ile aynı zarf kurallarını uygular; olay türünü ve payload'ı yorumlamaz,
 * karar hesaplamaz. Alan listesi engine/contracts.py REPLAY_FIELDS ile aynı olmalıdır.
 * Klasik betik: file:// altında ES modülleri yüklenmediği için global nesne kullanılır.
 */
(function (global) {
  "use strict";

  var REPLAY_FIELDS = ["seq", "t", "type", "observer", "subject", "payload"];
  var WINDOW_MS = 5000;  // engine.types.WINDOW_MS ile aynı (tests/visual denetler)
  var MAX_REPORTED_ERRORS = 20;
  var CAP_NOTE = "ilk " + MAX_REPORTED_ERRORS + " sorundan sonra denetim durduruldu";
  var NOT_UTF8 = "dosya UTF-8 metin değil";
  var EMPTY = "dosya boş, hiç olay yok";
  var BLANK = /^[ \t]*$/;  // yalnız boşluk ve sekme; viewer/replay_reader.py _BLANK ile aynı
  var TEST_ONLY_MARKERS = ["TEST_ONLY", "INCOMPLETE"];

  function isInt(value) {
    return typeof value === "number" && Number.isSafeInteger(value);
  }

  function isObject(value) {
    return value !== null && typeof value === "object" && !Array.isArray(value);
  }

  function checkEvent(event, lineNo, previous) {
    var where = "satır " + lineNo;
    if (!isObject(event)) {
      return [where + ": JSON nesnesi bekleniyor"];
    }
    var problems = [];
    var missing = REPLAY_FIELDS.filter(function (k) { return !Object.prototype.hasOwnProperty.call(event, k); });
    var extra = Object.keys(event).filter(function (k) { return REPLAY_FIELDS.indexOf(k) < 0; }).sort();
    if (missing.length) problems.push(where + ": eksik alan " + missing.join(", "));
    if (extra.length) problems.push(where + ": tanımsız alan " + extra.join(", "));
    if (missing.length) return problems;

    var seq = event.seq, t = event.t;
    if (!isInt(seq) || seq < 0) {
      problems.push(where + ": seq negatif olmayan tamsayı olmalı");
    } else if (previous === null && seq !== 0) {
      problems.push(where + ": ilk seq 0 olmalı, " + seq + " bulundu");
    } else if (previous !== null && isInt(previous.seq) && seq !== previous.seq + 1) {
      problems.push(where + ": seq " + (previous.seq + 1) + " bekleniyordu, " + seq + " bulundu");
    }
    if (!isInt(t) || t < 0) {
      problems.push(where + ": t negatif olmayan tamsayı (ms) olmalı");
    } else if (previous !== null && isInt(previous.t) && t < previous.t) {
      problems.push(where + ": t geriye gidiyor (" + previous.t + " -> " + t + ")");
    }
    if (typeof event.type !== "string" || event.type === "") {
      problems.push(where + ": type boş olmayan metin olmalı");
    }
    ["observer", "subject"].forEach(function (key) {
      if (event[key] !== null && typeof event[key] !== "string") {
        problems.push(where + ": " + key + " metin veya null olmalı");
      }
    });
    if (!isObject(event.payload)) {
      problems.push(where + ": payload JSON nesnesi olmalı");
    }
    return problems;
  }

  /**
   * Metni ayrıştırır. Dönüş: {ok, sourceName, testOnly, events, problems}.
   * ok yanlışsa events boştur; yarım veri gösterilmez.
   */
  function parse(text, sourceName) {
    var name = String(sourceName || "");
    var result = {
      ok: false,
      sourceName: name,
      testOnly: TEST_ONLY_MARKERS.some(function (m) { return name.toUpperCase().indexOf(m) >= 0; }),
      events: [],
      runEnd: null,
      problems: []
    };
    if (text.charCodeAt(0) === 0xFEFF) text = text.slice(1);  // baştaki tek BOM (Python utf-8-sig)
    // Yalnız JSONL satır sonları; U+2028 gibi JSON metninde geçerli karakterlerde bölünmez.
    var lines = text.split(/\r\n|\n|\r/);
    while (lines.length && BLANK.test(lines[lines.length - 1])) lines.pop();
    if (!lines.length) {
      result.problems.push(EMPTY);
      return result;
    }

    var events = [];
    var previous = null;
    for (var i = 0; i < lines.length; i++) {
      var lineNo = i + 1;
      if (BLANK.test(lines[i])) {
        result.problems.push("satır " + lineNo + ": boş satır");
      } else {
        var event, parsed = true;
        try {
          event = JSON.parse(lines[i]);
        } catch (err) {
          parsed = false;
          result.problems.push("satır " + lineNo + ": geçersiz JSON (" + err.message + ")");
        }
        if (parsed) {
          Array.prototype.push.apply(result.problems, checkEvent(event, lineNo, previous));
          if (isObject(event) && REPLAY_FIELDS.every(function (k) { return Object.prototype.hasOwnProperty.call(event, k); })) {
            previous = event;
            events.push(event);
          }
        }
      }
      if (result.problems.length > MAX_REPORTED_ERRORS) {  // liste hiçbir zaman ilk 20 sorunu aşmaz
        result.problems.length = MAX_REPORTED_ERRORS;
        result.problems.push(CAP_NOTE);
        break;
      }
    }
    if (result.problems.length === 0) {
      result.ok = true;
      result.events = events.map(function (e) { return Object.freeze(e); });
      Object.freeze(result.events);
      // RunEnd yükü sözleşmede dondurulmuştur (run_id, scenario_id, status...); yalnız okunur.
      var last = events[events.length - 1];
      result.runEnd = last.type === "RunEnd" ? last.payload : null;
      var status = result.runEnd && typeof result.runEnd.status === "string" ? result.runEnd.status.toUpperCase() : "";
      if (status.indexOf("INCOMPLETE") >= 0 || status.indexOf("TEST ONLY") >= 0) result.testOnly = true;
    }
    return result;
  }

  /** Zaman indeksi: t <= tMs olan olay sayısı (olaylar t'ye göre sıralı; ikili arama). */
  function indexAt(events, tMs) {
    var lo = 0, hi = events.length;
    while (lo < hi) {
      var mid = (lo + hi) >> 1;
      if (events[mid].t <= tMs) lo = mid + 1; else hi = mid;
    }
    return lo;
  }

  /**
   * Dosya baytlarını katı UTF-8 ile çözüp ayrıştırır. Bozuk UTF-8 sessizce U+FFFD'ye çevrilmez,
   * Python okuyucusu gibi reddedilir. BOM burada değil parse() içinde, bir kez atılır.
   */
  function parseBytes(buffer, sourceName) {
    var text;
    try {
      text = new TextDecoder("utf-8", { fatal: true, ignoreBOM: true }).decode(buffer);
    } catch (err) {
      var result = parse("", sourceName);
      result.problems = [NOT_UTF8];
      return result;
    }
    return parse(text, sourceName);
  }

  global.TulparReplay = Object.freeze({
    REPLAY_FIELDS: Object.freeze(REPLAY_FIELDS.slice()),
    WINDOW_MS: WINDOW_MS,
    parse: parse,
    parseBytes: parseBytes,
    indexAt: indexAt
  });
})(window);
