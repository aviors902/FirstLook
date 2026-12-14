/* Dashboard helpers: confirmations, bulk selection, copy link, range values, print. */
(function () {
  "use strict";
  document.addEventListener("DOMContentLoaded", () => {
    // Ask before destructive actions.
    document.querySelectorAll("[data-confirm]").forEach((el) => {
      el.addEventListener("click", (e) => {
        if (!window.confirm(el.dataset.confirm)) e.preventDefault();
      });
    });

    // Bulk selection on the photos page.
    const form = document.getElementById("moderation");
    if (form) {
      const boxes = () => Array.from(form.querySelectorAll('input[name="ids"]'));
      const all = document.getElementById("select-all");
      const counter = document.getElementById("selected-count");
      const buttons = form.querySelectorAll("[data-needs-selection]");
      const refresh = () => {
        const n = boxes().filter((b) => b.checked).length;
        counter.textContent = n + " selected";
        buttons.forEach((b) => { b.disabled = n === 0; });
        all.checked = n > 0 && n === boxes().length;
        all.indeterminate = n > 0 && n < boxes().length;
        boxes().forEach((b) => b.closest(".photo-card").classList.toggle("is-selected", b.checked));
      };
      all.addEventListener("change", () => { boxes().forEach((b) => { b.checked = all.checked; }); refresh(); });
      form.addEventListener("change", (e) => { if (e.target.name === "ids") refresh(); });
      refresh();
    }

    // Copy the guest link.
    document.querySelectorAll("[data-copy]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const input = document.getElementById(btn.dataset.copy);
        try { await navigator.clipboard.writeText(input.value); }
        catch (e) { input.select(); document.execCommand("copy"); }
        const old = btn.textContent;
        btn.textContent = "Copied!";
        setTimeout(() => { btn.textContent = old; }, 1500);
      });
    });

    // Show the value next to range sliders.
    document.querySelectorAll("output[data-for]").forEach((out) => {
      const input = document.getElementById(out.dataset.for);
      if (!input) return;
      const update = () => { out.textContent = input.value + "%"; };
      input.addEventListener("input", update);
      update();
    });

    document.querySelectorAll("[data-print]").forEach((btn) => btn.addEventListener("click", () => window.print()));
  });
})();
