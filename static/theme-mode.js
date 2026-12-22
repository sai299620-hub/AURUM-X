/* Three-mode appearance preference. Browser-local only; no account changes. */
(()=>{
  'use strict';
  const key='cg-theme-mode';
  const modes=['day','twilight','night'];
  const labels={day:'Pearl Silver',twilight:'Champagne Smoke',night:'Obsidian Silver'};
  function read(){
    try{
      const saved=localStorage.getItem(key);
      if(modes.includes(saved))return saved;
      return localStorage.getItem('gtp-night')==='0'?'day':'night';
    }catch(_){return 'night';}
  }
  let selected=read();
  function apply(mode,save){
    if(!modes.includes(mode))mode='night';
    selected=mode;
    document.body.classList.toggle('day-mode',mode==='day');
    document.body.classList.toggle('twilight-mode',mode==='twilight');
    document.body.dataset.cgTheme=mode;
    document.querySelectorAll('input[name="cg-theme-mode"]').forEach(el=>{el.checked=el.value===mode;});
    const caption=document.getElementById('cgThemeModeName');
    if(caption)caption.textContent=labels[mode];
    if(save){
      try{
        localStorage.setItem(key,mode);
        localStorage.setItem('gtp-night',mode==='day'?'0':'1');
      }catch(_){}
    }
  }
  apply(selected,false);
  document.addEventListener('DOMContentLoaded',()=>{
    apply(selected,false);
    document.querySelectorAll('input[name="cg-theme-mode"]').forEach(el=>{
      el.addEventListener('change',()=>{if(el.checked)apply(el.value,true);});
    });
  });
  window.addEventListener('storage',event=>{
    if(event.key===key||event.key==='gtp-night'||event.key===null)apply(read(),false);
  });
})();
