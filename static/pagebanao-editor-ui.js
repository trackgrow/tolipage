document.addEventListener('DOMContentLoaded',function(){
 const root=document.querySelector('.visual-builder'); if(!root)return;
 const all=(s,p=root)=>Array.from(p.querySelectorAll(s));
 // Builder navigation
 all('[data-builder-tab]').forEach(btn=>btn.addEventListener('click',()=>{
   const key=btn.dataset.builderTab;
   all('[data-builder-tab]').forEach(x=>x.classList.toggle('active',x===btn));
   all('[data-builder-pane]').forEach(x=>x.classList.toggle('active',x.dataset.builderPane===key));
 }));
 // Inspector tabs. Content/style groups remain the original working controls.
 all('[data-inspector-tab]').forEach(btn=>btn.addEventListener('click',()=>{
   const key=btn.dataset.inspectorTab;
   all('[data-inspector-tab]').forEach(x=>x.classList.toggle('active',x===btn));
   all('[data-inspector-group]').forEach(x=>{x.hidden=x.dataset.inspectorGroup!==key;});
 }));
 // Device previews
 all('[data-device]').forEach(btn=>btn.addEventListener('click',()=>{
   const device=btn.dataset.device,canvas=document.getElementById('live-preview');
   all('[data-device]').forEach(x=>x.classList.toggle('active',x===btn));
   if(!canvas)return;
   canvas.classList.toggle('mobile-mode',device==='mobile');
   canvas.classList.toggle('pb-mobile-mode',device==='mobile');
   canvas.classList.toggle('pb-tablet-mode',device==='tablet');
   canvas.classList.toggle('desktop-mode',device==='desktop');
 }));
 // Outlines toggle
 const outline= root.querySelector('[data-editor-outlines]');
 if(outline)outline.addEventListener('click',()=>{const c=document.getElementById('live-preview');if(!c)return;const on=c.classList.toggle('pb-outlines');outline.setAttribute('aria-pressed',on?'true':'false');});
 // Keep undo/redo buttons honest: use browser form history only when supported by native controls.
 const undo=root.querySelector('[data-editor-undo]'),redo=root.querySelector('[data-editor-redo]');
 if(undo)undo.addEventListener('click',()=>{if(window.history.length>1)window.history.back();});
 if(redo)redo.addEventListener('click',()=>window.history.forward());
 // Selecting visible text opens Content inspector; existing editor.js continues to own saving/editing.
 const preview=document.getElementById('live-preview');
 if(preview)preview.addEventListener('click',e=>{
   const target=e.target.closest('[data-live],h1,h2,p,small,.vb-preview-cta'); if(!target)return;
   const tab=root.querySelector('[data-inspector-tab="content"]'); if(tab)tab.click();
   all('.pb-selected-text').forEach(x=>x.classList.remove('pb-selected-text'));target.classList.add('pb-selected-text');
 });
});

// Top toolbar actions and Smart Tracking dialog
 document.addEventListener('DOMContentLoaded',function(){
   const root=document.querySelector('.visual-builder');if(!root)return;
   const modal=root.querySelector('#pb-tracking-modal');
   const open=()=>{if(modal){modal.hidden=false;const close=modal.querySelector('[data-close-tracking]');if(close)close.focus();}};
   const shut=()=>{if(modal)modal.hidden=true;};
   root.querySelectorAll('[data-open-tracking]').forEach(b=>b.addEventListener('click',open));
   root.querySelectorAll('[data-close-tracking]').forEach(b=>b.addEventListener('click',shut));
   if(modal)modal.addEventListener('click',e=>{if(e.target===modal)shut();});
   document.addEventListener('keydown',e=>{if(e.key==='Escape'&&modal&&!modal.hidden)shut();});
   root.querySelectorAll('[data-open-page-settings]').forEach(b=>b.addEventListener('click',()=>{
     const panel=root.querySelector('.vb-right');if(panel)panel.scrollIntoView({behavior:'smooth',block:'start'});
     const tab=root.querySelector('[data-inspector-tab="content"]');if(tab)tab.click();
   }));
   root.querySelectorAll('[data-open-preview]').forEach(b=>b.addEventListener('click',()=>{
     const canvas=root.querySelector('#live-preview');if(canvas)canvas.scrollIntoView({behavior:'smooth',block:'center'});
   }));
   root.querySelectorAll('[data-editor-history]').forEach(b=>b.addEventListener('click',()=>{
     const panel=root.querySelector('.vb-left');if(panel)panel.scrollIntoView({behavior:'smooth',block:'start'});
     window.alert('History panel is not available yet. Use the Undo and Redo controls above the canvas for browser navigation.');
   }));
 });


// Touch-first canvas interactions: tap-to-edit, pinch zoom, drag pan and zoom controls.
document.addEventListener('DOMContentLoaded', function () {
  const root = document.querySelector('.visual-builder');
  const viewport = root && root.querySelector('.vb-canvas-wrap');
  const canvas = root && root.querySelector('#live-preview');
  if (!root || !viewport || !canvas) return;
  let scale = 1, panX = 0, panY = 0;
  const pointers = new Map();
  let gesture = null;
  const minScale = 0.5, maxScale = 2.5;
  const value = root.querySelector('[data-canvas-zoom-value]');
  function applyTransform() {
    canvas.style.transform = `translate(${panX}px, ${panY}px) scale(${scale})`;
    if (value) value.textContent = `${Math.round(scale * 100)}%`;
  }
  function zoomAt(next, cx, cy) {
    next = Math.max(minScale, Math.min(maxScale, next));
    const rect = viewport.getBoundingClientRect();
    const px = cx == null ? rect.left + rect.width / 2 : cx;
    const py = cy == null ? rect.top + rect.height / 2 : cy;
    const localX = px - rect.left, localY = py - rect.top;
    const ratio = next / scale;
    panX = localX - (localX - panX) * ratio;
    panY = localY - (localY - panY) * ratio;
    scale = next; applyTransform();
  }
  root.querySelectorAll('[data-canvas-zoom]').forEach(btn => btn.addEventListener('click', () => {
    const action = btn.dataset.canvasZoom;
    if (action === 'in') zoomAt(scale + .15);
    else if (action === 'out') zoomAt(scale - .15);
    else { scale = 1; panX = 0; panY = 0; applyTransform(); }
  }));
  viewport.addEventListener('wheel', e => {
    if (!e.ctrlKey && !e.metaKey) return;
    e.preventDefault(); zoomAt(scale + (e.deltaY < 0 ? .08 : -.08), e.clientX, e.clientY);
  }, {passive:false});
  function pointDistance(a,b){return Math.hypot(a.x-b.x,a.y-b.y)}
  function midpoint(a,b){return {x:(a.x+b.x)/2,y:(a.y+b.y)/2}}
  viewport.addEventListener('pointerdown', e => {
    if (e.pointerType === 'mouse' && e.button !== 0) return;
    pointers.set(e.pointerId,{x:e.clientX,y:e.clientY});
    if (pointers.size === 1) {
      const selectable = e.target.closest('[data-live],h1,h2,p,small,img,.vb-preview-cta,button');
      if (!selectable) gesture = {type:'pan',x:e.clientX,y:e.clientY,panX,panY};
    } else if (pointers.size === 2) {
      const pts=[...pointers.values()], mid=midpoint(pts[0],pts[1]);
      gesture={type:'pinch',distance:pointDistance(pts[0],pts[1]),scale,mid,panX,panY};
      canvas.classList.add('tp-canvas-panning');
    }
    if (gesture) { try { viewport.setPointerCapture(e.pointerId); } catch(_){} }
  });
  viewport.addEventListener('pointermove', e => {
    if (!pointers.has(e.pointerId)) return;
    pointers.set(e.pointerId,{x:e.clientX,y:e.clientY});
    if (!gesture) return;
    if (gesture.type === 'pan' && pointers.size === 1) {
      panX=gesture.panX+(e.clientX-gesture.x); panY=gesture.panY+(e.clientY-gesture.y); applyTransform();
    } else if (pointers.size >= 2) {
      const pts=[...pointers.values()], mid=midpoint(pts[0],pts[1]);
      const dist=pointDistance(pts[0],pts[1]);
      const next=Math.max(minScale,Math.min(maxScale,gesture.scale*(dist/Math.max(1,gesture.distance))));
      const rect=viewport.getBoundingClientRect();
      const mx=mid.x-rect.left, my=mid.y-rect.top;
      const ratio=next/scale;
      panX=mx-(mx-panX)*ratio; panY=my-(my-panY)*ratio;
      scale=next;
      panX += mid.x-gesture.mid.x; panY += mid.y-gesture.mid.y; applyTransform();
    }
  });
  function endPointer(e){pointers.delete(e.pointerId);if(pointers.size<2)canvas.classList.remove('tp-canvas-panning');if(!pointers.size)gesture=null;else if(pointers.size===1){const p=[...pointers.values()][0];gesture={type:'pan',x:p.x,y:p.y,panX,panY};}}
  viewport.addEventListener('pointerup',endPointer); viewport.addEventListener('pointercancel',endPointer); viewport.addEventListener('lostpointercapture',endPointer);

  // A tap on an actual page element opens the matching existing editor controls.
  const hint=root.querySelector('[data-selection-hint]');
  function openInspector(group, message) {
    const tab=root.querySelector(`[data-inspector-tab="${group}"]`); if(tab)tab.click();
    if(hint)hint.textContent=message;
    const right=root.querySelector('.vb-right');
    if(right && window.matchMedia('(max-width: 700px)').matches) right.scrollIntoView({behavior:'smooth',block:'nearest'});
  }
  canvas.addEventListener('click', e => {
    const el=e.target.closest('[data-live],h1,h2,p,small,img,.vb-preview-cta,button');
    if(!el || !canvas.contains(el)) return;
    root.querySelectorAll('.tp-element-selected').forEach(x=>x.classList.remove('tp-element-selected'));
    el.classList.add('tp-element-selected');
    const live=el.dataset.live || '';
    const map={title:'[name="title"]',headline:'[name="headline"]',description:'[name="description"]',button:'[name="button_text"]'};
    if(live==='title'||live==='headline'||live==='description'||live==='button') {
      openInspector('content',`${live.charAt(0).toUpperCase()+live.slice(1)} selected — edit it in Content.`);
      const field=root.querySelector(map[live]); if(field){field.scrollIntoView({behavior:'smooth',block:'center'}); if(window.matchMedia('(max-width: 700px)').matches)field.focus({preventScroll:true});}
    } else if(el.tagName==='IMG' || el.closest('.vb-hero-image-wrap')) {
      openInspector('style','Image selected — replace it, upload a new image, or adjust size, zoom and position.');
      const upload=root.querySelector('#hero-image-upload'); if(upload)upload.scrollIntoView({behavior:'smooth',block:'center'});
    } else if(el.classList.contains('vb-preview-cta') || el.tagName==='BUTTON') {
      openInspector('content','Button selected — edit its label and destination URL in Content.');
      const field=root.querySelector('[name="button_text"]');if(field)field.scrollIntoView({behavior:'smooth',block:'center'});
    } else {
      openInspector('content','Element selected — edit the matching content in the Properties panel.');
    }
  });
  applyTransform();
});
