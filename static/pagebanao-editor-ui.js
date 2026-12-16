document.addEventListener('DOMContentLoaded',function(){
 const root=document.querySelector('.visual-builder');if(!root)return;
 const all=(s,p=root)=>Array.from(p.querySelectorAll(s));
 const canvas=document.getElementById('live-preview');
 const wrap=root.querySelector('.vb-canvas-wrap');
 const zoomOut=root.querySelector('[data-zoom-out]'),zoomIn=root.querySelector('[data-zoom-in]'),zoomFit=root.querySelector('[data-zoom-fit]'),zoomValue=root.querySelector('[data-zoom-value]');
 let zoom=1,panX=0,panY=0,pointers=new Map(),gesture=null;
 const clamp=(n,a,b)=>Math.max(a,Math.min(b,n));
 function applyZoom(){if(!canvas)return;canvas.style.transform='translate('+panX+'px,'+panY+'px) scale('+zoom+')';if(zoomValue)zoomValue.textContent=Math.round(zoom*100)+'%';}
 function setZoom(n){zoom=clamp(n,.5,2.5);if(zoom===1){panX=0;panY=0;}applyZoom();}
 if(zoomIn)zoomIn.addEventListener('click',()=>setZoom(zoom+.1));
 if(zoomOut)zoomOut.addEventListener('click',()=>setZoom(zoom-.1));
 if(zoomFit)zoomFit.addEventListener('click',()=>{zoom=1;panX=0;panY=0;applyZoom();if(wrap)wrap.scrollTo({left:0,top:0,behavior:'smooth'});});
 // Pinch zoom and drag-to-pan on the preview surface. At 100%, taps still select elements.
 if(wrap){
  wrap.addEventListener('pointerdown',e=>{
   pointers.set(e.pointerId,{x:e.clientX,y:e.clientY});
   if(pointers.size===1&&zoom>1){gesture={kind:'pan',x:e.clientX,y:e.clientY,px:panX,py:panY};wrap.setPointerCapture?.(e.pointerId);}
   else if(pointers.size===2){const pts=[...pointers.values()];gesture={kind:'pinch',distance:Math.hypot(pts[0].x-pts[1].x,pts[0].y-pts[1].y),zoom};}
  });
  wrap.addEventListener('pointermove',e=>{
   if(!pointers.has(e.pointerId))return;pointers.set(e.pointerId,{x:e.clientX,y:e.clientY});
   if(pointers.size===2&&gesture?.kind==='pinch'){
    const pts=[...pointers.values()],d=Math.hypot(pts[0].x-pts[1].x,pts[0].y-pts[1].y);setZoom(gesture.zoom*(d/(gesture.distance||1)));e.preventDefault();
   }else if(pointers.size===1&&gesture?.kind==='pan'){
    panX=gesture.px+(e.clientX-gesture.x);panY=gesture.py+(e.clientY-gesture.y);applyZoom();e.preventDefault();
   }
  },{passive:false});
  const stop=e=>{pointers.delete(e.pointerId);if(!pointers.size)gesture=null;else if(pointers.size===1&&zoom>1){const p=[...pointers.values()][0];gesture={kind:'pan',x:p.x,y:p.y,px:panX,py:panY};}};
  wrap.addEventListener('pointerup',stop);wrap.addEventListener('pointercancel',stop);wrap.addEventListener('lostpointercapture',stop);
 }
 // Builder navigation
 all('[data-builder-tab]').forEach(btn=>btn.addEventListener('click',()=>{
  const key=btn.dataset.builderTab;all('[data-builder-tab]').forEach(x=>x.classList.toggle('active',x===btn));all('[data-builder-pane]').forEach(x=>x.classList.toggle('active',x.dataset.builderPane===key));
 }));
 // Inspector tabs
 all('[data-inspector-tab]').forEach(btn=>btn.addEventListener('click',()=>{
  const key=btn.dataset.inspectorTab;all('[data-inspector-tab]').forEach(x=>x.classList.toggle('active',x===btn));all('[data-inspector-group]').forEach(x=>{x.hidden=x.dataset.inspectorGroup!==key;});
 }));
 // Device preview
 all('[data-device]').forEach(btn=>btn.addEventListener('click',()=>{
  const device=btn.dataset.device;all('[data-device]').forEach(x=>x.classList.toggle('active',x===btn));if(!canvas)return;
  canvas.classList.toggle('mobile-mode',device==='mobile');canvas.classList.toggle('pb-mobile-mode',device==='mobile');canvas.classList.toggle('pb-tablet-mode',device==='tablet');canvas.classList.toggle('desktop-mode',device==='desktop');
  if(window.matchMedia('(max-width:700px)').matches){setZoom(1);}
 }));
 const outline=root.querySelector('[data-editor-outlines]');if(outline)outline.addEventListener('click',()=>{if(!canvas)return;const on=canvas.classList.toggle('pb-outlines');outline.setAttribute('aria-pressed',on?'true':'false');});
 const undo=root.querySelector('[data-editor-undo]'),redo=root.querySelector('[data-editor-redo]');
 // Existing application does not expose an undo stack; avoid browser-back navigation that could lose the editor.
 if(undo)undo.addEventListener('click',()=>{window.alert('Undo history is not available yet. Your current page changes are safe until you save.');});
 if(redo)redo.addEventListener('click',()=>{window.alert('Redo history is not available yet.');});
 // Touch/click a visible item to open the relevant existing controls.
 if(canvas)canvas.addEventListener('click',e=>{
  const target=e.target.closest('[data-live],h1,h2,h3,p,small,.vb-preview-cta,img,.vb-hero-image-wrap');if(!target)return;
  all('.tp-element-selected').forEach(x=>x.classList.remove('tp-element-selected'));target.classList.add('tp-element-selected');
  const inspector=root.querySelector('.vb-right');
  const contentTab=root.querySelector('[data-inspector-tab="content"]');
  const styleTab=root.querySelector('[data-inspector-tab="style"]');
  const focusField=selector=>{const f=root.querySelector(selector);if(f){f.focus({preventScroll:true});if(f.scrollIntoView)f.scrollIntoView({block:'nearest',behavior:'smooth'});}};
  if(target.matches('img,.vb-hero-image-wrap')){if(styleTab)styleTab.click();focusField('#hero-image-upload');}
  else {if(contentTab)contentTab.click();if(target.matches('h1,[data-live="headline"]'))focusField('[name="headline"]');else if(target.matches('p,[data-live="description"]'))focusField('[name="description"]');else if(target.matches('.vb-preview-cta,[data-live="button"]'))focusField('[name="button_text"]');else if(target.matches('[data-live="title"]'))focusField('[name="title"]');}
  if(window.matchMedia('(max-width:700px)').matches)openMobilePanel('properties');
 });
 // Mobile canvas-first dock: editing panels slide up without hiding the canvas.
 const mobileClasses=['tp-mobile-build-open','tp-mobile-layers-open','tp-mobile-properties-open'];
 function closeMobilePanels(){root.classList.remove(...mobileClasses);all('[data-mobile-open]').forEach(b=>b.classList.remove('is-current'));const c=root.querySelector('[data-mobile-open="canvas"]');if(c)c.classList.add('is-current');}
 function openMobilePanel(name){closeMobilePanels();if(name==='canvas')return;const cls=name==='build'?'tp-mobile-build-open':name==='layers'?'tp-mobile-layers-open':'tp-mobile-properties-open';root.classList.add(cls);const b=root.querySelector('[data-mobile-open="'+name+'"]');if(b)b.classList.add('is-current');if(name==='layers'){const layerTab=root.querySelector('[data-builder-tab="layers"]');if(layerTab)layerTab.click();}else if(name==='build'){const buildTab=root.querySelector('[data-builder-tab="build"]');if(buildTab)buildTab.click();}}
 all('[data-mobile-open]').forEach(b=>b.addEventListener('click',()=>openMobilePanel(b.dataset.mobileOpen)));
 const scrim=root.querySelector('[data-close-mobile-panels]');if(scrim)scrim.addEventListener('click',closeMobilePanels);
 // Adding an element closes the drawer after its existing builder handler runs.
 all('[data-add]').forEach(b=>b.addEventListener('click',()=>setTimeout(closeMobilePanels,80)));
 // Toolbar actions
 const modal=root.querySelector('#pb-tracking-modal');
 const openTracking=()=>{if(modal){closeMobilePanels();modal.hidden=false;const c=modal.querySelector('[data-close-tracking]');if(c)c.focus();}};
 const closeTracking=()=>{if(modal)modal.hidden=true;};
 all('[data-open-tracking]').forEach(b=>b.addEventListener('click',openTracking));all('[data-close-tracking]').forEach(b=>b.addEventListener('click',closeTracking));
 if(modal)modal.addEventListener('click',e=>{if(e.target===modal)closeTracking();});
 document.addEventListener('keydown',e=>{if(e.key==='Escape'){closeTracking();closeMobilePanels();}});
 all('[data-open-page-settings]').forEach(b=>b.addEventListener('click',()=>{if(window.matchMedia('(max-width:700px)').matches)openMobilePanel('properties');const tab=root.querySelector('[data-inspector-tab="content"]');if(tab)tab.click();}));
 all('[data-open-preview]').forEach(b=>b.addEventListener('click',()=>{closeMobilePanels();if(wrap)wrap.scrollIntoView({behavior:'smooth',block:'center'});}));
 all('[data-editor-history]').forEach(b=>b.addEventListener('click',()=>{if(window.matchMedia('(max-width:700px)').matches)openMobilePanel('layers');window.alert('History timeline is not available in this version yet. Undo/Redo buttons are reserved; page saving and publishing remain unchanged.');}));
 // Telegram/Smart Tracking actions retain the existing Flask form endpoints.
 applyZoom();
});
