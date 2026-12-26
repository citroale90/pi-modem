'use strict';
(() => {
  if(!enabled('voice')){
    const view=new URL(location.href).searchParams.get('view');
    if(['sms','connection','docker','security','diagnostics'].includes(view)&&enabled(moduleFor[view]))
      document.querySelector('#nav button[data-view="'+view+'"]').click();
    return;
  }
  const frame=document.getElementById('telephoneFrame'),bar=document.getElementById('telephoneBar');
  // La pagina autonoma del telefono mantiene il proprio tema.
  function syncSkin(){
    const doc=frame.contentDocument;
    if(!doc?.head || !doc.body?.classList.contains('embedded'))return;
    doc.documentElement.dataset.theme=document.documentElement.dataset.theme||'light';
    if(doc.getElementById('pi-panel-skin'))return;
    const link=doc.createElement('link');
    link.id='pi-panel-skin';
    link.rel='stylesheet';
    link.href='/panel-phone.css?v=3.18.0';
    doc.head.append(link);
    for(const [selector,symbol] of [['.heading-title h1','i-phone'],['.activity-heading h2','i-book']]){
      const title=doc.querySelector(selector);
      if(!title||title.querySelector('svg')||!doc.getElementById(symbol))continue;
      const icon=doc.createElementNS('http://www.w3.org/2000/svg','svg');
      const use=doc.createElementNS(icon.namespaceURI,'use');
      icon.setAttribute('class','icon');
      icon.setAttribute('aria-hidden','true');
      use.setAttribute('href','#'+symbol);
      icon.append(use);
      title.prepend(icon);
    }
  }
  frame.addEventListener('load',syncSkin);
  new MutationObserver(syncSkin).observe(document.documentElement,{attributes:true,attributeFilter:['data-theme']});
  syncSkin();

  let current=null,contacts=[],phoneReady=false,pendingNumber=null;
  const baseTitle=document.title;
  const cleanNumber=value=>String(value||'').replace(/[\s().-]/g,'').replace(/^00/,'+');
  const normalize=value=>{const n=cleanNumber(value);return !n.startsWith('+')&&n.length>=9?PDM.prefix+n:n};
  const send=value=>frame.contentWindow?.postMessage(value,location.origin);
  const sendLine=()=>{if(!phoneReady)return;const status=state.modem?.status||{};send({type:'telephone:network',operator:status.operator||'',technology:Array.isArray(status.access_tech)?status.access_tech.join(' + '):status.access_tech||''});};
  const showPhone=()=>{document.querySelector('#nav button[data-view="telephone"]').click();document.getElementById('telephone').scrollIntoView({block:'start',behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth'});};
  const openSMS=number=>{if(!enabled('sms'))return;document.querySelector('#nav button[data-view="sms"]').click();selectSmsThread(number,{id:number,messages:[],draft:true});renderSMS();document.getElementById('smsReplyText').focus()};
  window.telephoneContactName=number=>contacts.find(c=>normalize(c.number)===normalize(number))?.name;
  window.telephoneSmsMatches=(results,query)=>{const matches=state.smsThreads.filter(t=>{const name=window.telephoneContactName(t.id);return name&&name.toLocaleLowerCase('it-IT').includes(query.toLocaleLowerCase('it-IT'))});const ids=new Set(results.map(t=>t.thread||t.id));return [...matches.filter(t=>!ids.has(t.id)),...results]};
  const phoneVisible=()=>document.getElementById('telephone').classList.contains('active');
  frame.addEventListener('load',()=>send({type:'telephone:view',visible:phoneVisible()}));
  window.telephoneViewChanged=view=>{send({type:'telephone:view',visible:phoneVisible()});updateBar();const url=new URL(location.href);if(view==='overview')url.searchParams.delete('view');else url.searchParams.set('view',view);history.replaceState(null,'',url);};
  window.piPhone={
    localState:()=>current?.local?current.state:'idle',
    handle:(action,id)=>{
      if(!['open','answer','hangup'].includes(action))return false;
      if(action==='open'){showPhone();return true}
      if(!phoneReady||!current||current.state!=='ringing'||current.token!==id)return false;
      showPhone();send({type:'telephone:control',action,token:id});return true;
    }
  };
  const updateContacts=value=>{
    if(!Array.isArray(value)||value.length>5000)return;
    contacts=value.filter(c=>c&&typeof c.name==='string'&&typeof c.number==='string');
    const list=document.getElementById('smsContacts');list.replaceChildren();
    for(const contact of contacts){const option=document.createElement('option');option.value=contact.number;option.label=(contact.favorite?'★ ':'')+contact.name;list.append(option)}
    renderSMS();
  };
  const updateBar=()=>{
    bar.hidden=!current||phoneVisible();bar.classList.toggle('ringing',current?.state==='ringing');
    if(!current)return;
    document.getElementById('telephoneBarName').textContent=current.name||current.number||'Numero privato';
    const seconds=current.connected?Math.max(0,Math.floor(Date.now()/1000-current.connected)):0;
    const time=[Math.floor(seconds/60),seconds%60].map(v=>String(v).padStart(2,'0')).join(':');
    document.getElementById('telephoneBarStatus').textContent=({ringing:'Chiamata in arrivo',dialing:'In attesa di risposta',active:'In conversazione',held:'In attesa',ending:'Chiusura…'})[current.state]+(current.connected?' · '+time:'')+(current.muted?' · microfono silenziato':'');
    document.getElementById('telephoneAnswer').hidden=current.state!=='ringing';
    document.getElementById('telephoneMute').hidden=current.state!=='active'||!current.local;
    document.getElementById('telephoneMute').textContent=current.muted?'Riattiva':'Silenzia';
    document.getElementById('telephoneMute').setAttribute('aria-pressed',String(current.muted));
    document.getElementById('telephoneEnd').textContent=current.state==='ringing'?'Rifiuta':'Termina';
  };
  window.addEventListener('message',event=>{
    if(event.origin!==location.origin||event.source!==frame.contentWindow||!event.data||typeof event.data!=='object')return;
    const value=event.data;
    if(value.type==='telephone:ready'){phoneReady=true;sendLine();send({type:'telephone:view',visible:phoneVisible()});if(pendingNumber){send({type:'telephone:prepare',number:pendingNumber});pendingNumber=null}}
    else if(value.type==='telephone:size'&&Number.isFinite(value.height))frame.style.height=Math.max(650,Math.min(8000,value.height))+'px';
    else if(value.type==='telephone:state'){
      phoneReady=true;if(pendingNumber){send({type:'telephone:prepare',number:pendingNumber});pendingNumber=null}current=value.call;window.trackStream?.(current);updateBar();const missed=Number(value.missed)||0;document.getElementById('telephoneMissed').textContent=missed;document.getElementById('telephoneMissed').hidden=!missed;
      document.title=current?.state==='ringing'?'Chiamata in arrivo · pi-modem':missed?'('+missed+') Chiamate perse · pi-modem':baseTitle;
    }else if(value.type==='telephone:contacts')updateContacts(value.contacts);
    else if(value.type==='telephone:sms'&&typeof value.number==='string'&&value.number.length<=40)openSMS(value.number);
    else if(value.type==='telephone:show')showPhone();
  });
  document.getElementById('telephoneOpen').onclick=showPhone;
  for(const [id,action] of [['telephoneAnswer','answer'],['telephoneMute','mute'],['telephoneEnd','hangup']])document.getElementById(id).onclick=()=>{if(!current)return;if(action==='answer')showPhone();send({type:'telephone:control',action,token:current.token})};
  document.getElementById('smsCallBtn').onclick=()=>{const number=state.smsSelected;if(!number)return;showPhone();if(phoneReady)send({type:'telephone:prepare',number});else pendingNumber=number};
  document.getElementById('smsRecipientCancel').onclick=()=>{document.getElementById('smsRecipientForm').hidden=true};
  document.getElementById('smsRecipientForm').onsubmit=event=>{event.preventDefault();const number=cleanNumber(document.getElementById('smsRecipient').value);if(!/^\+?[0-9]{3,15}$/.test(number)){toast('Inserisci un numero valido, con +prefisso o 00prefisso per l’estero.',true);return}document.getElementById('smsRecipientForm').hidden=true;openSMS(number)};
  window.addEventListener('beforeunload',event=>{if(current?.local){event.preventDefault();event.returnValue=''}});
  setInterval(updateBar,1000);setInterval(sendLine,5000);
  get('/telefono/api/contacts').then(value=>updateContacts(value.contacts)).catch(()=>{});
  const view=new URL(location.href).searchParams.get('view');
  if(enabled(moduleFor[view])&&['telephone','sms','connection','docker','security','diagnostics'].includes(view))document.querySelector('#nav button[data-view="'+view+'"]').click();
})();
