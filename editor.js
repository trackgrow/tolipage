document.addEventListener('DOMContentLoaded', () => {
  const form = document.querySelector('#builder-form');
  if (!form) return;
  const $ = (s) => document.querySelector(s);
  const esc = (v) => String(v ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const hidden = $('#sections-json'), list = $('#section-list'), preview = $('#preview-sections');
  let sections = [];
  try { sections = JSON.parse(hidden.value || '[]'); } catch (_) { sections = []; }
  let selected = sections.length ? 0 : -1;
  const fields = {title:'.vb-page-brand', headline:'[data-live="headline"]', description:'[data-live="description"]', button:'[data-live="button"]'};
  document.querySelectorAll('[data-preview]').forEach(el => el.addEventListener('input', () => {
    const key = el.dataset.preview;
    if (fields[key]) { const node = $(fields[key]); if (node) node.textContent = key === 'title' ? `✦ ${el.value}` : (key === 'button' ? `${el.value} ↗` : el.value); }
    if (key === 'background') $('#live-preview').style.setProperty('--preview-bg', el.value);
    if (key === 'accent') $('#live-preview').style.setProperty('--preview-accent', el.value);
    if (key === 'image') { const wrap = $('#hero-image-wrap'), img = $('#hero-image'); wrap.hidden = !el.value; img.src = el.value; }
  }));
  function syncHidden(){ hidden.value = JSON.stringify(sections); $('#section-count').textContent = `${sections.length}/20`; }
  function drawPreview(){
    preview.innerHTML = '';
    sections.forEach((item, i) => {
      const article = document.createElement('article'); article.className = `vb-preview-section ${item.type === 'feature' ? 'is-feature' : ''} ${item.type === 'testimonial' ? 'is-review' : ''} ${item.type === 'cta' ? 'is-cta' : ''}`;
      article.dataset.index = i; if (i === selected) article.classList.add('is-selected');
      const tag = document.createElement('span'); tag.className = 'vb-preview-tag'; tag.textContent = item.type.toUpperCase();
      const h = document.createElement('h2'); h.textContent = item.title || 'Your section heading';
      const p = document.createElement('p'); p.textContent = item.body || 'Your section content will appear here.';
      article.append(tag,h,p);
      if (item.button_text) { const b = document.createElement('span'); b.className = 'vb-preview-cta'; b.textContent = item.button_text + ' ↗'; article.append(b); }
      article.addEventListener('click', () => { selected = i; render(); }); preview.append(article);
    });
  }
  function renderList(){
    list.innerHTML = '';
    if (!sections.length) { const empty = document.createElement('div'); empty.className = 'vb-list-empty'; empty.textContent = 'No sections yet. Add your first block above.'; list.append(empty); }
    sections.forEach((item,i) => {
      const row = document.createElement('button'); row.type = 'button'; row.className = `vb-section-row ${i === selected ? 'active' : ''}`;
      const symbol = item.type === 'feature' ? '✧' : item.type === 'testimonial' ? '❝' : item.type === 'cta' ? '↗' : 'Ｔ';
      row.innerHTML = `<span class="vb-row-icon">${symbol}</span><span class="vb-row-copy"><b>${esc(item.title || `Untitled ${item.type}`)}</b><small>${esc(item.type)}</small></span><span class="vb-row-arrow">›</span>`;
      row.addEventListener('click', () => { selected = i; render(); }); list.append(row);
    });
  }
  function renderInspector(){
    const box = $('#section-properties'), empty = $('.vb-empty-selection');
    if (selected < 0 || !sections[selected]) { box.hidden = true; empty.hidden = false; return; }
    box.hidden = false; empty.hidden = true;
    $('#selected-type').value = sections[selected].type || 'text';
    $('#selected-title').value = sections[selected].title || '';
    $('#selected-body').value = sections[selected].body || '';
    $('#selected-button').value = sections[selected].button_text || '';
  }
  function render(){ syncHidden(); renderList(); drawPreview(); renderInspector(); }
  function updateSelected(key, value){ if (selected < 0 || !sections[selected]) return; sections[selected][key] = value; syncHidden(); renderList(); drawPreview(); }
  $('#selected-type').addEventListener('change', e => updateSelected('type', e.target.value));
  $('#selected-title').addEventListener('input', e => updateSelected('title', e.target.value));
  $('#selected-body').addEventListener('input', e => updateSelected('body', e.target.value));
  $('#selected-button').addEventListener('input', e => updateSelected('button_text', e.target.value));
  $('#delete-selected').addEventListener('click', () => { if (selected < 0) return; sections.splice(selected,1); selected = sections.length ? Math.min(selected, sections.length-1) : -1; render(); });
  document.querySelectorAll('[data-add]').forEach(btn => btn.addEventListener('click', () => {
    if (sections.length >= 20) { alert('Maximum 20 sections allowed.'); return; }
    const type = btn.dataset.add;
    const defaults = {text:{title:'Your heading',body:'Add your text here.'},feature:{title:'Why choose us?',body:'Describe a useful feature or benefit.'},testimonial:{title:'What our members say',body:'Add a customer review or testimonial.'},cta:{title:'Ready to get started?',body:'Invite visitors to take the next step.',button_text:'Get started'}};
    sections.push({type,...defaults[type]}); selected = sections.length-1; render();
  }));
  document.querySelectorAll('[data-device]').forEach(btn => btn.addEventListener('click', () => {
    document.querySelectorAll('[data-device]').forEach(x => x.classList.toggle('active', x === btn));
    $('#live-preview').classList.toggle('mobile-mode', btn.dataset.device === 'mobile');
  }));
  const uploadInput = $('#hero-image-upload');
  if (uploadInput) uploadInput.addEventListener('change', async () => {
    const file = uploadInput.files && uploadInput.files[0]; if (!file) return;
    const status = $('#upload-status'); status.textContent = 'Uploading image…';
    const data = new FormData(); data.append('image', file);
    data.append('csrf_token', form.querySelector('[name=csrf_token]').value);
    try {
      const response = await fetch(form.dataset.uploadUrl, {method:'POST', body:data, credentials:'same-origin'});
      const result = await response.json(); if (!response.ok) throw new Error(result.error || 'Upload failed.');
      const urlInput = $('#hero-image-url'); urlInput.value = result.url; urlInput.dispatchEvent(new Event('input', {bubbles:true}));
      status.textContent = 'Uploaded: ' + result.filename;
    } catch (error) { status.textContent = error.message || 'Image upload failed. Try again.'; }
  });
  form.addEventListener('submit', () => syncHidden());
  render();
});
