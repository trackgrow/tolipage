document.addEventListener('DOMContentLoaded', () => {
  const form = document.querySelector('#builder-form');
  if (!form) return;
  const $ = (s) => document.querySelector(s);
  const uploadUrl = document.querySelector('.visual-builder')?.dataset.uploadUrl;
  const csrf = $('#vb-csrf')?.value || '';
  const esc = (v) => String(v ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const hidden = $('#sections-json'), list = $('#section-list'), preview = $('#preview-sections');
  let sections = [];
  try { sections = JSON.parse(hidden.value || '[]'); } catch (_) { sections = []; }
  let selected = sections.length ? 0 : -1;
  const fields = {title:'.vb-page-brand', headline:'[data-live="headline"]', description:'[data-live="description"]', button:'[data-live="button"]'};

const fields = {
  title: '.vb-page-brand',
  headline: '[data-live="headline"]',
  description: '[data-live="description"]',
  button: '[data-live="button"]'
};

form.addEventListener('input', e => {
  const el = e.target;
  const key = el.dataset.preview;
  if (!key) return;

  if (fields[key]) {
    const node = $(fields[key]);
    if (node) {
      node.textContent = key === 'title'
        ? `✦ ${el.value}`
        : key === 'button'
          ? `${el.value} ↗`
          : el.value;
    }
  }

  if (key === 'background') {
    $('#live-preview')?.style.setProperty('--preview-bg', el.value);
  }

  if (key === 'accent') {
    $('#live-preview')?.style.setProperty('--preview-accent', el.value);
  }

  if (key === 'image') {
    const wrap = $('#hero-image-wrap');
    const img = $('#hero-image');
    if (wrap && img) {
      wrap.hidden = !el.value;
      img.src = el.value;
    }
  }
});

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
      if (item.image_url) { const im=document.createElement('img'); im.src=item.image_url; im.alt=item.title || 'Section image'; im.className='vb-section-preview-image'; article.append(im); }
      if (item.button_text) { const b = document.createElement('span'); b.className = 'vb-preview-cta'; b.textContent = item.button_text + ' ↗'; article.append(b); }
      article.addEventListener('click', () => { selected = i; render(); }); preview.append(article);
    });
  }
  function renderList(){
    list.innerHTML = '';
    if (!sections.length) { const empty = document.createElement('div'); empty.className = 'vb-list-empty'; empty.textContent = 'No sections yet. Add your first block above.'; list.append(empty); }
    sections.forEach((item,i) => {
      const row = document.createElement('button'); row.type = 'button'; row.draggable = true; row.dataset.dragIndex = i; row.className = `vb-section-row ${i === selected ? 'active' : ''}`;
      const symbol = item.type === 'feature' ? '✧' : item.type === 'testimonial' ? '❝' : item.type === 'cta' ? '↗' : 'Ｔ';
      row.innerHTML = `<span class="vb-row-icon">${symbol}</span><span class="vb-row-copy"><b>${esc(item.title || `Untitled ${item.type}`)}</b><small>${esc(item.type)}</small></span><span class="vb-row-arrow">›</span>`;
      row.addEventListener('click', () => { selected = i; render(); });
      row.addEventListener('dragstart', e => { e.dataTransfer.setData('text/plain', String(i)); row.classList.add('is-dragging'); });
      row.addEventListener('dragend', () => row.classList.remove('is-dragging'));
      row.addEventListener('dragover', e => { e.preventDefault(); row.classList.add('is-drop-target'); });
      row.addEventListener('dragleave', () => row.classList.remove('is-drop-target'));
      row.addEventListener('drop', e => { e.preventDefault(); row.classList.remove('is-drop-target'); const from=Number(e.dataTransfer.getData('text/plain')); const to=i; if(Number.isInteger(from)&&from!==to&&sections[from]){ const moved=sections.splice(from,1)[0]; sections.splice(to,0,moved); selected=to; render(); }}); list.append(row);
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
    $('#selected-image-url').value = sections[selected].image_url || '';
  }
  function render(){ syncHidden(); renderList(); drawPreview(); renderInspector(); }
  function updateSelected(key, value){ if (selected < 0 || !sections[selected]) return; sections[selected][key] = value; syncHidden(); renderList(); drawPreview(); }
  $('#selected-type').addEventListener('change', e => updateSelected('type', e.target.value));
  $('#selected-title').addEventListener('input', e => updateSelected('title', e.target.value));
  $('#selected-body').addEventListener('input', e => updateSelected('body', e.target.value));
  $('#selected-button').addEventListener('input', e => updateSelected('button_text', e.target.value));
  $('#selected-image-url').addEventListener('input', e => updateSelected('image_url', e.target.value));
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

  async function uploadImage(fileInput, onDone) {
    const file = fileInput.files && fileInput.files[0]; if (!file) return;
    if (file.size > 3 * 1024 * 1024) { alert('Image must be smaller than 3 MB.'); fileInput.value=''; return; }
    const data = new FormData(); data.append('image', file); data.append('csrf_token', csrf);
    try {
      const response = await fetch(uploadUrl, {method:'POST', body:data, headers:{'X-CSRFToken':csrf}});
      const result = await response.json(); if (!response.ok) throw new Error(result.error || 'Upload failed');
      onDone(result.url); fileInput.value='';
    } catch (err) { alert(err.message || 'Image upload failed. Please try again.'); }
  }

$('#hero-image-upload')?.addEventListener('change', e => {
  const file = e.target.files?.[0];
  if (!file) return;

  const localUrl = URL.createObjectURL(file);
  const wrap = $('#hero-image-wrap');
  const img = $('#hero-image');

  wrap.hidden = false;
  img.src = localUrl;

  uploadImage(e.target, url => {
    const field = document.querySelector('[name="image_url"]');
    field.value = url;
    field.dispatchEvent(new Event('input', { bubbles: true }));
    URL.revokeObjectURL(localUrl);
  });
});

$('#section-image-upload')?.addEventListener('change', e => {
  const file = e.target.files?.[0];
  if (!file || selected < 0) return;

  const localUrl = URL.createObjectURL(file);
  const article = preview.querySelector(`[data-index="${selected}"]`);

  if (article) {
    let img = article.querySelector('.vb-section-preview-image');
    if (!img) {
      img = document.createElement('img');
      img.className = 'vb-section-preview-image';
      article.append(img);
    }
    img.src = localUrl;
  }

  uploadImage(e.target, url => {
    updateSelected('image_url', url);
    $('#selected-image-url').value = url;
    URL.revokeObjectURL(localUrl);
  });
});
form.addEventListener('submit', (e) => {
  syncHidden();

  document.querySelectorAll('.vb-save').forEach(btn => {
    btn.textContent = 'Saving...';
    btn.disabled = true;
  });

  const status = $('.vb-status');
  if (status) status.textContent = 'Saving...';
});
