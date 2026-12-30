// Můj přehled: the form of the page works without this script (it posts back to the page); here it
// is taken over in place. Picking a street adds its token, × drops it, a checkbox changes the
// kinds; each change rewrites the URL and takes the page's middle, its counts and links from the server.
// The choice is remembered in the browser (also seeded from the cleaning page's streets), except one that
// belongs to an e-mail (data-odber).
(function () {
  "use strict";
  const root = document.querySelector("[data-up]");
  if (!root) return;
  const form = root.querySelector("[data-up-form]");
  const toks = root.querySelector("[data-up-toks]");
  const add = root.querySelector("#up-add");
  const slugOf = new Map([...document.querySelectorAll("#up-streets option")].map((o) => [o.value, o.dataset.slug]));
  const KEY = "upozorneni";
  const store = {
    get() { try { return JSON.parse(localStorage.getItem(KEY) || "null"); } catch { return null; } },
    set(v) { try { localStorage.setItem(KEY, JSON.stringify(v)); } catch { /* private window */ } },
  };
  root.querySelectorAll("[data-up-apply]").forEach((b) => (b.hidden = true));

  const streets = () => [...toks.querySelectorAll("input[name=ulice]")].map((i) => i.value);
  const boxes = [...root.querySelectorAll("input[type=checkbox][name=co]")];      // beside the form, tied to it by form=
  const kinds = () => boxes.filter((i) => i.checked).map((i) => i.value);
  const query = () => {
    const p = new URLSearchParams();
    if (streets().length) p.set("ulice", streets().join(","));
    // the default (every kind but the opt-in ones) needs no co=
    const k = kinds(), def = boxes.filter((i) => !("optin" in i.dataset)).map((i) => i.value);
    if (k.length && (k.length !== def.length || k.some((x) => !def.includes(x)))) p.set("co", k.join(","));
    if (root.dataset.odber) p.set("odber", root.dataset.odber);
    return p.toString().replace(/%2C/g, ",");
  };

  function token(name, slug) {
    const li = document.createElement("li");
    li.className = "tok";
    const hid = Object.assign(document.createElement("input"), { type: "hidden", name: "ulice", value: slug });
    const x = document.createElement("button");
    x.type = "button";
    x.setAttribute("aria-label", "Odebrat " + name);
    x.innerHTML = '<svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true"><path d="M2 2l8 8M10 2l-8 8" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>';
    li.append(hid, Object.assign(document.createElement("a"), { href: "/verejny-prostor/ulice/" + slug, textContent: name }), x);
    return li;
  }

  // the middle of the page comes from the server as it is without the script
  const cil = root.querySelector("[data-up-obsah]");
  let seq = 0;
  async function refresh() {
    const q = query(), n = ++seq, any = streets().length > 0 || kinds().includes("mesto");
    history.replaceState(null, "", location.pathname + (q ? "?" + q : ""));
    if (!root.dataset.odber) store.set({ ulice: streets(), co: kinds() });
    // the e-mail's forms send the choice as it is now
    root.querySelectorAll("[data-up-posli]").forEach((f) => {
      f.querySelectorAll("input[name=ulice], input[name=co]").forEach((x) => x.remove());
      for (const [name, vv] of [["ulice", streets()], ["co", kinds()]]) for (const value of vv) f.append(Object.assign(document.createElement("input"), { type: "hidden", name, value }));
    });
    add.placeholder = streets().length ? "Přidat další ulici" : add.dataset.prazdne || add.placeholder;
    root.querySelector("[data-up-ways]").hidden = !any;
    root.querySelector("[data-up-none]").hidden = any;
    root.querySelector("[data-up-count-pozn]").hidden = !any;
    cil.setAttribute("aria-busy", "true");
    let nova;
    try {
      const r = await fetch("/muj-prehled" + (q ? "?" + q : ""));
      if (!r.ok) throw new Error(r.status);
      nova = new DOMParser().parseFromString(await r.text(), "text/html");
    } catch { if (n === seq) { cil.removeAttribute("aria-busy"); saved("Přehled se teď nepodařilo načíst. Zkuste to prosím znovu."); } return; }
    if (n !== seq) return;      // a newer change is on its way
    cil.replaceChildren(...nova.querySelector("[data-up-obsah]").childNodes);
    cil.removeAttribute("aria-busy");
    nova.querySelectorAll("[data-up-count]").forEach((c) => { const e = root.querySelector(`[data-up-count="${c.dataset.upCount}"]`); e.textContent = c.textContent; e.hidden = c.hidden; });
    root.querySelector("[data-up-rss]").dataset.copy = nova.querySelector("[data-up-rss]").dataset.copy;
    if (pushSub && any) {
      post("/muj-prehled/odber", { subscription: pushSub.toJSON(), ulice: streets(), co: kinds() })
        .then((r) => saved(r.ok ? "Uloženo. Upozornění vám teď budou chodit podle nového výběru."
                                : "Změnu se nepodařilo uložit. Zkuste to prosím znovu."))
        .catch(() => saved("Změnu se nepodařilo uložit. Zkuste to prosím znovu."));
    } else if (!root.dataset.odber) saved("Výběr si pamatuje tenhle prohlížeč.");
  }

  // a change of the choice says it took: the notifications' subscription saved, or the links new
  const savedEl = document.querySelector("[data-up-saved]");
  let savedTimer;
  function saved(text) {
    if (!savedEl) return;
    savedEl.textContent = text;
    savedEl.hidden = false;
    clearTimeout(savedTimer);
    savedTimer = setTimeout(() => (savedEl.hidden = true), 5000);
  }

  // --- notifications (Web Push): the row shows only where the browser can do it ----------------
  const pushRow = root.querySelector("[data-up-push]");
  let pushSub = null;
  const post = (url, body) => fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const b64 = (s) => Uint8Array.from(atob((s + "===".slice((s.length + 3) % 4)).replace(/-/g, "+").replace(/_/g, "/")), (c) => c.charCodeAt(0));
  async function setupPush() {
    if (!pushRow) return;
    const portal = pushRow.dataset.portal;
    const btn = pushRow.querySelector("[data-up-push-btn]"), st = pushRow.querySelector("[data-up-push-st]");
    const say = (t) => { st.textContent = t; st.hidden = !t; };
    const ios = /iPhone|iPad|iPod/.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
    const can = "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;
    if (!can) {
      if (!ios) return;            // a browser without notifications: the row stays hidden
      pushRow.hidden = false; btn.hidden = true;
      say("Na iPhonu klepněte na Sdílet a zvolte Přidat na plochu. Pak portál " + portal + " otevřete z plochy a upozornění zapněte tam.");
      return;
    }
    pushRow.hidden = false;
    const reg = await navigator.serviceWorker.register("/sw.js");
    pushSub = await reg.pushManager.getSubscription();
    const show = () => {
      btn.textContent = pushSub ? "Vypnout upozornění" : "Zapnout upozornění";
      btn.classList.toggle("btn-o", !!pushSub);
      if (Notification.permission === "denied") say("Portál " + portal + " má v tomto prohlížeči upozornění zakázaná. Povolte je v nastavení stránky (ikona vedle adresy).");
      else say(pushSub ? "Upozornění jsou v tomto prohlížeči zapnutá. Když změníte výběr, upraví se samy." : "");
    };
    show();
    if (pushSub && (streets().length || kinds().includes("mesto"))) post("/muj-prehled/odber", { subscription: pushSub.toJSON(), ulice: streets(), co: kinds() });
    btn.addEventListener("click", async () => {
      btn.disabled = true;
      try {
        if (pushSub) {
          await post("/muj-prehled/odber/zrusit", { endpoint: pushSub.endpoint, auth: pushSub.toJSON().keys.auth });
          await pushSub.unsubscribe();
          pushSub = null;
        } else if (await Notification.requestPermission() === "granted") {
          // a browser that cannot reach its push service may never answer: give up after 20 s
          const sub = await Promise.race([
            reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: b64(pushRow.dataset.vapid) }),
            new Promise((_, no) => setTimeout(() => no(new Error("timeout")), 20000))]);
          const r = await post("/muj-prehled/odber", { subscription: sub.toJSON(), ulice: streets(), co: kinds() });
          if (!r.ok) { await sub.unsubscribe(); throw new Error(r.status); }
          pushSub = sub;
        }
      } catch {
        say("Upozornění se nepodařilo zapnout. Zkuste to prosím znovu.");
        btn.disabled = false;
        return;
      }
      btn.disabled = false;
      show();
    });
  }

  // the street as written, else the only one that starts like it, whatever the accents and capitals
  const holy = (s) => s.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().trim();
  function pick() {
    const psano = add.value.trim();
    if (!psano) return;
    const jmena = [...slugOf.keys()], zacatek = jmena.filter((n) => holy(n).startsWith(holy(psano)));
    const jmeno = slugOf.has(psano) ? psano : jmena.find((n) => holy(n) === holy(psano)) || (zacatek.length === 1 ? zacatek[0] : null);
    if (!jmeno) { saved(zacatek.length ? "Takhle začíná víc ulic, vyberte ze seznamu." : "Ulici „" + psano + "“ nemáme. Zkuste přesný název."); return; }
    if (!streets().includes(slugOf.get(jmeno))) toks.append(token(jmeno, slugOf.get(jmeno)));
    add.value = "";
    refresh();
  }
  add.addEventListener("combo-pick", pick);
  toks.addEventListener("click", (e) => {
    const x = e.target.closest(".tok button");
    if (!x) return;
    e.preventDefault();
    const li = x.closest(".tok"), next = li.nextElementSibling || li.previousElementSibling;
    li.remove();
    (next ? next.querySelector("button") : add).focus();
    refresh();
  });
  boxes.forEach((b) => b.addEventListener("change", refresh));
  form.addEventListener("submit", (e) => { e.preventDefault(); pick(); });

  setupPush();

  // A first visit without streets in the URL: the remembered choice, or the cleaning page's streets
  if (!location.search) {
    const saved = store.get();
    let seed = saved && saved.ulice && saved.ulice.length ? saved : null;
    if (!seed) { try { const c = JSON.parse(localStorage.getItem("cisteni-ulice") || "[]"); if (c.length) seed = { ulice: c }; } catch { /* none */ } }
    if (seed) {
      const p = new URLSearchParams({ ulice: seed.ulice.join(",") });
      if (seed.co && seed.co.length) p.set("co", seed.co.join(","));
      location.replace(location.pathname + "?" + p);
    }
  }
})();
