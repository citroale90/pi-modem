#!/bin/bash
set -eu
exec awk -v iface="$1" -v ports="$2" '
# Read only: iptables -t mangle -S. A RETURN after DROP is not a working path.
# Exit 0 = expected TCP permissions and guard verified, 1 = definite missing rule,
# 2 = an unsupported/conditional earlier rule makes the answer indeterminate.
function in_ports(spec, port, n,a,b,i) {
    n=split(spec,a,",")
    for(i=1;i<=n;i++) {
        if(index(a[i],":")) {split(a[i],b,":"); if(port>=b[1] && port<=b[2]) return 1}
        else if(a[i]+0==port) return 1
    }
    return 0
}
function rule_result(text, port, n,t,i,proto,dports,jump,other,state,neg) {
    n=split(text,t," ");proto="";dports="";jump="";other=0;state="";neg=0
    for(i=3;i<=n;i++) {
        if(t[i]=="-p") proto=t[++i]
        else if(t[i]=="--dport" || t[i]=="--dports") dports=t[++i]
        else if(t[i]=="-j") jump=t[++i]
        else if(t[i]=="-m") {i++;if(t[i]!="tcp" && t[i]!="multiport" && t[i]!="conntrack" && t[i]!="state")other=1}
        else if(t[i]=="--ctstate" || t[i]=="--state") state=t[++i]
        else if(t[i]=="--ctdir") {i++;other=1}
        else if(t[i]=="!") neg=1
        else other=1
    }
    # These states never describe the incoming NEW connection being checked.
    if(state!="" && state!~/(^|,)NEW(,|$)/ && !neg) return 3
    if(proto!="" && proto!="tcp" && proto!="6" && !neg) return 3
    if(dports!="" && !in_ports(dports,port) && !neg) return 3
    if(other || neg || state!="") return 2
    if(jump=="RETURN") return 0
    if(jump=="DROP" || jump=="REJECT") return 1
    return 2
}
$1=="-N" && $2=="modem-wan" {chain=1}
$1=="-A" && $2=="PREROUTING" {hooks[++nh]=$0}
$1=="-A" && $2=="modem-wan" {rules[++nr]=$0;last=$0}
END {
    if(!chain) {print "catena-modem-wan-assente";exit 1}
    hook=1
    for(h=1;h<=nh;h++) {
        n=split(hooks[h],t," ");input="";jump="";other=0
        for(i=3;i<=n;i++) {
            if(t[i]=="-i")input=t[++i]
            else if(t[i]=="-j")jump=t[++i]
            else other=1
        }
        if(input!="" && input!=iface) {
            if(input~/\+$/ && index(iface,substr(input,1,length(input)-1))==1) other=1
            else continue
        }
        if(other) {hook=2;break}
        if(jump=="modem-wan") {hook=0;break}
        if(jump=="DROP" || jump=="REJECT" || jump=="RETURN" || jump=="ACCEPT") {hook=1;break}
        hook=2;break
    }
    if(hook==1) {print "guard-WAN-non-raggiunto-da-PREROUTING";exit 1}
    if(hook==2) {print "regola-PREROUTING-condizionale-da-verificare";exit 2}
    if(last!="-A modem-wan -j DROP") {print "DROP-finale-guard-non-verificato";exit 2}
    count=split(ports,wanted,",");uncertain=0;missing=""
    for(p=1;p<=count;p++) {
        result=2
        for(r=1;r<=nr;r++) {result=rule_result(rules[r],wanted[p]+0);if(result!=3)break}
        if(result==1)missing=missing (missing?",":"") wanted[p]
        else if(result!=0)uncertain=1
    }
    if(missing!="") {print "porte-TCP-non-permesse:" missing;exit 1}
    if(uncertain) {print "regole-guard-condizionali-da-verificare";exit 2}
    print "guard-WAN-TCP-verificato";exit 0
}

' "${3:--}"
