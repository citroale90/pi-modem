'use strict';
const $=id=>document.getElementById(id);
const show=(id,on)=>{$(id).hidden=!on};
const set=(id,v)=>{if($(id).textContent!==v)$(id).textContent=v};
const el=(tag,cls='',txt='')=>{const n=document.createElement(tag);n.className=cls;n.textContent=txt;return n};
function icon(id){
 const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');
 const use=document.createElementNS(svg.namespaceURI,'use');
 use.setAttribute('href','#'+id);svg.append(use);svg.setAttribute('aria-hidden','true');return svg;
}
function action(id,label,fn){
 const b=el('button');b.type='button';b.setAttribute('aria-label',label);b.append(icon(id));b.onclick=fn;return b;
}
let toastTimer;
function notify(s){
 set('toast',s);show('toast',true);clearTimeout(toastTimer);
 toastTimer=setTimeout(()=>show('toast',false),4200);
}
async function api(url,body,voice=false){
 const opt={redirect:'error',cache:'no-store',signal:AbortSignal.timeout(body?(voice?25000:45000):5500)};
 if(body){
  opt.method='POST';opt.body=JSON.stringify(body);
  opt.headers={'Content-Type':'application/json',...(voice?{'X-Telephone-UI':'1','X-Request-ID':crypto.randomUUID()}:{'X-Modem-UI':'1'})};
 }
 const res=await fetch(url,opt);
 let json;try{json=await res.json()}catch{throw Error('Servizio non disponibile')}
 if(!res.ok){
  const e=Error(typeof json.detail==='string'?json.detail:json.error||'Operazione non riuscita');
  e.status=res.status;throw e;
 }
 return json;
}
function request(path,body){return api('/telefono/api/'+path,body,true)}
const clean=s=>String(s||'').replace(/[\s().-]/g,'').replace(/^00/,'+');
const valid=s=>/^\+?[0-9]{3,15}$/.test(clean(s));
const norm=s=>{const v=clean(s);return /^\d{9,11}$/.test(v)?'+39'+v:v};
// Personal number belongs only to this installation. No sync or contact lookup.
const numberKey='calls.personalNumber.v1';
function canonical(s){
 const v=clean(s);
 if(/^\+[1-9]\d{5,14}$/.test(v))return v;
 return /^\d{9,13}$/.test(v)?'+39'+v:'';
}
let personal='';
function mirrorNumber(n){
 if(window.PiLocalNumber&&!window.PiLocalNumber.remember(n))throw Error('Impostazione locale non salvata');
}
try{
 personal=canonical(localStorage.getItem(numberKey));
 mirrorNumber(personal);
}catch{notify('Verifica Il mio numero per il silenzio locale.')}
function selfIncoming(c){
 if(!personal||c?.state!=='ringing'||c.direction!=='in')return false;
 const n=clean(c.number);
 return ( /^393\d{9}$/.test(n)?'+'+n:canonical(n) )===personal;
}
const blocked=n=>!!personal&&canonical(n)===personal;
function syncDial(){
 if(tab==='keys')suggest();
 const self=blocked($('number').value);
 show('selfWarning',self);
 $('dial').disabled=self||busy||!online||!state?.ready||!state?.audio_service_ready||!!state?.call;
 $('myNumber').classList.toggle('saved',!!personal);
 $('myNumber').disabled=preparing;
}
function personalError(msg){
 set('personalError',msg);show('personalError',!!msg);
 $('personalNumber').setAttribute('aria-invalid',String(!!msg));
}
function saveNumber(value){
 try{
  if(value)localStorage.setItem(numberKey,value);
  else localStorage.removeItem(numberKey);
  if((localStorage.getItem(numberKey)||'')!==value)throw Error();
  mirrorNumber(value);
 }catch{
  try{localStorage.setItem(numberKey,personal);mirrorNumber(personal)}catch{}
  personalError('Salvataggio non riuscito. Controlla il numero e riprova.');return
 }
 personal=value;$('personal').close();renderCall();
 notify(value?'Blocco attivo sul tuo numero':'Blocco rimosso');
}
$('myNumber').onclick=()=>{
 $('personalNumber').value=personal;personalError('');show('clearNumber',!!personal);
 $('personal').showModal();$('personalNumber').focus();
};
$('personalForm').onsubmit=e=>{
 e.preventDefault();
 const value=canonical($('personalNumber').value);
 if(!value){personalError('Controlla il numero. Per un numero estero usa + o 00 e il prefisso.');return}
 saveNumber(value);
};
$('personalNumber').oninput=()=>personalError('');
$('cancelNumber').onclick=()=>$('personal').close();
$('clearNumber').onclick=()=>saveNumber('');
$('number').oninput=syncDial;
const initials=s=>String(s||'?').trim().split(/\s+/).slice(0,2).map(p=>p[0]).join('').toUpperCase();
const clock=t=>new Date(t*1000).toLocaleTimeString('it-IT',{hour:'2-digit',minute:'2-digit'});
const day=t=>{
 const d=new Date(t*1000),today=new Date();
 if(today.toDateString()===d.toDateString())return 'Oggi';
 today.setDate(today.getDate()-1);
 return today.toDateString()===d.toDateString()?'Ieri':d.toLocaleDateString('it-IT',{day:'numeric',month:'short',year:'numeric'});
};
function audioFormat(q){
 const tags=[];
 if(q?.network_codec)tags.push(q.network_codec+(q.encoder_rate?' · '+q.encoder_rate/1000+' kHz':''));
 if(q?.pcm_rate)tags.push('Pi '+q.pcm_rate/1000+' kHz'+(q.pcm_fallback?' (ripiego)':''));
 return tags.join('  /  ');
}
const duration=s=>[Math.floor(s/60),Math.floor(s%60)].map(n=>String(n).padStart(2,'0')).join(':');
function badge(id,count){set(id,count>99?'99+':String(count||''));show(id,count>0)}
let state=null,tab='calls',filter=false,listKey='',threads=null,thread='',busy=false,local='',minimized=false,online=false;
let editing=null,sending=false,loadId=0,stamp='',ack='',smsError=false,smsSeq=0;
const drafts=new Map();
try{for(const [n,text] of JSON.parse(localStorage.getItem('sms.drafts')||'[]'))drafts.set(n,text)}catch{}
function persist(){try{localStorage.setItem('sms.drafts',JSON.stringify([...drafts].filter(([,v])=>v)))}catch{}}
let contactIndex=new Map(),limit=80,results=new Map(),searchTimer,searchVersion=0,photoKey=null;
function portrait(box,n){
 if(!valid(n)||!navigator.userAgent.includes('PiModemAndroid/'))return;
 const img=el('img');img.alt='';img.loading='lazy';img.onerror=()=>img.remove();
 img.src='avatar?n='+encodeURIComponent(norm(n));box.append(img);
}
const contact=n=>contactIndex.get(norm(n));
const label=n=>contact(n)?.name||n||'Numero privato';
function avatar(n,title){
 const a=el('span','avatar c'+(String(n).slice(-1).charCodeAt(0)%4||0));
 if(title===n||!n)a.append(icon('book'));else a.textContent=initials(title);
 portrait(a,n);return a;
}
function row(n,title,desc,fn,missed=false){
 const r=el('div','row '+tab+(missed?' missed':''));
 const b=el('button','person'),text=el('span','text');
 b.onclick=fn;text.append(el('strong','',title),el('small','',desc));
 b.append(avatar(n,title),text);r.append(b);
 if(tab!=='sms'&&valid(n)){
  r.append(action('chat','SMS a '+title,()=>openChat(n)),action('phone','Prepara chiamata a '+title,()=>prepare(n)));
 }
 return r;
}
function renderList(){
 if(thread||tab==='keys')return;
 const query=$('query').value.trim().toLowerCase(),isSms=tab==='sms',isCalls=tab==='calls';
 const key=JSON.stringify([tab,filter,query,limit,state?.book||state?.contacts,isCalls?state?.history:isSms?threads:null,isSms&&smsError,online]);
 if(key===listKey)return;listKey=key;
 const items=document.createDocumentFragment();
 const match=(...v)=>v.join(' ').toLowerCase().includes(query);
 let group='';
 function heading(s){if(group!==s){items.append(el('h3','',s));group=s}}
 if(isCalls){
  if(!filter&&!query){
   const favs=el('div','favorites');
   for(const c of state?.contacts||[])if(c.favorite){
    const b=el('button');
    b.setAttribute('aria-label',c.name);
    const caption=el('span','favName');
    const words=(c.name||c.number||'').trim().split(/\s+/);
    caption.append(el('span','',words.shift()),el('span','',words.join(' ')));
    b.append(avatar(c.number,c.name),caption);b.onclick=()=>prepare(c.number);favs.append(b);
   }
   if(favs.childElementCount){heading('Preferiti');items.append(favs)}
  }
  for(const entry of state?.history||[]){
   const n=entry.number,title=contact(n)?.name||entry.name||n||'Numero privato',missed=entry.outcome==='missed';
   if((filter&&!missed)||!match(title,n))continue;
   heading(day(entry.started));
   const what=({missed:'Persa',rejected:'Rifiutata',unanswered:'Senza risposta',cancelled:'Annullata',interrupted:'Interrotta'})[entry.outcome]||(entry.direction==='in'?'Ricevuta':'Effettuata');
   const desc=(entry.direction==='in'?'↙ ':'↗ ')+what+' · '+clock(entry.started)+(entry.duration?' · '+duration(entry.duration):'');
   items.append(row(n,title,desc,()=>valid(n)?prepare(n):notify('Numero non disponibile'),missed));
   const q=entry.quality,why=({audio:'Errore audio',session:'Sessione chiusa',network:'Rete incompatibile',timeout:'Tempo scaduto',restart:'Servizio interrotto',service:'Errore del servizio'})[entry.cause];
   if(q||why){
    const d=el('details','audioReport'),g=q?.gaps||{},c=q?.tx_counts||{};
    const total=c.input||0,loss=total?100*(q.tx_discarded_frames||0)/total:null;
    d.append(el('summary','',why||(!total?'Dettagli audio':g.tx||g.rx?'Intervalli audio rilevati':'Microfono · '+loss.toFixed(2).replace('.',',')+'% di scarti')));
    if(total)d.append(el('div','',(!g.tx&&!g.rx?'Nessun intervallo di almeno 100 ms tra Pi e modem. ':'')+'Gli scarti indicano quanta voce in uscita il Pi ha escluso dalla coda.'));
    if(audioFormat(q))d.append(el('div','',audioFormat(q)));
    if(q)d.append(el('div','',`Microfono · ${q.tx_discarded_frames||0} scarti su ${c.input||0} blocchi. Avvio ${c.startup||0}, coda piena ${c.overflow||0}, recupero ${c.catchup||0}, scaduti ${c.expired||0}. Ritardo massimo ${q.tx_peak_age_ms||0} ms. Intervalli ≥ 100 ms tra Pi e modem · invio ${g.tx||0}, ricezione ${g.rx||0}.`));
    items.append(d);
   }
  }
 }else if(isSms){
  for(const t of [...(threads||[])].sort((a,b)=>+pins.has(b.id)-+pins.has(a.id))){

   const title=label(t.id),preview=results.get(t.id)||t.last?.text||t.last?.raw||'';
   if(!results.has(t.id)&&!match(title,t.id,preview))continue;
   if(pins.has(t.id))heading('Fissate');else if(group==='Fissate')heading('Conversazioni');
   const r=row(t.id,title,(t.last?.direction==='OUT'?'Tu · ':'')+preview,()=>openChat(t.id));
   const side=el('span','other');
   if(t.mtime)side.append(el('time','',day(t.mtime)==='Oggi'?clock(t.mtime):day(t.mtime)));
   if(t.unread){
    r.classList.add('unread');
    const count=el('b','',t.unread>99?'99+':t.unread);
    count.setAttribute('aria-label',t.unread+' da leggere');side.append(count);
   }
   r.firstChild.append(side);
   const pin=el('button','pin',pins.has(t.id)?'★':'☆');
   pin.setAttribute('aria-label',(pins.has(t.id)?'Rimuovi dai preferiti ':'Fissa in alto ')+title);
   pin.setAttribute('aria-pressed',String(pins.has(t.id)));
   pin.onclick=()=>{if(pins.has(t.id))pins.delete(t.id);else pins.add(t.id);savePrefs();listKey='';renderList()};
   r.append(pin);items.append(r);
  }
 }else{
  const list=[...(state?.contacts||[])].sort((a,b)=>Number(!!b.favorite)-Number(!!a.favorite)||a.name.localeCompare(b.name,'it'));
  let shown=0;
  for(const c of list){
   if(!match(c.name,c.number))continue;
   if(++shown>limit){
    const more=el('button','','Mostra altri contatti');more.id='more';more.onclick=()=>{limit+=80;renderList()};items.append(more);break
   }
   heading(c.favorite?'Preferiti':c.name[0]?.toUpperCase()||'#');
   items.append(row(c.number,c.name,c.number,()=>edit('contact',c.number,c)));
  }
 }
 if(!items.childNodes.length){
  const message=isSms&&smsError?'SMS non disponibili. Riprovo…':(isSms?!threads:!state)?'Caricamento…':query?'Nessun risultato':isSms?'Nessun messaggio':isCalls?(filter?'Nessuna chiamata persa':'Nessuna chiamata recente'):'La rubrica è vuota';
  const empty=el('div','empty',message);empty.prepend(icon(isSms?'chat':isCalls?'phone':'book'));items.append(empty);
 }
 $('rows').replaceChildren(items);
}
// Misura le etichette con la scala del testo scelta su Android.
function fitControls(){
 const head=$('lists').querySelector('header'),create=$('create');
 const space=node=>{
  const css=getComputedStyle(node);
  return node.clientWidth-parseFloat(css.paddingLeft)-parseFloat(css.paddingRight);
 };
 if(head.offsetWidth&&create.querySelector('span')){
  const need=head.querySelector('h1').offsetWidth+$('options').offsetWidth+2*parseFloat(getComputedStyle(head).columnGap);
  const label=create.querySelector('span').offsetWidth;
  create.classList.toggle('compact',need+label+(innerWidth<=375?38:48)>space(head));
 }
 const nav=document.querySelector('#shell nav');
 if(nav.clientWidth){
  const buttons=[...nav.querySelectorAll('button')];
  const need=buttons.reduce((sum,node)=>{
   const text=[...node.childNodes].find(n=>n.nodeType===Node.TEXT_NODE&&n.data.trim());
   if(!text)return sum;
   const range=document.createRange();range.selectNodeContents(text);
   return sum+range.getBoundingClientRect().width+node.querySelector('svg').getBoundingClientRect().width+parseFloat(getComputedStyle(node).columnGap);
  },(buttons.length-1)*parseFloat(getComputedStyle(nav).columnGap));
  nav.classList.toggle('split',need>space(nav));
 }
}
if('ResizeObserver' in window){
 const sizes=new ResizeObserver(fitControls);
 for(const el of [$('shell'),$('title'),$('lists').querySelector('header'),document.querySelector('#shell nav')])sizes.observe(el);
}
window.addEventListener('resize',fitControls);
// Animare solo l'azione dell'utente, mai il polling dei contatti.
const motionOK=()=>!document.hidden && window.matchMedia('(prefers-reduced-motion: no-preference)').matches;
function reveal(node,x,y,delay=0){
 if(!motionOK()||!node?.animate)return;
 node.animate([{opacity:.32,transform:'translate('+x+'px,'+y+'px)'},{opacity:1,transform:'none'}],
  {duration:246,delay,easing:'cubic-bezier(.18,.76,.22,1)',fill:'backwards'});
}
function moveTab(prev,next){
 if(!motionOK())return;
 const dest=document.querySelector('nav [aria-current]');
 if(!dest?.animate)return;
 const rect=dest.getBoundingClientRect();
 const delta=prev?prev.left-rect.left:0;
 const sign=delta>0?-1:1;
 // Il testo e le aree di tocco restano fermi durante il cambio di scheda.
 const mark=dest.querySelector('svg');
 mark?.animate([{transform:'scale(.76) translateY(3px)'},{transform:'scale(1.14) translateY(-2px)',offset:.54},{transform:'none'}],{duration:285});
 const group=next==='keys'?$('digits'):$('rows');
 const entries=next==='keys'?group.children:group.querySelectorAll('.row,.favorites,.empty');
 for(let i=0;i<Math.min(entries.length,12);i++)
  reveal(entries[i],sign*10,8,Math.min(next==='keys'?Math.floor(i/3):i,5)*24);
 reveal($(next==='keys'?'keyboard':'lists').querySelector('h1'),sign*8,0);
 if(!delta||!rect.width||!prev.width||Math.abs(prev.top-rect.top)>5)return;
 const pill=el('i','slideTab');
 pill.setAttribute('aria-hidden','true');
 dest.append(pill);dest.classList.add('sliding');
 const effect=pill.animate([{transform:'translateX('+delta+'px) scaleX('+(prev.width/rect.width)+')'},{transform:'none'}],
  {duration:248,easing:'cubic-bezier(.2,.8,.2,1)'});
 const done=()=>{pill.remove();if(!dest.querySelector('.slideTab'))dest.classList.remove('sliding')};
 effect.onfinish=effect.oncancel=done;
}
function navigate(next){
 const previous=document.querySelector('nav [aria-current]')?.getBoundingClientRect();
 const changed=tab!==next||thread;
 document.activeElement?.blur();thread='';loadId++;tab=next;listKey='';
 document.querySelectorAll('nav button').forEach(b=>b.dataset.tab===tab?b.setAttribute('aria-current','page'):b.removeAttribute('aria-current'));
 if(tab==='keys')syncDial();
 show('lists',tab!=='keys');show('keyboard',tab==='keys');show('thread',false);
 limit=80;searchVersion++;results.clear();clearTimeout(searchTimer);
 show('importBar',tab==='book');show('synced',tab==='book');syncStatus();
 $('query').setAttribute('aria-label',tab==='sms'?'Cerca nome, numero o testo negli SMS':'Cerca nome o numero');$('query').placeholder=tab==='sms'?'Cerca negli SMS':'Nome o numero';
 $('sectionIcon').setAttribute('href',({calls:'#phone',sms:'#chat',book:'#book'})[tab]||'#pad');
 show('filters',tab==='calls');set('title',({calls:'Chiamate',book:'Rubrica',sms:'SMS'})[tab]||'');
 const actionLabel=tab==='calls'?'Tastierino':tab==='sms'?'Scrivi':'Aggiungi';
 $('create').setAttribute('aria-label',actionLabel);
 $('create').replaceChildren(icon(tab==='calls'?'pad':'plus'),el('span','',actionLabel));
 fitControls();
 $('query').value='';$('rows').scrollTop=0;renderList();
 if(next==='sms')loadSms();
 if(changed)moveTab(previous,next);
}
function prepare(n){$('number').value=clean(n);navigate('keys')}
for(const b of document.querySelectorAll('nav button'))b.onclick=()=>navigate(b.dataset.tab);
$('create').onclick=()=>tab==='calls'?navigate('keys'):edit(tab==='sms'?'sms':'contact');
$('query').oninput=()=>{
 limit=80;results.clear();clearTimeout(searchTimer);const v=++searchVersion;
 renderList();const q=$('query').value.trim();
 if(tab==='sms'&&q)searchTimer=setTimeout(async()=>{
  try{
   const data=await api('/api/sms/search?q='+encodeURIComponent(q));
   if(v!==searchVersion)return;
   for(const m of data.results||[])if(!results.has(m.thread))results.set(m.thread,m.text||m.raw);
   listKey='';renderList();
  }catch{if(v===searchVersion)notify('Ricerca nei messaggi non disponibile')}
 },350);
};
for(const id of ['all','miss'])$(id).onclick=()=>{
 filter=id==='miss';$('miss').setAttribute('aria-pressed',String(filter));$('all').setAttribute('aria-pressed',String(!filter));renderList();
};
function edit(mode,n='',c=null){
 editing={mode,c};
 $('contactNumber').setCustomValidity('');
 set('formTitle',mode==='sms'?'Nuovo SMS':c?'Modifica contatto':'Nuovo contatto');
 show('favField',mode!=='sms');$('favorite').checked=!!c?.favorite;
 show('nameField',mode!=='sms');$('contactName').required=mode!=='sms';
 $('contactName').value=c?.name||'';$('contactNumber').value=n;
 set('confirm',mode==='sms'?'Continua':'Salva');$('confirm').disabled=false;
 choices();$('editor').showModal();$(mode==='sms'?'contactNumber':'contactName').focus();
}
function choices(){
 const query=$('contactNumber').value.toLowerCase();$('choices').replaceChildren();
 if(editing.mode!=='sms')return;
 for(const c of (state?.contacts||[]).filter(c=>(c.name+' '+c.number).toLowerCase().includes(query)).slice(0,30)){
  const b=el('button','',c.name);b.append(el('small','',c.number));b.type='button';
  b.onclick=()=>{$('editor').close();openChat(c.number)};$('choices').append(b);
 }
}
$('contactNumber').oninput=()=>{$('contactNumber').setCustomValidity('');choices()};
$('cancel').onclick=()=>$('editor').close();
$('form').onsubmit=async e=>{
 e.preventDefault();const n=clean($('contactNumber').value),c=editing.c;
 if(!valid(n)){$('contactNumber').setCustomValidity('Controlla il numero');$('contactNumber').reportValidity();return}
 if(editing.mode==='sms'){$('editor').close();openChat(n);return}
 const name=$('contactName').value.trim();if(!name){$('contactName').focus();return}
 $('confirm').disabled=true;
 try{
  if(contact(n)&&norm(n)!==norm(c?.number)){
   $('contactNumber').setCustomValidity('Numero già presente in rubrica');$('contactNumber').reportValidity();return
  }
  await request('contacts',{name,number:n,favorite:$('favorite').checked,...(c?{old_number:c.number}:{})});
  $('editor').close();notify('Contatto salvato');refresh();
 }catch(e){$('contactNumber').setCustomValidity(e.message);$('contactNumber').reportValidity()}
 finally{$('confirm').disabled=false}
};
let receipt=null,ackBusy=false;
async function loadSms(){
 const seq=++smsSeq;
 try{
  if(tab!=='sms'||thread){
   const data=await api('/api/sms/unread');if(seq===smsSeq)badge('unread',data.total);
  }else{
   const data=await api('/api/sms/threads');
   if(seq!==smsSeq)return;
   threads=data.threads;smsError=false;
   badge('unread',threads.reduce((v,t)=>v+(t.unread||0),0));renderList();
  }
 }catch{if(seq===smsSeq){smsError=true;renderList()}}
}
function openChat(n){
 if(!n)return;
 document.activeElement?.blur();
 if(tab!=='sms')navigate('sms');
 const id=threads?.find(t=>t.id===n)?.id||threads?.find(t=>norm(t.id)===norm(n))?.id||n;
 thread=id;stamp='';receipt=null;ack='';followLatest=true;
 show('lists',false);show('thread',true);
 set('recipient',label(id));set('address',label(id)!==id?id:'SMS');
 show('smsInfo',valid(id));show('fromChat',valid(id));show('compose',valid(id));
 $('draft').value=drafts.get(id)||'';resizeDraft();$('bubbles').replaceChildren();
 readChat();
}
function resizeDraft(){
 const a=$('draft');
 const parts=smsParts(a.value.trim());
 set('counter',a.value?Array.from(a.value.trim()).length+' car. · circa '+parts+' SMS':'');
 set('sent',outcomes[thread]||'');
 a.style.height='auto';a.style.height=Math.min(108,a.scrollHeight)+'px';
 $('sendBtn').disabled=sending||!a.value.trim();
}
const path=n=>'/api/sms/threads/'+encodeURIComponent(n);
async function readChat(){
 const id=thread,seq=++loadId;
 if(!id)return;
 let data;
 try{data=await api(path(id))}
 catch(e){
  if(seq!==loadId)return;
  if(e.status===404)data={messages:[]};
  else{if(!stamp)$('bubbles').replaceChildren(el('div','empty','Conversazione non disponibile. Riprovo…'));return}
 }
 if(seq!==loadId||thread!==id)return;
 const key=JSON.stringify(data.messages),box=$('bubbles');
 if(data.messages.length===0&&data.receipt==null&&!threads&&valid(id)){
  try{
   const first=await api('/api/sms/threads');
   if(seq!==loadId||thread!==id)return;
   threads=first.threads;
   const existing=threads.find(t=>norm(t.id)===norm(id)&&id!==t.id);
   if(existing){
    if(drafts.has(id))drafts.set(existing.id,drafts.get(id));
    openChat(existing.id);return;
   }
  }catch{}
 }
 if(key===stamp){markVisible();return}
 const bottom=!stamp||box.scrollHeight-box.scrollTop-box.clientHeight<60;
 stamp=key;receipt=data.receipt;const items=document.createDocumentFragment();
 for(const m of data.messages){
  const b=el('div','bubble '+(m.direction==='OUT'?'out':'in'),m.text||m.raw||'');
  const text=m.text||m.raw||'';
  hold(b,()=>copyText(text,'Messaggio copiato'));
  const otp=(text.match(/\b[0-9]{4,8}\b/g)||[]).length===1&&/(?:codice|accesso|otp|verifica|verification|code|pin|password)/i.test(text)&&text.match(/\b[0-9]{4,8}\b/);
  if(m.direction==='IN'&&otp){
   const copy=el('button','','Copia codice');
   copy.onclick=async()=>{try{await navigator.clipboard.writeText(otp[0]);notify('Codice copiato')}catch{notify('Seleziona il codice per copiarlo')}};
   b.append(copy);
  }
  b.append(el('time','',m.timestamp||''));items.append(b);
 }
 if(!data.messages.length)items.append(el('div','empty','Inizia la conversazione'));
 const added=box.querySelectorAll('.bubble').length<data.messages.length;
 box.replaceChildren(items);
 if(added&&bottom)reveal(box.querySelector('.bubble:last-child'),0,9);
 if(bottom){followLatest=true;box.scrollTop=box.scrollHeight}
 requestAnimationFrame(markVisible);
}
async function markVisible(){
 if(!thread||!receipt?.n||document.hidden||ackBusy||!$('live').hidden||$('editor').open)return;
 const last=[...$('bubbles').querySelectorAll('.in')].pop();if(!last)return;
 const r=last.getBoundingClientRect(),area=$('bubbles').getBoundingClientRect(),top=Math.max(area.top,r.top);
 if(r.bottom>area.bottom+1||r.bottom-top<Math.min(40,r.height*.8)||!last.contains(document.elementFromPoint(r.left+r.width/2,(top+r.bottom)/2)))return;
 const key=JSON.stringify([thread,receipt]);if(ack===key)return;
 ackBusy=true;
 try{await api(path(thread)+'/read',receipt);ack=key;loadSms()}catch{}finally{ackBusy=false}
}
// Keep the newest message in view as the keyboard and draft change height.
const messages=$('bubbles');
let followLatest=true;
messages.onscroll=()=>{
 if(messages.clientHeight)followLatest=messages.scrollHeight-messages.clientHeight-messages.scrollTop<24;
 markVisible();
};
new ResizeObserver(()=>{
 if(thread&&messages.clientHeight&&followLatest)messages.scrollTop=messages.scrollHeight;
}).observe(messages);
window.addEventListener('resize',()=>{if(thread&&!$('thread').hidden&&$('live').hidden)resizeDraft()});
let deleting='';
$('remove').onclick=()=>{
 deleting=thread;set('deleteInfo',label(thread));$('deleteChat').showModal()
};
$('keep').onclick=()=>$('deleteChat').close();
$('deleteYes').onclick=async()=>{
 const id=deleting;$('deleteChat').close();
 if(!id||thread!==id||sending)return;
 try{
  const res=await fetch(path(id),{method:'DELETE',redirect:'error',headers:{'X-Modem-UI':'1'},signal:AbortSignal.timeout(8000)});
  if(!res.ok)throw Error();
  pins.delete(id);delete outcomes[id];savePrefs();drafts.delete(id);persist();if(thread===id)navigate('sms');notify('Conversazione eliminata')
 }catch{notify('Eliminazione non confermata')}
};
$('leave').onclick=()=>navigate('sms');
$('fromChat').onclick=()=>prepare(thread);
$('draft').oninput=()=>{drafts.set(thread,$('draft').value);persist();resizeDraft()};
$('sendBtn').onclick=async()=>{
 const id=thread,raw=$('draft').value;
 if(!id||!valid(id)||!raw.trim()||sending)return;
 sending=true;outcomes[id]='Invio…';savePrefs();resizeDraft();
 try{
  const result=await api('/api/sms/send',{number:id,text:raw.trim()});
  outcomes[id]='Inviato';outcomes[result.number||id]='Inviato';
  if(result.warnings?.length)notify('SMS inviato. Storico non aggiornato.');
  if(drafts.get(id)===raw)drafts.delete(id);
  if(thread===id){
   if($('draft').value===raw)$('draft').value='';
   const to=result.number||id;
   if(to!==id){drafts.set(to,$('draft').value);openChat(to)}else{stamp='';readChat()}
  }else{loadSms();notify('SMS inviato')}
 }catch(e){outcomes[id]=[400,403,413,422].includes(e.status)?'Invio fallito':'Esito incerto · controlla prima di riprovare';notify(e.status?e.message:'Invio non confermato. Controlla la conversazione prima di riprovare.')}
 finally{sending=false;savePrefs();persist();resizeDraft()}
};
setInterval(()=>{if(!document.hidden){if(thread)readChat();else if(tab==='sms')loadSms()}},5000);
setInterval(()=>{if(!document.hidden&&tab!=='sms')loadSms()},18000);
document.addEventListener('visibilitychange',()=>{if(!document.hidden){refresh();loadSms();if(thread)readChat()}});
window.addEventListener('resize',()=>{if(thread)requestAnimationFrame(markVisible)});
const audio=$('remote');
const progress=new CallProgressTone(e=>notify(e.message));
const phone=new WebPhone(audio,s=>{show('listen',s.includes('Ascolta'))},()=>{},reason=>{
 local='';progress.stop();notify(reason==='transferred'?'Chiamata trasferita':reason==='call-ended'?'Chiamata conclusa':'Canale audio chiuso');refresh();
});
$('listen').onclick=()=>audio.play().catch(()=>notify('Audio non disponibile'));
let seq=0,previous='',preparing=false,revision=0;
function localState(){
 const call=state?.call;
 return call&&local&&call.token===local?call.state:'idle';
}
function renderCall(){
 const silenced=selfIncoming(state?.call);
 const c=silenced?null:state?.call;
 show('selfIncoming',silenced);
 syncDial();
 badge('missed',state?.missed_calls);show('seen',state?.missed_calls>0);
 if(c?.token!==previous){
  minimized=false;previous=c?.token;setTones(false);
  if(c){$('callInfo').scrollTop=0;for(const d of document.querySelectorAll('dialog[open]'))d.close();$('personal').close();$('deleteChat').close();$('editor').close();document.activeElement?.blur()}
 }
 progress.update(c,local,state?.settings?.speaker_volume??80);
 show('live',!!c&&!minimized);show('shell',!c||minimized);show('resume',!!c&&minimized);
 const own=!!local&&c?.token===local;
 const elsewhere=!!c?.owned&&!own&&!preparing&&c.state!=='ringing'&&online;
 show('remoteLabel',elsewhere);
 for(const id of ['resume','live'])$(id).classList.toggle('elsewhere',elsewhere);
 if(!c)return;
 $('live').dataset.phase=c.state;
 const ringing=c.state==='ringing',active=c.state==='active';
 const name=contact(c.number)?.name||c.name||c.number||'Numero privato';
 const seconds=Math.max(0,Date.now()/1000-c.connected);
 const title=({ringing:'Chiamata in arrivo',active:'In conversazione',dialing:c.remote_ringing?'Sta squillando':'Chiamata in corso',held:'In attesa',ending:'Chiusura…'})[c.state]||'Chiamata';
 set('caller',name);set('callNumber',name===c.number?'':c.number||'');if(photoKey!==c.token+'|'+name){
  photoKey=c.token+'|'+name;$('callFace').textContent=name===c.number?'☎':initials(name);portrait($('callFace'),c.number)
 }
 set('phase',title+(c.connected?' · '+duration(seconds):''));set('resumeText',(elsewhere?$('remoteLabel').textContent+'\n':'')+title+' · '+name);
 const format=active&&online?audioFormat({...c,...(c.audio_ready?c.audio_latency:{})}):'';
 show('transfer',online&&active&&c.owned&&c.audio_ready&&(own||c.transfer_id));
 $('transfer').disabled=busy;
 set('transfer',own?(c.transfer_id?'Annulla passaggio':'Trasferisci'):'Continua qui');
 set('format',(own&&online&&hdVoice(c,phone)?'HD Voice · ':'')+format);show('format',!!format);
 set('quality',!online?'Collegamento interrotto':preparing?'Connessione audio…':active&&own?(c.muted?'Microfono silenziato':!c.audio_ready?'Collegamento audio…':phone.stats?.network_measured?'Qualità audio · '+audioHealth(phone.stats,phone.pc?.connectionState).label:'Audio collegato'):'');
 show('answer',ringing||(active&&!c.owned&&!own));set('answer',ringing?'Rispondi':'Usa audio qui');
 $('answer').disabled=busy||!online||!state.audio_service_ready;
 show('mini',!ringing);show('silence',ringing&&!state.ring_muted);
 $('mute').setAttribute('aria-pressed',String(!!c.muted));
 show('mute',active&&own);set('mute',c.muted?'Riattiva':'Silenzia');
 show('toneBtn',active&&own&&state.dtmf_available);
 if((!active||!own||!state.dtmf_available)&&!$('tones').hidden)setTones(false);
 set('end',ringing?'Rifiuta':elsewhere?'Termina per tutti':'Termina');
 for(const id of ['end','mute','silence'])$(id).disabled=busy||!online;
}
async function refresh(){
 const ticket=++seq;
 try{
  const next=await api('/telefono/api/status'+(state?.book?'?book='+state.book:''));if(ticket!==seq)return;
  if(!next.contacts&&next.book===state?.book)next.contacts=state.contacts;
  if(next.contacts!==state?.contacts)contactIndex=new Map((next.contacts||[]).map(c=>[norm(c.number),c]));
  state=next;online=true;
  if(local&&(state.call?.token!==local||(state.call?.handover||0)!==revision||state.call?.state==='ending')){local='';phone.stop()}
 }catch{if(ticket!==seq)return;online=false}
 show('offline',!online||!state?.ready||!state?.audio_service_ready||preparing);
 set('offline',!online?'Telefono non raggiungibile · Riprovo…':preparing?'Preparazione audio…':!state?.ready?'Linea non disponibile':'Audio in avvio');
 renderCall();renderList();syncStatus();
}
async function loop(){try{await refresh()}finally{setTimeout(loop,state?.call||local?400:document.hidden?45000:online?3200:5500)}}
async function startCall(op){
 const initial=state?.call;
 if(op==='transfer'&&(!initial?.transfer_id||local||phone.pc))return;
 const id=state?.call?.token,number=clean($('number').value);
 if(busy||!online||!state?.audio_service_ready)return;
 if(op==='dial'&&blocked(number)){syncDial();return}
 if(op==='dial'&&(id||!valid(number))){notify('Controlla il numero da chiamare');return}
 if(op==='answer'&&(selfIncoming(state?.call)||!id||!['ringing','active'].includes(state.call.state)))return;
 busy=true;preparing=true;renderCall();set('offline','Preparazione audio…');
 try{
  const session=await phone.start(false);
  if(!online||id!==state?.call?.token||!session||(op==='answer'&&state.call?.state!=='ringing'&&!(state.call?.state==='active'&&!state.call.owned)))throw Error('Stato della chiamata cambiato');
  if(op==='dial'&&blocked(number))throw Error('Chiamata al tuo numero bloccata');
  const result=op==='transfer'?await moveAudio(phone,session,initial):await request(op,{...(op==='dial'?{number}:{token:id}),media_session:session});
  if(phone.session===session){local=result.token||id;revision=result.handover||0;seq++}
  if(op==='dial')$('number').value='';
 }catch(e){await phone.stop();notify(e.name==='TimeoutError'?'Verifica lo stato prima di riprovare':e.message)}
 finally{busy=false;preparing=false;await refresh()}
}
async function act(op,extra={}){
 const c=state?.call;
 if(busy||!online||(!c&&op!=='history/read')||(selfIncoming(c)&&op!=='history/read'))return;
 busy=true;renderCall();
 try{await request(op,op==='history/read'?{}:{token:c.token,handover:c.handover||0,...extra})}
 catch(e){notify(e.message)}
 finally{busy=false;await refresh()}
}
$('end').onclick=()=>{
 const c=state?.call;
 if(c?.owned&&c.token!==local)return ask('Terminare per tutti?','La conversazione è in corso su un altro dispositivo.','Termina',()=>act('hangup'),true);
 act('hangup');
};
$('transfer').onclick=()=>{
 const c=state?.call;if(!c||busy)return;
 if(c.token!==local){if(c.transfer_id)startCall('transfer');return}
 const offer=()=>act('transfer-offer',{media_session:phone.session,enable:!c.transfer_id});
 if(c.transfer_id)offer();else ask('Trasferire la chiamata?','Per 45 secondi un altro dispositivo collegato al Pi potrà prendere la chiamata. Apri Telefono e scegli «Continua qui».','Trasferisci',offer);
};
$('answer').onclick=()=>startCall('answer');
$('silence').onclick=()=>act('ring-mute');
$('mute').onclick=()=>act('mute',{muted:!state.call.muted});
$('seen').onclick=()=>act('history/read');
function setTones(on){
 show('tones',on);
 $('toneBtn').setAttribute('aria-expanded',String(on));
 $('toneBtn').setAttribute('aria-label',on?'Chiudi toni':'Apri toni');
 $('callInfo').scrollTop=0;
}
$('toneBtn').onclick=()=>setTones($('tones').hidden);
$('mini').onclick=()=>{minimized=true;renderCall()};
$('resume').onclick=()=>{minimized=false;renderCall()};
$('dial').onclick=()=>startCall('dial');
$('eraseBtn').onclick=()=>{$('number').value=$('number').value.slice(0,-1);syncDial()};
$('saveNumber').onclick=()=>edit('contact',$('number').value);
$('textNumber').onclick=()=>valid($('number').value)?openChat(clean($('number').value)):edit('sms');
for(const tones of [false,true]){
 for(const [i,digit] of [...(tones?'123456789*0#':'123456789+0#')].entries()){
  const d=!tones&&digit==='#'?'00':digit,b=el('button','',d);
  if(!tones)b.append(el('small','',['','ABC','DEF','GHI','JKL','MNO','PQRS','TUV','WXYZ','PREFISSO','','ESTERO'][i]));
  if(!tones&&/^[2-9]$/.test(d))hold(b,()=>{
   const n=quick[d];
   if(n&&contact(n)&&!blocked(n))prepare(n);
   else openSpeed(d);
  });
  b.onclick=()=>{
   if(tones){if(localState()==='active')act('dtmf',{digit:d});return}
   const input=$('number');if((d!=='+'||!input.value)&&input.value.length+d.length<=18)input.value+=d;syncDial();
  };
  b.addEventListener('pointerdown',()=>{
   if(!motionOK()||!b.animate||b.disabled)return;
   b.animate([{transform:'scale(1)'},{transform:'scale(.9)',offset:.25},{transform:'scale(1.035)',offset:.73},{transform:'scale(1)'}],{duration:205,easing:'ease-out'});
  },{passive:true});
  $(tones?'tones':'digits').append(b);
 }
}
window.piPhone={localState,canChangeServer(){
 return !busy&&!sending&&!preparing&&!local&&!state?.call;
},controls(){
 const c=state?.call;
 return localState()==='active'&&online?local+'-'+revision+'-'+Number(!!c.muted):localState();
},reconnect(){refresh();if(!document.hidden){loadSms();if(thread)readChat()}},appearance,handle(op,id){
 const c=state?.call;
 if(['mic-off','mic-on','endLocal'].includes(op)){
  if(!online||busy||localState()!=='active'||id!==local+'-'+revision)return true;
  if(op==='endLocal')act('hangup');else act('mute',{muted:op==='mic-off'});
  return true;
 }
 if(op==='sms'){if(!id)return false;openChat(id);return true}
 if(op==='callback'){
  if(!state||!online)return false;
  const last=state.history?.find(h=>h.outcome==='missed'&&(!id||h.id===id));
  if(valid(last?.number)&&!blocked(last.number))prepare(last.number);else if(id)navigate('calls');else if(valid(last?.number))prepare(last.number);else navigate('calls');return true
 }
 if(op==='open'){if(!state||!online)return false;if(c){minimized=false;renderCall()}else navigate('calls');return true}
 if(selfIncoming(c)||!online||busy||c?.state!=='ringing'||c.token!==id||!['answer','hangup'].includes(op))return false;
 if(op==='answer'&&!state.audio_service_ready)return false;
 minimized=false;
 if(op==='answer')startCall('answer');else act('hangup');
 return true;
},back(){
 const modal=document.querySelector('dialog[open]');if(modal){modal.close();return true}
 if($('personal').open){$('personal').close();return true}
 if($('deleteChat').open){$('deleteChat').close();return true}
 if($('editor').open){$('editor').close();return true}
 if(!$('live').hidden){
  if(!$('tones').hidden)setTones(false);else if(state?.call?.state!=='ringing')$('mini').click();else return false;
  return true;
 }
 if(thread){navigate('sms');return true}
 if(tab!=='calls'){navigate('calls');return true}
 return false;
}};
window.addEventListener('pagehide',()=>{phone.stop();progress.stop()});
// Local preferences and input helpers.

function readPref(k,fallback){try{return JSON.parse(localStorage.getItem('pi.'+k))??fallback}catch{return fallback}}
const pins=new Set(readPref('pins',[])),quick=readPref('quick',{}),outcomes=Object.assign(Object.create(null),readPref('sent',{}));
for(const k of Object.keys(outcomes))if(outcomes[k]==='Invio…')outcomes[k]='Esito incerto · controlla prima di riprovare';
function savePrefs(){
 try{for(const [k,v] of Object.entries({pins:[...pins],quick,sent:outcomes,theme:$('theme').value}))localStorage.setItem('pi.'+k,JSON.stringify(v))}
 catch{notify('Preferenze non salvate')}
}
function syncStatus(){
 const ms=Number(window.PiLocalNumber?.syncTime?.()||0);
 set('synced',ms?'Ultima sincronizzazione · '+day(ms/1000)+' '+clock(ms/1000):'Nessuna sincronizzazione registrata');
 set('connection',online?(state?.ready?'Pi collegato':'Pi collegato · linea non pronta'):'Pi non raggiungibile');
 $('options').classList.toggle('connected',online&&!!state?.ready);
}
function appearance(){
 const mode=$('theme').value;
 const light=mode==='light'||(mode==='auto'&&(window.PiLocalNumber?.systemLight?.()??matchMedia('(prefers-color-scheme: light)').matches));
 document.documentElement.classList.toggle('light',light);window.PiLocalNumber?.theme?.(light);
}
$('theme').value=readPref('theme','auto');
$('theme').onchange=()=>{appearance();savePrefs()};
matchMedia('(prefers-color-scheme: light)').addEventListener('change',appearance);
document.querySelector('#server span').textContent=location.hostname;
$('options').onclick=()=>{syncStatus();$('identity').checked=!!window.PiLocalNumber?.visibleCaller?.();$('prefs').showModal()};
$('identity').onchange=()=>{window.PiLocalNumber?.showCaller?.($('identity').checked)};
$('done').onclick=()=>$('prefs').close();
$('shortcuts').onclick=()=>{$('prefs').close();openSpeed()};
$('doneSpeed').onclick=()=>$('speed').close();
function ask(title,info,yes,fn,danger=false){
 const c=state.call,key=[c.token,c.handover,c.state,local].join('/');
 set('askTitle',title);set('askInfo',info);set('yes',yes);
 $('yes').className=danger?'danger':'primary';
 $('no').onclick=()=>$('question').close();
 $('yes').onclick=()=>{
  $('question').close();
  const now=state.call;
  if(!now||key!==[now.token,now.handover,now.state,local].join('/'))return notify('Chiamata cambiata');
  fn();
 };
 $('question').showModal();
}
function hold(elm,fn){
 let timer,x,y,fired=false;
 const cancel=()=>clearTimeout(timer);
 elm.addEventListener('pointerdown',e=>{
  if(!e.isPrimary||e.button!==0||e.target.closest('.bubble button'))return;
  cancel();x=e.clientX;y=e.clientY;fired=false;
  timer=setTimeout(()=>{fired=true;fn()},550);
 });
 elm.addEventListener('pointermove',e=>{if(Math.hypot(x-e.clientX,y-e.clientY)>10)cancel()});
 for(const type of ['pointerup','pointercancel','pointerleave'])elm.addEventListener(type,cancel);
 elm.addEventListener('contextmenu',e=>e.preventDefault());
 elm.addEventListener('click',e=>{if(fired&&e.detail){fired=false;e.preventDefault();e.stopImmediatePropagation()}},true);
}
async function copyText(s,message){
 try{await navigator.clipboard.writeText(s);notify(message)}
 catch{notify('Copia non consentita. Verifica gli appunti.')}
}
function smsParts(text){
 const basic="@£$¥èéùìòÇ\nØø\rÅåΔ_ΦΓΛΩΠΨΣΘΞÆæßÉ !\"#¤%&'()*+,-./0123456789:;<=>?¡ABCDEFGHIJKLMNOPQRSTUVWXYZÄÖÑÜ§¿abcdefghijklmnopqrstuvwxyzäöñüà";
 const ext='^{}\\[~]|€\f';
 const chars=Array.from(text),gsm=chars.every(c=>basic.includes(c)||ext.includes(c));
 const widths=chars.map(c=>gsm?(ext.includes(c)?2:1):c.length);
 if(!widths.length)return 0;
 if(widths.reduce((x,y)=>x+y,0)<=(gsm?160:70))return 1;
 let n=1,used=0;
 for(const units of widths){if(used+units>(gsm?153:67)){n++;used=0}used+=units}
 return n;
}
function t9(s){
 return s.normalize('NFD').toUpperCase().replace(/[^A-Z]/g,'').replace(/[A-Z]/g,c=>'22233344455566677778889999'[c.charCodeAt(0)-65]);
}
function suggest(){
 const v=clean($('number').value).replace(/\D/g,''),box=$('matches');
 const signature=v+'|'+(state?.book||state?.contacts?.length||0);
 if(box.dataset.key===signature)return;
 box.dataset.key=signature;box.replaceChildren();
 if(v.length>=2)for(const c of (state?.contacts||[])){
  if(!c.number.includes(v)&&!t9(c.name).includes(v))continue;
  const b=el('button','',c.name);b.append(el('small','',c.number));b.onclick=()=>prepare(c.number);box.append(b);
  if(box.childElementCount===6)break;
 }
 show('matches',!!box.childElementCount);
}
function openSpeed(focus){
 const box=$('bindings');box.replaceChildren();
 for(let i=2;i<=9;i++){
  const label=el('label','',String(i)),list=el('select');
  list.add(new Option('Non assegnato',''));
  for(const c of state?.contacts||[])if(valid(c.number)&&!blocked(c.number))list.add(new Option(c.name+' · '+c.number,c.number));
  list.value=quick[i]||'';if(!list.value)list.selectedIndex=0;
  list.onchange=()=>{if(list.value)quick[i]=list.value;else delete quick[i];savePrefs()};
  label.append(list);box.append(label);
 }
 $('speed').showModal();if(focus)box.children[Number(focus)-2].lastChild.focus();
}
appearance();navigate('calls');loop();loadSms();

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
 function display(d) {
  panel.replaceChildren();
  if (!d.available) {stamp.textContent=d.stale?'Dati scaduti · controlla self-healing':'Monitoraggio non disponibile';return}
  stamp.textContent='Verifica delle '+time(d.at);
  const tags=add(panel,'div','','protect-tags');
  for(const [key,value] of Object.entries(d.checks)){
   const txt=value===true?'OK':value===false?'anomalia':'da verificare';
   const last=d.sync[key]?' · '+time(d.sync[key]):'';
   add(tags,'span',labels[key]+' · '+txt+last,value===true?'protect-ok':'protect-issue');
  }
  if (!d.checks.history) {add(panel,'p','Decisioni e storico non disponibili');return}
  const grid=add(panel,'div','','protect-grid');
  for(const [key,title] of [['web','Blocchi HTTP'],['firewall','Blocchi firewall locali']]){
   const box=add(grid,'div');add(box,'b',title);add(box,'strong',String(d[key]));
   const rows=d.blocks.filter(b=>b.kind===key);
   for(const b of rows){
    const sec=Math.max(0,b.expires-Math.floor(Date.now()/1000));
    const remaining=sec>3600?Math.floor(sec/3600)+' h '+Math.ceil(sec%3600/60)+' min':sec?Math.ceil(sec/60)+' min':'in verifica';
    add(box,'div',b.reason+' · '+remaining);
   }
   if(d[key]>rows.length)add(box,'small','Altri '+(d[key]-rows.length));
  }
  const history=add(grid,'div');add(history,'b','Eventi · 7 giorni UTC');
  const chart=add(history,'div','','protect-days');
  d.days.forEach((v,i)=>{
   const col=add(chart,'div');
   const date=new Date((d.at-(6-i)*86400)*1000);
   add(col,'small',String(v));
   const bar=add(col,'meter');bar.max=Math.max(...d.days,1);bar.value=v;bar.setAttribute('aria-label',date.toISOString().slice(0,10));
   add(col,'small',date.toLocaleDateString('it-IT',{weekday:'short',timeZone:'UTC'}));
  });
  const cats=add(grid,'div');add(cats,'b','Categorie');
  const values=Object.entries(d.categories);
  if(!values.length)add(cats,'div','Nessun evento');
  for(const [key,v] of values){
   const line=add(cats,'div','','protect-bar');add(line,'span',key);
   const bar=add(line,'meter');bar.max=Math.max(1,...Object.values(d.categories));bar.value=v;bar.setAttribute('aria-label',key);
   add(line,'span',String(v));
  }
  const hints=Object.entries(d.review).map(([k,v])=>k+' ('+v+')');
  add(panel,'p',hints.length?'Possibili falsi positivi da verificare · '+hints.join(', '):'Nessun evento riconosciuto come possibile falso positivo negli ultimi 7 giorni.');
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
 const root=el('reliabilityPanel');
 if(!root)return;
 const labels={armed:'Armato',disabled:'Disabilitato',locked:'Blocco attivo',learning:'Apprendimento',
  waiting:'In attesa',healthy:'Regolare',verified:'Verificato',held:'In pausa',pending:'In verifica',
  veto:'Intervento inibito',esp_veto:'Intervento inibito',sent_unverified:'Da confermare',
  cooldown:'In pausa',quiet:'In attesa',blocked:'Bloccato',inhibited:'Inibito',observing:'Osservazione',
  failed:'Errore',checking:'In verifica',ok:'Regolare',unverified:'Esito non verificato',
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
    ['failed','rollback_failed'].includes(v)?'bad':'quiet')
 }
 function render(d){
  const pct=n=>n>99.99&&n<100?'>99,99%':n>0&&n<.01?'<0,01%':fmt(n,'%',2);
  el('relWan').textContent=pct(d.availability);
  el('relCount').textContent=d.last?fmt(d.count):'—';
  el('relMttr').textContent=duration(d.mttr);
  el('relCoverage').textContent=pct(d.coverage);
  el('relStart').textContent=d.days===1?'24 ore fa':stamp(d.now-d.days*86400,false);
  const track=el('relTrack');
  track.replaceChildren(...d.bins.map((b,i)=>{
   const bar=text('i','',!b.n?'':b.up===b.n?'up':'loss');
   bar.title=stamp(d.now-(24-i)*d.days*3600)+' · '+(b.n?pct(100*b.up/b.n):'Senza dati');
   return bar
  }));
  track.setAttribute('aria-label',d.last?'Intervalli con perdite su 24 · '+d.bins.filter(b=>b.up<b.n).length:'Nessuna misura WAN');
  el('relCaption').textContent=d.last?'Ultima misura '+stamp(d.last)+'. Disponibilità sui campioni validi. Due esiti negativi consecutivi confermano un’interruzione.':'In attesa delle sonde CAKE. I periodi senza misure restano esclusi.';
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
  const duo=el('relDuo');duo.replaceChildren();
  status(duo,'Router',d.duo.router);status(duo,'Modem',d.duo.modem);
  for(const [k,v] of Object.entries(d.checks))status(duo,({termix:'Termix',hbbs:'RustDesk · ID',hbbr:'RustDesk · relay',dns:'DNS locale'})[k],v);
  duo.append(text('p',d.duo.age!=null?'Pi TV · '+duration(d.duo.age)+' fa'+(d.duo.locked?' · blocco attivo':''):'Conferma dal Pi TV assente o scaduta.'));
  const ev=el('relEvents');ev.replaceChildren();
  el('relTotal').textContent=d.events.length?'Ultimi '+d.events.length:'';
  if(!d.events.length)ev.append(text('p','Nessun evento registrato nel periodo.'));
  for(const e of d.events){
   const when=stamp(e.t)+' · ';
   if(e.kind==='outage')row(ev,when+'Sonde WAN',e.end?'Ripristino in '+duration(e.end-e.t):'Rientro non verificato',e.end?'':'bad');
   else status(ev,when+(e.kind==='repair'?'Recupero':'Aggiornamento')+(e.service?' · '+e.service:''),e.result);
  }
  const radio=el('relRadio');radio.replaceChildren();
  for(const x of d.radio){
   const prefix=({b3:'B3',b7:'B7',multi:'B1 + B3 + B7'})[x.profile];
   row(radio,prefix+' · '+x.n+' campioni',fmt(x.rate,' Mbps')+' · '+fmt(x.rtt,' ms'));
   radio.append(text('p','RSRP '+fmt(x.rsrp,' dBm')+' · SINR '+fmt(x.sinr,' dB')+' · massimo dei layer prevalenti '+fmt(x.layers)));
  }
  radio.append(text('p','Medie per profilo LTE consentito con download da 10 Mbps. Il traffico osservato dipende anche dalla domanda. I layer compaiono solo durante la diagnostica MIMO.'));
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
