# Installare pi-modem

[Progetto e profili](../../README.md) · [Android](../../android/README.md) · [English](../en/GUIDE.md)

## 1. Avvia la demo

Prepara un Raspberry Pi con Linux a 64 bit, Git, una shell POSIX, `awk`, Python 3.8 o superiore e Docker con Compose e supporto JSON. Le immagini locali si compilano al primo avvio. Il motore deve poter scaricare le dipendenze. Puoi provare l’interfaccia senza SIM, modem, dominio o account esterni.

```sh
docker info
docker compose version
git clone https://github.com/citroale90/pi-modem.git
cd pi-modem/modem-services
./stack init
./stack config
./stack list
./stack up
./stack ps
```

Su un’installazione nuova `list` restituisce solo `modem-ui`. Se utilizzi un checkout già configurato, specifica `demo` dopo i comandi da `config` in poi per ignorare la selezione dei profili. Evita di sovrapporre più stack sullo stesso host. `init` conserva un eventuale `.env` esistente. `./stack doctor` è un controllo facoltativo. Verifica file, dispositivi e impostazioni prima dell’avvio.

Apri [la demo sul Pi](http://127.0.0.1:8900). Dopo l’avvio [healthz](http://127.0.0.1:8900/healthz) deve restituire `"ok":true`. La demo usa dati sintetici anche per il sistema operativo e la rete. Tutti i processi persistenti del progetto girano nei container.

## Accesso da un altro computer

Se il server SSH consente l’inoltro locale, sostituisci `utente@pi.example.org` con il tuo accesso al Pi e lascia aperto il terminale.

```sh
ssh -N -L 127.0.0.1:18900:127.0.0.1:8900 utente@pi.example.org
```

Apri [il tunnel locale](http://127.0.0.1:18900). Se l’inoltro è disabilitato, usa il browser del Pi o un proxy HTTPS privato con accesso limitato. Il pannello non ha un login integrato. Evita di pubblicarlo su Internet.

## 2. Attiva il modem

Arresta la demo con `./stack down`. I volumi sono conservati. Controlla che l’host disponga di ModemManager, D-Bus, driver e SIM funzionanti. Configura la connessione dati sull’host prima di attivare il monitoraggio. Identifica interfaccia e dispositivo QMI con `ip link`, `mmcli -L` e `ls /dev/cdc-wdm*`. In `.env` imposta i valori effettivi di `PDM_WWAN`, `PDM_QMI` e `TZ`, poi scegli i profili.

| Obiettivo | Valore di `COMPOSE_PROFILES` | Controllo preliminare |
| --- | --- | --- |
| Lettura del modem | `modem` | Connessione attiva e bus di sistema accessibile |
| Aggiunta degli SMS | `modem,sms` | Dispositivo QMI corretto |
| Telefono e SMS | `voice,sms` | SIM8200 M44A predisposto per voce, ADB, audio e proxy HTTPS |
| Aggiunta della supervisione | `voice,sms,recovery` | Socket del motore e servizi da controllare |

```sh
./stack list
./stack catalog
./stack config
./stack doctor
./stack up
```

Il profilo `voice` include Caddy su loopback. Per la **telefonia web** usa [il proxy locale](http://127.0.0.1:8899/telefono/) sul Pi o [configura HTTPS](../../android/README.md) per i client remoti. Per Android occorrono lo stesso dominio, una catena TLS attendibile e la porta 443. La porta 8900 da sola serve il pannello e non instrada le richieste a `/telefono/`.

## 3. Adatta l’installazione

Le 20 definizioni sono in [docker-compose.yml](../../modem-services/docker-compose.yml). Modifica la riga attiva `COMPOSE_PROFILES` nel tuo `.env`. Durante la migrazione dalla versione precedente puoi rinominare `PDM_PROFILES` in `COMPOSE_PROFILES`. Lo script riconosce ancora la vecchia chiave se la nuova è assente. Per la demo scrivi `demo`.

Per avere pannello, modem, SMS, telefonia, supervisione, Caddy e Termix usa `COMPOSE_PROFILES=modem,sms,voice,recovery,terminal`. Per disattivare Termix togli `,terminal`. Se un gruppo include un servizio, l’esclusione del solo nome individuale non lo disattiva. Per selezionare la singola applicazione Termix senza pannello usa `termix`. Le dipendenze restano incluse.

```sh
docker compose config --services
./stack list
./stack plan
./stack apply
./stack ps
```

`apply` richiede un elenco esplicito nel file e può arrestare i servizi esclusi. Verifica prima di escludere il router, il firewall o il collegamento VPN che stai usando. Il piano mostra i cambi di selezione. Una modifica alle impostazioni di un servizio attivo può comportarne la ricreazione. Le unità gestite da systemd richiedono anche l’allineamento dei relativi criteri di avvio. Il progetto portabile non installa unità sull’host.

Il comando `./stack` passa in memoria a Compose gli accessi facoltativi del pannello definiti in `x-pdm-ui`. Avvia con questo comando per attivare D-Bus, QMI, gestione, archivio SMS e APK secondo i profili scelti. Python serve solo alla gestione locale. I processi permanenti sono nei container.


- Copia [il catalogo](../../modem-services/config/services.env) in `local/services.env` per personalizzare nomi, sonde, azioni e servizi esterni. Segui [l’esempio](../../README.md#personalizza-un-servizio-una-sola-volta). Le copie in `.runtime/` vengono rigenerate a ogni `up`.
- I profili attivi caricano `local/override.yaml`. Integra solo le sezioni che servono ai moduli selezionati. La demo senza profili lo ignora. Il proxy standard usa Caddy Alpine. [L’override di compilazione](../../modem-services/examples/override.caddy-build.yaml) serve solo per il Caddy personalizzato.
- Il socket del motore dà ampi privilegi sul sistema. Inizia con `PDM_ACTIONS=false`, `PDM_AUTOHEAL=false` e `PDM_HEAL_ACTIONS=false`. Controlla le sonde prima di autorizzare riparazioni. Per tutti i 20 servizi consulta [profili e prerequisiti](../../README.md#scegli-i-moduli). `full` comprende DHCP e firewall e richiede configurazioni private.
- Se usi Docker Compose con il socket compatibile di Podman, mantieni il comando predefinito e controlla il contesto del client. Con `podman compose` esporta `PDM_ENGINE=podman` nella shell. Per la gestione imposta `PDM_SOCKET` al socket effettivo dell’host.

## Risoluzione dei problemi

| Sintomo | Verifica |
| --- | --- |
| La compilazione non scarica pacchetti | Controlla DNS e connettività del motore durante la build. Riprova con `./stack build`. |
| La pagina non si apre | Consulta `./stack ps` e `./stack logs`. Se la porta è occupata, cambia `PDM_HTTP_PORT` e adegua il tunnel. |
| Manca una scheda | Controlla `./stack list` e usa profili separati da virgole senza spazi in `.env`. |
| Il telefono non si collega | Verifica DNS, VPN, certificato, dominio in Impostazioni e instradamento di `/telefono/` prima di controllare l’audio. |

Per fermare lo stack usa `./stack down` con la selezione con cui lo hai avviato. Conserva separatamente `.env`, `local/`, le chiavi Android e un backup coerente dei volumi. Escludi questi dati dalle segnalazioni e controlla sempre i log prima di condividerli.

## Schermate

Le immagini mostrano l’interfaccia reale con dati sintetici. Le viste estese usano risposte simulate dei moduli facoltativi. L’anteprima delle chiamate Android mostra la WebView in Chrome. La finestra del dominio viene dall’emulatore Android 16.

[![Demo al primo avvio](../assets/demo.png)](../assets/demo.png)

| [Radio e storico](../assets/connection.png) | [Servizi e self-healing](../assets/overview.png) |
| --- | --- |
| ![Andamento di LTE e 5G](../assets/connection.png) | ![Controlli del supervisore](../assets/overview.png) |
| [Telefono web](../assets/telephone.png) | [Container](../assets/docker.png) |
| ![Tastierino, cronologia e audio](../assets/telephone.png) | ![Stato dei container](../assets/docker.png) |

| Chiamate su Android | Primo avvio su Android |
| --- | --- |
| <img src="../assets/android.png" width="300" alt="Chiamate della WebView"> | <img src="../assets/setup.png" width="300" alt="Dominio del server"> |
