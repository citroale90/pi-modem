'use strict';
(()=>{
 const btn=$('#sqmSwitch'),raw=$('#rawSpeed');
 let current={},reading=false,pending=false,revision=0;
 function display(d){
  current=d;
  const on=d.mode==='active',busy=!!state.speed?.running||startingTest||pending||d.mode==='bypass';
  const free=on&&d.rates?.[0]===null;
  const text=(key,v)=>$('#sqm'+key).textContent=v;
  const names={active:'attivo',off:'disattivato',waiting:'in attesa della rete',bypass:'in pausa per la prova',error:'ripristino in corso',unavailable:'non disponibile'};
  text('Label','CAKE · '+(names[d.mode]||'non disponibile')+(on&&d.down_mode==='autorate'?' · Download dinamico':'')+(d.iface?' · '+d.iface:'')+(d.call?' · chiamata in corso':''));
  btn.setAttribute('aria-checked',String(!!d.enabled));
  btn.disabled=!PDM.actions||!d.ok||!d.master||busy;
  btn.textContent=!d.ok?'Non disponibile':!d.master?'Disabilitato da .env':d.enabled?'Disattiva CAKE':'Attiva CAKE';
  raw.disabled=!PDM.actions||!on||busy;
  if(raw.disabled&&!startingTest)raw.checked=false;
  for(const [i,name] of ['Down','Up'].entries()){
   text(name,on&&d.rates?.[i]===null?'Senza limite':on?measure(d.rates?.[i],'Mbps'):'—');
   text(name+'Note',on?'Traffico '+measure(d.traffic?.[i],'Mbps'):'Limite non attivo');
  }
  text('Delay',on?measure(d.delay,'ms'):'—');
  $('#sqmDelay').classList.toggle('high',on&&d.delay>d.target);
  text('Goal',d.target?'Soglia +'+d.target+' ms':'—');
  const pair=v=>v?.map(x=>fmt(x)).join(' / ')+' ms';
  text('Pings',on&&d.ping?pair(d.ping):'—');
  text('Base',on&&d.base?'Base '+pair(d.base):'');
  // Non rappresentare un limite assente come velocità nulla.
  const a=d.trace||[];
  const fields=[1,2];
  text('ChartLabel','Traffico effettivo · Mbps');
  $('.sqm-track').hidden=a.length<2;
  if(a.length>=2)draw($('#sqmChart'),fields.map(i=>({values:a.map(x=>x[i])})),{min:0,max:Math.max(1,Math.ceil(Math.max(...a.map(x=>Math.max(...fields.map(i=>x[i])))))),showScale:true,unit:'Mbps',pad:16});
  const note=on?(d.missing?'Misure parziali · adattamento sospeso. ':d.up_mode==='full'?'Upload libero · CAKE separa i flussi. '+(free?'Download libero. ':d.call?'Protezione chiamata sul download. ':'Download regolato per il ritardo. '):'Gestione adattiva. ')+
   (d.queues?'Scarti CAKE dall’attivazione '+(free?'':'↓ '+fmt(d.queues[0].drops,0)+' · ')+'↑ '+fmt(d.queues[1].drops,0):''):
   d.mode==='bypass'?'Riattivazione a fine prova o entro '+d.remaining+' s.':
   d.mode==='error'?'Controllo della rete in corso. Nuovo tentativo automatico.':
   !d.ok?'Il controllo SQM non risponde.':d.mode==='off'?'La linea usa le code di sistema.':'In attesa dell’interfaccia cellulare.';
  const adjusted=on&&d.down_rebased&&!free&&!d.missing;
  text('Note',adjusted?'Limite ricalcolato sul download recente. '+note:note);
  showQuality(d,a);
 }
 async function refresh(){
  if(reading||pending||activeView!=='connection'||document.hidden)return;
  reading=true;const id=revision;
  try{const [data,quality]=await Promise.all([get('/api/sqm'),get('/api/sqm/quality').catch(()=>({}))]);if(!pending&&id===revision)display({...data,quality})}
  catch{if(!pending&&id===revision)display({mode:'unavailable'})}
  finally{reading=false}
 }
 btn.onclick=async()=>{
  if(pending||btn.disabled)return;
  pending=true;revision++;btn.disabled=true;
  try{
   await post('/api/sqm/'+(current.enabled?'off':'on'));
  }catch(e){toast(e.message,true)}
  finally{pending=false;refresh()}
 };
 const names={adaptive:'Adaptive',b3:'B3 + n78',b7:'B7 + n78',multi:'B1 + B3 + B7 + n78',other:'Altro profilo',auto:'Automatico',off:'Disattivato'};
 const reasons={adaptive:'Vantaggio storico',verifica:'Prova temporanea',ripristino:'Ritorno al profilo precedente',avvio:'Prima lettura',preferenza:'Preferenza ripristinata',degrado:'Ritardo persistente',connettivita:'Linea assente','assenza-n78':'Perdita di n78',policy:'Configurazione',esterno:'Cambio osservato'};
 const label=(id,value)=>$('#'+id).textContent=value;
 const tick=t=>new Date(t*1000).toLocaleTimeString('it-IT',{hour:'2-digit',minute:'2-digit'});
 const value=(n,unit='')=>Number.isFinite(n)?fmt(n,1)+unit:'—';
 let historyKey='',lastRead=0;
 let sessionKey='';
 function showSession(q){
  const panel=$('#sessionPanel');
  panel.hidden=!q.session&&!q.cells&&!q.renewals;
  if(panel.hidden)return;
  const data=q.active?q.session||{}:{};
  const states={normal:'Regolare',watch:'Da osservare',degraded:'Degrado persistente'};
  const date=t=>new Date(t*1000).toLocaleString('it-IT',{day:'2-digit',month:'2-digit',hour:'2-digit',minute:'2-digit'});
  label('sessionState',states[data.state]||'Misure in corso');
  $('#sessionState').className='badge '+({normal:'good',watch:'warn',degraded:'bad'}[data.state]||'');
  label('sessionMetrics',['5G SINR '+value(data.snr,' dB'),'Ping a riposo '+value(data.idle,' ms'),'Picco ↓ '+value(data.peak,' Mbps')].join(' · '));
  label('sessionNote',[(data.windows??0)+'/3 finestre critiche in 15 minuti',
   data.baseline?'Ping abituale '+value(data.baseline,' ms'):'',
   data.reference?'P95 ↓ migliore in 24 ore '+value(data.reference,' Mbps'):'',
   q.last_degraded?'Ultimo degrado '+date(q.last_degraded):'',
   'Solo monitoraggio'].filter(Boolean).join(' · '));
  const key=JSON.stringify([q.cells,q.renewals,q.history_error]);
  if(key===sessionKey)return;
  sessionKey=key;
  function rows(selector,list,fields){
   const box=$(selector);box.replaceChildren();
   if(!list?.length)box.textContent=q.history_error?'Storico non disponibile':'Nessun evento registrato';
   for(const item of list||[]){
    const row=document.createElement('div');row.className='q-hour';
    for(const [title,content] of fields(item)){
     const part=document.createElement('span'),head=document.createElement('small'),num=document.createElement('b');
     head.textContent=title;num.textContent=content;part.append(head,num);row.append(part);
    }
    box.append(row);
   }
  }
  rows('#sessionGaps',q.renewals,r=>{
   const pair=k=>value(r.before[k])+' → '+value(r.after[k]);
   return [[date(r.end),value(r.end-r.start,' s')],['Ping a riposo · ms',pair('idle')],['SINR · dB',pair('sinr')],
           ['Picco ↓ · Mbps',pair('peak')],[r.pending?'In corso':'Campioni',pair('n')]];
  });
  rows('#sessionCells',q.cells,r=>{
   const id=(c,p)=>[c??'—','PCI '+(p??'—')].join(' · ');
   const channel=(n,m)=>[n??'—',value(m,' MHz')].join(' · ');
   return [[date(r.start),date(r.end)],['LTE · '+(r.lte_band||'—'),id(r.lte_id,r.lte_pci)],
     ['EARFCN',channel(r.earfcn,r.lte_mhz)],['5G · '+(r.nr_band||'—'),id(r.nr_id,r.nr_pci)],['NR-ARFCN',channel(r.arfcn,r.nr_mhz)]];
  });
 }
 function showBands(q,fresh){
  const panel=$('#bandChoice');
  panel.hidden=!fresh||q.preferred!=='adaptive';
  if(panel.hidden)return;
  const c=q.comparison||{},state=q.adaptive||{};
  const notes={measure:'Speedtest automatico',history:'Vantaggio storico',compare:'Prova temporanea',
   observe:'Verifica delle prestazioni',kept:'Vantaggio confermato',revert:'Ritorno al profilo precedente',
   restored:'Profilo precedente ripristinato',incomplete:'Misura incompleta',sampled:'Misura acquisita',
   external:'Cambio osservato'};
  const reasons={observe:'Solo monitoraggio',sqm:'SQM non attivo',storage:'Storico non disponibile',
   phone:'Chiamata in corso',interactive:'Sessione interattiva',relay:'Verifica del traffico relay',
   stale:'Misure non aggiornate',ddns:'DDNS non sincronizzato',busy:'Operazione in corso',
   traffic:'Attesa di 30 secondi a linea libera',check:'Verifica delle condizioni radio',
   cooldown:'Attesa di stabilizzazione',budget:'Limite giornaliero dei cambi',daily:'Prova giornaliera già prenotata',
   slot:'Attesa della prossima fascia',history:'Storico insufficiente',gain:'Vantaggio insufficiente'};
  const localSSH=q.remote===true && q.remote_reason==='lan_ssh' && !q.call;
  const hold=localSSH && q.hold==='interactive'?'SSH locale · Avvio e cambio banda in attesa':
   reasons[q.hold]||(!q.enabled?'Solo monitoraggio':q.call?'Chiamata in corso':q.remote?'Sessione interattiva':'');
  const date=s=>s.split('-').reverse().join('/');
  const week=state.learn_until ? [
   state.learn_day?'Apprendimento · giorno '+state.learn_day+'/7':'Apprendimento dal '+date(state.learn_from),
   '09:00–10:00 e 21:00–22:00',
   'Una coppia ogni 24 ore dal '+date(state.learn_until)
  ]:[];
  label('bandPolicy',[( {pair:'Prova a coppie',active:'Solo profilo attivo',off:'Solo storico'} )[q.trials],...week,
   q.manual_count!=null?'Test manuali validi · '+q.manual_count:'',
   q.remote_reason==='keepalive'?'Relay inattivo':'',
   localSSH?'SSH locale · Le misure già avviate proseguono':'',
   state.next_test&&q.trials!=='off'?'Prossima prova possibile · '+(state.next_local||tick(state.next_test)):''].filter(Boolean).join(' · '));
  const why=notes[state.why]||(Object.keys(c.profiles||{}).length<2?'Raccolta dei dati':'Profilo mantenuto');
  label('bandReason',[why,state.at?tick(state.at):'',hold].filter(Boolean).join(' · '));
  const stop=state.last_stop;
  const stops={
   phone:'Chiamata rilevata',
   phonecheck:'Telefonia non verificabile',
   remote:'Sessione remota rilevata',
   relay:'Attività sul relay',
   visibility:'Sessioni non verificabili',
   stale:'Misure scadute',
   sqm:'Regolazione non attiva',
   profile:'Profilo cambiato',
   policy:'Modalità cambiata',
   bytes:'Limite di traffico raggiunto',
   time:'Tempo massimo raggiunto',
   counter:'Contatori non validi',
   server:'Server diverso',
   metrics:'Risultato non valido',
   expired:'Finestra scaduta',
   start:'Avvio non consentito',
   cli:'Errore di misurazione'
  };
  const stopped=stop && stops[stop.code] && names[stop.profile] && stop.t;
  $('#bandStop').hidden=!stopped;
  label('bandStop',stopped?['Ultima prova interrotta',new Date(stop.t*1000).toLocaleDateString('it-IT'),
    tick(stop.t),names[stop.profile],stops[stop.code]].join(' · '):'');
  const pair=[state.previous,state.target].filter(p=>names[p]&&Number.isFinite(state.points?.[p]));
  label('bandPair',pair.length===2?'Ultimo confronto · '+pair.map(p=>names[p]+' '+value(state.points[p])).join(' / '):'');
  const box=$('#bandScores');
  box.replaceChildren();
  for(const p of ['b7','multi','b3']){
   const stat=c.profiles?.[p]||{},row=document.createElement('div');
   row.className='q-hour';
   const cells=[[p===q.profile?'Profilo attivo':'Profilo', names[p]],
    ['Punteggio',Number.isFinite(stat.score)?value(stat.score)+' / 100':'—'],
    ['↓ / ↑ Mbps',value(stat.rate)+' / '+value(stat.upload)],
    ['Latenza',value(stat.rtt,' ms')],['Giorni validi',String(c.days?.[p]??stat.days??0)]];
   for(const [title,v] of cells){
    const part=document.createElement('span'),k=document.createElement('small'),n=document.createElement('b');
    k.textContent=title;n.textContent=v;part.append(k,n);row.append(part);
   }
   box.append(row);
  }
 }
 function showQuality(d,a){
  const q=d.quality||{},fresh=q.ok&&q.active&&q.observed>0&&Math.abs(Date.now()/1000-q.observed)<360;
  showSession(q);
  showBands(q,fresh);
  if(d.ok)lastRead=Date.now();
  label('qpPreferred',fresh?names[q.preferred?.replace(/^prefer_(b[37])_n78$/,'$1')]||'—':'—');
  label('qpBands',fresh?names[q.profile]||'—':'—');
  label('qpChange',fresh&&q.changed?(reasons[q.reason]||'Rilevato')+' · '+new Date(1000*q.changed).toLocaleString('it-IT',{day:'2-digit',month:'2-digit',hour:'2-digit',minute:'2-digit'}):'In attesa di una lettura valida');
  label('qpStatus',fresh?[(q.slow?'Ritardo persistente':q.enabled?'Controllo degrado attivo':'Controllo degrado spento'),q.ddns==='sync'?'DDNS locale coerente':q.ddns==='pending'?'DDNS in aggiornamento':'DDNS non verificato',q.remote?'Sessione interattiva':'',q.storage===false?'Storico non salvato':''].filter(Boolean).join(' · '):'Dati di self-healing non disponibili');
  const lines=['dl','ul'].map(k=>a.map(x=>x[6]===k?x[7]:null));
  $('#qDelayBox').hidden=a.length<2;
  if(a.length>=2){
   draw($('#qDelay'),lines.map(values=>({values})),{min:0,max:Math.max(4,Math.ceil(Math.max(...lines.flat().filter(Number.isFinite)))),showScale:true,unit:'ms',pad:16});
   label('qSummary',lines.map((l,i)=>(i?'↑ ':'↓ ')+value(Math.max(...l.filter(Number.isFinite)),' ms')).join(' · ')+' di picco · RTT minore tra le sonde'+(q.learned?' · Riferimento orario ↓ '+value(q.learned,' Mbps'):''));
  }
  if(q.comparison?.suggested && fresh && names[q.comparison.suggested])$('#qpStatus').textContent+=' · Profilo suggerito '+names[q.comparison.suggested];
  const key=JSON.stringify(q.history||[]);
  if(historyKey===key)return;
  historyKey=key;
  const list=$('#qHours');list.replaceChildren();
  if(!q.history?.length)list.textContent='In attesa di misure';
  for(const x of q.history||[]){
   const row=document.createElement('div');row.className='q-hour';
   for(const [k,v] of [[tick(x.t)+(x.partial?' · parziale':''),names[x.p]||'—'],['Mbps ↓ / ↑',value(x.down)+' / '+value(x.up)],['Riposo',value(x.idle)],['P95 ↓',value(x.dl)],['P95 ↑',value(x.ul)]]){
    const part=document.createElement('span'),title=document.createElement('small'),num=document.createElement('b');
    title.textContent=k;num.textContent=v;part.append(title,num);row.append(part);
   }
   if(x.stats){
    const detail=document.createElement('details'),head=document.createElement('summary');
    head.textContent='Dettagli · mediana e P99';detail.className='q-percentiles';detail.append(head);
    for(const [id,title] of [['dl','Ritardo ↓'],['ul','Ritardo ↑'],['idle','A riposo'],['down','Mbps ↓'],['up','Mbps ↑']]){
     const v=x.stats[id];if(!v?.n)continue;
     const line=document.createElement('p');
     line.textContent=title+' · '+v.n+' misure · P50 '+value(v.p50)+' · P95 '+value(v.p95)+' · P99 '+value(v.p99)+' · Picco '+value(v.peak);
     detail.append(line);
    }
    list.append(row,detail);continue;
   }
   list.append(row);
  }
 }
 const storage='pi-modem.positions.v1',angles=['0','15','30','45'];
 let positions={},trial=null;
 try{const saved=JSON.parse(localStorage.getItem(storage));if(saved&&typeof saved==='object')positions=saved}catch{}
 function renderAngles(){
  const list=$('#qaRows');list.replaceChildren();
  for(const a of angles){
   const rec=positions[a];if(!Array.isArray(rec))continue;
   const box=document.createElement('section');box.className='rl-box';
   for(const [i,t] of rec.entries()){
    const el=document.createElement(i?'span':'b');if(i)el.className='hint';
    el.textContent=String(t);box.append(el);
   }
   list.append(box);
  }
  $$('#qaButtons button').forEach(b=>b.disabled=!!trial);
 }
 function finish(cancel){
  const t=trial;if(!t)return;
  clearInterval(t.timer);trial=null;
  const med=vs=>{vs=vs.filter(Number.isFinite).sort((a,b)=>a-b);return vs.length?(vs[(vs.length-1)>>1]+vs[vs.length>>1])/2:null};
  if(cancel||t.rows.length<5||t.channels.size!==1){
   label('qaNote',cancel?'Misura annullata':'Letture insufficienti o canale cambiato. Ripeti la misura su un solo canale.');
  }else{
   const total=t.blocks.reduce((a,b)=>a+b,0);
   positions[t.angle]=[t.angle+'° · '+tick(Date.now()/1000)+' · NR '+[...t.channels][0],
    'SNR '+value(med(t.rows.map(x=>x.snr)),' dB')+' · Scarto '+value(med(t.rows.map(x=>Math.max(...x.rx)-Math.min(...x.rx))),' dB'),
    'RX 0–3 · '+[0,1,2,3].map(i=>value(med(t.rows.map(x=>x.rx[i])))).join(' / ')+' dBm',
    total?'Layer 1–4 · '+t.blocks.map(n=>value(100*n/total,'%')).join(' / '):'Layer non disponibili',
    'Traffico mediano ↓ '+value(med(t.loads),' Mbps')];
   try{localStorage.setItem(storage,JSON.stringify(positions));label('qaNote','Misura salvata nel browser')}catch{label('qaNote','Salvataggio locale non disponibile')}
  }
  renderAngles();
 }
 document.addEventListener('radio-reading',({detail:x})=>{
  if(!trial||x.limited||x.mode==='reserved'||x.now-x.checked>6||!x.arfcn||x.rx?.length!==4||!x.rx.every(Number.isFinite))return;
  trial.channels.add(x.arfcn);
  if(x.checked!==trial.checked){trial.rows.push(x);trial.checked=x.checked}
  const s=x.sample;
  if(x.mode==='live'&&s&&s.ts>trial.ts&&x.now-s.ts<2.8&&s.channel===x.arfcn){
   trial.ts=s.ts;s.blocks.forEach((v,i)=>trial.blocks[i]+=v);
  }
  if(Date.now()-lastRead<4500&&lastRead!==trial.last&&current.traffic){trial.loads.push(current.traffic[0]);trial.last=lastRead}
 });
 $('#qaButtons').onclick=e=>{
  if(trial)return;
  if(e.target.id==='qaClear'){positions={};try{localStorage.removeItem(storage)}catch{}renderAngles();label('qaNote','');return}
  const angle=e.target.dataset.angle;if(!angles.includes(angle))return;
  const end=Date.now()+30000;
  trial={angle,rows:[],channels:new Set(),blocks:[0,0,0,0],ts:Date.now()/1000,loads:[]};
  renderAngles();label('qaNote','Misura a '+angle+'° in corso');
  trial.timer=setInterval(()=>{
   if(document.hidden||activeView!=='connection')return finish(true);
   const left=Math.ceil((end-Date.now())/1000);
   if(left<=0)return finish(false);
   label('qaNote',angle+'° · '+left+' s rimanenti');
  },500);
 };
 renderAngles();

 if(!PDM.sqm)return;
 window.updateSQM=refresh;
 document.addEventListener('click',e=>{if(e.target.closest('[data-view="connection"]'))refresh()});
 document.addEventListener('visibilitychange',refresh);
 const observer=new ResizeObserver(()=>{if(activeView==='connection'&&current.ok)display(current)});
 observer.observe($('.sqm-body'));
 setInterval(refresh,2000);refresh();
})();
