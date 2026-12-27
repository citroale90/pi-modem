FROM docker.io/library/python:3.12-alpine
RUN apk add --no-cache dnsmasq iproute2 iproute2-tc iptables
COPY router.py rtl8156.py /
ENTRYPOINT ["python3","-B","/router.py"]
