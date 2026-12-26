'use strict';
(()=>{
 const root=document.documentElement;
 const theme=$('#themeSwitch');
 function label(){
  const dark=root.dataset.theme==='dark';
  theme.setAttribute('aria-pressed',String(dark));
  theme.title=dark?'Usa il tema chiaro':'Usa il tema scuro';
 }
 label();
 theme.onclick=()=>{
  root.dataset.theme=root.dataset.theme==='dark'?'light':'dark';
  try{localStorage.setItem('pi-modem-theme',root.dataset.theme)}catch{}
  label();render();window.dispatchEvent(new Event('resize'));
 };
 const nav=$('#nav');
 // I collegamenti interni devono restare visibili anche con una terza riga.
 if('ResizeObserver' in window)new ResizeObserver(()=>{
  root.style.setProperty('--nav-height',nav.offsetHeight+'px');
 }).observe(nav);
 function reveal(){
  const active=nav.querySelector('.active');
  if(!active)return;
  const r=active.getBoundingClientRect(),box=nav.getBoundingClientRect();
  if(r.right>box.right-6||r.left<box.left+6)nav.scrollLeft+=r.left+r.width/2-box.left-box.width/2;
 }
 new MutationObserver(reveal).observe(nav,{attributes:true,attributeFilter:['aria-current'],subtree:true});
 window.addEventListener('resize',reveal);reveal();
 for(const button of document.querySelectorAll('[data-jump]')){
  button.onclick=()=>{
   const area=document.querySelector('#connection '+button.dataset.jump);
   area.tabIndex=-1;area.focus({preventScroll:true});area.scrollIntoView({block:'start'});
  };
 }
 const modal=$('#modal');
 let focus;
 new MutationObserver(()=>{
  const shown=modal.classList.contains('show');
  if(shown){focus=document.activeElement;$('#modalClose').focus()}
  document.querySelector('.shell').inert=shown;
  if(!shown&&focus?.isConnected)focus.focus({preventScroll:true});
 }).observe(modal,{attributes:true,attributeFilter:['class']});
 modal.addEventListener('keydown',e=>{if(e.key==='Escape')$('#modalClose').click()});

})();
