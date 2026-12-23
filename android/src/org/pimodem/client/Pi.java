package org.pimodem.client;

import android.content.*;
import java.net.*;
import java.io.*;
import java.nio.charset.StandardCharsets;
import javax.net.ssl.HttpsURLConnection;
import java.util.UUID;
import org.json.*;

final class Pi {
    static JSONObject fetch(Context owner,String path,JSONObject body)throws Exception{
        Server server=Server.of(owner);
        if(!server.active())throw new IOException("Server non configurato o cambiato");
        HttpsURLConnection c=(HttpsURLConnection)new URL(server.base+path).openConnection();
        c.setConnectTimeout(5000);c.setReadTimeout(path.endsWith("/send")?95000:17000);
        c.setInstanceFollowRedirects(false);c.setUseCaches(false);
        c.setRequestProperty(path.startsWith("/telefono/")?"X-Telephone-UI":"X-Modem-UI","1");
        try{
            if(body!=null){
                c.setRequestMethod("POST");c.setDoOutput(true);
                c.setRequestProperty("Content-Type","application/json");
                c.setRequestProperty("X-Request-ID",UUID.randomUUID().toString());
                byte[] bytes=body.toString().getBytes(StandardCharsets.UTF_8);
                c.setFixedLengthStreamingMode(bytes.length);
                try(OutputStream out=c.getOutputStream()){out.write(bytes);}
            }
            if(c.getResponseCode()!=200)throw new IOException("Servizio non disponibile");
            try(InputStream input=c.getInputStream();ByteArrayOutputStream data=new ByteArrayOutputStream()){
                byte[] buf=new byte[8192];int n;
                while((n=input.read(buf))!=-1){
                    if(data.size()+n>4194304)throw new IOException();
                    data.write(buf,0,n);
                }
                if(!server.active())throw new IOException("Server cambiato");
                return new JSONObject(data.toString("UTF-8"));
            }
        }finally{c.disconnect();}
    }
    static String number(String raw){
        String n=raw.replaceAll("[\\s().-]","").replaceFirst("^00","+");
        if(!n.matches("\\+?[0-9]{3,15}"))return "";
        return !n.startsWith("+")&&n.length()>=9?BuildOrigin.PREFIX+n:n;
    }
    static Intent panel(Context c,String op,String id){
        return new Intent(c,Panel.class).putExtra("scope",Server.of(c).scope).setAction(op).putExtra("key",id)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK|Intent.FLAG_ACTIVITY_SINGLE_TOP);
    }
}
