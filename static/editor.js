document.addEventListener("DOMContentLoaded", () => {
  const mappings = {
    title: ".preview-page-brand",
    headline: '[data-live="headline"]',
    description: '[data-live="description"]',
    button: '[data-live="button"]'
  };
  document.querySelectorAll("[data-preview]").forEach((field) => {
    field.addEventListener("input", () => {
      const target = document.querySelector(mappings[field.dataset.preview]);
      if (target) target.textContent = field.value;
    });
  });
  document.querySelectorAll('input[data-preview="background"]').forEach((field) => {
    field.addEventListener("input", () => document.querySelector("#live-preview")?.style.setProperty("--preview-bg", field.value));
  });
  document.querySelectorAll('input[data-preview="accent"]').forEach((field) => {
    field.addEventListener("input", () => document.querySelector("#live-preview")?.style.setProperty("--preview-accent", field.value));
  });
});