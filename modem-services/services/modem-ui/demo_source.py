"""Synthetic fixtures for the demo. No access to host interfaces or the modem."""
from math import sin
from radio_history import normalize


def sample(ts):
    def measure(x):
        return round(x, 1)
    t = ts / 65
    a = 2.4*sin(t) + 1.8*sin(t*3) + .9*sin(t*7.7) + .7*sin(t*14.1)
    b = 3.2*sin(t*.76) + 1.6*sin(t*2.7) + .9*sin(t*6.2) + .7*sin(t*15.3)
    return {
        "ts":ts, "demo":True, "errors":[], "action":None,
        "status":{"state":"connected","access_tech":["lte","5g"],"operator":"Demo Mobile",
                  "registration":"home","packet_service":"attached","apn":"demo.example",
                  "operator_code":"00101","signal_quality":86,"bands":["B3","n78"]},
        "signal":{"lte":{"rsrp":measure(-87+a),"rsrq":measure(-10+a/4),"snr":measure(14+a)},
                  "nr5g":{"rsrp":measure(-95+b),"rsrq":measure(-11+b/4),"snr":measure(20+b)}},
        "cell":{"lte":{"band":"B3","pci":21},"nr5g":{"band":"n78","pci":42}},
        "at":{"available":False},"radio":{"source":"demo","updated_at":ts}
    }


def history(now, count, period):
    return [normalize(sample(now-i*period)) for i in range(count,0,-1)]


def day(now):
    points = history(now,288,300)
    means = {k:round(sum(p[k] for p in points)/len(points),1) for k in points[0] if k!="ts"}
    return dict(points=points,mean=means,minutes=1440,coverage={"lte":1440,"nr":1440},until=now)


def network(wan,lan):
    def interface(name,ip,rx,tx):
        return dict(name=name,present=True,state="UP",mtu=1500,rx_bytes=rx,tx_bytes=tx,
                    rx_errors=0,tx_errors=0,rx_dropped=0,tx_dropped=0,
                    addresses=[dict(family="inet",address=ip,prefixlen=24,scope="global")])
    return {"interfaces":[interface(wan,"192.0.2.10",4369920000,613000000),
                          interface(lan,"198.51.100.1",613000000,4369920000)],
            "default_route":{"dev":wan,"gateway":"192.0.2.1"},"dns":["192.0.2.53"]}


def system():
    return dict(hostname="pi-demo",cpu_count=4,cpu_percent=11.2,load1=.42,load5=.37,
                load15=.31,temperature_c=46.5,memory_total_bytes=8589934592,
                memory_used_bytes=2576980378,memory_percent=30,disk_total_bytes=128000000000,
                disk_used_bytes=19840000000,disk_percent=15.5,uptime_seconds=798762)
