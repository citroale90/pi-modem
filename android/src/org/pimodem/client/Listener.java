package org.pimodem.client;

import android.app.*;
import android.content.*;
import android.content.pm.ServiceInfo;
import android.graphics.Color;
import android.media.AudioAttributes;
import android.media.RingtoneManager;
import android.os.*;
import org.json.JSONObject;
import java.io.*;
import java.net.*;
import javax.net.ssl.HttpsURLConnection;
import java.util.concurrent.*;

public final class Listener extends Service {
    Server server;
    static boolean callBusy(){
        return !ringing.isEmpty()||running&&!"".equals(phaseNow)&&!"idle".equals(phaseNow);
    }
    static final String CALL="calls-v1", SILENT="quiet-v1", MONITOR="listen-v1", MISSED="missed-v1";
    static final int SERVICE_ID=51, RING_ID=52, MISSED_ID=53, TEST_ID=RING_ID;
    private static volatile String phaseNow="";
    private static volatile long lastContact, lastIdle;
    private static volatile boolean quietNow, testing;
    private final Handler timer=new Handler(Looper.getMainLooper());
    private final Runnable expireTest=this::cancelTest;
    private final Runnable expireRing=this::clearRing;
    static boolean idleSince(long when){
        return running && lastIdle>when && "idle".equals(phaseNow);
    }
    static boolean disconnected(){
        return !running||SystemClock.elapsedRealtime()-lastContact>27000;
    }
    static boolean testing(){return testing;}
    static boolean quietNow(){return quietNow;}
    private synchronized void cancelTest(){
        timer.removeCallbacks(expireTest);
        if(testing){testing=false;manager.cancel(TEST_ID);}
    }
    private synchronized void testRing(){
        if(testing){cancelTest();return;}
        if(!"idle".equals(phaseNow)||SystemClock.elapsedRealtime()-lastContact>22000||quietNow){
            android.widget.Toast.makeText(this,quietNow?"Fascia silenziosa o squillo disattivato sul Pi":"Attendi che il modem sia collegato e libero",android.widget.Toast.LENGTH_LONG).show();
            return;
        }
        PendingIntent stop=PendingIntent.getService(this,5,new Intent(this,Listener.class).setAction("endTest"),PendingIntent.FLAG_IMMUTABLE);
        Notification n=note(CALL,"Prova suoneria · 8 secondi")
            .setContentText("Prova locale, nessuna chiamata in corso")
            .setCategory(Notification.CATEGORY_CALL).setTimeoutAfter(8000)
            .addAction(new Notification.Action.Builder(null,"Ferma",stop).build()).build();
        n.flags|=Notification.FLAG_INSISTENT;
        testing=true;timer.postDelayed(expireTest,8000);
        manager.notify(TEST_ID,n);
    }
    private static volatile String status="Avvisi disattivati";
    private static volatile String handled="";
    private static volatile boolean running;
    static String status(){return status;}
    static boolean running(){return running;}
    private final ExecutorService worker=Executors.newSingleThreadExecutor();
    private volatile HttpsURLConnection http;
    private volatile boolean stopping;
    private NotificationManager manager;
    private static volatile String ringing="";
    static boolean isRinging(String key){return key!=null&&!key.isEmpty()&&key.equals(ringing);}
    private Alerts alerts;
    private final Object retry=new Object();
    private final android.net.ConnectivityManager.NetworkCallback networks=new android.net.ConnectivityManager.NetworkCallback(){
        @Override public void onAvailable(android.net.Network n){
            if(stopping||!server.active())return;
            HttpsURLConnection conn=http;
            if(conn!=null&&lastContact!=0)conn.disconnect();
            synchronized(retry){retry.notifyAll();}
        }
    };
    private String lastStatus="";
    private volatile int foregroundType;
    private boolean silent;
    private int missed=-1;

    static SharedPreferences prefs(Context c){return c.getSharedPreferences("alerts"+Server.of(c).scope,MODE_PRIVATE);}
    static void channels(Context c){
        NotificationManager m=c.getSystemService(NotificationManager.class);
        NotificationChannel live=new NotificationChannel(MONITOR,"Collegamento al Pi",NotificationManager.IMPORTANCE_LOW);
        live.setShowBadge(false);live.setSound(null,null);
        NotificationChannel call=new NotificationChannel(CALL,"Chiamate in arrivo",NotificationManager.IMPORTANCE_HIGH);
        call.setDescription("Suoneria e vibrazione del modem");
        call.setSound(RingtoneManager.getDefaultUri(RingtoneManager.TYPE_RINGTONE),
           new AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_NOTIFICATION_RINGTONE)
              .setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION).build());
        call.enableVibration(true);
        call.setLockscreenVisibility(Notification.VISIBILITY_PRIVATE);
        NotificationChannel quiet=new NotificationChannel(SILENT,"Chiamate silenziose",NotificationManager.IMPORTANCE_LOW);
        quiet.setSound(null,null);quiet.enableVibration(false);
        NotificationChannel lost=new NotificationChannel(MISSED,"Chiamate perse",NotificationManager.IMPORTANCE_LOW);
        m.createNotificationChannels(java.util.Arrays.asList(live,call,quiet,lost));
    }
    static void acknowledge(Context c,String key){
        handled=key;
        if(running)try{c.startService(new Intent(c,Listener.class).setAction("ack"));}
        catch(IllegalStateException|SecurityException ignored){/* handled on next poll */}
    }
    private PendingIntent action(String op,String key){
        Intent i=Pi.panel(this,op,key);
        i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK|Intent.FLAG_ACTIVITY_SINGLE_TOP);
        return PendingIntent.getActivity(this,(op+key).hashCode(),i,PendingIntent.FLAG_IMMUTABLE|PendingIntent.FLAG_UPDATE_CURRENT);
    }
    private Notification.Builder note(String channel,String title){
        return new Notification.Builder(this,channel).setSmallIcon(R.drawable.phone)
             .setContentTitle(title).setColor(Color.rgb(38,128,112)).setVisibility(Notification.VISIBILITY_PRIVATE)
             .setContentIntent(action("open",""));
    }
    private Notification monitor(){
        PendingIntent stop=PendingIntent.getService(this,4,new Intent(this,Listener.class).setAction("stop"),PendingIntent.FLAG_IMMUTABLE);
        return note(MONITOR,"Pi Modem").setContentText(status).setOnlyAlertOnce(true).setOngoing(true)
            .addAction(new Notification.Action.Builder(null,"Disattiva",stop).build()).build();
    }
    private void update(String s){
        status=s;
        if(!lastStatus.equals(s)&&!stopping){
            lastStatus=s;
            if(ringing.isEmpty())manager.notify(SERVICE_ID,monitor());
        }
    }
    private synchronized void clearRing(){
        timer.removeCallbacks(expireRing);
        if(ringing.isEmpty())return;
        ringing="";
        if(!stopping)startForeground(SERVICE_ID,monitor(),foregroundType);
        manager.cancel(RING_ID);
    }
    private final IncomingFilter filter=new IncomingFilter();
    private synchronized void process(JSONObject data){
        if(stopping||!server.active())return;
        String phase=data.optString("state","idle");
        String key=data.optString("id","");
        boolean quiet=data.optBoolean("quiet",false);
        boolean alert=filter.shouldAlert(phase,key,data.optString("caller_tag",""),
                prefs(this).getString("personal",""),SystemClock.elapsedRealtime())&&!key.equals(handled);
        lastContact=SystemClock.elapsedRealtime();phaseNow=phase;quietNow=quiet;
        if("idle".equals(phase))lastIdle=lastContact;
        if(testing&&alert&&!quiet){
            // Replace the test in place so Android keeps its looping ringtone.
            timer.removeCallbacks(expireTest);
            testing=false;
        }else if(quiet||!"idle".equals(phase))cancelTest();
        update("Avvisi attivi · "+("active".equals(phase)?"In conversazione":quiet?"Squillo disattivato sul Pi":Alerts.failed()?"SMS non aggiornati":"Modem collegato"));
        if(alert){
            if(!key.equals(ringing)||quiet!=silent){
                clearRing();
                Person caller=new Person.Builder().setName("Chiamata sul Pi").setImportant(true).build();
                Notification.Builder incoming=note(quiet?SILENT:CALL,"Chiamata in arrivo")
                 .setCategory(Notification.CATEGORY_CALL).setOngoing(true)
                 .setTimeoutAfter(65000).setContentIntent(action("open",key))
                 .setStyle(Notification.CallStyle.forIncomingCall(caller,action("hangup",key),action("answer",key)))
                 ;
                if(!quiet&&(Build.VERSION.SDK_INT<34||manager.canUseFullScreenIntent())){
                    Intent page=new Intent(this,Incoming.class).putExtra("scope",server.scope).putExtra("key",key).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                    incoming.setFullScreenIntent(PendingIntent.getActivity(this,key.hashCode(),page,PendingIntent.FLAG_IMMUTABLE|PendingIntent.FLAG_UPDATE_CURRENT),true);
                }
                Notification n=incoming.build();
                ringing=key;silent=quiet;
                if(!quiet)n.flags|=Notification.FLAG_INSISTENT;
                try{
                    startForeground(RING_ID,n,foregroundType);
                }catch(IllegalArgumentException ex){
                    Notification basic=note(quiet?SILENT:CALL,"Chiamata in arrivo").setTimeoutAfter(65000)
                        .setCategory(Notification.CATEGORY_CALL).setOngoing(true)
                        .setContentIntent(action("open",key))
                        .addAction(new Notification.Action.Builder(null,"Rifiuta",action("hangup",key)).build())
                        .addAction(new Notification.Action.Builder(null,"Rispondi",action("answer",key)).build()).build();
                    if(!quiet)basic.flags|=Notification.FLAG_INSISTENT;
                    startForeground(RING_ID,basic,foregroundType);
                }
            }
            // Independent watchdog also covers a stalled HTTPS read.
            timer.removeCallbacks(expireRing);
            timer.postDelayed(expireRing,5000);
        }else clearRing();
        int count=data.optInt("missed",0);
        org.json.JSONArray events=data.optJSONArray("missed_events");
        String previous=prefs(this).getString("lastMissedId","");
        String newest="",callback="";
        String personal=prefs(this).getString("personal","");
        if(events!=null){
            for(int i=0;i<events.length();i++){
                JSONObject row=events.optJSONObject(i);
                if(row==null)continue;
                String id=row.optString("id","");
                if(!id.matches("[a-f0-9]{32}"))continue;
                if(newest.isEmpty())newest=id;
                if(id.equals(previous))break;
                if(previous.isEmpty()&&i>=count-Math.max(0,missed))break;
                if(IncomingFilter.notifyMissed(id,row.optString("tag",""),personal)){
                    callback=id;break;
                }
            }
        }
        if(!previous.equals(newest))prefs(this).edit().putString("lastMissedId",newest).apply();
        if(missed>=0 && count>0 && (!callback.isEmpty()||(events==null&&count>missed&&personal.isEmpty()))){
            manager.notify(MISSED_ID,note(MISSED,"Chiamata persa").setAutoCancel(true)
                .setContentText("Apri le chiamate perse")
                .addAction(new Notification.Action.Builder(null,"Prepara richiamata",action("callback",callback)).build()).build());
        }else if(count==0)manager.cancel(MISSED_ID);
        if(count!=missed){
            missed=count;prefs(this).edit().putInt("missed",count).apply();
        }
    }
    private JSONObject read(boolean wait)throws Exception{
        URL url=new URL(server.base+"/api/line/state"+(wait?"?wait=true":""));
        HttpsURLConnection c=(HttpsURLConnection)url.openConnection();
        http=c;
        c.setConnectTimeout(5000);c.setReadTimeout(wait?24000:5500);
        c.setUseCaches(false);c.setInstanceFollowRedirects(false);
        c.setRequestProperty("X-Modem-UI","1");
        c.setRequestProperty("X-Pi-Caller","1");
        try{
            if(c.getResponseCode()!=200)throw new IOException();
            try(BufferedReader r=new BufferedReader(new InputStreamReader(c.getInputStream(),"UTF-8"))){
                String line=r.readLine();
                if(line==null||line.length()>8192)throw new IOException();
                return new JSONObject(line);
            }
        }finally{http=null;c.disconnect();}
    }
    static String networkStatus(){
        if(!running)return "Avvisi disattivati";
        if(lastContact==0)return "Connessione al Pi…";
        if(disconnected()||SystemClock.elapsedRealtime()-lastContact>27000)return "Pi non raggiungibile";
        return Alerts.quality();
    }
    private void listen(){
        boolean wait=false;
        int delay=1;
        while(!stopping&&server.active()&&!Thread.currentThread().isInterrupted()){
            try{
                JSONObject data=read(wait);
                if(stopping||!server.active())return;
                process(data);
                delay=1;wait="idle".equals(data.optString("state"));
                Thread.sleep(wait?180:950);
            }catch(InterruptedException ex){return;}
            catch(Exception e){
                if(stopping||!server.active())return;
                wait=false;phaseNow="";cancelTest();
                update("Modem non raggiungibile · Riprovo");
                try{synchronized(retry){retry.wait(1000L*delay);}}catch(InterruptedException ex){return;}
                delay=Math.min(20,delay*2);
            }
        }
    }
    @Override public void onCreate(){
        super.onCreate();server=Server.get(this);missed=prefs(this).getInt("missed",-1);channels(this);manager=getSystemService(NotificationManager.class);
    }
    @Override public synchronized int onStartCommand(Intent intent,int flags,int id){
        if(!server.active()){stopSelf();return START_NOT_STICKY;}
        String op=intent==null?"start":intent.getAction();
        if("reply".equals(op)){
            if(running&&alerts!=null){alerts.reply(intent);return START_STICKY;}
            stopSelf(id);return START_NOT_STICKY;
        }
        if("endTest".equals(op)||"test".equals(op)){
            if(!running){stopSelf(id);return START_NOT_STICKY;}
            if("test".equals(op))testRing();else cancelTest();
            return START_STICKY;
        }
        if("ack".equals(op)&&running){
            if(handled.equals(ringing))clearRing();
            return START_STICKY;
        }
        if("stop".equals(op))prefs(this).edit().putBoolean("enabled",false).remove("missed").apply();
        if(!prefs(this).getBoolean("enabled",false)||!manager.areNotificationsEnabled()){
            stopSelf();return START_NOT_STICKY;
        }
        int type=Build.VERSION.SDK_INT>=34?ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE:0;
        if("mic".equals(op))type|=ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE;
        if(!running)status="Collegamento al modem…";
        if(!ringing.isEmpty()&&"start".equals(op))return START_STICKY;
        foregroundType=type;
        try{startForeground(SERVICE_ID,monitor(),type);}
        catch(SecurityException ex){foregroundType=Build.VERSION.SDK_INT>=34?ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE:0;startForeground(SERVICE_ID,monitor(),foregroundType);}
        if(!running){
            running=true;
            getSystemService(android.net.ConnectivityManager.class).registerDefaultNetworkCallback(networks);
            alerts=new Alerts(this);worker.execute(this::listen);
        }
        return START_STICKY;
    }
    @Override public synchronized void onDestroy(){
        stopping=true;running=false;worker.shutdownNow();
        if(alerts!=null)alerts.close();
        ringing="";
        try{getSystemService(android.net.ConnectivityManager.class).unregisterNetworkCallback(networks);}catch(IllegalArgumentException ignored){}
        cancelTest();timer.removeCallbacksAndMessages(null);phaseNow="";lastIdle=0;quietNow=false;
        HttpsURLConnection c=http;
        if(c!=null)new Thread(c::disconnect).start();
        manager.cancel(RING_ID);stopForeground(STOP_FOREGROUND_REMOVE);
        status="Avvisi disattivati";super.onDestroy();
    }
    @Override public IBinder onBind(Intent i){return null;}
}
