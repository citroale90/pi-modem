(async()=>{
 const wait=()=>new Promise(r=>setTimeout(r,40));
 const check=(v,msg)=>{if(!v)errors.push(msg)};
 const rect=e=>e.getBoundingClientRect();
 function inspect(name){
  for(const node of document.querySelectorAll('#shell, #live, #callInfo, #rows, #keysWrap, #bubbles, #lists, #keyboard, #thread, .actions, .row, .person, .bubble, button, header, .search, .audioReport, #compose, #smsInfo, #filters, nav,dialog[open]')){
   if(!node.offsetWidth||node.closest('.favorites,#matches'))continue;
   const box=rect(node), tag=name+' '+(node.id||node.className||node.tagName);
   check(node.scrollWidth<=node.clientWidth+2,tag+' overflow '+(node.scrollWidth-node.clientWidth));
   check(box.left>=-1&&box.right<=innerWidth+1,tag+' bounds');
  }
  for(const h of document.querySelectorAll('#lists header,#keyboard header,#thread header,nav')){
   if(!h.offsetWidth)continue;
   const kids=[...h.children].filter(x=>x.offsetWidth);
   kids.forEach((kid,i)=>{
    const a=rect(kid);
    check(a.left>=rect(h).left-1&&a.right<=rect(h).right+1,name+' header bounds');
    for(const next of kids.slice(i+1)){
     const b=rect(next);
     check(a.right<=b.left||b.right<=a.left||a.bottom<=b.top||b.bottom<=a.top,name+' controls overlap');
    }
   });
   if(h.tagName==='NAV'){
    check(kids[0].offsetTop===kids[1].offsetTop&&kids[2].offsetTop===kids[3].offsetTop,name+' uneven navigation');
    for(const btn of kids)check(Math.abs(rect(btn.querySelector('svg')).top+rect(btn.querySelector('svg')).height/2-rect(btn).top-rect(btn).height/2)<=1,name+' icon alignment');
   }
  }
  for(const e of document.querySelectorAll('#callActions,#callTools,#tones,#compose,nav')){
   if(e.offsetWidth)check(rect(e).bottom<=innerHeight+1&&rect(e).top>=-1,name+' '+(e.id||e.tagName)+' out')
  }
 }
 try{
 await wait();
 names[0].name='Cooperativa internazionale servizio di assistenza e informazioni';
 names[1].name='SERVIZIOCOMUNICAZIONIAUTOMATICHEITALIA'.repeat(2);
 names.forEach(c=>c.favorite=true);
 sim.history[0].quality={network_codec:'EVS-SWB',encoder_rate:16000,pcm_rate:16000,tx_counts:{input:400},tx_discarded_frames:3};
 sim.missed_calls=300;
 sms[0].mtime-=86400*455;sms[0].unread=157;sms[0].last.text='Riferimento'.repeat(42);
 await refresh();navigate('calls');$('rows').querySelector('details').open=true;inspect('calls');
 check([...document.querySelectorAll('.calls small')].every(e=>e.scrollWidth<=e.clientWidth+1),'duration');
 navigate('book');inspect('book');
 prepare('000');inspect('dialer');
 navigate('sms');await wait();inspect('sms');
 textDemo.push({direction:'IN',text:'https://example.invalid/'+'r'.repeat(420),timestamp:'18 dicembre 2026 22:26:10'});
 openChat(names[0].number);await wait();
 $('draft').value='Bozza su più righe. '.repeat(20);$('draft').dispatchEvent(new Event('input'));
 $('draft').focus();await wait();inspect('chat');check($('bubbles').clientHeight>=30,'space for chat');
 $('draft').blur();$('remove').click();inspect('delete');$('keep').click();
 sim.call={state:'ringing',direction:'in',number:names[0].number,token:'abc'};await refresh();inspect('ring');
 sim.call={...sim.call,state:'active',owned:true,audio_ready:true,network_codec:'EVS-SWB',encoder_rate:16000,audio_latency:{pcm_rate:16000},connected:Date.now()/1000-6430};
 await refresh();inspect('remote');
 local='abc';phone.stats.codec='opus';await refresh();inspect('active');
 $('toneBtn').click();check(!$('tones').hidden&&$('toneBtn').getAttribute('aria-expanded')==='true','tones');
 inspect('tones');window.piPhone.back();check($('tones').hidden,'close tones');
 $('mini').click();inspect('resume');
 }catch(e){errors.push(e.message)}
 parent.postMessage({width:innerWidth,height:innerHeight,errors},'*')
})();
