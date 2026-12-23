package org.pimodem.client;

import android.content.Context;
import android.content.SharedPreferences;
import java.util.UUID;

/** An activity or service keeps its original destination for its entire lifetime. */
final class Server {
    private static volatile Server current;
    final String host,base,scope;
    private Server(String host,String scope){
        this.host=host;
        this.base=host.isEmpty()?"":"https://"+host;
        this.scope=scope;
    }
    private static SharedPreferences settings(Context c){
        return c.getSharedPreferences("pi-server",Context.MODE_PRIVATE);
    }
    static synchronized Server get(Context c){
        if(current==null){
            SharedPreferences p=settings(c);
            String name=Domain.normalize(p.getString("host",BuildOrigin.HOST));
            // An APK update must never silently redirect an existing contact sync.
            if(!name.isEmpty()&&!p.contains("host")&&!p.edit().putString("host",name).commit())name="";
            current=new Server(name,p.getString("scope",""));
        }
        return current;
    }
    static Server of(Context c){
        if(c instanceof Panel)return ((Panel)c).server;
        if(c instanceof Listener)return ((Listener)c).server;
        if(c instanceof Incoming)return ((Incoming)c).server;
        return get(c);
    }
    boolean active(){return this==current&&!host.isEmpty();}
    static synchronized boolean change(Context c,Server previous,String name){
        if(previous!=current||name.isEmpty()||!name.equals(Domain.normalize(name)))return false;
        String scope="-"+UUID.randomUUID();
        if(!settings(c).edit().putString("host",name).putString("scope",scope).commit())return false;
        current=new Server(name,scope);
        return true;
    }
}
