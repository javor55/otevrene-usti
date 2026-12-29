// The portal's one map (self-hosted MapLibre + PMTiles): every map page (aktualne.js, uzavirky.js,
// ulice.js) creates its map and layers here and only says what it shows and how its list points
// at it. Tooltips are maptip.js.
//   create(el, opts)        the map in el (data-style, data-tiles): style, PMTiles, controls, Czech
//                           texts, cooperative gestures, start bounds; resolves on load
//   bounds(things), fit()   bounds of features / geometries / [lng, lat] points; fit never fits
//                           empty bounds
//   belowLabels(map, ids)   our lines under the base map's street and place names
//   street(map, opts)       one street: the base map's road of that name (OpenStreetMap), RÚIAN's
//                           line where OpenStreetMap doesn't know it
//   useky(map, opts)        stretches of streets, each with its own color, width and dash
//   marks(map, list, opts)  úřední deska notices: hatched square = traffic, white = the kind's icon
//   linker(apply, opts)     one hover / focus / pin controller: pointing shows a state, a click
//                           or a tap pins it, Escape and a click elsewhere unpin; apply(state)
//                           draws it (state = what is pointed at, else what is pinned, else null)
window.petkaMap = (function () {
  const INK = "#191c1f";
  // the town's start view and the extent of the base map: from the configuration, on <body>
  const box = (k, d) => { try { return JSON.parse(document.body.dataset[k]); } catch (e) { return d; } };
  const TOWN = box("mapStart", [[15.738, 49.996], [15.812, 50.043]]);
  const MAX = box("mapMax", [[15.64, 49.95], [15.90, 50.09]]);
  const LOCALE = {
    "CooperativeGesturesHandler.WindowsHelpText": "Mapu přiblížíte s klávesou Ctrl a kolečkem myši",
    "CooperativeGesturesHandler.MacHelpText": "Mapu přiblížíte s klávesou ⌘ a kolečkem myši",
    "CooperativeGesturesHandler.MobileHelpText": "Mapou posunete dvěma prsty",
    "NavigationControl.ZoomIn": "Přiblížit", "NavigationControl.ZoomOut": "Oddálit",
  };
  // a browser without WebGL (switched-off graphics acceleration, a remote desktop) can't draw the map: say so
  // instead of an empty box
  let gl = null;
  function webgl() {
    if (gl === null) {
      const c = document.createElement("canvas");
      gl = !!(c.getContext("webgl2") || c.getContext("webgl"));
      if (!gl) document.querySelectorAll(".map[data-style]").forEach((el) => {
        const p = document.createElement("p");
        p.className = "map-ne";
        p.textContent = "Mapu tenhle prohlížeč neumí vykreslit, chybí mu WebGL. Pomáhá zapnout v nastavení prohlížeče hardwarovou akceleraci. Údaje jsou i mimo mapu.";
        el.replaceChildren(p);
      });
    }
    return gl;
  }
  const ok = () => !!(window.maplibregl && window.pmtiles) && webgl();
  let protocol = null;
  const narrow = () => window.matchMedia("(max-width: 900px)").matches;
  const fold = (t) => (t || "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase().trim();

  // --- the map ----------------------------------------------------------------------------------
  // opts: bounds (start, default the town), fitBoundsOptions, maxBounds (null: none), minZoom,
  // maxZoom, cooperative (default true), controls ("top-right")
  function create(el, opts = {}) {
    if (!protocol) { protocol = new pmtiles.Protocol(); maplibregl.addProtocol("pmtiles", protocol.tile); }
    const abs = (u) => location.origin + u;
    return fetch(el.dataset.style).then((r) => r.json()).then((s) => {
      s.sprite = abs(s.sprite);
      s.glyphs = abs(s.glyphs);
      if (el.dataset.tiles) s.sources.protomaps.url = "pmtiles://" + abs(el.dataset.tiles);
      else {                  // no base map: the places alone, style.css says so (.map[data-tiles=""])
        delete s.sources.protomaps;
        s.layers = s.layers.filter((l) => l.source !== "protomaps");
      }
      const map = new maplibregl.Map({
        container: el, style: s, bounds: opts.bounds || TOWN, fitBoundsOptions: opts.fitBoundsOptions,
        maxBounds: opts.maxBounds === null ? undefined : opts.maxBounds || MAX,
        minZoom: opts.minZoom || 11, maxZoom: opts.maxZoom || 18.5, attributionControl: { compact: true },
        cooperativeGestures: opts.cooperative !== false, locale: LOCALE,
      });
      map.addControl(new maplibregl.NavigationControl({ showCompass: false }), opts.controls || "top-right");
      return new Promise((done) => map.on("load", () => done(map)));
    });
  }

  function bounds(things) {
    const b = new maplibregl.LngLatBounds();
    const walk = (c) => { if (typeof c[0] === "number") b.extend(c); else c.forEach(walk); };
    (things || []).forEach((t) => {
      if (!t) return;
      if (Array.isArray(t)) walk(t);
      else if (t.geometry) { if (t.geometry.coordinates) walk(t.geometry.coordinates); }
      else if (t.coordinates) walk(t.coordinates);
      else if (t.lng !== undefined) b.extend([t.lng, t.lat]);
    });
    return b.isEmpty() ? null : b;
  }
  function fit(map, things, opts = {}) {
    const b = things instanceof maplibregl.LngLatBounds ? things : bounds(things);
    if (b) map.fitBounds(b, { padding: 40, maxZoom: 17, duration: 0, ...opts });
    return !!b;
  }
  function belowLabels(map, ids, own = /^(ak|uz|ul|pm)-/) {
    const labels = map.getStyle().layers.find((l) => l.type === "symbol" && !own.test(l.id));
    if (labels) ids.forEach((id) => map.getLayer(id) && map.moveLayer(id, labels.id));
  }
  const round = { "line-cap": "round", "line-join": "round" };

  // --- one street ---------------------------------------------------------------------------
  // opts: id, geometry (RÚIAN), name, paint (of the line), casing (a white line under it, px
  // more), refit(bounds) when the base map's road is found (default: fit to it)
  // RÚIAN's line of a street can run along neighbouring roads (Benešovo náměstí goes round the
  // whole block), so the street is the base map's road of that name where it has one
  function street(map, opts) {
    const id = opts.id || "pm-street";
    map.addSource(id, { type: "geojson", data: { type: "Feature", geometry: opts.geometry || { type: "MultiLineString", coordinates: [] }, properties: {} } });
    if (opts.casing) map.addLayer({ id: id + "-case", type: "line", source: id, layout: round,
                                    paint: { "line-color": "#ffffff", "line-width": opts.casing } });
    map.addLayer({ id, type: "line", source: id, layout: round, paint: opts.paint });
    if (opts.name && map.getSource("protomaps")) map.once("idle", () => {
      const want = fold(opts.name);
      const roads = map.querySourceFeatures("protomaps", { sourceLayer: "roads" })
        .filter((f) => f.properties.name && fold(f.properties.name) === want && /LineString/.test(f.geometry.type));
      if (!roads.length) return;
      const lines = roads.flatMap((f) => (f.geometry.type === "LineString" ? [f.geometry.coordinates] : f.geometry.coordinates));
      const g = { type: "MultiLineString", coordinates: lines };
      map.getSource(id).setData({ type: "Feature", geometry: g, properties: {} });
      (opts.refit || ((b) => fit(map, b)))(bounds([g]));
    });
    return [id + "-case", id].filter((x) => map.getLayer(x));
  }

  // --- stretches of streets (closures) ------------------------------------------------------
  // opts: id, data (FeatureCollection of lines; properties color, width and dash say how each is
  // drawn), by (the property lit() matches, default "key"), hit (px of an invisible line to point
  // at, 0 none). Returns {lit(values), layers, hit}
  function useky(map, opts) {
    const id = opts.id || "pm-us", by = opts.by || "key";
    map.addSource(id, { type: "geojson", data: opts.data, promoteId: by });
    const ids = [];
    const add = (l) => { map.addLayer({ source: id, type: "line", ...l }); ids.push(l.id); };
    // the width grows with zoom; the one lit (feature-state on) is ink
    const w = (extra) => ["interpolate", ["linear"], ["zoom"],
      ...[[12, 0.75], [15, 1], [18, 1.8]].flatMap(([z, k]) => [z, ["*", ["+", ["get", "width"], extra], k]])];
    const color = ["case", ["boolean", ["feature-state", "on"], false], INK, ["get", "color"]];
    add({ id: id + "-case", layout: round, paint: { "line-color": "#ffffff", "line-width": w(3) } });
    add({ id: id + "-line", filter: ["==", ["get", "dash"], false], layout: round, paint: { "line-color": color, "line-width": w(0) } });
    add({ id: id + "-line-d", filter: ["==", ["get", "dash"], true], layout: { "line-join": "round" },
          paint: { "line-color": color, "line-width": w(0), "line-dasharray": [1.5, 1.2] } });
    belowLabels(map, ids);
    let hit = null;
    if (opts.hit) {
      hit = id + "-hit";
      map.addLayer({ id: hit, source: id, type: "line", layout: round, paint: { "line-color": INK, "line-opacity": 0, "line-width": opts.hit } });
    }
    let on = [];
    return {
      layers: ids, hit,
      lit(vs) {
        on.forEach((k) => map.setFeatureState({ source: id, id: k }, { on: false }));
        on = vs || [];
        on.forEach((k) => map.setFeatureState({ source: id, id: k }, { on: true }));
      },
    };
  }

  // --- markers ------------------------------------------------------------------------------
  // úřední deska notices: [{id, nid, kind, traffic, label, lng, lat, title, what, when}]; a marker
  // is a link to its notice. opts: icons (the sprite's URL), animate (drop in one by one),
  // key (the property the result is keyed by, default id). Returns {key: element}
  function marks(map, list, opts = {}) {
    const out = {}, NS = "http://www.w3.org/2000/svg";
    list.forEach((m, i) => {
      const e = document.createElement(m.href || m.nid ? "a" : "span");
      if (m.href) e.href = m.href;                  // a closure from NDIC: its place on the Uzavírky page
      else if (m.nid) e.href = "/radnice/uredni-deska/" + encodeURIComponent(m.nid);
      e.className = "ak-mk" + (m.traffic ? " ak-mk-t" : "") + (m.kind === "misto" ? " ak-mk-p" : "");
      e.tabIndex = 0;
      e.setAttribute("aria-label", m.label);
      if (opts.animate) e.style.animationDelay = (0.25 + 0.06 * i).toFixed(2) + "s";
      const box = document.createElement("i");
      if (!m.traffic && m.kind !== "misto") {
        const svg = document.createElementNS(NS, "svg"), use = document.createElementNS(NS, "use");
        svg.setAttribute("width", "19"); svg.setAttribute("height", "19"); svg.setAttribute("aria-hidden", "true");
        use.setAttribute("href", opts.icons + "#" + m.kind);
        svg.appendChild(use);
        box.appendChild(svg);
      }
      e.append(box, window.mapTip.make(m.title, m.what, m.when));
      out[m[opts.key || "id"]] = e;
      new maplibregl.Marker({ element: e }).setLngLat([m.lng, m.lat]).addTo(map);
    });
    return out;
  }
  // light elements of a state: .on, the tooltips of markers turned away from the map's edge
  function light(els, edge, box) {
    els.forEach((e) => {
      if (!e) return;
      e.classList.add("on");
      if (e.matches(".ak-mk")) window.mapTip.side(e, edge, box);
    });
  }

  // --- pointing ---------------------------------------------------------------------------------
  // apply(state) draws a state (null: nothing). opts: same(a, b) (one state, for "a second tap
  // opens"), delay (ms before a state pointed away from goes, so a card can be reached), stick (pointing
  // does nothing while something is pinned), within
  // (elements whose clicks don't unpin). Returns {hover, leave, pin, close, wire, pinned, sameAsPinned}
  function linker(apply, opts = {}) {
    let hovered = null, pinned = null, timer = null;
    const same = opts.same || ((a, b) => a === b);
    const draw = () => apply(hovered || pinned);
    const api = {
      get pinned() { return pinned; },
      hover(st) { if (opts.stick && pinned) return; clearTimeout(timer); hovered = st; draw(); },
      leave() {
        if (opts.stick && pinned) return;
        clearTimeout(timer);
        if (opts.delay) timer = setTimeout(() => { hovered = null; draw(); }, opts.delay);
        else { hovered = null; draw(); }
      },
      keep() { clearTimeout(timer); },
      pin(st, toggle) { clearTimeout(timer); hovered = null; pinned = toggle && pinned && same(st, pinned) ? null : st; draw(); },
      close() { clearTimeout(timer); hovered = pinned = null; draw(); },
      redraw: draw,
      sameAsPinned: (st) => !!(pinned && st && same(st, pinned)),
      // an element (a row, a marker) that points at make()'s state; a link with `opens` opens
      // at once on wide screens and with a second tap on phones, otherwise a click pins
      wire(e, make, w = {}) {
        e.addEventListener("mouseenter", () => api.hover(make()));
        e.addEventListener("mouseleave", api.leave);
        e.addEventListener(w.within ? "focusin" : "focus", () => api.hover(make()));
        e.addEventListener(w.within ? "focusout" : "blur", api.leave);
        if (w.pins) e.addEventListener("click", (ev) => {
          ev.stopPropagation();
          const st = make();
          if (e.href && (!narrow() || api.sameAsPinned(st))) return;
          ev.preventDefault();
          api.pin(st, true);
        });
      },
    };
    if (opts.escape !== false) document.addEventListener("keydown", (e) => { if (e.key === "Escape" && (pinned || hovered)) api.close(); });
    if (opts.within) document.addEventListener("click", (e) => {
      if (pinned && !opts.within().some((x) => x && x.contains(e.target))) api.close();
    });
    return api;
  }

  return { INK, ok, narrow, create, bounds, fit, belowLabels, street, useky, marks, light, linker };
})();
