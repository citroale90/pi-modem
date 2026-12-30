package org.pimodem.client;

import android.app.Activity;
import android.graphics.Color;
import android.hardware.Sensor;
import android.hardware.SensorEvent;
import android.hardware.SensorEventListener;
import android.hardware.SensorManager;
import android.os.Handler;
import android.os.PowerManager;
import android.os.SystemClock;
import android.view.*;

/** Only for local earpiece calls. Native blanking first, then an in-window
 * touch shield if the display remains on despite a stable NEAR reading. */
final class EarScreen implements SensorEventListener {
    private final Activity host;
    private final Handler main;
    private final SensorManager sensors;
    private final PowerManager power;
    private PowerManager.WakeLock lock;
    private Sensor sensor;
    private long renewed;
    private boolean active,ear,visible,near,registered,bypass;
    private boolean sawNear,sawFar,sawSensor,held,shielded,everEar,changed;
    private String lastRoute;
    private View shield;
    private float oldBrightness;
    private final Runnable cover=this::cover;

    EarScreen(Activity a,Handler h){
        host=a;main=h;
        sensors=a.getSystemService(SensorManager.class);
        power=a.getSystemService(PowerManager.class);
    }
    void update(boolean local,boolean resumed,boolean handset,String route){
        if(!local){
            if(active){
                stop();
                CallReport.call(host,lastRoute+" · "+(everEar?"Capsula selezionata":"Senza capsula")+
                    "\nSensore "+(!sawSensor?"non disponibile":sawNear?"vicino rilevato":sawFar?"solo lontano":"senza eventi")+
                    " · "+(held?"blocco Android acquisito":"blocco non acquisito")+
                    (shielded?"\nProtezione tocchi utilizzata":"")+(changed?"\nConfigurazione schermo cambiata":""));
            }
            active=false;return;
        }
        if(!active){
            active=true;
            sawNear=sawFar=sawSensor=held=shielded=everEar=changed=false;
        }
        lastRoute=route;
        boolean returning=resumed&&!visible;
        visible=resumed;
        if(!handset){if(ear)stop();return;}
        if(!ear){
            ear=everEar=true;
            sensor=sensors==null?null:sensors.getDefaultSensor(Sensor.TYPE_PROXIMITY);
            if(sensor!=null){
                try{registered=sensors.registerListener(this,sensor,SensorManager.SENSOR_DELAY_NORMAL,main);}
                catch(RuntimeException ignored){registered=false;}
                sawSensor|=registered;
            }
            try{
                if(power.isWakeLockLevelSupported(PowerManager.PROXIMITY_SCREEN_OFF_WAKE_LOCK)){
                    lock=power.newWakeLock(PowerManager.PROXIMITY_SCREEN_OFF_WAKE_LOCK,"PiModem:ear");
                    lock.setReferenceCounted(false);
                }
            }catch(RuntimeException ignored){lock=null;}
        }
        if(lock!=null&&(!lock.isHeld()||SystemClock.elapsedRealtime()-renewed>20*60*1000L)){
            try{
                lock.acquire(30*60*1000L);
                renewed=SystemClock.elapsedRealtime();
                held|=lock.isHeld();
            }catch(RuntimeException ignored){release();}
        }
        if(!visible)uncover();
        else if(returning&&near)deferCover();
    }
    void displayChanged(){
        if(!active)return;
        changed=true;
        // The default sensor and the display can change across a fold.
        stop();
    }
    private void release(){
        try{if(lock!=null&&lock.isHeld())lock.release();}
        catch(RuntimeException ignored){}
        lock=null;
    }
    private void stop(){
        ear=near=bypass=false;
        if(registered)sensors.unregisterListener(this);
        sensor=null;registered=false;
        uncover();release();
    }
    @Override public void onAccuracyChanged(Sensor s,int value){}
    @Override public void onSensorChanged(SensorEvent event){
        if(!ear||event.sensor!=sensor||event.values.length==0)return;
        float value=event.values[0];
        boolean now=value>=0&&value<Math.min(5f,sensor.getMaximumRange());
        sawNear|=now;sawFar|=!now;
        if(now==near)return;
        near=now;
        if(now)deferCover();
        else{bypass=false;uncover();}
    }
    private void deferCover(){
        main.removeCallbacks(cover);
        if(visible&&!bypass)main.postDelayed(cover,350);
    }
    private void cover(){
        Display display=host.getDisplay();
        if(!active||!ear||!near||!visible||bypass||shield!=null||host.isFinishing()||host.isDestroyed()
            ||display==null||display.getState()!=Display.STATE_ON||!power.isInteractive())return;
        shield=new View(host);
        shield.setBackgroundColor(Color.BLACK);
        shield.setClickable(true);
        shield.setContentDescription("Protezione tocchi. Tieni premuto per mostrare i comandi.");
        shield.setOnLongClickListener(v->{bypass=true;uncover();return true;});
        host.addContentView(shield,new ViewGroup.LayoutParams(-1,-1));
        WindowManager.LayoutParams p=host.getWindow().getAttributes();
        oldBrightness=p.screenBrightness;
        p.screenBrightness=0.01f;
        host.getWindow().setAttributes(p);
        shielded=true;
    }
    private void uncover(){
        main.removeCallbacks(cover);
        if(shield==null)return;
        if(shield.getParent() instanceof ViewGroup)((ViewGroup)shield.getParent()).removeView(shield);
        shield=null;
        WindowManager.LayoutParams p=host.getWindow().getAttributes();
        p.screenBrightness=oldBrightness;
        host.getWindow().setAttributes(p);
    }
}
