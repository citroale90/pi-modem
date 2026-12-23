'use strict';
const $ = id => document.getElementById(id);
let state = null;
let busy = false;
let disconnected = false;
let settingsDirty = false;
let lastLists = '';
let localCallToken = null, localRevision=0;
let measuredAudio = {};
let statusSequence=0;
let noticeTimer, probeTimer, editingContact = null, importPending = null;
let historyFilter = 'all', microphonePermission = 'unknown', lineInfo = {}, probeAttempt = 0, probePending = false, lastProbe = null;
let panelVisible = false, sentContacts = '', notificationToken = null, desktopNotification = null;
const embedded = window.parent !== window;
const pageUpdates=new PhoneUpdates(document.querySelector('meta[name="telephone-build"]')?.content,()=>location.reload());

function icon(name) {
  const element = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  element.setAttribute('class', 'icon');
  element.setAttribute('aria-hidden', 'true');
  const use = document.createElementNS('http://www.w3.org/2000/svg', 'use');
  use.setAttribute('href', '#i-' + name);
  element.append(use);
  return element;
}

const phone = new WebPhone($('remoteAudio'), text => {
  $('browserAudioStatus').textContent = text;
  $('playAudio').hidden = !text.includes('Ascolta');
  renderAudioQuality();
  sendParent({type:'telephone:audio', text});
}, (peak, frames, latency = {}) => {
  measuredAudio=latency;renderAudioLatency();renderAudioQuality();
  $('micLevel').value = peak;
  $('micSignalLabel').textContent=phone.probe&&phone.pc?'Segnale di prova':'Microfono';
  $('micLevel').setAttribute('aria-label',phone.probe&&phone.pc?'Livello del segnale di prova':'Livello microfono');
  $('micLevel').title = frames ? (phone.probe?'Il segnale sintetico sta raggiungendo il modem':'Il microfono sta trasmettendo') : '';
}, (reason,session) => {
  const token=localCallToken;localCallToken=null;
  if(reason!=='transferred'&&token&&state?.call?.token===token)state.call=null;
  ringback.stop();
  message(reason==='transferred'?'Chiamata trasferita. Microfono chiuso.':reason==='call-ended'?'Chiamata conclusa. Microfono chiuso.':'Il canale audio è stato chiuso. Aggiorno lo stato della chiamata.',reason==='call-ended');
  render();refresh();
});
const browserRinger = new BrowserRinger();
const ringback = new CallProgressTone(error=>message(error.message));
const ringPreview = new RingtonePreview(() => {
  $('ringPreviewStatus').textContent='Prova suoneria conclusa. Gli avvisi non sono stati modificati.';
  renderRingPreview();
});
function renderRingPreview(){
  $('testRing').querySelector('span').textContent=ringPreview.active?'Ferma nel browser':'Prova nel browser';
  $('testRing').dataset.playing=String(ringPreview.active);
  $('testRing').disabled=!ringPreview.active&&(busy||!!state?.call||!!phone.pc||!!localTest||state?.ring_test?.state==='playing');
}
$('testRing').onclick=async()=>{
  if(ringPreview.active){await ringPreview.stop();$('ringPreviewStatus').textContent='Prova suoneria interrotta.';return;}
  if(busy||state?.call||phone.pc||localTest)return;
  const volume=Number($('ringVolume').value);
  if(!volume){$('ringPreviewStatus').textContent='Volume avvisi a 0%: aumenta il volume per ascoltare la prova.';return;}
  $('ringPreviewStatus').textContent='Preparazione suoneria…';
  const preparing=ringPreview.start(volume,audioPreferences.output||'');
  // start() first closes a previous context, then exposes its cancellation handle.
  await Promise.resolve();renderRingPreview();
  try{if(await preparing)$('ringPreviewStatus').textContent='Suoneria in prova · volume '+volume+'% · altoparlante scelto. Si ferma dopo 4 secondi.';}
  catch(error){$('ringPreviewStatus').textContent=TelephoneUI.localAudioError(error);}
  finally{renderRingPreview();}
};
const labels = {dialing:'Chiamata in corso…', ringing:'Chiamata in arrivo', active:'In conversazione', held:'In attesa', ending:'Chiusura…', unknown:'Chiamata rilevata'};
const outcomes = {completed:'Conclusa', missed:'Persa', unanswered:'Senza risposta', cancelled:'Annullata', rejected:'Rifiutata', interrupted:'Interrotta', unsupported:'Rete non compatibile'};

function message(text, success = false) {
  clearTimeout(noticeTimer);
  $('notice').textContent = text;
  $('notice').classList.toggle('success', success);
  $('notice').hidden = !text;
  if (success) noticeTimer = setTimeout(() => { $('notice').hidden = true; }, 5000);
}

async function request(path, data) {
  const response = await fetch('./api/' + path, {
    method: 'POST',
    headers: {'Content-Type':'application/json', 'X-Telephone-UI':'1', 'X-Request-ID':crypto.randomUUID()},
    body: JSON.stringify(data),
    signal: AbortSignal.timeout(path.startsWith('media/') ? 25000 : 16000)
  });
  const result = await response.json();
  if (!response.ok) throw Object.assign(Error(result.error || 'Operazione non riuscita'),{status:response.status});
  return result;
}

async function act(path, data, success) {
  const c=state?.call;
  if(data?.token&&c?.token===data.token){
    if(path==='hangup'&&c.owned&&localCallToken!==c.token&&!window.confirm('Terminare la chiamata anche sull’altro dispositivo?'))return false;
    data.handover=c.handover||0;
  }
  if (busy) return false;
  busy = true;
  render();
  try {
    await request(path, data);
    if (success) message(success, true);
    await refresh();
    return true;
  } catch (error) {
    message(error.name === 'TimeoutError' ? 'Operazione in corso: attendi lo stato prima di riprovare.' : error.message);
    return false;
  } finally {
    busy = false;
    render();
  }
}

function audioFormat(info) {
  const parts=[];
  if(info?.network_codec)parts.push('Rete '+info.network_codec+(info.encoder_rate?' · '+info.encoder_rate/1000+' kHz':''));
  if(info?.pcm_rate)parts.push('Audio locale '+info.pcm_rate/1000+' kHz'+(info.pcm_fallback?' (ripiego)':''));
  return parts.join('  /  ');
}
function duration(seconds) {
  seconds = Math.max(0, Math.floor(seconds));
  return [Math.floor(seconds / 60), seconds % 60].map(value => String(value).padStart(2, '0')).join(':');
}
function name(number) { return state?.contacts.find(contact => contact.number === number)?.name || number || 'Numero privato'; }
function health(id, text, ok) { $(id).textContent = text; $(id).className = ok ? 'ok' : 'bad'; }

function selectTab(id, focus = false) {
  for (const [tab, panel] of [['historyTab','historyPanel'], ['contactsTab','contactsPanel']]) {
    const active = tab === id;
    $(tab).classList.toggle('active', active);
    $(tab).setAttribute('aria-selected', String(active));
    $(tab).tabIndex = active ? 0 : -1;
    $(panel).hidden = !active;
  }
  if (focus) $(id).focus();
}
for (const id of ['historyTab','contactsTab']) {
  $(id).onclick = () => selectTab(id);
  $(id).onkeydown = event => {
    if (!['ArrowLeft','ArrowRight','Home','End'].includes(event.key)) return;
    event.preventDefault();
    selectTab(event.key === 'Home' ? 'historyTab' : event.key === 'End' ? 'contactsTab' : id === 'historyTab' ? 'contactsTab' : 'historyTab', true);
  };
}

function emptyState(symbol, title, text) {
  const empty = document.createElement('div');
  empty.className = 'empty-state';
  const heading = document.createElement('b'), description = document.createElement('p');
  heading.textContent = title;
  description.textContent = text;
  empty.append(icon(symbol), heading, description);
  return empty;
}

function listRow(title, subtitle, number, options = {}) {
  const row = document.createElement('div');
  row.className = 'row';
  const avatar = document.createElement('span');
  avatar.className = 'row-avatar' + (options.incoming ? ' in' : '') + (options.missed ? ' missed' : '');
  avatar.setAttribute('aria-hidden', 'true');
  if (options.contact) avatar.textContent = [...title][0].toLocaleUpperCase('it-IT');
  else avatar.append(icon('arrow'));
  const info = document.createElement('div'), heading = document.createElement('b'), description = document.createElement('p');
  info.className = 'row-info';
  heading.textContent = title;
  heading.classList.toggle('missed', !!options.missed);
  description.textContent = subtitle;
  info.append(heading, description);
  row.append(avatar, info);
  if (number) {
    const button = document.createElement('button');
    button.className = 'select-number';
    button.type = 'button';
    button.disabled = busy || !!state?.call;
    button.setAttribute('aria-label', 'Seleziona ' + title);
    button.title = 'Seleziona ' + title;
    button.append(icon('phone'));
    button.onclick = () => {
      $('number').value = number;
      $('number').focus();
      $('dialForm').scrollIntoView({block:'nearest', behavior:matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth'});
    };
    row.append(button);
  }
  return row;
}

function renderContacts() {
  const filter = $('search').value.toLocaleLowerCase('it-IT');
  $('contacts').replaceChildren();
  for (const contact of state?.contacts || []) {
    if ((contact.name + ' ' + contact.number).toLocaleLowerCase('it-IT').includes(filter)) {
      const row = listRow(contact.name, contact.number, contact.number, {contact:true});
      const actions = document.createElement('div'); actions.className = 'row-actions';
      for (const [title, caption, handler] of [
        [contact.favorite ? 'Rimuovi dai preferiti' : 'Aggiungi ai preferiti', contact.favorite ? '★' : '☆', () => act('contacts', {...contact, favorite:!contact.favorite})],
        ['Scrivi SMS', 'SMS', () => sendParent({type:'telephone:sms', number:contact.number})],
        ['Modifica contatto', 'Modifica', () => editContact(contact)],
        ['Elimina contatto', 'Elimina', () => { if (confirm('Eliminare dalla rubrica ' + contact.name + '? La cronologia e gli SMS restano disponibili.')) act('contacts/delete', {number:contact.number}, 'Contatto eliminato'); }]
      ]) {
        const button = document.createElement('button'); button.type='button';button.textContent=caption;button.title=title;button.setAttribute('aria-label',title+' · '+contact.name);button.disabled=busy;button.onclick=handler;
        if(caption==='★') button.className='favorite'; actions.append(button);
      }
      row.append(actions); $('contacts').append(row);
    }
  }
  if (!$('contacts').children.length && $('contactForm').hidden) {
    $('contacts').append(emptyState('book', filter ? 'Nessun contatto trovato' : 'La tua rubrica', filter ? 'Prova un altro nome o numero.' : 'Aggiungi un contatto con il pulsante + per ritrovarlo facilmente.'));
  }
}

function render() {
  if (!state) return;
  if(localCallToken&&(!state.call||state.call.token!==localCallToken||(state.call.handover||0)!==localRevision||state.call.state==='ending')){
    localCallToken=null;phone.stop();ringback.stop();
    $('browserAudioStatus').textContent='Microfono chiuso. Pronto per un’altra chiamata.';
  }
  health('modemState', state.ready ? 'Modem pronto' : 'Modem in ripresa', state.ready);
  health('audioState', state.audio_service_ready ? 'Servizio audio pronto' : 'Audio in avvio', state.audio_service_ready);
  renderReadiness();
  $('stopTest').hidden = !probePending && !phone.probe && !localTest;
  health('dataState', state.data.connected ? 'Internet connesso' : 'Internet non connesso', state.data.connected);
  $('version').textContent = '· v' + state.version;
  const call = state.call;
  if((call||busy||phone.pc||localTest)&&ringPreview.active)ringPreview.stop();
  renderRingPreview();
  renderLocalRinger();
  // The Android client uses its own call channel with the system ringtone.
  if (/PiModemAndroid\//.test(navigator.userAgent)) browserRinger.stop();
  else browserRinger.update(state);
  ringback.update(call,localCallToken,state.settings.speaker_volume,audioPreferences.output||'');
  for (const id of ['testAudio','testMic','testSpeaker']) $(id).disabled = busy || !!call;
  $('dtmfPanel').hidden = !call || call.state !== 'active' || call.token !== localCallToken || !state.dtmf_available;
  for (const button of $('dtmfKeys').children) button.disabled = busy;
  $('missedLabel').textContent = state.missed_calls ? state.missed_calls + ' chiamate perse da vedere' : '';
  $('readHistory').hidden = !state.missed_calls;
  publishPanelState();
  renderAudioLatency();
  renderAudioQuality();
  notifyIncoming();
  $('enableAlerts').disabled = busy;
  $('dialForm').hidden = !!call;
  $('currentCall').hidden = !call;
  $('callTitle').textContent = call ? 'Chiamata' : 'Nuova chiamata';
  $('callState').textContent = call ? call.remote_ringing?'Sta squillando':labels[call.state] || 'Chiamata' : state.ready ? 'Pronto' : 'In attesa';
  $('dial').disabled = busy || !state.ready || !state.audio_service_ready;
  $('answer').hidden = !call || !(call.state === 'ringing' || (call.state === 'active' && !call.owned));
  $('answer').textContent = call?.state === 'active' ? 'Usa audio qui' : 'Rispondi';
  $('answer').disabled = busy || !state.audio_service_ready;
  const source=!!localCallToken&&call?.token===localCallToken;
  $('transfer').hidden=!(call?.state==='active'&&call.owned&&call.audio_ready&&(source||call.transfer_id));
  $('transfer').disabled=busy;
  $('transfer').textContent=source?(call?.transfer_id?'Annulla passaggio':'Trasferisci'):'Continua qui';
  $('mute').hidden = !call || call.state !== 'active' || call.token !== localCallToken;
  $('ringMute').hidden = !call || call.state !== 'ringing' || state.ring_muted;
  for (const id of ['hangup','mute','ringMute']) $(id).disabled = busy;
  if (call) {
    $('callerName').textContent = name(call.number);
    let format=$('audioFormat');
    if(!format){
      format=document.createElement('p');format.id='audioFormat';format.className='hint';
      format.style.cssText='font-size:13px;line-height:1.5;margin:6px 0;overflow-wrap:anywhere';
      $('audioNotice').after(format);
    }
    format.textContent=(source&&hdVoice(call,phone)?'HD Voice · ':'')+audioFormat({...call,...(call.audio_ready?call.audio_latency:{})});
    format.hidden=!format.textContent;
    $('callerNumber').textContent = call.number && name(call.number) !== call.number ? call.number : call.direction === 'in' ? 'In arrivo' : 'In uscita';
    $('duration').textContent = duration(call.connected ? Date.now() / 1000 - call.connected : 0);
    $('mute').textContent = call.muted ? 'Riattiva microfono' : 'Silenzia microfono';
    $('mute').setAttribute('aria-pressed', String(call.muted));
    $('hangup').textContent = call.state === 'ringing' ? 'Rifiuta' : 'Termina';
    $('audioNotice').textContent = call.owned&&call.token!==localCallToken ? 'Questa chiamata usa l’audio di un’altra pagina o dispositivo.' : call.audio_ready ? (call.muted ? 'Microfono silenziato' : 'Audio della pagina attivo') : call.state === 'active' ? (call.audio_phase==='waiting_modem'?'Il modem sta preparando l’audio…':'Collegamento audio…') : call.direction === 'out' ? 'In attesa di risposta' : 'Rispondi per iniziare la conversazione';
  }
  if (!settingsDirty && !document.activeElement?.closest('#settingsForm') && document.activeElement !== $('volume')) {
    const preferences = state.settings;
    for (const [input, label, key] of [['volume','volumeLabel','speaker_volume'], ['gain','gainLabel','microphone_gain'], ['ringVolume','ringLabel','ring_volume']]) {
      $(input).value = preferences[key];
      $(label).textContent = preferences[key] + '%';
    }
    $('quiet').checked = preferences.quiet_enabled;
    $('quietStart').value = preferences.quiet_start;
    $('quietEnd').value = preferences.quiet_end;
  }
  $('historyCount').textContent = state.history.length;
  $('contactsCount').textContent = state.contacts.length;
  const signature = JSON.stringify([state.history, state.contacts, !!call, busy, TelephoneUI.dateKey(Date.now()/1000)]);
  if (signature !== lastLists) {
    lastLists = signature;
    renderHistory();
    renderContacts();
  }
  checkPageUpdate();
}

async function refresh() {
  const sequence=++statusSequence;
  try {
    const response=await fetch('./api/status'+(state?.book?'?book='+state.book:''),{cache:'no-store',signal:AbortSignal.timeout(4000)});
    if(!response.ok)throw Error('Servizio in avvio');
    const next=await response.json();if(sequence!==statusSequence)return;if(!next.contacts&&next.book===state?.book)next.contacts=state.contacts;state=next;
  } catch(error) {
    if(sequence!==statusSequence)return;
    disconnected=true;health('modemState','Telefono non raggiungibile',false);$('dial').disabled=true;
    message('Il servizio telefonico non risponde. Riprovo automaticamente.');return;
  }
  if(disconnected){message('');disconnected=false;}
  try {
    render();if(state.error&&!busy)message(state.error);
  } catch(error) {
    console.error('Aggiornamento interfaccia telefono:',error);
    message('La pagina non riesce ad aggiornarsi. Ricarica il pannello.');
  }
}

for (const [digit, letters] of [['1',''], ['2','ABC'], ['3','DEF'], ['4','GHI'], ['5','JKL'], ['6','MNO'], ['7','PQRS'], ['8','TUV'], ['9','WXYZ'], ['+','PREFISSO'], ['0',''], ['00','ESTERO']]) {
  const button = document.createElement('button');
  button.type = 'button';
  button.textContent = digit;
  button.setAttribute('aria-label', digit);
  const caption = document.createElement('small');
  caption.textContent = letters;
  button.append(caption);
  button.onclick = () => {
    if (digit === '+' && $('number').value) return;
    if ($('number').value.length + digit.length <= 40) $('number').value += digit;
  };
  $('keypad').append(button);
}
$('backspace').onclick = () => { $('number').value = $('number').value.slice(0, -1); $('number').focus(); };

async function beginCall(action) {
  if (busy) return;
  if(action==='dial'&&state?.call){message('È già presente una chiamata. Termina quella attuale prima di chiamare.');return;}
  if(action==='answer'&&(!state?.call||(state.call.state!=='ringing'&&!(state.call.state==='active'&&!state.call.owned)))){message('La chiamata è già gestita da un’altra pagina oppure è terminata.');return;}
  const initial=state?.call;
  if(action==='transfer'&&(!initial?.transfer_id||localCallToken||phone.pc))return;
  const token = state?.call?.token, destination = $('number').value;
  if (action === 'dial') {
    const cleaned = destination.replace(/[\s().-]/g, '').replace(/^00/, '+');
    if (!/^\+?[0-9]{3,15}$/.test(cleaned)) { message('Inserisci un numero valido. Per l’estero usa +prefisso o 00prefisso.'); $('number').focus(); return; }
  }
  clearTimeout(probeTimer);
  busy = true;
  lastProbe = null;
  message('');
  render();
  try {
    await ringPreview.stop();
    await browserRinger.enable();
    const session = await phone.start(false);
    microphonePermission='granted';renderReadiness();
    const data = action === 'dial' ? {number:destination, media_session:session} : {token, media_session:session};
    const result = action==='transfer'?await moveAudio(phone,session,initial):await request(action, data);
    if(phone.session===session){localCallToken=result.token||data.token;localRevision=result.handover||0;statusSequence++}
    await refresh();
  } catch (error) {
    message(error.message);
    await phone.stop();
  } finally {
    busy = false;
    render();
  }
}
$('dialForm').onsubmit = event => { event.preventDefault(); beginCall('dial'); };
$('transfer').onclick=()=>{
 const c=state?.call;if(!c||busy)return;
 if(c.token!==localCallToken){if(c.transfer_id)beginCall('transfer');return}
 if(!c.transfer_id&&!confirm('Per 45 secondi un altro dispositivo del Pi potrà continuare la chiamata. Apri Telefono e scegli «Continua qui».'))return;
 act('transfer-offer',{token:c.token,media_session:phone.session,enable:!c.transfer_id},c.transfer_id?'Passaggio annullato':'Scegli «Continua qui» sul secondo dispositivo entro 45 secondi.');
};
$('answer').onclick = () => beginCall('answer');
for (const [id, path] of [['hangup','hangup'], ['ringMute','ring-mute']]) $(id).onclick = () => { if (state?.call) act(path, {token:state.call.token}); };
$('mute').onclick = () => { if (state?.call) act('mute', {token:state.call.token, muted:!state.call.muted}); };
$('volume').oninput = () => { $('volumeLabel').textContent = $('volume').value + '%'; };
$('volume').onchange = () => act('settings', {speaker_volume:Number($('volume').value)});
$('settingsForm').oninput = () => {
  settingsDirty = true;
  $('gainLabel').textContent = $('gain').value + '%';
  $('ringLabel').textContent = $('ringVolume').value + '%';
};
$('settingsForm').onsubmit = async event => {
  event.preventDefault();
  if (await act('settings', {microphone_gain:Number($('gain').value), ring_volume:Number($('ringVolume').value), quiet_enabled:$('quiet').checked, quiet_start:$('quietStart').value, quiet_end:$('quietEnd').value}, 'Impostazioni salvate')) settingsDirty = false;
};
$('search').oninput = renderContacts;
$('newContact').onclick = () => editContact(null);
$('cancelContact').onclick = () => { $('contactForm').hidden = true; renderContacts(); };
$('contactForm').onsubmit = async event => {
  event.preventDefault();
  if (await act('contacts', {name:$('contactName').value, number:$('contactNumber').value, favorite:$('contactFavorite').checked, ...(editingContact ? {old_number:editingContact.number} : {})}, 'Contatto salvato')) { $('contactForm').hidden = true; $('contactForm').reset(); editingContact=null; renderContacts(); }
};
$('enableAlerts').onclick = async () => {
  try {
    await browserRinger.enable();
    const permission = 'Notification' in window ? await Notification.requestPermission() : 'unsupported';
    $('enableAlerts').querySelector('span').textContent = permission === 'granted' ? 'Avvisi desktop attivi' : 'Suoneria attiva';
    $('enableAlerts').classList.add('enabled'); $('enableAlerts').setAttribute('aria-pressed','true');
    message(permission === 'granted' ? 'Suoneria e notifiche attive finché il pannello resta aperto.' : permission === 'denied' ? 'Suoneria attiva. Per le notifiche desktop consenti gli avvisi nelle impostazioni del browser.' : 'Suoneria attiva. Questo browser non ha abilitato le notifiche desktop.', true);
  } catch(error) {message(error.message)}
};
$('playAudio').onclick = () => { $('remoteAudio').play().then(() => { $('playAudio').hidden = true; }).catch(error => message(error.message)); };
async function stopTests() {
  ++probeAttempt; probePending=false; clearTimeout(probeTimer);
  await phone.stop(); await stopLocalTest(); busy=false;
  $('browserAudioStatus').textContent='Prova interrotta · microfono chiuso';message('Prova interrotta. Audio e microfono chiusi.',true);render();
}
$('stopTest').onclick=stopTests;
$('testAudio').onclick = async () => {
  if (busy || state?.call) return;
  busy=true; message(''); render();
  await ringPreview.stop();await stopLocalTest();
  const attempt=++probeAttempt; probePending=true; lastProbe=null;
  clearTimeout(probeTimer); busy=true; message(''); render();
  try {
    await phone.start(true);
    if(attempt!==probeAttempt)return;
    probePending=false;
    lastProbe={at:Date.now(),ok:true};
    message('Collegamento audio stabilito. Ascolta il tono: questa prova non usa il microfono.',true);
    probeTimer=setTimeout(async()=>{if(attempt!==probeAttempt)return;await phone.stop();$('browserAudioStatus').textContent='Prova collegamento conclusa · microfono non utilizzato';render();},8000);
  } catch(error) {
    if(attempt===probeAttempt){lastProbe={at:Date.now(),ok:false,error:error.message};message(error.message);}
  } finally {
    if(attempt===probeAttempt){probePending=false;busy=false;render();}
  }
};
window.addEventListener('beforeunload', event => { if(localCallToken && state?.call?.token===localCallToken){event.preventDefault();event.returnValue='';} });
window.addEventListener('pagehide', () => { phone.stop(); browserRinger.stop(); ringback.stop(); ringPreview.stop(false); });
initEnhancements();
async function loop() { await refresh(); setTimeout(loop, state?.call||localCallToken ? 250 : document.hidden ? 5000 : 1000); }
loop();

function sendParent(value){if(embedded)window.parent.postMessage(value,location.origin);}
function publishPanelState(){
  const call=state?.call;
  sendParent({type:'telephone:state', call:call?{token:call.token,state:call.state,connected:call.connected,name:name(call.number),number:call.number,muted:call.muted,local:call.token===localCallToken}:null, ready:state?.ready, missed:state?.missed_calls||0});
  const contacts=JSON.stringify(state?.contacts||[]);
  if(contacts!==sentContacts){sentContacts=contacts;sendParent({type:'telephone:contacts',contacts:state.contacts})}
}
function notifyIncoming(){
  const call=state?.call;
  if(!call||call.state!=='ringing'){desktopNotification?.close();desktopNotification=null;return}
  if(notificationToken===call.token)return;
  if(!('Notification' in window)||Notification.permission!=='granted')return;
  notificationToken=call.token;
  try{desktopNotification=new Notification('Chiamata in arrivo',{body:name(call.number),tag:'telephone-incoming',silent:true})}catch{return}
  desktopNotification.onclick=()=>{window.focus();sendParent({type:'telephone:show'});desktopNotification?.close()};
}
function editContact(contact,draft=false){
  editingContact=draft?null:contact;selectTab('contactsTab');$('contactForm').hidden=false;
  $('contactFormTitle').textContent=contact&&!draft?'Modifica contatto':'Nuovo contatto';
  $('contactName').value=contact?.name||'';$('contactNumber').value=contact?.number||'';$('contactFavorite').checked=!!contact?.favorite;
  renderContacts();$('contactName').focus();
}
async function listDevices(){
  if(!navigator.mediaDevices?.enumerateDevices){$('deviceHelp').textContent='Questo browser usa i dispositivi predefiniti del sistema.';return}
  const devices=await navigator.mediaDevices.enumerateDevices();
  for(const [id,kind,key] of [['microphone','audioinput','input'],['speaker','audiooutput','output']]){
    const select=$(id);select.replaceChildren(new Option('Predefinito del sistema',''));
    for(const [i,device] of devices.filter(d=>d.kind===kind&&d.deviceId!=='default').entries())select.add(new Option(device.label||((key==='input'?'Microfono ':'Altoparlante ')+(i+1)),device.deviceId));
    if(audioPreferences[key] && [...select.options].some(o=>o.value===audioPreferences[key]))select.value=audioPreferences[key];
    else if(audioPreferences[key]){select.add(new Option('Dispositivo precedente non disponibile',audioPreferences[key]));select.value=audioPreferences[key]}
  }
  $('speaker').disabled=!$('remoteAudio').setSinkId;
  $('deviceHelp').textContent=$('remoteAudio').setSinkId?'La scelta viene ricordata su questo browser.':'Per cambiare altoparlante usa le impostazioni audio del sistema: questo browser non consente la scelta dalla pagina.';
}
let localTest=null;
async function stopLocalTest(){
  if(!localTest)return;const test=localTest;localTest=null;cancelAnimationFrame(test.frame);clearTimeout(test.timer);test.stream?.getTracks().forEach(t=>t.stop());test.audio?.pause();await test.lock?.stop();await test.context.close().catch(()=>{});$('micLevel').value=0;$('browserAudioStatus').textContent='Prova conclusa · microfono chiuso';
}
async function testLocal(kind){
  if(busy||state?.call)return;const attempt=++probeAttempt;probePending=false;clearTimeout(probeTimer);busy=true;render();await phone.stop();await stopLocalTest();if(attempt!==probeAttempt)return;
  try{
    const context=new AudioContext({latencyHint:'interactive'});localTest={context,attempt};render();await context.resume();if(attempt!==probeAttempt)return;
    if(kind==='microphone'){
      const test=localTest;test.lock=new WebPhone({},()=>{},()=>{});await test.lock.claimAudio(test.lock.generation);
      const stream=await captureMicrophone();if(localTest!==test){stream.getTracks().forEach(t=>t.stop());throw Error('Prova microfono annullata');}test.stream=stream;
      const analyser=context.createAnalyser();context.createMediaStreamSource(stream).connect(analyser);analyser.fftSize=512;
      const values=new Float32Array(analyser.fftSize);const meter=()=>{if(!localTest)return;analyser.getFloatTimeDomainData(values);$('micLevel').value=Math.min(32768,Math.max(...values.map(Math.abs))*32768);localTest.frame=requestAnimationFrame(meter)};meter();
      microphonePermission='granted';renderReadiness();
      $('browserAudioStatus').textContent='Parla: controlla che il livello del microfono si muova. Nessun audio viene registrato.';
    }else{
      const audio=new Audio();localTest.audio=audio;
      if(audio.setSinkId)await audio.setSinkId(audioPreferences.output||'');
      const destination=context.createMediaStreamDestination(),gain=context.createGain(),tone=context.createOscillator();
      tone.frequency.value=440;gain.gain.value=.08;tone.connect(gain).connect(destination);audio.srcObject=destination.stream;await audio.play();tone.start();tone.stop(context.currentTime+1.2);
      $('browserAudioStatus').textContent='Ascolta il tono dall’altoparlante o dalle cuffie selezionate.';
    }
    const test=localTest;test.timer=setTimeout(async()=>{if(localTest!==test)return;await stopLocalTest();busy=false;render()},kind==='microphone'?7000:2000);
  }catch(error){if(attempt!==probeAttempt)return;if(localTest)message(TelephoneUI.localAudioError(error));await stopLocalTest();busy=false;render()}
}
function initEnhancements(){
  for(const digit of '123456789*0#'){
    const button=document.createElement('button');button.type='button';button.textContent=digit;button.setAttribute('aria-label','Invia tono '+digit);
    button.onclick=async()=>{if(state?.call?.token!==localCallToken)return;$('dtmfStatus').textContent='Invio tono…';const ok=await act('dtmf',{token:localCallToken,digit});$('dtmfStatus').textContent=ok?'Tono '+digit+' inviato':'Tono non confermato: controlla l’avviso';};$('dtmfKeys').append(button);
  }
  $('readHistory').onclick=()=>act('history/read',{},'Chiamate segnate come viste');
  $('exportContacts').onclick=()=>{const blob=new Blob([JSON.stringify({format:'pi-modem-contacts',version:1,contacts:state?.contacts||[]},null,2)],{type:'application/json'});const url=URL.createObjectURL(blob),link=document.createElement('a');link.href=url;link.download='rubrica-pi-modem.json';link.click();setTimeout(()=>URL.revokeObjectURL(url),1000)};
  $('importContacts').onclick=()=>$('contactFile').click();
  $('contactFile').onchange=async()=>{try{const file=$('contactFile').files[0];if(!file)return;if(file.size>4000000)throw Error('File troppo grande: massimo 4 MB.');const data=JSON.parse(await file.text());if(data.format!=='pi-modem-contacts'||data.version!==1||!Array.isArray(data.contacts)||!data.contacts.length||data.contacts.length>5000)throw Error('Usa un file JSON esportato dalla rubrica, con 1–5000 contatti.');importPending=data.contacts;$('importSummary').textContent=data.contacts.length+' contatti nel file. Verranno aggiunti solo i numeri nuovi; i contatti esistenti restano invariati.';$('importPreview').hidden=false}catch(error){message(error.message)}finally{$('contactFile').value=''}};
  $('cancelImport').onclick=()=>{importPending=null;$('importPreview').hidden=true};
  $('confirmImport').onclick=async()=>{if(!importPending||busy)return;try{const result={imported:0,skipped:0};for(let i=0;i<importPending.length;i+=200){const batch=await request('contacts/import',{contacts:importPending.slice(i,i+200)});result.imported+=batch.imported;result.skipped+=batch.skipped;}message(result.imported+' contatti importati, '+result.skipped+' già presenti.',true);importPending=null;$('importPreview').hidden=true;await refresh()}catch(error){message(error.message)}};
  $('refreshDevices').onclick=async()=>{try{if(navigator.mediaDevices?.selectAudioOutput){const choice=await navigator.mediaDevices.selectAudioOutput(audioPreferences.output?{deviceId:audioPreferences.output}:{});audioPreferences.output=choice.deviceId;saveAudioPreferences();await phone.output()}if(!phone.stream){const stream=await captureMicrophone();stream.getTracks().forEach(t=>t.stop())}await listDevices()}catch(error){message(audioError(error))}};
  $('microphone').onchange=async()=>{const old=audioPreferences.input;audioPreferences.input=$('microphone').value;try{await phone.replaceMicrophone();saveAudioPreferences()}catch(error){audioPreferences.input=old;$('microphone').value=old||'';message(audioError(error))}};
  $('speaker').onchange=async()=>{const old=audioPreferences.output;audioPreferences.output=$('speaker').value;try{await phone.output();saveAudioPreferences()}catch(error){audioPreferences.output=old;$('speaker').value=old||'';message('Altoparlante non disponibile. Premi Scegli dispositivi per autorizzarlo.')}};
  $('testMic').onclick=()=>testLocal('microphone');$('testSpeaker').onclick=()=>testLocal('speaker');
  navigator.mediaDevices?.addEventListener('devicechange',async()=>{await listDevices();const track=phone.stream?.getAudioTracks()[0];if(track?.readyState==='ended')message('Il microfono è stato scollegato. Scegli un altro microfono per continuare.');if(audioPreferences.output){const devices=await navigator.mediaDevices.enumerateDevices();if(!devices.some(d=>d.deviceId===audioPreferences.output)){audioPreferences.output='';saveAudioPreferences();await phone.output();message('Altoparlante scollegato: audio spostato sul dispositivo predefinito.')}}});
  window.addEventListener('message',event=>{
    if(!embedded||event.origin!==location.origin||event.source!==window.parent||!event.data||typeof event.data!=='object')return;
    const value=event.data;
    if(value.type==='telephone:view'){panelVisible=!!value.visible;return}
    if(value.type==='telephone:network'){lineInfo={operator:typeof value.operator==='string'?value.operator.slice(0,80):'',technology:typeof value.technology==='string'?value.technology.slice(0,80):''};renderReadiness();return}
    if(value.type==='telephone:prepare'&&typeof value.number==='string'&&value.number.length<=40){$('number').value=value.number;return}
    if(value.type!=='telephone:control'||value.token!==state?.call?.token)return;
    if(value.action==='answer')beginCall('answer');
    else if(value.action==='hangup')act('hangup',{token:value.token});
    else if(value.action==='mute'&&state?.call?.token===localCallToken)act('mute',{token:value.token,muted:!state.call.muted});
  });
  window.addEventListener('pagehide',()=>{stopLocalTest();desktopNotification?.close()});
  const observer=new ResizeObserver(()=>{if(embedded)sendParent({type:'telephone:size',height:Math.ceil(document.querySelector('.shell').getBoundingClientRect().height)+2})});observer.observe(document.querySelector('.shell'));
  listDevices().catch(()=>{});watchPermission();$('historySearch').oninput=renderHistory;
  for(const button of document.querySelectorAll('[data-history-filter]'))button.onclick=()=>{historyFilter=button.dataset.historyFilter;for(const b of document.querySelectorAll('[data-history-filter]'))b.setAttribute('aria-pressed',String(b===button));renderHistory();};
  sendParent({type:'telephone:ready'});
}

function renderAudioLatency(){
  $('latencyDetails').hidden=!phone.pc&&!state?.call;
  const entries=[];
  if(measuredAudio.codec)entries.push('Browser · '+measuredAudio.codec);
  if(Number.isFinite(measuredAudio.network_rtt_ms))entries.push('Rete (andata e ritorno): '+measuredAudio.network_rtt_ms+' ms');
  if(Number.isFinite(measuredAudio.browser_buffer_ms))entries.push('Buffer altoparlante del browser: '+measuredAudio.browser_buffer_ms+' ms');
  if(Number.isFinite(measuredAudio.rx_queue_ms))entries.push('Buffer verso il browser: '+measuredAudio.rx_queue_ms+' ms');
  const tx=state?.call?.audio_latency?.tx_queue_ms;
  if(Number.isFinite(tx))entries.push('Buffer verso il modem: '+tx+' ms');
  const native=state?.call?.audio_latency;
  if(Number.isFinite(native?.rx_chunk_ms)&&native.rx_chunk_ms>0)entries.push('Blocchi audio del modem: '+native.rx_chunk_ms+' ms');
  if(Number.isFinite(native?.rx_assembly_ms))entries.push('Arrivo del blocco completo: '+native.rx_assembly_ms+' ms');
  if(Number.isFinite(state?.call?.audio_start_ms))entries.push('Avvio audio dopo la risposta: '+state.call.audio_start_ms+' ms');
  if(Number.isFinite(native?.first_rx_ms))entries.push('Primo pacchetto audio del modem: '+native.first_rx_ms+' ms dall’apertura del ponte');
  if(Number.isFinite(measuredAudio.loss_pct))entries.push('Pacchetti persi: '+measuredAudio.loss_pct+'%');
  if(Number.isFinite(measuredAudio.uplink_loss_pct))entries.push('Pacchetti persi verso il modem: '+measuredAudio.uplink_loss_pct+'%');
  if(Number.isFinite(measuredAudio.jitter_ms))entries.push('Variazione di arrivo: '+measuredAudio.jitter_ms+' ms');
  if(measuredAudio.adaptive_buffer_supported)entries.push('Margine richiesto al browser: '+measuredAudio.playout_target_ms+' ms');
  $('latencyStatus').textContent=entries.join(' · ')||'I tempi vengono misurati quando l’audio è collegato.';
}

function renderAudioQuality(){
  let health=audioHealth(measuredAudio,phone.pc?.connectionState,phone.stream?.getAudioTracks().some(t=>t.readyState==='ended'),phone.playBlocked);
  if(state?.call?.token===localCallToken&&phone.pc?.connectionState==='connected'&&!phone.playBlocked){
    if(state.call.state==='dialing')health={state:'idle',label:state.call.remote_ringing?'Il telefono sta squillando':'In attesa di risposta',help:'Il collegamento del browser è pronto. La conversazione inizia quando il destinatario risponde.'};
    else if(state.call.state==='active'&&!state.call.audio_ready)health={state:'idle',label:'Preparazione audio del modem',help:'Il destinatario ha risposto. Il modem sta aprendo il canale della conversazione.'};
  }
  if(state?.call?.owned&&state.call.token!==localCallToken&&!phone.pc)health={state:'idle',label:'Audio su un’altra pagina',help:'La chiamata usa il microfono e l’altoparlante della pagina o del dispositivo che l’ha avviata.'};
  if(!phone.pc&&!state?.call&&lastProbe)health={state:lastProbe.ok?'good':'bad',label:lastProbe.ok?'Ultima prova riuscita':'Ultima prova non riuscita',help:lastProbe.ok?'Collegamento verificato alle '+new Date(lastProbe.at).toLocaleTimeString('it-IT',{hour:'2-digit',minute:'2-digit'})+'. La qualità verrà misurata di nuovo durante la chiamata.':lastProbe.error};
  $('audioQuality').dataset.state=health.state;$('qualityLabel').textContent=health.label;$('qualityHelp').textContent=health.help;
}


function renderHistory(){
  if(!state)return;
  const all=state.history||[],entries=TelephoneUI.filterHistory(all,state.contacts||[],historyFilter,$('historySearch').value);
  $('historySummary').textContent=entries.length+' di '+all.length+' chiamate recenti'+(entries.length?' · '+duration(entries.reduce((sum,e)=>sum+(Number(e.duration)||0),0))+' in conversazione':'');
  $('history').replaceChildren();let day='';
  for(const entry of entries){
    const key=TelephoneUI.dateKey(entry.started);
    if(key!==day){day=key;const heading=document.createElement('h3');heading.className='history-day';heading.textContent=TelephoneUI.dayLabel(entry.started);$('history').append(heading);}
    const contact=state.contacts.find(c=>c.number===entry.number),title=contact?.name||entry.name||entry.number||'Numero privato';
    const clock=new Date(entry.started*1000).toLocaleTimeString('it-IT',{timeZone:'__PI_TIMEZONE__',hour:'2-digit',minute:'2-digit'});
    const description=(entry.direction==='in'?'Ricevuta':'Effettuata')+' · '+clock+' · '+(outcomes[entry.outcome]||(entry.ended?'Conclusa':'In corso'))+(entry.connected?' · '+duration(entry.duration):'');
    const row=listRow(title,description,entry.number,{incoming:entry.direction==='in',missed:entry.outcome==='missed'});
    if(entry.number){
      const actions=document.createElement('div');actions.className='history-actions';
      const sms=document.createElement('button');sms.textContent='SMS';sms.title='Scrivi SMS a '+title;sms.setAttribute('aria-label',sms.title);sms.onclick=()=>sendParent({type:'telephone:sms',number:entry.number});actions.append(sms);
      if(!contact){const save=document.createElement('button');save.textContent='Salva';save.title='Salva '+entry.number+' in rubrica';save.setAttribute('aria-label',save.title);save.onclick=()=>editContact({name:'',number:entry.number,favorite:false},true);actions.append(save);}
      row.append(actions);
    }
    $('history').append(row);
    const reason={session:'Sessione audio chiusa',network:'Rete voce incompatibile',audio:'Errore del canale audio',timeout:'Tempo di risposta scaduto',service:'Errore del servizio',restart:'Servizio interrotto'}[entry.cause];
    const q=entry.quality;
    if(q||reason){
      const details=document.createElement('details'),label=document.createElement('summary');
      label.textContent=reason||'Statistiche audio';
      details.append(label);
      details.style.cssText='font-size:13px;margin:0 10px 12px;color:inherit;line-height:1.55;cursor:pointer';
      if(q){
        const c=q.tx_counts||{},g=q.gaps||{};
        for(const t of [
          ...(audioFormat(q)?[audioFormat(q)]:[]),
          'Microfono · '+(q.tx_discarded_frames||0)+' blocchi scartati su '+(c.input||0)+' ricevuti',
          'Avvio '+(c.startup||0)+' · coda piena '+(c.overflow||0)+' · recupero '+(c.catchup||0)+' · scaduti '+(c.expired||0),
          'Ritardo massimo in coda '+(q.tx_peak_age_ms||0)+' ms'+(q.start_ms!=null?' · avvio audio '+q.start_ms+' ms':''),
          'Intervalli ≥ 100 ms · invio '+(g.tx||0)+' · ricezione '+(g.rx||0),
          'Intervallo massimo · invio '+(g.tx_max_ms||0)+' ms · ricezione '+(g.rx_max_ms||0)+' ms',
          'Flusso Pi ↔ modem · '+Math.round(q.tx_bytes/1024)+' KiB inviati · '+Math.round(q.rx_bytes/1024)+' KiB ricevuti']){
          const line=document.createElement('div');line.textContent=t;details.append(line);
        }
      }
      $('history').append(details);
    }
  }
  if(!entries.length)$('history').append(emptyState('clock',all.length?'Nessuna chiamata trovata':'Le tue chiamate, qui',all.length?'Cambia il filtro o cerca un altro nome o numero.':'Troverai le chiamate effettuate, ricevute e perse.'));
}
async function watchPermission(){
  if(!navigator.permissions?.query)return;
  try{const permission=await navigator.permissions.query({name:'microphone'});const update=()=>{microphonePermission=permission.state;renderReadiness();};permission.onchange=update;update();}catch{}
}
function renderReadiness(){
  if(!state)return;
  $('serviceVersion').textContent='v'+state.version;
  $('lineOperator').textContent=lineInfo.operator||'SIM del modem';
  $('lineNetwork').textContent=(lineInfo.technology?'Rete dati '+TelephoneUI.technology(lineInfo.technology)+' · ':'')+(state.ready?'Servizio voce pronto':'Servizio voce in ripresa');
  const active=phone.stream&&!phone.probe;
  $('permissionState').textContent=active?'Microfono aperto':({granted:'Consentito',denied:'Bloccato',prompt:'Da autorizzare',unknown:'Da verificare'})[microphonePermission]||'Da verificare';
  $('permissionState').dataset.state=microphonePermission==='denied'?'bad':'normal';
  $('permissionHelp').textContent=microphonePermission==='denied'?'Consenti il microfono nelle impostazioni del sito.':active?'Usato soltanto per la conversazione.':'Prova microfono verifica il dispositivo; Prova collegamento verifica la rete.';
  const enabled=browserRinger.context?.state==='running',silent=TelephoneUI.quiet(state.settings)||state.settings.ring_volume===0;
  $('alertsState').textContent=enabled?(silent?'Suoneria silenziata':'Suoneria attiva'):'Da attivare';
  $('alertsHelp').textContent=enabled?(silent?'Volume a zero o fascia silenziosa attiva.':('Notification' in window&&Notification.permission==='granted'?'Notifiche desktop consentite.':'Notifiche desktop non abilitate.')):'Premi Attiva avvisi e tieni aperto il pannello.';
  $('localRingState').textContent=state.ringer_error?'Suoneria sul Raspberry: '+state.ringer_error:state.ringer_available?'Suoneria sul Raspberry: scheda audio rilevata'+(silent?' · avvisi silenziati dalle impostazioni.':'.'):'Suoneria sul Raspberry: scheda audio non collegata. Le chiamate usano l’audio del browser.';
}

function renderLocalRinger(){
  const test=state?.ring_test,playing=test?.state==='playing';
  $('testLocalRing').querySelector('span').textContent=playing?'Ferma sul Raspberry':'Prova sul Raspberry';
  $('testLocalRing').dataset.playing=String(playing);
  $('testLocalRing').disabled=busy||(!playing&&(!state?.ringer_available||!!state?.call||!!phone.pc||!!localTest||ringPreview.active));
  if(playing)$('localRingPreviewStatus').textContent='Suoneria originale in prova sul Raspberry. Si ferma dopo quattro secondi.';
  else if(test?.state==='error')$('localRingPreviewStatus').textContent=test.error||'Riproduzione sul Raspberry non riuscita';
  else if(test?.state==='completed')$('localRingPreviewStatus').textContent='Prova sul Raspberry conclusa. Se non hai sentito la suoneria, controlla altoparlante e collegamenti.';
  else if(test?.state==='stopped')$('localRingPreviewStatus').textContent='Prova sul Raspberry interrotta.';
  else if(!state?.ringer_available)$('localRingPreviewStatus').textContent='La scheda audio sul Raspberry non è rilevata.';
}
$('testLocalRing').onclick=async()=>{
  if(busy||state?.call)return;
  if(state?.ring_test?.state==='playing'){await act('ring-test/stop',{token:state.ring_test.token});return;}
  const volume=Number($('ringVolume').value);
  if(!volume){$('localRingPreviewStatus').textContent='Volume avvisi a 0%: aumenta il volume per ascoltare la prova.';return;}
  await ringPreview.stop(false);
  await act('ring-test',{volume});
};


function checkPageUpdate(){
  const focused=document.activeElement?.matches?.('input,textarea,[contenteditable="true"]')&&(document.hasFocus?.()??true);
  const safe=!!state?.ready&&!!state.audio_service_ready&&!state.call&&!localCallToken&&!busy&&!phone.pc&&!phone.stream&&!probePending&&!localTest&&!ringPreview.active&&state.ring_test?.state!=='playing'&&!settingsDirty&&!importPending&&$('contactForm').hidden&&!focused;
  pageUpdates.observe(state?.web_build,safe,{number:$('number').value,search:$('historySearch').value,tab:$('contactsTab').getAttribute('aria-selected')==='true'?'contactsTab':'historyTab',alerts:browserRinger.context?.state==='running'});
  $('updateStatus').hidden=!pageUpdates.pending;
  $('updateStatus').textContent=pageUpdates.reloading?'Aggiornamento del telefono…':'Aggiornamento pronto: verrà applicato appena il telefono è libero e le modifiche sono salvate.';
}
function restorePageDraft(){
  const draft=pageUpdates.restore();if(!draft||typeof draft!=='object')return;
  if(typeof draft.number==='string')$('number').value=draft.number.slice(0,40);
  if(typeof draft.search==='string')$('historySearch').value=draft.search.slice(0,200);
  if(draft.tab==='contactsTab')selectTab('contactsTab');
  if(draft.alerts){
    browserRinger.enable().then(()=>{
      $('enableAlerts').classList.add('enabled');$('enableAlerts').setAttribute('aria-pressed','true');$('enableAlerts').querySelector('span').textContent='Avvisi attivi';renderReadiness();
    }).catch(()=>{});
    setTimeout(()=>{if(browserRinger.context?.state!=='running')message('Telefono aggiornato. Premi Attiva avvisi per riattivare la suoneria su questo dispositivo.',true)},2000);
  }
}
restorePageDraft();
