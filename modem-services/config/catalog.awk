# POSIX awk. Input is data, never executed by the shell.
# Output is a normalized table, or an effective checks.conf with -v checks=1.
BEGIN {
    FS=OFS="|"
    modules=ENVIRON["PDM_MODULES"]
    split(modules,selected,",")
    for (i in selected) active[selected[i]]=1
}
function fail(msg) {
    print "services.env (" FNR ") " msg > "/dev/stderr"
    error=1
    exit 2
}
function valid(s) {return s ~ /^[a-zA-Z0-9][a-zA-Z0-9_.-]*$/ && length(s)<=90}
function has(list,flag) {return index("," list ",", "," flag ",")!=0}
FILENAME==ARGV[1] {
    sub(/\r$/,"")
    if ($0 ~ /^[ \t]*(#|$)/) next
    if (NF!=6 || $1 !~ /^SVC_[A-Z0-9_]+=[A-Za-z0-9_.-]+$/) fail("invalid row")
    split($1,parts,"=")
    role=tolower(substr(parts[1],5))
    gsub(/_/,"-",role)
    key=substr(parts[1],5)
    setting="PDM_ENABLED_" key
    override=ENVIRON["PDM_NAME_" key]
    name=(override!="" ? override : parts[2])
    if (!valid(role) || !valid(name) || !valid($4) || role in declared || name in names || $4 in ids) fail("invalid or duplicate role, container or check")
    declared[role]=1
    names[name]=ids[$4]=1
    n=split($2,flags,",")
    if (!n || $2 ~ /(^,|,$|,,)/) fail("invalid permissions")
    for (i=1;i<=n;i++) if (flags[i] !~ /^(view|critical|action|restart|protected|heal|external|diag|hidden)$/) fail("unknown flag")
    if ($3 !~ /^(off|healthy|running)$/ || $5 ~ /[[:cntrl:]<>]/ || $6 !~ /^[a-z0-9-]+$/) fail("invalid probe, title or group")
    if ((has($2,"action") || has($2,"restart")) && !has($2,"view")) fail("hidden action")
    if (role=="modem-ui" && has($2,"action")) fail("cannot stop dashboard")
    if (setting in ENVIRON) {
        if (ENVIRON[setting] !~ /^[01]$/) fail("expected 0 or 1 for " key)
        if (ENVIRON[setting]=="0") next
    } else if ((modules!="" || "PDM_ENABLED_MODEM_UI" in ENVIRON) && !(role in active) && !has($2,"external")) next
    if (has($2,"hidden") && has($2,"view")) fail("conflicting visibility")
    target[role]=name
    policy[role]=$2
    probe[role]=$3
    id[role]=$4
    order[++count]=role
    if (!checks) print role,name,$2,$3,$4,$5,$6
    next
}
function group(list,    g,r,out,j,limit) {
    limit=split(list,g,",")
    out=""
    for (j=1;j<=limit;j++) {
        r=g[j]
        if (!(r in declared)) fail("unknown role in recovery group")
        if (r in target && has(policy[r],"heal")) out=out (out!=""?",":"") target[r]
    }
    return out
}
checks {
    if ($0 ~ /^[ \t]*(#|$)/) {print; next}
    if ($2=="container_healthy" || $2=="container_running") {
        role=$3
        if (!(role in declared)) fail("unknown role in checks.conf")
        if (!(role in target) || probe[role]=="off") next
        if (role in emitted) fail("duplicate probe")
        emitted[role]=1
        $1=id[role]
        $2="container_" probe[role]
        $3=target[role]
    }
    if ($5!="") $5=group($5)
    print
}
END {
    if (error) exit 2
    if (!count) fail("empty catalog")
    for (i in active) if (!(i in declared)) fail("module missing from catalog")
    if (checks) for (i=1;i<=count;i++) {
        role=order[i]
        if (!(role in emitted) && probe[role]!="off")
            print id[role],"container_" probe[role],target[role],"",group(role)
    }
}
