# Pi Modem per Android

[English](README.en.md) · [Guida del server](../docs/it/GUIDA.md)

Il client include la schermata mobile, audio WebRTC, comandi chiamata, rubrica, avvisi in primo piano e SMS. Il servizio di ascolto e la WebView usano l’unico host HTTPS configurato. La WebView limita le richieste ai percorsi previsti su quell’origine.

## Chiamate nella versione 1.9.2

La versione 1.9.2 usa il codice 192. Per aggiornare un telefono apri **Avvisi → Controlla aggiornamenti** e conferma l’installazione. Se gli avvisi sono disattivati, usa **Rubrica → Aggiornamenti**. Prepara prima il pacchetto sul tuo server seguendo la [procedura di compilazione](#compilazione).

**Avvisi → Prova suoneria · 8 secondi** usa lo stesso canale e lo stesso metodo di invio delle chiamate. Il servizio di ascolto mantiene la propria notifica silenziosa. Android gestisce volume, vibrazione e Non disturbare. Durante le fasce silenziose del Pi la prova resta sospesa.

Con la capsula selezionata, avvicina il telefono al viso. Se il sensore rileva la vicinanza ma lo schermo resta acceso, dopo 350 ms l’app oscura la propria finestra e blocca i tocchi. Allontana il telefono o tieni premuta la protezione per rivedere i comandi. Il cambio di configurazione dello schermo riattiva il rilevamento. Senza eventi dal sensore la protezione alternativa non può intervenire.

In **Avvisi → Diagnostica chiamate** trovi l’ultimo avviso in arrivo, l’ultima conversazione locale e l’ultima prova. I riepiloghi restano sul telefono e si sovrascrivono per tipo. Sono esclusi contatti, numeri e audio. «Notifica inviata» indica che l’app ha inoltrato la richiesta ad Android. Verifica il suono sul dispositivo.

## Interfaccia

Apri **Impostazioni → Affidabilità** per vedere la disponibilità WAN, i dati di alimentazione e gli stati di Watchdog Duo nelle ultime 24 ore, 7 o 30 giorni. È una vista in sola lettura. Richiede il [servizio aggiornato](../modem-services/ops/README.md).

[Guarda le animazioni con dati dimostrativi](../docs/assets/android-motion.mp4)

La selezione scorre fra le schede. Le righe entrano in sequenza, i tasti reagiscono al tocco e la chiamata in arrivo ha un indicatore animato. Con movimento ridotto le transizioni vengono disattivate. Il tema segue il dispositivo.

Per controllare animazioni, cambi rapidi di scheda e movimento ridotto, esegui `node android/tests/motion.cjs`. Con `GALLERY=1` il test rigenera le sei immagini della WebView in Chrome.

Chiamate, SMS, Rubrica e Tastierino condividono il tema del pannello. Con testo ingrandito il comando in alto può ridursi alla sola icona, conservando il nome accessibile. Quando lo spazio non basta, la barra inferiore si dispone su due righe.

Per aggiornare un’installazione di `org.pimodem.client` conserva la chiave di firma originale. Un identificativo diverso crea una seconda app. I test grafici richiedono Node.js, Playwright e Chrome. Esegui `node android/tests/matrix.cjs` per simulare le schermate con dati di esempio senza collegarti al modem.

## Dominio sul telefono

Dalla versione 1.4.0 apri **Impostazioni → Dominio del server**. Inserisci il nome DNS, ad esempio `modem.example.org`, e tocca **Salva**. Usa solo il nome del server che amministri. L’app usa HTTPS sulla porta 443 e richiede un certificato attendibile. Puoi riaprire la finestra toccando lo stato in alto a sinistra anche se il server precedente è irraggiungibile.

Il dominio salvato sul dispositivo prevale sul valore iniziale dell’APK. Il cambio viene bloccato durante una chiamata o un invio SMS in primo piano. Riattiva gli avvisi e seleziona di nuovo i contatti sul nuovo server. I dati già salvati sul vecchio Pi rimangono lì. Cambiare dominio sul telefono non configura DNS, certificati o proxy sul server.

[Primo avvio su Android 16](../docs/assets/setup.png)

### Schermate

Anteprime della WebView in Chrome con contatti e messaggi di esempio.

| [Chiamate](../docs/assets/android.png) | [Rubrica](../docs/assets/android-book.png) |
| :---: | :---: |
| <a href="../docs/assets/android.png"><img src="../docs/assets/android.png" width="300" alt="Chiamate"></a> | <a href="../docs/assets/android-book.png"><img src="../docs/assets/android-book.png" width="300" alt="Rubrica"></a> |
| [SMS su Android](../docs/assets/android-sms.png) | [Tastierino](../docs/assets/android-keys.png) |
| <a href="../docs/assets/android-sms.png"><img src="../docs/assets/android-sms.png" width="300" alt="SMS su Android"></a> | <a href="../docs/assets/android-keys.png"><img src="../docs/assets/android-keys.png" width="300" alt="Tastierino"></a> |

| Conversazione SMS | Tema scuro |
| :---: | :---: |
| <a href="../docs/assets/android-thread.png"><img src="../docs/assets/android-thread.png" width="300" alt="Conversazione SMS"></a> | <a href="../docs/assets/android-dark.png"><img src="../docs/assets/android-dark.png" width="300" alt="Tema scuro"></a> |


## Server

1. Configura `modem-services/.env` con `MODEM_UI=1`, `TELEPHONE=1`, `SMS=1`, `PDM_DBUS=/run/dbus/system_bus_socket`, `PDM_QMI=/dev/cdc-wdm0` (verifica il percorso), `PDM_HOST=modem.example.org` e `PDM_PREFIX=+39`. Sostituisci il dominio con il nome DNS privato del tuo server. Usa lettere minuscole, senza schema, porta o percorso. Il client richiede HTTPS sulla porta 443.
2. Usa un certificato valido e attendibile sul telefono. Limita la raggiungibilità del server alla LAN o VPN fidata. Un proxy HTTPS già disponibile può instradare `/telefono/*` verso il servizio su loopback 5000 rimuovendo il prefisso e il resto delle richieste verso il pannello su loopback 8900. Mantieni l’host originale e il WebSocket.
3. Per usare il Caddy incluso al posto di un proxy preesistente, prepara `local/tls/cert.pem` con la catena completa e `local/tls/key.pem` con la chiave privata leggibile dal solo servizio. Da `modem-services` copia [Caddyfile](../modem-services/examples/Caddyfile) in `local/Caddyfile`. Imposta `CADDY=1`, `PDM_TLS_DIR=./local/tls`, `PDM_CADDYFILE=./local/Caddyfile` e `PDM_TLS_BIND` sull’IP privato del server. Il gestore dei certificati deve rinnovarli e ricaricare Caddy.
4. Per collegamenti che richiedono STUN imposta `PDM_STUN_PORT` sulla porta del servizio disponibile allo stesso nome DNS, ad esempio 3480 con il relay dedicato. Se il valore resta vuoto i client usano i candidati locali. Verifica la raggiungibilità diretta fra telefono e Pi per l’audio.

## Compilazione

Servono JDK 17, Android SDK con API 36 e Build Tools 35.0.0, Bash, OpenSSL e zip. Imposta `JAVA_HOME` e `ANDROID_HOME`. Dalla radice del progetto esegui il comando seguente.

```sh
./android/build.sh
```

Lo script legge `PDM_HOST`, `PDM_PREFIX`, `PDM_STUN_PORT` e `TZ` come assegnazioni semplici nel file del server, senza virgolette. Le variabili esportate hanno precedenza. Puoi usare `PDM_ENV_FILE` con un percorso assoluto. Il dominio è modificabile nell’app. Per compilare senza includere alcun dominio usa `PDM_HOST=localhost ./android/build.sh`. Anche senza file di configurazione l’app chiede il dominio al primo avvio. Il prefisso, la porta STUN e il fuso orario richiedono una nuova compilazione. Per il fuso puoi anche esportare `TZ_FOR_MODEM`.

L’APK per Android 12 o successivi viene scritto in `android/Pi-Modem.apk`. Alla prima esecuzione viene generata una firma in `private-signing/`, personalizzabile con `PI_MODEM_KEYS`. Proteggi e salva separatamente chiave e password per poter firmare gli aggiornamenti. L’identificatore `org.pimodem.client` permette un’installazione separata. Il progetto non contiene APK o chiavi di produzione.

Per rendere disponibile il download sul tuo server, dopo la compilazione imposta `PDM_APK=../android/Pi-Modem.apk` nel file `modem-services/.env`. Copia il pacchetto nel percorso indicato se compili su un altro computer. Da `modem-services` esegui i comandi seguenti a linea libera. Il pannello resterà brevemente indisponibile.

```sh
docker compose config -q
docker compose up -d --build --force-recreate --no-deps modem-ui
```

Controlla che `GET /api/android/version` riporti `1.9.2` e `192`. Scarica `/download/pi-modem.apk` dal tuo server e confronta il suo SHA-256 con quello del pacchetto compilato. L’endpoint della versione indica la versione prevista dal pannello anche se il pacchetto manca. Senza APK montato il download restituisce HTTP 404.

## Prova

Apri il pannello dal telefono, verifica il certificato e prova microfono e collegamento dalla pagina Telefono. Abilita le notifiche nell’app solo se vuoi ricevere chiamate e avvisi a schermo spento. Controlla separatamente chiamate in ingresso e uscita, audio nei due sensi e messaggi usando una SIM autorizzata. La compilazione e i test del filtro chiamate non coprono l’hardware né la consegna degli avvisi sul dispositivo.

## Monitoraggio della sicurezza

La guida [CrowdSec e self-healing](../modem-services/crowdsec/README.md) descrive recupero automatico, aggiornamento delle regole, notifiche e rapporto in sola lettura. Su Android 1.8 apri **Impostazioni → Sicurezza**. Sul web apri **Sicurezza**.
