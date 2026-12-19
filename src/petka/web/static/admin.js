// Administration: the configuration editor (petka.web.admin). Checks the text on the server
// as you type, saves it, loads an older version, tries a source of the text in the editor.
(function () {
  const ta = document.getElementById("cfg");
  if (!ta) return;
  const $ = (id) => document.getElementById(id);
  const original = ta.value;
  let timer = null, seq = 0;

  const post = (url, body) => fetch(url, {
    method: "POST", headers: { "Content-Type": "application/json" }, credentials: "same-origin",
    body: JSON.stringify(body),
  }).then((r) => r.json().then((j) => ({ ok: r.ok, status: r.status, j })));

  function showErrors(list) {
    const ul = $("chyby");
    ul.replaceChildren(...list.map((e) => {
      const li = document.createElement("li"), b = document.createElement("b");
      b.textContent = e.kde; li.append(b, ": " + e.chyba); return li;
    }));
    ta.classList.toggle("invalid", list.length > 0);
    ta.setAttribute("aria-invalid", list.length > 0 ? "true" : "false");
    $("ulozit").disabled = list.length > 0;
  }
  const status = (t) => { $("stav").textContent = t; };

  function check() {
    const mine = ++seq;
    post("/admin/api/kontrola", { text: ta.value }).then(({ j }) => {
      if (mine !== seq) return;            // an older answer
      showErrors(j.chyby || []);
      status(j.chyby && j.chyby.length ? "Konfigurace má chyby." : (ta.value === original ? "" : "V pořádku, neuloženo."));
    }).catch(() => status("Kontrola se nepovedla (server neodpovídá)."));
  }
  ta.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(check, 400); });

  // Tab inserts two spaces (YAML), Shift+Tab leaves the field as usual
  ta.addEventListener("keydown", (e) => {
    if (e.key === "Tab" && !e.shiftKey) {
      e.preventDefault();
      const s = ta.selectionStart;
      ta.setRangeText("  ", s, ta.selectionEnd, "end");
      ta.dispatchEvent(new Event("input"));
    }
    if ((e.ctrlKey || e.metaKey) && e.key === "s") { e.preventDefault(); $("ulozit").click(); }
  });

  $("ulozit").addEventListener("click", () => {
    status("Ukládám…");
    post("/admin/api/ulozit", { text: ta.value }).then(({ j }) => {
      showErrors(j.chyby || []);
      status(j.ulozeno ? j.poznamka : "Neuloženo: konfigurace má chyby.");
    }).catch(() => status("Uložení se nepovedlo."));
  });
  $("zahodit").addEventListener("click", () => { ta.value = original; check(); });

  document.querySelectorAll("[data-verze]").forEach((b) => b.addEventListener("click", () => {
    fetch("/admin/api/verze/" + encodeURIComponent(b.dataset.verze), { credentials: "same-origin" })
      .then((r) => r.json()).then((j) => { ta.value = j.text; check(); status("Načtena verze " + j.name + ", neuloženo."); });
  }));

  function tryIt(id) {
    if (!id) return;
    const box = $("nahled");
    box.hidden = false; $("nahled-id").textContent = id; $("nahled-info").textContent = "Stahuji…"; $("nahled-json").textContent = "";
    post("/admin/api/vyzkouset", { text: ta.value, zdroj: id }).then(({ j }) => {
      $("nahled-info").textContent = j.chyba ? "Chyba: " + j.chyba
        : `Zdroj vrátil ${j.pocet} záznamů, ukázka prvních ${j.zaznamy.length}. Nic se neuložilo.`;
      $("nahled-json").textContent = j.zaznamy ? JSON.stringify(j.zaznamy, null, 2) : "";
      box.scrollIntoView({ behavior: "smooth", block: "start" });
    }).catch(() => { $("nahled-info").textContent = "Vyzkoušení se nepovedlo."; });
  }
  document.querySelectorAll("[data-zkusit]").forEach((b) => b.addEventListener("click", () => tryIt(b.dataset.zkusit)));
  $("zkusit").addEventListener("click", () => tryIt($("zkusit-id").value.trim()));
})();
