window.errors=[];
window.onerror=msg=>errors.push(String(msg));
window.onunhandledrejection=e=>errors.push(String(e.reason));
const log=[],sim={ready:true,audio_service_ready:true,missed_calls:1,dtmf_available:true,contacts:['Elena Rossi','Luca Conti','Giulia Bianchi','Marco Fontana','Anna Moretti','Matteo Romano'].map((name,i)=>({name,number:'+39000000000'+i})),history:[]};
const names=sim.contacts;
const sms=names.map((c,i)=>({id:c.number,mtime:Date.now()/1000-i*3600,unread:i===0?2:0,last:{text:['Ci vediamo alle 18?','Perfetto, grazie!','Ti chiamo più tardi','A domani','Sono in stazione','Buona giornata'][i]}}));
sim.history=names.map((c,i)=>({number:c.number,started:Date.now()/1000-[600,1200,2400,86400,89100,180000][i],outcome:i===1?'missed':'completed',direction:i%3===0?'out':'in',duration:i===1?0:i*12+101}));
const textDemo=[{text:'Ciao, ci vediamo alle 18?',direction:'IN',timestamp:'15:10'},{text:'Va bene, a dopo!',direction:'OUT',timestamp:'15:12'}];
window.fetch=async (url,opt={})=>{
 log.push([url,opt.body]);let val;
 if(url==='/telefono/api/status')val=sim;
 else if(url==='/api/sms/threads')val={threads:sms};
 else if(url==='/api/sms/unread')val={total:2};
 else if(url.endsWith('/read'))val={unread:0};
 else if(url.startsWith('/api/sms/threads/'))val={messages:textDemo,receipt:{n:1,tail:'a'}};
 else if(url==='/api/sms/send'){textDemo.push({direction:'OUT',text:JSON.parse(opt.body).text});val={number:JSON.parse(opt.body).number}}
 else if(url==='/telefono/api/answer'){sim.call={...sim.call,state:'active',owned:true,audio_ready:true};val={token:sim.call.token}}
 else if(url==='/telefono/api/hangup'){sim.call=null;val={}}
 else{errors.push(url);throw Error('unexpected path')}
 return {ok:true,json:async()=>JSON.parse(JSON.stringify(val))};
};
