FROM docker.io/library/python:3.12-alpine
RUN apk add --no-cache dnsmasq iproute2 iptables
COPY router.py /router.py
ENTRYPOINT ["python3","-B","/router.py"]
