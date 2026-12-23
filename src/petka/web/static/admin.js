// Administration: the configuration editor (petka.web.admin). Checks the text on the server
// as you type, saves it, loads an older version, tries a source of the text in the editor,
// restarts the web with the saved file.
(function () {
  const ta = document.getElementById("cfg");
  if (!ta) return;
  const $ = (id) => document.getElementById(id);
  let original = ta.value, otisk = ta.dataset.otisk;      // the saved text and its fingerprint
  let timer = null, seq = 0, konflikt = null;

  const status = (...parts) => $("stav").replaceChildren(...parts);
  const send = (url, opts) => fetch(url, { credentials: "same-origin", ...opts }).then((r) =>
    r.json().catch(() => ({})).then((j) => ({ ok: r.ok, status: r.status, j })));
  const post = (url, body) => send(url, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}),
  });

  // What an answer that is not about the text itself means; null = it is about the text.
  function problem({ status: s, j }) {
    if (s === 401) {
      const a = document.createElement("a");
      a.href = "/admin/prihlaseni"; a.target = "_blank"; a.textContent = "Přihlaste se v nové záložce";
      return ["Přihlášení vypršelo. ", a, " a akci zopakujte, text zůstane tady."];
    }
    if (s === 403 || s === 404) return [j.detail && s === 403 ? j.detail : "Administrace je vypnutá nebo k ní nemáte přístup."];
    if (s >= 500 && !(j.chyby || []).length) return ["Chyba serveru (" + s + "). " + (j.detail || "Zkuste to za chvíli.")];
    return null;
  }
  const mrtvy = () => status("Server neodpovídá, nic se neuložilo. Zkuste to za chvíli.");

  const rows = (list) => list.map((e) => {
    const li = document.createElement("li"), b = document.createElement("b");
    if (e.radek) {
      const go = document.createElement("button");
      go.type = "button"; go.className = "adm-link"; go.dataset.radek = e.radek; go.textContent = "řádek " + e.radek;
      li.append(go, " ");
    }
    b.textContent = e.kde; li.append(b, ": " + e.chyba); return li;
  });

  // --- line numbers beside the text, the ones with an error marked
  const gutter = $("radky");
  let wrong = new Set(), lines = 0;
  function numbers(force) {
    const n = ta.value.split("\n").length;
    if (n === lines && !force) return;
    lines = n;
    gutter.replaceChildren(...Array.from({ length: n }, (_, i) => {
      const s = document.createElement("span");
      s.textContent = i + 1; if (wrong.has(i + 1)) s.className = "bad";
      return s;
    }));
    gutter.scrollTop = ta.scrollTop;
  }
  ta.addEventListener("input", () => numbers());
  ta.addEventListener("scroll", () => { gutter.scrollTop = ta.scrollTop; });
  function goTo(line) {
    const parts = ta.value.split("\n"), from = parts.slice(0, line - 1).join("\n").length + (line > 1 ? 1 : 0);
    ta.focus({ preventScroll: true });
    ta.setSelectionRange(from, from + (parts[line - 1] || "").length);
    ta.scrollTop = Math.max(0, (line - 6) * parseFloat(getComputedStyle(ta).lineHeight)); ta.scrollLeft = 0;
    ta.scrollIntoView({ block: "nearest" });
  }
  $("chyby").addEventListener("click", (e) => { const b = e.target.closest("[data-radek]"); if (b) goTo(+b.dataset.radek); });
  function showErrors(list) {
    $("chyby").replaceChildren(...rows(list));
    wrong = new Set(list.map((e) => e.radek)); numbers(true);
    ta.classList.toggle("invalid", list.length > 0);
    ta.setAttribute("aria-invalid", list.length > 0 ? "true" : "false");
    $("ulozit").disabled = list.length > 0;
  }

  function check(note) {
    const mine = ++seq;
    return post("/admin/api/kontrola", { text: ta.value }).then((r) => {
      if (mine !== seq) return;            // an older answer
      const p = problem(r);
      if (p) { $("ulozit").disabled = false; return status(...p); }   // unknown, not wrong: saving checks it again
      showErrors(r.j.chyby || []);
      $("varovani").replaceChildren(...rows(r.j.varovani || []));
      fill(r.j.hodnoty || {});
      status(r.j.chyby.length ? "Konfigurace má chyby." : ta.value === original ? (note || "") : (note || "V pořádku, neuloženo."));
    }).catch(() => status("Kontrola se nepovedla, server neodpovídá."));
  }
  function setText(text, note) { ta.value = text; numbers(); return check(note); }
  ta.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(check, 400); });
  window.addEventListener("beforeunload", (e) => { if (ta.value !== original || dirty().length) e.preventDefault(); });

  // Tab inserts two spaces (YAML), Shift+Tab leaves the field as usual
  ta.addEventListener("keydown", (e) => {
    if (e.key === "Tab" && !e.shiftKey) {
      e.preventDefault();
      ta.setRangeText("  ", ta.selectionStart, ta.selectionEnd, "end");
      ta.dispatchEvent(new Event("input"));
    }
    if ((e.ctrlKey || e.metaKey) && e.key === "s") { e.preventDefault(); $("ulozit").click(); }
  });

  // --- „Základní nastavení“: a form over the same text. It follows the editor; what is changed in it
  // goes into the editor's text and is saved like any other change
  const form = $("formular");
  const inputs = form ? [...form.querySelectorAll("[name]")] : [];
  const val = (i) => (i.type === "checkbox" ? i.checked : i.value.trim());
  const shown = new Map(inputs.map((i) => [i.name, val(i)]));       // the values of the text in the editor
  const dirty = () => inputs.filter((i) => val(i) !== shown.get(i.name));
  function put(i, v) {
    if (i.type === "checkbox") i.checked = !!v; else i.value = v;
    const c = form.querySelector(`[data-barva="${i.id}"]`);
    if (c && /^#[0-9a-f]{6}$/i.test(v)) c.value = v;
  }
  function fill(values) {
    inputs.forEach((i) => {
      if (!(i.name in values)) return;
      const v = i.type === "checkbox" ? values[i.name] === true : String(values[i.name]).trim(), own = val(i) !== shown.get(i.name);
      shown.set(i.name, v);
      if (!own) put(i, v);                 // what the person is changing stays
    });
  }
  function fieldErrors(list) {
    const rest = [];
    form.querySelectorAll("[data-chyba]").forEach((p) => { p.hidden = true; p.textContent = ""; });
    inputs.forEach((i) => i.removeAttribute("aria-invalid"));
    list.forEach((e) => {
      const i = inputs.find((x) => x.name === e.kde);
      if (!i) return rest.push(e);
      const p = $(i.id + "-e"); p.textContent = e.chyba; p.hidden = false; i.setAttribute("aria-invalid", "true");
    });
    const first = inputs.find((i) => i.hasAttribute("aria-invalid"));
    if (first) first.focus();
    return rest;
  }
  if (form) {
    form.addEventListener("input", (e) => {
      if (e.target.dataset.barva) $(e.target.dataset.barva).value = e.target.value;
      else if (form.querySelector(`[data-barva="${e.target.id}"]`)) put(e.target, e.target.value);
      $("f-stav").textContent = dirty().length ? "Neuloženo." : "";
    });
    form.addEventListener("submit", (e) => {
      e.preventDefault();
      const say = (...p) => $("f-stav").replaceChildren(...p), changed = dirty();
      if (!changed.length) { fieldErrors([]); return say("Nic jste nezměnili."); }
      say("Ukládám…");
      post("/admin/api/formular", { text: ta.value, zmeny: Object.fromEntries(changed.map((i) => [i.name, val(i)])) }).then((r) => {
        const p = problem(r);
        if (p) return say("Neuloženo. ", ...p);
        const rest = fieldErrors(r.j.chyby || []);
        if ((r.j.chyby || []).length) return say("Neuloženo. " + (rest.length ? rest.map((x) => (x.kde ? x.kde + ": " : "") + x.chyba).join("; ") : "Opravte označené pole."));
        changed.forEach((i) => shown.set(i.name, val(i)));
        ta.value = r.j.text; numbers();
        return save().then((ok) => {
          say(ok ? "Uloženo." : "Neuloženo, důvod je u editoru níže.");
          if (ok && !box.hidden) box.scrollIntoView({ block: "nearest", behavior: "smooth" });
        });
      }).catch(() => say("Server neodpovídá, nic se neuložilo."));
    });
  }

  // --- saving
  function save() {
    const text = ta.value;
    clearTimeout(timer); seq++;            // an answer of a running check would overwrite the status
    status("Ukládám…");
    return post("/admin/api/ulozit", { text, otisk }).then((r) => {
      const p = problem(r);
      if (p) return status("Neuloženo. ", ...p);
      if (r.j.konflikt) {
        konflikt = r.j;
        $("rozdil").textContent = r.j.rozdil || "(texty se liší jen konci řádků)";
        $("konflikt").hidden = false; $("konflikt").scrollIntoView({ block: "nearest" });
        return status("Neuloženo.");
      }
      showErrors(r.j.chyby || []);
      if (r.status >= 500) { $("ulozit").disabled = false; return status("Neuloženo, soubor nejde zapsat."); }
      if (!r.j.ulozeno) return status("Neuloženo: konfigurace má chyby.");
      original = text; otisk = r.j.otisk; konflikt = null; $("konflikt").hidden = true;
      if (r.j.verze) $("verze").prepend(versionRow(r.j.verze));
      status("Uloženo.");
      showApply();
      return true;
    }).catch(mrtvy);
  }
  $("ulozit").addEventListener("click", save);
  $("zahodit").addEventListener("click", () => { $("konflikt").hidden = true; setText(original); });
  $("prepsat").addEventListener("click", () => { otisk = konflikt.otisk; save(); });      // only the version shown
  $("nacist").addEventListener("click", () => {
    original = konflikt.text; otisk = konflikt.otisk; $("konflikt").hidden = true;
    setText(original, "Načtena verze ze souboru."); showApply();
  });

  function versionRow(v) {
    const li = document.createElement("li"), b = document.createElement("button");
    b.type = "button"; b.className = "adm-link"; b.dataset.verze = v.name; b.textContent = v.when;
    li.append(b); return li;
  }
  $("verze").addEventListener("click", (e) => {
    const b = e.target.closest("[data-verze]");
    if (!b || (ta.value !== original && !confirm("V editoru jsou neuložené změny. Nahradit je starší verzí?"))) return;
    send("/admin/api/verze/" + encodeURIComponent(b.dataset.verze)).then((r) => {
      const p = problem(r);
      return p ? status(...p) : setText(r.j.text, "Načtena verze " + b.textContent + ", neuloženo.");
    }).catch(mrtvy);
  });

  // --- the web runs the configuration it started with
  const box = $("pouzit-box"), btn = $("pouzit");
  function showApply() { box.hidden = otisk === box.dataset.bezi; }
  if (btn) btn.addEventListener("click", () => {
    const say = (t) => { $("pouzit-text").textContent = t; };
    btn.disabled = true; say("Zkouším, jestli web s uloženou konfigurací naběhne…");
    post("/admin/api/pouzit").then((r) => {
      if (!r.ok) {
        btn.disabled = false;
        const p = r.status === 401 ? problem(r) : [r.j.detail || "Nepovedlo se (" + r.status + ")."];
        return $("pouzit-text").replaceChildren(...p);
      }
      say("Web se spouští znovu…");
      const until = Date.now() + 90000;
      const wait = () => send("/admin/api/stav").then((s) => {
        if (!s.ok || s.j.bezi !== r.j.otisk) throw 0;
        box.dataset.bezi = s.j.bezi; btn.disabled = false;
        say("Web běží se starší verzí konfigurace, než je uložená.");
        showApply(); status("Web běží s uloženou konfigurací.");
      }).catch(() => {
        if (Date.now() < until) return setTimeout(wait, 1000);
        btn.disabled = false; say("Web se do 90 sekund neozval s novou konfigurací. Podívejte se do logu webu na serveru.");
      });
      setTimeout(wait, 1000);
    }).catch(() => { btn.disabled = false; say("Server neodpovídá."); });
  });

  // --- trying a source
  function tryIt(id) {
    if (!id) return;
    const info = (...p) => $("nahled-info").replaceChildren(...p);
    $("nahled").hidden = false; $("nahled-id").textContent = id; info("Stahuji…"); $("nahled-json").textContent = "";
    post("/admin/api/vyzkouset", { text: ta.value, zdroj: id }).then((r) => {
      const p = r.j.chyba ? null : problem(r);
      if (p) return info(...p);
      info(r.j.chyba ? "Chyba: " + r.j.chyba
        : `Zdroj vrátil ${r.j.pocet} záznamů, ukázka prvních ${r.j.zaznamy.length}. Nic se neuložilo.`);
      $("nahled-json").textContent = r.j.zaznamy ? JSON.stringify(r.j.zaznamy, null, 2) : "";
      $("nahled").scrollIntoView({ behavior: "smooth", block: "start" });
    }).catch(() => info("Vyzkoušení se nepovedlo, server neodpovídá."));
  }
  numbers();
  check();                                 // the warnings of the file as it is
  document.querySelectorAll("[data-zkusit]").forEach((b) => b.addEventListener("click", () => tryIt(b.dataset.zkusit)));
  $("zkusit").addEventListener("click", () => tryIt($("zkusit-id").value.trim()));
})();
