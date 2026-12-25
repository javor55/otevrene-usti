// A choice opened from a button (details.vyber): closes on a click elsewhere, on Escape and when
// the keyboard leaves it. Without JS it opens and closes by the button alone.
document.querySelectorAll("details.vyber").forEach((box) => {
  document.addEventListener("click", (e) => { if (!box.contains(e.target)) box.open = false; });
  box.addEventListener("focusout", (e) => { if (e.relatedTarget && !box.contains(e.relatedTarget)) box.open = false; });
  box.addEventListener("keydown", (e) => {
    if (e.key !== "Escape" || !box.open) return;
    box.open = false;
    box.querySelector("summary").focus();
  });
});
