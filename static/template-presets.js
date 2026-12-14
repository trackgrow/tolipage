/* Tolipage template-specific editor preview. Additive: does not replace editor.js. */
document.addEventListener('DOMContentLoaded', () => {
  const root = document.querySelector('.visual-builder');
  const canvas = document.querySelector('#live-preview');
  if (!root || !canvas) return;

  const template = String(root.dataset.template || 'telegram').toLowerCase();
  const allowed = ['telegram', 'digital', 'course', 'agency', 'blank'];
  const active = allowed.includes(template) ? template : 'telegram';
  canvas.classList.remove(...allowed.map(name => `template-${name}`));
  canvas.classList.add(`template-${active}`);
  root.dataset.activeTemplate = active;

  const kicker = canvas.querySelector('.vb-kicker');
  const labels = {
    telegram: 'PRIVATE COMMUNITY · JOIN THE CONVERSATION',
    digital: 'DIGITAL PRODUCT · INSTANT ACCESS',
    course: 'ONLINE LEARNING · YOUR NEXT STEP',
    agency: 'CREATIVE PARTNER · GROW YOUR BUSINESS',
    blank: 'YOUR BRAND · YOUR STORY'
  };
  if (kicker) kicker.textContent = labels[active];

  const footer = canvas.querySelector('.vb-preview-footer');
  if (footer) footer.dataset.template = active;
});
