'use strict';
(()=>{
 if(!PDM.mimo)return;
 const root=$('#radioLive'), button=$('#rlStart');
 const visible=()=>!document.hidden && $('#connection').classList.contains('active');
 const text=(key,msg)=>$('#'+key).textContent=msg;
 const sum=a=>a.reduce((x,y)=>x+y,0);
 const peak=a=>a.reduce((x,v,i)=>v?i+1:x,0);
 const hour=t=>new Date(1000*t).toLocaleTimeString('it-IT',{hour:'2-digit',minute:'2-digit',second:'2-digit'});
 function rows(target,labels){
  return labels.map(label=>{
   const line=document.createElement('div'),name=document.createElement('span'),bar=document.createElement('i'),value=document.createElement('b');
   name.textContent=label;line.className='rl-row';line.append(name,bar,value);$(target).append(line);
   return (n,t)=>{bar.style.setProperty('--fill',Math.min(100,Math.max(0,n))+'%');value.textContent=t};
  });
 }
 const rx=rows('#rlRx',['RX 0','RX 1','RX 2','RX 3']);
 const layers=rows('#rlLayers',['1 layer','2 layer','3 layer','4 layer']);
 const labels={primary:'primaria',active:'aggregata attiva',standby:'in attesa',unknown:'stato ignoto'};
 const statuses={idle:'Diagnostica spenta',starting:'Avvio…',stopping:'Chiusura…',finished:'Conclusa',hidden:'Pannello inattivo',stopped:'Interrotta',limit:'Limite di carico',busy:'Diagnostica occupata',phone:'Telefonia occupata o non pronta',reserved:'Prova programmata',unavailable:'Modulo non disponibile',unsupported:'Formato non supportato',cancelled:'Annullata'};
 let paused=false,token=null,since=0,timer,request=null;
 function bands(d){
  const area=$('#caBands');area.replaceChildren();
  const active=d.bands.filter(b=>b.state==='primary'||b.state==='active');
  for(const band of d.bands){
   const el=document.createElement('span');
   el.textContent=band.band+(band.width?' · '+band.width+' MHz':'')+' · '+(labels[band.state]||labels.unknown);
   if(active.includes(band))el.className='live';
   area.append(el);
  }
  if(!area.childElementCount)area.textContent='Nessuna portante rilevata';
  const recent=d.checked && d.now-d.checked<3 && !d.limited;
  const stamp=d.checked?(recent?'In diretta':'Ultima lettura')+' · '+hour(d.checked):'In attesa';
  const total=active.length&&active.every(b=>Number(b.width)>0)?sum(active.map(b=>Number(b.width))):null;
  text('caAge',(total?fmt(total,1)+' MHz attivi · ':'')+stamp);
  text('rlNr',[d.nr,d.arfcn?'NR-ARFCN '+d.arfcn:''].filter(Boolean).join(' · ')||'Nessuna misura NR');
  text('rlSnr',d.snr==null?'—':fmt(d.snr,1)+' dB');
  const valid=d.rx.filter(Number.isFinite);
  rx.forEach((f,i)=>{const v=d.rx[i];f(v==null?0:(v+130)*100/60,v==null?'—':fmt(v,1)+' dBm')});
  text('rlSpread',valid.length>1?'Scarto tra '+valid.length+' rami · '+fmt(Math.max(...valid)-Math.min(...valid),1)+' dB':'In attesa dei livelli RSRP');
 }
 function draw(d){
  since=Date.now();
  document.dispatchEvent(new CustomEvent("radio-reading",{detail:d}));
  if(d.bands)bands(d);
  const recent=!paused && d.mode==='live' && d.sample && d.now-d.sample.ts<2.8;
  const ongoing=d.active && ['starting','live','stopping'].includes(d.mode);
  const total=sum(d.total),a=recent?d.sample.blocks:ongoing?[0,0,0,0]:d.total,n=sum(a);
  layers.forEach((f,i)=>f(n?100*a[i]/n:0,n?fmt(100*a[i]/n,1)+'%':'—'));
  const dominant=a.indexOf(Math.max(...a))+1;
  text('rlPeak',n?(recent?dominant+' layer':'Picco '+peak(a)+' layer'):'—');
  const status=paused?'In pausa su questa pagina':d.mode==='live'?(recent?(n?'Più frequente · ':'Nessun blocco utile · ')+hour(d.sample.ts):'In attesa di dati'):(statuses[d.mode]||'In attesa')+(!d.active&&d.cooldown&&d.mode!=='reserved'?' · riprovo tra '+d.cooldown+' s':'');
  text('rlWhen',status);
  $('#rlWhen').classList.toggle('live',!!recent);
  text('rlTotals',total?(ongoing?'Sessione':'Riepilogo')+' · '+fmt(total)+' blocchi · picco '+peak(d.total)+' layer · '+fmt(100*d.total[3]/total,1)+'% a 4'+(!ongoing&&d.sample?' · '+hour(d.sample.ts):''):'Distribuzione dei blocchi 5G ricevuti correttamente');
  text('rlHelp',paused?'La lettura LTE continua. Puoi riattivare il MIMO in qualsiasi momento.':d.mode==='reserved'?'Diagnostica riservata al monitoraggio programmato. Le bande mostrano l’ultima lettura disponibile.':ongoing?'Con la scheda visibile, i layer si aggiornano ogni secondo sul traffico reale. I quattro rami RX indicano la ricezione, non il numero di flussi.':'La misura usa il traffico in corso e non avvia uno speedtest. Con un download attivo puoi vedere quanti layer usa il modem.');
  button.textContent=paused?'Riprendi':'Pausa MIMO';
  button.disabled=false;
  button.classList.toggle('live',!paused&&d.active);
 }
 function lost(){
  $('#rlWhen').classList.remove('live');
  text('rlWhen','Lettura non disponibile');text('rlPeak','—');text('rlTotals','In attesa del modem');
  text('caAge','Dati non aggiornati');text('rlNr','—');text('rlSnr','—');text('rlSpread','—');
  $('#caBands').replaceChildren();[...rx,...layers].forEach(f=>f(0,'—'));
 }
 const path='/api/radio/live';
 const headers=id=>({'x-modem-ui':'1','x-radio-viewer':id});
 function leave(){
  clearInterval(timer);
  if(request)request.abort();
  request=null;
  const last=token;
  token=null;
  if(last)fetch(path+'/leave',{method:'POST',headers:headers(last),keepalive:true}).catch(()=>{});
 }
 async function refresh(){
  if(!visible()||request)return;
  const controller=request=new AbortController();
  const timeout=setTimeout(()=>controller.abort(),4500);
  try{
   const opts=token?{method:'POST',headers:headers(token)}:{};
   const r=await fetch(path+(token?'/watch':''),{...opts,cache:'no-store',signal:controller.signal});
   if(!r.ok)throw Error();
   const data=await r.json();
   if(request===controller&&visible())draw(data);
  }catch{if(request===controller&&visible())lost()}
  finally{clearTimeout(timeout);if(request===controller)request=null}
 }
 function watch(){
  if(!visible()){leave();return}
  if(!paused&&!token)token=Array.from(crypto.getRandomValues(new Uint8Array(16)),n=>n.toString(16).padStart(2,'0')).join('');
  clearInterval(timer);
  if(Date.now()-since>4000)lost();
  refresh();
  timer=setInterval(()=>{if(visible()&&Date.now()-since>4500)lost();refresh()},1000);
 }
 button.addEventListener('click',()=>{
  paused=!paused;leave();watch();
  button.textContent=paused?'Riprendi':'Pausa MIMO';
 });
 new MutationObserver(watch).observe($('#connection'),{attributes:true,attributeFilter:['class']});
 document.addEventListener('visibilitychange',watch);
 window.addEventListener('pagehide',leave);
 window.addEventListener('pageshow',watch);
 watch();
})();
