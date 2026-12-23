// The front page's „Aktuálně“ (the map is petkamap.js): úřední deska notices naming a street and
// closures as markers. Rows of the two boxes point at them; pointing shows, a click or a tap pins
// (phones have no hover), a click elsewhere on the map unpins.
// Data: <script id=…> from ulice/web.py home().
(function () {
  const el = document.querySelector("[data-ak-map]");
  const P = window.petkaMap;
  if (!el || !P || !P.ok() || !window.mapTip) return;
  const data = JSON.parse(document.getElementById(el.dataset.inline).textContent);
  const stage = el.closest(".ak");
  const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  P.create(el, { controls: "bottom-right" }).then((map) => {
    const mark = P.marks(map, data.marks.map((m) => ({ ...m, title: m.street })), { icons: el.dataset.icons, animate: !reduce });

    // a state: the elements lit, the first one is what was pointed at
    const one = (id, row) => [row, mark[id]].filter(Boolean);
    const link = P.linker((els) => {
      stage.querySelectorAll(".on").forEach((e) => e.classList.remove("on", "ak-l"));
      if (!els) return;
      const rbox = stage.querySelector(".ak-box-r");
      P.light(els, el.getBoundingClientRect().right, rbox && !P.narrow() ? rbox.getBoundingClientRect() : null);
    }, { same: (a, b) => a.length && a[0] === b[0], escape: false });

    map.on("click", (e) => {
      if (!(e.originalEvent.target.closest && e.originalEvent.target.closest(".ak-mk"))) link.close();
    });
    Object.entries(mark).forEach(([id, e]) => link.wire(e, () => one(id), { pins: true }));
    stage.querySelectorAll("[data-mark]").forEach((r) => link.wire(r, () => one(r.dataset.mark, r), { pins: true }));

    // everything in view, clear of the boxes on wide screens
    const side = (cls) => { const x = stage.querySelector(cls); return x ? x.offsetWidth + 40 : 40; };
    const pad = P.narrow() ? 28 : { top: 40, bottom: 40, left: side(".ak-box-l"), right: side(".ak-box-r") };
    P.fit(map, data.marks, { padding: pad, maxZoom: 15.5 });
  });
})();
