# Pi Modem per Android

Il client include la schermata mobile, audio WebRTC, comandi chiamata, rubrica, avvisi in primo piano e SMS. Il servizio di ascolto e la WebView usano l’unico host HTTPS configurato. La WebView limita le richieste ai percorsi previsti su quell’origine.

## Server

1. Configura `modem-services/.env` con `PDM_PROFILES=voice,sms`, `PDM_HOST=modem.example.org` e `PDM_PREFIX=+39`. Sostituisci il dominio con il nome DNS privato del tuo server. Usa lettere minuscole, senza schema, porta o percorso. Il client richiede HTTPS sulla porta 443.
2. Usa un certificato valido e attendibile sul telefono. Limita la raggiungibilità del server alla LAN o VPN fidata. Un proxy HTTPS già disponibile può instradare `/telefono/*` verso il servizio su loopback 5000 rimuovendo il prefisso e il resto delle richieste verso il pannello su loopback 8900. Mantieni l’host originale e il WebSocket.
3. Per usare il Caddy incluso al posto di un proxy preesistente, prepara `local/tls/cert.pem` con la catena completa e `local/tls/key.pem` con la chiave privata leggibile dal solo servizio. Da `modem-services` copia [Caddyfile](../modem-services/examples/Caddyfile) in `local/Caddyfile` e [override.tls.yaml](../modem-services/examples/override.tls.yaml) in `local/override.yaml`. Integra le impostazioni se hai già un override. Imposta `PDM_CADDYFILE=./local/Caddyfile` e `PDM_TLS_BIND` sull’IP privato del server. Il gestore dei certificati deve rinnovarli e ricaricare Caddy.
4. Per collegamenti che richiedono STUN imposta `PDM_STUN_PORT` sulla porta del servizio disponibile allo stesso nome DNS, ad esempio 3480 con il relay dedicato. Se il valore resta vuoto i client usano i candidati locali. Verifica la raggiungibilità diretta fra telefono e Pi per l’audio.

## Compilazione

Servono JDK 17, Android SDK con API 36 e Build Tools 35.0.0, Bash, OpenSSL e zip. Imposta `JAVA_HOME` e `ANDROID_HOME`. Dalla radice del progetto esegui il comando seguente.

```sh
./android/build.sh
```

Lo script legge solo `PDM_HOST`, `PDM_PREFIX` e `PDM_STUN_PORT` come assegnazioni semplici nel file del server, senza virgolette. Le variabili esportate hanno precedenza. Puoi usare `PDM_ENV_FILE` con un percorso assoluto. Dopo una modifica ricompila e reinstalla il client.

L’APK per Android 12 o successivi viene scritto in `android/Pi-Modem.apk`. Alla prima esecuzione viene generata una firma in `private-signing/`, personalizzabile con `PI_MODEM_KEYS`. Proteggi e salva separatamente chiave e password per poter firmare gli aggiornamenti. L’identificatore `org.pimodem.client` permette un’installazione separata. Il progetto non contiene APK o chiavi di produzione.

Per rendere disponibile il download sul tuo server, dopo la compilazione seleziona `apk` insieme agli altri profili desiderati, valida con `./stack config` e applica con `./stack up`. Per gli aggiornamenti allinea codice e versione nel manifesto Android e in `/api/android/version`.

## Prova

Apri il pannello dal telefono, verifica il certificato e prova microfono e collegamento dalla pagina Telefono. Abilita le notifiche nell’app solo se vuoi ricevere chiamate e avvisi a schermo spento. Controlla separatamente chiamate in ingresso e uscita, audio nei due sensi e messaggi usando una SIM autorizzata. La compilazione e i test del filtro chiamate non coprono l’hardware né la consegna degli avvisi sul dispositivo.
