document.addEventListener("DOMContentLoaded", () => {
  const mappings = { title: ".preview-page-brand", headline: '[data-live="headline"]', description: '[data-live="description"]', button: '[data-live="button"]' };
  document.querySelectorAll("[data-preview]").forEach((field) => field.addEventListener("input", () => {
    const target = document.querySelector(mappings[field.dataset.preview]);
    if (target) target.textContent = field.dataset.preview === "title" ? `鉁� ${field.value}` : field.value;
    if (field.dataset.preview === "background") document.querySelector("#live-preview")?.style.setProperty("--preview-bg", field.value);
    if (field.dataset.preview === "accent") document.querySelector("#live-preview")?.style.setProperty("--preview-accent", field.value);
  }));
  const list = document.querySelector("#section-list"), preview = document.querySelector("#preview-sections"), hidden = document.querySelector("#sections-json");
  if (!list || !preview || !hidden) return;
  let sections = [];
  try { sections = JSON.parse(hidden.value || "[]"); } catch (_) { sections = []; }
  const esc = (v) => String(v || "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
  function render() {
    list.innerHTML = ""; preview.innerHTML = "";
    sections.forEach((item, i) => {
      const card = document.createElement("div"); card.className = "section-edit-card";
      card.innerHTML = `<div class="section-card-top"><strong>Section ${i + 1}</strong><button type="button" class="remove-section" data-remove="${i}">Remove</button></div><label>Block type<select data-field="type" data-index="${i}"><option value="text" ${item.type === "text" ? "selected" : ""}>Text block</option><option value="feature" ${item.type === "feature" ? "selected" : ""}>Feature</option><option value="testimonial" ${item.type === "testimonial" ? "selected" : ""}>Testimonial</option><option value="cta" ${item.type === "cta" ? "selected" : ""}>Call to action</option></select></label><label>Heading<input data-field="title" data-index="${i}" maxlength="160" value="${esc(item.title)}" placeholder="Section heading"></label><label>Text<textarea data-field="body" data-index="${i}" maxlength="1500" rows="3" placeholder="Write your content">${esc(item.body)}</textarea></label><label>Button label (optional)<input data-field="button_text" data-index="${i}" maxlength="60" value="${esc(item.button_text)}" placeholder="Learn more"></label>`;
      list.appendChild(card);
      const block = document.createElement("article"); block.className = "preview-extra-block";
      const h = document.createElement("h3"); h.textContent = item.title || "Your section heading";
      const p = document.createElement("p"); p.textContent = item.body || "Your section text will appear here.";
      block.append(h,p); if (item.button_text) { const b = document.createElement("span"); b.className = "preview-cta preview-extra-button"; b.textContent = item.button_text; block.append(b); } preview.appendChild(block);
    });
    hidden.value = JSON.stringify(sections);
  }
  list.addEventListener("input", e => { const el=e.target, i=Number(el.dataset.index); if (!el.dataset.field || !sections[i]) return; sections[i][el.dataset.field]=el.value; render(); });
  list.addEventListener("change", e => { const el=e.target, i=Number(el.dataset.index); if (el.dataset.field && sections[i]) { sections[i][el.dataset.field]=el.value; render(); } });
  list.addEventListener("click", e => { const b=e.target.closest("[data-remove]"); if (!b) return; sections.splice(Number(b.dataset.remove),1); render(); });
  document.querySelector("#add-section")?.addEventListener("click", () => { if (sections.length >= 20) { alert("Maximum 20 sections allowed."); return; } sections.push({type:"text",title:"",body:"",button_text:""}); render(); });
  render();
});
