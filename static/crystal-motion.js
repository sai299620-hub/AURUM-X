/* Presentation-only activation feedback. No event cancellation, redirect,
   network calls, forms, storage of account data or trading logic. */
(()=>{
  'use strict';
  const motion=window.matchMedia('(prefers-reduced-motion: reduce)');
  const timers=new WeakMap();
  const selectors=[
    '.bottom-nav a','.topright button','main button:not(:disabled)',
    'main a.button-link','main a.wallet-action','main a.profile-row',
    'main summary','main .cg-chat-link','main .cg-chat-back',
    'main .cg-chat-attach','main .avatar-pick',
    'main .timer-option','main .channel-option'
  ].join(',');
  const navKey='cg-crystal-nav-feedback';
  function sweep(element){
    if(!element||motion.matches||element.matches(':disabled,[aria-disabled="true"],[hidden]'))return;
    const target=element.matches('.timer-option')?element.querySelector('span'):element;
    if(!target)return;
    target.classList.add('cg-crystal-target');
    if(getComputedStyle(target).position==='static')target.classList.add('cg-crystal-static');
    clearTimeout(timers.get(target));
    target.classList.remove('cg-crystal-pulse');
    void target.offsetWidth;
    target.classList.add('cg-crystal-pulse');
    timers.set(target,setTimeout(()=>target.classList.remove('cg-crystal-pulse'),750));
  }
  document.addEventListener('click',event=>{
    if(!(event.target instanceof Element)||event.defaultPrevented||event.button!==0||motion.matches)return;
    const element=event.target.closest(selectors);
    if(!element||element.matches(':disabled,[aria-disabled="true"]'))return;
    // Native radio selection also dispatches a click from the input.
    // Avoid restarting the same animation on a label's forwarded click.
    if(event.target.matches('input[type=radio]')&&element.matches('.timer-option,.channel-option'))return;
    sweep(element);
    if(element.matches('.bottom-nav a')){
      // Continue feedback on the newly loaded page without ever delaying navigation.
      if(!event.ctrlKey&&!event.metaKey&&!event.shiftKey&&!event.altKey){
        try{sessionStorage.setItem(navKey,new URL(element.href,location.href).pathname);}
        catch(_){}
      }
    }
  });
  document.addEventListener('change',event=>{
    if(!(event.target instanceof Element)||!event.target.matches('input[type=radio]'))return;
    // Covers keyboard selection of existing timer and channel controls.
    sweep(event.target.closest('.timer-option,.channel-option'));
  });
  try{
    const destination=sessionStorage.getItem(navKey);
    sessionStorage.removeItem(navKey);
    if(destination===location.pathname&&!motion.matches){
      const current=document.querySelector('.bottom-nav a.active');
      if(current)requestAnimationFrame(()=>sweep(current));
    }
  }catch(_){}
})();
