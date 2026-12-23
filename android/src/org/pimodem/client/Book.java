package org.pimodem.client;

import android.Manifest;
import android.app.*;
import android.content.*;
import android.content.pm.PackageManager;
import android.database.Cursor;
import android.net.Uri;
import android.provider.ContactsContract.CommonDataKinds.Phone;
import android.widget.*;
import android.text.*;
import android.view.*;
import java.util.*;
import java.util.concurrent.*;
import org.json.*;

final class Book {
    private static final ExecutorService queue=Executors.newSingleThreadExecutor();
    private static final Map<String,Uri> photos=new ConcurrentHashMap<>();
    private static final String STORE="selected-contacts";
    static boolean permitted(Context c){
        return c.checkSelfPermission(Manifest.permission.READ_CONTACTS)==PackageManager.PERMISSION_GRANTED;
    }
    static Uri photo(Context c,String n){return permitted(c)?photos.get(Server.of(c).scope+Pi.number(n)):null;}
    static SharedPreferences prefs(Context c){return c.getSharedPreferences(STORE+Server.of(c).scope,Context.MODE_PRIVATE);}
    static void message(Activity a,String msg){
        a.runOnUiThread(()->{if(!a.isDestroyed())Toast.makeText(a,msg,Toast.LENGTH_LONG).show();});
    }
    static void menu(Activity a){
        int count=prefs(a).getAll().size();
        String[] options=count>0?new String[]{"Scegli altri contatti","Aggiorna ora","Interrompi sincronizzazione"}:new String[]{"Scegli i contatti"};
        new AlertDialog.Builder(a).setTitle("Android → Pi Modem · "+count)
        .setItems(options,(dialog,i)->{
            if(i==2){
                new AlertDialog.Builder(a).setTitle("Interrompere gli aggiornamenti?")
                    .setMessage("I contatti già importati resteranno sul Pi. Android rimarrà invariato.")
                    .setPositiveButton("Interrompi",(d,j)->{prefs(a).edit().clear().apply();photos.clear();})
                    .setNegativeButton("Annulla",null).show();
            }else if(!permitted(a)){
                a.requestPermissions(new String[]{Manifest.permission.READ_CONTACTS},8);
            }else if(i==0)choose(a);else update(a,true);
        }).setNegativeButton("Chiudi",null).show();
    }
    static final class Entry {
        final String name,n;
        final Uri photo;
        Entry(String title,String number,String thumb){
            name=title;n=number;
            Uri uri=thumb==null?null:Uri.parse(thumb);
            photo=uri!=null&&"content".equals(uri.getScheme())&&"com.android.contacts".equals(uri.getAuthority())?uri:null;
        }
        public String toString(){return name+"\n"+n;}
    }
    static Map<String,Entry> read(Context c){
        Map<String,Entry> rows=new LinkedHashMap<>();
        try(Cursor cur=c.getContentResolver().query(Phone.CONTENT_URI,
                new String[]{Phone.DISPLAY_NAME,Phone.NUMBER,Phone.PHOTO_THUMBNAIL_URI},null,null,Phone.DISPLAY_NAME+" ASC")){
            if(cur==null)throw new IllegalStateException();
            while(cur.moveToNext()){
                if(cur.isNull(0)||cur.isNull(1))continue;
                String name=cur.getString(0).trim(),num=Pi.number(cur.getString(1));
                if(name.isEmpty()||name.length()>80||num.isEmpty())continue;
                rows.putIfAbsent(num,new Entry(name,num,cur.getString(2)));
            }
        }
        return rows;
    }
    static void choose(Activity a){
        message(a,"Preparo l’anteprima. Nessun contatto è stato inviato.");
        queue.execute(()->{
            try{
                Map<String,Entry> rows=read(a);
                JSONArray saved=Pi.fetch(a,"/telefono/api/contacts",null).getJSONArray("contacts");
                for(int i=0;i<saved.length();i++)rows.remove(saved.getJSONObject(i).getString("number"));
                a.runOnUiThread(()->{if(!a.isDestroyed()&&!a.isFinishing())preview(a,new ArrayList<>(rows.values()),5000-saved.length());});
            }catch(Exception e){message(a,"Controlla il permesso Contatti e il collegamento al Pi.");}
        });
    }
    static void preview(Activity a,List<Entry> rows,int room){
        if(rows.isEmpty()||room<=0){message(a,room<=0?"Rubrica del Pi piena":"Nessun nuovo numero da importare");return;}
        Set<Entry> chosen=new LinkedHashSet<>();
        LinearLayout box=new LinearLayout(a);box.setOrientation(LinearLayout.VERTICAL);
        int pad=(int)(16*a.getResources().getDisplayMetrics().density);box.setPadding(pad,0,pad,0);
        TextView help=new TextView(a);help.setText("Solo numeri nuovi. Il Pi riceverà nome e numero dei contatti scelti. Le foto restano sul telefono.");
        EditText search=new EditText(a);search.setHint("Cerca nome o numero");search.setSingleLine();
        CheckBox all=new CheckBox(a);all.setText("Seleziona tutti i risultati");
        ListView list=new ListView(a);list.setChoiceMode(ListView.CHOICE_MODE_MULTIPLE);
        box.addView(help);box.addView(search);box.addView(all);box.addView(list,new LinearLayout.LayoutParams(-1,Math.min(pad*20,a.getResources().getDisplayMetrics().heightPixels/3)));
        ArrayAdapter<Entry> adapter=new ArrayAdapter<>(a,android.R.layout.simple_list_item_multiple_choice,new ArrayList<>(rows));
        list.setAdapter(adapter);
        AlertDialog d=new AlertDialog.Builder(a).setTitle("Importa sul Pi").setView(box)
            .setPositiveButton("Continua",null).setNegativeButton("Annulla",null).show();
        Button next=d.getButton(AlertDialog.BUTTON_POSITIVE);
        Runnable refresh=()->{
            next.setEnabled(!chosen.isEmpty()&&chosen.size()<=room);
            next.setText(chosen.size()>room?"Max "+room:"Continua ("+chosen.size()+")");
        };
        list.setOnItemClickListener((v,child,i,id)->{
            if(list.isItemChecked(i))chosen.add(adapter.getItem(i));else chosen.remove(adapter.getItem(i));
            refresh.run();
        });
        all.setOnClickListener(v->{
            for(int i=0;i<adapter.getCount();i++){
                Entry entry=adapter.getItem(i);
                if(all.isChecked()&&chosen.size()<room)chosen.add(entry);
                if(!all.isChecked())chosen.remove(entry);
                list.setItemChecked(i,chosen.contains(entry));
            }
            refresh.run();
        });
        search.addTextChangedListener(new TextWatcher(){
            public void beforeTextChanged(CharSequence s,int a,int b,int c){}
            public void onTextChanged(CharSequence s,int a,int b,int c){}
            public void afterTextChanged(Editable s){
                String q=s.toString().toLowerCase(Locale.ROOT);
                adapter.setNotifyOnChange(false);adapter.clear();list.clearChoices();all.setChecked(false);
                for(Entry entry:rows)if(entry.toString().toLowerCase(Locale.ROOT).contains(q))adapter.add(entry);
                adapter.notifyDataSetChanged();
                for(int i=0;i<adapter.getCount();i++)list.setItemChecked(i,chosen.contains(adapter.getItem(i)));
            }
        });
        refresh.run();
        next.setOnClickListener(v->{
            new AlertDialog.Builder(a).setTitle("Importare "+chosen.size()+" numeri?")
              .setMessage("Aggiornerò i nomi per questi numeri all’apertura dell’app e periodicamente con gli avvisi attivi. I numeri nuovi richiedono un’altra selezione. Nessuna cancellazione automatica.")
              .setPositiveButton("Importa",(dlg,which)->{
                  d.dismiss();List<Entry> batch=new ArrayList<>(chosen);
                  queue.execute(()->send(a,batch,true,true));
              }).setNegativeButton("Indietro",null).show();
        });
    }
    static void update(Context c,boolean manual){
        if(!Server.of(c).active()||!permitted(c)||prefs(c).getAll().isEmpty())return;
        if(!manual&&System.currentTimeMillis()-Listener.prefs(c).getLong("lastSync",0)<900000&&!photos.isEmpty())return;
        queue.execute(()->{
            try{
                Map<String,Entry> rows=read(c);List<Entry> changed=new ArrayList<>();photos.clear();
                for(String num:prefs(c).getAll().keySet()){
                    Entry row=rows.get(num);if(row==null)continue;
                    if(row.photo!=null)photos.put(Server.of(c).scope+num,row.photo);
                    if(!row.name.equals(prefs(c).getString(num,"")))changed.add(row);
                }
                send(c,changed,false,manual);
            }catch(Exception e){if(manual)message((Activity)c,"Rubrica Android non disponibile");}
        });
    }
    static void send(Context c,List<Entry> list,boolean adding,boolean manual){
        int count=0;
        try{
            for(int i=0;i<list.size();i+=150){
                if(!permitted(c))throw new SecurityException();
                JSONArray entries=new JSONArray();Map<String,Entry> batch=new HashMap<>();
                for(Entry row:list.subList(i,Math.min(i+150,list.size()))){
                    JSONObject val=new JSONObject().put("name",row.name).put("number",row.n);
                    if(!adding){
                        String old=prefs(c).getString(row.n,null);
                        if(old==null)continue;
                        val.put("previous",old);
                    }
                    batch.put(row.n,row);entries.put(val);
                }
                if(entries.length()==0)continue;
                JSONObject result=Pi.fetch(c,"/telefono/api/contacts/sync",new JSONObject().put("contacts",entries));
                JSONArray done=result.getJSONArray(adding?"imported":"updated");
                SharedPreferences.Editor editor=prefs(c).edit();
                for(int j=0;j<done.length();j++){
                    Entry row=batch.get(done.getString(j));
                    if(row==null||(!adding&&!prefs(c).contains(row.n)))continue;
                    editor.putString(row.n,row.name);
                    if(row.photo!=null)photos.put(Server.of(c).scope+row.n,row.photo);
                    count++;
                }
                editor.apply();
            }
            Listener.prefs(c).edit().putLong("lastSync",System.currentTimeMillis()).apply();
            if(manual)message((Activity)c,"Contatti salvati sul Pi "+count+" · Ignorati "+(list.size()-count));
        }catch(Exception e){if(manual)message((Activity)c,"Salvati "+count+" contatti. Controlla la rete e lo spazio in rubrica.");}
    }
}
