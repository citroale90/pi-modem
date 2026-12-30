package org.pimodem.client;

import android.Manifest;
import android.app.*;
import android.content.*;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.media.*;
import android.net.Uri;
import android.os.*;
import android.provider.Settings;
import android.view.*;
import android.webkit.*;
import android.widget.*;
import java.util.Arrays;
import org.json.JSONObject;

public final class Panel extends Activity {
    Server server;
    private String home;
    private final Handler main=new Handler(Looper.getMainLooper());
    private AudioManager audio;
    private EarScreen earScreen;
    private final AudioManager.OnCommunicationDeviceChangedListener routeChanged=d->{
        if(this.local&&!isDestroyed())refreshProximity();
    };
    private WebView web;
    private LinearLayout root;
    private TextView info;
    private Button route,alerts,retry;
    private boolean ready,local,wasMic,resumed,audioSet,failed;
    private AudioDeviceInfo preferred;
    private static final int LIVE_ID=61;
    private String lastControl="";
    private boolean manual;
    private final Runnable rescan=()->{if(local)chooseRoute();};
    private final AudioDeviceCallback devicesChanged=new AudioDeviceCallback(){
        private void refresh(){
            main.removeCallbacks(rescan);
            if(local)main.postDelayed(rescan,400);
        }
        @Override public void onAudioDevicesAdded(AudioDeviceInfo[] added){refresh();}
        @Override public void onAudioDevicesRemoved(AudioDeviceInfo[] removed){refresh();}
    };
    private final android.net.ConnectivityManager.NetworkCallback networks=new android.net.ConnectivityManager.NetworkCallback(){
        @Override public void onAvailable(android.net.Network n){
            main.post(()->{if(isDestroyed())return;
                if(failed&&!local)load();
                else if(ready)web.evaluateJavascript("window.piPhone?.reconnect()",null);
            });
        }
    };
    private PendingIntent callAction(String op,String id){
        Intent i=Pi.panel(this,op,id).setIdentifier(op+"-"+id);
        return PendingIntent.getActivity(this,0,i,PendingIntent.FLAG_IMMUTABLE|PendingIntent.FLAG_UPDATE_CURRENT);
    }
    private void updateCall(String state){
        if(state.equals(lastControl))return;
        NotificationManager manager=getSystemService(NotificationManager.class);
        if(!state.matches("[0-9a-f]{32}-[0-9]+-[01]")){
            manager.cancel(LIVE_ID);lastControl="";return;
        }
        if(!manager.areNotificationsEnabled())return;
        boolean muted=state.endsWith("-1");
        String id=state.substring(0,state.length()-2);
        Notification n=new Notification.Builder(this,Listener.MONITOR)
            .setSmallIcon(R.drawable.phone).setContentTitle("Pi Modem · In conversazione")
            .setContentText(muted?"Microfono silenziato":"Tocca per tornare alla chiamata")
            .setContentIntent(callAction("open","")).setOnlyAlertOnce(true).setOngoing(true)
            .setVisibility(Notification.VISIBILITY_PRIVATE).setCategory(Notification.CATEGORY_CALL)
            .setTimeoutAfter(90000)
            .addAction(new Notification.Action.Builder(null,muted?"Riattiva":"Silenzia",callAction(muted?"mic-on":"mic-off",id)).build())
            .addAction(new Notification.Action.Builder(null,"Termina",callAction("endLocal",id)).build()).build();
        try{manager.notify(LIVE_ID,n);lastControl=state;main.removeCallbacks(renewNote);main.postDelayed(renewNote,60000);}
        catch(SecurityException ignored){}
    }
    private final Runnable renewNote=()->{if(local) {String previous=lastControl;lastControl="";updateCall(previous);}};
    private static boolean headset(AudioDeviceInfo d){
        switch(d.getType()){
            case AudioDeviceInfo.TYPE_WIRED_HEADSET:
            case AudioDeviceInfo.TYPE_WIRED_HEADPHONES:
            case AudioDeviceInfo.TYPE_USB_HEADSET:
            case AudioDeviceInfo.TYPE_BLE_HEADSET:
            case AudioDeviceInfo.TYPE_BLUETOOTH_SCO:return true;
            default:return false;
        }
    }
    private void chooseRoute(){
        try{
            AudioDeviceInfo ear=null,external=null;
            for(AudioDeviceInfo d:audio.getAvailableCommunicationDevices()){
                if(manual&&preferred!=null&&preferred.getId()==d.getId()){refreshProximity();return;}
                if(d.getType()==AudioDeviceInfo.TYPE_BUILTIN_EARPIECE)ear=d;
                if(headset(d))external=d;
            }
            manual=false;
            AudioDeviceInfo next=external!=null?external:ear;
            if(next!=null&&(preferred==null||preferred.getId()!=next.getId())){
                if(audio.setCommunicationDevice(next)){preferred=next;audioSet=true;}
            }else if(next==null&&audioSet){audio.clearCommunicationDevice();preferred=null;audioSet=false;}
            refreshProximity();
        }catch(IllegalArgumentException|SecurityException ignored){}
    }
    private void applyTheme(boolean light){
        if(isDestroyed())return;
        int bg=light?0xfff3f6fa:0xff0e1929,fg=light?0xff195bc9:0xff93c4ff;
        web.setBackgroundColor(bg);root.setBackgroundColor(bg);
        info.setTextColor(light?0xff4e6279:0xffb7c9dd);
        alerts.setTextColor(fg);route.setTextColor(fg);retry.setTextColor(light?0xff195bc9:0xff93c4ff);
        WindowInsetsController controller=getWindow().getInsetsController();
        int flags=WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS|WindowInsetsController.APPEARANCE_LIGHT_NAVIGATION_BARS;
        if(controller!=null)controller.setSystemBarsAppearance(light?flags:0,flags);
    }
    @Override public void onConfigurationChanged(android.content.res.Configuration c){
        super.onConfigurationChanged(c);
        if(local){
            earScreen.displayChanged();
            refreshProximity();
            main.removeCallbacks(rescan);
            main.postDelayed(rescan,350);
        }
        if(ready)web.evaluateJavascript("window.piPhone?.appearance()",null);
    }
    private long deadline,lastState,startedLocal;
    private boolean ended;
    private String pending="",key="";
    private PermissionRequest mic;
    private final Runnable tick=new Runnable(){
        public void run(){
            if(isDestroyed()||!server.active())return;
            boolean listening=Listener.running();
            alerts.setText(Listener.testing()?"Ferma prova":listening?"Avvisi ✓":"Attiva avvisi");
            info.setText(failed?"Pi non raggiungibile":Listener.status().replace("Avvisi attivi · Modem collegato","Pi · "+Listener.networkStatus()));
            if(ready&&trusted(Uri.parse(web.getUrl()==null?"":web.getUrl()))){
                dispatch();
                web.evaluateJavascript("window.piPhone?.controls()||'idle'",value->{
                    if(isDestroyed())return;
                    lastState=SystemClock.elapsedRealtime();
                    String valueText=value==null?"":value.replace("\"","");
                    boolean live=valueText.matches("[0-9a-f]{32}-[0-9]+-[01]")||"active".equals(valueText)||"dialing".equals(valueText);
                    if(!live)ended=false;
                    setLocal(live&&!ended);updateCall(local?valueText:"");
                });
            }
            if(local&&Listener.idleSince(startedLocal+2300)){
                ended=true;setLocal(false);
            }else if(local&&Listener.disconnected()&&SystemClock.elapsedRealtime()-lastState>9000)setLocal(false);
            main.postDelayed(this,local||!pending.isEmpty()?450:resumed?1200:8000);
        }
    };
    private int dp(int d){return (int)(d*getResources().getDisplayMetrics().density+.5);}
    private Button control(String title,View.OnClickListener action){
        Button b=new Button(this);b.setText(title);b.setTextColor(Color.rgb(130,223,191));b.setTextSize(13);
        b.setAllCaps(false);b.setPadding(dp(8),0,dp(8),0);b.setMinWidth(0);b.setMinimumWidth(dp(48));b.setMinimumHeight(dp(48));
        b.setBackgroundResource(android.R.drawable.list_selector_background);b.setOnClickListener(action);
        return b;
    }
    private void notice(String t){Toast.makeText(this,t,Toast.LENGTH_LONG).show();}
    private boolean hasMic(){return checkSelfPermission(Manifest.permission.RECORD_AUDIO)==PackageManager.PERMISSION_GRANTED;}
    private void service(String op){
        try{startForegroundService(new Intent(this,Listener.class).setAction(op));}
        catch(IllegalStateException|SecurityException ex){notice("Apri Pi Modem e riattiva gli avvisi");}
    }
    private void activate(){
        if(Build.VERSION.SDK_INT>=33&&checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS)!=PackageManager.PERMISSION_GRANTED){
            requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS},2);return;
        }
        if(!getSystemService(NotificationManager.class).areNotificationsEnabled()){
            notificationSettings();return;
        }
        Listener.prefs(this).edit().putBoolean("enabled",true).apply();
        service(local&&hasMic()?"mic":"start");
    }
    private void notificationSettings(){
        startActivity(new Intent(Settings.ACTION_CHANNEL_NOTIFICATION_SETTINGS)
                .putExtra(Settings.EXTRA_APP_PACKAGE,getPackageName())
                .putExtra(Settings.EXTRA_CHANNEL_ID,Listener.CALL));
    }
    private void settings(){
        boolean on=Listener.running();
        if(Listener.testing()){service("endTest");return;}
        NotificationManager nm=getSystemService(NotificationManager.class);
        NotificationChannel channel=nm.getNotificationChannel(Listener.CALL);
        boolean disabled=!nm.areNotificationsEnabled();
        boolean silent=channel==null||channel.getImportance()<NotificationManager.IMPORTANCE_DEFAULT||channel.getSound()==null;
        String sound=disabled?"Notifiche bloccate da Android":silent?"Canale silenzioso o disattivato":
            audio.getRingerMode()!=AudioManager.RINGER_MODE_NORMAL||audio.getStreamVolume(AudioManager.STREAM_RING)==0?
            "Telefono silenzioso o in vibrazione":nm.getCurrentInterruptionFilter()!=NotificationManager.INTERRUPTION_FILTER_ALL?
            "Verifica Non disturbare":"Suoneria configurata";
        if(on){
            String[] options={"Prova suoneria · 8 secondi","Suoneria e vibrazione","Chiamate a schermo intero","Controlla aggiornamenti","Collegamento e SMS","Diagnostica chiamate","Disattiva avvisi"};
            new AlertDialog.Builder(this).setTitle(sound+(Listener.quietNow()?" · Pi silenzioso":""))
              .setItems(options,(dialog,i)->{
                if(i==0){if(disabled||silent)notificationSettings();else service("test");}
                if(i==1)notificationSettings();
                if(i==2)fullScreen();
                if(i==3)updateApp();
                if(i==4)new AlertDialog.Builder(this).setTitle("Stato del Pi").setMessage(Alerts.diagnostic()).setPositiveButton("Chiudi",null).show();
                if(i==5)new AlertDialog.Builder(this).setTitle("Diagnostica chiamate")
                    .setMessage(CallReport.read(this)).setPositiveButton("Chiudi",null).show();
                if(i==6){
                    Listener.prefs(this).edit().putBoolean("enabled",false).remove("missed").apply();
                    stopService(new Intent(this,Listener.class));
                }
              }).setNegativeButton("Chiudi",null).show();
            return;
        }
        new AlertDialog.Builder(this).setTitle("Avvisi chiamate e SMS")
        .setMessage("Riceverai chiamate e avvisi per i nuovi SMS anche dopo il riavvio. Pi Modem resta collegato al Raspberry anche con la pagina chiusa. Serve accesso alla rete di casa o alla VPN. La notifica permanente è silenziosa. Android gestisce suoneria, vibrazione e Non disturbare.")
        .setPositiveButton("Attiva",(d,i)->activate()).setNeutralButton("Suoneria",(d,i)->notificationSettings()).setNegativeButton("Chiudi",null).show();
    }
    private void updateApp(){
        notice("Controllo aggiornamenti…");
        new Thread(()->{
            try{
                JSONObject ver=Pi.fetch(this,"/api/android/version",null);
                runOnUiThread(()->{
                    if(isDestroyed())return;
                    if(!server.active())return;
                    if(ver.optInt("code")<=192){notice("Pi Modem 1.9.2 è aggiornato");return;}
                    new AlertDialog.Builder(this).setTitle("Disponibile Pi Modem "+ver.optString("version"))
                       .setMessage("Apri il download privato del Pi e conferma l’aggiornamento in Android.")
                       .setPositiveButton("Scarica",(d,i)->startActivity(new Intent(Intent.ACTION_VIEW,Uri.parse(server.base+"/download/pi-modem.apk"))))
                       .setNegativeButton("Annulla",null).show();
                });
            }catch(Exception e){runOnUiThread(()->notice("Controllo aggiornamenti non disponibile"));}
        }).start();
    }
    private void fullScreen(){
        if(Build.VERSION.SDK_INT<34){notice("Lo schermo intero dipende dalle impostazioni di Android");return;}
        try{startActivity(new Intent(Settings.ACTION_MANAGE_APP_USE_FULL_SCREEN_INTENT,Uri.parse("package:"+getPackageName())));}
        catch(ActivityNotFoundException e){notificationSettings();}
    }
    private void devices(){
        java.util.List<AudioDeviceInfo> list=audio.getAvailableCommunicationDevices();
        String[] names=new String[list.size()];
        for(int i=0;i<names.length;i++){
            AudioDeviceInfo d=list.get(i);
            switch(d.getType()){
                case AudioDeviceInfo.TYPE_BUILTIN_EARPIECE:names[i]="Auricolare";break;
                case AudioDeviceInfo.TYPE_BUILTIN_SPEAKER:names[i]="Vivavoce";break;
                case AudioDeviceInfo.TYPE_BLE_HEADSET:
                case AudioDeviceInfo.TYPE_BLUETOOTH_SCO:names[i]="Bluetooth · "+d.getProductName();break;
                default:names[i]="Cuffie · "+d.getProductName();
            }
        }
        new AlertDialog.Builder(this).setTitle("Audio chiamata").setItems(names,(dialog,i)->{
            if(!local)return;
            try{
                if(audio.setCommunicationDevice(list.get(i))){manual=true;preferred=list.get(i);audioSet=true;refreshProximity();return;}
            }catch(IllegalArgumentException|SecurityException ignored){}
            notice("Dispositivo non disponibile");
        }).show();
    }
    private boolean trusted(Uri u){
        return u!=null&&"https".equals(u.getScheme())&&server.active()&&server.host.equalsIgnoreCase(u.getHost())&&
               u.getUserInfo()==null&&(u.getPort()==-1||u.getPort()==443);
    }
    @Override public void onCreate(Bundle b){
        super.onCreate(b);
        server=Server.get(this);home=server.base+"/telefono/mobile.html";
        audio=getSystemService(AudioManager.class);
        Listener.channels(this);
        root=new LinearLayout(this);root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(Color.rgb(14,25,41));
        root.setOnApplyWindowInsetsListener((v,insets)->{
            android.graphics.Insets a=insets.getInsets(WindowInsets.Type.systemBars()|WindowInsets.Type.displayCutout()|WindowInsets.Type.ime());
            v.setPadding(a.left,a.top,a.right,a.bottom);return WindowInsets.CONSUMED;
        });
        LinearLayout bar=new LinearLayout(this);bar.setGravity(Gravity.CENTER_VERTICAL);bar.setPadding(dp(17),0,dp(8),0);
        info=new TextView(this);info.setTextColor(Color.rgb(200,218,239));info.setTextSize(13);info.setGravity(Gravity.CENTER_VERTICAL);info.setMinimumHeight(dp(46));info.setMaxLines(2);info.setEllipsize(android.text.TextUtils.TruncateAt.END);
        info.setOnClickListener(v->serverDialog());info.setContentDescription("Dominio del server");
        bar.addView(info,new LinearLayout.LayoutParams(0,-2,1));
        route=control("Audio",v->devices());route.setVisibility(View.GONE);
        bar.addView(route);alerts=control("Avvisi",v->settings());bar.addView(alerts);
        bar.setMinimumHeight(dp(48));root.addView(bar,new LinearLayout.LayoutParams(-1,-2));
        retry=control("Configura dominio del server",v->serverDialog());retry.setVisibility(View.GONE);
        root.addView(retry,new LinearLayout.LayoutParams(-1,dp(64)));
        web=new WebView(this);web.setBackgroundColor(Color.rgb(14,25,41));
        WebSettings w=web.getSettings();
        w.setJavaScriptEnabled(true);w.setDomStorageEnabled(true);w.setAllowFileAccess(false);w.setAllowContentAccess(false);
        w.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        w.setMediaPlaybackRequiresUserGesture(false);
        w.setUserAgentString(w.getUserAgentString()+" PiModemAndroid/1.9.2");
        // Settings for the packaged app only. No contact or secret access.
        web.addJavascriptInterface(new Object(){
            @JavascriptInterface public long syncTime(){return Listener.prefs(Panel.this).getLong("lastSync",0);}
            @JavascriptInterface public boolean visibleCaller(){return Listener.prefs(Panel.this).getBoolean("identity",false);}
            @JavascriptInterface public void showCaller(boolean on){Listener.prefs(Panel.this).edit().putBoolean("identity",on).apply();}
            @JavascriptInterface public boolean systemLight(){
                return (getResources().getConfiguration().uiMode&android.content.res.Configuration.UI_MODE_NIGHT_MASK)!=android.content.res.Configuration.UI_MODE_NIGHT_YES;
            }
            @JavascriptInterface public void theme(boolean light){runOnUiThread(()->applyTheme(light));}
            @JavascriptInterface public boolean remember(String n){
                if(!server.active()||n==null||(!n.isEmpty()&&!n.matches("[+][1-9][0-9]{5,14}")))return false;
                SharedPreferences p=Listener.prefs(Panel.this);
                if(n.equals(p.getString("personal","")))return true;
                return p.edit().putString("personal",n).commit();
            }
        },"PiLocalNumber");
        web.setWebViewClient(new WebViewClient(){
            @Override public boolean shouldOverrideUrlLoading(WebView v,WebResourceRequest r){if(r.isForMainFrame()&&r.hasGesture()&&home.equals(v.getUrl())){
                    if((server.base+"/telefono/android-sync").equals(r.getUrl().toString())){Book.menu(Panel.this);return true;}
                    if((server.base+"/telefono/android-server").equals(r.getUrl().toString())){serverDialog();return true;}
                    if((server.base+"/telefono/android-update").equals(r.getUrl().toString())){updateApp();return true;}
                }
                return !home.equals(r.getUrl().toString());}
            @Override public WebResourceResponse shouldInterceptRequest(WebView view,WebResourceRequest r){
                Uri uri=r.getUrl();
                String path=uri.getEncodedPath();
                if(trusted(uri)&&path!=null){
                    if(path.equals("/telefono/avatar")&&!r.isForMainFrame()){
                        try{
                            Uri picture=Book.photo(Panel.this,uri.getQueryParameter("n"));
                            if(picture!=null)return new WebResourceResponse("image/jpeg",null,getContentResolver().openInputStream(picture));
                        }catch(Exception ignored){}
                        return new WebResourceResponse("image/jpeg",null,404,"Missing",null,new java.io.ByteArrayInputStream(new byte[0]));
                    }
                    if(path.matches("/telefono/(mobile[.](html|css|js)|rtc[.]js)")&&"GET".equals(r.getMethod())){
                        String mime=path.endsWith(".html")?"text/html":path.endsWith(".css")?"text/css":"application/javascript";
                        try{
                            WebResourceResponse res=new WebResourceResponse(mime,"UTF-8",getAssets().open(uri.getLastPathSegment()));
                            res.setResponseHeaders(java.util.Collections.singletonMap("Cache-Control","no-store"));
                            return res;
                        }catch(java.io.IOException ignored){}
                    }
                    if(!r.isForMainFrame() && "GET".equals(r.getMethod()) && uri.getEncodedQuery()==null &&
                       path.equals("/api/security/protection"))return null;
                    if(!r.isForMainFrame() && "GET".equals(r.getMethod()) && path.equals("/api/reliability") &&
                       uri.getEncodedQuery()!=null && uri.getEncodedQuery().matches("days=(1|7|30)"))return null;
                    if(!r.isForMainFrame()&&(path.matches("/telefono/api/(status|media/(offer|end)|dial|answer|transfer|transfer-offer|hangup|mute|ring-mute|dtmf|history/read|contacts)")||
                       path.matches("/api/sms/(threads(/[A-Za-z0-9+%_-]+(/read)?)?|unread|search|send)")))return null;
                }
                return new WebResourceResponse("text/plain","UTF-8",403,"Forbidden",null,new java.io.ByteArrayInputStream(new byte[0]));
            }
            @Override public void onPageStarted(WebView v,String url,android.graphics.Bitmap icon){
                ready=false;failed=false;setLocal(false);
            }
            @Override public void onPageFinished(WebView v,String url){
                ready=!failed&&trusted(Uri.parse(url));
            }
            @Override public void onReceivedError(WebView v,WebResourceRequest req,WebResourceError e){
                if(req.isForMainFrame())offline();
            }
            @Override public void onReceivedHttpError(WebView v,WebResourceRequest req,WebResourceResponse r){
                if(req.isForMainFrame())offline();
            }
        });
        web.setWebChromeClient(new WebChromeClient(){
            @Override public void onPermissionRequest(PermissionRequest r){
                if(!resumed||!trusted(r.getOrigin())||!Arrays.asList(r.getResources()).contains(PermissionRequest.RESOURCE_AUDIO_CAPTURE)||mic!=null){
                    r.deny();return;
                }
                if(hasMic())r.grant(new String[]{PermissionRequest.RESOURCE_AUDIO_CAPTURE});
                else{mic=r;requestPermissions(new String[]{Manifest.permission.RECORD_AUDIO},1);}
            }
            @Override public void onPermissionRequestCanceled(PermissionRequest r){if(r==mic)mic=null;}
        });
        root.addView(web,new LinearLayout.LayoutParams(-1,0,1));setContentView(root);
        getSystemService(NotificationManager.class).cancel(LIVE_ID);
        earScreen=new EarScreen(this,main);
        audio.registerAudioDeviceCallback(devicesChanged,main);
        audio.addOnCommunicationDeviceChangedListener(getMainExecutor(),routeChanged);
        try{getSystemService(android.net.ConnectivityManager.class).registerDefaultNetworkCallback(networks);}catch(RuntimeException ignored){}
        if(server.active()){take(getIntent());load();main.post(tick);}
        else{
            info.setText("Server da configurare");
            alerts.setVisibility(View.GONE);offline();serverDialog();
        }
        if(Build.VERSION.SDK_INT>=33)getOnBackInvokedDispatcher().registerOnBackInvokedCallback(0,this::back);
    }
    private void serverDialog(){
        EditText field=new EditText(this);
        field.setSingleLine(true);field.setHint("modem.example.org");
        field.setInputType(android.text.InputType.TYPE_CLASS_TEXT|android.text.InputType.TYPE_TEXT_VARIATION_URI);
        field.setText(server.host);field.selectAll();
        FrameLayout box=new FrameLayout(this);
        box.setPadding(dp(20),dp(8),dp(20),0);box.addView(field);
        String message="Inserisci solo il nome DNS del tuo Pi. La connessione usa HTTPS sulla porta 443.";
        if(server.active())message+=" Cambiando dominio dovrai riattivare gli avvisi e selezionare di nuovo i contatti da sincronizzare.";
        AlertDialog dialog=new AlertDialog.Builder(this).setTitle("Dominio del server")
            .setMessage(message).setView(box).setPositiveButton("Salva",null).setNegativeButton("Annulla",null).create();
        dialog.show();
        dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v->{
            String name=Domain.normalize(field.getText().toString());
            if(name.isEmpty()){
                field.setError("Usa un dominio senza schema, porta o percorso");
                field.requestFocus();return;
            }
            if(name.equals(server.host)){dialog.dismiss();return;}
            if(!ready){applyServer(name,dialog,true);return;}
            web.evaluateJavascript("window.piPhone?.canChangeServer()===true",result->
                applyServer(name,dialog,"true".equals(result)));
        });
    }
    private void applyServer(String name,AlertDialog dialog,boolean idle){
        if(!dialog.isShowing()||isDestroyed()||isFinishing())return;
        if(!idle||local||mic!=null||!pending.isEmpty()||Listener.callBusy()){
            notice("Attendi la fine della chiamata o dell’operazione in corso.");return;
        }
        if(!Server.change(this,server,name)){notice("Impossibile salvare il dominio");return;}
        dialog.dismiss();ready=false;
        stopService(new Intent(this,Listener.class));
        getSystemService(NotificationManager.class).cancelAll();
        web.stopLoading();web.clearHistory();
        setIntent(new Intent(this,Panel.class));
        recreate();
    }
    private void offline(){
        ready=false;failed=true;setLocal(false);
        web.setVisibility(View.GONE);retry.setVisibility(View.VISIBLE);
    }
    private void load(){
        failed=false;retry.setVisibility(View.GONE);web.setVisibility(View.VISIBLE);
        web.loadUrl(home);
    }
    private void take(Intent i){
        if(!server.active()||!server.scope.equals(i.getStringExtra("scope")))return;
        String op=i.getAction();
        if("mic-on".equals(op)||"mic-off".equals(op)||"endLocal".equals(op)){
            String value=i.getStringExtra("key");
            if(value==null||!value.matches("[0-9a-f]{32}-[0-9]+"))return;
            key=value;pending=op;deadline=SystemClock.elapsedRealtime()+5500;
            i.setAction(null);i.removeExtra("key");return;
        }
        if("sms".equals(op)||"callback".equals(op)){
            String value=i.getStringExtra("key");
            if(value==null||value.length()>80)return;
            key=value;pending=op;deadline=SystemClock.elapsedRealtime()+18000;
            i.setAction(null);i.removeExtra("key");return;
        }
        if(!"answer".equals(op)&&!"hangup".equals(op)&&!"open".equals(op))return;
        key=i.getStringExtra("key");if(key==null)key="";
        if(!"open".equals(op)&&!key.matches("[a-f0-9]{32}"))return;
        if(!key.isEmpty())Listener.acknowledge(this,key);
        pending=op;deadline=SystemClock.elapsedRealtime()+18000;
        i.setAction(null);i.removeExtra("key");
    }
    @Override public void onNewIntent(Intent i){super.onNewIntent(i);take(i);if(failed)load();}
    private boolean sending;
    private void dispatch(){
        if(!resumed||pending.isEmpty()||sending)return;
        if(SystemClock.elapsedRealtime()>deadline){pending="";notice("Azione scaduta. Controlla la chiamata.");return;}
        if(pending.equals("answer")&&!hasMic()){
            sending=true;requestPermissions(new String[]{Manifest.permission.RECORD_AUDIO},3);return;
        }
        String op=pending,id=key;sending=true;
        web.evaluateJavascript("window.piPhone?.handle("+JSONObject.quote(op)+","+JSONObject.quote(id)+")===true",result->{
            sending=false;
            if(op.equals(pending)&&id.equals(key)&&"true".equals(result))pending="";
        });
    }
    @Override public void onRequestPermissionsResult(int code,String[] p,int[] result){
        super.onRequestPermissionsResult(code,p,result);
        boolean granted=result.length>0&&result[0]==PackageManager.PERMISSION_GRANTED;
        if(code==8){if(granted)Book.choose(this);else notice("Nessun contatto importato");return;}
        if(code==1&&mic!=null){
            if(granted)mic.grant(new String[]{PermissionRequest.RESOURCE_AUDIO_CAPTURE});else mic.deny();
            mic=null;
        }else if(code==2){
            if(granted)activate();else notice("Avvisi disattivati. Puoi riattivarli dal pulsante in alto.");
        }else if(code==3){
            sending=false;
            if(!granted){pending="open";notice("Per rispondere abilita il microfono.");}
        }
    }
    private void refreshProximity(){
        AudioDeviceInfo d=local?audio.getCommunicationDevice():null;
        int kind=d==null?AudioDeviceInfo.TYPE_UNKNOWN:d.getType();
        boolean ear=kind==AudioDeviceInfo.TYPE_BUILTIN_EARPIECE;
        boolean speaker=kind==AudioDeviceInfo.TYPE_BUILTIN_SPEAKER;
        route.setText(speaker?"Vivavoce ▾":ear?"Auricolare ▾":"Audio ▾");
        // Some ROMs take time to report a newly selected device. Only use
        // our acknowledged earpiece selection while the route is unknown.
        boolean pendingEar=d==null&&audioSet&&preferred!=null&&
            preferred.getType()==AudioDeviceInfo.TYPE_BUILTIN_EARPIECE;
        earScreen.update(local,resumed,ear||pendingEar,ear?"Capsula":pendingEar?"Capsula richiesta":
            speaker?"Vivavoce":d==null?"Da confermare":"Cuffie o dispositivo esterno");
    }
    private void setLocal(boolean on){
        if(local==on){
            if(on){
                refreshProximity();
                if(resumed&&!wasMic&&Listener.running()&&hasMic()){service("mic");wasMic=true;}
            }
            return;
        }
        local=on;route.setVisibility(on?View.VISIBLE:View.GONE);
        if(on){
            startedLocal=SystemClock.elapsedRealtime();
            audio.setMode(AudioManager.MODE_IN_COMMUNICATION);
            boolean headset=false,earpiece=false;
            for(AudioDeviceInfo d:audio.getAvailableCommunicationDevices()){
                switch(d.getType()){
                    case AudioDeviceInfo.TYPE_BUILTIN_EARPIECE: earpiece=true;break;
                    case AudioDeviceInfo.TYPE_WIRED_HEADSET:
                    case AudioDeviceInfo.TYPE_WIRED_HEADPHONES:
                    case AudioDeviceInfo.TYPE_USB_HEADSET:
                    case AudioDeviceInfo.TYPE_BLE_HEADSET:
                    case AudioDeviceInfo.TYPE_BLUETOOTH_SCO:headset=true;preferred=d;break;
                }
            }
            preferred=null;manual=false;chooseRoute();
            if(!headset&&!earpiece)route.setVisibility(View.GONE);
            if(Listener.running()&&hasMic()&&resumed){service("mic");wasMic=true;}
        }else{
            if(audioSet)audio.clearCommunicationDevice();
            audioSet=false;preferred=null;manual=false;main.removeCallbacks(rescan);main.removeCallbacks(renewNote);updateCall("");
            audio.setMode(AudioManager.MODE_NORMAL);
            if(wasMic&&Listener.running())service("start");
            wasMic=false;
        }
        refreshProximity();
    }
    @Override public void onResume(){
        super.onResume();resumed=true;
        if(!server.active())return;
        if(local)refreshProximity();
        main.removeCallbacks(tick);main.post(tick);Book.update(this,false);
        SharedPreferences p=Listener.prefs(this);
        if(p.getBoolean("enabled",false)&&!Listener.running()){
            if(getSystemService(NotificationManager.class).areNotificationsEnabled())activate();
            else notice("Notifiche bloccate. Controlla Avvisi.");
        }
        else if(!p.getBoolean("asked",false)&&pending.isEmpty()){
            p.edit().putBoolean("asked",true).apply();settings();
        }
    }
    @Override public void onPause(){resumed=false;if(local)refreshProximity();super.onPause();}
    private void back(){
        if(!ready){moveTaskToBack(true);return;}
        web.evaluateJavascript("window.piPhone?.back()===true",v->{
            if(!isDestroyed()&&!"true".equals(v))moveTaskToBack(true);
        });
    }
    @Override public void onBackPressed(){back();}
    @Override public void onDestroy(){
        audio.removeOnCommunicationDeviceChangedListener(routeChanged);
        audio.unregisterAudioDeviceCallback(devicesChanged);
        try{getSystemService(android.net.ConnectivityManager.class).unregisterNetworkCallback(networks);}catch(IllegalArgumentException ignored){}
        main.removeCallbacksAndMessages(null);setLocal(false);
        if(mic!=null)mic.deny();
        root.removeView(web);web.destroy();super.onDestroy();
    }
}
