/* Tolipage visual editor interactions: touch canvas, responsive panels and tracking UI. */
document.addEventListener('DOMContentLoaded', function () {
  const root = document.querySelector('.visual-builder');
  if (!root) return;
  const all = (selector, scope = root) => Array.from(scope.querySelectorAll(selector));
  const canvas = root.querySelector('#live-preview');
  const wrap = root.querySelector('.vb-canvas-wrap');
  const mobileQuery = window.matchMedia('(max-width: 700px)');
  const zoomOut = root.querySelector('[data-zoom-out]');
  const zoomIn = root.querySelector('[data-zoom-in]');
  const zoomFit = root.querySelector('[data-zoom-fit]');
  const zoomValue = root.querySelector('[data-zoom-value]');
  let zoom = 1, panX = 0, panY = 0, pointers = new Map(), gesture = null;
  let movedDuringGesture = false;
  const clamp = (value, min, max) => Math.max(min, Math.min(max, value));
  const setZoomLabel = () => { if (zoomValue) zoomValue.textContent = Math.round(zoom * 100) + '%'; };
  function applyTransform() {
    if (!canvas) return;
    canvas.style.transformOrigin = 'top left';
    canvas.style.transform = `translate3d(${panX}px, ${panY}px, 0) scale(${zoom})`;
    setZoomLabel();
  }
  function setZoom(value, anchor) {
    const next = clamp(value, 0.5, 2.5);
    if (anchor && wrap && canvas) {
      const rect = canvas.getBoundingClientRect();
      const ratio = next / zoom;
      panX = anchor.x - (anchor.x - panX) * ratio;
      panY = anchor.y - (anchor.y - panY) * ratio;
    }
    zoom = next;
    if (zoom <= 1) { panX = 0; panY = 0; }
    applyTransform();
  }
  function fitCanvas() {
    if (!canvas || !wrap) return;
    const isPhonePreview = canvas.classList.contains('mobile-mode');
    if (isPhonePreview) {
      const available = Math.max(240, wrap.clientWidth - 22);
      setZoom(Math.min(1, available / 390));
    } else {
      setZoom(1);
    }
    panX = 0; panY = 0; applyTransform();
    wrap.scrollTo({ left: 0, top: 0, behavior: 'smooth' });
  }
  if (zoomIn) zoomIn.addEventListener('click', () => setZoom(zoom + 0.1));
  if (zoomOut) zoomOut.addEventListener('click', () => setZoom(zoom - 0.1));
  if (zoomFit) zoomFit.addEventListener('click', fitCanvas);

  // One finger pans the canvas; a stationary tap still selects the element underneath.
  // Two fingers pinch-zoom. This works with touchscreens and desktop pointer devices.
  if (wrap) {
    wrap.addEventListener('pointerdown', event => {
      if (event.pointerType === 'mouse' && event.button !== 0) return;
      pointers.set(event.pointerId, { x: event.clientX, y: event.clientY });
      movedDuringGesture = false;
      try { wrap.setPointerCapture(event.pointerId); } catch (_) {}
      if (pointers.size === 1) {
        gesture = { kind: 'pan', x: event.clientX, y: event.clientY, startX: panX, startY: panY };
      } else if (pointers.size === 2) {
        const points = Array.from(pointers.values());
        gesture = {
          kind: 'pinch',
          distance: Math.max(1, Math.hypot(points[0].x - points[1].x, points[0].y - points[1].y)),
          zoom,
          midpoint: { x: (points[0].x + points[1].x) / 2, y: (points[0].y + points[1].y) / 2 }
        };
      }
    });
    wrap.addEventListener('pointermove', event => {
      if (!pointers.has(event.pointerId)) return;
      pointers.set(event.pointerId, { x: event.clientX, y: event.clientY });
      if (pointers.size === 2 && gesture && gesture.kind === 'pinch') {
        const points = Array.from(pointers.values());
        const distance = Math.max(1, Math.hypot(points[0].x - points[1].x, points[0].y - points[1].y));
        const midpoint = { x: (points[0].x + points[1].x) / 2, y: (points[0].y + points[1].y) / 2 };
        setZoom(gesture.zoom * distance / gesture.distance, midpoint);
        movedDuringGesture = true;
        event.preventDefault();
      } else if (pointers.size === 1 && gesture && gesture.kind === 'pan') {
        const dx = event.clientX - gesture.x, dy = event.clientY - gesture.y;
        if (Math.abs(dx) + Math.abs(dy) > 7) movedDuringGesture = true;
        if (movedDuringGesture) {
          panX = gesture.startX + dx;
          panY = gesture.startY + dy;
          applyTransform();
          event.preventDefault();
        }
      }
    }, { passive: false });
    const finishPointer = event => {
      pointers.delete(event.pointerId);
      if (!pointers.size) gesture = null;
      else if (pointers.size === 1) {
        const point = Array.from(pointers.values())[0];
        gesture = { kind: 'pan', x: point.x, y: point.y, startX: panX, startY: panY };
      }
      window.setTimeout(() => { movedDuringGesture = false; }, 80);
    };
    ['pointerup', 'pointercancel', 'lostpointercapture'].forEach(name => wrap.addEventListener(name, finishPointer));
    wrap.addEventListener('click', event => {
      if (movedDuringGesture) { event.preventDefault(); event.stopPropagation(); }
    }, true);
  }

  // Builder tabs and inspector tabs.
  all('[data-builder-tab]').forEach(button => button.addEventListener('click', () => {
    const key = button.dataset.builderTab;
    all('[data-builder-tab]').forEach(item => item.classList.toggle('active', item === button));
    all('[data-builder-pane]').forEach(pane => pane.classList.toggle('active', pane.dataset.builderPane === key));
  }));
  all('[data-inspector-tab]').forEach(button => button.addEventListener('click', () => {
    const key = button.dataset.inspectorTab;
    all('[data-inspector-tab]').forEach(item => item.classList.toggle('active', item === button));
    all('[data-inspector-group]').forEach(group => { group.hidden = group.dataset.inspectorGroup !== key; });
  }));

  // Mobile drawer navigation. Canvas stays visible behind the drawer.
  const panelClasses = ['tp-mobile-build-open', 'tp-mobile-layers-open', 'tp-mobile-properties-open'];
  function closeMobilePanels() {
    root.classList.remove(...panelClasses);
    all('[data-mobile-open]').forEach(button => button.classList.remove('is-current'));
    const previewButton = root.querySelector('[data-mobile-open="canvas"]');
    if (previewButton) previewButton.classList.add('is-current');
  }
  function openMobilePanel(name) {
    closeMobilePanels();
    if (name === 'canvas') {
      if (wrap) wrap.scrollIntoView({ behavior: 'smooth', block: 'center' });
      return;
    }
    const className = name === 'build' ? 'tp-mobile-build-open' : name === 'layers' ? 'tp-mobile-layers-open' : 'tp-mobile-properties-open';
    root.classList.add(className);
    const button = root.querySelector(`[data-mobile-open="${name}"]`);
    if (button) button.classList.add('is-current');
    const tab = root.querySelector(name === 'layers' ? '[data-builder-tab="layers"]' : '[data-builder-tab="build"]');
    if (name === 'layers' || name === 'build') if (tab) tab.click();
  }
  all('[data-mobile-open]').forEach(button => button.addEventListener('click', () => openMobilePanel(button.dataset.mobileOpen)));
  const scrim = root.querySelector('[data-close-mobile-panels]');
  if (scrim) scrim.addEventListener('click', closeMobilePanels);
  all('[data-add]').forEach(button => button.addEventListener('click', () => window.setTimeout(closeMobilePanels, 120)));

  // Device previews and outlines.
  all('[data-device]').forEach(button => button.addEventListener('click', () => {
    const device = button.dataset.device;
    all('[data-device]').forEach(item => item.classList.toggle('active', item === button));
    if (!canvas) return;
    canvas.classList.toggle('mobile-mode', device === 'mobile');
    canvas.classList.toggle('pb-mobile-mode', device === 'mobile');
    canvas.classList.toggle('pb-tablet-mode', device === 'tablet');
    canvas.classList.toggle('desktop-mode', device === 'desktop');
    window.setTimeout(fitCanvas, 30);
  }));
  const outline = root.querySelector('[data-editor-outlines]');
  if (outline) outline.addEventListener('click', () => {
    if (!canvas) return;
    const enabled = canvas.classList.toggle('pb-outlines');
    outline.setAttribute('aria-pressed', enabled ? 'true' : 'false');
  });

  // Select canvas elements and open the correct existing editor controls.
  if (canvas) canvas.addEventListener('click', event => {
    if (movedDuringGesture) return;
    const target = event.target.closest('[data-live],h1,h2,h3,p,small,.vb-preview-cta,img,.vb-hero-image-wrap,.vb-preview-section');
    if (!target || !canvas.contains(target)) return;
    all('.tp-element-selected').forEach(item => item.classList.remove('tp-element-selected'));
    target.classList.add('tp-element-selected');
    const isImage = target.matches('img,.vb-hero-image-wrap');
    const isSection = target.matches('.vb-preview-section');
    const inspectorTab = root.querySelector(isImage ? '[data-inspector-tab="style"]' : '[data-inspector-tab="content"]');
    if (inspectorTab) inspectorTab.click();
    if (mobileQuery.matches) openMobilePanel('properties');
    const focusSelector = isImage ? '#hero-image-upload' :
      isSection ? '#selected-title' :
      target.matches('h1,[data-live="headline"]') ? '[name="headline"]' :
      target.matches('p,[data-live="description"]') ? '[name="description"]' :
      target.matches('.vb-preview-cta,[data-live="button"]') ? '[name="button_text"]' :
      target.matches('[data-live="title"]') ? '[name="title"]' : null;
    if (focusSelector) window.setTimeout(() => {
      const field = root.querySelector(focusSelector);
      if (field) {
        field.focus({ preventScroll: true });
        if (field.scrollIntoView) field.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
      }
    }, mobileQuery.matches ? 260 : 0);
  });

  // Tracking modal and top actions.
  const modal = root.querySelector('#pb-tracking-modal');
  const openTracking = () => {
    closeMobilePanels();
    if (modal) {
      modal.hidden = false;
      const close = modal.querySelector('[data-close-tracking]');
      if (close) close.focus();
    }
  };
  const closeTracking = () => { if (modal) modal.hidden = true; };
  all('[data-open-tracking]').forEach(button => button.addEventListener('click', openTracking));
  all('[data-close-tracking]').forEach(button => button.addEventListener('click', closeTracking));
  if (modal) modal.addEventListener('click', event => { if (event.target === modal) closeTracking(); });
  document.addEventListener('keydown', event => { if (event.key === 'Escape') { closeTracking(); closeMobilePanels(); } });
  all('[data-open-page-settings]').forEach(button => button.addEventListener('click', () => {
    if (mobileQuery.matches) openMobilePanel('properties');
    const tab = root.querySelector('[data-inspector-tab="content"]');
    if (tab) tab.click();
  }));
  all('[data-open-preview]').forEach(button => button.addEventListener('click', () => { closeMobilePanels(); if (wrap) wrap.scrollIntoView({ behavior: 'smooth', block: 'center' }); }));
  all('[data-editor-history]').forEach(button => button.addEventListener('click', () => {
    window.alert('History timeline is not available in this version yet. Your saved page and current editing controls are unchanged.');
  }));
  const undo = root.querySelector('[data-editor-undo]'), redo = root.querySelector('[data-editor-redo]');
  if (undo) undo.addEventListener('click', () => window.alert('Undo history is not available yet.'));
  if (redo) redo.addEventListener('click', () => window.alert('Redo history is not available yet.'));

  applyTransform();
  window.addEventListener('resize', () => { if (canvas && canvas.classList.contains('mobile-mode')) fitCanvas(); });
});
