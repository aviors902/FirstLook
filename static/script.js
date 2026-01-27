// script.js

document.addEventListener("DOMContentLoaded", () => {
  const fileInput = document.querySelector('input[type="file"]');
  const previewContainer = document.createElement("div");
  const form = document.querySelector("form");

  if (fileInput && form) {
    fileInput.parentNode.insertBefore(previewContainer, fileInput.nextSibling);

    // Show image preview
    fileInput.addEventListener("change", (e) => {
      previewContainer.innerHTML = "";
      const file = e.target.files[0];
      if (file) {
        const img = document.createElement("img");
        img.classList.add("preview-img", "fade-in");
        img.src = URL.createObjectURL(file);
        previewContainer.appendChild(img);
      }
    });

    // Disable submit after clicking (prevent double upload)
    form.addEventListener("submit", () => {
      const button = form.querySelector("button[type='submit']");
      if (button) {
        button.disabled = true;
        button.textContent = "Uploading...";
        button.classList.add("opacity-70", "cursor-not-allowed");
      }
    });
  }
});
