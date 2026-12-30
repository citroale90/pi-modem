# Pi Modem for Android

[Italiano](README.md) · [Server guide](../docs/en/GUIDE.md) · [Screenshots](../docs/en/GUIDE.md#android-app-192)

The Android 12+ app uses your Pi’s HTTPS server for WebRTC calls, SMS, contacts and the dashboard. The interface uses Italian labels. GitHub hosts the source code. You control the APK, signing key and update server.

## Calls in 1.9.2

- **Avvisi → Prova suoneria · 8 secondi** sends a local test through the same channel and notification mechanism as an incoming call. The background listener keeps a separate silent notification. The test respects the Pi’s quiet hours. Android controls ringtone volume, vibration and Do Not Disturb.
- During an earpiece call, bring the phone near your face. If the sensor reports proximity and the screen stays on for 350 ms, the app darkens its own window and blocks touches. Move the phone away or long-press the shield to restore controls. The app checks the sensor again when display configuration changes. The fallback needs sensor events.
- **Avvisi → Diagnostica chiamate** shows the last incoming alert, local conversation and test. Each summary replaces the previous entry of its kind. These summaries stay on the phone and exclude contacts, numbers and audio. “Notifica inviata” confirms that the app submitted a notification request. Check actual playback on the device.

## Connect to your server

Use a private DNS name with a certificate trusted by the phone, on HTTPS port 443. Limit access to a trusted LAN or VPN. Follow the [server guide](../docs/en/GUIDE.md) to enable telephony and SMS. The proxy must forward WebSocket traffic, strip the `/telefono/` prefix for the voice service on port 5000 and forward the remaining requests to the dashboard on port 8900.

Open **Impostazioni → Dominio del server** to enter a DNS name such as `modem.example.org`. Omit the scheme, path and port. The saved name takes precedence over the APK default. After changing servers, enable alerts and select contacts again. The old server retains its data.

## Build and install

Use JDK 17, Android SDK 36, Build Tools 35.0.0, Bash, OpenSSL and zip. Set `JAVA_HOME` and `ANDROID_HOME`. Run the following from the repository root.

```sh
./android/build.sh
```

The build reads `PDM_HOST`, `PDM_PREFIX`, `PDM_STUN_PORT` and `TZ` from `modem-services/.env` as unquoted assignments. Use `PDM_ENV_FILE` for another file. Exported values take precedence. Use `TZ_FOR_MODEM` to override the time zone. To prompt for the hostname at first launch, run `PDM_HOST=localhost ./android/build.sh`.

The first build creates a signing key and password in `private-signing/` unless you specify a directory with `PI_MODEM_KEYS`. Keep both files backed up privately. An in-place update needs the same signing key and application ID as the installed app. This source builds `org.pimodem.client`.

To offer the APK through your own server, set `PDM_APK=../android/Pi-Modem.apk` in `modem-services/.env`. Copy the APK there if you build on another computer. From `modem-services`, run the following when the phone line is idle. The dashboard will be briefly unavailable.

```sh
docker compose config -q
docker compose up -d --build --force-recreate --no-deps modem-ui
```

Check that `GET /api/android/version` reports version `1.9.2` and code `192`. Download `/download/pi-modem.apk` from your own server and compare its SHA-256 with the build output. The version endpoint reports the expected version even if the package is missing. Without a mounted APK the download returns HTTP 404.

On the phone, select **Avvisi → Controlla aggiornamenti** or **Rubrica → Aggiornamenti** and confirm installation. Check the ringtone, incoming and outgoing calls, two-way audio, switching to speaker and screen behavior on the actual device.

## Tests

From the repository root, run `node android/tests/matrix.cjs` and `node android/tests/motion.cjs` with Playwright and Chrome. These tests use sample data. They cover layout and motion. Actual audio playback and proximity behavior require a phone.
