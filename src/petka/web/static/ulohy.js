// /admin/ulohy, the page of one task and /admin/zalohy: progress and the log are refreshed every few
// seconds; a task that was asked for, started or ended loads the page again (`otisk` differs).
// Without JavaScript the pages say the state at loading.
(() => {
  const root = document.getElementById("ulohy");
  if (!root) return;
  const { uloha = "", zaznam = "", otisk: puvodni } = root.dataset;
  const log = root.querySelector(".adm-log");
  if (log) log.scrollTop = log.scrollHeight;

  function znovu() {
    const url = new URL(location.href);
    url.searchParams.delete("stav");                     // „úloha čeká…“ is no longer true
    history.replaceState(null, "", url);
    location.reload();                                   // keeps the scroll position
  }

  async function obnov() {
    let pauza = 3000;
    try {
      if (document.hidden) return;
      const r = await fetch(`/admin/api/ulohy?${new URLSearchParams({ uloha, zaznam })}`, { headers: { accept: "application/json" } });
      if (r.status === 401) { pauza = 0; return; }       // signed out: the page stays as it is
      if (!r.ok) throw new Error(r.status);
      const { otisk, bezi, text } = await r.json();
      if (otisk !== puvodni && document.activeElement?.tagName !== "SELECT") { pauza = 0; return znovu(); }
      for (const e of root.querySelectorAll("[data-bezi]")) {
        const b = bezi[e.dataset.bezi];
        if (!b) continue;
        e.querySelector("[data-doba]").textContent = b.doba;
        e.querySelector("[data-postup]").textContent = b.postup ? `, ${b.postup}` : "";
        e.querySelector("[data-co]").textContent = b.co;
      }
      if (log && text && text !== log.textContent) {
        const dole = log.scrollHeight - log.scrollTop - log.clientHeight < 40;
        log.textContent = text;
        if (dole) log.scrollTop = log.scrollHeight;
      }
    } catch {
      pauza = 15000;                                     // the web restarts or the network is off
    } finally {
      if (pauza) setTimeout(obnov, pauza);
    }
  }
  setTimeout(obnov, 1500);
})();
