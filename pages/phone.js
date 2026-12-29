// The telephone iframe uses the original markup and styles, without RTC or hardware access.
(() => {
  const en=document.documentElement.lang==='en';
  const t=(a,b)=>en?a:b, by=id=>document.getElementById(id);
  const number=by('number'), text=(id,v)=>{by(id).textContent=v;};
  const notify=(type,data={})=>parent.postMessage({type:'telephone:'+type,...data},location.origin);
  const contacts=(parent.PDM?.preview.read('/telefono/api/contacts').contacts||[]);
  const calls=contacts.map(({number},i)=>({number,kind:['in','missed','out','in'][i],at:Date.now()-(i+1)*3600000}));
  let filter='all',call=null,missed=1;
  const labels={in:t('Incoming','Ricevuta'),missed:t('Missed','Persa'),out:t('Outgoing','Effettuata')};
  const lookup=n=>contacts.find(c=>c.number===n);
  function button(label,fn,cls=''){
    const b=document.createElement('button');
    b.type='button'; b.className=cls; b.textContent=label;b.onclick=fn;
    return b;
  }
  function prepare(n){
    number.value=n;number.focus();number.oninput();
  }
  function draw(){
    for(const history of [true,false]){
      const root=by(history?'history':'contacts');
      const query=by(history?'historySearch':'search').value.toLowerCase();
      root.replaceChildren();
      for(const row of history?calls:[...contacts].sort((a,b)=>Number(b.favorite)-Number(a.favorite))){
        const c=lookup(row.number),name=c?.name||row.number;
        if(![name,row.number].join(' ').toLowerCase().includes(query))continue;
        if(history&&filter!=='all'&&filter!==row.kind)continue;
        const el=document.createElement('div'),avatar=document.createElement('span'),info=document.createElement('div');
        el.className='row';
        avatar.className='row-avatar '+(row.kind||'');
        avatar.textContent=c?.favorite?'★':name[0];
        info.className='row-info';
        const note=document.createElement('small');
        note.style.display='block';
        note.textContent=history?labels[row.kind]+' · '+new Date(row.at).toLocaleTimeString(en?'en-GB':'it-IT',{hour:'2-digit',minute:'2-digit'}):row.number;
        info.append(button(name,()=>prepare(row.number),'select-number'),note);
        el.append(avatar,info,button('SMS',()=>notify('sms',{number:row.number})));
        if(!history)el.append(button(t('Edit','Modifica'),()=>edit(row)));
        root.append(el);
      }
      if(!root.childElementCount)root.textContent=t('No matches','Nessun risultato');
    }
    text('historyCount',calls.length);text('contactsCount',contacts.length);
    by('readHistory').hidden=!missed;
    text('missedLabel',missed?t('Missed calls','Chiamate perse')+' · '+missed:'');
  }
  function tab(h){
    for(const k of ['history','contacts']){
      const active=(k==='history')===h;
      by(k+'Tab').classList.toggle('active',active);
      by(k+'Tab').setAttribute('aria-selected',active);
      by(k+'Tab').tabIndex=active?0:-1;
      by(k+'Panel').hidden=!active;
    }
  }
  by('historyTab').onclick=()=>tab(true);by('contactsTab').onclick=()=>tab(false);
  by('search').oninput=by('historySearch').oninput=draw;
  for(const el of document.querySelectorAll('[data-history-filter]'))el.onclick=()=>{
    filter=el.dataset.historyFilter;
    for(const btn of el.parentNode.children)btn.setAttribute('aria-pressed',el===btn);
    draw();
  };
  let editing;
  function edit(row){
    tab(false);editing=row;
    by('contactForm').hidden=false;
    by('contactNumber').value=row?.number||number.value;
    by('contactName').value=row?.name||'';
    by('contactFavorite').checked=!!row?.favorite;
    by('contactName').focus();
  }
  by('newContact').onclick=()=>edit();
  by('cancelContact').onclick=()=>{by('contactForm').hidden=true;};
  by('contactForm').onsubmit=e=>{
    e.preventDefault();
    const row={number:by('contactNumber').value.replace(/[^\d+]/g,''),name:by('contactName').value.trim(),favorite:by('contactFavorite').checked};
    if(!row.number||!row.name)return;
    const dest=editing||lookup(row.number);
    if(dest)Object.assign(dest,row);else contacts.unshift(row);
    by('cancelContact').click();draw();notify('contacts',{contacts});
  };
  function render(){
    const ring=call?.state==='ringing';
    by('dialForm').hidden=!!call;by('currentCall').hidden=!call;
    by('answer').hidden=!ring; by('mute').hidden=by('dtmfPanel').hidden=ring;
    by('incoming').disabled=!!call;
    text('callState',ring?t('Ringing','In arrivo'):call?t('Connected','In linea'):t('Ready','Pronto'));
    text('callerName',call?.name||'');
    text('callerNumber',call?.number||'');
    text('mute',call?.muted?t('Unmute','Riattiva'):t('Mute','Silenzia'));
    text('audioNotice',t('Simulated call','Chiamata simulata'));
    notify('state',{call,missed});draw();
  }
  function begin(n,ring){
    if(call||!n)return;
    call={token:String(Date.now()),local:true,name:lookup(n)?.name||n,number:n,incoming:ring,
      connected:ring?null:Date.now()/1000,state:ring?'ringing':'active'};
    text('duration','00:00');text('dtmfStatus','');render();
  }
  by('readHistory').onclick=()=>{missed=0;render();};
  by('answer').onclick=()=>{call.state='active';call.connected=Date.now()/1000;render();};
  by('mute').onclick=()=>{call.muted=!call.muted;render();};
  by('hangup').onclick=()=>{
    const kind=call.state==='ringing'?'missed':call.incoming?'in':'out';
    calls.unshift({kind,number:call.number,at:Date.now()});
    if(kind==='missed')missed++;
    call=null;render();
  };
  by('incoming').onclick=()=>begin(contacts[1].number,true);
  by('dialForm').onsubmit=e=>{e.preventDefault();begin(number.value,false);};
  number.oninput=()=>{by('dial').disabled=!/\d/.test(number.value);};
  by('backspace').onclick=()=>prepare(number.value.slice(0,-1));
  for (const k of '123456789*0#'){
    by('keypad').append(button(k,()=>prepare((number.value+k).slice(0,40))));
    by('dtmfKeys').append(button(k,()=>{by('dtmfStatus').textContent+=k;}));
  }
  text('demoHint',t('Simulate a call without using audio devices.','Simula una chiamata senza usare i dispositivi audio.'));
  text('incoming',t('Simulate incoming call','Simula chiamata in arrivo'));
  text('numberHelp',t('Try a sample number or select a contact.','Prova un numero di esempio o scegli un contatto.'));
  document.querySelector('.dial-note').textContent=t('No calls leave this demo.','Nessuna chiamata reale.');
  for(const [id,val] of Object.entries({modemState:'Demo Mobile',audioState:'Demo',dataState:'Online',lineOperator:'Demo Mobile',lineNetwork:'5G + LTE',
      permissionState:t('Not used','Non usato'),permissionHelp:t('Microphone off','Microfono spento'),alertsState:'Demo',
      alertsHelp:t('In this tab only','Solo in questa scheda'),serviceVersion:'Demo'}))text(id,val);
  window.addEventListener('message',e=>{
    if(e.origin!==location.origin||e.source!==parent)return;
    const msg=e.data;
    if(msg?.type==='telephone:prepare')prepare(msg.number);
    if(msg?.type==='telephone:control'&&call&&call.token===msg.token&&['answer','mute','hangup'].includes(msg.action))by(msg.action).click();
  });
  setInterval(()=>{
    if(call?.connected){
      notify('state',{call,missed});
      const seconds=Math.floor(Date.now()/1000-call.connected);
      text('duration',[Math.floor(seconds/60),seconds%60].map(n=>String(n).padStart(2,'0')).join(':'));
    }
    by('levelMeter').value=call?.connected&&!call.muted?by('level').value*(.5+.4*Math.sin(Date.now()/370)):0;
  },500);
  new ResizeObserver(()=>notify('size',{height:document.querySelector('.shell').offsetHeight+30})).observe(document.querySelector('.shell'));
  notify('ready');render();
})();
