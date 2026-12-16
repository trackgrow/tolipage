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
     const tab=root.querySelector('[data-mobile-panel="preview"]');if(tab)tab.click();
     const canvas=root.querySelector('#live-preview');if(canvas)canvas.scrollIntoView({behavior:'smooth',block:'center'});
   }));
   root.querySelectorAll('[data-editor-history]').forEach(b=>b.addEventListener('click',()=>{
     const panel=root.querySelector('.vb-left');if(panel)panel.scrollIntoView({behavior:'smooth',block:'start'});
     window.alert('History panel is not available yet. Use the Undo and Redo controls above the canvas for browser navigation.');
   }));
 });


/* Final mobile dock controller: no full-screen Preview/Sections/Properties tabs. */
document.addEventListener('DOMContentLoaded', function () {
  const root = document.querySelector('.visual-builder');
  if (!root) return;
  const dockButtons = Array.from(root.querySelectorAll('[data-mobile-open]'));
  const left = root.querySelector('.vb-workspace > .vb-left');
  const right = root.querySelector('.vb-workspace > .vb-right');
  const canvasArea = root.querySelector('.vb-workspace > .vb-canvas-area');
  const mobile = () => window.matchMedia('(max-width:700px)').matches;
  function closePanels() {
    root.classList.remove('tp-mobile-build-open','tp-mobile-layers-open','tp-mobile-properties-open');
    if (canvasArea) canvasArea.classList.remove('mobile-canvas-compact');
    dockButtons.forEach(b => b.classList.toggle('is-current', b.dataset.mobileOpen === 'preview'));
  }
  function openPanel(which) {
    if (!mobile()) return;
    closePanels();
    if (which === 'preview') return;
    if (which === 'build') root.classList.add('tp-mobile-build-open');
    if (which === 'layers') {
      root.classList.add('tp-mobile-layers-open');
      const layers = root.querySelector('[data-builder-tab="layers"]');
      if (layers) layers.click();
    }
    if (which === 'properties') root.classList.add('tp-mobile-properties-open');
    if (canvasArea) canvasArea.classList.add('mobile-canvas-compact');
    dockButtons.forEach(b => b.classList.toggle('is-current', b.dataset.mobileOpen === which));
  }
  dockButtons.forEach(button => button.addEventListener('click', () => {
    const which = button.dataset.mobileOpen;
    const alreadyOpen = (which === 'build' && root.classList.contains('tp-mobile-build-open')) ||
      (which === 'layers' && root.classList.contains('tp-mobile-layers-open')) ||
      (which === 'properties' && root.classList.contains('tp-mobile-properties-open'));
    if (alreadyOpen) closePanels(); else openPanel(which);
  }));
  root.querySelectorAll('[data-mobile-close]').forEach(button => button.addEventListener('click', closePanels));
  const preview = root.querySelector('#live-preview');
  if (preview) preview.addEventListener('click', event => {
    if (!mobile()) return;
    const target = event.target.closest('[data-live],h1,h2,h3,p,img,button,a,.vb-preview-cta');
    if (!target || target === preview) return;
    openPanel('properties');
    const content = root.querySelector('[data-inspector-tab="content"]');
    if (content) content.click();
    root.querySelectorAll('.tp-element-selected').forEach(el => el.classList.remove('tp-element-selected'));
    target.classList.add('tp-element-selected');
  });
  root.querySelectorAll('[data-open-page-settings]').forEach(button => button.addEventListener('click', () => openPanel('properties')));
  root.querySelectorAll('[data-open-preview]').forEach(button => button.addEventListener('click', () => {
    closePanels();
    const canvas = root.querySelector('#live-preview');
    if (canvas) canvas.scrollIntoView({behavior:'smooth',block:'nearest'});
  }));
  if (left) left.addEventListener('click', event => {
    if (event.target.closest('[data-builder-tab="build"]')) root.classList.remove('tp-mobile-layers-open');
  });
  window.addEventListener('resize', () => { if (!mobile()) closePanels(); });
});
