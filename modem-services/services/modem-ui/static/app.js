'use strict';
const $=s=>document.querySelector(s), $$=s=>[...document.querySelectorAll(s)];
const state={modem:null,history:[],network:null,docker:null,services:[],stats:{},security:null,securityHistory:[],system:null,speed:null,speedHistory:[],smsStatus:null,smsThreads:[],smsThread:null,smsSelected:null,smsSearchResults:null,smsLoading:false,smsLoadedAt:null,smsError:null,smsSending:false,selfHealing:null};
const esc=s=>String(s??'').replace(/[&<>"']/g,m=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[m]));
const fmt=(n,d=1)=>n==null?'—':Number(n).toLocaleString('it-IT',{maximumFractionDigits:d});
const bytes=n=>{if(n==null)return'—';let v=Number(n),u=['B','KB','MB','GB','TB'],i=0;while(v>=1024&&i<u.length-1){v/=1024;i++}return `${v.toLocaleString('it-IT',{maximumFractionDigits:i?1:0})} ${u[i]}`};
const ago=ts=>{if(!ts)return'—';const d=Math.max(0,Date.now()/1000-Number(ts));if(d<60)return`${Math.round(d)}s fa`;if(d<3600)return`${Math.round(d/60)}m fa`;if(d<86400)return`${Math.round(d/3600)}h fa`;return`${Math.round(d/86400)}g fa`};
function toast(msg,bad=false){const t=$('#toast');t.textContent=msg;t.style.borderColor=bad?'#7a3841':'#35506d';t.classList.add('show');setTimeout(()=>t.classList.remove('show'),3500)}
async function get(url){
 if(PDM.preview)return PDM.preview.read(url);
 const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),20000);try{const r=await fetch(url,{cache:'no-store',signal:controller.signal});if(!r.ok)throw new Error(`${r.status} ${r.statusText}`);return await r.json()}catch(e){if(e.name==='AbortError')throw new Error('Il servizio non risponde. Riprovo automaticamente.');throw e}finally{clearTimeout(timer)}}
async function post(url,body=null){const o={method:'POST',headers:{'x-modem-ui':'1'}};if(body!==null){o.headers['content-type']='application/json';o.body=JSON.stringify(body)}const r=await fetch(url,o);const j=await r.json().catch(()=>({}));if(!r.ok){const e=new Error(j.detail||j.error||String(r.status));e.confirmUnavailable=r.status===412&&j.confirm_unavailable===true;throw e}return j}
async function del(url){const r=await fetch(url,{method:'DELETE',headers:{'x-modem-ui':'1'}});const j=await r.json().catch(()=>({}));if(!r.ok)throw new Error(j.detail||j.error||`${r.status}`);return j}
function badge(el,status){el.className='badge '+(status==='good'?'good':status==='bad'?'bad':status==='warn'?'warn':'');}
function qualityRSRP(v){if(v==null)return 0;if(v>=-85)return 100;if(v<=-120)return 5;return Math.round((v+120)/35*95+5)}
function qualitySINR(v){if(v==null)return 0;if(v>=20)return 100;if(v<=-5)return 5;return Math.round((v+5)/25*95+5)}
function rsrpLabel(v){if(v==null)return'—';if(v>=-85)return'Eccellente';if(v>=-95)return'Buono';if(v>=-105)return'Discreto';if(v>=-115)return'Debole';return'Molto debole'}
function sinrLabel(v){if(v==null)return'—';if(v>=20)return'Eccellente';if(v>=13)return'Buono';if(v>=5)return'Discreto';if(v>=0)return'Debole';return'Critico'}
function draw(canvas,series,opts={}){
 if(!canvas||document.hidden)return;
 const r=canvas.getBoundingClientRect();
 // Un pannello nascosto misura zero: conserva il grafico finché torna visibile.
 if(!r.width||!r.height)return;
 const dpr=devicePixelRatio||1,w=r.width,h=r.height;
 canvas.width=w*dpr;canvas.height=h*dpr;const c=canvas.getContext('2d');c.scale(dpr,dpr);c.clearRect(0,0,w,h);const scalePad=opts.showScale?42:0,pad=opts.pad??18,left=pad+scalePad,right=pad;const all=series.flatMap(s=>s.values.filter(v=>Number.isFinite(v)));if(!all.length){c.fillStyle='#8f9cae';c.font='12px sans-serif';c.fillText('Dati in raccolta…',left,h/2);return}let min=opts.min??Math.min(...all),max=opts.max??Math.max(...all);if(min===max){min-=1;max+=1}c.strokeStyle='#425064';c.lineWidth=1;c.font='10px sans-serif';c.fillStyle='#a8b3c2';for(let i=0;i<5;i++){let y=pad+(h-2*pad)*i/4;c.beginPath();c.moveTo(left,y);c.lineTo(w-right,y);c.stroke();if(opts.showScale){const v=max-(max-min)*i/4;c.fillText(`${Math.round(v)}${opts.unit?' '+opts.unit:''}`,4,y+3)}}const colors=['#69aaff','#5bdbad','#f1ba64','#ab8cff','#ff707b'];series.forEach((s,si)=>{const vals=s.values;c.beginPath();c.strokeStyle=s.color||colors[si%colors.length];c.lineWidth=opts.spark?1.7:2.3;let started=false;vals.forEach((v,i)=>{if(!Number.isFinite(v)){started=false;return}const x=left+(w-left-right)*(vals.length===1?.5:i/(vals.length-1));const y=h-pad-(v-min)/(max-min)*(h-2*pad);if(started)c.lineTo(x,y);else{c.moveTo(x,y);c.lineTo(x+.5,y);started=true}});c.stroke()})}

function metricText(el,value,unit,precision=0){
 el.textContent=Number.isFinite(value)?fmt(value,precision):'—';
 if(Number.isFinite(value)){
  const small=document.createElement('small');small.textContent=unit;el.append(' ',small);
 }
}
function canvasFrame(canvas){
 const {width:w,height:h}=canvas.getBoundingClientRect();
 if(!w||!h||document.hidden)return null;
 const ratio=Math.min(3,window.devicePixelRatio||1);
 if(canvas.width!==Math.round(w*ratio)||canvas.height!==Math.round(h*ratio)){
  canvas.width=Math.round(w*ratio);canvas.height=Math.round(h*ratio);
 }
 const c=canvas.getContext('2d');c.setTransform(ratio,0,0,ratio,0,0);c.clearRect(0,0,w,h);
 const style=getComputedStyle(canvas),color=name=>style.getPropertyValue('--'+name).trim();
 return {w,h,c,color};
}
function flowPlot(canvas,values,ink){
 const f=canvasFrame(canvas);if(!f)return;
 const {w,h,c,color}=f;
 if(values.length<2)return;
 const low=Math.min(...values),high=Math.max(...values);
 const pts=values.map((v,i)=>[4+i*(w-8)/(values.length-1),high===low?h*.5:h-6-(v-low)/(high-low)*(h-12)]);
 const stroke=color(ink),fill=c.createLinearGradient(0,0,0,h);
 fill.addColorStop(0,stroke+'40');fill.addColorStop(1,stroke+'02');
 const path=new Path2D();pts.forEach(([x,y],i)=>i?path.lineTo(x,y):path.moveTo(x,y));
 c.lineJoin='round';c.lineCap='round';c.lineWidth=2;c.strokeStyle=stroke;c.stroke(path);
 const last=pts.at(-1);path.lineTo(last[0],h);path.lineTo(4,h);path.closePath();c.fillStyle=fill;c.fill(path);
 c.beginPath();c.arc(...last,3,0,2*Math.PI);c.fillStyle=stroke;c.fill();
}
const trendPlot=(()=>{
 let metric='rsrp',cursor=null,rows=[],scale;
 const canvas=$('#signalChart'),tip=$('#tipAt'),range=$('#trendRange'),slider=$('#pointAt');
 const names=['LTE','5G'];
 const hour=t=>new Date(t*1000).toLocaleTimeString('it-IT',{hour:'2-digit',minute:'2-digit'});
 function paint(){
  const f=canvasFrame(canvas);if(!f)return;
  const {w,h,c,color}=f,now=state.history.at(-1)?.ts||Date.now()/1000;
  rows=state.history.filter(r=>r.ts>=now-Number(range.value));
  slider.max=String(Math.max(0,rows.length-1));slider.disabled=rows.length<2;
  const unit=metric==='rsrp'?'dBm':'dB',fields=['lte_'+metric,'nr_'+metric];
  const values=rows.flatMap(r=>fields.map(k=>r[k])).filter(Number.isFinite);
  const from=rows[0]?.ts||now,left=42,right=w-15,top=12,bottom=h-27;
  const x=t=>now===from?(left+right)/2:left+(t-from)/(now-from)*(right-left);
  const step=Math.max(2,Math.ceil((Math.max(...values)-Math.min(...values)+2)/4));
  const lo=values.length?Math.floor((Math.min(...values)+Math.max(...values))*.5-2*step):0;
  const y=v=>bottom-(v-lo)/(step*4)*(bottom-top);
  c.textAlign='left';c.lineWidth=1;c.font='12px system-ui, sans-serif';c.textBaseline='middle';c.fillStyle=color('muted');
  if(!values.length){
   c.fillText('In attesa di misure radio',4,h/2);tip.hidden=true;slider.disabled=true;return;
  }
  for(let i=0;i<5;i++){
   const tick=lo+i*step;
   c.fillText(String(tick),1,y(tick));c.strokeStyle=color('line2');
   c.beginPath();c.moveTo(left,y(tick));c.lineTo(right,y(tick));c.stroke();
  }
  const short=now-from<180,n=short?1:w<410?3:5;
  for(let i=0;i<n;i++){
   const t=n===1?now:from+(now-from)*i/(n-1);
   c.textAlign=n===1?'right':i===0?'left':i===n-1?'right':'center';
   c.fillText(hour(t),n===1?right:x(t),h-9);
  }
  const colors=[color('blue'),color('green')];
  for(const [i,k] of fields.entries()){
   c.lineWidth=2.2;c.strokeStyle=colors[i];c.lineJoin='round';c.lineCap='round';
   let previous;
   c.beginPath();
   for(const p of rows){
    if(!Number.isFinite(p[k])){previous=null;continue}
    const px=x(p.ts),py=y(p[k]);
    if(previous&&p.ts-previous.ts<15)c.lineTo(px,py);
    else{c.moveTo(px,py);c.lineTo(px+.2,py)}
    previous=p;
   }
   c.stroke();
   if(previous){c.beginPath();c.fillStyle=colors[i];c.arc(x(previous.ts),y(previous[k]),3.4,0,2*Math.PI);c.fill()}
  }
  scale={left,right,from,now};
  const idx=cursor==null?rows.length-1:rows.findIndex(r=>r.ts>=cursor);
  const p=rows[idx]||rows.at(-1);
  slider.value=String(idx<0?rows.length-1:idx);
  const desc=new Date(p.ts*1000).toLocaleTimeString('it-IT')+' · '+fields.map((k,i)=>names[i]+' '+measure(p[k],unit)).join(' · ');
  slider.setAttribute('aria-valuetext',desc);
  canvas.setAttribute('aria-label',(metric==='rsrp'?'RSRP':'SINR')+' in '+unit+' · '+hour(from)+' – '+hour(now));
  tip.hidden=cursor==null;
  if(cursor!=null){
   c.beginPath();c.moveTo(x(p.ts),top);c.lineTo(x(p.ts),bottom);c.strokeStyle=color('muted');c.lineWidth=1;c.stroke();
   tip.textContent=desc;tip.style.left=Math.max(0,Math.min(w-tip.offsetWidth,x(p.ts)-tip.offsetWidth/2))+'px';
  }
 }
 function hit(e){
  if(slider.disabled||!scale||!rows.length)return;
  const {left,right,from,now}=scale;
  const t=from+Math.min(1,Math.max(0,(e.clientX-canvas.getBoundingClientRect().left-left)/(right-left)))*(now-from);
  cursor=rows.reduce((a,b)=>Math.abs(a.ts-t)<Math.abs(b.ts-t)?a:b).ts;paint();
 }
 function release(){cursor=null;paint()}
 slider.addEventListener('pointermove',hit);
 slider.addEventListener('pointerdown',hit);
 slider.addEventListener('pointerleave',e=>{if(e.pointerType==='mouse')release()});
 slider.addEventListener('input',()=>{cursor=rows[Number(slider.value)]?.ts??null;paint()});
 slider.addEventListener('keydown',e=>{if(e.key==='Escape')release()});
 slider.addEventListener('blur',release);
 range.addEventListener('change',release);
 for(const btn of $$('[data-metric]'))btn.onclick=()=>{
  metric=btn.dataset.metric;
  for(const b of $$('[data-metric]'))b.setAttribute('aria-pressed',String(b===btn));
  release();
 };
 for(const btn of $$('[data-go]'))btn.onclick=()=>$('#nav [data-view="'+btn.dataset.go+'"]').click();
 return paint;
})();

function barRows(el, rows, metric = 'count', sourceGroup = '') {
  const max = Math.max(1, ...rows.map(row => Number(row[metric] || 0)));
  el.innerHTML = rows.map(row => {
    const name = esc(row.name || row.origin);
    const count = Number(row[metric] || 0);
    const contents = `<span class="name" title="${name}">${name}</span>
      <span class="bartrack"><span style="width:${Math.max(2, count / max * 100)}%"></span></span>
      <b>${fmt(count, 0)}</b>`;
    if (!sourceGroup) return `<div class="barrow">${contents}</div>`;
    return `<button type="button" class="barrow source-group-row" data-source-group="${sourceGroup}" value="${name}"
      aria-label="${name}, ${fmt(count, 0)} alert. Mostra sorgenti">${contents}</button>`;
  }).join('') || '<div class="sub">Nessun dato</div>';
}
function flag(cc){cc=String(cc||'').trim().toUpperCase();if(!/^[A-Z]{2}$/.test(cc))return '🌐';return String.fromCodePoint(...[...cc].map(c=>127397+c.charCodeAt(0)))}
function localDate(v){if(!v)return '—';const d=new Date(v);return Number.isNaN(d.getTime())?String(v):d.toLocaleString('it-IT',{day:'2-digit',month:'2-digit',hour:'2-digit',minute:'2-digit',second:'2-digit'})}
function countryLabel(cc){cc=String(cc||'').trim().toUpperCase();if(!/^[A-Z]{2}$/.test(cc))return'N/D';try{const dn=new Intl.DisplayNames(['it'],{type:'region'});return`${dn.of(cc)} (${cc})`}catch{return cc}}
function renderMiniActivity(el,rows){if(!el)return;rows=Array.isArray(rows)?rows:[];const max=Math.max(1,...rows.map(x=>Number(x.count||0)));el.innerHTML=rows.map((x,i)=>{const n=Number(x.count||0),h=n?Math.max(8,n/max*100):3;return`<span class="mini-activity-col" style="height:${h}%" title="${esc(x.label)} · ${n} alert"></span>`}).join('')||'<span class="sub">Nessun alert</span>'}
function renderActivity(rows){const el=$('#securityActivity');if(!el)return;rows=Array.isArray(rows)?rows:[];const max=Math.max(1,...rows.map(x=>Number(x.count||0))),total=rows.reduce((a,x)=>a+Number(x.count||0),0),peak=Math.max(0,...rows.map(x=>Number(x.count||0)));$('#activitySummary').textContent=`${total} alert · picco ${peak}/h`;el.innerHTML=rows.map((x,i)=>{const n=Number(x.count||0),h=n?Math.max(3,n/max*100):1,label=(i%4===0||i===rows.length-1)?String(x.label||'').replace(':00',''):'';return `<div class="activity-col" title="${esc(x.label)} · ${n} alert"><div class="activity-bar-wrap"><span class="activity-count">${n}</span><span class="activity-bar" style="height:${h}%"></span></div><span class="activity-hour">${esc(label)}</span></div>`}).join('')||'<div class="sub">Nessun evento nelle ultime 24 ore</div>'}
function showBars(r){
 const readings=[['lte','LTE',r.lte.rsrp],['nr5g','5G',r.nrSig.rsrp]];
 const markup=readings.map(([key,name,value])=>{
  const valid=Number.isFinite(value)&&value>=-156&&value<=-31;
  const n=valid?1+[-115,-105,-95,-85].filter(limit=>value>=limit).length:0;
  const label=name+' · '+(n?n+' su 5 · '+rsrpLabel(value)+' · '+measure(value,'dBm'):'RSRP non disponibile');
  const bars=[1,2,3,4,5].map(i=>'<i class="'+(i<=n?'lit':'')+'"></i>').join('');
  return '<span data-rat="'+key+'" role="img" aria-label="'+label+'" title="'+label+'">'+name+bars+'</span>';
 }).join('');
 for(const line of $$('.view.active .rat-bars'))if(line.innerHTML!==markup)line.innerHTML=markup;
}

function currentRadio(){
 const m=state.modem||{}, a=m.active_radio||{}, sig=m.signal||{}, cell=m.radio?.stale?{}:(m.cell||{});
 const lte=sig.lte||{}, nrSig=sig.nr5g||{};
 const nr=nrSig.rsrp!=null || (a.nr5g && lte.rsrp==null);
 const primary=nr?nrSig:lte;
 const tech=nrSig.rsrp!=null?(a.lte?'5G + LTE':'5G'):a.lte||lte.rsrp!=null?'LTE':a.nr5g?'5G segnalato':'—';
 return {lte,nrSig,tech,rsrp:primary.rsrp,sinr:primary.snr,
         label:nr?'5G':(a.lte||lte.rsrp!=null?'LTE':'—'),cell};
}
const measure=(v,u)=>Number.isFinite(v)?fmt(v)+' '+u:'—';
function showRadios(r){
 const root=$('#radioRows');
 if(!root)return;
 for(const [key,name,sig] of [['lte','LTE',r.lte],['nr5g','5G',r.nrSig]]){
  const band=r.cell[key]?.band;
  const row=root.querySelector('[data-radio="'+key+'"]');
  row.querySelector('small').textContent=band && state.modem?.active_radio?.[key]?band:'—';
  for(const [field,unit,quality] of [['rsrp','dBm',qualityRSRP],['snr','dB',qualitySINR]]){
   const el=row.querySelector('[data-field="'+field+'"]'),value=sig[field];
   el.querySelector('b').textContent=measure(value,unit);
   el.querySelector('i').style.width=quality(value)+'%';
  }
 }
}
function renderLinkEvents(m){
 const v=m.link_events||{};
 const row=(t,d)=>'<div><span>'+esc(localDate(t*1000))+'</span><b>'+esc(d)+'</b></div>';
 const gaps=(v.gaps||[]).map(([a,b])=>row(a, b-a<1?'< 1 s':fmt(b-a,1)+' s'));
 if(v.active && v.pending!=null)gaps.unshift(row(v.pending,'In corso'));
 $('#addressGaps').innerHTML=gaps.join('')||'<span class="sub">'+(v.active?'Nessun intervallo osservato':'Nessuna misura disponibile')+'</span>';
 $('#addressHint').textContent=(v.saved===false?'Salvataggio non disponibile · ':'')+(v.active?
    (v.ipv4?'IPv4 presente':'IPv4 assente')+' · eventi di rete dal '+localDate(v.since*1000)+' · anche sotto i 5 s':
    'Monitoraggio sospeso · eventuali dati precedenti');
 $('#ipChanges').innerHTML=(v.changes||[]).map(t=>row(t,'Cambio IP')).join('')||
    '<span class="sub">'+(v.watchdog?'Nessun cambio osservato':'Nessun dato disponibile')+'</span>';
 $('#ipChangeHint').textContent=(v.watchdog?'Orari rilevati dal watchdog':'Watchdog non disponibile · storico salvato')+' · il cambio IP da solo non indica una disconnessione';
}
let manualPending=false;
function renderManual(m){
 const fresh=m.ts && Math.abs(Date.now()/1000-m.ts)<15;
 const reason=manualPending||fresh&&m.action?'Operazione modem in corso':fresh&&m.monitor?.call_busy?'Chiamata in corso':fresh&&m.speed_running?'Speedtest in corso':'';
 for(const id of ['#reconnectBtn','#resetBtn'])$(id).disabled=!!reason;
 $('#manualNote').textContent=reason?reason+' · riconnessione e reset sospesi.':'Riconnessione e reset sono bloccati durante chiamate e speedtest.';
 $('#manualNote').classList.toggle('busy',!!reason);
}
function renderOutages(m){
 const box=$('#outages'),data=m.outages;
 if(!box||!data)return;
 const rows=data.events||[];
 const labels={registered:'Registrato senza dati',searching:'Ricerca rete',connecting:'Connessione',disconnecting:'Disconnessione',failed:'Errore modem',locked:'Bloccato',disabled:'Disabilitato'};
 $('#outageNote').textContent=(data.saved?'':'Salvataggio non disponibile · ')+(data.unknown?'Stato incerto · ':'')+'Due letture consecutive senza dati mobili · campionamento ogni '+data.period+' s';
 box.innerHTML=rows.map(e=>{
   const duration=Math.max(0,Math.round((e.end??m.ts)-e.start));
   const span=[duration>=3600?Math.floor(duration/3600)+' h':'',duration>=60?Math.floor(duration%3600/60)+' min':'',duration%60+' s'].filter(Boolean).join(' ');
   const end=e.end?localDate(e.end*1000):data.unknown?'Da verificare':'In corso';
   return '<div class="outage"><span>'+esc(localDate(e.start*1000))+' → '+esc(end)+'</span><span>'+esc(labels[e.state]||'Dati mobili assenti')+'</span><b>'+esc(span)+(e.gap?' · stima':'')+'</b></div>';
 }).join('')||'<div class="sub">Nessuna disconnessione mobile confermata</div>';
}
function radioCellLabel(cell,technology){
 const c=cell||{},fields=[];
 if(c.band!=null)fields.push('banda '+c.band);
 if(c.pci!=null)fields.push('PCI '+c.pci);
 if(c.cell_id!=null)fields.push('ID '+c.cell_id);
 if(c.tac!=null)fields.push('TAC '+c.tac);
 if(c.earfcn!=null)fields.push('EARFCN '+c.earfcn);
 if(c.arfcn!=null)fields.push('ARFCN '+c.arfcn);
 if(!fields.length)return 'Non esposta dal modem';
 if(technology==='nr5g'&&c.cell_id==null&&c.pci==null)fields.push('ID e PCI non esposti');
 return fields.join(' · ');
}
function radioSourceLabel(radio){
 if(radio?.source==='demo')return 'Simulazione locale';
 if(!radio?.updated_at)return radio?.error?'Lettura temporaneamente non disponibile':'In attesa di lettura';
 const age=Math.max(0,Math.round(Date.now()/1000-radio.updated_at));
 return (radio.source==='qmi'?'QMI condiviso':'Modem')+' · '+(age<2?'appena aggiornata':age+' s fa')+(radio.stale?' · ultimo dato disponibile':'');
}
function renderModem(){
 if(document.hidden||!['connection','overview'].includes(activeView))return;
 const m=state.modem||{},st=m.status||{},sig=m.signal||{},r=currentRadio(),connected=st.state==='connected';
 const hist=state.history||[],lte=r.lte,nr=r.nrSig,cell=r.cell,lc=cell.lte||{},nc=cell.nr5g||{};
 const tech=Array.isArray(st.access_tech)?st.access_tech.join(', '):(st.access_tech||'—');
 $('#ovModem').textContent=connected?r.tech:'Rete mobile';
 $('#netState').textContent=connected?'Online':({registered:'Registrato',connecting:'Connessione',searching:'Ricerca',disconnected:'Offline',disabled:'Disattivato',failed:'Errore'})[st.state]||'In attesa';
 $('#netState').classList.toggle('on',connected);
 $('#ovModemSub').textContent=st.operator||'—';
 showBars(r);renderMonitor(m);
 if(activeView==='overview')showRadios(r);
 else{renderOutages(m);renderLinkEvents(m);renderManual(m)}
 for(const [key,signal] of [['LTE',r.lte],['5G',r.nrSig]]){
  const meter=$('#meter'+key),arc=meter.querySelector('.arc');
  const v=signal.rsrp,valid=Number.isFinite(v)&&v>=-156&&v<=-31;
  // Stessa scala RSRP per entrambi gli indicatori e per la scheda Segnale radio.
  const amount=valid?qualityRSRP(v):0;
  arc.setAttribute('stroke-dasharray',amount+' 110');
  arc.setAttribute('visibility',valid?'visible':'hidden');
  meter.classList.toggle('emptySignal',!valid);
  const value=valid?fmt(v,1):'—';
  meter.querySelector('b').textContent=value;
  meter.querySelector('small').textContent=valid?'dBm':'N/D';
  meter.querySelector('.sinr').textContent='SINR '+measure(signal.snr,'dB');
  meter.title=key+' · RSRP '+(valid?measure(v,'dBm')+' · '+rsrpLabel(v):'non disponibile');
 }
 $('.meters').classList.toggle('longValue',$$('.meters .reading b').some(e=>e.textContent.length>5));
 $('#ovSignalSub').textContent=connected&&Number.isFinite(st.signal_quality)?'Qualità modem '+fmt(st.signal_quality,0)+'%':'';
 if(activeView==='overview'){trendPlot();return}
 if($('#modemState')){$('#modemState').textContent=connected?'ONLINE':(st.state||'sconosciuto');badge($('#modemState'),connected?'good':'warn')}
 if($('#radioBadge')){$('#radioBadge').textContent=r.tech;badge($('#radioBadge'),connected?'good':'warn')}
 if($('#connRadioBadge')){$('#connRadioBadge').textContent=r.tech;badge($('#connRadioBadge'),connected?'good':'warn')}
 if($('#connTech'))$('#connTech').textContent=r.tech;
 if($('#connOperator'))$('#connOperator').textContent=`${st.operator||'—'} · ${st.registration||'—'} · APN ${st.apn||'—'}`;
 if($('#connQuality'))$('#connQuality').textContent=st.signal_quality!=null?`${fmt(st.signal_quality,0)}%`:'—';
 if($('#connRadioSummary'))$('#connRadioSummary').textContent=`LTE ${measure(lte.rsrp,'dBm')} · 5G ${measure(nr.rsrp,'dBm')}`;
 if($('#radioMetrics'))$('#radioMetrics').innerHTML=[
  ['LTE RSRP',lte.rsrp,'dBm',rsrpLabel(lte.rsrp),qualityRSRP(lte.rsrp)],['LTE RSRQ',lte.rsrq,'dB','qualità',null],['LTE SINR',lte.snr,'dB',sinrLabel(lte.snr),qualitySINR(lte.snr)],
  ['5G RSRP',nr.rsrp,'dBm',rsrpLabel(nr.rsrp),qualityRSRP(nr.rsrp)],['5G RSRQ',nr.rsrq,'dB','qualità',null],['5G SINR',nr.snr,'dB',sinrLabel(nr.snr),qualitySINR(nr.snr)]
 ].map(([k,v,u,l,q])=>`<div class="radio-metric"><small>${k}</small><b>${v==null?'—':fmt(v)+' '+u}</b><span>${esc(l)}</span>${q==null?'':`<div class="quality"><i style="width:${q}%"></i></div>`}</div>`).join('');
 if($('#modemRsrpChart'))draw($('#modemRsrpChart'),[{values:hist.map(x=>x.lte_rsrp)},{values:hist.map(x=>x.nr_rsrp)}],{min:-125,max:-65,showScale:true,unit:'dBm'});
 if($('#modemSnrChart'))draw($('#modemSnrChart'),[{values:hist.map(x=>x.lte_snr)},{values:hist.map(x=>x.nr_snr)}],{min:-10,max:30,showScale:true,unit:'dB'});
 const bands=Array.isArray(st.bands)?st.bands.join(', '):(st.bands||'—');
 if($('#modemDetails'))$('#modemDetails').innerHTML=[['Operatore',st.operator],['ID operatore',st.operator_code],['Registrazione',st.registration],['Packet service',st.packet_service],['Tecnologia',tech],['APN',st.apn],['Modalità',typeof st.modes==='object'?JSON.stringify(st.modes):st.modes],['Bande abilitate',bands],['Cella LTE',radioCellLabel(lc,'lte')],['Cella 5G',radioCellLabel(nc,'nr5g')],['Lettura cella',radioSourceLabel(m.radio)],['Primary port',st.primary_port],['Porte',(st.ports||[]).join(' · ')],['Driver',(st.drivers||[]).join(', ')],['Plugin',st.plugin],['Produttore',st.manufacturer],['Modello',st.model??'Non dichiarato dal firmware'],['Identificazione',st.model_note],['Chipset',st.chipset],['Firmware',st.revision],['Potenza',st.power]].map(([k,v])=>`<div><small>${esc(k)}</small><b>${esc(v??'—')}</b></div>`).join('');
}

let dockerSort={key:"name",dir:1};
// Podman esprime il tempo CPU in percentuale di un core. Qui il 100% è l'intero modem.
function cpuShare(value){
 const cores=state.system?.cpu_count;
 return Number.isInteger(cores)&&cores>0&&Number.isFinite(value)&&value>=0?value/cores:null;
}
function cpuLabel(share,total=false){
 if(share==null)return '—';
 if(share>0&&share<(total?1:0.1))return total?'<1%':'<0,1%';
 return fmt(share,total?0:1)+'%';
}
function cpuSummary(services,stats){
 const running=services.filter(s=>s.state==='running');
 const shares=running.map(s=>cpuShare(stats[s.name]?.cpu_percent));
 const node=$('#dockerCpu');
 const ready=running.length>0&&shares.every(v=>v!=null);
 node.textContent=ready?cpuLabel(shares.reduce((a,b)=>a+b,0),true):'—';
 node.title=ready?'Quota della CPU del modem usata dai container monitorati su '+state.system.cpu_count+' core':'Misura CPU incompleta';
}
function displayStats(stats){
 if(!stats)return stats;
 const {cpu_percent,...other}=stats;
 return {cpu_percent_host:cpuShare(cpu_percent)==null?null:Number(cpuShare(cpu_percent).toFixed(3)),cpu_percent_per_core:cpu_percent,...other};
}
function serviceIssue(s){
 return !s.present||s.state!=='running'||s.health==='unhealthy';
}
function serviceReady(s){
 return !serviceIssue(s)&&s.health!=='starting';
}
function serviceSummary(ss){
 const run=ss.filter(s=>s.state==='running').length;
 const prob=ss.filter(serviceIssue).length;
 const ready=ss.filter(serviceReady).length;
 const starting=ss.filter(s=>s.state==='running'&&s.health==='starting').length;
 const detail=!ss.length?'Dati non disponibili':[
  prob?(prob===1?'1 servizio da controllare':prob+' servizi da controllare'):'',
  starting?starting+' in avvio':''
 ].filter(Boolean).join(' · ')||'nessun problema rilevato';
 return {run,prob,ready,starting,detail};
}
let lastEngineAge=null;
function updateServiceList(v){
 lastEngineAge=v.available===false && Number.isFinite(v.last_ok_age)?v.last_ok_age:null;
 state.services=v.services||[];
}
function renderDocker(){
 const ss=state.services||[],{run,prob,ready,starting,detail}=serviceSummary(ss);
 $('#ovDocker').textContent=ss.length?ready+'/'+ss.length+(prob||starting?' pronti':' OK'):'N/D';
 $('#ovDockerSub').textContent=lastEngineAge==null?detail:'Ultimo elenco valido · '+lastEngineAge+' s fa';
 $('#ovDocker').closest('.summary')?.classList.toggle('alerting',Boolean(prob||starting));
 $('#dockerBar').innerHTML='<span style="width:'+(ss.length?ready/ss.length*100:0)+'%"></span>';
 const stats=state.stats||{},ram=Object.values(stats).reduce((a,x)=>a+(Number(x?.memory_bytes)||0),0);if($('#dockerRunning'))$('#dockerRunning').textContent=ss.length?run+'/'+ss.length:'—';if($('#dockerProblems'))$('#dockerProblems').textContent=ss.length?prob:'—'; cpuSummary(ss,stats);if($('#dockerRam'))$('#dockerRam').textContent=run&&ss.filter(x=>x.state==='running').every(x=>Number.isFinite(stats[x.name]?.memory_bytes))?bytes(ram):'—';
 const crit=ss.filter(s=>s.critical);
 $('#criticalServices').innerHTML=crit.map(s=>{
   const tone=serviceIssue(s)?'bad':s.health==='starting'?'warn':'good';
   return `<div class="svc"><strong><span class="led ${tone}"></span>${esc(s.metadata?.title||s.name)}</strong><small>${esc(s.status||s.state)}</small><span>${esc(s.health||s.state)}</span></div>`;
 }).join('') || '<div class="sub">Nessun servizio critico disponibile</div>';
 if(activeView==='docker')renderDockerTable()}
function renderDockerTable(){let rows=[...(state.services||[])],q=($('#dockerSearch')?.value||'').toLowerCase(),f=$('#dockerFilter')?.value||'all';rows=rows.filter(s=>!q||[s.name,s.metadata?.container,s.metadata?.title,s.metadata?.description,s.image].some(v=>String(v||'').toLowerCase().includes(q))).filter(s=>f==='all'||(f==='running'&&s.state==='running')||(f==='stopped'&&s.state!=='running')||(f==='monitored'&&(state.selfHealing?.monitored_containers||[]).includes(s.name))||(f==='autoheal'&&s.metadata?.autoheal)||(f==='problem'&&(serviceIssue(s))));const sortValue=(svc,key)=>{const st=state.stats[svc.name]||{};if(key==='name')return (svc.name||'').toLowerCase();if(key==='state')return serviceReady(svc)?0:svc.health==='unhealthy'?3:['dead','exited'].includes(svc.state)?2:1;if(key==='cpu')return cpuShare(st.cpu_percent)??-1;if(key==='ram')return Number(st.memory_bytes)||0;if(key==='network')return (Number(st.network_rx_bytes)||0)+(Number(st.network_tx_bytes)||0);return 0};rows.sort((a,b)=>{const av=sortValue(a,dockerSort.key),bv=sortValue(b,dockerSort.key);return typeof av==='string'?av.localeCompare(bv,undefined,{numeric:true,sensitivity:'base'})*dockerSort.dir:(av-bv)*dockerSort.dir});$('#dockerRows').innerHTML=rows.map(s=>{const st=state.stats[s.name]||{},ok=serviceReady(s);return `<tr><td><b>${esc(s.metadata?.title||s.name)}</b>${s.metadata?.title||s.metadata?.container&&s.metadata.container!==s.name?`<div class="sub">${esc(s.metadata?.container||s.name)}</div>`:''}<span class="service-roles">${roleBadges(s.name)}</span>${s.metadata?.description?`<div class="sub">${esc(s.metadata.description)}</div>`:''}<div class="sub">${esc(s.image||'')}</div></td><td><span class="led ${ok?'good':serviceIssue(s)?'bad':'warn'}"></span>${esc(({healthy:'Operativo',unhealthy:'Problema',starting:'In avvio',running:'Attivo',exited:'Fermo',missing:'Assente',restarting:'Riavvio'})[s.health||s.state]||s.health||s.state)}${s.state==='running'&&!s.health?'<div class="sub">Solo stato di esecuzione</div>':''}</td><td title="Quota della CPU totale del modem">${esc(cpuLabel(cpuShare(st.cpu_percent)))}</td><td>${bytes(st.memory_bytes)} <span class="sub">${fmt(st.memory_percent)}%</span></td><td>${st.network_measured===false?(s.network_mode==='host'?'<span class="sub" title="Il traffico usa la rete del Raspberry e non è misurabile separatamente per questo container">Rete del Raspberry</span>':'<span class="sub">Non misurato</span>'):`${bytes(st.network_rx_bytes)} / ${bytes(st.network_tx_bytes)}`}</td><td><div class="svc-actions"><button class="btn mini" data-detail="${esc(s.name)}">Dettagli</button><button class="btn mini" data-log="${esc(s.name)}">Log</button>${s.can_restart?`<button class="btn mini" aria-label="Riavvia ${esc(s.name)}" title="Riavvia" data-restart="${esc(s.name)}">↻</button>`:''}${s.can_start_stop&&s.state!=='running'?`<button class="btn mini good" aria-label="Avvia ${esc(s.name)}" title="Avvia" data-start="${esc(s.name)}">▶</button>`:''}${s.can_start_stop&&s.state==='running'?`<button class="btn mini danger" aria-label="Ferma ${esc(s.name)}" title="Ferma" data-stop="${esc(s.name)}">■</button>`:''}</div></td></tr>`}).join('')}
function activityTime(timestamp) {
  if (!Number.isFinite(timestamp)) return '—';
  return new Date(timestamp * 1000).toLocaleString('it-IT', {
    day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit',
  });
}

function sourceCell(value, ip) {
  const label = esc(value || '—');
  return ip ? `<button type="button" class="security-source-link" data-security-source="${esc(ip)}">${label}</button>` : label;
}

const sourceDirectory = (() => {
  const input = $('#sourceQuery');
  const order = $('#sourceOrder');
  const country = $('#sourceCountry');
  const directory = $('#sourceDirectory');
  const title = $('#sourceDirectoryTitle');
  const groupFilter = $('#sourceGroupFilter');
  const groupLabel = $('#sourceGroupLabel');
  const clearGroup = $('#sourceGroupClear');
  const rows = $('#sourceDirectoryRows');
  const status = $('#sourceDirectoryStatus');
  const prev = $('#sourcePrev');
  const next = $('#sourceNext');
  const pageSize = 12;
  let page = 0, stamp, pending, sequence = 0, group;

  function schedule(delay = 0) {
    clearTimeout(pending);
    const request = ++sequence;
    prev.disabled = next.disabled = true;
    pending = setTimeout(async () => {
      const params = new URLSearchParams({
        q: input.value.trim(), order: order.value, country: country.value, offset: page * pageSize, limit: pageSize
      });
      if (group) params.set(group.kind, group.name);
      try {
        const data = await get('/api/security/sources?' + params);
        if (request !== sequence) return;
        if (page && !data.rows.length) {
          page = Math.max(0, Math.ceil(data.total / pageSize) - 1);
          schedule();
          return;
        }
        rows.innerHTML = data.rows.map(row => `<tr>
          <td>${sourceCell(row.ip, row.ip)}<div class="sub">${esc(row.country ? countryLabel(row.country) : 'GeoIP non disponibile')}</div></td>
          <td>${esc(row.organization || '—')}<div class="sub">${esc([row.asn, row.network].filter(Boolean).join(' · '))}</div></td>
          <td>${esc(row.main_scenario || '—')}</td><td>${fmt(row.count, 0)}</td>
          <td>${esc(activityTime(row.last))}</td></tr>`).join('') ||
          '<tr><td class="sub" colspan="5">Nessuna sorgente trovata.</td></tr>';
        const from = page * pageSize + 1;
        const range = data.total ? `${fmt(from, 0)}–${fmt(from + data.rows.length - 1, 0)} su ` : '';
        status.textContent = range + fmt(data.total, 0) + (data.total === 1 ? ' sorgente' : ' sorgenti') +
          (country.value || group ? ' · ' + fmt(data.total_alerts, 0) + ' alert' : '') +
          (data.limited ? ' · campione più recente' : '');
        prev.disabled = page === 0;
        next.disabled = (page + 1) * pageSize >= data.total;
      } catch {
        if (request !== sequence) return;
        rows.textContent = '';
        status.textContent = 'Elenco delle sorgenti temporaneamente non disponibile.';
        prev.disabled = next.disabled = true;
        stamp = undefined;
      }
    }, delay);
  }

  input.addEventListener('input', () => { page = 0; schedule(230); });
  order.addEventListener('change', () => { page = 0; schedule(); });
  function reloadList() {
    page = 0;
    rows.textContent = '';
    status.textContent = 'Caricamento sorgenti…';
    schedule();
  }

  function setGroup(filter) {
    group = filter;
    groupFilter.hidden = !filter;
    groupLabel.textContent = filter
      ? (filter.kind === 'asn_group' ? 'Rete / ASN' : 'Scenario') + ' · ' + filter.name
      : '';
  }

  function showList() {
    input.value = '';
    order.value = 'alerts';
    reloadList();
    title.focus({preventScroll: true});
    directory.scrollIntoView({block: 'start'});
  }

  country.addEventListener('change', () => { setGroup(undefined); reloadList(); });
  clearGroup.addEventListener('click', () => {
    setGroup(undefined);
    reloadList();
    title.focus({preventScroll: true});
  });
  prev.addEventListener('click', () => { page = Math.max(0, page - 1); schedule(); });
  next.addEventListener('click', () => { page++; schedule(); });
  return {
    refresh(snapshot) {
      const nextStamp = snapshot?.ts ?? 0;
      if (stamp === nextStamp) return;
      stamp = nextStamp;
      const current = country.value;
      const countries = new Map((snapshot?.country_alert_counts || []).map(row => [row.code, countryLabel(row.code)]));
      if (current && !countries.has(current)) countries.set(current, countryLabel(current));
      const options = [...countries].sort((a, b) => a[1].localeCompare(b[1], 'it'));
      country.replaceChildren(new Option('Tutti i paesi', ''), ...options.map(([code, label]) => new Option(label, code)));
      country.value = current;
      schedule();
    },
    openCountry(code) {
      if (![...country.options].some(option => option.value === code)) {
        country.add(new Option(countryLabel(code), code));
      }
      country.value = code;
      setGroup(undefined);
      showList();
    },
    openGroup(kind, name) {
      country.value = '';
      setGroup({kind, name});
      showList();
    }
  };
})();

const sourceProfile = (() => {
  const dialog = $('#sourceProfileDialog');
  const body = $('#sourceProfileBody');
  const title = $('#sourceProfileTitle');
  const timelinePageSize = 20;
  let detail, displayedIp, visibleEvents, version = 0;
  let trail = [];

  const metric = (label, value) => `<div><strong>${fmt(value, 0)}</strong><span>${label}</span></div>`;
  const displayCountry = code => code ? countryLabel(code) : '—';
  const eventTime = new Intl.DateTimeFormat('it-IT', {
    day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit'
  });

  function rankedSection(title, rows) {
    if (!rows.length) return '';
    const head = rows.slice(0, 6);
    return `<div class="source-ranking"><h4>${title}</h4><ol>${head.map(row =>
      `<li><span>${esc(row.name)}</span><strong>${fmt(row.count, 0)}</strong></li>`).join('')}</ol>
      ${rows.length > head.length ? `<p class="sub">${fmt(rows.length - head.length, 0)} altre voci nell’esportazione JSON</p>` : ''}</div>`;
  }

  function showTimeline() {
    $('#sourceTimeline').innerHTML = detail.timeline.slice(0, visibleEvents).map(row => {
      const response = [row.methods.join(', '), row.statuses.length ? 'HTTP ' + row.statuses.join(', ') : ''].filter(Boolean).join(' · ');
      const summary = [row.hosts.join(', '), response, row.events === null ? '' : fmt(row.events, 0) + ' eventi',
        row.simulated ? 'Simulazione' : ''].filter(Boolean).join(' · ');
      const detections = [...row.rules.filter(name => name !== row.scenario), ...row.cves].join(' · ');
      return `<li><time datetime="${new Date(row.ts * 1000).toISOString()}">${esc(eventTime.format(row.ts * 1000))}</time>
        <div><b>${esc(row.scenario || 'Scenario non disponibile')}</b>
        ${summary ? `<small>${esc(summary)}</small>` : ''}
        ${detections ? `<small>${esc(detections)}</small>` : ''}
        </div></li>`;
    }).join('');
    $('#sourceTimelineMore').hidden = visibleEvents >= detail.timeline.length;
  }

  function render() {
    const d = detail;
    const origin = d.active_decisions.length ? `<ul class="source-blocks">${d.active_decisions.map(row =>
      `<li><div><strong>${esc(row.type)}</strong> <code>${esc(row.value)}</code></div>
       <small>${esc([row.origin, row.scenario, row.remaining ? 'residuo ' + row.remaining : ''].filter(Boolean).join(' · '))}</small></li>`).join('')}</ul>`
      : `<p class="sub">${d.decisions_available ? 'Nessuna decisione attiva rilevata per questo IP o la sua rete.' : 'Decisioni temporaneamente non disponibili.'}</p>`;
    const related = d.related.map(row => `<li>
      <div>${sourceCell(row.ip, row.ip)} <small>${fmt(row.count, 0)} alert</small></div>
      <small>${esc(row.matches.join(' · '))}</small></li>`).join('');
    const findings = rankedSection('Scenari', d.scenarios) + rankedSection('Host osservati', d.hosts) +
      rankedSection('Regole rilevate', d.rules) + rankedSection('Riferimenti CVE', d.cves);
    body.innerHTML = `
      <div class="source-profile-toolbar">
        ${trail.length ? '<button type="button" class="btn" data-profile-action="back">← Sorgente precedente</button>' : ''}
        <span class="hint">Ultime 24 ore${d.limited ? ' · campione più recente' : ''}</span>
        <button type="button" class="btn" data-profile-action="json">Esporta JSON</button>
        <button type="button" class="btn" data-profile-action="csv">Esporta CSV</button>
      </div>
      <div class="source-kpis">
        ${metric('Alert', d.count)}${metric('Eventi CrowdSec', d.event_count)}
        ${metric('Scenari', d.scenarios.length)}${metric('Decisioni attive', d.decisions_available ? d.active_decisions.length : null)}
      </div>
      <section class="source-profile-panel">
        <h3>Attività</h3>
        <dl class="source-facts">
          <div><dt>Primo alert</dt><dd>${esc(activityTime(d.first))}</dd></div>
          <div><dt>Ultimo alert</dt><dd>${esc(activityTime(d.last))}</dd></div>
          ${d.simulated_alerts ? `<div><dt>Alert simulati</dt><dd>${fmt(d.simulated_alerts, 0)}</dd></div>` : ''}
          ${d.event_coverage < d.count ? `<div><dt>Copertura eventi</dt><dd>${fmt(d.event_coverage, 0)} su ${fmt(d.count, 0)} alert</dd></div>` : ''}
        </dl>
        <div id="sourceHourBars" class="mini-activity" role="img" aria-label="Distribuzione degli alert per ora"></div>
      </section>
      <div class="source-profile-grid">
        <section class="source-profile-panel"><h3>Rete</h3>
          <dl class="source-facts">
            <div><dt>Paese GeoIP</dt><dd>${esc(displayCountry(d.country))}</dd></div>
            <div><dt>Organizzazione</dt><dd>${esc(d.organization || '—')}</dd></div>
            <div><dt>ASN</dt><dd>${esc(d.asn || '—')}</dd></div>
            <div><dt>Rete GeoIP</dt><dd>${esc(d.network || '—')}</dd></div>
          </dl>
        </section>
        <section class="source-profile-panel"><h3>Decisioni attive</h3>${origin}</section>
      </div>
      ${findings ? `<section class="source-profile-panel"><h3>Rilevamenti per alert</h3>
      <div class="source-profile-grid">${findings}</div></section>` : ''}
      <section class="source-profile-panel"><h3>Cronologia degli alert</h3>
        <ol id="sourceTimeline" class="source-timeline"></ol>
        <button type="button" class="btn" id="sourceTimelineMore" data-profile-action="timeline" hidden>Mostra altri alert</button>
      </section>
      <section class="source-profile-panel"><h3>Sorgenti con elementi in comune</h3>
        ${related ? `<p class="sub">Mostrate ${fmt(d.related.length, 0)} di ${fmt(d.related_total, 0)} corrispondenze per rete, ASN o scenario.</p>
          <ul class="source-blocks">${related}</ul>` : '<p class="sub">Nessuna corrispondenza nelle ultime 24 ore.</p>'}
      </section>`;
    renderMiniActivity($('#sourceHourBars'), d.hours.map(row => ({...row, label: activityTime(row.ts)})));
    showTimeline();
  }

  function csvCell(value) {
    let str = String(value ?? '');
    if (/^[\s]*[=+\-@]|^[\r\n\t]/.test(str)) str = "'" + str;
    return '"' + str.replaceAll('"', '""') + '"';
  }

  function exportProfile(format) {
    const d = detail;
    const rows = format === 'csv' ? [
      ['Data UTC', 'IP', 'Paese', 'ASN', 'Organizzazione', 'Rete', 'Scenario', 'Eventi', 'Host', 'Metodi HTTP', 'Codici HTTP', 'Regole', 'CVE', 'Simulato'],
      ...d.timeline.map(row => [
        new Date(row.ts * 1000).toISOString(), d.ip, row.country, row.asn, row.organization, row.network,
        row.scenario, row.events, row.hosts.join(' | '), row.methods.join(' | '), row.statuses.join(' | '),
        row.rules.join(' | '), row.cves.join(' | '), row.simulated ? 'sì' : 'no'
      ])
    ] : null;
    const blob = rows
      ? new Blob(['\uFEFF', rows.map(row => row.map(csvCell).join(',')).join('\r\n')], {type:'text/csv;charset=utf-8'})
      : new Blob([JSON.stringify(d, null, 2)], {type:'application/json'});
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = 'crowdsec-' + d.ip.replaceAll(':', '_') + '.' + format;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  async function open(ip) {
    displayedIp = ip;
    title.textContent = ip;
    body.innerHTML = '<p class="sub" role="status">Caricamento sorgente…</p>';
    detail = undefined;
    if (!dialog.open) dialog.showModal();
    dialog.scrollTop = 0;
    const request = ++version;
    try {
      const data = await get('/api/security/sources/' + encodeURIComponent(ip));
      if (request !== version || !dialog.open) return;
      detail = data;
      visibleEvents = timelinePageSize;
      render();
    } catch (error) {
      if (request !== version || !dialog.open) return;
      body.innerHTML = '<p class="sub" role="status"></p>' +
        (trail.length ? '<button type="button" class="btn" data-profile-action="back">← Sorgente precedente</button>' : '');
      body.querySelector('p').textContent = String(error.message).startsWith('404')
        ? 'Sorgente assente negli alert delle ultime 24 ore.' : 'Dettaglio temporaneamente non disponibile.';
    }
  }

  dialog.addEventListener('close', () => { version++; detail = undefined; trail = []; });
  dialog.addEventListener('click', event => {
    const related = event.target.closest('[data-security-source]');
    const action = event.target.closest('[data-profile-action]')?.dataset.profileAction;
    if (related) {
      trail.push(displayedIp);
      open(related.dataset.securitySource);
    } else if (action === 'back' && trail.length) {
      open(trail.pop());
    } else if (action === 'timeline' && detail) {
      visibleEvents += timelinePageSize;
      showTimeline();
    } else if ((action === 'json' || action === 'csv') && detail) {
      exportProfile(action);
    }
  });
  return open;
})();

function showSourceActivity(ip) {
  sourceProfile(ip);
}

function renderSecurityActivity(snapshot) {
  const recurring = $('#securityRecurring');
  const bursts = $('#securityBursts');
  if (!recurring || !bursts) return;
  const activity = snapshot?.alert_activity;
  if (!activity) {
    recurring.innerHTML = '<tr><td colspan="3" class="sub">Dati non disponibili.</td></tr>';
    bursts.innerHTML = '<tr><td colspan="3" class="sub">Dati non disponibili.</td></tr>';
    return;
  }
  recurring.innerHTML = activity.sources.filter(row => row.count >= 2).slice(0, 8).map(row => `<tr>
    <td>${sourceCell(row.ip, row.ip)}</td><td>${fmt(row.count, 0)}</td><td>${esc(activityTime(row.last))}</td>
  </tr>`).join('') || '<tr><td colspan="3" class="sub">Nessuna sorgente ricorrente nel campione.</td></tr>';
  bursts.innerHTML = activity.bursts.map(row => `<tr>
    <td><b>${esc(row.scenario)}</b><div class="sub">${esc(activityTime(row.start))}</div></td>
    <td>${fmt(row.count, 0)}</td><td>${fmt(row.source_count, 0)}</td>
  </tr>`).join('') || '<tr><td colspan="3" class="sub">Nessuna raffica rilevata nel campione.</td></tr>';
}

$('#security')?.addEventListener('click', event => {
  const group = event.target.closest('[data-source-group]');
  if (group) {
    sourceDirectory.openGroup(group.dataset.sourceGroup, group.value);
    return;
  }
  const button = event.target.closest('[data-security-source]');
  if (button) showSourceActivity(button.dataset.securitySource);
});

const countryMap = (() => {
  const canvas = $('#countryMap');
  const info = $('#countryMapInfo');
  const context = canvas?.getContext('2d');
  if (!context || typeof Path2D !== 'function') {
    if (info) info.textContent = 'Cartina non disponibile in questo browser.';
    return () => {};
  }

  const geometry = '/world-countries.json?v=natural-earth-5.1.1';
  const legend = canvas.parentElement.querySelector('.country-map-legend');
  const colors = getComputedStyle(canvas);
  const palette = ['land', 'low', 'medium', 'high'].map(key =>
    colors.getPropertyValue('--map-' + key).trim());
  const border = colors.getPropertyValue('--map-border').trim();

  let outline, pending, snapshot, counts, displayCount, selected;

  function detail() {
    if (selected) {
      const count = counts.get(selected) || 0;
      info.textContent = countryLabel(selected) + ' · ' + fmt(count, 0) + ' alert';
      return;
    }
    info.textContent = snapshot?.available
      ? fmt(displayCount, 0) + (snapshot.alert_limit_reached ? ' alert sulla cartina · campione 24 ore' : ' alert sulla cartina · 24 ore')
      : 'Dati CrowdSec non disponibili';
  }

  function draw() {
    if (!outline || !counts) return;
    const box = canvas.getBoundingClientRect();
    if (!box.width || !box.height) return;
    const scale = window.devicePixelRatio || 1;
    const width = Math.round(box.width * scale);
    const height = Math.round(box.height * scale);
    if (canvas.width !== width) canvas.width = width;
    if (canvas.height !== height) canvas.height = height;

    context.setTransform(width / outline.width, 0, 0, height / outline.height, 0, 0);
    context.clearRect(0, 0, outline.width, outline.height);
    let selection;
    for (const { code, path } of outline.countries) {
      const count = counts.get(code) || 0;
      const bucket = count >= 50 ? 3 : count >= 10 ? 2 : count > 0 ? 1 : 0;
      context.fillStyle = palette[bucket];
      context.fill(path, 'evenodd');
      context.strokeStyle = border;
      context.lineWidth = 0.65;
      context.stroke(path);
      if (code && code === selected) selection = path;
    }
    if (selection) {
      context.strokeStyle = '#e9f4ff';
      context.lineWidth = 1.5;
      context.stroke(selection);
    }
    legend.hidden = false;
    detail();
  }

  function select(event) {
    if (!outline || !counts) return;
    const box = canvas.getBoundingClientRect();
    if (!box.width || !box.height) return;
    const x = (event.clientX - box.left) * outline.width / box.width;
    const y = (event.clientY - box.top) * outline.height / box.height;
    context.save();
    context.setTransform(1, 0, 0, 1, 0, 0);
    const country = outline.countries.find(({ code, path }) =>
      code && context.isPointInPath(path, x, y, 'evenodd'));
    context.restore();
    const code = country?.code;
    if (code !== selected) {
      selected = code;
      draw();
    }
    canvas.style.cursor = code ? 'pointer' : '';
    return code;
  }

  canvas.addEventListener('pointermove', event => {
    if (event.pointerType !== 'touch') select(event);
  });
  canvas.addEventListener('click', event => {
    const code = select(event);
    if (code) sourceDirectory.openCountry(code);
  });
  canvas.addEventListener('pointerleave', () => {
    selected = undefined;
    canvas.style.cursor = '';
    draw();
  });
  if (typeof ResizeObserver === 'function') new ResizeObserver(draw).observe(canvas);
  window.addEventListener('resize', draw);

  function updateCounts() {
    const rows = snapshot?.country_alert_counts || snapshot?.top_countries || [];
    counts = new Map(rows.map(row => [row.code || row.name, row.count]));
    displayCount = [...outline.codes].reduce((sum, code) => sum + (counts.get(code) || 0), 0);
    draw();
  }

  return data => {
    snapshot = data;
    if (outline) {
      updateCounts();
      return;
    }
    if (pending || !canvas.clientWidth) return;
    pending = get(geometry).then(map => {
      outline = {
        width: map.width, height: map.height,
        countries: map.countries.map(([code, path]) => ({ code, path: new Path2D(path) })),
        codes: new Set(map.countries.map(([code]) => code).filter(Boolean))
      };
      updateCounts();
    }).catch(() => {
      info.textContent = 'Cartina temporaneamente non disponibile.';
    }).finally(() => { pending = undefined; });
  };
})();

function renderSecurity(){
 if(activeView==='security'){renderSecurityActivity(state.security);countryMap(state.security)}
 const s=state.security||{},firewall=enabled('firewall');
 const ok=s.crowdsec_ok===true&&(!firewall||s.bouncer_ok===true);
 const failed=s.crowdsec_ok===false||(firewall&&s.bouncer_ok===false);
 $('#ovSecurity').textContent=ok?'Protetto':failed?'Attenzione':'N/D';
 $('#ovSecurity').closest('.summary')?.classList.toggle('alerting',failed);
 $('#ovSecuritySub').textContent=`${fmt(s.alerts_24h,0)} alert · ${fmt(s.active_decisions,0)} decisioni`;renderMiniActivity($('#ovSecurityActivity'),s.activity_24h||[]);
 renderMiniActivity($('#overviewSecurityActivity'),s.activity_24h||[]);
 const peak=Math.max(0,...(s.activity_24h||[]).map(x=>Number(x.count||0)));
 $('#overviewSecurityPeak').textContent=`${fmt(s.alerts_24h,0)} alert · picco ${peak}/h`;
 $('#securityState').textContent=ok?(firewall?'CrowdSec + firewall OK':'CrowdSec OK'):failed?'Controllare':'In attesa';
 badge($('#securityState'),ok?'good':failed?'bad':'');
 $('#secDecisions').textContent=fmt(s.active_decisions,0);
 $('#secAlerts').textContent=fmt(s.alerts_24h,0);
 $('#secPackets').textContent=s.firewall_metrics_available?fmt(s.dropped_packets,0):'—';
 $('#secBytes').textContent=s.firewall_metrics_available?bytes(s.dropped_bytes):'—';
 barRows($('#scenarioBars'),s.top_scenarios||[]);
 if(activeView!=='security')return;
 for(const [id,value] of [['#crowdState',s.crowdsec_ok],['#bouncerState',s.bouncer_ok]]){
  $(id).textContent=value===true?'Attivo':value===false?'Errore':'N/D';
  $(id).style.color=value===true?'var(--green)':value===false?'var(--red)':'var(--muted)';
 }
 $('#activeDecisions').textContent=fmt(s.active_decisions,0);$('#alerts24').textContent=(s.alert_limit_reached?'≥ ':'')+fmt(s.alerts_24h,0);$('#dropTotal').textContent=s.firewall_metrics_available?fmt(s.dropped_packets,0):fmt(s.active_decisions,0);const dropCard=$('#dropTotal')?.closest('.kpi')?.querySelector('.sub');if(dropCard)dropCard.textContent=s.firewall_metrics_available?`pacchetti bloccati · ${s.firewall_counter_source||'firewall'}`:'decisioni attive · drop non misurati';barRows($('#scenarioBarsFull'),s.top_scenarios||[],'count','scenario');const countries=(s.top_countries||[]).map(x=>({name:`${flag(x.name)} ${countryLabel(x.name)}`,count:x.count}));barRows($('#countryBars'),countries);barRows($('#asnBars'),s.top_asns||[],'count','asn_group');const ident=Number(s.country_identified||0),tot=Number(s.country_total||0),coverage=tot?Math.round(ident/tot*100):0;const countryCount=(s.country_alert_counts||s.top_countries||[]).length;
$('#countryCoverage').textContent=tot?`${fmt(countryCount,0)} ${countryCount===1?'paese':'paesi'} · GeoIP ${fmt(ident,0)}/${fmt(tot,0)} alert (${coverage}%)${s.alert_limit_reached?' · campione più recente':''}`:'Nessun alert nelle ultime 24h';$('#uniqueSources').textContent=fmt(s.unique_sources_24h,0);$('#countryCount').textContent=fmt((s.top_countries||[]).length,0);$('#geoCoverage').textContent=tot?`${coverage}%`:'—';$('#firewallCounterSource').textContent=s.firewall_metrics_available?(s.firewall_counter_source||'disponibili'):'non esposti';barRows($('#originBars'),s.bouncer_origins||[],'active_decisions');renderActivity(s.activity_24h||[]);const errs=s.errors||[];$('#securityErrors').textContent=errs.length?`${errs.length} sorgente/i con errore`:'';$('#alertsRows').innerHTML=(s.recent_alerts||[]).map(a=>`<tr><td>${esc(localDate(a.created_at))}</td><td><b>${sourceCell(a.value,a.source_ip)}</b>${a.as?`<span class="source-note">${esc(a.as_number?`AS${a.as_number} · `:'')}${esc(a.as)}</span>`:''}</td><td><span class="country-name"><span class="flag">${flag(a.country)}</span>${esc(countryLabel(a.country))}</span></td><td>${esc(a.scenario||'—')}</td><td>${esc(a.decisions??'—')}</td></tr>`).join('')||'<tr><td colspan="5">Nessun alert recente</td></tr>'}

function renderSystem(){const s=state.system||{};$('#ovHost').textContent=s.temperature_c!=null?`${fmt(s.temperature_c)} °C`:`Load ${fmt(s.load1)}`;$('#ovHostSub').textContent=`RAM ${fmt(s.memory_percent)}% · load ${fmt(s.load1)} · up ${Math.floor((s.uptime_seconds||0)/86400)}g`;$('#ramGauge span').style.width=Math.min(100,s.memory_percent||0)+'%'}
function interfaceStatus(i){
 const wan={active:'Attiva',down:'Disattivata',no_carrier:'Senza portante',pending:'In attesa',
   no_ipv4:'Senza IPv4',no_route:'Senza rotta',standby:'Secondaria',unverified:'Da verificare'};
 if(i.wan_status)return {label:wan[i.wan_status]||'Da verificare',ok:i.wan_status==='active'};
 return {label:i.state==='UNKNOWN'?'Da verificare':i.state||'—',ok:i.state==='UP'};
}
function renderNetwork(){
 const n=state.network||{},sys=state.system||{},route=n.default_route||{},m=state.modem||{},st=m.status||{};
 const roles={[PDM.wan]:'WAN mobile',[PDM.lan]:'Ethernet verso router'};
 const wan=(n.interfaces||[]).find(i=>i.name===PDM.wan&&i.present),wanIp=wan?.addresses?.find(a=>a.family==='inet')?.address||'—';
 if($('#connWanIp'))$('#connWanIp').textContent=wanIp;
 if($('#connGateway'))$('#connGateway').textContent=`gateway ${route.gateway||'—'} · ${route.dev||'—'}`;
 if($('#connTrafficDown'))$('#connTrafficDown').textContent=`↓ ${bytes(wan?.rx_bytes)}`;
 if($('#connTrafficUp'))$('#connTrafficUp').textContent=`↑ ${bytes(wan?.tx_bytes)}`;
 if($('#networkMeta'))$('#networkMeta').innerHTML=[['Route predefinita',route.dev||'—'],['Gateway',route.gateway||'—'],['WAN IPv4',wanIp],['DNS',(n.dns||[]).join(', ')||'—'],['APN',st.apn||'—'],['Packet service',st.packet_service||'—'],['Host',sys.hostname||'pi-modem'],['Temperatura',sys.temperature_c!=null?`${fmt(sys.temperature_c)} °C`:'—'],['Load',sys.load1!=null?`${fmt(sys.load1)} / ${fmt(sys.load5)} / ${fmt(sys.load15)}`:'—'],['Uptime',sys.uptime_seconds!=null?`${Math.floor(sys.uptime_seconds/86400)}g ${Math.floor((sys.uptime_seconds%86400)/3600)}h`:'—']].map(([k,v])=>`<div><small>${esc(k)}</small><b>${esc(v)}</b></div>`).join('');
 if($('#interfaces'))$('#interfaces').innerHTML=(n.interfaces||[]).filter(i=>i.present).map(i=>{
  const status=interfaceStatus(i);
  return `<div class="iface"><div class="iface-head"><strong><span class="led ${status.ok?'good':'warn'}"></span>${esc(i.name)} <span class="sub">· ${esc(roles[i.name]||'interfaccia host')}</span></strong><span>${esc(status.label)}</span></div><div class="ip">${(i.addresses||[]).map(a=>`${esc(a.address)}/${esc(a.prefixlen)}`).join(' · ')||'nessun indirizzo'} · MTU ${esc(i.mtu??'—')}</div><div class="iface-stats"><div><small>RX</small><b>${bytes(i.rx_bytes)}</b></div><div><small>TX</small><b>${bytes(i.tx_bytes)}</b></div><div><small>Errori RX/TX</small><b>${fmt(i.rx_errors,0)}/${fmt(i.tx_errors,0)}</b></div><div><small>Drop RX/TX</small><b>${fmt(i.rx_dropped,0)}/${fmt(i.tx_dropped,0)}</b></div></div></div>`;
 }).join('')||'<div class="sub">Nessuna interfaccia configurata presente.</div>';
 $('#routeMini').textContent='Route predefinita · '+(route.dev||'—');
 $('#overviewConnectionFacts').innerHTML=[
   ['WAN IPv4',wanIp],['Gateway',route.gateway||'—'],
   ['DNS',(n.dns||[]).join(' · ')||'—'],['APN',st.apn||'—'],
   ['↓ Ricevuti sulla WAN',bytes(wan?.rx_bytes)],['↑ Inviati sulla WAN',bytes(wan?.tx_bytes)]
 ].map(([k,v])=>`<div><small>${esc(k)}</small><b>${esc(v)}</b></div>`).join('');
}
const dialMarks=[0,5,10,25,50,100,250,500,750,1000];
function dialFraction(rate){
 const i=dialMarks.findIndex(t=>t>=rate);
 if(i<0)return 1;
 if(i===0)return 0;
 return (i-1+(rate-dialMarks[i-1])/(dialMarks[i]-dialMarks[i-1]))/(dialMarks.length-1);
}
function dialPoint(deg,radius){
 const theta=deg*Math.PI/180;
 return [180+radius*Math.sin(theta),160-radius*Math.cos(theta)];
}
function setupDial(){
 const arc='M'+dialPoint(-128,133)+' A133 133 0 1 1 '+dialPoint(128,133);
 $('#dialArc').setAttribute('d',arc);
 let marks='<path d="'+arc+'" fill="none" stroke="#354d68" stroke-linecap="round" stroke-width="10"/>';
 for(let i=0;i<=(dialMarks.length-1)*4;i++){
  const angle=-128+i*256/((dialMarks.length-1)*4);
  const [x,y]=dialPoint(angle,104);
  marks+='<path d="M'+dialPoint(angle,124)+' L'+dialPoint(angle,i%4?120:115)+'" stroke="'+(i%4?'#546c89':'#afc3d9')+'" stroke-width="1.5"/>';
  if(i%4===0)marks+='<text x="'+x+'" y="'+(y+4)+'">'+dialMarks[i/4]+'</text>';
 }
 $('#dialScale').innerHTML=marks;
}
setupDial();
function plotRate(id,values){
 const data=values||[],max=Math.max(...data,1);
 $(id).setAttribute('d',data.map((v,i)=>(i?'L':'M')+i*220/Math.max(data.length-1,1)+' '+(32-30*v/max)).join(' '));
}
let startingTest=false,speedTimer=0,readingSpeed=false,missedSpeed=false;
function renderMeter(s,last){
 const busy=!!s.running, r=busy?s.live||{}:last;
 const phase=busy?r.phase||'connecting':r.download_mbps!=null?'download':'idle';
 const label={connecting:'Connessione',ping:'Ping',download:'Download',upload:'Upload',idle:'Pronto'}[phase];
 const rate=r[phase+'_mbps'],ping=phase==='ping';
 const amount=ping?r.ping_ms:rate;
 $('.test-dial').dataset.mode=phase;
 $('#dialPhase').textContent=label;
 $('#dialValue').textContent=fmt(amount,amount>=1000?0:1);
 $('#dialUnit').textContent=ping?'ms':'Mbps';
 const fraction=dialFraction(rate||0);
 $('.test-face').classList.toggle('testing',busy);
 $('#dialArc').style.strokeDashoffset=String(100-100*fraction);
 $('#dialTip').style.transform='rotate('+(-128+256*fraction)+'deg)';
 $('#dialTip').style.opacity=Number.isFinite(rate)?1:0;
 const err=s.status==='error';
 $('#testState').textContent=busy?(missedSpeed?'Riconnessione…':label+(Number.isFinite(r.progress)?' · '+Math.round(r.progress*100)+'%':'')):err?'Prova fallita':s.available===false?'CLI non disponibile':r.timestamp?'Ultimo risultato':'Pronto';
 $('#testState').classList.toggle('failed',err);
 $('#speedDown').textContent=fmt(r.download_mbps);
 $('#speedUp').textContent=fmt(r.upload_mbps);
 $('#speedPing').textContent=measure(r.ping_ms,'ms');
 $('#speedJitter').textContent=measure(r.jitter_ms,'ms');
 $('#speedLoss').textContent=r.packet_loss>=0&&r.packet_loss<=100?measure(r.packet_loss,'%'):'—';
 for(const [key,prefix] of [['download','down'],['upload','up']]){
  const delay=r[key+'_latency_ms'];
  $('#'+prefix+'Delay').textContent=Number.isFinite(delay)?'Latenza '+measure(delay,'ms'):'';
  plotRate('#'+prefix+'Plot',r[key+'_samples']);
  $('.test-rates [data-mode="'+key+'"]').classList.toggle('measuring',busy&&phase===key);
 }
 const profile=({active:'CAKE',bypass:'Senza CAKE',off:'CAKE disattivato',unavailable:'SQM non verificato'})[busy?s.sqm:r.sqm];
 const meta=[profile,busy?fmt(s.elapsed||0,0)+' s':r.timestamp?'Ultimo test '+localDate(r.timestamp):'',r.isp,r.server?.name,r.server?.location].filter(Boolean).join(' · ');
 $('#speedMeta').textContent=(err?(s.error||'Errore Ookla')+' · ':'')+(meta||(busy?'Selezione server':'Nessun test completato'));
 $('#speedBtn').disabled=busy||startingTest||s.available===false;
 $('#speedBtn').textContent=busy?'In corso…':'Avvia speedtest';
}
// Un solo polling veloce durante il test. Lo storico cambia solo a fine prova.
function syncSpeed(value){
 state.speed=value;
 missedSpeed=false;
 clearTimeout(speedTimer);
 if(value.running&&!readingSpeed&&!document.hidden)speedTimer=setTimeout(readSpeed,350);
}
async function readSpeed(){
 if(!state.speed?.running||readingSpeed||document.hidden)return;
 clearTimeout(speedTimer);
 readingSpeed=true;
 try{
  const result=await get('/api/speedtest');
  if(!state.speed?.running || (result.started_at && result.started_at<state.speed.started_at))return;
  lastRequests.delete('speed');
  syncSpeed(result);
  if(result.running){if(activeView==='connection')renderMeter(result)}
  else{
   renderSpeed();
   const h=await get('/api/speedtest/history');
   if(state.speed!==result)return;
   lastRequests.delete('speedHistory');
   state.speedHistory=h.results||[];renderSpeed();
  }
 }catch{
  if(state.speed?.running){missedSpeed=true;if(activeView==='connection')renderMeter(state.speed)}
 }finally{
  readingSpeed=false;
  if(state.speed?.running&&!document.hidden)speedTimer=setTimeout(readSpeed,missedSpeed?1600:350);
 }
}
document.addEventListener('visibilitychange',()=>{if(!document.hidden)readSpeed()});

function renderSpeed(){
 const s=state.speed||{};
 const history=[...(state.speedHistory||[])];
 const rows=history.filter(x=>x.radio);
 const panel=$('#testRadio');
 if(panel){
  panel.hidden=!rows.length;
  const cells=$('#testCells');cells.replaceChildren();
  for(const x of rows){
   const rf=x.radio,line=document.createElement('div'),title=document.createElement('b'),note=document.createElement('span');
   const name=({b3:'B3',b7:'B7',multi:'B1 + B3 + B7'})[rf.profile];
   title.textContent=[localDate(x.timestamp),name,x.adaptive?'Adaptive':rf.source==='history'?'Ricostruito':'Manuale'].join(' · ');
   note.textContent=[x.server?.name,rf.band,'Cell ID '+rf.cell,'EARFCN '+rf.earfcn,'NR-ARFCN '+rf.arfcn,
    'RSRP '+measure(rf.rsrp,'dBm'),'SINR '+measure(rf.sinr,'dB'),'↓ '+measure(x.download_mbps,'Mbps'),'↑ '+measure(x.upload_mbps,'Mbps')].filter(Boolean).join(' · ');
   line.append(title,note);cells.append(line);
  }
 }
 const r=s.result||history[0]||{};
 window.renderInternet?.(r);
 if(activeView==='connection')renderMeter(s,r);
 else if(activeView!=='overview')return;
 if(activeView==='overview'){
  const series=history.filter(x=>Number.isFinite(Date.parse(x.timestamp)))
    .sort((a,b)=>Date.parse(a.timestamp)-Date.parse(b.timestamp)).slice(-20);
  for(const [id,key,ink] of [['speedMini','download_mbps','blue'],['upMini','upload_mbps','green']]){
   const rates=series.map(x=>x[key]).filter(Number.isFinite);
   flowPlot($('#'+id),rates,ink);
  }
 }
 metricText($('#ovSpeed'),r.download_mbps,'Mbps');
 metricText($('#ovSpeedSub'),r.upload_mbps,'Mbps');
 if($('#connSpeed'))
   $('#connSpeed').textContent=r.download_mbps!=null?
     `${fmt(r.download_mbps,0)} Mbps`:'—';

 if($('#connSpeedSub'))
   $('#connSpeedSub').textContent=r.upload_mbps!=null?
     `↑ ${fmt(r.upload_mbps,0)} Mbps · ${fmt(r.ping_ms)} ms`:
     'nessun test completato';

 const h=[...history].reverse();
 const empty=$('#speedHistoryEmpty');
 const charts=$('#speedHistoryCharts');

 if(h.length<2){
   if(charts)charts.hidden=true;

   if(empty){
     empty.hidden=false;

     if(h.length===1){
       const x=h[0];
       empty.innerHTML=`
        <div class="speed-history-status">
          <div>
            <b><span class="led good"></span>1 campione disponibile</b>
            <span>${esc(localDate(x.timestamp))} · ${esc(x.isp||'ISP N/D')}${x.server?.name?' · '+esc(x.server.name):''}</span>
          </div>
          <div class="speed-history-note">
            Esegui un altro speedtest per iniziare il grafico dello storico.
          </div>
        </div>`;
     }else{
       empty.innerHTML=`
        <div class="speed-single-title">
          <b>Nessuno storico disponibile</b>
        </div>
        <div class="speed-single-note">
          Avvia uno speedtest per creare il primo campione.
        </div>`;
     }
   }
   return;
 }

 if(empty)empty.hidden=true;
 if(charts)charts.hidden=false;

 if($('#speedChart')){
   const vals=h.flatMap(x=>[
     Number(x.download_mbps),
     Number(x.upload_mbps)
   ]).filter(Number.isFinite);

   const max=Math.max(...vals,10);
   const ceiling=Math.ceil(max/10)*10;

   draw($('#speedChart'),[
     {values:h.map(x=>Number(x.download_mbps))},
     {values:h.map(x=>Number(x.upload_mbps))}
   ],{
     min:0,
     max:ceiling,
     showScale:true,
     unit:'Mbps',
     pad:16
   });
 }

 if($('#latencyChart')){
   const vals=h.flatMap(x=>[
     Number(x.ping_ms),
     Number(x.jitter_ms)
   ]).filter(Number.isFinite);

   const max=Math.max(...vals,10);
   const ceiling=Math.max(10,Math.ceil(max/10)*10);

   draw($('#latencyChart'),[
     {values:h.map(x=>Number(x.ping_ms))},
     {values:h.map(x=>Number(x.jitter_ms))}
   ],{
     min:0,
     max:ceiling,
     showScale:true,
     unit:'ms',
     pad:16
   });
 }
}

let smsLoadTask=null,smsSearchTimer=null,smsSearchVersion=0,smsSelectionVersion=0,smsMessageSignature='';
const smsDrafts=new Map();
function selectSmsThread(id,thread=null){
 const input=$('#smsReplyText');
 if(state.smsSelected!==null){
  if(input.value)smsDrafts.set(state.smsSelected,input.value);
  else smsDrafts.delete(state.smsSelected);
 }
 state.smsSelected=id;
 state.smsThread=thread;
 input.value=smsDrafts.get(id)||'';
 return ++smsSelectionVersion;
}
function renderSMS(){
 const st=state.smsStatus,selected=state.smsSelected;
 window.checkVisibleSms?.();
 $('#smsState').textContent=st?(st.collector_healthy?'Ricezione attiva':st.log_present?'Ricezione in ritardo':'Da verificare'):'IN ATTESA';
 badge($('#smsState'),st?(st.collector_healthy?'good':'warn'):'');
 $('#smsRefreshBtn').disabled=state.smsLoading;
 $('#smsLoadState').textContent=state.smsError?`${state.smsError} Riprovo automaticamente.`:state.smsLoading?'Caricamento conversazioni…':state.smsLoadedAt?`Aggiornato alle ${new Date(state.smsLoadedAt).toLocaleTimeString('it-IT')}`:'Apri SMS per caricare le conversazioni.';
 $('#smsLoadState').classList.toggle('error',!!state.smsError);
 $('#smsThreads').setAttribute('aria-busy',String(state.smsLoading));
 const rows=state.smsSearchResults??state.smsThreads;
 $('#smsThreads').innerHTML=rows.length?rows.map(t=>{
  const id=t.thread||t.id,last=t.last||t,meta=t.thread?(last.timestamp||''):`${t.messages||0} messaggi · ${last.timestamp||''}`;
  return `<button type="button" class="sms-thread ${id===selected?'active':''}" data-sms-thread="${esc(id)}" aria-pressed="${id===selected}"><span><strong>${esc(window.telephoneContactName?.(id)||id)}</strong>${t.unread>0?` <b class="thread-count">${Number(t.unread)} da leggere</b>`:''}<small>${esc(last.text||'Nessun testo')}</small></span><span class="sub">${esc(meta)}</span></button>`;
 }).join(''):state.smsLoading&&!state.smsLoadedAt?'<div class="sub">Caricamento…</div>':state.smsError&&!state.smsLoadedAt?'<div class="sub">Le conversazioni non sono ancora disponibili.</div>':`<div class="sub">${state.smsSearchResults!==null?'Nessun risultato per questa ricerca.':'Nessuna conversazione.'}</div>`;
 const th=state.smsThread;
 if(th&&th.id===selected){
  $('#smsThreadTitle').textContent=(window.telephoneContactName?.(th.id)||th.id);$('#smsCallBtn').disabled=false;$('#smsDeleteBtn').disabled=!!th.draft;$('#smsReplyText').disabled=false;$('#smsReplyBtn').disabled=state.smsSending;
  const signature=JSON.stringify([th.id,th.messages]);
  if(signature!==smsMessageSignature){
   const box=$('#smsMessages'),atBottom=box.scrollHeight-box.scrollTop-box.clientHeight<60,changedThread=!smsMessageSignature.startsWith(JSON.stringify([th.id]).slice(0,-1));
   box.innerHTML=(th.messages||[]).map(m=>`<div class="sms-msg ${(m.direction||'IN').toLowerCase()==='out'?'out':'in'}">${esc(m.text||m.raw||'')}<small>${esc(m.timestamp||'')} ${m.direction==='OUT'?'· inviato':''}</small></div>`).join('')||'<div class="sub">Conversazione vuota.</div>';
   smsMessageSignature=signature;
   if(atBottom||changedThread)requestAnimationFrame(()=>{box.scrollTop=box.scrollHeight});
  }
 }else{
  $('#smsCallBtn').disabled=true;$('#smsThreadTitle').textContent=selected?'Caricamento conversazione…':'Seleziona una conversazione';$('#smsDeleteBtn').disabled=true;$('#smsReplyText').disabled=true;$('#smsReplyBtn').disabled=true;
  $('#smsMessages').innerHTML=`<div class="sub">${selected?'Caricamento…':'Nessuna conversazione selezionata.'}</div>`;smsMessageSignature='';
 }
}
function loadSmsThreads(){
 if(smsLoadTask)return smsLoadTask;
 smsLoadTask=refreshSmsData().finally(()=>{smsLoadTask=null});return smsLoadTask;
}
async function refreshSmsData(){
 state.smsLoading=true;state.smsError=null;renderSMS();
 try{
  const [st,th]=await Promise.allSettled([get('/api/sms/status'),get('/api/sms/threads')]);
  if(st.status==='fulfilled')state.smsStatus=st.value;
  if(th.status==='rejected')throw th.reason;
  state.smsThreads=th.value.threads||[];window.refreshUnread?.();state.smsLoadedAt=Date.now();
  const id=state.smsSelected, selection=smsSelectionVersion;
  if(id&&!state.smsThread?.draft){
   try{const thread=await get(`/api/sms/threads/${encodeURIComponent(id)}`);if(smsSelectionVersion===selection)state.smsThread=thread}
   catch(e){if(smsSelectionVersion===selection){if(e.message.startsWith('404 ')){selectSmsThread(null)}else state.smsError='Impossibile aggiornare la conversazione.'}}
  }
  const query=$('#smsSearch').value.trim(),version=smsSearchVersion;
  if(query){const r=await get(`/api/sms/search?q=${encodeURIComponent(query)}`);if(version===smsSearchVersion&&query===$('#smsSearch').value.trim())state.smsSearchResults=window.telephoneSmsMatches?.(r.results||[],query)||r.results||[]}
 }catch(e){state.smsError='Impossibile aggiornare gli SMS. Gli eventuali dati già caricati restano visibili.'}
 finally{state.smsLoading=false;renderSMS()}
}
async function openSmsThread(id){
 smsSearchVersion++;clearTimeout(smsSearchTimer);
 const selection=selectSmsThread(id);
 state.smsSearchResults=null;$('#smsSearch').value='';renderSMS();
 try{
  const thread=await get(`/api/sms/threads/${encodeURIComponent(id)}`);
  if(smsSelectionVersion!==selection)return;
  state.smsThread=thread;renderSMS();
  if(matchMedia('(max-width:760px)').matches)$('#smsThreadTitle').scrollIntoView({behavior:'smooth',block:'center'});
 }catch(e){
  if(smsSelectionVersion===selection){selectSmsThread(null);renderSMS();toast('Impossibile aprire la conversazione. Riprova.',true)}
 }
}

async function sendSmsReply(event){
 event.preventDefault();
 const input=$('#smsReplyText'), number=state.smsSelected, draft=input.value;
 if(!number||state.smsThread?.id!==number||!draft.trim()||state.smsSending)return;
 const selection=smsSelectionVersion;
 state.smsSending=true;
 renderSMS();
 try{
  const result=await post('/api/sms/send',{number,text:draft.trim()});
  if(smsDrafts.get(number)===draft)smsDrafts.delete(number);
  if(state.smsSelected===number&&input.value===draft)input.value='';
  toast('SMS inviato');
  await loadSmsThreads();
  if(smsSelectionVersion===selection)await openSmsThread(result.number||number);
 }catch(err){
  toast(err.message,true);
 }finally{
  state.smsSending=false;
  renderSMS();
 }
}

function containerRoles(name){
 const sh=state.selfHealing||{};
 const monitored=new Set(sh.monitored_containers||[]);
 const critical=new Set([...(sh.critical_checks||[]),...(sh.critical_containers||[])]);
 const roles=[];

 if(monitored.has(name)) roles.push(['monitored','MONITORATO']);

 if((state.services||[]).find(s=>s.name===name)?.metadata?.autoheal)
   roles.push(['autoheal','AUTOHEAL']);
 if(name==='autoheal') roles.push(['controller','GESTORE AUTOHEAL']);

 if(name==='self-healing')
   roles.push(['controller','CONTROLLORE']);

 if(critical.has(name))
   roles.push(['critical','CRITICO L4']);

 return roles;
}

function roleBadges(name){
 return containerRoles(name)
   .map(([cls,label])=>`<span class="role-badge ${cls}">${label}</span>`)
   .join('');
}

function renderProbeErrors(s){
 const el=$('#selfHealProbeErrors');if(!el)return;
 const open=new Set([...el.querySelectorAll('details[open]')].map(x=>x.dataset.check));
 const rows=s.probe_errors||[];
 if(!rows.length){el.innerHTML=`<p class="sub">${s.probe_errors_available?'Nessun errore di sonda registrato. Gli errori precedenti all’attivazione della raccolta non sono disponibili.':'Lettura degli errori temporaneamente non disponibile. Premi Aggiorna per riprovare.'}</p>`;return}
 const labels={failing:['bad','Guasto presente'],recovered:['good','Recuperata'],maintenance:['warn','In manutenzione'],pending:['warn','In verifica'],unknown:['','Stato attuale non verificato']};
 el.innerHTML=rows.map(r=>{const [tone,label]=labels[r.status]||labels.unknown;return `<details class="probe-error" data-check="${esc(r.check)}"${open.has(r.check)?' open':''}><summary><strong>${esc(r.check)}</strong><span class="badge ${tone}">${label}</span><span class="probe-error-date">Ultimo errore · ${esc(localDate(r.observed_at))}</span><span class="probe-error-reason">${esc(r.reason)}</span></summary><p class="sub">${esc(r.type)} · ${esc(r.target)}${r.status_observed_ts?` · Stato verificato ${esc(localDate(new Date(r.status_observed_ts*1000).toISOString()))}`:''}</p><pre class="probe-error-detail">${esc(r.detail)}</pre>${r.truncated?'<p class="sub">Dettaglio limitato agli ultimi dati conservati (16 KB).</p>':''}</details>`}).join('');
}

function renderSelfHealing(){
 if(activeView==='diagnostics')renderProbeErrors(state.selfHealing||{});
 const s=state.selfHealing||{},ok=s.overall==='ok'&&s.container_ok;
 const services=state.services||[];
 const monitoredSet=new Set(s.monitored_containers||[]);
 const monitoredServices=services.filter(x=>monitoredSet.has(x.name));

 const autoheal=services.find(x=>x.name==='autoheal');
 const autohealOk=autoheal&&serviceReady(autoheal);

 const healthCovered=monitoredServices.filter(x=>
   x.health &&
   !['none',''].includes(String(x.health).toLowerCase())
 ).length;

 const runningOnly=monitoredServices.filter(x=>x.state==='running'&&!x.health).length;
 const outside=[...monitoredSet].filter(name=>!services.some(x=>x.name===name));
 const status=ok?'OPERATIVO':s.overall==='pending'?'IN VERIFICA':s.available?'ATTENZIONE':'N/D';
 if($('#selfHealBadge')){$('#selfHealBadge').textContent=status;badge($('#selfHealBadge'),ok?'good':s.available?'warn':'')}
 const cycle=s.last_cycle_age_s!=null?(s.last_cycle_age_s<90?`${fmt(s.last_cycle_age_s,0)}s fa`:`${fmt(s.last_cycle_age_s/60,0)} min fa`):'non rilevato';
 const egress=s.network_state||s.state?.network_egress||(s.network_ok===true?'OK':s.network_ok===false?'KO':'non rilevato');
 const watchdog=s.watchdog_state||s.state?.watchdog||(s.watchdog_ok===true?'attivo':s.watchdog_ok===false?'KO':'non rilevato');
 const pubip=s.public_ip||s.state?.last_public_ip||'non registrato';
 if($('#shLastCycle'))$('#shLastCycle').textContent=cycle;
 if($('#shLevel'))$('#shLevel').textContent=s.level||'N/D';
 if($('#shNetwork'))$('#shNetwork').textContent=s.available?egress:'N/D';
 if($('#shWatchdog'))$('#shWatchdog').textContent=s.available?watchdog:'N/D';
 const ev=s.events||[];
 if($('#selfHealMiniLog'))$('#selfHealMiniLog').innerHTML=ev.slice(-6).map(e=>`<div class="compact-log-row ${esc(e.level)}"><span></span><code>${esc(e.line)}</code></div>`).join('')||'<div class="sub">Nessun evento recente.</div>';
 if($('#selfHealFullLog'))$('#selfHealFullLog').textContent=s.log||'Nessun log disponibile.';
 if($('#selfHealDiagnostics')){
  const fc=Object.entries(s.failure_counts||{}).filter(([,v])=>v!=null),cd=Object.entries(s.cooldowns||{});
  $('#selfHealDiagnostics').innerHTML=[
   ['Supervisione',s.available?(s.monitored_count||monitoredServices.length)+' servizi monitorati':'N/D'],
   ['Autoheal',!autoheal?'N/D':autohealOk?`attivo · ogni ${s.autoheal_interval||60}s`:'non attivo'],
   ['Healthcheck interni',services.length&&s.available?healthCovered+' su '+monitoredServices.length+' in elenco':'N/D'],
   ['Attivi senza healthcheck interno',services.length&&s.available?String(runningOnly):'N/D'],
   ['Monitorati fuori elenco',services.length&&s.available?outside.join(', ')||'nessuno':'N/D'],
   ['Controlli falliti',s.cycle_verified?s.failed_checks.join(', ')||'nessuno':'N/D'],
   ['In verifica o in attesa',s.cycle_verified?s.pending_checks.join(', ')||'nessuno':'N/D'],
   ['Critici L4',s.available?(s.critical_count||0)+' controlli':'N/D'],
   ['Container',s.container_state||'non rilevato'],
   ['Ultimo ciclo',cycle],
   ['Livello',s.level||'N/D'],
   ['Egress',egress],
   ['Watchdog',watchdog],
   ['IP WAN / pubblico',`${pubip}${s.public_ip_source?` · ${s.public_ip_source}`:''}`],
   ['Tentativi di recupero',!s.cycle_verified?'N/D':fc.length?fc.map(([k,v])=>`${k}: ${v}`).join(' · '):'0'],
   ['Attesa residua al campionamento',!s.cycle_verified?'N/D':cd.length?cd.map(([k,v])=>k+' · '+v+' s').join(' · '):'nessuno'],
   ['Sorgenti',`${s.state_source||'log'} · log: ${s.log_source||'non disponibile'}`]
  ].map(([k,v])=>`<div><small>${esc(k)}</small><b>${esc(v)}</b></div>`).join('')
 }
}
function renderDiagnostics(){
 if(activeView!=='diagnostics'||document.hidden)return;
 renderUnits(state.modem?.monitor||{});
 window.renderLine?.();
 const s=state.security||{},sv=state.services||[],m=state.modem||{},sh=state.selfHealing;
 const {run,prob,starting}=serviceSummary(sv);
 const fresh=m.ts&&Date.now()/1000-m.ts<60;
 const modem=fresh&&m.status;
 const checked=svc=>!svc?null:serviceIssue(svc)?false:serviceReady(svc)?true:null;
 const checks=[
  ['Modem',modem?modem.state==='connected':null,modem?.state||'stato non disponibile'],
  ['Containers',!sv.length?null:prob?false:starting?null:true,sv.length?run+'/'+sv.length+' in esecuzione · '+prob+' problemi'+(starting?' · '+starting+' in avvio':''):'dati non disponibili'],
  ['CrowdSec',s.crowdsec_ok,s.crowdsec_ok?'attivo':s.crowdsec_ok===false?'KO':'da verificare'],
  ['Firewall bouncer',s.bouncer_ok,s.bouncer_ok?'attivo':s.bouncer_ok===false?'KO':'da verificare'],
  ['Speedtest CLI',state.speed?.available,!state.speed?'da verificare':state.speed.available?'disponibile':'non disponibile'],
  ['SMS collector',state.smsStatus?.collector_healthy,!state.smsStatus?'da verificare':state.smsStatus.collector_healthy?'attivo via ModemManager':state.smsStatus.log_present?'log presente ma non recente':'log assente'],
  ['Canale modem',modem?true:null,modem?'ModemManager / D-Bus':'nessun dato recente'],
  ['Self-Healing',!sh?.available||sh.overall==='pending'?null:sh.container_ok===true&&sh.overall==='ok',
   !sh?.available?'dati non disponibili':sh.overall==='ok'?'operativo · '+sh.level:sh.overall==='pending'?'in verifica':'da controllare']
 ];
 if(!PDM.live)checks.push([PDM.preview?'Demo nel browser':'Demo locale',!!modem,'Radio, rete e host simulati']);
 for(const svc of sv.filter(x=>x.metadata?.diagnostic)){
  checks.push([svc.metadata.title||svc.name,checked(svc),'servizio '+(svc.health||svc.state)])
 }
 const requirements=['modem','management','security','firewall','modem','sms','modem','recovery'];
 $('#healthChecks').innerHTML=checks.filter((x,i)=>enabled(requirements[i])).map(([n,ok,d])=>`<div class="svc"><div><strong><span class="led ${ok==null?'warn':ok?'good':'bad'}"></span>${esc(n)}</strong><small>${esc(d)}</small></div><b>${ok==null?'N/D':ok?'OK':'KO'}</b></div>`).join('');
 const ev=[];(s.recent_alerts||[]).slice(0,8).forEach(a=>ev.push({t:a.created_at,msg:`CrowdSec · ${a.scenario||'alert'} · ${a.value||''}`,c:'warn'}));sv.filter(serviceIssue).forEach(x=>ev.push({t:'ora',msg:`Containers · ${x.name}: ${x.state==='running'?x.health:x.state}`,c:'bad'}));(m.errors||[]).forEach(e=>ev.push({t:'ora',msg:`Modem · ${e}`,c:'bad'}));(s.errors||[]).forEach(e=>ev.push({t:'ora',msg:`Sicurezza · ${e}`,c:'warn'}));$('#diagEvents').innerHTML=ev.length?ev.map(e=>`<div class="event ${e.c}"><b>${esc(e.msg)}</b><br><small>${esc(e.t||'')}</small></div>`).join(''):'<div class="sub">Nessun evento recente nelle fonti disponibili.</div>'}
function render(){
 if(document.hidden)return;
 if(activeView==='overview'){renderModem();renderDocker();renderSecurity();renderSystem();renderNetwork();renderSpeed();renderSelfHealing()}
 else if(activeView==='connection'){renderModem();renderNetwork();renderSystem();renderSpeed()}
 else if(activeView==='security')renderSecurity();
 else if(activeView==='diagnostics')renderDiagnostics();
 else if(activeView==='docker')renderDocker();
 else if(activeView==='sms')renderSMS();
}
let activeView='overview';
const viewRefreshes=new Map();
const lastRequests=new Map();
async function settleMap(entries){
 entries=entries.filter(([key])=>enabled(moduleFor[key]) && !(key==='speed'&&(startingTest||state.speed?.running)));
 const request=Symbol();
 for(const [key] of entries)lastRequests.set(key,request);
 const results=await Promise.allSettled(entries.map(x=>get(x[1])));
 results.forEach((result,i)=>{
  const [key,,apply]=entries[i];
  if(lastRequests.get(key)!==request)return;
  if(result.status==='fulfilled'){apply(result.value);return}
  if(key==='services'){lastEngineAge=null;state.services=[];state.stats={}}
  else if(key==='stats')state.stats={};
  else if(key==='speed'&&state.speed?.running)missedSpeed=true;
  else if(['selfHealing','security','speed','smsStatus','system','network'].includes(key))state[key]=null;
 })
}
async function refreshOverview(){await settleMap([
 historyRequest(),['status','/api/status',updateModem],
 ['services','/api/services',updateServiceList],
 ['security','/api/security',v=>state.security=v],
 ['system','/api/system',v=>state.system=v],
 ['network','/api/network',v=>state.network=v],
 ['selfHealing','/api/self-healing?compact=true',v=>state.selfHealing=v],
 ['speed','/api/speedtest',syncSpeed],
 ['speedHistory','/api/speedtest/history',v=>state.speedHistory=v.results||[]]
]);render()}
function refreshView(view=activeView){
 if(viewRefreshes.has(view))return viewRefreshes.get(view);
 window.extraView?.(view);
 const task=refreshViewData(view).finally(()=>viewRefreshes.delete(view));
 viewRefreshes.set(view,task);return task;
}
async function refreshViewData(view){
 if(view==='overview')return await refreshOverview();
 if(view==='connection'){await settleMap([historyRequest(),['status','/api/status',updateModem],['network','/api/network',v=>state.network=v],['system','/api/system',v=>state.system=v],['speed','/api/speedtest',syncSpeed],['speedHistory','/api/speedtest/history',v=>state.speedHistory=v.results||[]]]);renderModem();renderNetwork();renderSystem();renderSpeed();return}
 if(view==='docker'){await settleMap([['system','/api/system',v=>state.system=v],['selfHealing','/api/self-healing?compact=true',v=>state.selfHealing=v],['services','/api/services',updateServiceList],['stats','/api/services/stats',v=>state.stats=v.stats||{}],['docker','/api/docker',v=>state.docker=v]]);renderDocker();renderDiagnostics();return}
 if(view==='security'){await settleMap([['security','/api/security',v=>state.security=v]]);renderSecurity();sourceDirectory.refresh(state.security);renderDiagnostics();return}
 if(view==='sms'){await loadSmsThreads();return}
 if(view==='diagnostics'){await settleMap([['status','/api/status',updateModem],['services','/api/services',updateServiceList],['security','/api/security',v=>state.security=v],['smsStatus','/api/sms/status',v=>state.smsStatus=v],['speed','/api/speedtest',syncSpeed],['selfHealing','/api/self-healing?tail=60',v=>state.selfHealing=v]]);renderSelfHealing();renderDiagnostics();return}
}
async function refreshCore(){return refreshView(activeView)}
let liveSocket=null,reconnectTimer=null,reconnectDelay=1000,lastLiveMessage=0;
let historyCursor=null;
function historyRequest(){
 const before=state.modem;
 const url='/api/history'+(historyCursor==null?'':'?since='+encodeURIComponent(historyCursor));
 return ['history',url,h=>{
  const points=h.points||[];
  if(h.reset){
   // Keep only a sample received via WebSocket during this request.
   state.history=state.modem!==before&&state.modem?.point?[state.modem.point]:[];
   historyCursor=null;
  }
  if(points.length){
   historyCursor=points.at(-1).ts;
   mergeHistory(points);
  }
 }];
}
function mergeHistory(points){
 const limit=state.modem?.history_limit||720;
 if(points.length===1&&Number.isFinite(points[0]?.ts)&&(!state.history.length||points[0].ts>state.history.at(-1).ts)){
  state.history.push(points[0]);
  if(state.history.length>limit)state.history.splice(0,state.history.length-limit);
  return;
 }
 const byTime=new Map();
 for(const p of [...state.history,...points])if(Number.isFinite(p?.ts))byTime.set(p.ts,p);
 state.history=[...byTime.values()].sort((a,b)=>a.ts-b.ts).slice(-(state.modem?.history_limit||720));
}
function updateModem(m){
 if(!Number.isFinite(m?.ts)||m.ts<(state.modem?.ts||0))return;
 state.modem=m;
 if(m.point)mergeHistory([m.point]);
 renderModem();renderDiagnostics();
}
function liveStatus(text,ok=false){
 $('#liveDot').className=ok?'dot good':'dot bad';
 $('#liveText').textContent=text;
}
function retryLive(){
 clearTimeout(reconnectTimer);
 if(navigator.onLine===false){liveStatus('offline');return}
 liveStatus('riconnessione…');
 const wait=Math.min(30000,Math.round(reconnectDelay*(.85+.30*Math.random())));
 reconnectDelay=Math.min(reconnectDelay*2,30000);
 reconnectTimer=setTimeout(connectWS,wait);
}
function connectWS(){
 if(PDM.preview){
  liveStatus('Dati simulati',true);
  PDM.preview.subscribe(updateModem);
  return;
 }
 if(navigator.onLine===false){liveStatus('offline');return}
 if(liveSocket)return;
 clearTimeout(reconnectTimer);
 const proto=location.protocol==='https:'?'wss':'ws';
 let ws;
 try{ws=new WebSocket(proto+'://'+location.host+'/ws')}catch{retryLive();return}
 liveSocket=ws;
 let received=false;
 const deadline=setTimeout(()=>drop(),12000);
 const heartbeat=setInterval(()=>{
  if(ws!==liveSocket||ws.readyState!==1)return;
  if(Date.now()-lastLiveMessage>45000){drop();return}
  try{ws.send('ping')}catch{drop()}
 },15000);
 function drop(){
  clearInterval(heartbeat);clearTimeout(deadline);
  if(liveSocket!==ws)return;
  liveSocket=null;
  try{ws.close()}catch{}
  retryLive();
 }
 ws.onopen=()=>{
  if(ws!==liveSocket)return;
  clearTimeout(deadline);lastLiveMessage=Date.now();
 };
 ws.onmessage=e=>{
  if(ws!==liveSocket)return;
  let p;
  try{p=JSON.parse(e.data)}catch{return}
  if(p?.type!=='modem'||!Number.isFinite(p.data?.ts))return;
  lastLiveMessage=Date.now();
  if(!received){
   received=true;reconnectDelay=1000;liveStatus('live',true);
   if(state.modem&&!viewRefreshes.has(activeView)&&['connection','overview'].includes(activeView))settleMap([historyRequest()]).then(renderModem).catch(()=>{});
  }
  updateModem(p.data);
 };
 ws.onclose=ws.onerror=drop;
}
window.addEventListener('offline',()=>{
 if(PDM.preview)return;
 clearTimeout(reconnectTimer);
 if(liveSocket)liveSocket.onclose();
 liveStatus('offline');
});
async function showDetails(name){try{const d=await get(`/api/services/${encodeURIComponent(name)}`);$('#modalTitle').textContent=name;$('#modalBody').innerHTML=`<div class="details">${Object.entries(d.details||{}).filter(([k])=>!['mounts','ports','metadata'].includes(k)).map(([k,v])=>`<div><small>${esc(k)}</small><b>${esc(typeof v==='object'?JSON.stringify(v):v)}</b></div>`).join('')}</div><pre>${esc(JSON.stringify({etichette:d.details?.metadata,ports:d.details?.ports,mounts:d.details?.mounts,stats:displayStats(d.stats)},null,2))}</pre>`;$('#modal').classList.add('show')}catch(e){toast(e.message,true)}}
async function showLogs(name){try{const d=await get(`/api/services/${encodeURIComponent(name)}/logs?tail=500`);$('#modalTitle').textContent=`Log · ${name}`;$('#modalBody').innerHTML=`<pre>${esc(d.logs||'')}</pre>`;$('#modal').classList.add('show')}catch(e){toast(e.message,true)}}
document.addEventListener('click',e=>{const row=e.target.closest('[data-sms-thread]');if(row){openSmsThread(row.dataset.smsThread)}});
function initDockerSortHeaders(){
 const table=$('#dockerRows')?.closest('table');if(!table)return;
 const defs=[['name','Servizio'],['state','Stato'],['cpu','CPU'],['ram','RAM'],['network','RX/TX']];
 defs.forEach(([key,label],i)=>{
  const th=table.tHead.rows[0].cells[i],on=dockerSort.key===key;
  let btn=th.querySelector('button');
  if(!btn){
   btn=document.createElement('button');btn.type='button';btn.className='sort-column';
   btn.setAttribute('aria-label','Ordina per '+label);
   th.replaceChildren(btn);th.scope='col';
   btn.onclick=()=>{
    if(dockerSort.key===key)dockerSort.dir*=-1;else dockerSort={key,dir:1};
    renderDockerTable();initDockerSortHeaders();
   };
  }
  if(on)th.setAttribute('aria-sort',dockerSort.dir===1?'ascending':'descending');
  else th.removeAttribute('aria-sort');
  btn.textContent=label+(on?(dockerSort.dir===1?' ↑':' ↓'):' ↕');
 });
}
document.addEventListener('click',async e=>{const b=e.target.closest('button');if(!b)return;if(b.dataset.view){
 if(!enabled(moduleFor[b.dataset.view]))return;
 const changed=activeView!==b.dataset.view;
 activeView=b.dataset.view;$$('#nav button').forEach(x=>{x.classList.toggle('active',x===b);if(x===b)x.setAttribute('aria-current','page');else x.removeAttribute('aria-current')});$$('.view').forEach(x=>x.classList.toggle('active',x.id===b.dataset.view));const names={overview:'Panoramica',connection:'Connessione',docker:'Containers',security:'Sicurezza',sms:'SMS',telephone:'Telefono',reliability:'Affidabilità',diagnostics:'Diagnostica'};const ht=document.querySelector('.header-title h2');if(ht)ht.textContent=names[activeView]||'Dashboard';window.telephoneViewChanged?.(activeView);
 if(changed&&window.scrollY>0)window.scrollTo({top:0,behavior:'instant'});
 // Disegna subito alla dimensione attuale, anche se il recupero dei dati è ancora in corso.
 if(changed&&(activeView==='overview'||activeView==='connection'))renderModem();
 if(changed&&activeView==='connection')renderSpeed();
 refreshView(activeView);return}if(b.dataset.detail)return showDetails(b.dataset.detail);if(b.dataset.log)return showLogs(b.dataset.log);for(const a of ['restart','start','stop'])if(b.dataset[a]){const n=b.dataset[a];if((a==='stop'||a==='restart')&&!confirm(`${a==='stop'?'Fermare':'Riavviare'} ${n}?`))return;try{await post(`/api/services/${encodeURIComponent(n)}/${a}`);toast(`${n}: ${a} richiesto`);setTimeout(()=>refreshView(activeView),1200)}catch(err){toast(err.message,true)}return}});
initDockerSortHeaders();$('#dockerSearch').addEventListener('input',()=>{renderDockerTable();initDockerSortHeaders()});$('#dockerFilter').addEventListener('change',()=>{renderDockerTable();initDockerSortHeaders()});$('#modalClose').onclick=()=>$('#modal').classList.remove('show');$('#modal').addEventListener('click',e=>{if(e.target.id==='modal')$('#modal').classList.remove('show')});
async function requestManual(action,label,success){
 if(manualPending||!confirm(label+' La connessione verrà interrotta temporaneamente.'))return;
 manualPending=true;renderManual(state.modem||{});
 try{
  const path='/api/actions/'+action;
  let result;
  try{result=await post(path)}
  catch(e){
   if(!e.confirmUnavailable)throw e;
   if(!confirm(e.message+' Potresti interrompere una chiamata. Procedere comunque?'))return;
   result=await post(path,{confirm_unavailable:true});
  }
  toast(result.ok?success:result.error,!result.ok);
 }catch(e){toast(e.message,true)}
 finally{manualPending=false;renderManual(state.modem||{})}
}
$('#reconnectBtn').onclick=()=>requestManual('reconnect','Riconnettere il modem?','Riconnessione completata');
$('#resetBtn').onclick=()=>requestManual('reset','Eseguire il reset hardware del modem?','Reset completato');
$('#speedBtn').onclick=async()=>{
 if(startingTest||state.speed?.running)return;
 const raw=$('#rawSpeed');
 startingTest=true;$('#speedBtn').disabled=true;
 try{
  lastRequests.delete('speed');
  const result=await post('/api/speedtest/start'+(PDM.sqm&&raw.checked&&!raw.disabled?'?raw=true':''));
  lastRequests.delete('speed');syncSpeed(result);toast('Speedtest avviato')
 }catch(e){toast(e.message,true)}
 finally{raw.checked=false;startingTest=false;renderSpeed();window.updateSQM?.()}
};
$('#smsSearch').addEventListener('input',()=>{const query=$('#smsSearch').value.trim(),version=++smsSearchVersion;clearTimeout(smsSearchTimer);if(!query){state.smsSearchResults=null;renderSMS();return}smsSearchTimer=setTimeout(async()=>{try{const r=await get(`/api/sms/search?q=${encodeURIComponent(query)}`);if(version!==smsSearchVersion)return;state.smsSearchResults=window.telephoneSmsMatches?.(r.results||[],query)||r.results||[];renderSMS()}catch{if(version===smsSearchVersion)toast('Ricerca SMS non disponibile. Riprova.',true)}},250)});
$('#smsRefreshBtn').onclick=()=>loadSmsThreads();
$('#smsNewBtn').onclick=()=>{$('#smsRecipientForm').hidden=false;$('#smsRecipient').focus()};
$('#smsReplyForm').addEventListener('submit',sendSmsReply);
$('#smsDeleteBtn').onclick=async()=>{
 const number=state.smsSelected;
 if(!number||state.smsThread?.id!==number||!confirm(`Eliminare la conversazione con ${number}?`))return;
 const selection=smsSelectionVersion;
 try{
  await del(`/api/sms/threads/${encodeURIComponent(number)}`);
  if(smsSelectionVersion===selection){$('#smsReplyText').value='';selectSmsThread(null)}
  smsDrafts.delete(number);
  toast('Conversazione eliminata');
  await loadSmsThreads();
 }catch(e){toast(e.message,true)}
};
$('#smsLogBtn').onclick=async()=>{try{const d=await get('/api/sms/log?tail=150');$('#modalTitle').textContent='Log SMS collector';$('#modalBody').innerHTML=`<pre>${esc(d.log||'')}</pre>`;$('#modal').classList.add('show')}catch(e){toast(e.message,true)}};
if($('#selfHealOpenLog'))$('#selfHealOpenLog').onclick=async()=>{try{state.selfHealing=await get('/api/self-healing?tail=120');$('#modalTitle').textContent='Log Self-Healing';$('#modalBody').innerHTML=`<pre>${esc(state.selfHealing.log||'Nessun log')}</pre>`;$('#modal').classList.add('show');renderSelfHealing()}catch(e){toast(e.message,true)}};
if($('#selfHealRefresh'))$('#selfHealRefresh').onclick=async()=>{try{state.selfHealing=await get('/api/self-healing?tail=120');renderSelfHealing();toast('Self-Healing aggiornato')}catch(e){toast(e.message,true)}};
let resizeTimer;window.addEventListener('resize',()=>{clearTimeout(resizeTimer);resizeTimer=setTimeout(()=>{if(activeView==='overview'||activeView==='connection'||activeView==='security')render()},180)});connectWS();refreshView('overview');setInterval(()=>{if(document.visibilityState==='visible'&&activeView==='sms')refreshView('sms')},15000);setInterval(()=>{if(document.visibilityState==='visible'&&activeView!=='sms')refreshView(activeView)},45000);setInterval(async()=>{if(state.speed?.running){try{state.speed=await get('/api/speedtest');renderSpeed();if(!state.speed.running){const h=await get('/api/speedtest/history');state.speedHistory=h.results||[];renderSpeed()}}catch{}}},1800);

function resumeView(){if(document.visibilityState!=='visible')return;if(liveSocket&&liveSocket.readyState===1&&Date.now()-lastLiveMessage>45000)liveSocket.onclose();connectWS();refreshView(activeView)}
document.addEventListener('visibilitychange',resumeView);window.addEventListener('online',resumeView);

window.addEventListener('pageshow',e=>{if(e.persisted)resumeView()});

function renderMonitor(m){
 const v=m.monitor||{}, now=m.ts||Date.now()/1000;
 const hour=t=>new Date(t*1000).toLocaleTimeString('it-IT',{hour:'2-digit',minute:'2-digit',second:'2-digit'});
 const span=n=>n<60?Math.max(0,Math.round(n))+' s':Math.floor(n/60)+' min';
 const info=!PDM.live?'Demo · misure LTE e 5G simulate':v.measured?'5G misurato':v.nsa===true?'5G disponibile · nessuna misura':v.valid?'5G senza misure':'Misure non disponibili';
 const last=!v.measured&&v.last?' · ultima misura '+hour(v.last):'';
 $('#nrMini').textContent=info+last;
 if(activeView==='overview'){renderUnits(v);return}
 $('#nrStatus').textContent=info+last+(v.traffic!=null?' · traffico '+fmt(v.traffic,2)+' Mbit/s':'');
 if(!PDM.mimo){
 const bands=$('#caBands');bands.replaceChildren();
 for(const b of v.bands||[]){
  const el=document.createElement('span');
  el.textContent=b.band+(b.width?' · '+b.width+' MHz':'')+' · '+({primary:'principale',active:'aggregata attiva',standby:'in attesa',unknown:'stato non noto'})[b.state];
  if(['primary','active'].includes(b.state))el.className='live';
  bands.append(el);
 }
 if(!bands.childElementCount)bands.textContent=PDM.live?'Bande LTE non disponibili':'Demo · '+(m.status?.bands||[]).join(' · ');
 }
 const item=(parent,heading,detail,cls='')=>{
  const row=document.createElement('div'),b=document.createElement('b'),s=document.createElement('span');
  row.className='nr-item '+cls;b.textContent=heading;s.textContent=detail;row.append(b,s);parent.append(row);
 };
 const calls=$('#nrCalls'),events=$('#nrMissing');
 calls.replaceChildren();events.replaceChildren();
 for(const c of v.calls||[]){
  const delta=c.return!=null?c.return-c.end:null;
  const before=c.before==null?'Prima · dati insufficienti':c.before?'Prima · 5G misurato':'Prima · 5G senza misure';
  const after=delta==null?(v.valid?'Nessuna misura da '+span(now-c.end):'Verifica sospesa'):delta<=6?'5G presente al primo controllo':(c.before?'5G rilevato dopo ':'Prima misura dopo ')+span(delta);
  item(calls,hour(c.end)+' · '+after,before+(c.peak!=null?' · picco '+fmt(c.peak,2)+' Mbit/s':'')+(c.gap?' · stima':''),delta==null?'warning':'');
 }
 if(!calls.childElementCount)calls.textContent=!enabled('voice')?'Profilo voce disattivato':v.phone?'Nessuna conversazione nelle ultime 24 ore':'Telefono non raggiungibile';
 for(const e of v.events||[]){
  item(events,hour(e.start)+' → '+(e.end?hour(e.end):v.valid?'in corso':'da verificare'),span((e.end||now)-e.start)+(e.gap?' · stima':'')+(e.peak!=null?' · picco '+fmt(e.peak,2)+' Mbit/s':''),e.end?'':'warning');
 }
 if(!events.childElementCount)events.textContent='Nessuna perdita di misure registrata';
}
function renderUnits(v){
 const units=$('#unitCheck'),mini=$('#unitMini');units.replaceChildren();
 mini.hidden=!enabled('security');
 if(mini.hidden)return;
 let ok=true;
 for(const [name,title] of [['crowdsec','CrowdSec'],['crowdsec-firewall-bouncer','Firewall CrowdSec']]){
   if(name!=='crowdsec'&&!enabled('firewall'))continue;
   const u=v.units?.[name]||{},good=['healthy','running'].includes(u.health)&&(!u.unit_configured||u.unit==='active');
   ok=ok&&good;
   const row=document.createElement('div'),heading=document.createElement('strong'),status=document.createElement('span'),detail=document.createElement('small');
   row.className='unit-card';row.dataset.ok=String(good);
   heading.textContent=title;
   status.textContent=good?'Operativo':'Da verificare';
   detail.textContent=({healthy:'Servizio sano',unhealthy:'Servizio in errore',running:'Servizio avviato',exited:'Servizio fermo',starting:'Servizio in avvio'}[u.health]||'Stato sconosciuto');
   if(u.unit_configured)detail.textContent+=' · systemd '+(u.unit==='unknown'?'da verificare':u.unit);
   row.append(heading,status,detail);units.append(row);
 }
 mini.textContent=ok?'CrowdSec · operativo':'CrowdSec · verifica in Diagnostica';
 mini.classList.toggle('warning',!ok);
}

// Protection report. Only fetch when visible. Never render server HTML.
;(() => {
 const node = id => document.getElementById(id);
 const card = node('protection');
 if (!card) return;
 const panel = node('protectBody'), stamp = node('protectStamp');
 const labels = {api:'CrowdSec',appsec:'AppSec',web:'Filtro HTTP',filter:'Firewall',clients:'Bouncer',
  routes:'Rotte Caddy',logs:'Acquisizione',chains:'Catene',sets:'Decisioni sincronizzate',policy:'Configurazione',enforcement:'Regole attive',
  history:'Storico',delivery:'Avvisi',hub:'Regole Hub'};
 const add = (parent,tag,text='',cls='') => {
  const item=document.createElement(tag);item.className=cls;item.textContent=text;parent.append(item);return item;
 };
 const time = ts => new Date(ts*1000).toLocaleTimeString('it-IT');
 // Keep disclosures and focus in place when the protection report refreshes.
 const overview=add(panel,'div','','protect-overview');
 const checks=add(overview,'details','','protect-checks');
 const checkSummary=add(checks,'summary'),tags=add(checks,'div','','protect-tags');
 const hub=add(overview,'p','','protect-hub');
 const grid=add(panel,'div','','protect-grid');
 const expiry=add(panel,'details','','protect-expiry');
 const summary=add(expiry,'summary');
 add(summary,'span','Prossime scadenze');
 const shown=add(summary,'span','','protect-count');
 const list=add(expiry,'ol');
 list.tabIndex=0;
 const review=add(panel,'p','','protect-review');
 let lastIssues='';
 function meter(parent,label,value,max){
  // Keep the native accessible value. Draw both orientations consistently.
  const track=add(parent,'span','','protect-track');
  const bar=add(track,'meter');
  bar.max=Math.max(max,1);bar.value=value;bar.setAttribute('aria-label',label);
  track.style.setProperty('--level',100*bar.value/bar.max+'%');
 }
 function blockCount(key,title,value){
  const box=add(grid,'div','','protect-total protect-'+key);
  const icon=add(box,'span');
  icon.setAttribute('aria-hidden','true');
  const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');
  svg.setAttribute('viewBox','0 0 24 24');
  const path=document.createElementNS(svg.namespaceURI,'path');
  path.setAttribute('d',key==='web'
   ?'M3 12h18M12 3a9 9 0 1 1 0 18 9 9 0 1 1 0-18M12 3c-5 5-5 13 0 18 5-5 5-13 0-18'
   :'M3 5h18v14H3zM3 10h18M3 14h18M9 5v5m6 0v4m-6 0v5');
  svg.append(path);icon.append(svg);
  add(box,'b',title);
  add(box,'strong',String(value));
 }
 function remaining(expires,now){
  const minutes=Math.ceil((expires-now)/60);
  if(minutes<=0)return 'in verifica';
  if(minutes<60)return minutes+' min';
  return Math.floor(minutes/60)+' h'+(minutes%60?' '+minutes%60+' min':'');
 }
 function display(d) {
  panel.hidden=!d.available;
  if (!d.available) {stamp.textContent=d.stale?'Dati scaduti · controlla self-healing':'Monitoraggio non disponibile';return}
  stamp.textContent='Verifica delle '+time(d.at);
  const keys=Object.keys(d.checks),issues=keys.filter(k=>d.checks[k]!==true);
  checkSummary.textContent=(keys.length-issues.length)+'/'+keys.length+' controlli superati';
  checks.classList.toggle('has-issues',issues.length>0);
  if(issues.length&&lastIssues!==issues.join())checks.open=true;
  lastIssues=issues.join();
  tags.replaceChildren();
  for(const [key,value] of Object.entries(d.checks)){
   const txt=value===true?'OK':value===false?'anomalia':'da verificare';
   const last=d.sync[key]?' · '+time(d.sync[key]):'';
   add(tags,'span',labels[key]+' · '+txt+last,value===true?'protect-ok':'protect-issue');
  }
  hub.textContent='';
  if (d.hub) {
   const h=d.hub, date=t=>new Date(t*1000).toLocaleString('it-IT',{day:'2-digit',month:'2-digit',hour:'2-digit',minute:'2-digit'});
   const info=[];
   if(h.success)info.push('Ultimo aggiornamento Hub · '+date(h.success));
   if(h.attempts)info.push('Tentativi falliti · '+h.attempts);
   if(h.stage)info.push('Fase · '+h.stage);
   if(h.restore)info.push('Ripristino · '+h.restore);
   if(h.hold)info.push('Verifica manuale richiesta');
   else if(h.next)info.push('Prossimo controllo dal '+date(h.next));
   hub.textContent=info.join('  ·  ');
  }
  grid.hidden=!d.checks.history;
  grid.replaceChildren();
  expiry.hidden=!d.checks.history||!d.blocks.length;
  review.classList.remove('has-issues');
  if (!d.checks.history) {review.textContent='Decisioni e storico non disponibili';return}

  blockCount('web','Blocchi HTTP',d.web);
  blockCount('firewall','Blocchi firewall locali',d.firewall);
  // The supervisor supplies the next 20 expiries across both kinds combined.
  shown.textContent=d.blocks.length+' di '+(d.web+d.firewall);
  const offset=list.scrollTop,now=Math.floor(Date.now()/1000);
  list.replaceChildren();
  for(const b of d.blocks){
   const row=add(list,'li');
   add(row,'span',b.kind==='web'?'HTTP':'Firewall','protect-kind protect-'+b.kind);
   add(row,'span',b.reason);
   add(row,'b',remaining(b.expires,now));
  }
  list.scrollTop=offset;
  const history=add(grid,'div','','protect-history');add(history,'b','Eventi · 7 giorni UTC');
  const chart=add(history,'div','','protect-days');
  d.days.forEach((v,i)=>{
   const col=add(chart,'div');
   const date=new Date((d.at-(6-i)*86400)*1000);
   add(col,'small',String(v));
   meter(col,date.toISOString().slice(0,10),v,Math.max(...d.days));
   add(col,'small',date.toLocaleDateString('it-IT',{weekday:'short',timeZone:'UTC'}));
  });
  const cats=add(grid,'div','','protect-categories');add(cats,'b','Categorie');
  const values=Object.entries(d.categories).sort((a,b)=>b[1]-a[1]);
  if(!values.length)add(cats,'div','Nessun evento');
  for(const [key,v] of values){
   const line=add(cats,'div','','protect-bar');add(line,'span',key);
   meter(line,key,v,values[0][1]);
   add(line,'span',String(v));
  }
  const hints=Object.entries(d.review).map(([k,v])=>k+' ('+v+')');
  review.classList.toggle('has-issues',hints.length>0);
  review.textContent=hints.length?'Possibili falsi positivi da verificare · '+hints.join(', '):'Nessun possibile falso positivo negli ultimi 7 giorni.';
 }
 let busy=false,last=0;
 async function refresh(){
  if(document.hidden||!card.getClientRects().length||busy||Date.now()-last<30000)return;
  busy=true;last=Date.now();
  try{
   const res=await fetch('/api/security/protection',{redirect:'error',cache:'no-store',signal:AbortSignal.timeout(6000)});
   if(!res.ok)throw Error();
   display(await res.json());
  }catch{display({})}finally{busy=false}
 }
 const button=node('showProtection');
 if(button){
  button.onclick=()=>{node('prefs').close();node('securityDialog').showModal();refresh()};
  node('closeProtection').onclick=()=>node('securityDialog').close();
 }
 new IntersectionObserver(rows=>{if(rows.some(r=>r.isIntersecting))refresh()}).observe(card);
 document.addEventListener('visibilitychange',refresh);
 setInterval(refresh,30000);
})();

/* Reliability view */

;(()=>{
 const el=id=>document.getElementById(id);
 const elapsed=seconds=>{
  if(!Number.isFinite(seconds))return '—';
  if(seconds>0&&seconds<1)return '< 1 s';
  const n=Math.round(seconds);
  return [n>=3600?Math.floor(n/3600)+' h':'',n>=60?Math.floor(n%3600/60)+' min':'',n%60+' s'].filter(Boolean).join(' ');
 };
 const root=el('reliabilityPanel');
 if(!root)return;
 const labels={armed:'Armato',disabled:'Disabilitato',locked:'Blocco attivo',learning:'Apprendimento',
  waiting:'In attesa',healthy:'Regolare',verified:'Verificato',held:'In pausa',pending:'In verifica',
  veto:'Intervento inibito',esp_veto:'Intervento inibito',sent_unverified:'Da confermare',
  cooldown:'In pausa',quiet:'In attesa',blocked:'Bloccato',inhibited:'Inibito',observing:'Osservazione',
  overdue:'Recupero in attesa',running:'In corso',failed:'Errore',checking:'In verifica',ok:'Regolare',unverified:'Esito non verificato',
  rollback:'Ripristino eseguito',rollback_failed:'Ripristino fallito'};
 const fmt=(n,unit='',digits=1)=>Number.isFinite(n)?n.toLocaleString('it-IT',{maximumFractionDigits:digits})+unit:'—';
 const stamp=(s,time=true)=>new Date(s*1000).toLocaleString('it-IT',time?{day:'2-digit',month:'short',hour:'2-digit',minute:'2-digit'}:{day:'2-digit',month:'short'});
 const duration=n=>!Number.isFinite(n)?'—':n<60?fmt(n,' s'):n<3600?fmt(n/60,' min'):fmt(n/3600,' h');
 const text=(tag,value,cls='')=>{const x=document.createElement(tag);x.textContent=value;x.className=cls;return x};
 const row=(node,label,value,cls='')=>{
  const wrap=text('div','','rel-row');wrap.append(text('span',label),text('b',value,cls));node.append(wrap)
 };
 function status(node,label,v){
  row(node,label,labels[v]||'Dato assente',['armed','ok','verified','healthy'].includes(v)?'good':
    ['failed','overdue','rollback_failed'].includes(v)?'bad':'quiet')
 }
 function render(d){
  const pct=n=>n>99.99&&n<100?'>99,99%':n>0&&n<.01?'<0,01%':fmt(n,'%',2);
  el('relWan').textContent=pct(d.availability);
  el('relCount').textContent=(d.last||d.count)?fmt(d.count):'—';
  el('relMttr').textContent=elapsed(d.mttr);
  el('relCoverage').textContent=pct(d.coverage);
  el('relStart').textContent=d.days===1?'24 ore fa':stamp(d.now-d.days*86400,false);
  const track=el('relTrack');
  track.replaceChildren(...d.bins.map((b,i)=>{
   const bar=text('i','',!b.n?'':b.up===b.n?'up':'loss');
   bar.title=stamp(d.now-(24-i)*d.days*3600)+' · '+(b.n?pct(100*b.up/b.n):'Senza dati');
   return bar
  }));
  track.setAttribute('aria-label',(d.last||d.count)?'Intervalli con perdite su 24 · '+d.bins.filter(b=>b.up<b.n).length:'Nessuna misura WAN');
  el('relCaption').textContent=(d.last||d.count)?
    'Tempo WAN offline · '+elapsed(d.down_seconds)+' · Ripristini completi · '+(d.completed??'—')+
    '. I periodi senza riscontri sono esclusi. Le cadute Ethernet sono conteggiate a parte.':
    'Nessuna misura WAN';
  const power=el('relPower'),p=d.power,s=d.summary;
  power.replaceChildren();
  if(d.observed){
   row(power,'Corrente dichiarata all’avvio',p.current?fmt(p.current/1000,' A'):'—');
   row(power,'Temperatura · picco',fmt(p.temp,' °C')+' · '+fmt(s.peak,' °C'));
   row(power,'Frequenze CPU · MHz',p.cores?.map(v=>fmt(v)).join(' / ')||'—');
   row(power,'Tensione minima',fmt(s.vmin,' V',3));
   row(power,'Alimentazione',!Number.isInteger(p.flags)?'—':p.flags&1?'Sottotensione':p.flags&4?'CPU limitata':p.flags&0x50000?'Anomalia dal boot':'Regolare',p.flags&5?'bad':'');
   row(power,'Reset · codice firmware',fmt(p.reset));
  }else power.append(text('p','Telemetria del Raspberry assente o scaduta.'));
  if(s.low||s.usb||s.throttled){
   power.append(text('p','Campioni con sottotensione '+s.low+' · CPU limitata '+s.throttled+' · segnalazione USB '+s.usb+'. Traffico massimo concomitante '+fmt(s.concurrent,' Mbps')+'.'));
  }
  const m=d.resources||{};
  if(m.available!=null)row(power,'RAM disponibile',fmt(m.available,' MiB'));
  if(m.swap_total>0)row(power,'Swap utilizzata',fmt(m.swap_used)+' / '+fmt(m.swap_total,' MiB'));
  if(m.zram!=null)row(power,'RAM usata da zram',fmt(m.zram,' MiB'));
  if(m.swap_io!=null)row(power,'Scambio nell’intervallo',fmt(m.swap_io,' MiB'));
  if(m.psi!=null)row(power,'Attesa memoria · 10 s',fmt(m.psi,'%'));
  if(m.oom!=null)row(power,'Processi terminati per memoria',fmt(m.oom),m.oom?'bad':'');
  if(m.scan_min!=null){
   row(power,'Minimo RAM durante la scansione',fmt(m.scan_min,' MiB'));
   if(m.scan_oom!=null)row(power,'OOM durante la scansione',fmt(m.scan_oom),m.scan_oom?'bad':'');
   if(m.scan_io!=null)row(power,'Picco scambio per intervallo',fmt(m.scan_io,' MiB'));
  }
  const duo=el('relDuo');duo.replaceChildren();
  status(duo,'Router',d.duo.router);status(duo,'Modem',d.duo.modem);
  for(const [k,v] of Object.entries(d.checks))status(duo,({termix:'Termix',hbbs:'RustDesk · ID',hbbr:'RustDesk · relay',dns:'DNS locale',scan:'Scansione ClamAV',acl:'Permessi ntfy'})[k],v);
  if(d.duo.modem==='disabled')duo.append(text('p','Recupero esterno del modem disabilitato. Il controllo software è separato.'));
  if(m.export)row(duo,'Esportazione backup',stamp(m.export),d.now-m.export>36*3600?'bad':'');
  if(m.restore_at)row(duo,'Prova di ripristino SQLite',stamp(m.restore_at)+' · '+(m.restore_ok?'OK':'KO'),m.restore_ok?'':'bad');
  const audit=d.assurance||{};
  if(audit.success)row(duo,'Ultima scansione riuscita',stamp(audit.success));
  if(audit.sent)row(duo,'Ultimo invio CrowdSec',stamp(audit.sent));
  if(audit.pending)row(duo,'In coda dal',stamp(audit.pending)+(audit.error?' · '+(audit.error==='transport_or_config'?'Connessione o configurazione':audit.error.replace('http_','HTTP ')):''),'bad');
  duo.append(text('p',d.duo.age!=null?'Pi TV · '+duration(d.duo.age)+' fa'+(d.duo.locked?' · blocco attivo':''):'Conferma dal Pi TV assente o scaduta.'));
  const ev=el('relEvents'),scroll=ev.scrollTop;
  const rx=el('relRx');
  rx.replaceChildren();
  if(!d.receivers?.length)rx.append(text('p','In attesa di misure con download da 10 Mbps.'));
  for(const group of d.receivers||[]){
   const name=({b7:'B7',b3:'B3',multi:'B1 + B3 + B7'})[group.profile]||'—';
   const box=text('section','','rx-review');
   box.append(text('b',name+' · NR-ARFCN '+group.channel+' · '+(group.fast?'≥ 50 Mbps':'10–50 Mbps')));
   box.append(text('small',stamp(group.t)+' · '+group.complete+' / '+group.n+' misure complete'));
   const grid=text('div','','rx-grid');
   group.rx.forEach((value,i)=>{
    const weak=group.weak.includes(i),diff=group.delta[i];
    const col=text('div','',weak?'rx-weak':'');
    col.append(text('small','RX '+i),text('b',fmt(value,' dBm',1)));
    if(diff!=null)col.append(text('small','Δ '+(diff>0?'+':'')+fmt(diff,' dB',1)));
    grid.append(col);
   });
   box.append(grid);
   row(box,'Scarto mediano',fmt(group.spread,' dB',1));
   if(group.layers!=null)row(box,'Layer prevalenti',[group.prior_layers,group.layers].filter(v=>v!=null).join(' → '));
   if(group.weak.length)box.append(text('p','Segnale debole persistente · '+group.weak.map(i=>'RX '+i).join(', '),'rx-warning'));
   if(group.prior_layers>group.layers&&group.layers!=null)box.append(text('p','Riduzione dei layer osservati','rx-warning'));
   if(group.delta.some(x=>x!=null&&x<=-3))box.append(text('p','Calo di almeno 3 dB rispetto alla finestra precedente','rx-warning'));
   rx.append(box);
  }
  if(d.receivers?.length)rx.append(text('p','Mediane delle ultime 10 misure per cella, frequenza e carico. Δ rispetto alle 10 precedenti. I layer richiedono la diagnostica MIMO.'));
  const expanded=new Set([...ev.querySelectorAll('details[open]')].map(n=>n.dataset.event));
  const entries=d.timeline||d.events;
  const total=d.event_total??entries.length;
  el('relTotal').textContent=entries.length?(total>entries.length?entries.length+' di '+total:String(total)):'';
  const date=t=>new Date(t*1000);
  const clock=t=>date(t).toLocaleTimeString('it-IT',{hour12:false});
  const moment=t=>stamp(t,false)+' · '+clock(t);
  const endTime=(a,b)=>date(a).toDateString()===date(b).toDateString()?clock(b):moment(b);
  const rows=document.createDocumentFragment();
  if(!entries.length)rows.append(text('p','Nessun evento registrato nel periodo.'));
  for(const e of entries){
   const outage=e.kind==='outage',lan=e.kind==='ethernet',change=e.kind==='change';
   const source=e.sources||['probe'];
   const title=lan?'Collegamento Ethernet':change?'Cambio IP pubblico':outage?
    (source.includes('mobile')?'Disconnessione mobile':source.includes('ipv4')?'Assenza IPv4':'Sonde WAN'):
    (e.kind==='repair'?'Self-healing':'Aggiornamento')+(e.service?' · '+e.service:'');
   const item=text('div','','rel-entry');
   item.append(text('time',moment(e.t)));
   const info=text('div');
   info.append(text('b',title));
   const details=[];
   if(outage&&source.includes('ipv4')&&source.includes('mobile'))details.push('IPv4 assente');
   if(outage&&source.includes('probe')&&source.length>1)details.push('Sonde WAN');
   if(e.change)details.push('Cambio IP pubblico · '+endTime(e.t,e.change));
   if(details.length)info.append(text('small',details.join(' · ')));
   if(e.sequence?.length){
    const labels={nr:'5G rilevato',no_nr:'5G non rilevato',mobile:'Disconnessione mobile',attached:'Sessione mobile ripristinata',
     pending:'DDNS in aggiornamento',sync:'DDNS sincronizzato',routes:'Rotte Caddy verificate',no_routes:'Verifica rotte Caddy fallita',
     ipv4:'IPv4 assente',address:'IPv4 ripristinato',ip:'Cambio IP pubblico',restored:'Ripristino WAN',
     ethernet:'Ethernet scollegata',cable:'Ethernet ripristinata',probe:'Sonde WAN'};
    const seq=text('details','','link-steps');seq.dataset.event=String(e.t);seq.open=expanded.has(seq.dataset.event);
    seq.append(text('summary','Sequenza osservata'));
    for(const [at,key] of e.sequence)if(labels[key])seq.append(text('small',endTime(e.t,at)+' · '+labels[key]));
    info.append(seq);
   }
   item.append(info);
   if(lan||outage){
    const status=text('div','','rel-result');
    status.append(text('b',e.end?elapsed(e.end-e.t):e.partial?'Rientro non verificato':'In corso',e.end?'':'bad'));
    if(e.end)status.append(text('small','Ripristino · '+endTime(e.t,e.end)));
    item.append(status);
   }else if(!change){
    item.append(text('b',labels[e.result]||'Esito non verificato','rel-result '+(e.result==='verified'?'good':e.result==='failed'||e.result==='rollback_failed'?'bad':'')));
   }
   rows.append(item);
  }
  ev.replaceChildren(rows);
  ev.scrollTop=scroll;
  const radio=el('relRadio');radio.replaceChildren();
  for(const x of d.radio){
   const prefix=({b3:'B3',b7:'B7',multi:'B1 + B3 + B7'})[x.profile];
   row(radio,prefix+' · '+x.n+' campioni',fmt(x.rate,' Mbps')+' · '+fmt(x.rtt,' ms'));
   radio.append(text('p','RSRP '+fmt(x.rsrp,' dBm')+' · SINR '+fmt(x.sinr,' dB')+' · massimo dei layer prevalenti '+fmt(x.layers)));
  }
  radio.append(text('p','Medie per profilo LTE consentito con download da 10 Mbps. Il traffico osservato dipende anche dalla domanda. I layer compaiono solo durante la diagnostica MIMO.'));
  for(const x of d.signal_quality||[]){
   const label=({b3:'B3',b7:'B7',multi:'Multi'})[x.profile];
   if(label)row(radio,label+' · '+x.n+' misure','RSRQ '+fmt(x.rsrq,' dB')+' · SINR '+fmt(x.sinr,' dB'));
  }
  if(d.latency){
   radio.append(text('p','Latenza WAN · mediana / p95 (p95 da 20 misure)'));
   for(const [k,label] of Object.entries({idle:'A riposo',load:'Sotto carico',download:'Solo download',upload:'Solo upload',both:'Entrambe le direzioni',call:'Chiamata',call_load:'Chiamata sotto carico'})){
    const x=d.latency[k];
    if(!x)continue;
    row(radio,label+' · '+x.n,x.n?fmt(x.p50,' ms')+(x.p95!=null?' / '+fmt(x.p95,' ms'):''):'—');
   }
   if(d.latency.load?.n && d.latency.load.slow!=null)
    row(radio,'Oltre 100 ms sotto carico',d.latency.load.slow+' / '+d.latency.load.n);
   radio.append(text('p','Carico da 20 Mbps in download o 5 in upload. A riposo sotto 5 e 1 Mbps. Solo chiamate confermate.'));
  }
 }
 let days=1,request=0,controller;
 async function refresh(){
  if(document.hidden||!root.getClientRects().length)return;
  const n=++request;
  controller?.abort();controller=new AbortController();
  const timer=setTimeout(()=>controller.abort(),8000);
  try{
   const r=await fetch('/api/reliability?days='+days,{cache:'no-store',redirect:'error',signal:controller.signal});
   if(!r.ok)throw Error();
   const d=await r.json();if(request!==n||d.days!==days)return;
   render(d);el('relNotice').hidden=true;el('relBody').hidden=false
  }catch(e){
   if(request!==n)return;
   el('relNotice').textContent='Registro non disponibile. Nuovo tentativo automatico tra 30 secondi.';
   el('relNotice').hidden=false;el('relBody').hidden=true
  }finally{clearTimeout(timer)}
 }
 const periods=root.querySelectorAll('button[data-days]');
 for(const b of periods)b.onclick=()=>{
  days=Number(b.dataset.days);
  for(const other of periods)other.setAttribute('aria-pressed',String(other===b));
  refresh()
 };
 if(el('showRel')){
  el('showRel').onclick=()=>{el('prefs').close();el('relDialog').showModal()};
  el('closeRel').onclick=()=>el('relDialog').close();
 }
 new IntersectionObserver(rows=>{if(rows.some(r=>r.isIntersecting))refresh()}).observe(root);
 document.addEventListener('visibilitychange',refresh);
 setInterval(refresh,30000)
})();
