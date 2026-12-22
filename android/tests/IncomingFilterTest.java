package org.pimodem.client;
public class IncomingFilterTest {
    static void check(boolean ok){if(!ok)throw new AssertionError();}
    public static void main(String[] args){
        String key="a".repeat(32),a="+393330000042",b="+393330000043",phase="ringing";
        String tag="a725667a9fb72a73ece0a2df0410448742f22cfd1e142b4cc6380cf0244537cb",other="e00424797ec5b04900ef2b460db63b1e99fc0ae5923c1475ae60e8d927984afc";
        check(tag.equals(IncomingFilter.tagFor(key,a)));
        check(other.equals(IncomingFilter.tagFor(key,b)));
        IncomingFilter mine=new IncomingFilter(),theirs=new IncomingFilter();
        check(!mine.shouldAlert(phase,key,tag,a,0));
        check(theirs.shouldAlert(phase,key,tag,b,0));
        check(!mine.shouldAlert(phase,key,"",a,5000));
        check(mine.shouldAlert(phase,key,tag,"",5001));
        check(!mine.shouldAlert("active",key,tag,a,6000));
        check(!mine.shouldAlert(phase,key,"",a,7000));
        check(!mine.shouldAlert(phase,key,tag,a,8250));
        check(!mine.shouldAlert(phase,key,tag,a,9300));
        String next="b".repeat(32);
        check(!mine.shouldAlert(phase,next,"",a,10000));
        check(mine.shouldAlert(phase,next,"",a,12000));
        check(!mine.shouldAlert(phase,next,IncomingFilter.tagFor(next,a),a,14000));
        check(mine.shouldAlert(phase,key,other,a,15000));
        check(!theirs.shouldAlert(phase,key,other,b,15000));
        check(!mine.shouldAlert("dialing",key,other,a,16000));
        check(mine.shouldAlert(phase,key,"","",17000));
        check(!IncomingFilter.notifyMissed(key,tag,a));
        check(IncomingFilter.notifyMissed(key,tag,b));
        check(IncomingFilter.notifyMissed(key,"",a));
        check(IncomingFilter.notifyMissed(key,tag,""));
        System.out.println("OK - two devices, reversed numbers, delayed/absent ID, number removal, new call");
    }
}
