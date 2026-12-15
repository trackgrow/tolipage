document.addEventListener('DOMContentLoaded', () => {
  const hidden = document.getElementById('design-json');
  const preview = document.getElementById('live-preview');
  const panel = document.getElementById('tp-design-panel');
  if (!hidden || !preview || !panel) return;

  const defaults = {
    bg_type:'solid', bg_color:'#101827', gradient1:'#667eea', gradient2:'#764ba2', gradient_angle:135,
    bg_image:'', heading_color:'#ffffff', text_color:'#cbd5e1', button_color:'#6d5dfc', button_text_color:'#ffffff',
    hero_bg:'#182238', features_bg:'#182238', pricing_bg:'#182238', footer_bg:'#101827'
  };
  let design = {...defaults};
  try { design = {...design, ...JSON.parse(hidden.value || '{}')}; } catch (_) {}
  const ids = {
    bg_type:'design-bg-type', bg_color:'design-bg-color', gradient1:'design-gradient1', gradient2:'design-gradient2',
    gradient_angle:'design-gradient-angle', bg_image:'design-bg-image', heading_color:'design-heading-color',
    text_color:'design-text-color', button_color:'design-button-color', button_text_color:'design-button-text-color',
    hero_bg:'design-hero-bg', features_bg:'design-features-bg', pricing_bg:'design-pricing-bg', footer_bg:'design-footer-bg'
  };
  const get = key => document.getElementById(ids[key]);
  const validColor = v => /^#[0-9a-f]{6}$/i.test(v || '');
  Object.keys(ids).forEach(key => { const el=get(key); if(el) el.value=design[key]; });

  function apply() {
    const type = design.bg_type;
    preview.dataset.bgType = type;
    preview.style.setProperty('--preview-bg', design.bg_color);
    preview.style.setProperty('--tp-bg', design.bg_color);
    preview.style.setProperty('--tp-g1', design.gradient1);
    preview.style.setProperty('--tp-g2', design.gradient2);
    preview.style.setProperty('--tp-angle', `${design.gradient_angle}deg`);
    preview.style.setProperty('--tp-heading', design.heading_color);
    preview.style.setProperty('--tp-text', design.text_color);
    preview.style.setProperty('--tp-button', design.button_color);
    preview.style.setProperty('--tp-button-text', design.button_text_color);
    preview.style.setProperty('--tp-hero', design.hero_bg);
    preview.style.setProperty('--tp-features', design.features_bg);
    preview.style.setProperty('--tp-pricing', design.pricing_bg);
    preview.style.setProperty('--tp-footer', design.footer_bg);
    preview.style.background = type === 'gradient' ? `linear-gradient(${design.gradient_angle}deg,${design.gradient1},${design.gradient2})` : type === 'image' && design.bg_image ? `linear-gradient(#10182766,#10182766),url("${design.bg_image.replace(/"/g,'%22')}") center/cover` : design.bg_color;
    preview.style.color = design.heading_color;
    preview.querySelectorAll('.vb-hero').forEach(el => el.style.background = design.hero_bg);
    preview.querySelectorAll('[data-live="headline"],.vb-page-brand').forEach(el => el.style.color = design.heading_color);
    preview.querySelectorAll('[data-live="description"]').forEach(el => el.style.color = design.text_color);
    preview.querySelectorAll('.vb-preview-cta').forEach(el => { el.style.background=design.button_color; el.style.color=design.button_text_color; });
    preview.querySelectorAll('.vb-preview-section,.vb-section-preview,.vb-preview-card').forEach(el => {el.style.background=design.features_bg;});
    hidden.value = JSON.stringify(design);
    const angle = document.getElementById('design-angle-value');
    if (angle) angle.textContent = `${design.gradient_angle}°`;
    panel.querySelectorAll('[data-bg-field]').forEach(el => { el.hidden = !el.dataset.bgField.split(' ').includes(type); });
  }
  Object.keys(ids).forEach(key => {
    const el=get(key); if(!el) return;
    el.addEventListener('input', () => {
      if(key === 'gradient_angle') design[key] = Math.max(0,Math.min(360,Number(el.value)||135));
      else if(key.endsWith('_color') || ['gradient1','gradient2','hero_bg','features_bg','pricing_bg','footer_bg'].includes(key)) {
        if(validColor(el.value)) design[key]=el.value;
      } else design[key]=el.value;
      apply();
    });
    el.addEventListener('change', () => { if(key==='bg_type') {design[key]=el.value;apply();} });
  });
  panel.querySelectorAll('[data-design-tab]').forEach(btn => btn.addEventListener('click', () => {
    panel.querySelectorAll('[data-design-tab]').forEach(x=>x.classList.toggle('active',x===btn));
    panel.querySelectorAll('[data-design-pane]').forEach(x=>x.hidden=x.dataset.designPane!==btn.dataset.designTab);
  }));
  const form=document.getElementById('builder-form');
  if(form) form.addEventListener('submit',()=>{hidden.value=JSON.stringify(design);});
  apply();
});
