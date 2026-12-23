package org.pimodem.client;

import java.util.Locale;

final class Domain {
    // Only a DNS name. The scheme, port and paths belong to the client.
    static String normalize(String input) {
        if(input==null)return "";
        String name=input.trim();
        if(name.length()>253||!name.matches("[a-zA-Z0-9.-]+"))return "";
        String[] parts=name.toLowerCase(Locale.ROOT).split("\\.",-1);
        if(parts.length<2||!parts[parts.length-1].matches("[a-z][a-z0-9-]*"))return "";
        for(String part:parts){
            if(!part.matches("[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"))return "";
        }
        return name.toLowerCase(Locale.ROOT);
    }
}
