#!/bin/bash
set -euo pipefail
umask 077
cd "$(dirname "$0")"
: "${ANDROID_HOME:?Serve Android SDK con API 36}"
: "${JAVA_HOME:?Serve un JDK 17}"
export PATH="$JAVA_HOME/bin:$ANDROID_HOME/build-tools/35.0.0:$PATH"
sdk="$ANDROID_HOME/platforms/android-36/android.jar"
out="$(mktemp -d "$PWD/bld.XXXXXX")"
mkdir -p "$out"/{java,classes,dex}
# Un solo host HTTPS per WebView, aggiornamenti, segnalazioni e audio.
config="${PDM_ENV_FILE:-../modem-services/.env}"
read_setting() {
  test -r "$config" || return 0
  awk -F= -v key="$1" '$1==key {sub(/\r$/, ""); print substr($0,length(key)+2)}' "$config"
}
host="${PDM_HOST:-$(read_setting PDM_HOST)}"
prefix="${PDM_PREFIX:-$(read_setting PDM_PREFIX)}"
prefix="${prefix:-+39}"
if [[ "$host" == localhost ]]; then host=""; fi
if [[ -n "$host" && ! "$host" =~ ^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$ || "${#host}" -gt 253 || ! "$prefix" =~ ^\+[1-9][0-9]{0,2}$ ]]; then
 echo "Verifica PDM_HOST (dominio minuscolo facoltativo) e PDM_PREFIX" >&2
 exit 2
fi
printf 'package org.pimodem.client;\nfinal class BuildOrigin { static final String HOST="%s", PREFIX="%s"; }\n' "$host" "$prefix" > "$out/BuildOrigin.java"
cp -R assets "$out/assets"
stun="${PDM_STUN_PORT:-$(read_setting PDM_STUN_PORT)}"
if [[ -n "$stun" ]] && { [[ ! "$stun" =~ ^[1-9][0-9]{0,4}$ ]] || (( stun > 65535 )); }; then
 echo "PDM_STUN_PORT non valida" >&2
 exit 2
fi
zone="${TZ_FOR_MODEM:-$(read_setting TZ)}"
zone="${zone:-Etc/UTC}"
if [[ ! "$zone" =~ ^[a-zA-Z0-9_+./-]+$ || "$zone" == *..* || "$zone" == /* || ! -f "/usr/share/zoneinfo/$zone" ]]; then
 echo "Fuso orario TZ non valido" >&2
 exit 2
fi
sed -e "s/PDM_STUN_PORT/$stun/g" -e "s|__PI_TIMEZONE__|$zone|g" assets/rtc.js > "$out/assets/rtc.js"
for asset in mobile.html mobile.js; do
 sed "s/+39/$prefix/g" "assets/$asset" > "$out/assets/$asset"
done
aapt2 compile --dir res -o "$out/resources.zip"
aapt2 link -A "$out/assets" -I "$sdk" --manifest AndroidManifest.xml --java "$out/java" -o "$out/base.apk" "$out/resources.zip"
javac -encoding UTF-8 -source 8 -target 8 -bootclasspath "$sdk:$ANDROID_HOME/build-tools/35.0.0/core-lambda-stubs.jar" -d "$out/classes" "$out/java"/org/pimodem/client/R.java "$out/BuildOrigin.java" src/org/pimodem/client/*.java
jar cf "$out/classes.jar" -C "$out/classes" .
d8 --min-api 31 --lib "$sdk" --output "$out/dex" "$out/classes.jar"
(cd "$out/dex"; zip -q -0 ../base.apk classes.dex)
zipalign -f -p 4 "$out/base.apk" "$out/aligned.apk"
sign="${PI_MODEM_KEYS:-$PWD/../private-signing}"
umask 077
if ! test -f "$sign/modem.p12";then
 test ! -f "$sign/password" || { echo "Chiave mancante, ripristina la copia di sicurezza" >&2; exit 1; }
 mkdir -m 700 -p "$sign"
 openssl rand -hex 32 > "$sign/password"
 keytool -genkeypair -storetype PKCS12 -keystore "$sign/modem.p12" -storepass:file "$sign/password" -alias modem -keyalg RSA -keysize 3072 -validity 10000 -dname "CN=Pi Modem, O=Pi Modem"
fi
apksigner sign --ks "$sign/modem.p12" --ks-pass file:"$sign/password" --out "$PWD/Pi-Modem.apk" "$out/aligned.apk"
apksigner verify --verbose --print-certs Pi-Modem.apk |sed -n "1,11p"
aapt dump badging Pi-Modem.apk |sed -n "1,5p"
