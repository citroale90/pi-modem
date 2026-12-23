'use strict';
const audioPreferences = (() => { try { return JSON.parse(localStorage.getItem('telephone.devices') || '{}'); } catch { return {}; } })();
function saveAudioPreferences() { try { localStorage.setItem('telephone.devices', JSON.stringify(audioPreferences)); } catch {} }
function audioError(error) {
  return ({NotAllowedError:'Consenti il microfono nelle impostazioni del browser per telefonare.',NotFoundError:'Nessun microfono disponibile. Collega un microfono e aggiorna i dispositivi.',NotReadableError:'Il microfono è occupato o non risponde. Chiudi le altre applicazioni che lo usano.',OverconstrainedError:'Il microfono scelto non è disponibile. Seleziona un altro dispositivo.'})[error.name] || error.message;
}
function phoneIceConfiguration(hostname=location.hostname){
  const port = 'PDM_STUN_PORT';
  if(!/^[1-9][0-9]{0,4}$/.test(port))return {iceServers:[]};
  // Numeric candidates avoid relying on browser mDNS names crossing LAN/VPN.
  return {iceServers:[{urls:'stun:'+hostname+':'+port}]};
}
function connectionError(probe=false){
  return 'Il browser non riesce a raggiungere l’audio del modem. Verifica la rete interna o NetBird.'+(probe?' La prova collegamento non usa il microfono.':'');
}
function hasAudioCandidate(pc){
  return /^a=candidate:\S+\s+1\s+udp\s+/im.test(pc.localDescription?.sdp||'');
}
function waitForAudioCandidates(pc,signal,softMs=1500,timeoutMs=12000){
  if(signal?.aborted)return Promise.reject(Error('Preparazione audio annullata'));
  if(pc.iceGatheringState==='complete')return Promise.resolve();
  // A slow optional STUN lookup must not block a usable LAN/VPN candidate.
  // The remote description stays open to peer-reflexive connectivity checks.
  return new Promise((resolve,reject)=>{
    let finished=false,softElapsed=false;
    const finish=error=>{
      if(finished)return;finished=true;clearTimeout(softTimer);clearTimeout(deadline);
      for(const event of ['icecandidate','icegatheringstatechange','connectionstatechange'])pc.removeEventListener(event,check);
      signal?.removeEventListener('abort',cancel);
      error?reject(error):resolve();
    };
    const cancel=()=>finish(Error('Preparazione audio annullata'));
    const check=()=>{
      if(pc.connectionState==='closed')cancel();
      else if(pc.iceGatheringState==='complete'||(softElapsed&&hasAudioCandidate(pc)))finish();
    };
    const softTimer=setTimeout(()=>{softElapsed=true;check();},softMs);
    const deadline=setTimeout(()=>finish(hasAudioCandidate(pc)?null:Error('Il browser non trova un percorso audio. Verifica la rete interna o NetBird.')),timeoutMs);
    for(const event of ['icecandidate','icegatheringstatechange','connectionstatechange'])pc.addEventListener(event,check);
    signal?.addEventListener('abort',cancel,{once:true});check();
  });
}
function waitForAudioConnection(pc,signal,probe=false,timeoutMs=10000){
  return new Promise((resolve,reject)=>{
    let finished=false;
    const finish=error=>{if(finished)return;finished=true;clearTimeout(timer);pc.removeEventListener('connectionstatechange',check);signal?.removeEventListener('abort',cancel);error?reject(error):resolve();};
    const cancel=()=>finish(Error('Preparazione audio annullata'));
    const check=()=>{if(pc.connectionState==='connected')finish();else if(['failed','closed'].includes(pc.connectionState))finish(Error(connectionError(probe)));};
    const timer=setTimeout(()=>finish(Error(connectionError(probe))),timeoutMs);
    pc.addEventListener('connectionstatechange',check);signal?.addEventListener('abort',cancel,{once:true});
    if(signal?.aborted)cancel();else check();
  });
}
async function captureMicrophone() {
  if (!navigator.mediaDevices?.getUserMedia) throw Error('Questo browser non offre accesso al microfono. Apri la pagina in un browser aggiornato.');
  const capture=navigator.mediaDevices.getUserMedia({audio:{echoCancellation:true,noiseSuppression:true,autoGainControl:true,channelCount:{ideal:1},sampleRate:{ideal:48000},latency:{ideal:0.01},...(audioPreferences.input ? {deviceId:{exact:audioPreferences.input}} : {})},video:false});
  return new Promise((resolve,reject)=>{let settled=false;const timer=setTimeout(()=>{settled=true;reject(Error('Il permesso del microfono è in attesa. Consenti l’accesso nel browser, poi riprova.'))},35000);capture.then(stream=>{if(settled){stream.getTracks().forEach(t=>t.stop());return}settled=true;clearTimeout(timer);resolve(stream)},error=>{if(settled)return;settled=true;clearTimeout(timer);reject(Error(audioError(error)))})});
}
async function generateProbeSignal(){
  const context=new AudioContext({latencyHint:'interactive'});
  try{
    await context.resume();const destination=context.createMediaStreamDestination(),gain=context.createGain(),tone=context.createOscillator();
    tone.frequency.value=900;gain.gain.value=.08;tone.connect(gain).connect(destination);tone.start();
    return {stream:destination.stream,context,tone};
  }catch(error){await context.close().catch(()=>{});throw Error(error.name==='NotAllowedError'?'Il browser ha bloccato il tono di prova. Premi nuovamente Prova collegamento.':error.message||'Il browser non riesce a generare il tono di prova.');}
}
class AudioQualityPolicy {
  constructor(){this.target=20;this.stable=0;this.measured=false;}
  update(stats){
    const jitter=stats.jitter_ms||0,loss=stats.loss_pct||0,concealed=stats.concealed_pct||0;
    const desired=jitter>70||loss>12||concealed>25?80:jitter>40||loss>5||concealed>12?60:jitter>20||loss>2||concealed>5?40:20;
    if(!stats.network_measured)return this.target;
    this.measured=true;
    if(desired>this.target){this.target=desired;this.stable=0;}
    else if(desired<this.target){if(++this.stable>=8){this.target=Math.max(desired,this.target-20);this.stable=0;}}
    else this.stable=0;
    return this.target;
  }
}
function audioHealth(stats,connection,microphoneEnded=false,playBlocked=false){
  if(microphoneEnded)return {state:'bad',label:'Microfono scollegato',help:'Apri Dispositivi audio e scegli un microfono disponibile.'};
  if(playBlocked)return {state:'warn',label:'Altoparlante da attivare',help:'Premi Ascolta per abilitare l’audio del browser.'};
  if(['failed','disconnected','closed'].includes(connection))return {state:'bad',label:'Collegamento interrotto',help:'Verifica la rete interna o NetBird. Il numero non viene richiamato automaticamente.'};
  if(!stats.network_measured)return {state:'idle',label:'In attesa di collegamento',help:'La qualità del collegamento verrà misurata durante la prova o la chiamata.'};
  if(stats.loss_pct>5||stats.uplink_loss_pct>5||stats.concealed_pct>12||stats.jitter_ms>40)return {state:'warn',label:'Rete instabile',help:'Alcuni pacchetti arrivano in ritardo o vengono persi. Verifica la rete interna o NetBird; il browser adatta il margine audio quando possibile.'};
  if(stats.browser_buffer_ms>180||stats.network_rtt_ms>200)return {state:'warn',label:'Ritardo elevato',help:'Il collegamento con il modem o il browser sta aggiungendo ritardo. Apri Tempi audio per i dettagli.'};
  return {state:'good',label:'Buona',help:'Il collegamento audio tra questo dispositivo e il modem è stabile.'};
}
class WebPhone {
  constructor(audio,onStatus,onLevel,onEnded=()=>{}){this.onEnded=onEnded;this.audio=audio;this.onStatus=onStatus;this.onLevel=onLevel;this.pc=null;this.stream=null;this.session=null;this.probe=false;this.probeContext=null;this.probeTone=null;this.timer=null;this.playBlocked=false;this.stats={};this.serverLatency={};this.statsTimer=null;this.previousInbound=null;this.policy=new AudioQualityPolicy();this.receiver=null;this.generation=0;this.releaseLock=null;this.peak=0;this.frames=0;this.audio.onplaying=()=>{if(!this.pc)return;this.playBlocked=false;this.onStatus(this.probe?'Prova collegamento: ascolta il tono · microfono chiuso':'Microfono e altoparlante collegati')};}
  async claimAudio(generation){
    if(!navigator.locks?.request)return;
    await new Promise((resolve,reject)=>{
      navigator.locks.request('pi-modem.telephone.audio',{mode:'exclusive',ifAvailable:true},async lock=>{
        if(generation!==this.generation){reject(Error('Preparazione audio annullata'));return;}
        if(!lock){reject(Error('Il microfono del telefono è già attivo in un’altra scheda. Termina lì la prova o la chiamata prima di aprirlo qui.'));return;}
        await new Promise(release=>{this.releaseLock=release;resolve();});
      }).catch(reject);
    });
  }
  setPlayoutTarget(target){
    this.stats.playout_target_ms=target;this.stats.adaptive_buffer_supported=false;
    if(this.receiver&&'jitterBufferTarget' in this.receiver){try{this.receiver.jitterBufferTarget=target;this.stats.adaptive_buffer_supported=true;}catch{}}
  }
  async output(){if(this.audio.setSinkId){try{await this.audio.setSinkId(audioPreferences.output||'');}catch(error){throw Error(({NotAllowedError:'Il browser non consente di usare l’altoparlante scelto. Seleziona l’uscita predefinita o autorizza la scelta del dispositivo.',NotFoundError:'L’altoparlante scelto non è disponibile. Seleziona l’uscita predefinita.'})[error.name]||error.message||'Uscita audio non disponibile.');}}}
  async replaceMicrophone(){
    if(!this.pc)return;
    const stream=await captureMicrophone(),track=stream.getAudioTracks()[0],sender=this.pc.getSenders().find(x=>x.track?.kind==='audio');
    try{await sender.replaceTrack(track)}catch(error){stream.getTracks().forEach(t=>t.stop());throw error}
    this.stream?.getTracks().forEach(t=>t.stop());this.stream=stream;this.watchMicrophone(track);
    this.onStatus('Microfono aggiornato durante la chiamata');
  }
  watchMicrophone(track){track.onended=()=>{if(this.stream?.getTracks().includes(track))this.onStatus('Microfono scollegato. Scegli un dispositivo disponibile per continuare.')}}
  async start(probe=false){
    if(this.pc||this.releaseLock)await this.stop();const generation=++this.generation;this.preparation=new AbortController();const preparation=this.preparation;this.probe=probe;this.playBlocked=false;this.onStatus(probe?'Preparazione segnale di prova…':'Consenti il microfono…');
    try{
      await this.claimAudio(generation);
      const capture=probe?await generateProbeSignal():{stream:await captureMicrophone()},stream=capture.stream;
      if(generation!==this.generation){stream.getTracks().forEach(t=>t.stop());capture.tone?.stop();await capture.context?.close().catch(()=>{});throw Error('Preparazione audio annullata');}
      this.stream=stream;this.probeContext=capture.context||null;this.probeTone=capture.tone||null;
      this.pc=new RTCPeerConnection(phoneIceConfiguration());const pc=this.pc;
      for(const track of this.stream.getTracks()){pc.addTrack(track,this.stream);this.watchMicrophone(track)}
      const codecs=globalThis.RTCRtpSender?.getCapabilities?.('audio')?.codecs;
      if(codecs){const rank={'audio/opus':0,'audio/pcma':1,'audio/pcmu':2};for(const t of pc.getTransceivers()){if(t.receiver.track.kind==='audio'&&t.setCodecPreferences)t.setCodecPreferences([...codecs].sort((a,b)=>(rank[a.mimeType.toLowerCase()]??3)-(rank[b.mimeType.toLowerCase()]??3)));}}
      await this.output().catch(async()=>{audioPreferences.output='';saveAudioPreferences();await this.output();this.onStatus('Altoparlante scelto non disponibile: uso quello predefinito.')});
      pc.ontrack=e=>{if(this.pc!==pc)return;if(e.track.kind==='audio'){this.receiver=e.receiver;this.setPlayoutTarget(this.policy.target);this.audio.srcObject=new MediaStream([e.track]);this.audio.play().catch(()=>{if(this.pc!==pc)return;this.playBlocked=true;this.onStatus('Riproduzione bloccata dal browser. Premi «Ascolta».')})}};
      pc.onconnectionstatechange=()=>{if(this.pc!==pc)return;if(['failed','closed','disconnected'].includes(pc.connectionState))this.onStatus('Collegamento audio interrotto. Verifica la rete interna o NetBird.');else if(pc.connectionState==='connected'&&!this.playBlocked)this.onStatus(this.probe?'Prova collegamento · microfono chiuso':'Microfono e altoparlante collegati')};
      const channel=pc.createDataChannel('telephone');channel.onopen=()=>{if(this.pc!==pc)return;channel.send('ping');this.timer=setInterval(()=>{if(channel.readyState==='open')channel.send('ping')},2000)};
      channel.onmessage=e=>{if(this.pc!==pc)return;try{const stats=JSON.parse(e.data);if(stats.event==='media-ended'){const session=this.session;this.stop();this.onEnded(stats.reason,session);return;}this.serverLatency=stats.latency||{};this.peak=stats.mic_peak||0;this.frames=stats.mic_frames||0;this.onLevel(this.peak,this.frames,{...this.stats,...this.serverLatency})}catch{}};
      this.onStatus('Collegamento audio…');await pc.setLocalDescription(await pc.createOffer());
      const gatheringStarted=Date.now();await waitForAudioCandidates(pc,preparation.signal);
      this.stats.ice_gather_ms=Date.now()-gatheringStarted;this.stats.ice_partial=pc.iceGatheringState!=='complete';
      if(generation!==this.generation)throw Error('Preparazione audio annullata');
      const answer=await request('media/offer',{sdp:pc.localDescription.sdp,type:'offer',probe});
      if(generation!==this.generation){request('media/end',{session:answer.session}).catch(()=>{});throw Error('Preparazione audio annullata');}
      this.session=answer.session;
      await pc.setRemoteDescription(answer);
      if(generation!==this.generation)throw Error('Preparazione audio annullata');
      if(pc.connectionState!=='connected')await waitForAudioConnection(pc,preparation.signal,probe);
      if(generation!==this.generation)throw Error('Preparazione audio annullata');
      this.statsTimer=setInterval(()=>this.pollStats().catch(()=>{}),1000);this.pollStats().catch(()=>{});if(!this.playBlocked)this.onStatus(probe?'Prova collegamento: ascolta il tono · microfono chiuso':'Microfono e altoparlante collegati');return this.session;
    }catch(error){if(generation===this.generation)await this.stop();throw Error(error.message||'Preparazione audio non riuscita. Riprova.');}
  }
  async pollStats(){
    const pc=this.pc;if(!pc)return;const reports=await pc.getStats();if(this.pc!==pc)return;
    const values=[...reports.values()],transport=values.find(s=>s.type==='transport'&&s.selectedCandidatePairId);
    const pair=transport?reports.get(transport.selectedCandidatePairId):values.find(s=>s.type==='candidate-pair'&&s.nominated&&s.state==='succeeded');
    if(Number.isFinite(pair?.currentRoundTripTime))this.stats.network_rtt_ms=Math.round(pair.currentRoundTripTime*1000);
    const remote=values.find(s=>s.type==='remote-inbound-rtp'&&(s.kind||s.mediaType)==='audio');
    if(Number.isFinite(remote?.fractionLost)&&remote.fractionLost>=0&&remote.fractionLost<=1)this.stats.uplink_loss_pct=Math.round(remote.fractionLost*1000)/10;
    const inbound=values.find(s=>s.type==='inbound-rtp'&&(s.kind||s.mediaType)==='audio');
    const codec=inbound?.codecId&&reports.get(inbound.codecId);if(codec?.mimeType)this.stats.codec=codec.mimeType.replace(/^audio\//,'');
    if(inbound&&Number.isFinite(inbound.jitterBufferDelay)&&Number.isFinite(inbound.jitterBufferEmittedCount)){
      let previous=this.previousInbound;
      if(previous&&(previous.id!==inbound.id||inbound.jitterBufferEmittedCount<previous.count||inbound.jitterBufferDelay<previous.delay))previous=null;
      const emitted=previous?inbound.jitterBufferEmittedCount-previous.count:inbound.jitterBufferEmittedCount;
      if(emitted>0)this.stats.browser_buffer_ms=Math.round(1000*(inbound.jitterBufferDelay-(previous?.delay||0))/emitted);
      const received=inbound.packetsReceived-(previous?.received||0),lost=Math.max(0,inbound.packetsLost-(previous?.lost||0));
      const samples=inbound.totalSamplesReceived-(previous?.samples||0),concealed=Math.max(0,inbound.concealedSamples-(previous?.concealed||0));
      this.stats.network_measured=emitted>0;
      if(Number.isFinite(received)&&Number.isFinite(lost)&&received+lost>0)this.stats.loss_pct=Math.round(1000*lost/(received+lost))/10;
      if(Number.isFinite(samples)&&samples>0&&Number.isFinite(concealed))this.stats.concealed_pct=Math.min(100,Math.round(1000*concealed/samples)/10);
      if(Number.isFinite(inbound.jitter))this.stats.jitter_ms=Math.round(inbound.jitter*1000);
      this.previousInbound={id:inbound.id,delay:inbound.jitterBufferDelay,count:inbound.jitterBufferEmittedCount,received:inbound.packetsReceived,lost:inbound.packetsLost,samples:inbound.totalSamplesReceived,concealed:inbound.concealedSamples};
      this.setPlayoutTarget(this.policy.update(this.stats));
    }
    const capture=this.stream?.getAudioTracks()[0]?.getSettings()?.latency;if(Number.isFinite(capture))this.stats.capture_ms=Math.round(capture*1000);
    this.onLevel(this.peak,this.frames,{...this.stats,...this.serverLatency});
  }
  async stop(){++this.generation;this.preparation?.abort();this.preparation=null;const release=this.releaseLock;this.releaseLock=null;clearInterval(this.statsTimer);this.statsTimer=null;this.stats={};this.serverLatency={};this.previousInbound=null;this.policy=new AudioQualityPolicy();this.receiver=null;this.peak=0;this.frames=0;clearInterval(this.timer);this.timer=null;const session=this.session;this.session=null;if(this.stream)this.stream.getTracks().forEach(t=>t.stop());this.stream=null;const pc=this.pc;this.pc=null;if(pc)pc.close();this.audio.pause?.();this.audio.srcObject=null;if(this.probeTone){try{this.probeTone.stop()}catch{}this.probeTone=null;}const context=this.probeContext;this.probeContext=null;if(context)await context.close().catch(()=>{});if(release)release();this.onLevel(0,0,{});this.onStatus('Audio inattivo · microfono chiuso');this.probe=false;if(session)request('media/end',{session}).catch(()=>{})}
}
class CallProgressTone {
  constructor(onError=()=>{}){this.onError=onError;this.generation=0;this.current=null;this.key=null;this.failed=null;}
  update(call,localToken,volume,sink=''){
    const audible=call?.direction==='out'&&call.state==='dialing'&&call.remote_ringing&&call.token===localToken;
    if(!audible){this.stop();this.failed=null;return;}
    const key=call.token+'|'+sink;
    if(this.key===key){if(this.current)this.current.audio.volume=Math.max(0,Math.min(1,(Number(volume)||0)/100));return;}
    if(this.failed===key)return;
    this.start(key,volume,sink);
  }
  async start(key,volume,sink){
    const closed=this.stop(),generation=this.generation;this.key=key;await closed;
    if(generation!==this.generation)return;
    const context=new AudioContext({latencyHint:'interactive'}),audio=new Audio();
    const test={context,audio,nodes:[],interval:null};this.current=test;
    const valid=()=>generation===this.generation&&this.current===test;
    try{
      const destination=context.createMediaStreamDestination();audio.srcObject=destination.stream;
      audio.volume=Math.max(0,Math.min(1,(Number(volume)||0)/100));
      if(audio.setSinkId)await audio.setSinkId(sink);
      if(!valid())return;await context.resume();if(!valid())return;await audio.play();
      if(!valid()){audio.pause();return;}
      const play=()=>{
        const now=context.currentTime,gain=context.createGain(),tone=context.createOscillator();
        tone.frequency.value=425;gain.gain.setValueAtTime(0,now);gain.gain.linearRampToValueAtTime(.08,now+.02);gain.gain.setValueAtTime(.08,now+.95);gain.gain.linearRampToValueAtTime(0,now+1);
        tone.connect(gain).connect(destination);tone.onended=()=>{tone.disconnect();gain.disconnect();};tone.start(now);tone.stop(now+1.05);test.nodes=[tone];
      };
      play();test.interval=setInterval(play,5000);
    }catch(error){if(!valid())return;this.failed=key;await this.stop();this.onError(Error('Il browser non riproduce il tono di libero. La chiamata prosegue; verifica l’uscita audio.'));}
  }
  async stop(){
    ++this.generation;const test=this.current;this.current=null;this.key=null;
    if(!test)return;clearInterval(test.interval);for(const node of test.nodes){try{node.stop();}catch{}}
    test.audio.pause();test.audio.srcObject=null;await test.context.close().catch(()=>{});
  }
}
class BrowserRinger {
  constructor(){this.context=null;this.active=null;this.nodes=[]}
  async enable(){this.context=this.context||new AudioContext();await this.context.resume()}
  stop(){this.active=null;for(const node of this.nodes){try{node.stop()}catch{}}this.nodes=[];clearInterval(this.timer)}
  update(state){const p=state?.settings;if(!p)return;const clock=new Intl.DateTimeFormat('it-IT',{timeZone:'__PI_TIMEZONE__',hour:'2-digit',minute:'2-digit',hour12:false}).format(new Date());const quiet=p.quiet_enabled&&p.quiet_start!==p.quiet_end&&(p.quiet_start<p.quiet_end?clock>=p.quiet_start&&clock<p.quiet_end:clock>=p.quiet_start||clock<p.quiet_end);
    const call=state.call;if(!this.context||this.context.state!=='running'||!call||call.state!=='ringing'||state.ring_muted||quiet||p.ring_volume===0){this.stop();return}if(this.active===call.token)return;this.stop();this.active=call.token;
    const play=()=>{this.nodes.push(...playRingtoneBurst(this.context,p.ring_volume));this.nodes=this.nodes.slice(-4)};play();this.timer=setInterval(play,2000)
  }
}

// One sound envelope for incoming calls and the manual preview.
function playRingtoneBurst(context,volume,destination=context.destination){
  const now=context.currentTime,gain=context.createGain(),level=.08*Math.max(0,Math.min(100,Number(volume)||0))/100;
  gain.gain.setValueAtTime(0,now);gain.gain.linearRampToValueAtTime(level,now+.02);
  gain.gain.setValueAtTime(level,now+.65);gain.gain.linearRampToValueAtTime(0,now+.8);gain.connect(destination);
  let remaining=2;
  return [440,480].map(frequency=>{const tone=context.createOscillator();tone.frequency.value=frequency;tone.connect(gain);tone.onended=()=>{tone.disconnect();if(--remaining===0)gain.disconnect();};tone.start(now);tone.stop(now+.85);return tone;});
}
class RingtonePreview {
  constructor(onEnd=()=>{}){this.generation=0;this.current=null;this.onEnd=onEnd;}
  get active(){return !!this.current;}
  async start(volume,sink=''){
    const closed=this.stop(false),generation=this.generation;await closed;
    if(generation!==this.generation)return false;
    const context=new AudioContext({latencyHint:'interactive'}),audio=new Audio();
    const test={context,audio,nodes:[],timer:null,interval:null};this.current=test;
    try{
      const destination=context.createMediaStreamDestination();audio.srcObject=destination.stream;
      const valid=()=>generation===this.generation&&this.current===test;
      if(audio.setSinkId)await audio.setSinkId(sink);
      if(!valid())return false;
      await context.resume();if(!valid())return false;
      await audio.play();if(!valid()){audio.pause();return false;}
      const play=()=>{test.nodes.push(...playRingtoneBurst(context,volume,destination));test.nodes=test.nodes.slice(-4);};
      play();test.interval=setInterval(play,2000);
      test.timer=setTimeout(()=>{if(valid())this.stop();},4000);
      return true;
    }catch(error){if(generation!==this.generation)return false;await this.stop(false);throw error;}
  }
  async stop(notify=true){
    ++this.generation;const test=this.current;this.current=null;
    if(!test)return;
    clearTimeout(test.timer);clearInterval(test.interval);
    for(const node of test.nodes){try{node.stop();}catch{}}
    test.audio.pause();test.audio.srcObject=null;
    await test.context.close().catch(()=>{});
    if(notify&&!this.current)this.onEnd();
  }
}

function hdVoice(c,rtc){
 const q={...c,...c?.audio_latency};
 return c?.audio_ready&&q.pcm_rate>=16000&&!q.pcm_fallback&&q.encoder_rate>=16000&&
 /(?:^|[- ])(?:SWB|WB|FB)$/i.test(q.network_codec||'')&&/^opus$/i.test(rtc.stats?.codec||'');
}
// A separate receipt reconciles a lost POST reply without publishing a media key.
async function moveAudio(rtc,session,call){
 const receipt=crypto.randomUUID().replaceAll('-','');
 for(let i=0;i<35;i++){
  if(session!==rtc.session||!rtc.pc||rtc.playBlocked)throw Error('Uscita audio non pronta');
  const reports=await rtc.pc.getStats();
  if([...reports.values()].some(s=>s.type==='inbound-rtp'&&s.packetsReceived>=10)&&!rtc.audio.paused)break;
  if(i===34)throw Error('Audio non pronto. Continua sul primo dispositivo.');
  await new Promise(resolve=>setTimeout(resolve,100));
 }
 try{
  return await request('transfer',{token:call.token,media_session:session,transfer_id:call.transfer_id,handover:call.handover||0,receipt});
 }catch(error){
  if(error.status&&error.status<500)throw error;
  for(let i=0;i<4&&rtc.session===session;i++){
   await new Promise(resolve=>setTimeout(resolve,400));
   try{
    const current=(await fetch('/telefono/api/status',{cache:'no-store',signal:AbortSignal.timeout(2500)}).then(r=>r.json())).call;
    if(current?.token!==call.token)break;
    if(current.transfer_receipt===receipt)return current;
    if(current.transfer_id!==call.transfer_id)break;
   }catch{}
  }
  throw error;
 }
}
