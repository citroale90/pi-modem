package org.pimodem.client;

import android.app.*;
import android.content.*;
import android.os.*;
import android.net.Uri;
import java.util.*;
import java.util.concurrent.*;
import org.json.*;

final class Alerts {
    private static final String SMS="sms-v1";
    private final Listener service;
    private final NotificationManager nm;
    private final SharedPreferences seen;
    private final ScheduledExecutorService polling=Executors.newSingleThreadScheduledExecutor();
    private final ExecutorService replies=Executors.newSingleThreadExecutor();
    private volatile boolean closed;
    private static volatile int errors;
    private static volatile long lastOk,meanMs=-1;
    static boolean failed(){return errors>=3;}
    static String quality(){
        if(failed())return "SMS non aggiornati";
        if(lastOk==0)return "Misurazione…";
        if(System.currentTimeMillis()-lastOk>60000)return "Misura non recente";
        return (meanMs<250?"Rapido":meanMs<800?"Discreto":"Lento")+" · "+meanMs+" ms";
    }
    static String diagnostic(){
        String time=lastOk==0?"in attesa":new java.text.SimpleDateFormat("HH:mm:ss",Locale.ITALY).format(new java.util.Date(lastOk));
        return "Collegamento al Pi · "+Listener.networkStatus()+"\nUltimo controllo SMS riuscito · "+time+
               (errors>0?"\nTentativi falliti di seguito · "+errors:"")+"\n\nIl tempo indica la risposta recente del Pi alle richieste SMS.";
    }
    Alerts(Listener s){
        errors=0;lastOk=0;meanMs=-1;
        service=s;nm=s.getSystemService(NotificationManager.class);
        seen=s.getSharedPreferences("sms-alerts"+s.server.scope,Context.MODE_PRIVATE);
        NotificationChannel channel=new NotificationChannel(SMS,"SMS del Pi",NotificationManager.IMPORTANCE_DEFAULT);
        channel.setLockscreenVisibility(Notification.VISIBILITY_PRIVATE);
        nm.createNotificationChannel(channel);
        polling.scheduleWithFixedDelay(this::check,1,14,TimeUnit.SECONDS);
        polling.scheduleWithFixedDelay(()->Book.update(s,false),5,1800,TimeUnit.SECONDS);
    }
    void close(){
        closed=true;polling.shutdownNow();replies.shutdown();
        for(String id:seen.getAll().keySet())nm.cancel(id,72);
    }
    private void check(){
        if(closed||!Listener.running())return;
        try{
            long start=SystemClock.elapsedRealtime();
            JSONArray rows=Pi.fetch(service,"/api/sms/alerts",null).getJSONArray("threads");
            if(closed||!service.server.active())return;
            Set<String> old=new HashSet<>(seen.getAll().keySet());
            boolean first=!Listener.prefs(service).getBoolean("smsBaseline",false);
            for(int i=0;i<rows.length();i++){
                JSONObject row=rows.getJSONObject(i);
                String id=row.getString("id"),event=row.getString("event");
                old.remove(id);
                if(id.length()>80||!id.matches("[\\p{L}\\p{N}+]+")||event.equals(seen.getString(id,"")))continue;
                seen.edit().putString(id,event).apply();
                if(!first&&!closed)show(id,event,row.getInt("n"));
            }
            for(String id:old){nm.cancel(id,72);seen.edit().remove(id).apply();}
            Listener.prefs(service).edit().putBoolean("smsBaseline",true).apply();
            long ms=SystemClock.elapsedRealtime()-start;
            if(!closed){
                meanMs=meanMs<0||errors>0?ms:(meanMs*2+ms)/3;
                lastOk=System.currentTimeMillis();errors=0;
            }
        }catch(Exception ignored){if(!closed)errors++;}
    }
    private Notification.Builder note(String id,String title){
        Intent open=Pi.panel(service,"sms",id).setData(new Uri.Builder().scheme("pi-sms").authority("thread").appendPath(id).build());
        return new Notification.Builder(service,SMS).setSmallIcon(R.drawable.phone)
             .setContentTitle(title).setCategory(Notification.CATEGORY_MESSAGE)
             .setVisibility(Notification.VISIBILITY_PRIVATE)
             .setPublicVersion(new Notification.Builder(service,SMS).setSmallIcon(R.drawable.phone).setContentTitle("Pi Modem · SMS").build())
             .setAutoCancel(true).setContentIntent(PendingIntent.getActivity(service,0,open,PendingIntent.FLAG_IMMUTABLE|PendingIntent.FLAG_UPDATE_CURRENT));
    }
    private void show(String id,String event,int count){
        Notification.Builder n=note(id,"SMS · "+id).setContentText(count==1?"Nuovo messaggio":count+" messaggi da leggere");
        if(!Pi.number(id).isEmpty()){
            Intent reply=new Intent(service,Listener.class).setAction("reply").setData(Uri.parse("pi-reply://event/"+event))
                .putExtra("scope",service.server.scope).putExtra("sender",id).putExtra("issued",SystemClock.elapsedRealtime());
            PendingIntent pi=PendingIntent.getService(service,0,reply,PendingIntent.FLAG_MUTABLE|PendingIntent.FLAG_ONE_SHOT);
            RemoteInput input=new RemoteInput.Builder("body").setLabel("Risposta via SIM del Pi").build();
            n.addAction(new Notification.Action.Builder(null,"Rispondi",pi).setAuthenticationRequired(true).addRemoteInput(input).build());
        }
        nm.notify(id,72,n.build());
    }
    void reply(Intent i){
        Bundle data=RemoteInput.getResultsFromIntent(i);String id=i.getStringExtra("sender");
        long age=SystemClock.elapsedRealtime()-i.getLongExtra("issued",-3600001);
        String event=i.getData()==null?"":i.getData().getLastPathSegment();
        if(!service.server.active()||!service.server.scope.equals(i.getStringExtra("scope"))||id==null||Pi.number(id).isEmpty()||data==null||closed)return;
        String body=data.getCharSequence("body","").toString().trim();
        if(body.isEmpty()||body.length()>1600||age<0||age>3600000||!seen.getString(id,"-").equals(event)){
            nm.notify(id,72,note(id,"Apri la chat per rispondere").setContentText("Risposta non inviata").build());return;
        }
        nm.notify(id,72,note(id,"Invio in corso…").setOnlyAlertOnce(true).build());
        replies.execute(()->{
            String title;
            try{
                Pi.fetch(service,"/api/sms/send",new JSONObject().put("number",id).put("text",body));
                title="Risposta inviata";
            }catch(Exception ex){title="Invio non confermato · Controlla la chat";}
            if(!closed&&seen.getString(id,"-").equals(event))nm.notify(id,72,note(id,title).setOnlyAlertOnce(true).build());
        });
    }
}
