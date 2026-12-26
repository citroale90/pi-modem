(async()=>{
const wait=()=>new Promise(r=>setTimeout(r,25));
const check=(v,k)=>{if(!v)errors.push(k)};
try{
 await wait();
 check(smsParts('a'.repeat(160))===1&&smsParts('a'.repeat(161))===2&&smsParts('€'.repeat(81))===2&&smsParts('😄'.repeat(36))===2,'segments');
 check(t9('Élena')==='35362','T9');
 $('options').click();$('theme').value='light';$('theme').onchange();check(document.documentElement.classList.contains('light'),'theme');$('done').click();
 sim.contacts[0].favorite=true;await refresh();check(!!document.querySelector('.favorites button'),'favorites');
 prepare('3536');check($('matches').textContent.includes('Elena'),'matches');
 openSpeed('2');const selection=$('bindings').querySelector('select');selection.selectedIndex=1;selection.onchange();check(quick[2]===names[0].number,'speed');$('doneSpeed').click();
 navigate('sms');await wait();document.querySelectorAll('.pin')[1].click();check(document.querySelector('.pin').getAttribute('aria-pressed')==='true','pin');
 navigate('calls');
 check(tab==='calls'&&$('rows').querySelectorAll('.person').length===6,'home');
 check(!document.body.textContent.match(/Panoramica|Docker|Diagnostica/),'panel');
 $('miss').click();check($('rows').querySelectorAll('.person').length===1,'filter');
 $('all').click();
 for(const t of ['sms','book','keys','calls']){
  navigate(t);await wait();
  check(document.documentElement.scrollWidth<=innerWidth+1&&$('shell').scrollWidth<=innerWidth+1,t+' width');
  check([...document.querySelectorAll('nav button')].every(b=>b.scrollWidth<=b.clientWidth+1),t+' nav');
  check($('rows').scrollWidth<=$('rows').clientWidth+1,t+' rows');
  if(t==='keys')check($('dial').getBoundingClientRect().bottom<=document.querySelector('nav').getBoundingClientRect().top+1,'call visible');
 }
 $('rows').querySelector('[aria-label^="SMS a"]').click();await wait();
 check($('bubbles').children.length===2,'open chat');check(!log.some(([u])=>u.endsWith('/send')),'no auto send');
 $('draft').value='Bozza';$('draft').dispatchEvent(new Event('input'));
 $('fromChat').click();check(tab==='keys'&&$('number').value===names[0].number,'prepare');
 check(!log.some(([u])=>u.includes('dial')),'no auto dial');
 $('textNumber').click();await wait();check($('draft').value==='Bozza','draft');
 $('sendBtn').click();$('sendBtn').click();await wait();check(log.filter(([u])=>u.endsWith('/send')).length===1,'SMS once');
 check(window.piPhone.back()&&tab==='sms'&&!thread,'back');
 $('create').click();check($('editor').open,'compose');window.piPhone.back();
 navigate('book');check(!$('importBar').hidden,'book access');
 $('rows').querySelector('.person').click();check(!$('favField').hidden,'favorite edit');$('editor').close();
 check(window.piPhone.handle('sms',names[0].number),'sms link');await wait();
 $('remove').click();check($('deleteChat').open,'confirm deletion');window.piPhone.back();
 check(!$('deleteChat').open&&thread,'abort deletion');
 $('draft').value='persist';$('draft').dispatchEvent(new Event('input'));
 try{check(localStorage.getItem('sms.drafts').includes('persist'),'persistence')}catch{}
 textDemo.push({direction:'IN',text:'Codice di verifica 123456'});await readChat();
 check($('bubbles').textContent.includes('Copia codice'),'OTP');
 check(window.piPhone.handle('callback','')&&tab==='keys'&&$('number').value===names[1].number,'missed callback');
 navigate('keys');
 const ownNumber='3330000042',other='3330000043';
 function storeNumber(n){
  $('myNumber').click();$('personalNumber').value=n;$('personalForm').requestSubmit();
 }
 storeNumber('invalid');
 check($('personal').open&&!$('personalError').hidden,'invalid number');$('cancelNumber').click();
 const first=log.length;
 storeNumber('333 000 00 42');
 check(!$('personal').open&&personal==='+39'+ownNumber,'number saved');
 let starts=0;phone.start=async()=>{starts++;throw Error('unexpected audio')};
 for(const n of [ownNumber,'+39'+ownNumber,'00 39 (333) 000-00.42']){
  prepare(n);check(!$('selfWarning').hidden&&$('dial').disabled,'disabled '+n);
  await startCall('dial');check(starts===0,'no microphone');
 }
 check(log.slice(first).every(([url,body])=>!url.endsWith('dial')&&!url.includes(ownNumber)&&!body?.includes(ownNumber)),'local only');
 check(!blocked('+44'+ownNumber)&&!blocked(other)&&!blocked('112'),'other numbers');
 $('eraseBtn').click();check($('selfWarning').hidden,'erase');$('digits').children[1].click();check(!$('selfWarning').hidden,'retype');
 prepare(other);check(!$('dial').disabled&&$('selfWarning').hidden,'other enabled');
 const beforeIncoming=log.length;
 for(const n of [ownNumber,'+39'+ownNumber,'0039'+ownNumber,'39'+ownNumber]){
  sim.call={state:'ringing',direction:'in',token:'mine',number:n};await refresh();
  check($('live').hidden&&!$('selfIncoming').hidden&&window.piPhone.localState()==='idle','self silent '+n);
  check(!window.piPhone.handle('answer','mine')&&!window.piPhone.handle('hangup','mine'),'no incoming actions');
  await act('ring-mute');await act('hangup');await startCall('answer');
 }
 check(starts===0&&!log.slice(beforeIncoming).some(([url])=>/ring-mute|hangup|answer/.test(url)),'no shared commands');
 sim.call.state='active';sim.call.owned=true;await refresh();
 check(!$('remoteLabel').hidden&&$('selfIncoming').hidden,'answered elsewhere');
 for(const n of [other,'',null]){
  sim.call={state:'ringing',direction:'in',token:'other',number:n};await refresh();
  check(!$('live').hidden&&$('selfIncoming').hidden&&!$('answer').hidden,'allow other and anonymous');
 }
 sim.call=null;await refresh();
 sim.history[1].id='a'.repeat(32);
 sim.history.unshift({id:'b'.repeat(32),number:ownNumber,outcome:'missed',started:Date.now()/1000,direction:'in',quality:{tx_counts:{input:6},tx_discarded_frames:2}});
 await refresh();
 check(window.piPhone.handle('callback','a'.repeat(32))&&$('number').value===names[1].number,'callback matches notification');
 navigate('calls');check($('rows').textContent.includes('2 scarti su 6'),'audio report');
 sim.history.shift();await refresh();
 storeNumber(names[1].number);
 window.piPhone.handle('callback','');check($('dial').disabled,'callback blocked');
 navigate('calls');$('rows').querySelectorAll('[aria-label^="Prepara chiamata"]')[1].click();check($('dial').disabled,'history blocked');
 navigate('book');$('rows').querySelector('[aria-label="Prepara chiamata a Luca Conti"]').click();check($('dial').disabled,'book blocked');
 openChat(names[1].number);await wait();$('fromChat').click();check($('dial').disabled,'chat blocked');
 $('myNumber').click();$('clearNumber').click();check(!personal&&!$('dial').disabled,'number removed');
 storeNumber('0044 777 1234567');check(blocked('+447771234567'),'foreign format');
 $('myNumber').click();$('clearNumber').click();
 navigate('sms');
 sim.call={state:'dialing',owned:true,direction:'out',token:'pc',number:ownNumber};await refresh();
 check(!$('remoteLabel').hidden&&$('answer').hidden&&window.piPhone.localState()==='idle','remote dialing');
 sim.call.state='active';await refresh();
 $('end').click();check($('question').open&&sim.call,'remote consent');$('no').click();
 sim.call.transfer_id='abc';sim.call.audio_ready=true;await refresh();check(!$('transfer').hidden&&$('transfer').textContent==='Continua qui','receive transfer');
 check(!$('remoteLabel').hidden&&$('mute').hidden&&$('toneBtn').hidden,'remote active');
 Object.assign(sim.call,{network_codec:'EVS-SWB',encoder_rate:16000,audio_ready:true,audio_latency:{pcm_rate:16000}});await refresh();
 check($('format').textContent.includes('EVS-SWB')&&$('format').textContent.includes('Pi 16 kHz')&&!$('format').hidden,'wideband');
 sim.call.audio_latency={pcm_rate:8000,pcm_fallback:true};await refresh();
 check($('format').textContent.includes('8 kHz (ripiego)'),'fallback');
 $('mini').click();check($('resume').textContent.includes('gestita da un altro dispositivo'),'remote minimized');
 sim.call.owned=false;await refresh();
 check($('remoteLabel').hidden&&!$('answer').hidden&&!$('resume').textContent.includes('altro dispositivo'),'unowned');
 sim.call=null;await refresh();
 phone.start=async()=>{phone.session='test';return 'test'};phone.stop=async()=>{phone.session=null};
 sim.call={state:'ringing',token:'test1',number:names[0].number};await refresh();
 check(!$('live').hidden&&$('remoteLabel').hidden&&!window.piPhone.handle('answer','wrong'),'id guard');
 check(window.piPhone.handle('answer','test1'),'answer');await wait();
 phone.stats.codec='opus';
 check(window.piPhone.controls()==='test1-0-0','notify');
 window.piPhone.handle('endLocal','test1-4');check(!busy&&!!sim.call,'stale action');
 $('transfer').click();check($('question').open,'offer');$('no').click();
 check(window.piPhone.localState()==='active'&&$('remoteLabel').hidden,'local audio state');
 Object.assign(sim.call,{network_codec:'EVS-SWB',encoder_rate:16000,audio_ready:true,audio_latency:{pcm_rate:16000}});await refresh();
 check($('format').textContent.includes('EVS-SWB')&&$('format').textContent.includes('Pi 16 kHz')&&!$('format').hidden,'wideband');
 sim.call.audio_latency={pcm_rate:8000,pcm_fallback:true};await refresh();
 check($('format').textContent.includes('8 kHz (ripiego)'),'fallback');
 check(!$('format').textContent.includes('HD Voice'),'no HD fallback');
 sim.call.audio_latency={pcm_rate:16000};await refresh();check($('format').textContent.includes('HD Voice'),'HD Voice');
 $('mini').click();check(!$('resume').hidden&&tab==='sms','mini');
 $('resume').click();$('end').click();await wait();check($('live').hidden,'end');
 sim.call={state:'ringing',token:'test2'};await refresh();
 check(window.piPhone.handle('hangup','test2'),'decline');await wait();
 check(window.piPhone.localState()==='idle','idle');
}catch(e){errors.push(e.message)}
parent.postMessage({width:innerWidth,errors},'*');
})();
