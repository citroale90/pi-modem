FROM docker.io/library/alpine:3.24
RUN apk add --no-cache --upgrade 'clamav~1.4' clamav-daemon clamav-scanner clamav-db clamav-libunrar su-exec util-linux python3 ca-certificates \
 && test "$(apk version -t "$(apk info -v | sed -n 's/^clamav-\([0-9][0-9.]*\)-r.*$/\1/p')" 1.4.7)" != "<" \
 && test "$(apk version -t "$(apk info -v | sed -n 's/^brotli-libs-//p')" 1.2.1-r0)" != "<" \
 && command -v ionice && command -v clamscan && command -v freshclam && command -v clamd
COPY av.py /opt/av.py
RUN printf '%s\n' 'DatabaseDirectory /var/lib/clamav' 'LocalSocket /tmp/clamd.sock' 'LocalSocketMode 660' 'FixStaleSocket yes' 'ConcurrentDatabaseReload no' 'MaxThreads 2' 'LogTime yes' > /etc/clamav/clamd.conf \
 && printf '%s\n' 'DatabaseDirectory /var/lib/clamav' 'DatabaseOwner clamav' 'DatabaseMirror database.clamav.net' 'Checks 12' 'NotifyClamd /etc/clamav/clamd.conf' > /etc/clamav/freshclam.conf
HEALTHCHECK --interval=60s --timeout=10s --start-period=150s --retries=3 CMD ["python3","-B","/opt/av.py","check"]
ENTRYPOINT ["python3","-Bu","/opt/av.py"]
