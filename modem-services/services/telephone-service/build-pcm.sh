#!/bin/sh
# The target firmware supplies libtinyalsa.so.1. Use a link-only symbol
# table, never copy a modem library or a stub into the runtime image.
set -eu
cc() {
    "${PYTHON:-python3}" -m ziglang cc -target arm-linux-gnueabihf.2.28 "$@"
}
cat > tinyalsa-exports.c <<'EOF'
void pcm_open(void) {}
void pcm_is_ready(void) {}
void pcm_close(void) {}
void pcm_readi(void) {}
void pcm_writei(void) {}
void pcm_get_error(void) {}
void pcm_get_buffer_size(void) {}
EOF
cc -fPIC -shared -nostdlib -Wl,-soname,libtinyalsa.so.1 tinyalsa-exports.c -o libtinyalsa.so.1
cc -Os -s -pthread pcm-arm.c ./libtinyalsa.so.1 -o pcm-arm
