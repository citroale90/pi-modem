package org.pimodem.client;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;

/** Device-local decision. Never acknowledges, rejects or mutes a modem call. */
final class IncomingFilter {
    private String current="", tag="";
    private long started;

    static String tagFor(String key,String personal){
        try{
            byte[] digest=MessageDigest.getInstance("SHA-256").digest(
                    ("incoming|"+key+"|"+personal).getBytes(StandardCharsets.UTF_8));
            StringBuilder hex=new StringBuilder(64);
            for(byte b:digest)hex.append(Character.forDigit((b&255)>>>4,16)).append(Character.forDigit(b&15,16));
            return hex.toString();
        }catch(NoSuchAlgorithmException impossible){throw new AssertionError(impossible);}
    }

    static boolean notifyMissed(String key,String tag,String personal){
        return personal.isEmpty()||!tagFor(key,personal).equals(tag);
    }

    boolean shouldAlert(String phase,String key,String caller,String personal,long now){
        if(!"ringing".equals(phase)||key==null||!key.matches("[a-f0-9]{32}")){
            current="";tag="";return false;
        }
        if(!key.equals(current)){
            current=key;started=now;tag="";
        }
        if(caller!=null&&caller.matches("[a-f0-9]{64}"))tag=caller;
        if(personal==null||personal.isEmpty())return true;
        // Some networks announce ringing before the caller ID. Wait for up
        // to two more status polls, then allow anonymous calls to ring.
        if(tag.isEmpty())return now-started>=1800;
        return !tag.equals(tagFor(key,personal));
    }
}
