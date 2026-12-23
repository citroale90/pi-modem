package org.pimodem.client;
import android.content.*;
import android.app.NotificationManager;
public final class Boot extends BroadcastReceiver {
    @Override public void onReceive(Context c,Intent i){
        if(!Intent.ACTION_BOOT_COMPLETED.equals(i.getAction())&&!Intent.ACTION_MY_PACKAGE_REPLACED.equals(i.getAction()))return;
        if(!Server.get(c).active()||!Listener.prefs(c).getBoolean("enabled",false)||!c.getSystemService(NotificationManager.class).areNotificationsEnabled())return;
        try{c.startForegroundService(new Intent(c,Listener.class).setAction("start"));}
        catch(IllegalStateException|SecurityException ignored){}
    }
}
