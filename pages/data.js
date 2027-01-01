// Static preview only. All data is fictional and discarded on reload.
function createDemo(start, fixtures) {
  const en = document.documentElement.lang === 'en';
  const t = (a,b) => en ? a : b;
  // Preview only. Feed the same quality fields as the SQM socket.
  let ssh='none';
  window.addEventListener('load',()=>{
    const box=document.createElement('label'),select=document.createElement('select');
    const note=document.createElement('span');
    box.className='demo-ssh hint';
    box.textContent=t('Demo · SSH during a test','Demo · SSH durante la prova');
    select.id='demoSSH';
    for(const [key,title] of [
      ['none',t('No session','Nessuna sessione')],
      ['lan_ssh',t('Direct LAN','LAN diretta')],
      ['vpn','NetBird'],
      ['nat',t('Hidden by NAT','Origine nascosta dal NAT')],
      ['mixed',t('LAN and VPN','LAN e VPN')]
    ]) select.add(new Option(title,key));
    note.setAttribute('role','status');
    select.onchange=()=>{
      ssh=select.value;
      note.textContent=ssh==='none'?'':ssh==='lan_ssh'?
        t('The test continues. New tests and band changes wait.','La misura prosegue. Nuove prove e cambi di banda attendono.') :
        t('The test stops. A remote or unidentified session is present.','La misura si ferma. È presente una sessione remota o non identificata.');
      window.updateSQM();
    };
    box.append(select,note);
    document.getElementById('bandPolicy').after(box);
  });
  const stamp = seconds => new Date(seconds*1000).toISOString();
  // Simulated day three of a local training week.
  const day = offset => {
    const d=new Date(start*1000);
    d.setDate(d.getDate()+offset);
    return [d.getFullYear(),String(d.getMonth()+1).padStart(2,'0'),String(d.getDate()).padStart(2,'0')].join('-');
  };
  const slot = new Date(start*1000);
  if(slot.getHours()>=21)slot.setDate(slot.getDate()+1);
  slot.setHours(slot.getHours()<9||slot.getHours()>=21?9:21,0,0,0);
  const clock = seconds => new Date(seconds*1000).toLocaleTimeString(en?'en-GB':'it-IT',{hour:'2-digit',minute:'2-digit'});
  const round = value => Math.round(value*10)/10;
  const wave = n => Math.sin(n/4)+.5*Math.cos(n/9);
  const names = ['modem-ui','eth-server','network-monitor','caddy','crowdsec','crowdsec-firewall-bouncer','sms-collector','telephone-service','self-healing','autoheal'];
  const services = names.map((name,i)=>({name,present:true,critical:i<5,state:'running',status:'Up 3 days (healthy)',
    health:'healthy',image:'example.invalid/demo/'+name+':stable',metadata:{autoheal:i!==9},can_start_stop:true,can_restart:true}));
  const log = [clock(start-60)+'  WAN · OK',clock(start-32)+'  DNS · OK',clock(start-12)+'  HTTP · OK'];
  let currentCall;
  window.addEventListener('message',e=>{
    if(e.origin===location.origin && e.source===document.querySelector('#telephoneFrame')?.contentWindow &&
       e.data?.type==='telephone:state')currentCall=e.data.call;
  });
  const contacts = ['Demo Desk','Studio','Test Lab','Demo Mobile'].map((name,i)=>({name,number:'+1202555010'+i,favorite:i===0}));
  const texts = en ? [
    ['Is the connection back?','Yes, the gateway is online.','Great, thanks!'],
    ['Are we still meeting tomorrow?','Yes, at 10.'],
    ['The new antenna arrived.','See you this afternoon!'],['Your demo plan renews next week.']
  ]:[
    ['È tornata la connessione?','Sì, il gateway è online.','Ottimo, grazie!'],
    ['Ci vediamo domani?','Sì, alle 10.'],
    ['È arrivata la nuova antenna.','A oggi pomeriggio!'],['Il piano demo si rinnova la prossima settimana.']
  ];
  const conversations = new Map(contacts.map(({number},i)=>[number,{id:number,unread:i===0?1:0,receipt:{n:1},
    messages:texts[i].map((text,j)=>({text,direction:j%2?'OUT':'IN',timestamp:clock(start-500-i*1700+j*90)}))}]));
  const scenarios = ['crowdsecurity/http-probing','crowdsecurity/http-crawl-non_statics','crowdsecurity/http-bad-user-agent','crowdsecurity/ssh-bf'];
  const sources = ['US','DE','FR','IT','ES','BR','GB','NL','CA','JP','AU','SE'].map((country,i)=>({
    country,network:i===2?'2001:db8::/32':'203.0.113.0/24',ip:i===2?'2001:db8::23':'203.0.113.'+(10+i),last:start-80-((i*5)%12)*1501,first:start-50000-i*80,
    count:30-i*2,organization:'Example Network '+(1+i%3),asn:'AS'+(64496+i%3),main_scenario:scenarios[i%4],as_number:64496+i%3,scenario:scenarios[i%4]}));
  const sum = list=>list.reduce((v,r)=>v+r.count,0);
  const hours = Array.from({length:24},(_,i)=>({label:clock(start-(23-i)*3600),ts:start-(23-i)*3600,count:4+(i*7)%12}));
  for(let i=0;i<12;i++)hours[i].count--;
  const sec={ts:start,available:true,crowdsec_ok:true,bouncer_ok:true,alerts_24h:sum(sources),active_decisions:6,
    firewall_metrics_available:true,dropped_packets:4287,dropped_bytes:1528431,firewall_counter_source:'crowdsec-firewall-bouncer',
    activity_24h:hours,unique_sources_24h:sources.length,country_identified:sum(sources),country_total:sum(sources),
    country_alert_counts:sources.map(({country:code,count})=>({code,count})),
    top_countries:sources.map(({country:name,count})=>({name,count})),
    top_scenarios:scenarios.map(name=>({name,count:sum(sources.filter(r=>r.scenario===name))})),
    bouncer_origins:[{origin:'crowdsec',active_decisions:4},{origin:'CAPI',active_decisions:2}],
    top_asns:sources.slice(0,3).map(r=>({name:'AS'+r.as_number+' · '+r.organization,count:sum(sources.filter(v=>v.as_number===r.as_number))})),
    alert_activity:{sources,bursts:[{scenario:scenarios[0],count:12,source_count:3,start:start-120}]},
    recent_alerts:sources.map(r=>({value:r.ip,source_ip:r.ip,created_at:stamp(r.last),as:r.organization,as_number:r.as_number,country:r.country,decisions:1,scenario:r.scenario}))};
  let speedStart=0, bypass=false, cake=true, reconnect=0;
  const gaps=[[start-4360,start-4229],[start-8350,start-8348],
    ...Array.from({length:29},(_,i)=>[start-4360-(i+1)*86400,start-4315-(i+1)*86400])];
  function result(i,at,mode){
    const row={radio:{profile:'multi',band:'B3',cell:901,earfcn:1500,arfcn:630000,rsrp:-87,sinr:16,source:i%2?'history':'live'},timestamp:stamp(at),download_mbps:round(325+wave(i*7)*22),upload_mbps:round(51+wave(i*4)*6),
      ping_ms:round(24+wave(i)*2),jitter_ms:2.1,packet_loss:0,download_latency_ms:48,upload_latency_ms:38,
      sqm:mode,isp:'Demo Mobile',server:{name:'Demo',location:'Example City'}};
    for(const dir of ['download','upload'])row[dir+'_samples']=Array.from({length:36},(_,k)=>
      round(row[dir+'_mbps']*(1-Math.exp(-(k+1)/4)+.032*wave(k*5))));
    return row;
  }
  const tests=Array.from({length:12},(_,i)=>result(i,start-600-i*7200,'active'));
  function speed(){
    if(speedStart){
      const seconds=(Date.now()-speedStart)/1000;
      const row=result(tests.length,speedStart/1000,bypass?'bypass':cake?'active':'off');
      if(seconds<10){
        const phase=seconds<1?'ping':seconds<6?'download':'upload';
        for(const [key,offset,duration] of [['download',1,5],['upload',6,4]]){
          const n=Math.max(0,Math.floor((seconds-offset)*36/duration));
          row[key+'_samples']=row[key+'_samples'].slice(0,n);
          if(n<36)row[key+'_mbps']=row[key+'_samples'].at(-1)??null;
          if(!n)row[key+'_latency_ms']=null;
        }
        return {running:true,available:true,started_at:speedStart/1000,elapsed:seconds,sqm:row.sqm,live:{...row,phase,progress:seconds/10}};
      }
      tests.unshift(row);
      speedStart=0;
    }
    return {running:false,available:true,result:tests[0]};
  }
  function status(){
    const busy=!!currentCall;
    return {ui_uptime:172800+Math.floor(Date.now()/1000)-start,action:Date.now()<reconnect?'reconnect':null,
      monitor:{units:Object.fromEntries(['crowdsec','crowdsec-firewall-bouncer'].map(n=>[n,{health:'healthy',unit_configured:true,unit:'active'}])),
        measured:true,valid:true,phone:true,call_busy:busy,traffic:1.6,
        calls:[{end:start-3600,return:start-3590,before:true,peak:5.7}],events:[{start:start-3680,end:start-3590,peak:3.4}]},
      outages:{saved:true,period:5,events:gaps.slice(0,11).filter(([a,b])=>b-a>=10).map(([a,b])=>({state:'searching',start:a,end:b}))},
      link_events:{active:true,ipv4:true,saved:true,watchdog:true,since:start-30*86400,gaps:gaps.slice(0,10),changes:[start-1200,...gaps.slice(0,9).map(v=>v[1]+24)]},
      speed_running:speed().running};
  }
  function api(url,body={},method='GET'){
    const p=url.pathname, q=url.searchParams;
    const now=Math.floor(Date.now()/1000), tick=now-start;
    const [, ,group,item,operation]=p.split('/').map(decodeURIComponent);
    switch(p){
      case '/world-countries.json':return fixtures.map;
      case '/api/services':return {services};
      case '/api/docker':return {ok:true,available:true};
      case '/api/services/stats':return {stats:Object.fromEntries(services.map((s,i)=>[s.name,s.state==='running'?{
        cpu_percent:round(1+(9-i)*.8+wave(tick+i)),memory_bytes:25000000*(10-i),memory_percent:round(.29*(10-i)),
        network_rx_bytes:166772136*(10-i)+tick*2400,network_tx_bytes:64873213*(10-i)+tick*2000
      }:{cpu_percent:0,memory_bytes:0,memory_percent:0,network_rx_bytes:0,network_tx_bytes:0}]))};
      case '/api/self-healing':return {cycle_verified:true,failed_checks:[],pending_checks:[],critical_count:5,container_state:'running',public_ip:'192.0.2.10',
        state_source:'demo',log_source:'demo',overall:'ok',container_ok:true,available:true,watchdog_ok:true,level:'L0',last_cycle_age_s:tick%30,
        network_ok:true,monitored_containers:names,events:log.slice(-4).reverse().map(line=>({level:'good',line})),probe_errors_available:true,
        probe_errors:[{check:'network-monitor',status:'recovered',observed_at:stamp(start-4360),reason:'DNS timeout',output:'DNS · OK'}],log:log.join('\n')};
      case '/api/security':return {...sec,ts:now};
      case '/api/security/protection':return {available:true,at:now,checks:{api:true,appsec:true,web:true,filter:true,history:true,logs:true,chains:true,sets:true,routes:true,policy:true,clients:true,enforcement:true,delivery:true,hub:true},hub:{success:now-21600,next:now+64800},
        sync:{web:now-7,filter:now-3},days:[120,40,234,98,156,88,sum(sources)],
        categories:{HTTP:308,Crawl:126,AppSec:180,'Brute force':122,Altro:sum(sources)},
        review:{Nextcloud:1},web:2,firewall:48,blocks:Array.from({length:20},(_,i)=>({
          kind:i===1||i===6?'web':'firewall',reason:['Crawl','HTTP','AppSec','Brute force'][i%4],expires:now+210+i*1800
        }))};
      case '/api/security/sources':{
        const search=(q.get('q')||'').toLowerCase();
        const all=sources.filter(r=>(!q.get('country')||r.country===q.get('country'))&&(!q.get('scenario')||r.scenario===q.get('scenario'))&&
          (!q.get('asn_group')||q.get('asn_group')===r.asn+' · '+r.organization)&&
          [r.ip,r.country,r.organization,r.asn,r.scenario].join(' ').toLowerCase().includes(search));
        if(q.get('order')==='recent')all.sort((a,b)=>b.last-a.last);
        const offset=Number(q.get('offset'))||0;
        return {rows:all.slice(offset,offset+Number(q.get('limit')||10)),total:all.length,total_alerts:sum(all),countries:sources.map(r=>r.country)};
      }
      case '/api/reliability':{
        const days=Number(q.get('days')||1);
        const width=days*3600,begin=now-24*width;
        const outages=gaps.filter(([a])=>a>=begin).map(([t,end])=>({kind:'outage',t,end,change:end+24,
          sources:end-t>=10?['ipv4','mobile']:['ipv4']}));
        if(outages.length){
          const o=outages[0];
          o.sequence=[[o.t,'mobile'],[o.t,'ipv4'],[o.end,'restored'],[o.change,'ip'],[o.change+6,'pending'],[o.change+49,'sync'],[o.change+71,'routes']];
        }
        const down=outages.reduce((sum,e)=>sum+e.end-e.t,0);
        const bins=Array.from({length:24},(_,i)=>{
          const left=begin+i*width;
          const lost=outages.reduce((sum,e)=>sum+Math.max(0,Math.min(e.end,left+width)-Math.max(e.t,left)),0);
          return {n:width,up:width-lost};
        });
        const events=[...outages,{kind:'repair',service:'termix',result:'verified',t:start-2650}];
        const timeline=[...events,{kind:'ethernet',t:start-3800,end:start-3796},
          {kind:'change',t:start-1200}].sort((a,b)=>b.t-a.t);
        return {days,now,last:now-10,coverage:100,availability:100*(1-down/(86400*days)),count:outages.length,
          mttr:down/outages.length,down_seconds:down,completed:outages.length,bins,observed:now,
          power:{current:5000,temp:52,cores:[2400,2400,2400,2400],reset:0,flags:0},summary:{vmin:5.03,peak:64.2},
          duo:{age:8,router:'armed',modem:'armed'},checks:{hbbs:'ok',hbbr:'ok',termix:'ok',dns:'ok',scan:'ok',acl:'ok'},
          resources:{available:3910,swap_total:1024,swap_used:352,zram:112,swap_io:0,psi:0,oom:0,
              scan_min:1942,scan_oom:0,scan_io:28,export:now-18500,restore_at:now-15000,restore_ok:true},
          assurance:{success:now-104400,sent:now-1260},
          receivers:[{profile:'multi',channel:630000,t:now-80,fast:true,n:10,complete:10,rx:[-84,-86,-97,-85],
            spread:13,weak:[2],layers:2,prior_layers:3,delta:[1,-1,-8,0]}],
          signal_quality:[{profile:'multi',n:1920*days,rsrq:-9.2,sinr:19.8},{profile:'b7',n:824*days,rsrq:-11,sinr:15.2}],
          latency:{idle:{n:1680*days,p50:22,p95:35},load:{n:77*days,p50:35,p95:59,slow:2*days},
            download:{n:42*days,p50:36,p95:64},upload:{n:30*days,p50:32,p95:50},both:{n:5*days,p50:39,p95:days===1?null:72},
            call:{n:23*days,p50:24,p95:39},call_load:{n:6*days,p50:37,p95:days===1?null:67}},
          events,timeline,event_total:timeline.length,
          radio:[{profile:'b7',rtt:32.5,sinr:15,rsrp:-87,n:29*days,layers:3,rate:94},{profile:'multi',rtt:24,sinr:20,rsrp:-86,n:48*days,layers:4,rate:325}]};
      }
      case '/api/speedtest/start':if(!speedStart){speedStart=Date.now();bypass=q.get('raw')==='true';}return speed();
      case '/api/speedtest':return speed();
      case '/api/speedtest/history':speed();return {results:tests};
      case '/api/sqm/off':case '/api/sqm/on':cake=p.endsWith('/on');return {ok:true,enabled:cake};
      case '/api/sqm':return {ok:true,enabled:cake,master:true,iface:'wwan0',mode:bypass&&speed().running?'bypass':cake?'active':'off',remaining:10,rates:[90,null],down_rebased:true,target:25,delay:19,
        traffic:[round(88+wave(tick)),1.2],ping:[48,43],base:[29,21],down_mode:'autorate',up_mode:'autorate',queues:[{drops:1},{drops:2}],
        trace:Array.from({length:60},(_,i)=>[now-59+i,(i<53?168:i<57?94:88)+wave(i),1.2,
          i<57?158:90,null,i<53?32:i<57?120:19,'dl',i<53?53:i<57?141:43])};
      case '/api/sqm/quality':return {ok:true,active:cake,enabled:cake,observed:now,preferred:'adaptive',trials:'pair',manual_count:6,profile:'multi',reason:'adaptive',
        hold:ssh==='none'?'slot':'interactive',remote:ssh!=='none',
        remote_reason:ssh==='none'?'clear':ssh==='lan_ssh'?'lan_ssh':'interactive',
        comparison:{days:{b7:4,multi:5,b3:3},profiles:{
          b7:{rate:90,upload:28,rtt:145,score:56.66},
          multi:{rate:134,upload:56,rtt:75,score:95.48},
          b3:{rate:146,upload:31,rtt:202,score:77.18}}},
        adaptive:{learn_day:3,learn_from:day(-2),learn_until:day(5),next_test:slot.getTime()/1000,
          next_local:slot.toLocaleDateString('en-GB',{day:'2-digit',month:'2-digit'})+' '+clock(slot.getTime()/1000),
          phase:'idle',why:'kept',last_stop:{t:start-4200,profile:'b3',code:'relay'},at:start-2480,previous:'b7',target:'multi',points:{b7:59.70,multi:100}},
        session:{state:'normal',snr:16,idle:24,peak:142,reference:164,baseline:22,windows:0},
        last_degraded:start-4400,
        cells:[
          {start:start-3500,end:now,lte_id:901,lte_pci:31,lte_band:'B3',earfcn:1500,lte_mhz:1835,nr_pci:98,nr_band:'n78',arfcn:630000,nr_mhz:3450},
          {start:start-86000,end:start-3501,lte_id:902,lte_pci:32,lte_band:'B7',earfcn:3000,lte_mhz:2645,nr_band:'n78',arfcn:640000,nr_mhz:3600}],
        renewals:[
          {start:start-3602,end:start-3600,before:{idle:118,peak:24,sinr:-3,n:9},after:{idle:27,peak:124,sinr:5,n:10}},
          {start:start-90002,end:start-90000,before:{idle:22,peak:104,sinr:8,n:10},after:{idle:25,peak:98,sinr:8,n:10}}],
        changed:start-3060,ddns:'sync',storage:true,learned:125,history:tests.map((v,i)=>({t:Date.parse(v.timestamp)/1000,p:i%2?'b7':'multi',
          down:v.download_mbps,up:v.upload_mbps,dl:v.download_latency_ms,ul:v.upload_latency_ms,idle:v.ping_ms,stats:Object.fromEntries(Object.entries({idle:v.ping_ms,dl:v.download_latency_ms,ul:v.upload_latency_ms,
            down:v.download_mbps,up:v.upload_mbps}).map(([k,x])=>[k,{n:60,p50:round(x*.8),p95:round(x*.95),p99:x,peak:round(x*1.03)}]))}))};
      case '/api/diagnostics/rx':{
        const k=Math.round(performance.now()/10);
        return {ok:true,at:Date.now()/1000,bytes:k*14200,dropped:0,errors:0,mask:15,irq:153,irq_cpu:2,selected:[0,1,2,3],index:6,
          cpu:Object.fromEntries([.38,.29,.26,.33].map((x,i)=>[i,[k,Math.floor(k*x),k]]))};
      }
      case '/api/line/diagnostics':return {ts:now,ims:{status:'registered',technology:'wwan'},voice:{status:'available',technology:'wwan'}};
      case '/api/line/state':return {id:currentCall?.token,state:currentCall?.state,muted:currentCall?.muted,
        audio_ready:true,audio:{alsa_tx_frames:tick*8000,alsa_rx_frames:tick*8000,tx_queue_ms:20,
          tx_counts:{delivered:tick*50,overflow:0,catchup:0,expired:0,empty:0}}};
      case '/telefono/api/contacts':return {contacts};
      case '/api/sms/status':return {collector_healthy:true,log_present:true};
      case '/api/sms/unread':return {total:[...conversations.values()].reduce((acc,r)=>acc+r.unread,0)};
      case '/api/sms/log':return {log:clock(start)+'  SMS · OK\n'+clock(now)+'  ModemManager · OK'};
      case '/api/sms/threads':return {threads:[...conversations.values()].map(({id,unread,messages})=>({id,unread,messages:messages.length,last:messages.at(-1)}))};
      case '/api/sms/search':{
        const term=q.get('q').toLowerCase();
        const matches=[...conversations.values()].flatMap(r=>r.messages.filter(m=>(r.id+m.text).toLowerCase().includes(term)).map(m=>({...m,thread:r.id})));
        return {matches,results:matches};
      }
      case '/api/sms/send':{
        const id=body.number;
        const row=conversations.get(id)||{id,unread:0,messages:[]};
        row.messages.push({text:body.text,direction:'OUT',timestamp:clock(now)});
        conversations.delete(id);
        const rest=[...conversations];
        conversations.clear();conversations.set(id,row);
        for(const [k,v] of rest)conversations.set(k,v);
        return {ok:true,number:id};
      }
    }
    if(group==='services'){
      const svc=services.find(s=>s.name===item);
      if(operation==='logs')return {logs:clock(start-70)+'  '+item+' · '+t('Started','Avviato')+'\n'+log.join('\n')};
      if(operation){
        const off=operation==='stop';
        Object.assign(svc,{state:off?'exited':'running',status:off?'Exited':'Up',health:off?'':'healthy'});
        log.push(clock(now)+'  '+item+' · '+operation);
        return {ok:true,success:true};
      }
      return {details:{name:item,image:svc.image,state:svc.state,health:svc.health,uptime:svc.status}};
    }
    if(group==='security'&&item==='sources'){
      const r=sources.find(v=>v.ip===operation);
      return {...r,event_count:r.count,scenarios:[{name:r.scenario,count:r.count}],timeline:Array.from({length:r.count},(_,i)=>({
          ts:Math.round(r.last-i*(r.last-r.first)/(r.count-1)),scenario:r.scenario,methods:['GET'],statuses:[403],
          simulated:true,events:1,hosts:['gateway.example.net'],rules:[r.scenario],cves:[],
          country:r.country,asn:r.asn,organization:r.organization,network:r.network
        })),event_coverage:r.count,simulated_alerts:r.count,active_decisions:[],decisions_available:true,
        related:sources.filter(v=>v.ip!==r.ip&&v.asn===r.asn).map(v=>({...v,matches:[r.asn]})),related_total:3,
        hours:hours.map((h,i)=>({...h,count:Math.floor(r.count/24)+(i<r.count%24?1:0)})),
        rules:[],cves:[],hosts:[{name:'gateway.example.net',count:r.count}]};
    }
    if(group==='radio'&&item==='live'){
      return {mode:'live',active:true,total:[1,20,16,30+tick],sample:{blocks:[1,3,7,10+tick%6],channel:636480,ts:now},now,checked:now,
        bands:[{state:'primary',band:'B3',width:20},{state:'active',band:'B7',width:20}],snr:round(20+wave(tick)),nr:'n78',arfcn:636480,
        rx:[-90,-94,-91,-93].map((r,i)=>round(r+wave(tick+i)))};
    }
    if(group==='sms'&&item==='threads'){
      if(method==='DELETE'){conversations.delete(operation);return {ok:true};}
      const row=conversations.get(operation);
      if(p.endsWith('/read')&&row)row.unread=0;
      return row||{id:operation,messages:[]};
    }
    if(group==='actions'){
      reconnect=Date.now()+3500;
      log.push(clock(now)+'  '+item+' · OK');
      setTimeout(()=>gaps.unshift([now,now+3]),3500);
      return {ok:true};
    }
    throw Error('Unsupported demo route '+group);
  }
  return {api,status};
}
