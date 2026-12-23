# pi-modem

[English](README.en.md) · [Android](android/README.md) · [Configurazione](modem-services/.env.example) · [Licenze](THIRD_PARTY.md)

Console per Raspberry Pi e **SIMCom SIM8200 M44A**. Riunisce stato LTE/5G, storico radio, SMS, telefonia WebRTC e supervisione dei container. Ogni installazione può scegliere i servizi da avviare e da visualizzare. Il client Android usa lo stesso server HTTPS del pannello.

[![Pannello pi-modem con radio LTE e 5G e protezione della rete](docs/assets/dashboard.png)](docs/assets/overview.png)

[Installazione passo per passo](docs/it/GUIDA.md) · [Schermate](docs/it/GUIDA.md#schermate) · [Telefono](docs/assets/telephone.png) · [App Android](docs/assets/android.png)

La schermata mostra moduli facoltativi con dati di esempio. [Al primo avvio](docs/assets/demo.png) la demo mostra solo Panoramica, Connessione e Diagnostica.

## Prova il pannello

Usa un host Linux con Git, Docker con Compose e supporto JSON, Python 3.8 o successivo, `awk` e gli strumenti di base della shell. Per la demo basta l’accesso al registro delle immagini e ai pacchetti durante la compilazione. Il modem può restare scollegato.

```sh
git clone https://github.com/citroale90/pi-modem.git
cd pi-modem/modem-services
./stack init
./stack config
./stack up
```

Apri [il pannello locale](http://127.0.0.1:8900). Da un altro computer usa il [tunnel SSH](docs/it/GUIDA.md#accesso-da-un-altro-computer) se consentito sul Pi. La demo simula radio, host e rete. Il pannello ascolta su loopback, usa un volume dedicato e lascia scollegati dispositivi, D-Bus e socket del motore.

`./stack init` crea `.env` privato e conserva i valori esistenti. `./stack doctor` verifica i prerequisiti dei profili senza avviarli. Il pannello e le attività periodiche girano nei container. Con Podman e un provider Compose compatibile puoi usare `PDM_ENGINE=podman ./stack config`. Verifica il percorso di `PDM_SOCKET` prima di attivare la gestione.

`./stack ps` mostra lo stato. `./stack logs` legge gli ultimi log. `./stack down` arresta il progetto selezionato e conserva i volumi. Per spegnere i servizi esclusi usa `./stack plan` e poi `./stack apply`. Evita di sovrapporre due installazioni che usano lo stesso modem, le stesse porte o lo stesso socket.

## Scegli i moduli

Imposta `COMPOSE_PROFILES` in [modem-services/.env](modem-services/.env.example) con nomi separati da virgola, senza spazi. Puoi provare un insieme diverso passando i nomi come argomenti. Gli argomenti sostituiscono la selezione del file per quel comando.

```dotenv
COMPOSE_PROFILES=modem,sms,voice,management,recovery
PDM_HOST=modem.example.org
PDM_WWAN=wwan0
PDM_QMI=/dev/cdc-wdm0
PDM_PREFIX=+39
PDM_ACTIONS=false
PDM_HEAL_ACTIONS=false
```

```sh
./stack config
./stack list
./stack catalog
./stack list voice sms
./stack catalog full
```

Tutti i 20 servizi sono in [docker-compose.yml](modem-services/docker-compose.yml). Il primo nome in ogni elenco `profiles` identifica il servizio singolo. Gli altri sono gruppi o dipendenze. Con `docker compose config --services` puoi vedere quali servizi selezionano i [profili nativi](https://docs.docker.com/compose/how-tos/profiles/).

Per esempio, aggiungi `terminal` all’elenco sopra per attivare Termix. Rimuovilo per spegnerlo. Puoi scegliere `self-healing` senza Autoheal oppure `recovery` per entrambi. Se usi `full`, sostituiscilo con la lista esplicita di [.env.example](modem-services/.env.example) prima di escludere singoli servizi.

```sh
./stack plan
./stack apply
```

`plan` mostra gli avvii e gli arresti previsti. `apply` legge la selezione salvata, aggiorna i servizi scelti e arresta quelli esclusi del progetto senza cancellare i volumi. Compose può ricreare i container con configurazione cambiata. `up` lascia in funzione i servizi rimossi dalla selezione.

**Avvia tramite `./stack`** per validare i segreti dei soli moduli selezionati, sincronizzare il catalogo con il supervisore e assegnare al pannello gli accessi previsti da `x-pdm-ui`. Lo script passa queste opzioni in memoria al motore. Con il solo `docker compose up` i servizi seguono i profili ma il pannello resta in modalità simulata, senza accesso a hardware e socket.

| Profilo | Cosa aggiunge | Prerequisiti e comportamento |
| --- | --- | --- |
| `demo` | Solo modem-ui | Selezione iniziale `COMPOSE_PROFILES=demo` |
| `modem` / `qmi` | Lettura reale / dispositivo QMI | ModemManager già funzionante sul sistema, bus di sistema e driver USB. QMI include modem |
| `sms` | sms-service | Include QMI. Archivia su volume e lascia i messaggi sul modem se `PDM_SMS_PURGE=false` |
| `voice` | telephone-service | Include modem e proxy. Richiede il SIM8200 previsto, ADB autorizzato e audio compatibile |
| `apk` | Download dell’APK locale | Include voice e sms. Prima compila [Android](android/README.md) |
| `management` | Pagina container | Richiede il socket Docker o compatibile |
| `recovery` | self-healing e autoheal | Include management. Le riparazioni sono disattivate inizialmente |
| `router` | eth-server, DHCP e NAT | Interfaccia LAN dedicata già configurata e conferma esplicita |
| `proxy` | Caddy | Accetta connessioni su [loopback](http://127.0.0.1:8899), instrada anche `/telefono/` |
| `security` / `firewall` | CrowdSec / bouncer | Security include proxy e management. Firewall richiede la chiave e può modificare il firewall host |
| `ddns` | ddns-updater | Richiede il file privato `local/ddns.json` |
| `identity` | Authentik server, worker e PostgreSQL | Due segreti distinti, configurazione iniziale dell’identità |
| `vpn` | NetBird server e dashboard | Richiede dominio, OIDC e `local/netbird.yaml` |
| `relay` / `sharing` | NetBird relay / reverse proxy | Includono vpn. Richiedono certificati e segreti propri |
| `vault` | Vaultwarden | Registrazioni chiuse per impostazione iniziale |
| `terminal` / `stream` | Termix / Moonlight Web | Configurazione e credenziali separate, porte nel Compose |
| `full` | Tutti i 20 servizi | Include router e firewall. Il download APK rimane facoltativo |

## Personalizza un servizio una sola volta

La tabella in [config/services.env](modem-services/config/services.env) è condivisa da Compose, pagina modem e supervisore. Per conservare le modifiche locali al di fuori della cronologia, esegui una sola volta questi comandi da `modem-services`.

```sh
mkdir -p local
cp config/services.env local/services.env
```

Il file locale ha precedenza. Per cambiare il nome di un container sostituisci la sua riga. Per osservare un servizio esterno aggiungi una riga nuova.

```dotenv
SVC_VAULTWARDEN=archivio|view,diag|running|vaultwarden|Archivio|stack
SVC_MEDIA=media-server|view,external,diag|healthy|media|Multimedia|casa
```

La chiave identifica il ruolo stabile. Gli underscore diventano trattini. I sei campi sono nome del container, permessi, tipo di sonda, identificativo del controllo, titolo e gruppo. Il file viene letto come dati, senza eseguirlo. Usa una riga per ruolo, senza virgolette o segreti.

- `view` abilita la riga, `diag` la diagnostica, `critical` la evidenzia e `external` osserva anche un container esterno ai profili. `hidden` è per la sola supervisione.
- `healthy` richiede un healthcheck interno, `running` controlla il processo e `off` esclude la sonda. Il gruppo finale è descrittivo. I gruppi di ripristino delle sonde aggiuntive si definiscono in [checks.conf](modem-services/services/self-healing/docker/config/checks.conf).
- `action` abilita avvio e arresto manuali e `restart` il riavvio manuale, entrambi subordinati a `PDM_ACTIONS=true`. Questa opzione abilita anche i comandi manuali sul modem. SMS e telefono hanno profili e comandi propri.
- `heal` rende il servizio idoneo ai tentativi del supervisore se `PDM_HEAL_ACTIONS=true`. `protected` protegge dai riavvii del supervisore. Per la sola osservazione ometti `heal`, `action` e `restart`. Autoheal segue separatamente le etichette `pdm.autoheal`, disattivate in partenza.

Verifica con `./stack catalog` e `./stack config`, poi applica con `./stack up` in una finestra di manutenzione. La modifica del catalogo aggiorna la revisione passata ai container che lo leggono. Rinominare un container gestito può ricrearlo. Per cambiare immagine, porte o volumi usa `local/override.yaml`, caricato quando selezioni almeno un profilo diverso da demo. Se cambia il protocollo di un servizio con API specifiche occorre adeguare il suo adattatore.

## Collegamenti e sicurezza operativa

- **Il pannello è amministrativo e privo di login integrato.** Tienilo su una rete fidata, con accessi limitati. Non pubblicare pannello, socket, ADB o API telefoniche su Internet. Il socket può controllare l’intero host anche quando la pagina mostra solo letture. Il profilo voce richiede l’accesso a `/dev`. Rivedi sempre i mount e i permessi dei moduli che attivi.
- Per Android e microfono usa un’origine HTTPS attendibile sulla LAN o VPN. Dalla versione 1.4.0 puoi scegliere il dominio in **Impostazioni → Dominio del server**. Segui [la guida del client](android/README.md). Il modem resta specifico per la voce. Il codice controlla USB `1e0e:9001`, identità del dispositivo, canali QMI, ADB e percorsi audio disponibili. Il progetto presuppone che il modem sia già predisposto per la telefonia.
- Gli esempi per [DDNS](modem-services/examples/ddns.json) e [NetBird](modem-services/examples/netbird.yaml) vanno completati in `local/`. Consulta i riferimenti [deSEC per ddns-updater](https://github.com/qdm12/ddns-updater/blob/master/docs/desec.md) e [configurazione NetBird](https://docs.netbird.io/selfhosted/maintenance/configuration-files). Verifica issuer, client, routing HTTP/gRPC, credenziali e porte UDP della tua installazione. Il profilo vpn lega STUN al loopback finché non imposti `PDM_STUN_BIND`. Relay pubblica anche UDP 443 e 3480. Per relay e sharing servono `cert.pem` e `key.pem` rispettivamente in `local/relay/` e `local/sharing/`.
- Per [CrowdSec](https://docs.crowdsec.net/u/getting_started/installation/docker/) controlla i log Caddy e registra il bouncer prima di inserire la chiave. Il router richiede `PDM_LAN`, `PDM_LAN_CIDR` con il primo indirizzo utile già presente, inoltro IPv4 attivo e una LAN senza altro DHCP. Solo dopo imposta `PDM_ROUTER_CONFIRM=yes`. Non usare l’interfaccia di gestione come LAN di prova.
- Le soglie in `.env` regolano campionamento, conferme, limite di riparazioni e attese. Il profilo recovery interroga servizi esterni per verificare l’uscita Internet. Puoi impostare `PDM_EGRESS`. La versione portabile lascia disattivati i ripristini della radio e il riavvio dell’host. Speedtest è opzionale in fase di build con `PDM_SPEEDTEST=true`.

## Verifiche e trasferimento

Da `modem-services`, `python3 -B -m unittest discover -s tests` verifica i profili, una sostituzione di servizio, i dati non validi e il piano di rete senza accedere a un modem. Per validare il proprio insieme usa `./stack config`. La configurazione completa richiede i valori privati indicati in `.env.example`.

Conserva separatamente `.env`, `local/`, le chiavi Android e un backup coerente dei volumi. Su un altro host verifica percorsi dei dispositivi, rete, driver, accesso D-Bus e socket prima di ripristinare lo stato. Per installazioni riproducibili fissa le versioni delle immagini dopo averle verificate sulla tua architettura.

Codice distribuito con [GNU GPL v3](LICENSE).
