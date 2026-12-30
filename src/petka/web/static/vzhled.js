// /admin/vzhled: the sample follows the form as it is being filled in. Nothing is saved here.
(function () {
  "use strict";
  const form = document.getElementById("vzhled"), vz = document.getElementById("vz");
  if (!form || !vz) return;
  const barva = (k, jinak) => (/^#[0-9a-f]{6}$/i.test(form.elements[k].value) ? form.elements[k].value : jinak);
  function ukaz() {
    const hlavni = barva("barva", "#de091c"), odkaz = barva("barva_odkazu", hlavni);
    const v = { "--red": hlavni, "--pas": odkaz, "--red-ink": odkaz, "--ink": barva("barva_textu", "#191c1f"), "--grey": barva("barva_ploch", "#e8ecf0") };
    for (const k in v) vz.style.setProperty(k, v[k]);
    vz.dataset.pismo = form.elements.pismo.value;
    vz.dataset.tvar = form.elements.tvar.value;
    document.getElementById("vz-pod").textContent = form.elements.podtitul.value;
  }
  form.addEventListener("input", (e) => {
    if (e.target.dataset.pro) document.getElementById(e.target.dataset.pro).value = e.target.value;
    else if (/^#[0-9a-f]{6}$/i.test(e.target.value)) {
      const c = form.querySelector(`[data-pro="${e.target.id}"]`);
      if (c) c.value = e.target.value;
    }
    ukaz();
  });
  form.elements.logo.addEventListener("change", (e) => {
    const f = e.target.files[0];
    if (f) document.getElementById("vz-logo").src = URL.createObjectURL(f);
  });
})();
