/* places.ie Master Map of Ireland
 * All data values are inserted with textContent / DOM nodes - never as raw HTML. */
(function () {
  'use strict';

  var REDUCED = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  var LIVE_REFRESH_MS = 5 * 60 * 1000;

  // Calm layer colours; all give >= 4.5:1 contrast with white number text.
  var COLOURS = {
    1: '#2F6B4F', 2: '#7A5C2E', 3: '#3E5C76', 4: '#8C4A5A', 5: '#5E5E5E', 6: '#8A6D3B', 7: '#4F6B2F',
    8: '#5B4B8A', 9: '#1F5F7A', 10: '#A34A28', 11: '#2E7D6B', 12: '#6B4C3B', 13: '#4A6FA5', 14: '#6E6E2A'
  };
  var UNITS = { 1: 'places', 2: 'places', 3: 'schools', 4: 'places', 6: 'outlines', 7: 'outlines', 8: 'areas', 9: 'stops',
    10: 'trains and stations', 11: 'stops', 12: 'car parks', 13: 'forecast points', 14: 'monitors' };

  var PROVINCE_BOUNDS = { // [south, west, north, east] approximate
    Munster: [51.38, -10.6, 53.15, -6.9], Leinster: [51.9, -8.2, 54.2, -5.9],
    Connacht: [52.8, -10.2, 54.5, -7.7], Ulster: [53.8, -8.8, 55.45, -5.4]
  };
  var ISLAND_BOUNDS = [[51.3, -10.7], [55.5, -5.3]];
  var COUNTY_PROVINCE = {};
  [['Leinster', 'carlow dublin kildare kilkenny laois longford louth meath offaly westmeath wexford wicklow fingal dun laoghaire'],
   ['Munster', 'clare cork kerry limerick tipperary waterford'],
   ['Connacht', 'galway leitrim mayo roscommon sligo'],
   ['Ulster', 'cavan donegal monaghan antrim armagh down fermanagh londonderry derry tyrone']].forEach(function (p) {
    p[1].split(' ').forEach(function (c) { COUNTY_PROVINCE[c] = p[0]; });
  });

  var $ = function (id) { return document.getElementById(id); };
  var state = { sources: [], layers: {}, province: null, category: {}, meta: null };
  var map, panel;

  /* ---------- small helpers ---------- */
  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }
  function fmtCount(n) { return Number(n || 0).toLocaleString('en-IE'); }
  var timeFmt = new Intl.DateTimeFormat('en-IE', { timeZone: 'Europe/Dublin', hour: '2-digit', minute: '2-digit', hour12: false });
  var dayFmt = new Intl.DateTimeFormat('en-IE', { timeZone: 'Europe/Dublin', day: 'numeric', month: 'short' });
  function fmtUpdated(iso) {
    if (!iso) return '';
    var d = new Date(iso);
    if (isNaN(d)) return '';
    var today = dayFmt.format(new Date()) === dayFmt.format(d);
    return 'Updated ' + timeFmt.format(d) + (today ? '' : ', ' + dayFmt.format(d));
  }
  function announce(msg) {
    var l = $('live');
    l.textContent = '';
    setTimeout(function () { l.textContent = msg; }, 30);
  }
  function safeUrl(u) {
    if (!u) return null;
    var s = String(u).trim();
    if (!/^[a-z][a-z0-9+.-]*:/i.test(s)) s = 'https://' + s;
    try {
      var p = new URL(s);
      return (p.protocol === 'http:' || p.protocol === 'https:') ? p.href : null;
    } catch (e) { return null; }
  }
  function getJSON(url, bust) {
    var u = url + (bust ? (url.indexOf('?') < 0 ? '?' : '&') + 't=' + Date.now() : '');
    return fetch(u, bust ? { cache: 'no-store' } : {}).then(function (r) {
      if (!r.ok) throw new Error(url + ' ' + r.status);
      return r.json();
    });
  }
  function srcByNum(n) { return state.sources.filter(function (s) { return s.number === n; })[0]; }
  function isDirectory(s) { return s.group === 'Directory' && s.kind === 'points'; }
  function usable(s) { return s.files && s.files.length && (s.status === 'ok' || s.status === 'sample' || s.status === 'failed'); }

  /* ---------- map ---------- */
  function initMap() {
    map = L.map('map', {
      zoomControl: true, preferCanvas: true, minZoom: 5, maxZoom: 19,
      zoomAnimation: !REDUCED, fadeAnimation: !REDUCED, markerZoomAnimation: !REDUCED
    });
    map.fitBounds(ISLAND_BOUNDS);
    L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 19, attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
    }).addTo(map);
    map.on('zoomend', syncZoomGated);
  }
  function flyTo(bounds) {
    if (REDUCED) map.fitBounds(bounds, { animate: false });
    else map.flyToBounds(bounds, { duration: 0.8 });
  }

  /* ---------- markers ---------- */
  function iconFor(n, kind) {
    return L.divIcon({
      className: 'mkwrap', iconSize: [28, 28], iconAnchor: [14, 14], popupAnchor: [0, -14],
      html: '<div class="mk' + (kind === 'station' ? ' sq' : '') + '" style="background:' + COLOURS[n] + '">' + n + '</div>'
    });
  }
  function clusterIcon(n) {
    return function (c) {
      return L.divIcon({ className: 'mkwrap', iconSize: [38, 38],
        html: '<div class="cl" style="background:' + COLOURS[n] + '">' + (c.getChildCount() > 999 ? Math.round(c.getChildCount() / 1000) + 'k' : c.getChildCount()) + '</div>' });
    };
  }

  function addRow(dl, label, value) {
    if (value == null || value === '') return;
    dl.appendChild(el('dt', null, label));
    var dd = el('dd');
    if (value instanceof Node) dd.appendChild(value); else dd.textContent = String(value);
    dl.appendChild(dd);
  }
  function linkNode(href, text) {
    var a = el('a', null, text);
    a.href = href; a.target = '_blank'; a.rel = 'noopener noreferrer';
    return a;
  }
  var CAT_LABEL = {};
  function catLabel(n, c) { return (CAT_LABEL[n] && CAT_LABEL[n][c]) || c || ''; }

  function popupFor(f, n) {
    var p = f.properties || {}, src = srcByNum(n);
    var c = f.geometry.coordinates, root = el('div', 'pp');
    root.appendChild(el('h3', null, p.name || 'Unnamed place'));
    if (p.category || p.kind) root.appendChild(el('p', 'cat', catLabel(n, p.category) || p.kind));
    if (p.sample) root.appendChild(el('p', 'sample', 'Sample data until the first automatic refresh.'));
    var live = el('div', 'live'), ldl = el('dl'), hasLive = false;
    function L2(label, v) { if (v != null && v !== '') { addRow(ldl, label, v); hasLive = true; } }
    if (n === 10) { L2('Status', p.status); L2('Message', p.message); L2('Direction', p.direction); if (p.kind === 'station') L2('Station code', p.code); }
    if (n === 11) { L2('Next inbound', p.inbound); L2('Next outbound', p.outbound); L2('Message', p.message); }
    if (n === 12) { L2('Free spaces', p.spaces != null ? (p.spaces + (p.capacity ? ' of ' + p.capacity : '')) : null); if (p.position) L2('Position', 'Approximate'); }
    if (n === 13) {
      L2('Temperature', p.temp_c != null ? p.temp_c + ' °C' : null);
      L2('Rain', p.rain_mm != null ? p.rain_mm + ' mm' : null);
      L2('Wind', p.wind_mps != null ? p.wind_mps + ' m/s' + (p.wind_desc ? ', ' + p.wind_desc : '') : null);
      L2('Sky', p.symbol);
    }
    if (n === 14) { L2('Noise level', p.laeq); L2('Time', p.time); }
    if (n === 9) { L2('Stop code', p.code); L2('Mode', p.mode); }
    if (hasLive) { live.appendChild(ldl); root.appendChild(live); }

    var dl = el('dl');
    addRow(dl, 'Address', p.address);
    addRow(dl, 'Eircode / postcode', p.eircode);
    var w = safeUrl(p.website); if (w) addRow(dl, 'Website', linkNode(w, p.website));
    if (p.phone) { var digits = String(p.phone).replace(/[^\d+]/g, ''); addRow(dl, 'Phone', digits ? linkNode('tel:' + digits, p.phone) : p.phone); }
    if (p.wheelchair) addRow(dl, 'Wheelchair access', p.wheelchair);
    root.appendChild(dl);

    var dir = linkNode('https://www.google.com/maps/dir/?api=1&destination=' + c[1] + ',' + c[0], 'Get directions');
    dir.className = 'dir'; root.appendChild(dir);
    var s = el('p', 'src'); s.textContent = 'Source ' + n + ' · ' + (src ? src.name : '');
    if (src && isDirectory(src)) { s.appendChild(document.createElement('br')); s.appendChild(document.createTextNode('No places.ie guide yet')); }
    root.appendChild(s);
    return root;
  }

  /* ---------- province filter ---------- */
  function provinceOf(p, lat, lng) {
    if (p.county) {
      var k = String(p.county).toLowerCase().replace(/^(co\.?|county)\s+/, '').replace(/[úá]/g, function (ch) { return ch === 'ú' ? 'u' : 'a'; });
      if (COUNTY_PROVINCE[k]) return COUNTY_PROVINCE[k];
      var ws = k.split(/[\s-]+/);
      for (var i = 0; i < ws.length; i++) if (COUNTY_PROVINCE[ws[i]]) return COUNTY_PROVINCE[ws[i]];
    }
    return null; // unknown, fall back to bounding box
  }
  function passesProvince(f) {
    if (!state.province) return true;
    var p = f.properties || {}, c = f.geometry.coordinates, pr = provinceOf(p);
    if (pr) return pr === state.province;
    var b = PROVINCE_BOUNDS[state.province];
    return c[1] >= b[0] && c[1] <= b[2] && c[0] >= b[1] && c[0] <= b[3];
  }
  function passesCategory(f, n) {
    var set = state.category[n];
    return !set || set[f.properties.category] !== false;
  }

  /* ---------- layer building ---------- */
  function buildPoints(n) {
    var L1 = state.layers[n], src = srcByNum(n);
    var shown = L1.features.filter(function (f) { return (!isDirectory(src) || passesProvince(f)) && passesCategory(f, n); });
    L1.markers = [];
    var icon = iconFor(n), stIcon = iconFor(n, 'station');
    var ms = shown.map(function (f) {
      var c = f.geometry.coordinates;
      var m = L.marker([c[1], c[0]], { icon: f.properties.kind === 'station' ? stIcon : icon, title: f.properties.name || '', alt: f.properties.name || 'Place', keyboard: true });
      m.bindPopup(function () { return popupFor(f, n); }, { maxWidth: 320 });
      m._pf = f;
      return m;
    });
    L1.markers = ms;
    if (!L1.group) {
      L1.group = src.cluster ? L.markerClusterGroup({ chunkedLoading: true, showCoverageOnHover: false, maxClusterRadius: 48, iconCreateFunction: clusterIcon(n), animate: !REDUCED }) : L.layerGroup();
    }
    L1.group.clearLayers();
    if (src.cluster) L1.group.addLayers(ms); else ms.forEach(function (m) { L1.group.addLayer(m); });
    L1.shown = shown.length;
  }

  function boundaryStyle(n, f) {
    var k = f.properties && f.properties.kind;
    if (n === 6 && k === 'province') return { color: '#17231E', weight: 2, opacity: .65, fill: false, interactive: false };
    if (n === 6) return { color: '#B8965A', weight: 1.3, opacity: .95, fill: true, fillOpacity: 0 };
    if (n === 7) return { color: '#17231E', weight: .8, opacity: .55, fill: true, fillOpacity: 0 };
    return { color: '#8A6D3B', weight: 1.2, opacity: .9, dashArray: '5 4', fill: true, fillOpacity: 0 };
  }
  function buildBoundary(n) {
    var L1 = state.layers[n];
    var geo = L.geoJSON({ type: 'FeatureCollection', features: L1.features }, {
      renderer: L.canvas({ padding: 0.3 }),
      style: function (f) { return boundaryStyle(n, f); },
      onEachFeature: function (f, layer) {
        if (n === 6 && f.properties.kind === 'province') return;
        var label = (f.properties.name || '') + (f.properties.province && n === 6 ? ' (' + f.properties.province + ')' : '');
        var tip = el('span', null, label);
        layer.bindTooltip(tip, { sticky: true });
        layer.on('mouseover', function () { layer.setStyle({ weight: 3 }); });
        layer.on('mouseout', function () { layer.setStyle(boundaryStyle(n, f)); });
      }
    });
    L1.group = geo;
  }

  function loadLayer(n, bust) {
    var src = srcByNum(n), L1 = state.layers[n];
    var bustNow = bust || src.live;
    return Promise.all(src.files.map(function (fi) {
      return getJSON('data/' + fi.file, bustNow);
    })).then(function (arr) {
      L1.features = [].concat.apply([], arr.map(function (g) { return g.features || []; }));
      if (src.kind === 'boundary') {
        if (L1.group && map.hasLayer(L1.group)) map.removeLayer(L1.group);
        buildBoundary(n);
      } else buildPoints(n);
      L1.loaded = true;
    });
  }

  function showLayer(n) {
    var src = srcByNum(n), L1 = state.layers[n];
    if (src.minZoom && map.getZoom() < src.minZoom) { setHint(n, 'Zoom in to see these outlines.'); return false; }
    setHint(n, '');
    if (!map.hasLayer(L1.group)) map.addLayer(L1.group);
    return true;
  }
  function syncZoomGated() {
    state.sources.forEach(function (s) {
      var L1 = state.layers[s.number];
      if (!s.minZoom || !L1 || !L1.on || !L1.loaded) return;
      if (map.getZoom() >= s.minZoom) { if (!map.hasLayer(L1.group)) map.addLayer(L1.group); setHint(s.number, ''); }
      else { if (map.hasLayer(L1.group)) map.removeLayer(L1.group); setHint(s.number, 'Zoom in to see these outlines.'); }
    });
  }
  function setHint(n, text) { var h = document.querySelector('[data-hint="' + n + '"]'); if (h) h.textContent = text; }

  function setLayer(n, on) {
    var src = srcByNum(n), L1 = state.layers[n], sw = document.querySelector('[data-switch="' + n + '"]');
    if (!L1) return Promise.resolve();
    if (on) {
      sw.setAttribute('aria-busy', 'true');
      L1.on = true; setSwitches(n);
      return (L1.loaded ? Promise.resolve() : loadLayer(n)).then(function () {
        if (!L1.on) return;
        var shown = showLayer(n);
        sw.removeAttribute('aria-busy');
        var cnt = src.kind === 'points' ? (L1.shown != null ? L1.shown : L1.features.length) : L1.features.length;
        announce('Layer ' + n + ' on, ' + fmtCount(cnt) + ' ' + (UNITS[n] || 'items') + (shown ? '' : '. Zoom in to see it'));
        if (src.live) startRefresh(n);
        updateMeta(n);
      }).catch(function () {
        L1.on = false; setSwitches(n); sw.removeAttribute('aria-busy');
        announce('Layer ' + n + ' could not be loaded');
        var m = document.querySelector('[data-meta="' + n + '"]'); if (m) m.textContent = 'Could not load this layer. Try again later.';
      });
    }
    L1.on = false; setSwitches(n);
    if (L1.group && map.hasLayer(L1.group)) map.removeLayer(L1.group);
    stopRefresh(n); setHint(n, '');
    announce('Layer ' + n + ' off');
    return Promise.resolve();
  }
  function setSwitches(n) {
    var L1 = state.layers[n];
    var sw = document.querySelector('[data-switch="' + n + '"]');
    if (sw) sw.setAttribute('aria-checked', L1.on ? 'true' : 'false');
  }

  /* ---------- live refresh ---------- */
  function startRefresh(n) {
    var L1 = state.layers[n];
    if (L1.timer) return;
    L1.timer = setInterval(function () {
      getJSON('data/sources.json', true).then(function (j) {
        var fresh = (j.sources || []).filter(function (s) { return s.number === n; })[0];
        if (fresh) { var i = state.sources.indexOf(srcByNum(n)); state.sources[i] = fresh; }
        return loadLayer(n, true);
      }).then(function () {
        if (L1.on) { showLayer(n); updateMeta(n); }
      }).catch(function () { /* keep showing the last data */ });
    }, LIVE_REFRESH_MS);
  }
  function stopRefresh(n) { var L1 = state.layers[n]; if (L1.timer) { clearInterval(L1.timer); L1.timer = null; } }

  /* ---------- panel rendering ---------- */
  function metaText(s) {
    if (s.status === 'sample') return fmtCount(s.count) + ' sample ' + (UNITS[s.number] || 'items') + ' · Sample data';
    var bits = [];
    if (s.count != null) bits.push(fmtCount(s.count) + ' ' + (UNITS[s.number] || 'items'));
    var u = fmtUpdated(s.updated); if (u) bits.push(u);
    return bits.join(' · ');
  }
  function updateMeta(n) {
    var m = document.querySelector('[data-meta="' + n + '"]'), s = srcByNum(n);
    if (m && s) m.textContent = metaText(s);
  }

  function makeSwitch(s) {
    var b = el('button', 'sw');
    b.type = 'button'; b.setAttribute('role', 'switch'); b.setAttribute('aria-checked', 'false');
    b.setAttribute('aria-label', 'Layer ' + s.number + ', ' + s.name);
    b.dataset['switch'] = s.number;
    b.addEventListener('click', function () { setLayer(s.number, !state.layers[s.number].on); });
    return b;
  }

  function renderLayerRow(s) {
    var li = el('li', 'layer');
    var num = el('span', 'num', String(s.number)); li.appendChild(num);
    var t = el('div', 'ltext');
    t.appendChild(el('span', 'name', s.name));
    t.appendChild(el('span', 'desc', s.description));
    var meta = el('span', 'meta', metaText(s)); meta.dataset.meta = s.number; t.appendChild(meta);
    var hint = el('span', 'hint'); hint.dataset.hint = s.number; t.appendChild(hint);
    var canSwitch = usable(s);
    if (s.note && (s.status === 'failed' || s.status === 'no-map-data' || (s.status === 'unverified' && !canSwitch))) {
      var note = el('span', 'note', s.note);
      if (s.status === 'no-map-data' && s.url) { note.appendChild(document.createTextNode(' ')); note.appendChild(linkNode(s.url, 'Open the source')); }
      t.appendChild(note);
    }
    li.appendChild(t);
    if (canSwitch) {
      li.appendChild(makeSwitch(s));
      if (s.number === 1 && s.categories && s.categories.length) li.appendChild(renderCategories(s));
    } else li.appendChild(el('span'));
    return li;
  }

  function renderCategories(s) {
    var d = el('details', 'cats');
    d.appendChild(el('summary', null, 'Categories (' + s.categories.length + ')'));
    var ul = el('ul'); CAT_LABEL[s.number] = {}; state.category[s.number] = {};
    s.categories.forEach(function (c) {
      CAT_LABEL[s.number][c.key] = c.label; state.category[s.number][c.key] = true;
      var li = el('li'); var lab = el('span', 'clabel', c.label); lab.appendChild(el('span', 'ccount', fmtCount(c.count)));
      var b = el('button', 'sw'); b.type = 'button'; b.setAttribute('role', 'switch'); b.setAttribute('aria-checked', 'true');
      b.setAttribute('aria-label', c.label + ', layer 1 category');
      b.addEventListener('click', function () {
        var on = b.getAttribute('aria-checked') !== 'true';
        b.setAttribute('aria-checked', on ? 'true' : 'false');
        state.category[s.number][c.key] = on;
        if (state.layers[s.number].loaded) { buildPoints(s.number); announce(c.label + (on ? ' shown' : ' hidden')); }
      });
      li.appendChild(lab); li.appendChild(b); ul.appendChild(li);
    });
    d.appendChild(ul);
    return d;
  }

  function renderPanel() {
    var host = $('groups'); host.textContent = '';
    ['Directory', 'Navigation'].forEach(function (g) {
      var sec = el('section', 'group'); var h = el('h2', null, g); sec.appendChild(h);
      var ul = el('ul', 'layers');
      state.sources.filter(function (s) { return s.group === g; }).sort(function (a, b) { return a.number - b.number; })
        .forEach(function (s) { ul.appendChild(renderLayerRow(s)); });
      sec.appendChild(ul); host.appendChild(sec);
    });
    state.sources.forEach(function (s) {
      var n = s.number;
      state.layers[n] = state.layers[n] || { on: false, loaded: false, features: [], group: null, timer: null };
    });
    // coloured ring on badges so the panel matches the map markers
    var rows = document.querySelectorAll('.layer .num');
    rows.forEach(function (b) { var n = Number(b.textContent); b.style.boxShadow = '0 0 0 3px ' + COLOURS[n] + ', 0 0 0 4px #FAF7F0'; });
    // attributions
    var at = $('attrib'); at.textContent = '';
    state.sources.forEach(function (s) {
      var li = el('li'); li.appendChild(document.createTextNode(s.number + '. ' + s.name + ' — ' + (s.licence || '') + ' '));
      var u = safeUrl(s.url); if (u) li.appendChild(linkNode(u, 'source'));
      at.appendChild(li);
    });
  }

  /* ---------- province chips, all off, search ---------- */
  function initChips() {
    document.querySelectorAll('.chip').forEach(function (b) {
      b.addEventListener('click', function () {
        var p = b.dataset.province, same = state.province === p;
        document.querySelectorAll('.chip').forEach(function (x) { x.setAttribute('aria-pressed', 'false'); });
        state.province = same ? null : p;
        if (!same) { b.setAttribute('aria-pressed', 'true'); var bb = PROVINCE_BOUNDS[p]; flyTo([[bb[0], bb[1]], [bb[2], bb[3]]]); }
        else flyTo(ISLAND_BOUNDS);
        state.sources.forEach(function (s) { var L1 = state.layers[s.number]; if (L1.loaded && s.kind === 'points' && isDirectory(s)) buildPoints(s.number); });
        announce(same ? 'Province filter cleared' : p + ' selected');
      });
    });
    $('alloff').addEventListener('click', function () {
      state.sources.forEach(function (s) { if (state.layers[s.number].on) setLayer(s.number, false); });
      $('search').value = ''; renderResults([]);
      announce('All layers off');
    });
  }

  var searchTimer;
  function renderResults(items) {
    var ul = $('results'); ul.textContent = '';
    if (items === null) { ul.hidden = true; $('search').setAttribute('aria-expanded', 'false'); return; }
    ul.hidden = items.length === 0 && !$('search').value ? true : false;
    if (!items.length && $('search').value.trim().length >= 2) {
      var li = el('li', 'none', 'No matches on the layers that are switched on.'); ul.appendChild(li); ul.hidden = false;
    }
    items.forEach(function (it) {
      var li = el('li'); li.setAttribute('role', 'option');
      var b = el('button'); b.type = 'button';
      b.appendChild(document.createTextNode(it.f.properties.name));
      b.appendChild(el('span', 'sub', 'Layer ' + it.n + (it.f.properties.address ? ' · ' + it.f.properties.address : '')));
      b.addEventListener('click', function () { gotoFeature(it); });
      li.appendChild(b); ul.appendChild(li);
    });
    $('search').setAttribute('aria-expanded', ul.hidden ? 'false' : 'true');
  }
  function doSearch() {
    var q = $('search').value.trim().toLowerCase();
    if (q.length < 2) { renderResults([]); $('results').hidden = true; return; }
    var hits = [];
    state.sources.forEach(function (s) {
      var L1 = state.layers[s.number];
      if (!L1 || !L1.on || !L1.loaded || s.kind !== 'points') return;
      L1.markers.forEach(function (m) {
        var nm = (m._pf.properties.name || '').toLowerCase(), i = nm.indexOf(q);
        if (i >= 0 && hits.length < 400) hits.push({ n: s.number, f: m._pf, m: m, rank: i === 0 ? 0 : 1 });
      });
    });
    hits.sort(function (a, b) { return a.rank - b.rank; });
    renderResults(hits.slice(0, 8));
    announce(hits.length ? Math.min(hits.length, 8) + ' results' : 'No results');
  }
  function gotoFeature(it) {
    var c = it.f.geometry.coordinates, ll = [c[1], c[0]], L1 = state.layers[it.n];
    renderResults(null);
    if (window.innerWidth < 700) setSheet(false);
    var open = function () { it.m.openPopup(); };
    if (L1.group.zoomToShowLayer && map.hasLayer(L1.group)) {
      if (REDUCED) map.setView(ll, 16, { animate: false }); else map.flyTo(ll, 16, { duration: 0.8 });
      map.once('moveend', function () { L1.group.zoomToShowLayer(it.m, open); });
    } else {
      if (REDUCED) map.setView(ll, 16, { animate: false }); else map.flyTo(ll, 16, { duration: 0.8 });
      map.once('moveend', open);
      if (REDUCED) open();
    }
  }

  /* ---------- mobile sheet ---------- */
  function setSheet(open) {
    panel.classList.toggle('open', open);
    $('sheet-handle').setAttribute('aria-expanded', open ? 'true' : 'false');
  }
  function initSheet() {
    $('sheet-handle').addEventListener('click', function () { setSheet(!panel.classList.contains('open')); });
    document.addEventListener('keydown', function (e) { if (e.key === 'Escape') { renderResults(null); if (window.innerWidth < 700) setSheet(false); } });
  }

  /* ---------- start ---------- */
  function start() {
    panel = $('panel');
    initMap(); initSheet(); initChips();
    $('search').addEventListener('input', function () { clearTimeout(searchTimer); searchTimer = setTimeout(doSearch, 180); });
    $('search').addEventListener('keydown', function (e) { if (e.key === 'Enter') { e.preventDefault(); doSearch(); } });
    getJSON('data/sources.json', true).then(function (j) {
      state.sources = j.sources || [];
      renderPanel();
    }).catch(function () {
      var e = $('load-error'); e.hidden = false;
      e.textContent = 'The list of sources could not be loaded. Please try again in a moment.';
    });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
})();
