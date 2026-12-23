package org.pimodem.client;
public final class DomainTest {
    public static void main(String[] args) {
        if(!"modem.example.org".equals(Domain.normalize(" Modem.Example.ORG ")))throw new AssertionError();
        if(!"sim-2.home.arpa".equals(Domain.normalize("sim-2.home.arpa")))throw new AssertionError();
        for(String raw:new String[]{null,"","localhost","https://modem.example.org","x.y/path",
                "x.y:443","a@modem.example.org","x.y#z","x.y?q","x..t","a.b.","-a.b","a-.b","a.-b",
                "a.b-","x y.t","192.0.2.1","[::1]","127.1","a.0xff","a.b\nc","x%2ey","*.example.org",
                "a".repeat(64)+".org","a.".repeat(127)+"org"}){
            if(!Domain.normalize(raw).isEmpty())throw new AssertionError(raw);
        }
        System.out.println("OK - server domain and invalid origins");
    }
}
