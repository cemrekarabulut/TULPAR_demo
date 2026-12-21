/*
 * Panelin görüntü durumu (WP05, Berkan): yüklenen replay, zaman imleci, seçili gözlemci ve
 * manuel yer imleri. Yalnız görüntü durumudur; replay'deki olaylar ve sonuçlar değiştirilmez,
 * hesaplanmaz. Bütün kartlar aynı durumdan, yani aynı yüklenmiş replay'den beslenir.
 */
(function (global) {
  "use strict";

  var state = { result: null, cursor: 0, observer: "", bookmarks: [] };
  var listeners = [];

  function formatTime(ms) {
    var total = Math.floor(ms / 1000);
    var mm = String(Math.floor(total / 60)).padStart(2, "0");
    var ss = String(total % 60).padStart(2, "0");
    var rest = String(ms % 1000).padStart(3, "0");
    return mm + ":" + ss + "." + rest;
  }

  /** Durumu değiştirir ve dinleyicilere hangi alanların değiştiğini bildirir. */
  function set(patch) {
    var changed = {};
    Object.keys(patch).forEach(function (k) {
      if (state[k] !== patch[k]) { state[k] = patch[k]; changed[k] = true; }
    });
    if (Object.keys(changed).length) listeners.forEach(function (fn) { fn(state, changed); });
  }

  function events() {
    return state.result && state.result.ok ? state.result.events : [];
  }

  global.TulparPanel = Object.freeze({
    get: function () { return state; },
    set: set,
    on: function (fn) { listeners.push(fn); },
    events: events,
    formatTime: formatTime
  });
})(window);
