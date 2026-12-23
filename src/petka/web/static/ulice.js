// A street's „Aktuálně“ (the map is petkamap.js) and the short placeholder of the street search
// on phones.
//   street    the base map's road of that name, RÚIAN's line where it has none
//   marks     úřední deska notices naming the street, closures and records with a place
// The list's rows and the map point at each other: a row lights its marker up, a marker its row.
// Data: <script id=ul-map-json> from ulice/web.py street().
(function () {

  // a narrow field takes the short placeholder ("Třeba Wolkerova"), measured, not by the window
  const fit = () => document.querySelectorAll("input[data-short]").forEach((i) => {
    i.dataset.long ||= i.placeholder;
    if (i.offsetWidth) i.placeholder = i.offsetWidth < 380 ? i.dataset.short : i.dataset.long;
  });
  fit();
  window.addEventListener("resize", fit);

  const el = document.querySelector("[data-ul-map]");
  const P = window.petkaMap;
  if (!el || !P || !P.ok() || !window.mapTip) return;
  const data = JSON.parse(document.getElementById(el.dataset.inline).textContent);
  const stage = el.closest(".ul-akt");
  const wrap = el.parentElement;
  const list = document.querySelector("[data-ul-rows]");
  const rowEl = (k) => (list ? list.querySelector(`li[data-row="${k}"]`) : null);

  // in view from the start: the street (RÚIAN's line, the base map's road once it is loaded) and
  // everything the list shows on the map, so no row points off the map
  P.create(el, { bounds: P.bounds([data.street, ...data.marks]) || undefined, fitBoundsOptions: { padding: 40, maxZoom: 17 } }).then((map) => {
    const sl = P.street(map, { id: "ul-street", geometry: data.street, name: el.dataset.name,
                               paint: { "line-color": P.INK, "line-opacity": 0.14, "line-width": ["interpolate", ["linear"], ["zoom"], 13, 8, 18, 22] },
                               refit: (b) => P.fit(map, [...(b ? [b.toArray()] : []), ...data.marks]) });
    P.belowLabels(map, sl);
    const mark = P.marks(map, data.marks.map((m) => ({ ...m, title: m.what, what: m.source || "Úřední deska" })), { icons: el.dataset.icons, key: "row" });

    // a row lit from the map comes into view in its list, which scrolls on its own beside the map
    // (the page stays put); on a phone the list is not a box of its own
    const reveal = (r) => {
      if (!r || !list || list.scrollHeight <= list.clientHeight) return;
      const lt = list.getBoundingClientRect(), rt = r.getBoundingClientRect();
      if (rt.top < lt.top) list.scrollTop -= lt.top - rt.top;
      else if (rt.bottom > lt.bottom) list.scrollTop += rt.bottom - lt.bottom;
    };
    // a state: the key of a row
    const link = P.linker((k) => {
      stage.querySelectorAll(".on").forEach((e) => e.classList.remove("on", "ak-l"));
      if (!k) return;
      const r = rowEl(k);
      if (r) { r.classList.add("on"); reveal(r); }
      P.light([mark[k]], el.getBoundingClientRect().right);
    }, { within: () => [wrap, list] });
    map.on("click", (e) => {
      if (!(e.originalEvent.target.closest && e.originalEvent.target.closest(".ak-mk"))) link.close();
    });

    // pointing at a row shows its place only where the map is beside the list; in a narrow window
    // the map is above it, out of sight, so there a row shows its place on a click (below)
    const beside = window.matchMedia("(min-width: 901px) and (hover: hover)");
    const focus = (k) => {
      P.fit(map, data.marks.filter((m) => m.row === k), { duration: 500, maxZoom: 17, padding: 70 });
      if (P.narrow()) el.scrollIntoView({ behavior: "smooth", block: "center" });
      map.once("moveend", () => link.pin(k));
    };
    if (list) list.querySelectorAll("li[data-row]").forEach((li) => {
      const a = li.firstElementChild, k = li.dataset.row;
      a.addEventListener("mouseenter", () => { if (beside.matches) link.hover(k); });
      a.addEventListener("mouseleave", () => { if (beside.matches) link.leave(); });
      a.addEventListener("focus", () => { if (beside.matches) link.hover(k); });
      a.addEventListener("blur", () => { if (beside.matches) link.leave(); });
      // a row with a place: a click shows it on the map; a row without one (a resolution) stays a link
      if (li.matches(".ul-mapped") && a.matches("a")) a.addEventListener("click", (e) => {
        if (e.metaKey || e.ctrlKey || e.shiftKey || e.button === 1) return;      // a new tab when asked for
        e.preventDefault();
        focus(k);
      });
    });
    if (list) list.querySelectorAll("[data-ul-pin]").forEach((b) => b.addEventListener("click", (e) => {
      e.preventDefault();
      focus(b.dataset.ulPin);
    }));
    Object.entries(mark).forEach(([k, e]) => link.wire(e, () => k));
  });
})();
