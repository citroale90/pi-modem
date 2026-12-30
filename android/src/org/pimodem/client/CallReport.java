package org.pimodem.client;

import android.app.*;
import android.content.Context;
import android.content.SharedPreferences;
import android.media.AudioManager;
import android.text.format.DateFormat;

/** One local summary per event type. Never persist phone numbers, IDs, address or audio. */
final class CallReport {
    private static SharedPreferences prefs(Context c){
        return c.getSharedPreferences("call-report",Context.MODE_PRIVATE);
    }
    private static void save(Context c,String key,String text){
        String time=DateFormat.format("dd/MM HH:mm:ss",System.currentTimeMillis()).toString();
        prefs(c).edit().putString(key,time+"\n"+text).apply();
    }
    static void ring(Context c,boolean test,String id,boolean ok,boolean fullscreen){
        try{
            AudioManager audio=c.getSystemService(AudioManager.class);
            NotificationManager m=c.getSystemService(NotificationManager.class);
            NotificationChannel ch=m.getNotificationChannel(id);
            int mode=audio.getRingerMode();
            String sound=mode==AudioManager.RINGER_MODE_NORMAL?"Normale":
                mode==AudioManager.RINGER_MODE_VIBRATE?"Vibrazione":"Silenzioso";
            String channel=!m.areNotificationsEnabled()?"Avvisi bloccati":
                ch==null||ch.getImportance()==NotificationManager.IMPORTANCE_NONE?"Canale bloccato":
                Listener.SILENT.equals(id)?"Silenzioso sul Pi":
                ch.getImportance()<NotificationManager.IMPORTANCE_DEFAULT||ch.getSound()==null?"Canale silenzioso":"Canale sonoro";
            save(c,test?"test":"incoming",(ok?"Notifica inviata":"Notifica rifiutata")+" · "+channel+"\n"+
                sound+" · volume "+audio.getStreamVolume(AudioManager.STREAM_RING)+"/"+
                audio.getStreamMaxVolume(AudioManager.STREAM_RING)+" · "+
                (m.getCurrentInterruptionFilter()==NotificationManager.INTERRUPTION_FILTER_ALL?"Nessun filtro":"Verifica Non disturbare")+
                (test?"":fullscreen?"\nSchermo intero richiesto":"\nAvviso standard"));
        }catch(RuntimeException ignored){/* Diagnostics must never delay or cancel ringing. */}
    }
    static void call(Context c,String text){save(c,"audio",text);}
    static String read(Context c){
        SharedPreferences p=prefs(c);
        return "Ultima chiamata in arrivo\n"+p.getString("incoming","—")+
            "\n\nUltima conversazione locale\n"+p.getString("audio","—")+
            "\n\nUltima prova suoneria\n"+p.getString("test","—")+
            "\n\nSolo su questo telefono. L’invio della notifica non conferma la riproduzione del suono.";
    }
}
