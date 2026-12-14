/* Guest gallery: uploads with progress, justified grid, "show more", lightbox. */
(function () {
  "use strict";

  const csrf = () => (document.getElementById("csrf-token") || {}).value || "";
  const $ = (sel, root) => (root || document).querySelector(sel);
  const $$ = (sel, root) => Array.from((root || document).querySelectorAll(sel));

  // ---- Grid: size each tile to its photo's shape ---------------------------------
  function layoutTiles(root) {
    $$(".tile:not([data-sized])", root).forEach((tile) => {
      const img = tile.querySelector("img");
      const w = parseInt(img.getAttribute("width"), 10) || 4;
      const h = parseInt(img.getAttribute("height"), 10) || 3;
      const ratio = Math.min(Math.max(w / h, 0.4), 3);
      tile.style.width = "calc(var(--row) * " + ratio.toFixed(3) + ")";
      tile.style.flexGrow = ratio.toFixed(3);
      tile.dataset.sized = "1";
    });
  }

  // ---- Show more ------------------------------------------------------------------
  function setupLoadMore() {
    const grid = $("#grid");
    const button = $("#load-more");
    if (!grid || !button) return;

    function nextUrl() {
      const marker = $(".next-page", grid);
      if (!marker) return null;
      const url = marker.dataset.next;
      marker.remove();
      return url;
    }

    let url = nextUrl();
    button.hidden = !url;
    button.addEventListener("click", async () => {
      if (!url) return;
      button.disabled = true;
      try {
        const res = await fetch(url, { headers: { "X-Requested-With": "fetch" }, credentials: "same-origin" });
        if (res.status === 403) { window.location.reload(); return; }
        const html = await res.text();
        const tpl = document.createElement("template");
        tpl.innerHTML = html;
        grid.appendChild(tpl.content);
        layoutTiles(grid);
        url = nextUrl();
        button.hidden = !url;
      } catch (e) {
        button.textContent = "Couldn't load more - tap to retry";
      } finally {
        button.disabled = false;
      }
    });
  }

  // ---- Lightbox -------------------------------------------------------------------
  function setupLightbox() {
    const box = $("#lightbox");
    const grid = $("#grid");
    if (!box || !grid || typeof box.showModal !== "function") return;

    const img = $("#lightbox-img");
    const caption = $("#lightbox-caption");
    const download = $("#lightbox-download");
    const reportBtn = $("#lightbox-report");
    let index = 0;

    const tiles = () => $$(".tile", grid);

    function show(i) {
      const list = tiles();
      if (!list.length) return;
      index = (i + list.length) % list.length;
      const tile = list[index];
      img.src = tile.dataset.full;
      img.alt = tile.querySelector("img").alt;
      caption.textContent = tile.dataset.caption || "";
      if (download) download.href = tile.dataset.download;
      const reported = tile.dataset.reported === "1";
      reportBtn.setAttribute("aria-pressed", reported ? "true" : "false");
      reportBtn.title = reported ? "Reported - thank you" : "Report this photo";
      // Warm the cache for the next photo.
      const next = list[(index + 1) % list.length];
      if (next) { const pre = new Image(); pre.src = next.dataset.full; }
    }

    grid.addEventListener("click", (e) => {
      const tile = e.target.closest(".tile");
      if (!tile) return;
      e.preventDefault();
      show(tiles().indexOf(tile));
      box.showModal();
    });

    $("#lightbox-close").addEventListener("click", () => box.close());
    $("#lightbox-prev").addEventListener("click", () => show(index - 1));
    $("#lightbox-next").addEventListener("click", () => show(index + 1));
    box.addEventListener("close", () => { img.removeAttribute("src"); });
    box.addEventListener("keydown", (e) => {
      if (e.key === "ArrowLeft") show(index - 1);
      if (e.key === "ArrowRight") show(index + 1);
    });

    // Swipe left/right on touch screens.
    let startX = null, startY = null;
    img.addEventListener("pointerdown", (e) => { startX = e.clientX; startY = e.clientY; });
    img.addEventListener("pointerup", (e) => {
      if (startX === null) return;
      const dx = e.clientX - startX, dy = e.clientY - startY;
      if (Math.abs(dx) > 50 && Math.abs(dx) > Math.abs(dy)) show(index + (dx < 0 ? 1 : -1));
      startX = null;
    });

    reportBtn.addEventListener("click", async () => {
      const tile = tiles()[index];
      if (!tile || tile.dataset.reported === "1") return;
      if (!window.confirm("Report this photo to the couple as inappropriate?")) return;
      try {
        const res = await fetch(tile.dataset.report, {
          method: "POST",
          headers: { "X-CSRFToken": csrf(), "X-Requested-With": "fetch" },
          credentials: "same-origin",
        });
        if (res.ok) { tile.dataset.reported = "1"; show(index); }
      } catch (e) { /* ignore */ }
    });
  }

  // ---- Uploads --------------------------------------------------------------------
  function setupUpload() {
    const form = $("#upload-form");
    const input = $("#photo-input");
    if (!form || !input) return;

    const status = $("#upload-status");
    const bar = $("#upload-bar");
    const text = $("#upload-text");
    const button = $(".upload-button", form);
    const maxBytes = parseInt(form.dataset.maxMb, 10) * 1024 * 1024;
    const maxFiles = parseInt(form.dataset.maxFiles, 10);

    function sendOne(file, onProgress) {
      return new Promise((resolve) => {
        const data = new FormData();
        data.append("csrfmiddlewaretoken", csrf());
        data.append("uploader_name", $("#uploader-name", form).value);
        data.append("photos", file, file.name);
        const xhr = new XMLHttpRequest();
        xhr.open("POST", form.action);
        xhr.setRequestHeader("X-Requested-With", "fetch");
        xhr.upload.addEventListener("progress", (e) => { if (e.lengthComputable) onProgress(e.loaded); });
        xhr.addEventListener("load", () => {
          let body = {};
          try { body = JSON.parse(xhr.responseText); } catch (e) { /* not JSON */ }
          if (xhr.status === 403 && !body.errors) { window.location.reload(); return; }
          resolve({ ok: xhr.status === 200, errors: body.errors || (xhr.status === 200 ? [] : [file.name + ": upload failed."]) });
        });
        xhr.addEventListener("error", () => resolve({ ok: false, errors: [file.name + ": network error - check your connection."] }));
        xhr.send(data);
      });
    }

    input.addEventListener("change", async () => {
      let files = Array.from(input.files || []);
      if (!files.length) return;
      const errors = [];
      if (files.length > maxFiles) {
        errors.push("Only the first " + maxFiles + " photos were uploaded. Add the rest afterwards.");
        files = files.slice(0, maxFiles);
      }
      files = files.filter((f) => {
        if (f.size > maxBytes) { errors.push(f.name + ": larger than " + form.dataset.maxMb + " MB."); return false; }
        return true;
      });

      const total = files.reduce((sum, f) => sum + f.size, 0) || 1;
      let done = 0, sent = 0;
      status.hidden = false;
      button.classList.add("is-busy");
      input.disabled = true;
      window.addEventListener("beforeunload", warn);

      for (let i = 0; i < files.length; i++) {
        text.textContent = "Uploading " + (i + 1) + " of " + files.length + "…";
        const result = await sendOne(files[i], (loaded) => {
          bar.style.width = Math.min(100, ((done + loaded) / total) * 100).toFixed(1) + "%";
        });
        done += files[i].size;
        if (result.ok) sent++;
        errors.push(...result.errors);
      }

      window.removeEventListener("beforeunload", warn);
      bar.style.width = "100%";
      input.disabled = false;
      button.classList.remove("is-busy");
      input.value = "";

      if (sent) text.textContent = "Thank you! " + sent + " photo" + (sent === 1 ? "" : "s") + " added.";
      else text.textContent = "Nothing was uploaded.";
      if (errors.length) {
        const list = document.createElement("ul");
        list.className = "upload-errors";
        errors.forEach((msg) => { const li = document.createElement("li"); li.textContent = msg; list.appendChild(li); });
        text.appendChild(list);
      }
      if (sent && !errors.length) setTimeout(() => window.location.reload(), 1200);
      else if (sent) {
        const again = document.createElement("button");
        again.type = "button";
        again.className = "btn btn-ghost";
        again.textContent = "See your photos";
        again.addEventListener("click", () => window.location.reload());
        text.appendChild(again);
      }
    });

    function warn(e) { e.preventDefault(); e.returnValue = ""; }
  }

  document.addEventListener("DOMContentLoaded", () => {
    layoutTiles(document);
    setupLoadMore();
    setupLightbox();
    setupUpload();
  });
})();
