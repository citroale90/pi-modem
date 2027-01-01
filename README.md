# pi-modem

[English](README.en.md) · [Android](android/README.md) · [Configurazione](modem-services/.env.example) · [Licenze](THIRD_PARTY.md)

Console per Raspberry Pi e **SIMCom SIM8200 M44A**. Riunisce stato LTE/5G, storico radio, SMS, telefonia WebRTC e supervisione dei container. Ogni installazione può scegliere i servizi da avviare e da visualizzare. Il client Android usa lo stesso server HTTPS del pannello.

**[Kernel RT `7.3.10wifi-rt`](hardware/kernel/README.md#italiano)** · [Sorgenti completi, immagine e moduli](https://github.com/citroale90/pi-modem/releases/tag/kernel-7.3.10wifi-rt) per Raspberry Pi 5.

**[Apri la demo interattiva](https://citroale90.github.io/pi-modem/)** · [Installazione locale](#prova-il-pannello)

La demo si apre in inglese. Scegli **IT** accanto al tema per passare all’italiano. Esplora le otto sezioni, prova uno speedtest simulato, apri il dettaglio di una sorgente CrowdSec, ferma un container di esempio o rispondi a una chiamata simulata. Azioni e messaggi rimangono nella scheda. La demo non accede al modem, alla rete cellulare o al microfono. Ricaricando la pagina si azzera la simulazione. Il browser conserva lingua, tema e misure simulate delle antenne.

[Apri Affidabilità](https://citroale90.github.io/pi-modem/it.html?lang=it&view=reliability) e confronta la latenza durante le chiamate con quella a riposo. In **Radio e latenza** passa da 24 ore a 7 giorni per vedere come cambia il p95 quando aumentano i campioni. **Watchdog Duo e servizi** mostra anche lo stato di ClamAV e dei permessi ntfy.

Nella [demo della selezione adattiva](https://citroale90.github.io/pi-modem/it.html?lang=it&view=connection) confronta B7, B3 e multibanda con n78. La [guida alle bande](modem-services/ops/README.md#selezione-adattiva-delle-bande) spiega come pesano download, upload e latenza e quando il supervisore ripristina il profilo precedente.

In [Affidabilità](https://citroale90.github.io/pi-modem/it.html?lang=it&view=reliability) trovi il confronto fra i quattro ricevitori sotto carico e la sequenza degli eventi durante una disconnessione. La demo usa dati simulati.

<a href="docs/assets/overview.png">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/dashboard-dark.png">
    <img src="docs/assets/dashboard.png" alt="Pi Modem con segnale LTE e 5G, velocità e sicurezza">
  </picture>
</a>

[Installazione passo per passo](docs/it/GUIDA.md) · [Schermate](docs/it/GUIDA.md#schermate) · [Telefono](docs/assets/telephone.png) · [Mobile](docs/assets/mobile.png) · [App Android](docs/assets/android.png)

La schermata mostra moduli facoltativi con dati di esempio. [Schermata del primo avvio locale](docs/assets/demo.png).

[Affidabilità e Watchdog Duo](modem-services/ops/README.md) · [Desktop](docs/assets/reliability.png) · [Mobile](docs/assets/reliability-mobile.png)

**Android 1.9.2** · [Suoneria, prossimità e diagnostica](docs/it/GUIDA.md#app-android-192) · [Video delle animazioni](docs/assets/android-motion.mp4) · [Tema scuro](docs/assets/android-dark.png) · [Conversazioni](docs/assets/android-thread.png)

**Pannello 3.23.2** · [Novità e aggiornamento](docs/it/GUIDA.md#pannello-3232) · [Release 3.23.2](https://github.com/citroale90/pi-modem/releases/tag/v3.23.2) · [Bande e MIMO](docs/assets/connection.png) · [CAKE e latenza](docs/assets/quality.png) · [Carico dei core](docs/assets/rx.png). I controlli avanzati richiedono l’attivazione esplicita descritta nella [guida](docs/it/GUIDA.md#radio-e-banda).

Prova [SSH locale e VPN nella demo](https://citroale90.github.io/pi-modem/?lang=it&view=connection). Con la [configurazione facoltativa](modem-services/ops/README.md#ssh-locale-durante-le-misure) un accesso SSH dalla LAN può lasciare terminare una misura in corso. Nuove prove e cambi di banda restano in attesa.

**Connessione** mostra la qualità della sessione 5G, lo storico delle celle e il confronto fra i cinque minuti prima e dopo ogni interruzione IPv4 osservata.

[Stato WAN e gestione della banda](docs/it/GUIDA.md#stato-wan-e-gestione-della-banda) · Nel profilo di esempio CAKE regola solo l’upload. La [correzione di autorate](docs/it/GUIDA.md#cake-e-storico) mantiene attiva la regolazione quando cresce lo storico delle velocità.

## Il modem assemblato

In questo montaggio il Raspberry Pi 5 si trova alla base della torre. I distanziali in ottone separano le schede e i cavi coassiali collegano il modem alle antenne sulla piastra superiore.

<p align="center">
  <a href="docs/assets/pi-modem-setup.webp"><img src="docs/assets/pi-modem-setup.webp" width="48%" alt="Vista d’insieme di Pi Modem con le antenne orientabili"></a>
  <a href="docs/assets/pi-modem-detail.webp"><img src="docs/assets/pi-modem-detail.webp" width="48%" alt="Vista frontale delle schede, dei distanziali e dei cavi coassiali"></a>
</p>

**[File 3D e guida di montaggio](hardware/3d/README.md)** · [4 antenne con sigle ANT0–ANT3](hardware/3d/plates/placca_5g_ant0_ant3.stl) · [5 antenne senza sigle](hardware/3d/plates/placca_antenne_5g.stl)

La raccolta include la base per Raspberry Pi 5, i fermagli per i coassiali e la mensola orientabile R3.1 con [guida illustrata e dima A4](hardware/3d/shelf-r3.1/Montaggio-R3.1.pdf).

## Prova il pannello

Per avviare la demo in locale segui questi passaggi.

Servono Linux, Git e Docker con il plugin Compose recente. Il primo avvio scarica le dipendenze e compila il pannello nel container. Puoi provare la demo senza SIM. La configurazione è stata verificata con Docker Compose 5.8.1 su ARM64 tramite il socket compatibile di Podman.

Usa il plugin Compose **5.8.1**, come nei test automatici. Con la 2.38.2 il controllo del file di esempio ha richiesto le credenziali anche per servizi disattivati. In questo caso aggiorna Compose prima di configurare i moduli.

```sh
git clone https://github.com/citroale90/pi-modem.git
cd pi-modem/modem-services
test -e .env || (umask 077 && cp .env.example .env)
docker compose config -q
docker compose up -d
docker compose ps
```

Apri [il pannello locale](http://127.0.0.1:8900) o usa il [tunnel SSH](docs/it/GUIDA.md#accesso-da-un-altro-computer). La demo ascolta su loopback, simula radio, host e rete e conserva i dati in un volume separato. Gli accessi a modem, SMS reali e socket del motore sono disattivati. Se `.env` esiste già, i comandi conservano la tua selezione.

## Scegli i moduli

Tutti i 20 servizi sono in un solo [docker-compose.yml](modem-services/docker-compose.yml). Modifica le righe del tuo [.env](modem-services/.env.example) e applica con **`docker compose up -d`**. Per esempio, cambia `TERMIX=` in `TERMIX=1` per avviare Termix. Per spegnerlo imposta `TERMIX=0` e ripeti il comando.

| Valore in `.env` | Effetto |
| --- | --- |
| `TERMIX=` | Servizio mai configurato. Compose lo ignora ed evita il download. |
| `TERMIX=1` | Avvia o mantiene il servizio. |
| `TERMIX=0` | Porta a zero le istanze, rimuove il container e conserva i volumi. |

**Usa `0` per spegnere un servizio già avviato.** Svuotare la riga lascia il container esistente fuori dalla gestione di Compose. Conserva `COMPOSE_PROFILES=pdm-managed` e i parametri dei moduli configurati. Un servizio impostato a `0` resta nel modello, con eventuali controlli sulle credenziali e sulle immagini. `MODEM_UI` è attivo per impostazione iniziale. Per disattivarlo usa `MODEM_UI=0`.

Per verificare le modifiche prima dell’applicazione usa la sequenza seguente.

```sh
docker compose config -q
docker compose --dry-run up -d
docker compose up -d
docker compose ps
```

Il pannello e il supervisore ricevono la stessa selezione. Compose può ricrearli quando cambi i servizi. Controlla il piano prima di disattivare rete, DNS, accesso VPN, proxy o un servizio da cui dipendono altri container. I dati scritti solo all’interno di un container si perdono quando viene rimosso.

| Interruttori | Prerequisiti e comportamento |
| --- | --- |
| `MODEM_UI` | Demo iniziale. Imposta `PDM_DBUS=/run/dbus/system_bus_socket` per usare il modem reale con ModemManager. |
| `SMS` | Imposta `PDM_QMI` sul dispositivo corretto. Il raccoglitore conserva gli SMS sul modem se `PDM_SMS_PURGE=false`. |
| `TELEPHONE` | SIM8200 M44A predisposto per voce, ADB autorizzato, audio e proxy per `/telefono/`. |
| `CADDY` | [Proxy locale](http://127.0.0.1:8899) con instradamento telefonico quando `TELEPHONE=1`. Per HTTPS segui [Android](android/README.md). |
| `CROWDSEC`, `FIREWALL` | [Protezione web e firewall](modem-services/crowdsec/README.md) con identità separate. Caddy include il modulo di default. Il filtro si attiva nei siti configurati. |
| `SELF_HEALING`, `AUTOHEAL` | Servizi indipendenti. Controlla `PDM_SOCKET`. Riparazioni e adesione ad Autoheal richiedono un consenso separato. |
| `ROUTER` | DHCP e NAT su LAN dedicata. Leggi i requisiti sotto prima della conferma. |
| `DDNS` | Richiede `local/ddns.json` con dati privati. |
| `AUTHENTIK`, `AUTHENTIK_DATABASE`, `AUTHENTIK_WORKER` | PostgreSQL e worker seguono Authentik salvo valori espliciti. Servono due segreti distinti. |
| `NETBIRD`, `NETBIRD_DASHBOARD` | La dashboard segue il server. Prepara dominio, OIDC e `local/netbird.yaml`. |
| `NETBIRD_RELAY`, `NETBIRD_PROXY` | Richiedono configurazione NetBird, certificati e segreti propri. |
| `VAULTWARDEN` | Registrazioni chiuse in partenza. |
| `TERMIX`, `MOONLIGHT` | Console e streaming indipendenti, porte e credenziali dedicate. |

## Personalizza un servizio una sola volta

Per limitare l’accesso al motore puoi attivare il [filtro per servizio](modem-services/ops/README.md#filtro-dei-socket). Usa il catalogo esistente e socket Unix distinti. La configurazione di base resta invariata. Le istruzioni seguenti descrivono l’accesso diretto, che conferisce ampi privilegi.

[Init per Caddy](modem-services/ops/README.md#caddy-e-init) · [Filtro syslog per Podman](modem-services/ops/README.md#podman-e-syslog)

Per gestire i container dal pannello imposta `PDM_UI_SOCKET` sul socket del motore. Ad esempio `PDM_UI_SOCKET=/run/podman/podman.sock`. Configura `PDM_SOCKET` separatamente per il supervisore e Autoheal. Per cambiare nome a Termix usa `PDM_NAME_TERMIX=terminale` in `.env`. Compose, schermata e controlli useranno il nuovo nome. Le altre chiavi `PDM_NAME_*` sono elencate nella sezione `x-catalog` del Compose.

Per personalizzare permessi, titoli o sonde copia [config/services.env](modem-services/config/services.env) in `local/services.env`, imposta `PDM_SERVICES_FILE=./local/services.env` e incrementa `PDM_CATALOG_REV` dopo ogni modifica. Il nome di un container gestito è definito da Compose. Per un servizio esterno aggiungi una riga come questa.

```dotenv
SVC_MEDIA=media-server|view,external,diag|healthy|media|Multimedia|casa
```

Il file è letto come dati. I sei campi sono nome, permessi, sonda, identificativo, titolo e gruppo. Usa solo dati privi di segreti e rendi il file leggibile dai container.

- `view` mostra la riga, `diag` abilita la diagnostica, `critical` la evidenzia, `external` include servizi esterni e `hidden` è riservato alla supervisione.
- `healthy` richiede un healthcheck interno, `running` verifica il processo e `off` disattiva la sonda. Le sonde aggiuntive si definiscono in [checks.conf](modem-services/services/self-healing/docker/config/checks.conf).
- `action` e `restart` richiedono `PDM_ACTIONS=true`. Questa opzione abilita anche i comandi manuali sul modem. SMS e telefono hanno comandi propri.
- `heal` autorizza i tentativi del supervisore con `PDM_HEAL_ACTIONS=true`. `protected` protegge dai riavvii del supervisore. Autoheal segue separatamente le etichette `pdm.autoheal`, disattivate in partenza.

Per modifiche a porte, immagini o volumi puoi usare un override Compose locale. Se cambia il protocollo di un servizio con API specifiche occorre adeguare il suo adattatore.

## Collegamenti e sicurezza operativa

- **Il pannello è amministrativo e privo di login integrato.** Tienilo su una rete fidata, con accessi limitati. Non pubblicare pannello, socket, ADB o API telefoniche su Internet. Il socket può controllare l’intero host anche quando la pagina mostra solo letture. La telefonia richiede l’accesso a `/dev`. Rivedi sempre i mount e i permessi dei moduli che attivi.
- Per Android e microfono usa un’origine HTTPS attendibile sulla LAN o VPN. Dalla versione 1.4.0 puoi scegliere il dominio in **Impostazioni → Dominio del server**. Segui [la guida del client](android/README.md). Il modem resta specifico per la voce. Il codice controlla USB `1e0e:9001`, identità del dispositivo, canali QMI, ADB e percorsi audio disponibili. Il progetto presuppone che il modem sia già predisposto per la telefonia.
- Gli esempi per [DDNS](modem-services/examples/ddns.json) e [NetBird](modem-services/examples/netbird.yaml) vanno completati in `local/`. Consulta i riferimenti [deSEC per ddns-updater](https://github.com/qdm12/ddns-updater/blob/master/docs/desec.md) e [configurazione NetBird](https://docs.netbird.io/selfhosted/maintenance/configuration-files). Verifica issuer, client, routing HTTP/gRPC, credenziali e porte UDP della tua installazione. NetBird lega STUN al loopback finché non imposti `PDM_STUN_BIND`. Relay pubblica anche UDP 443 e 3480. Per relay e sharing servono `cert.pem` e `key.pem` rispettivamente in `local/relay/` e `local/sharing/`.
- Per [CrowdSec](https://docs.crowdsec.net/u/getting_started/installation/docker/) controlla i log Caddy e registra il bouncer prima di inserire la chiave. Il router richiede `PDM_LAN`, `PDM_LAN_CIDR` con il primo indirizzo utile già presente, inoltro IPv4 attivo e una LAN senza altro DHCP. Solo dopo imposta `PDM_ROUTER_CONFIRM=yes`. Non usare l’interfaccia di gestione come LAN di prova.
- Le soglie in `.env` regolano campionamento, conferme, limite di riparazioni e attese. Il supervisore interroga servizi esterni per verificare l’uscita Internet. Puoi impostare `PDM_EGRESS`. La versione portabile lascia disattivati i ripristini della radio e il riavvio dell’host. Speedtest è opzionale in fase di build con `PDM_SPEEDTEST=true`.

## Verifiche e trasferimento

`docker compose logs --tail 50 modem-ui` mostra gli ultimi log. `docker compose down` ferma il progetto conservando i volumi. Evita `-v` se vuoi mantenere i dati. Per aggiornare le immagini compilate localmente usa `docker compose up -d --build` dopo aver controllato il piano.

Per i test di sviluppo servono Python 3.11 o successivo, PyYAML e awk. Da `modem-services` esegui `python3 -B -m unittest discover -s tests`. I test di rendering usano il client Compose, quando disponibile. Mantieni privati `.env`, `local/`, chiavi Android e backup dei volumi. [Guida e migrazione](docs/it/GUIDA.md).

Codice distribuito con [GNU GPL v3](LICENSE).

Per verificare le interfacce con dati simulati, installa Playwright e Chrome ed esegui con Node.js `node android/tests/matrix.cjs` e `node modem-services/tests/dashboard.cjs`. Il secondo comando verifica i profili demo, completo e parziale del pannello.

## Monitoraggio della sicurezza

La guida [CrowdSec e self-healing](modem-services/crowdsec/README.md) descrive recupero automatico, aggiornamento delle regole, notifiche e rapporto in sola lettura. Su Android 1.9.2 apri **Impostazioni → Sicurezza**. Sul web apri **Sicurezza**.

[Controlli locali, scansioni pianificate e consegna delle notifiche](modem-services/ops/README.md#controlli-locali) sono facoltativi. Le autorizzazioni e le destinazioni restano nella directory privata `local/`.
