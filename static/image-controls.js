document.addEventListener('DOMContentLoaded', () => {
  const form = document.querySelector('#builder-form');
  if (!form) return;

  const hidden = document.querySelector('#image-style-json');
  const wrap = document.querySelector('#hero-image-wrap');
  const image = document.querySelector('#hero-image');
  if (!hidden || !wrap || !image) return;

  const controls = {
    shape: document.querySelector('#image-shape'),
    size: document.querySelector('#image-size'),
    customWidth: document.querySelector('#image-custom-width'),
    zoom: document.querySelector('#image-zoom'),
    x: document.querySelector('#image-position-x'),
    y: document.querySelector('#image-position-y'),
    fit: document.querySelector('#image-fit'),
    zoomIn: document.querySelector('#image-zoom-in'),
    zoomOut: document.querySelector('#image-zoom-out')
  };

  const defaults = {shape:'rounded', size:'medium', custom_width:520, zoom:1, x:50, y:50, fit:'cover'};
  let settings = {...defaults};
  try {
    const saved = JSON.parse(hidden.value || '{}');
    if (saved && typeof saved === 'object') settings = {...defaults, ...saved};
  } catch (_) {}

  const widthForSize = () => ({
    small: 240, medium: 520, large: 820, custom: Number(settings.custom_width) || 520
  }[settings.size] || 520);

  function apply() {
    const width = Math.max(120, Math.min(1000, widthForSize()));
    const radius = settings.shape === 'circle' ? '50%' : settings.shape === 'square' ? '0' : '22px';

    wrap.style.width = `${width}px`;
    wrap.style.maxWidth = '100%';
    wrap.style.aspectRatio = '1 / 1';
    wrap.style.borderRadius = radius;
    wrap.style.overflow = 'hidden';
    wrap.style.margin = '0 auto';

    image.style.width = '100%';
    image.style.height = '100%';
    image.style.maxHeight = 'none';
    image.style.objectFit = settings.fit;
    image.style.objectPosition = `${settings.x}% ${settings.y}%`;
    image.style.transform = `scale(${settings.zoom})`;
    image.style.transformOrigin = 'center';

    if (controls.shape) controls.shape.value = settings.shape;
    if (controls.size) controls.size.value = settings.size;
    if (controls.customWidth) controls.customWidth.value = settings.custom_width;
    if (controls.zoom) controls.zoom.value = settings.zoom;
    if (controls.x) controls.x.value = settings.x;
    if (controls.y) controls.y.value = settings.y;
    if (controls.fit) controls.fit.value = settings.fit;

    const widthLabel = document.querySelector('#image-width-value');
    const zoomLabel = document.querySelector('#image-zoom-value');
    const xLabel = document.querySelector('#image-x-value');
    const yLabel = document.querySelector('#image-y-value');
    const customWrap = document.querySelector('#image-custom-width-wrap');
    if (widthLabel) widthLabel.textContent = `${settings.custom_width} px`;
    if (zoomLabel) zoomLabel.textContent = `${Number(settings.zoom).toFixed(2)}×`;
    if (xLabel) xLabel.textContent = `${settings.x}%`;
    if (yLabel) yLabel.textContent = `${settings.y}%`;
    if (customWrap) customWrap.hidden = settings.size !== 'custom';

    hidden.value = JSON.stringify(settings);
  }

  const bind = (control, key, convert = value => value) => {
    if (!control) return;
    const update = () => {
      settings[key] = convert(control.value);
      apply();
    };
    control.addEventListener('input', update);
    control.addEventListener('change', update);
  };

  bind(controls.shape, 'shape');
  bind(controls.size, 'size');
  bind(controls.customWidth, 'custom_width', Number);
  bind(controls.zoom, 'zoom', Number);
  bind(controls.x, 'x', Number);
  bind(controls.y, 'y', Number);
  bind(controls.fit, 'fit');

  const setZoom = delta => {
    settings.zoom = Math.max(1, Math.min(3, Math.round((Number(settings.zoom) + delta) * 100) / 100));
    apply();
  };
  controls.zoomIn?.addEventListener('click', () => setZoom(0.1));
  controls.zoomOut?.addEventListener('click', () => setZoom(-0.1));

  // Drag the image inside its crop frame to choose the visible area.
  let drag = null;
  wrap.style.touchAction = 'none';
  wrap.style.cursor = 'grab';
  wrap.addEventListener('pointerdown', event => {
    if (event.pointerType === 'mouse' && event.button !== 0) return;
    drag = {x: event.clientX, y: event.clientY, posX: Number(settings.x), posY: Number(settings.y)};
    wrap.setPointerCapture?.(event.pointerId);
    wrap.style.cursor = 'grabbing';
    event.preventDefault();
  });
  wrap.addEventListener('pointermove', event => {
    if (!drag) return;
    const rect = wrap.getBoundingClientRect();
    const scale = Math.max(1, Number(settings.zoom) || 1);
    settings.x = Math.max(0, Math.min(100, Math.round(drag.posX - ((event.clientX - drag.x) / Math.max(1, rect.width)) * 100 / scale)));
    settings.y = Math.max(0, Math.min(100, Math.round(drag.posY - ((event.clientY - drag.y) / Math.max(1, rect.height)) * 100 / scale)));
    apply();
  });
  const stopDrag = () => { drag = null; wrap.style.cursor = 'grab'; };
  wrap.addEventListener('pointerup', stopDrag);
  wrap.addEventListener('pointercancel', stopDrag);
  wrap.addEventListener('lostpointercapture', stopDrag);

  form.addEventListener('submit', () => {
    hidden.value = JSON.stringify(settings);
  });

  apply();
});
