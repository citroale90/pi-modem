'use strict';
(()=>{
 const text=(id,v)=>{document.getElementById(id).textContent=v};
 $('#openSpeed').onclick=()=>{
  document.querySelector('#nav button[data-view="connection"]').click();
  requestAnimationFrame(()=>$('#speedBtn').scrollIntoView({block:'center'}));
 };
 window.renderInternet=r=>{
  const days=Math.floor((Date.now()-new Date(r.timestamp).getTime())/86400000);
  const old=days>=1?' · '+(days===1?'oltre 24 ore fa':days+' giorni fa'):'';
  text('sampleAt',r.timestamp?'Speedtest · '+localDate(r.timestamp)+old:'Nessun test disponibile');
  text('netLatency',measure(r.ping_ms,'ms'));
  text('netJitter',measure(r.jitter_ms,'ms'));
  text('netLoss',Number.isFinite(r.packet_loss)&&r.packet_loss>=0&&r.packet_loss<=100?fmt(r.packet_loss,2)+'%':'—');
 };
 let series, sampled=0, loadingDay=false, ims=null, checkTime=0;
 function plot(){
  if(!Array.isArray(series?.points)||activeView!=='connection')return;
  const metric=$('#dayMetric').value, snr=metric==='snr', power=metric==='rsrp', unit=power?'dBm':'dB';
  const lines=['lte','nr'].map(k=>({values:series.points.map(p=>p[k+'_'+metric])}));
  $('#dayLegend').replaceChildren(...lines.map((l,i)=>{
   const el=document.createElement('span'),vals=l.values.filter(Number.isFinite);
   const mean=series.mean?.[(i?'nr_':'lte_')+metric];
   el.textContent=(i?'5G':'LTE')+(Number.isFinite(mean)?' · media '+measure(mean,unit):vals.length?' · dati parziali':' · nessun dato');
   return el;
  }));
  const vals=lines.flatMap(l=>l.values.filter(Number.isFinite));
  draw($('#radioDay'),lines,{min:Math.min(power?-130:snr?-10:-25,...vals),max:Math.max(power?-60:snr?30:0,...vals),showScale:true,unit});
  text('dayNote',fmt(series.minutes,0)+' min campionati · LTE '+(series.coverage?.lte??'—')+' min · 5G '+(series.coverage?.nr??'—')+' min · medie ogni 5 min');
  $('#dayTicks').replaceChildren(...[24,18,12,6,0].map(h=>{
   const el=document.createElement('small');el.textContent=new Date((series.until-h*3600)*1000).toLocaleTimeString('it-IT',{hour:'2-digit',minute:'2-digit'});return el;
  }));
 }
 async function day(){
  plot();
  if(loadingDay||Date.now()-sampled<45000)return;
  loadingDay=true;
  try{series=await get('/api/radio/day');if(!Array.isArray(series?.points))throw Error();sampled=Date.now();plot()}
  catch{text('dayNote','Aggiornamento non disponibile')}finally{loadingDay=false}
 }
 $('#dayMetric').onchange=plot;
 window.addEventListener('resize',plot);
 const network={home:'Rete nazionale',roaming:'Roaming',searching:'Ricerca',denied:'Negata',idle:'Assente',registered:'Registrato'};
 window.renderLine=()=>{
  if(activeView!=='diagnostics')return;
  const status=state.modem?.status||{},reg=ims?.ims?.status,voice=ims?.voice;
  const registered=reg==='registered',lte=state.modem?.active_radio?.lte;
  const cells=[
    ['Registrazione rete',network[status.registration]||status.registration||'—',status.operator||'—'],
    ['IMS',registered?'Registrato':reg==='not registered'||reg==='not-registered'?'Non registrato':reg||'—',ims?.ims?.technology==='wwan'?'Rete mobile':ims?.ims?.technology||'—'],
    ['VoLTE',!voice?.status?'—':registered&&voice.status==='available'&&voice.technology==='wwan'&&lte?'Disponibile':voice.status==='unavailable'||reg==='not-registered'||reg==='not registered'?'Non disponibile':'Da verificare',
     voice?.status==='available'?'Servizio voce IMS disponibile':'Stato del servizio voce IMS']
  ];
  $('#imsGrid').innerHTML=cells.map(([k,v,t])=>'<div class="radio-metric"><small>'+esc(k)+'</small><b>'+esc(v)+'</b><span>'+esc(t)+'</span></div>').join('');
  const note={paused:'Lettura IMS sospesa · verifica linea e telefonia',port:'Porta QMI non disponibile o cambiata',read:'Il modem non ha risposto alla lettura IMS'};
  text('imsAge',ims?.ts?'Lettura IMS · '+localDate(ims.ts*1000):note[ims?.reason]||'Lettura IMS non disponibile');
 };
 async function check(){
  if(!enabled('voice'))return;
  window.renderLine();
  if($('#imsRefresh').disabled)return;
  $('#imsRefresh').disabled=true;
  try{ims=await get('/api/line/diagnostics');checkTime=Date.now()-(ims?.ts?0:20000)}catch{ims=null;checkTime=Date.now()-20000}
  finally{$('#imsRefresh').disabled=false;window.renderLine()}
 }
 $('#imsRefresh').onclick=check;
 let unreadSeq=0,busyRead=false,acknowledged='';
 window.refreshUnread=async()=>{
  if(!enabled('sms'))return;
  const seq=++unreadSeq;
  try{
   const {total}=await get('/api/sms/unread');
   if(seq!==unreadSeq)return;
   const el=$('#smsUnread');el.hidden=!total;el.textContent=total>99?'99+':String(total);
   el.setAttribute('aria-label',total+' SMS da leggere');
  }catch{if(seq===unreadSeq)$('#smsUnread').hidden=true}
 };
 const box=$('#smsMessages');
 async function confirmVisible(){
  const th=state.smsThread;
  if(busyRead||document.hidden||activeView!=='sms'||!th?.receipt?.n||th.id!==state.smsSelected)return;
  const incoming=box.querySelectorAll('.sms-msg.in');
  const last=incoming[incoming.length-1],rect=last?.getBoundingClientRect(), area=box.getBoundingClientRect();
  if(!rect||rect.bottom>Math.min(innerHeight,area.bottom)+2||rect.bottom<=Math.max(0,area.top)||rect.width<=0)return;
  const visibleTop=Math.max(0,area.top,rect.top);
  if(rect.bottom-visibleTop<Math.min(rect.height*.7,50))return;
  const x=rect.left+rect.width/2,y=(visibleTop+rect.bottom)/2;
  if(!last.contains(document.elementFromPoint(x,y)))return;
  const key=JSON.stringify([th.id,th.receipt]);
  if(acknowledged===key)return;
  busyRead=true;
  try{
   const v=await post('/api/sms/threads/'+encodeURIComponent(th.id)+'/read',th.receipt);
   acknowledged=key;
   const thread=state.smsThreads.find(t=>t.id===th.id);
   if(thread)thread.unread=v.unread;
   window.refreshUnread();renderSMS();
  }catch{}finally{busyRead=false}
 }
 let timer;
 window.checkVisibleSms=()=>{clearTimeout(timer);timer=setTimeout(confirmVisible,300)};
 box.addEventListener('scroll',window.checkVisibleSms,{passive:true});
 window.addEventListener('scroll',window.checkVisibleSms,{passive:true});
 window.addEventListener('resize',window.checkVisibleSms,{passive:true});
 window.extraView=v=>{
  if(v==='connection')requestAnimationFrame(day);
  if(v==='diagnostics')check();
  if(v==='sms')window.checkVisibleSms();
 };
 let token=null,last=null,checking=false,lastTick=0;
 function quality(label,details,level){
  text('streamHealth',label);text('streamNumbers',details);$('#callStream').dataset.level=level;
 }
 window.trackStream=async call=>{
  const id=call?.state==='active'&&call.local?call.token:null;
  $('#callStream').hidden=!id;
  if(id!==token){token=id;last=null;lastTick=0;quality('Audio in preparazione','','idle')}
  if(call?.muted&&id){last=null;quality('Microfono silenziato','','idle');lastTick=0;return}
  if(!id||checking||Date.now()-lastTick<1600)return;
  lastTick=Date.now();checking=true;
  try{
   const res=await fetch('/api/line/state',{headers:{'X-Modem-UI':'1'},cache:'no-store',signal:AbortSignal.timeout(4500)});
   if(!res.ok)throw Error();
   const s=await res.json();
   if(token!==id)return;
   if(s.id!==id||s.state!=='active'){last=null;quality('In attesa della linea','','idle');return}
   const a=s.audio||{},c=a.tx_counts,prev=last;last=a;
   if(s.muted){quality('Microfono silenziato','','idle');last=null;return}
   if(!s.audio_ready){last=null;quality('Audio in preparazione','','idle');return}
   const counters=['delivered','overflow','catchup','expired','empty'];
   const valid=x=>Number.isFinite(x?.alsa_tx_frames)&&Number.isFinite(x?.alsa_rx_frames)&&
      counters.every(k=>Number.isFinite(x?.tx_counts?.[k]));
   if(!valid(a)){last=null;quality('Misure audio incomplete','','idle');return}
   if(!valid(prev)||counters.some(k=>c[k]<prev.tx_counts[k])||
      a.alsa_tx_frames<prev.alsa_tx_frames||a.alsa_rx_frames<prev.alsa_rx_frames){
      quality('Misurazione in corso','','idle');return
   }
   const delta=k=>Math.max(0,(c[k]||0)-(prev.tx_counts[k]||0));
   const drop=delta('overflow')+delta('catchup')+delta('expired'),empty=delta('empty');
   const tx=a.alsa_tx_frames===prev.alsa_tx_frames,rx=a.alsa_rx_frames===prev.alsa_rx_frames;
   const blocked=tx&&rx?'Audio fermo in entrambe le direzioni':tx?'Invio audio fermo':rx?'Ricezione audio ferma':'';
   const fraction=(drop+empty)/Math.max(1,delta('delivered')+drop+empty);
   const severity=blocked||fraction>.08?'bad':fraction>.02?'warn':'good';
   quality(blocked|| (severity==='bad'?'Audio discontinuo':severity==='warn'?'Qualche interruzione':'Flusso regolare'),
     'Coda mic '+measure(a.tx_queue_ms,'ms')+' · '+drop+' scarti · '+empty+' blocchi mancanti nell’ultimo intervallo',severity);
  }catch{if(id===token){last=null;quality('Misure audio non disponibili','','idle')}}
  finally{checking=false}
 };
 document.addEventListener('visibilitychange',()=>{if(!document.hidden){window.refreshUnread();window.extraView(activeView)}});
 setInterval(()=>{
  if(document.hidden)return;
  window.refreshUnread();
  if(activeView==='connection')day();
  if(activeView==='diagnostics'&&Date.now()-checkTime>=30000)check();
 },15000);
 window.refreshUnread();window.extraView(activeView);window.renderInternet(state.speed?.result||state.speedHistory?.[0]||{});
})();
