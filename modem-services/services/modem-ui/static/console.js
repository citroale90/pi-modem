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
(()=>{
 if(!PDM.live)return;
 // Il browser calcola le differenze solo fra due campioni contigui della stessa interfaccia.
 const panel=$('#rxPanel'),cores=$('#rxCores');
 let last=null,timer=null,controller=null,visible=false;
 const set=(sel,value)=>{const el=$(sel);if(el.textContent!==value)el.textContent=value};
 function clear(reason){
  last=null;cores.replaceChildren();
  for(const key of ['#rxRate','#rxDrops','#rxErrors'])set(key,'—');
  set('#rxWindow',reason);set('#rxPolicy','RPS · in attesa');$('#rxPolicy').className='badge';
 }
 function show(s){
  if(!s.ok){clear('Interfaccia non disponibile');return}
  const dt=s.at-last?.at;
  if(!last||last.index!==s.index||dt<0.5||dt>8||s.mask!==last.mask||
     ['bytes','dropped','errors'].some(k=>s[k]<last[k])||
     Object.keys(s.cpu).join()!==Object.keys(last.cpu).join()){
    clear('In attesa di due letture');last=s;return;
  }
  set('#rxWindow',PDM.wan+' · ultimi '+fmt(dt,1)+' s · traffico reale');
  const rps=s.selected.length?'RPS · core '+s.selected.join(', '):'RPS disattivato';
  set('#rxPolicy',rps+(Number.isInteger(s.irq_cpu)?' · USB IRQ '+s.irq+' · CPU '+s.irq_cpu:''));
  $('#rxPolicy').className='badge'+(s.selected.length?' good':'');
  set('#rxRate',fmt((s.bytes-last.bytes)*8/1e6/dt,2)+' Mbps');
  set('#rxDrops',fmt(s.dropped-last.dropped,0));set('#rxErrors',fmt(s.errors-last.errors,0));
  for(const [id,a] of Object.entries(s.cpu)){
   const prev=last.cpu[id],total=a[0]-prev[0],busy=a[1]-prev[1];
   const percent=total>0&&busy>=0&&busy<=total?100*busy/total:null;
   let line=document.getElementById('core-'+id);
   if(!line){
    line=document.createElement('div');line.id='core-'+id;
    const label=document.createElement('label'),bar=document.createElement('progress');
    label.textContent='Core '+id;label.htmlFor=bar.id='usage-'+id;
    label.append(document.createElement('b'));bar.max=100;line.append(label,bar);cores.append(line);
   }
   line.querySelector('b').textContent=percent===null?'—':fmt(percent,1)+'%';
   const bar=line.querySelector('progress');bar.hidden=percent===null;bar.value=percent??0;
  }
  last=s;
 }
 const canRead=()=>visible&&!document.hidden&&activeView==='diagnostics';
 async function read(){
  if(!canRead()||controller)return;
  const current=controller=new AbortController(),timeout=setTimeout(()=>current.abort(),3500);
  try{
   const r=await fetch('/api/diagnostics/rx',{signal:current.signal,cache:'no-store'});
   if(!r.ok)throw Error();
   const s=await r.json();
   if(current===controller&&canRead())show(s);
  }catch{if(current===controller)clear('Dati non disponibili')}
  finally{clearTimeout(timeout);if(current===controller)controller=null}
 }
 function toggle(){
  clearInterval(timer);
  if(!canRead()){controller?.abort();controller=null;clear('In attesa di due letture');return}
  read();timer=setInterval(read,2000);
 }
 new IntersectionObserver(([entry])=>{visible=entry.isIntersecting;toggle()}).observe(panel);
 document.addEventListener('visibilitychange',toggle);
})();
