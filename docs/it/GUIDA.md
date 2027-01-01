# Installare pi-modem

[Progetto e servizi](../../README.md) · [Android](../../android/README.md) · [English](../en/GUIDE.md)

**[Kernel RT `7.3.10wifi-rt`](../../hardware/kernel/README.md#italiano)** · [Sorgenti completi, immagine e moduli](https://github.com/citroale90/pi-modem/releases/tag/kernel-7.3.10wifi-rt) per Raspberry Pi 5. Il kernel è facoltativo per la demo.

## 1. Avvia la demo

Usa Linux a 64 bit, Git e Docker con Compose recente. Verifica prima `docker info` e `docker compose version`. La compilazione richiede accesso a Internet. Sulla macchina host puoi avviare il progetto senza installare Python o script di gestione.

```sh
git clone https://github.com/citroale90/pi-modem.git
cd pi-modem/modem-services
test -e .env || (umask 077 && cp .env.example .env)
docker compose config -q
docker compose up -d
docker compose ps
```

Al primo avvio `docker compose ps` mostra solo `modem-ui`. Il comando di copia preserva un eventuale `.env` esistente. Per un aggiornamento leggi prima la sezione sulla migrazione.

Apri [la demo sul Pi](http://127.0.0.1:8900). Dopo l’avvio [healthz](http://127.0.0.1:8900/healthz) deve restituire `"ok":true`. La demo usa dati sintetici anche per il sistema operativo e la rete. Tutti i processi persistenti del progetto girano nei container.

## Accesso da un altro computer

Se il server SSH consente l’inoltro locale, sostituisci `utente@pi.example.org` con il tuo accesso al Pi e lascia aperto il terminale.

```sh
ssh -N -L 127.0.0.1:18900:127.0.0.1:8900 utente@pi.example.org
```

Apri [il tunnel locale](http://127.0.0.1:18900). Se l’inoltro è disabilitato, usa il browser del Pi o un proxy HTTPS privato con accesso limitato. Il pannello non ha un login integrato. Evita di pubblicarlo su Internet.

## 2. Attiva il modem

Prepara driver, ModemManager, D-Bus, SIM e connessione dati funzionanti. Verifica `ip link`, `mmcli -L` e `ls /dev/cdc-wdm*`. Parti dal file di esempio e modifica le righe già presenti. Rimuovi il `#` davanti ai percorsi che vuoi usare. Per la sola lettura bastano `MODEM_UI=1` e `PDM_DBUS` con il percorso corretto. L’esempio seguente include anche SMS, telefonia, proxy locale, gestione e supervisione.

```dotenv
MODEM_UI=1
PDM_DBUS=/run/dbus/system_bus_socket
PDM_WWAN=wwan0
PDM_QMI=/dev/cdc-wdm0
SMS=1
TELEPHONE=1
CADDY=1
PDM_UI_SOCKET=/var/run/docker.sock
SELF_HEALING=1
PDM_ACTIONS=false
PDM_HEAL_ACTIONS=false
```

Per usare [socket separati](../../modem-services/ops/README.md#filtro-dei-socket) ometti il bind diretto `PDM_UI_SOCKET` e prepara il filtro prima di ricreare i servizi. Conserva gli altri file Compose già in uso.

Il socket di gestione consente ampio accesso al sistema. Su Podman verifica il percorso effettivo e adatta sia `PDM_UI_SOCKET` sia `PDM_SOCKET`. Per la temperatura abilita `PDM_THERMAL=/sys/class/thermal`. Per tornare alla demo disattiva i servizi usati con `0` e rimuovi i percorsi facoltativi del pannello. Il volume radio della demo è separato da quello reale.

```sh
docker compose config -q
docker compose --dry-run up -d
docker compose up -d
docker compose ps
```

Per la **telefonia web** usa [il proxy locale](http://127.0.0.1:8899/telefono/) sul Pi o [configura HTTPS](../../android/README.md) per Android e i client remoti. La porta 8900 serve il pannello. Il proxy instrada anche `/telefono/`. Mantieni `PDM_HOST` coerente con il dominio configurato sul telefono.

## Pannello 3.23.3

L’aggiornamento riguarda l’host. `start_system.sh` confronta la configurazione con la maschera RPS e l’affinità effettiva dell’IRQ USB. Se tutto coincide, evita scritture e avvii del servizio. In caso di errore durante l’applicazione, tenta di ripristinare i file precedenti.

Dalla 3.23.2 conserva il tuo `.env` e aggiorna insieme `start_system.sh` e `services/self-healing/docker/scripts/lib-rps.sh`. Da `modem-services` esegui `bash start_system.sh --check` per leggere lo stato. Se gestisci RPS e IRQ tramite Pi Modem, segui la [procedura sull’host](../../modem-services/ops/README.md#rps-e-irq-sul-modem) per aggiornare anche la copia installata.

## Pannello 3.23.2

In **Connessione → Scelta adattiva delle bande** una sessione SSH locale riconosciuta può lasciare terminare la misura automatica in corso. L’avvio di nuove misure e i cambi di banda attendono ancora la chiusura della sessione. Una chiamata, una sessione remota contemporanea o dati scaduti fermano la prova.

L’opzione è disattivata all’installazione. Consulta [configurazione e verifica SSH](../../modem-services/ops/README.md#ssh-locale-durante-le-misure) e confronta i percorsi nella [demo di Connessione](https://citroale90.github.io/pi-modem/?lang=it&view=connection). Per aggiornare dalla 3.23.1 conserva il tuo `.env`, integra le due voci LAN dell’overlay SQM e aggiorna insieme `self-healing` e `modem-ui` a linea libera. Il pannello e CAKE possono fermarsi brevemente. Restano invariati i limiti delle prove e lo storico.

## Pannello 3.23.1

- **Diagnostica** affianca alla maschera RPS l’IRQ USB attivo e il core effettivo, se leggibili. Per conservare la distribuzione dei flussi al riavvio e alla riconnessione USB esegui la [configurazione host](../../modem-services/ops/README.md#rps-e-irq-sul-modem).
- **Connessione** conserva data, profilo e motivo dell’ultima prova interrotta anche dopo il ritorno alla banda precedente. I confronti usano solo misure complete.

- **Connessione** presenta le misure usate per scegliere le bande e il motivo delle attese. La modalità adattiva e le prove a coppie sono facoltative. Se abilitata, la settimana di apprendimento prevede fino a due coppie al giorno per sette giorni, poi torna a una. Le prove consumano traffico e possono cambiare l’IP.
- **CAKE** indica se il regolatore in download ha corretto un vecchio picco dopo quattro misure stabili con ritardo elevato. Il regolatore di upload resta invariato.
- **Affidabilità** riunisce gli eventi di rete nello storico e distingue le interruzioni dai soli cambi di indirizzo. **Sicurezza** separa riepilogo CrowdSec e scadenze.

Per aggiornare, salva configurazione, database e immagini, confronta i file locali con [le opzioni della release](../../modem-services/.env.example) e segui la [guida operativa](../../modem-services/ops/README.md) a linea libera. Controlla eventi e regolazione CAKE. Mantieni i backup per il ripristino. Il kernel RT è facoltativo e si installa separatamente.

## Pannello 3.22.0

Apri **Connessione → Qualità della sessione**. Con SQM attivo, il supervisore riusa le due sonde, i contatori della WAN e le letture 5G del pannello. Il monitoraggio passa dal socket locale esistente. Non servono nuove opzioni, porte o container.

- **Misure in corso** indica che mancano dati recenti oppure che si sta formando il riferimento di 15 minuti. Una nuova sessione, una chiamata o una lacuna nelle letture fanno ripartire la raccolta.
- **Da osservare** segnala una qualità 5G bassa o una finestra critica. Ogni finestra di cinque minuti richiede almeno nove campioni, di cui cinque con traffico inferiore a 2 Mbps in entrambe le direzioni e due sonde valide. La mediana del ping più basso deve raggiungere almeno 90 ms e tre volte il valore abituale, con SINR 5G mediano pari o inferiore a −2 dB.
- **Degrado persistente** richiede tre finestre critiche consecutive, almeno due ore di confronto con ping abituale entro 50 ms e traffico in download osservato di almeno 5 Mbps ma inferiore al 60% del miglior P95 orario dello stesso profilo nelle ultime 24 ore. L'indicazione può restare visibile per tre minuti se il segnale rimane debole. Il traffico passivo dipende dalla domanda. Per confrontare velocità usa lo stesso server a linea libera.

**Riconnessioni e prestazioni** confronta fino a dieci interruzioni IPv4. Mostra il ping mediano a riposo, il rapporto segnale/rumore disponibile e il picco di download. Esclude le chiamate, separa eventi ravvicinati e richiede almeno tre campioni a riposo per il ping e cinque per segnale e picco. I cambi del solo IP pubblico non identificano una riconnessione. Il confronto non dimostra un rapporto di causa ed effetto.

**Storico celle e frequenze** mostra gli ultimi dodici intervalli con ID, PCI, banda, canale e frequenza di riferimento quando disponibili. Il modem può esporre il canale NR senza indicare PCI o banda. I dati della cella possono rivelare la zona di utilizzo. Restano nel database locale di affidabilità per un massimo di 30 giorni. Evita di condividere esportazioni o schermate reali. La demo usa dati inventati.

Il nuovo controllo è passivo. Non lancia speedtest, non forza rinnovi IP e non cambia i limiti CAKE. La gestione delle interruzioni reali resta separata. Il ripiego facoltativo di banda per ritardo richiede anche un riscontro recente di linea libera dal pannello. Per aggiornare, salva i dati e le immagini, quindi [ricrea i soli servizi attivi coinvolti](../../modem-services/ops/README.md) a linea libera, prima `self-healing` e poi `modem-ui`. Verifica il segnale e la prima riga dello storico. Per annullare, ripristina script e immagini precedenti in ordine inverso. La vecchia versione ignora la tabella aggiunta.

## Pannello 3.21.0

La scheda **Affidabilità** separa download, upload e traffico simultaneo. Mostra i tempi di risposta oltre 100 ms, l’uso della memoria, l’ultima esportazione e l’esito di un ripristino di prova. Il recupero software e il consenso del testimone esterno sono distinti. **Sicurezza** mostra quando CrowdSec ha aggiornato le regole e quando riproverà.

Per aggiornare, salva Compose, file locali, immagini e dati persistenti. Confronta la configurazione risolta con quella precedente. A linea libera aggiorna solo i servizi abilitati interessati, uno per volta, con la [procedura selettiva](../../modem-services/ops/README.md#aggiornamento-selettivo). Verifica l’elenco dei servizi, la connettività, CAKE e il successivo ciclo del supervisore. Per tornare indietro ripristina anche i file montati, gli eventuali override e il filtro precedente prima di riavviare i soli componenti modificati. I [controlli del backup](../../modem-services/ops/README.md#verifica-della-copia) sono facoltativi.

## Pannello 3.20.0

Nella scheda **Connessione** lo speedtest mostra in diretta fase, velocità, andamento e latenza sotto carico. Il pulsante richiede la CLI Ookla disponibile, il modem reale e le azioni abilitate. Solo un avvio esplicito consuma dati per la prova. Durante un test in corso la scheda visibile legge i progressi ogni 350 ms. Una scheda nascosta sospende le letture. Chiudere la pagina lascia terminare il test già avviato.

Lo storico supporta `GET /api/history?since=<ts>` con il timestamp dell’ultimo campione ricevuto dallo storico. In caso di `reset: true` sostituisci lo storico con i punti restituiti. Senza `since` la risposta resta completa. `GET /api/self-healing?compact=true` omette il log e include fino a sei eventi. La panoramica riusa le letture valide per tre secondi, l’elenco dei container per meno di un secondo. Le mutazioni invalidano la cache. Il browser può conservare in cache privata gli script e gli stili con impronta esatta. Pagina, profili e API si ricaricano a ogni richiesta.

### Porta del modem dopo una riconnessione USB

Mantieni `PDM_QMI` per una porta fissa. Il pannello confronta il nome comunicato da ModemManager con interfaccia `PDM_WWAN`, driver `qmi_wwan`, sysfs e numero del dispositivo a caratteri. In caso di ambiguità i dati radio precedenti vengono scartati e l’invio SMS viene bloccato. La lettura IMS si sospende durante una chiamata o se lo stato è vecchio. Se un invio multipart si interrompe, verifica le parti già inviate prima di riprovare.

Per seguire una **rinumerazione** su Linux usa il proxy QMI dell’host, `PDM_DBUS` e la rete host, lascia `PDM_QMI` vuoto e imposta questa unica variabile in `.env`.

```dotenv
COMPOSE_FILE=docker-compose.yml:compose.qmi.yml
```

Il file aggiuntivo interessa `modem-ui` e `sms-service` se abilitato. Richiede un runtime che supporti le regole cgroup per dispositivi e un `/dev` privato in tmpfs. All’avvio usa temporaneamente `MKNOD` e `SETPCAP` per preparare i 16 nodi standard cdc-wdm (major 180, minor 176–191), quindi rimuove le capacità prima di eseguire il servizio. Non montare `/dev` dall’host. Se l’ambiente non è compatibile, rimuovi il file aggiuntivo, ripristina la porta fissa e ricrea i servizi interessati. Il controllo hardware di self-healing continua a usare la propria porta esplicita, senza autorizzare il reset di un dispositivo diverso.

### Supervisione facoltativa

- Con gestione e D-Bus attivi, `PDM_CROWDSEC_UNIT` e `PDM_FIREWALL_UNIT` accettano nomi completi di unità `.service`. La diagnostica legge solo `ActiveState`. Lascia vuoti i nomi se usi esclusivamente Compose.
- Con DDNS e self-healing attivi, `PDM_DDNS_STATUS=ddns_data` espone in sola lettura il volume dati dell’updater. Il file di configurazione con le credenziali rimane un montaggio separato del solo updater. `PDM_DDNS_OWNERS=@,gateway` seleziona i record A da confrontare. Indica soltanto i record che seguono lo stesso IP. Escludi i CNAME. Record mancanti o duplicati danno un risultato indeterminato.
- Con `ROUTER=1` il controllo locale verifica processo dnsmasq, indirizzo LAN e porte UDP DHCP e DNS se configurato. `PDM_DHCP_RETRIES` consente da 0 a 3 riavvii di dnsmasq per vita del container, predefinito 0. Ogni tentativo verifica di nuovo interfacce, rotta e inoltro. Un arresto volontario del container interrompe i tentativi.
- Con NetBird, il file aggiuntivo `compose.oidc.yml` abilita l’attesa del provider locale prima del comando `--config`. Imposta `PDM_OIDC_ISSUER` su un URL HTTPS, porta standard, e `PDM_OIDC_WAIT` fra 0 e 60 secondi (40 predefiniti). Servono Bash, timeout, OpenSSL e `/go/bin/netbird-server` nell’immagine. Allo scadere parte comunque NetBird, che continua a verificare l’identità. Per combinare più file aggiungili alla stessa riga `COMPOSE_FILE`, separati da `:` su Linux.
- Il servizio voce controlla i percorsi PCM interni solo sulla piattaforma supportata. Se li riconosce disattivati dopo un reset prova a riattivarli una volta e rilegge lo stato. Un formato sconosciuto interrompe la procedura.

### Aggiornare e verificare

Conserva una copia privata della revisione precedente, dei volumi e dei file di configurazione. Confronta `.env.example` con `.env` senza sovrascrivere valori. Verifica `docker compose config -q` e `docker compose --dry-run up -d`. Con Podman usa il provider Compose configurato e controlla che accetti le opzioni scelte. Ricostruisci solo i servizi modificati già attivi, per esempio `docker compose up -d --build --no-deps modem-ui`. Pianifica separatamente le modifiche a gateway, telefonia e VPN se dipendi da questi servizi per l’accesso remoto.

Controlla `docker compose ps`, `/healthz`, i valori in Connessione e gli eventi in Diagnostica. Per annullare, ripristina revisione, immagini e opzioni precedenti e ricrea gli stessi servizi senza cancellare i volumi. Per gli aggiornamenti selettivi supportati vedi [la procedura con ripristino](../../modem-services/ops/README.md).

## 3. Modifica i servizi

- Tieni `COMPOSE_PROFILES=pdm-managed`. I [20 interruttori](../../README.md#scegli-i-moduli) hanno tre stati. Lascia vuoti i servizi mai configurati. Imposta `1` per avviare, `0` per fermare e rimuovere un container già installato. Svuotare la riga lascia in esecuzione un eventuale container esistente.
- `docker compose config --services` elenca anche i servizi con scala zero. `docker compose ps` mostra quelli attivi. Per esempio, modifica `TERMIX=1` in `TERMIX=0` e usa `docker compose up -d` per spegnere Termix conservando i volumi.
- Imposta nomi, titoli e permessi come indicato nella [guida al catalogo](../../README.md#personalizza-un-servizio-una-sola-volta). Controlla prima le sonde con `PDM_ACTIONS=false`, `PDM_AUTOHEAL=false` e `PDM_HEAL_ACTIONS=false`.
- Il Compose principale compila Caddy con il modulo CrowdSec. Il precedente override è ridondante. Per aggiornare un’installazione esistente usa `docker compose build caddy`, controlla il piano e ricrea il proxy nella finestra di manutenzione. Segui la [guida CrowdSec](../../modem-services/crowdsec/README.md) per configurare il filtro e provare il ripristino.

## Migrazione

Fai una copia privata di `.env`, `local/` e dei dati persistenti. Se usavi i profili, riporta nel nuovo modello tutti i servizi attivi, i percorsi, le credenziali e le porte. Sostituisci la vecchia lista con `COMPOSE_PROFILES=pdm-managed`. Per il vecchio gruppo voce imposta `TELEPHONE=1`, `CADDY=1` e `PDM_DBUS`. Per il ripristino usa `SELF_HEALING=1` e, se necessario, `AUTOHEAL=1`. Trasferisci i nomi personalizzati in `PDM_NAME_*` e indica il file delle sonde con `PDM_SERVICES_FILE`. Se usavi `local/override.yaml`, verifica le tue modifiche e imposta `COMPOSE_FILE=docker-compose.yml:local/override.yaml` su Linux per caricarlo esplicitamente.

Mantieni il nome progetto e le destinazioni dei volumi. Ricompila le immagini locali con `docker compose up -d --build` dopo aver verificato il piano in una finestra di manutenzione. Coordina eventuali unità di avvio esterne. Il progetto non installa servizi sull’host.

## Risoluzione dei problemi

| Sintomo | Verifica |
| --- | --- |
| Errore durante la build | Verifica la connettività del motore e riprova con `docker compose build modem-ui`. |
| La pagina non si apre | Consulta `docker compose ps` e `docker compose logs --tail 50 modem-ui`. Controlla porta e tunnel. |
| Manca una scheda | Verifica il relativo interruttore e `PDM_UI_SOCKET` per gestione, sicurezza o supervisione. |
| Errore sul catalogo | Verifica che il catalogo e `config/catalog.awk` siano leggibili dai container e privi di segreti. Incrementa `PDM_CATALOG_REV` dopo le modifiche. |
| Il telefono non si collega | Controlla DNS, VPN, certificato, dominio e instradamento di `/telefono/`. |

`docker compose down` ferma il progetto e conserva i volumi. Tieni privati configurazione, chiavi Android e backup. Evita di condividere l’output completo di `docker compose config` perché può contenere segreti.

## Schermate

Le immagini usano dati di esempio. Al primo avvio la demo mostra tre sezioni. Le altre schermate mostrano i moduli facoltativi con risposte simulate. Seleziona un’immagine per aprirla a piena risoluzione.

[![Demo al primo avvio](../assets/demo.png)](../assets/demo.png)

### Pannello web

[Panoramica chiara](../assets/dashboard.png) · [Panoramica scura](../assets/dashboard-dark.png)

| [Panoramica completa](../assets/overview.png) | [Bande e MIMO](../assets/connection.png) |
| :---: | :---: |
| [![Panoramica completa](../assets/overview.png)](../assets/overview.png) | [![Bande e MIMO](../assets/connection.png)](../assets/connection.png) |
| [Containers](../assets/docker.png) | [Sicurezza](../assets/security.png) |
| [![Containers](../assets/docker.png)](../assets/docker.png) | [![Sicurezza](../assets/security.png)](../assets/security.png) |
| [SMS](../assets/sms.png) | [Telefono web](../assets/telephone.png) |
| [![SMS](../assets/sms.png)](../assets/sms.png) | [![Telefono web](../assets/telephone.png)](../assets/telephone.png) |

[![Diagnostica della rete e della telefonia](../assets/diagnostics.png)](../assets/diagnostics.png)

### Pannello mobile e primo avvio

Il pannello web è aperto a 390 px in tema scuro. La finestra del dominio proviene dall’emulatore Android 16.

| [Panoramica su mobile](../assets/mobile.png) | [Primo avvio](../assets/setup.png) |
| :---: | :---: |
| <a href="../assets/mobile.png"><img src="../assets/mobile.png" width="300" alt="Panoramica su mobile"></a> | <a href="../assets/setup.png"><img src="../assets/setup.png" width="300" alt="Primo avvio"></a> |

### Radio e banda

[Connessione su mobile](../assets/connection-mobile.png) · [CAKE su mobile](../assets/quality-mobile.png) · [Carico per core](../assets/rx.png)

[![Gestione della banda e ritardo durante i trasferimenti](../assets/quality.png)](../assets/quality.png)

Le schermate usano dati simulati. La demo lascia spenti i comandi e non legge la rete dell’host.

- **Connessione** distingue le bande consentite dalle portanti attive. I quattro valori RX misurano la ricezione. Il numero di layer deriva dai blocchi 5G validi. Il confronto fra angoli si salva nel browser e non genera traffico di prova.
- **Diagnostica MIMO** richiede un modulo ARMv7 SDXPRAIRIE compatibile, il servizio voce con il suo bridge USB già operativo, la porta QMI associata all’interfaccia attiva e il modem reale. Abilita `PDM_MIMO=1` solo se hai già autorizzato `PDM_ACTIONS=true`. La misura usa un lettore temporaneo verificato tramite SHA-256. Si ferma quando la scheda non è più visibile e rispetta le chiamate e le finestre riservate. Se cambia la porta mappata, verifica `PDM_QMI` prima di ricreare il servizio.
- **Ricezione** mostra il carico dell’intero sistema. La maschera RPS indica i core selezionati per elaborare i flussi. La politica automatica delle bande rimane spenta finché mancano la qualifica locale e i prerequisiti di recupero dell’host. Il repository non distribuisce approvazioni del collaudo.
- **CAKE** è facoltativo. Con modem reale, gestione abilitata e `SELF_HEALING=1`, imposta `COMPOSE_FILE=docker-compose.yml:compose.sqm.yml` in `.env` solo su un host dedicato con CAKE, IFB, mirred e senza altri gestori della coda sulla porta WWAN. L’estensione assegna a self-healing la rete host e i permessi NET_ADMIN e NET_RAW. Il pannello usa un socket privato. Verifica prima con `docker compose config -q` e mantieni lo stesso file .env agli aggiornamenti.

### Stato WAN e gestione della banda

Nella scheda **Connessione → Interfacce di rete**, la WAN mobile può risultare **Attiva** anche quando il driver QMI restituisce `UNKNOWN`. Il pannello verifica `UP`, `LOWER_UP`, la portante, un IPv4 di ambito globale e la rotta predefinita IPv4 sulla stessa interfaccia. Un operatore che usa indirizzi privati può soddisfare questi criteri. La verifica riguarda il percorso locale. La raggiungibilità di Internet va controllata separatamente.

| Indicazione | Cosa verificare |
| --- | --- |
| Disattivata / Senza portante | Stato amministrativo e collegamento del modulo |
| Senza IPv4 / Senza rotta | Sessione dati, indirizzo assegnato e tabella di routing IPv4 |
| Secondaria | La prima rotta predefinita indica un’altra interfaccia |
| In attesa / Da verificare | Stato transitorio oppure dati insufficienti |

`GET /api/network` conserva `state` e aggiunge `flags`, `carrier` e `wan_status` alla WAN reale. I contatori di scarto sono cumulativi. Confronta due letture per stabilire se gli scarti aumentano. La scheda non genera ping.

#### Profilo per rete mobile

Usa i prerequisiti CAKE descritti sopra. Modifica le chiavi esistenti in `.env` nella directory `modem-services`. Mantieni gli eventuali altri file Compose nell’ordine previsto. Con i soli file standard su Linux, il profilo di esempio è il seguente.

```dotenv
COMPOSE_PROFILES=pdm-managed
COMPOSE_FILE=docker-compose.yml:compose.sqm.yml
SELF_HEALING=1
SQM_ENABLED=1
SQM_DOWN_MODE=full
SQM_UP_MODE=autorate
SQM_DELAY_MS=25
SQM_HOLD_SECONDS=2
SQM_RETAIN_PCT=94
SQM_CUT_PCT=10
SQM_PRIORITY=1
SQM_SSH_PORT=22
SQM_RELAY_PORT=18084
SQM_DEGRADE=0
WWAN_BAND_POLICY=off
SQM_TRIALS=off
```

La [selezione adattiva delle bande](../../modem-services/ops/README.md#selezione-adattiva-delle-bande) confronta download, upload e latenza sotto carico. È indipendente dalla modalità `adaptive` di CAKE. La [demo](https://citroale90.github.io/pi-modem/it.html?lang=it&view=connection) mostra il confronto con dati simulati.

Per regolare il download solo in presenza di code persistenti, imposta `SQM_DOWN_MODE=autorate`. Per confrontare due profili sullo stesso server, dopo aver abilitato la selezione adattiva puoi scegliere `SQM_TRIALS=pair`. Di norma consente una coppia ogni 24 ore a linea libera. Una coppia può consumare circa 700 MB, interrompere brevemente la linea o cambiare IP. Se il vantaggio nel punteggio non supera il 15%, il modem ripristina il profilo precedente appena la linea è libera. Con `off` restano disponibili lo storico e le misure manuali.

Per una [settimana di apprendimento](../../modem-services/ops/README.md#settimana-di-apprendimento) facoltativa, imposta anche `SQM_LEARN_FROM` sulla prima data locale in formato `AAAA-MM-GG`. Consente fino a due coppie in 24 ore nelle fasce 09–10 e 21–22, con almeno otto ore di distanza. Dall’ottavo giorno il limite ordinario si ripristina automaticamente.

- **full** lascia libera la direzione scelta anche durante le chiamate. CAKE continua a separare i flussi in uscita. In download non viene creata la IFB.
- **autorate** parte senza tetto e agisce separatamente sulle due direzioni. Occorrono traffico significativo, almeno tre campioni e due misure consecutive di ritardo oltre soglia su entrambe le sonde. Per chiamate e sessioni interattive rilevate la soglia scende del 10%. Il riferimento usa il picco degli ultimi 20 secondi e, nei primi 12, anche i dati orari recenti dello stesso profilo radio, se disponibili. Il 94% si riferisce al valore osservato nella finestra. Non garantisce una velocità minima sulla rete mobile. Il limite viene rimosso dopo due campioni scarichi o tre misure incomplete sotto carico. La riconnessione e la fine di una prova senza CAKE azzerano la regolazione.

  Se la capacità scende durante un download già regolato, il vecchio picco può lasciare il limite sopra la banda disponibile. Il servizio ricalcola il limite una sola volta per intervento dopo quattro misure consecutive in almeno tre secondi. Il ritardo aggiuntivo deve superare tre volte la soglia su entrambe le sonde, con upload leggero e velocità oltre il minimo ma al massimo all’85% del limite. Il massimo delle quattro velocità può superare il minimo al più del 20%. Il nuovo riferimento è il massimo recente, con lo stesso margine configurato. La schermata Connessione indica quando è in uso. Nessun test automatico aggiuntivo o cambio di banda.

- **adaptive** usa i parametri `MIN`, `BASE`, `MAX`. **responsive** è disponibile solo per il download. I valori predefiniti del Compose per installazioni prive delle due chiavi di modalità restano `responsive` in download e `full` in upload. Per mantenere entrambe le direzioni libere imposta le due modalità su `full`.
- **Priorità**. I filtri IPv4 e IPv6 privilegiano piccoli pacchetti interattivi in uscita senza marcatura DSCP. I pacchetti oltre soglia proseguono nella classe ordinaria. Servono `flower`, `police` e `skbedit`. Se mancano verifica i log di self-healing o imposta `SQM_PRIORITY=0`. Adatta la porta SSH e la porta TCP locale del relay. Quest’ultima serve a riconoscere una sessione aperta. Non tutto il traffico HTTPS è una sessione remota.
- **Misure**. Il pannello distingue il limite istantaneo dal traffico. Una prova senza CAKE sospende temporaneamente la gestione e consuma dati della SIM. Confronta velocità e latenza sotto carico sullo stesso server. Lo storico usa il volume `healing_state`.

#### CAKE e storico

In modalità `autorate`, la lettura delle chiavi testuali dell’istogramma come velocità poteva far tornare il servizio alle code standard sotto carico. La correzione usa il numero di osservazioni in ogni intervallo di velocità per calcolare il 95º percentile. Un singolo picco non può fissare il limite.

Per ogni direzione contano solo gli intervalli orari del profilo radio corrente iniziati da meno di due ore, con almeno 12 campioni e senza il contrassegno di dati parziali. I picchi restano visibili nel pannello. Puoi conservare lo storico e le impostazioni esistenti.

Da `modem-services` puoi riprodurre il problema con dati simulati ed eseguire le prove di regressione senza generare traffico.

```sh
python3 -B -m unittest discover -s services/self-healing/tests -p 'test_autorate*.py'
```

#### Aggiornamento e ripristino

Conserva `.env`, gli override locali, il nome progetto e i volumi. Prima di aggiornare registra il commit corrente. Dopo aver verificato il piano, ricostruisci i servizi interessati in una finestra di manutenzione.

```sh
git rev-parse HEAD
git pull --ff-only
docker compose config -q
docker compose build --pull self-healing modem-ui
docker compose up -d --no-deps self-healing modem-ui
docker compose ps
docker compose logs --tail 50 self-healing
```

Verifica la scheda Connessione e `tc -s qdisc show dev wwan0` adattando il nome della WAN. Per disinstallare l’estensione, disattiva CAKE nel pannello con i comandi autorizzati, verifica la rimozione delle code e poi togli `compose.sqm.yml` da `COMPOSE_FILE`. Ricrea i due servizi. Per tornare alla versione precedente usa il commit annotato in una copia pulita, ripristina il relativo `.env` privato e ricostruisci con lo stesso nome progetto.

#### Opzioni hardware riservate

- Il profilo standard lascia `WWAN_RPS_MODE` e `WWAN_USB_IRQ_CPU` su `unmanaged`. Dopo ogni modifica delle due opzioni esegui `sudo bash start_system.sh` da `modem-services` sull’host Linux con systemd e udev. I container mantengono gli stessi permessi. Su un Pi a quattro core con una coda QMI, `all` distribuisce i flussi e `WWAN_USB_IRQ_CPU=2` richiede il core 2 per il singolo interrupt xHCI del modem. Vettori ambigui e controller condivisi vengono esclusi. Per ripristinare l’affinità gestita usa prima `default` mentre RPS è su `all`. Poi usa `off` per azzerare la maschera RPS gestita.
- Da `modem-services`, usa `bash start_system.sh --check` per leggere lo stato senza modifiche. Lo script usa la libreria RPS di self-healing e le opzioni del tuo `.env`. A parità di file, maschera e affinità effettiva non avvia il servizio. Se il kernel perde le impostazioni, una nuova esecuzione con `sudo bash start_system.sh` riprova ad applicarle rispettando le scelte manuali. Solo le modifiche all’unità o alla regola udev richiedono la relativa ricarica.
- Per un router già configurato con `br0` e la sola porta `eth1` RTL8156, `PDM_LAN_RTL8156=1` abilita GSO a 8 KiB sul bridge e sulla porta solo a partire dai valori riconosciuti. La coda `fq` viene aggiunta esclusivamente con 6.18 PREEMPT_RT e code iniziali compatibili. Il servizio non crea il bridge. Ricostruisci anche `eth-server` se lo utilizzi. Disabilitare l’opzione impedisce nuove applicazioni. Le impostazioni del kernel restano fino al ripristino della rete o al riavvio dell’host.

#### Verifica isolata

Per provare le quattro combinazioni di banda in un container temporaneo, compila prima l’immagine di self-healing. Esegui il test da `modem-services` su Linux con CAKE e IFB disponibili. Mantieni la rete isolata e il volume in sola lettura. Il test crea una WAN fittizia e usa misure simulate.

```sh
docker run --rm --pull=never --network=none --read-only --cap-add=NET_ADMIN \
  --tmpfs /var/lib/self-healing --tmpfs /run/pi-sqm \
  -v "$PWD/services/self-healing:/review:ro" -e PDM_ISOLATED_TEST=1 \
  --entrypoint python3 localhost/pi-modem-recovery:local -IB /review/tests/isolated-sqm.py
```

### App Android 1.9.2

La versione 1.9.2 (codice 192) richiede Android 12 o successivi. Per distribuirla, [compila e firma l’APK](../../android/README.md#compilazione) con la chiave della versione installata, configura `PDM_APK` e ricrea `modem-ui`. GitHub contiene i sorgenti. L’APK viene scaricato dal server che hai configurato.

Sul telefono apri **Avvisi → Controlla aggiornamenti** e conferma l’installazione. Se gli avvisi sono disattivati, puoi usare **Rubrica → Aggiornamenti**.

**Avvisi → Prova suoneria · 8 secondi** usa lo stesso canale e lo stesso metodo di invio delle chiamate. Il servizio di ascolto mantiene la propria notifica silenziosa. Android gestisce volume, vibrazione e Non disturbare. Durante le fasce silenziose del Pi la prova resta sospesa.

Con la capsula selezionata, avvicina il telefono al viso. Se il sensore rileva la vicinanza ma lo schermo resta acceso, dopo 350 ms l’app oscura la propria finestra e blocca i tocchi. Allontana il telefono o tieni premuta la protezione per rivedere i comandi. Il cambio di configurazione dello schermo riattiva il rilevamento. Senza eventi dal sensore la protezione alternativa non può intervenire.

In **Avvisi → Diagnostica chiamate** trovi l’ultimo avviso in arrivo, l’ultima conversazione locale e l’ultima prova. I riepiloghi restano sul telefono e si sovrascrivono per tipo. Sono esclusi contatti, numeri e audio. «Notifica inviata» indica che l’app ha inoltrato la richiesta ad Android. Verifica il suono sul dispositivo.

[Video delle transizioni](../assets/android-motion.mp4) · Anteprime della WebView in Chrome con contatti e messaggi di esempio.

| [Chiamate](../assets/android.png) | [Rubrica](../assets/android-book.png) |
| :---: | :---: |
| <a href="../assets/android.png"><img src="../assets/android.png" width="300" alt="Chiamate"></a> | <a href="../assets/android-book.png"><img src="../assets/android-book.png" width="300" alt="Rubrica"></a> |
| [SMS su Android](../assets/android-sms.png) | [Tastierino](../assets/android-keys.png) |
| <a href="../assets/android-sms.png"><img src="../assets/android-sms.png" width="300" alt="SMS su Android"></a> | <a href="../assets/android-keys.png"><img src="../assets/android-keys.png" width="300" alt="Tastierino"></a> |

| Conversazione SMS | Tema scuro |
| :---: | :---: |
| <a href="../assets/android-thread.png"><img src="../assets/android-thread.png" width="300" alt="Conversazione SMS"></a> | <a href="../assets/android-dark.png"><img src="../assets/android-dark.png" width="300" alt="Tema scuro"></a> |

## Monitoraggio della sicurezza

La guida [CrowdSec e self-healing](../../modem-services/crowdsec/README.md) descrive recupero automatico, aggiornamento delle regole, notifiche e rapporto in sola lettura. Su Android 1.9.2 apri **Impostazioni → Sicurezza**. Sul web apri **Sicurezza**.

## Affidabilità

[Guida a sonde, registro locale, Watchdog Duo e ripristino degli aggiornamenti](../../modem-services/ops/README.md)

Nel [pannello dimostrativo](https://citroale90.github.io/pi-modem/it.html?lang=it&view=reliability) apri **Radio e latenza**. Nelle 24 ore ci sono sei misure di chiamata sotto carico. Vedi la mediana di 37 ms. In sette giorni le misure sono 42 e compare anche il p95 di 67 ms. Questi valori sono simulati. Sul modem servono SQM attivo e uno stato telefonico verificato. Lo storico precedente rimane disponibile per il calcolo della disponibilità WAN.

I [controlli locali](../../modem-services/ops/README.md#controlli-locali) leggono la data dell’ultima scansione, le autorizzazioni di pubblicazione e l’età degli invii in coda. Per il primo aggiornamento conserva una copia di configurazione e volumi, ricostruisci il pannello e aggiorna il timer se lo usi. Abilita le opzioni una per volta.

[Desktop](../assets/reliability.png) · [Mobile](../assets/reliability-mobile.png)
