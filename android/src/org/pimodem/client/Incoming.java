package org.pimodem.client;

import android.app.*;
import android.os.*;
import android.graphics.Color;
import android.view.Gravity;
import android.widget.*;
import android.content.*;
import android.graphics.drawable.GradientDrawable;

public final class Incoming extends Activity {
    Server server;
    private String key;
    private TextView title,number;
    private ImageView photo;
    private boolean revealed;
    private void identify(){
        if(!Listener.prefs(this).getBoolean("identity",false))return;
        new Thread(()->{
            try{
                org.json.JSONObject data=Pi.fetch(this,"/telefono/api/incoming",null);
                if(!key.equals(data.optString("token"))||!Listener.isRinging(key))return;
                String n=data.optString("number",""),name=data.optString("name","");
                android.net.Uri uri=n.isEmpty()?null:Book.photo(this,n);
                android.graphics.Bitmap image=null;
                if(uri!=null)try{
                    image=android.graphics.ImageDecoder.decodeBitmap(android.graphics.ImageDecoder.createSource(getContentResolver(),uri),
                        (decoder,info,source)->decoder.setTargetSampleSize(Math.max(1,Math.max(info.getSize().getWidth(),info.getSize().getHeight())/384)));
                }catch(Exception ignored){}
                android.graphics.Bitmap face=image;
                runOnUiThread(()->{
                    if(isDestroyed()||isFinishing()||!Listener.isRinging(key)||!Listener.prefs(this).getBoolean("identity",false))return;
                    revealed=true;
                    title.setText(!name.isEmpty()?name:n.isEmpty()?"Numero privato":n);
                    number.setText(name.isEmpty()?"":n);
                    if(face!=null){photo.setImageBitmap(face);photo.setVisibility(android.view.View.VISIBLE);}
                });
            }catch(Exception ignored){}
        },"PiCaller").start();
    }
    private final Handler timer=new Handler(Looper.getMainLooper());
    private void check(){
        if(!Listener.isRinging(key)){finish();return;}
        if(revealed&&!Listener.prefs(this).getBoolean("identity",false)){
            title.setText("Chiamata in arrivo");number.setText("");photo.setImageDrawable(null);photo.setVisibility(android.view.View.GONE);revealed=false;
        }
        timer.postDelayed(this::check,450);
    }
    private int dp(int d){return (int)(d*getResources().getDisplayMetrics().density);}
    private Button choice(String label,int color,String op){
        Button b=new Button(this);b.setText(label);b.setAllCaps(false);b.setTextSize(18);b.setMinimumHeight(dp(60));b.setPadding(dp(10),dp(10),dp(10),dp(10));
        GradientDrawable bg=new GradientDrawable();bg.setColor(color);bg.setCornerRadius(dp(36));b.setBackground(bg);
        b.setTextColor(Color.rgb(12,25,38));b.setOnClickListener(v->{
            if(Listener.isRinging(key))startActivity(Pi.panel(this,op,key));
            finish();
        });
        return b;
    }
    @Override public void onCreate(Bundle b){
        super.onCreate(b);server=Server.get(this);
        if(!server.active()||!server.scope.equals(getIntent().getStringExtra("scope"))){finish();return;}
        key=getIntent().getStringExtra("key");
        if(!Listener.isRinging(key)){finish();return;}
        getWindow().addFlags(android.view.WindowManager.LayoutParams.FLAG_SECURE);
        setShowWhenLocked(true);setTurnScreenOn(true);
        LinearLayout l=new LinearLayout(this);l.setOrientation(LinearLayout.VERTICAL);l.setGravity(Gravity.CENTER);
        l.setBackgroundColor(Color.rgb(11,23,39));
        TextView t=new TextView(this);t.setText("Pi Modem");t.setGravity(Gravity.CENTER);t.setTextSize(18);t.setTextColor(0xff77e1bf);l.addView(t);
        boolean compact=getResources().getConfiguration().screenHeightDp<540;
        l.setPadding(dp(24),dp(20),dp(24),dp(20));
        photo=new ImageView(this);photo.setScaleType(ImageView.ScaleType.CENTER_CROP);
        GradientDrawable mask=new GradientDrawable();mask.setShape(GradientDrawable.OVAL);mask.setColor(0xff183c45);
        photo.setBackground(mask);photo.setClipToOutline(true);photo.setVisibility(android.view.View.GONE);
        int size=dp(compact?52:108);l.addView(photo,size,size);
        title=new TextView(this);title.setTextColor(Color.WHITE);title.setMaxLines(2);title.setEllipsize(android.text.TextUtils.TruncateAt.END);title.setGravity(Gravity.CENTER);title.setTextSize(compact?22:28);title.setPadding(0,dp(8),0,dp(4));title.setText("Chiamata in arrivo");l.addView(title,-1,-2);
        number=new TextView(this);number.setGravity(Gravity.CENTER_HORIZONTAL);number.setTextSize(17);number.setTextColor(0xffc7dae8);
        number.setPadding(0,0,0,dp(compact?8:20));l.addView(number,-1,-2);
        l.addView(choice("Rispondi",0xff77e1bf,"answer"),-1,-2);l.addView(new Space(this),-1,dp(compact?10:20));
        l.addView(choice("Rifiuta",0xffff9296,"hangup"),-1,-2);
        ScrollView scroll=new ScrollView(this);scroll.setFillViewport(true);scroll.addView(l);
        scroll.setBackgroundColor(0xff0b1727);
        scroll.setOnApplyWindowInsetsListener((v,insets)->{
            android.graphics.Insets a=insets.getInsets(android.view.WindowInsets.Type.systemBars()|android.view.WindowInsets.Type.displayCutout());
            v.setPadding(a.left,a.top,a.right,a.bottom);
            return android.view.WindowInsets.CONSUMED;
        });
        setContentView(scroll);check();identify();
    }
    @Override public void onDestroy(){timer.removeCallbacksAndMessages(null);super.onDestroy();}
}
