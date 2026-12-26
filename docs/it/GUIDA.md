# Installare pi-modem

[Progetto e servizi](../../README.md) · [Android](../../android/README.md) · [English](../en/GUIDE.md)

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

Il socket di gestione consente ampio accesso al sistema. Su Podman verifica il percorso effettivo e adatta sia `PDM_UI_SOCKET` sia `PDM_SOCKET`. Per la temperatura abilita `PDM_THERMAL=/sys/class/thermal`. Per tornare alla demo disattiva i servizi usati con `0` e rimuovi i percorsi facoltativi del pannello. Il volume radio della demo è separato da quello reale.

```sh
docker compose config -q
docker compose --dry-run up -d
docker compose up -d
docker compose ps
```

Per la **telefonia web** usa [il proxy locale](http://127.0.0.1:8899/telefono/) sul Pi o [configura HTTPS](../../android/README.md) per Android e i client remoti. La porta 8900 serve il pannello. Il proxy instrada anche `/telefono/`. Mantieni `PDM_HOST` coerente con il dominio configurato sul telefono.

## 3. Modifica i servizi

- Tieni `COMPOSE_PROFILES=pdm-managed`. I [20 interruttori](../../README.md#scegli-i-moduli) hanno tre stati. Lascia vuoti i servizi mai configurati. Imposta `1` per avviare, `0` per fermare e rimuovere un container già installato. Svuotare la riga lascia in esecuzione un eventuale container esistente.
- `docker compose config --services` elenca anche i servizi con scala zero. `docker compose ps` mostra quelli attivi. Per esempio, modifica `TERMIX=1` in `TERMIX=0` e usa `docker compose up -d` per spegnere Termix conservando i volumi.
- Imposta nomi, titoli e permessi come indicato nella [guida al catalogo](../../README.md#personalizza-un-servizio-una-sola-volta). Controlla prima le sonde con `PDM_ACTIONS=false`, `PDM_AUTOHEAL=false` e `PDM_HEAL_ACTIONS=false`.
- Per compilare la variante personalizzata di Caddy puoi usare [l’override facoltativo](../../modem-services/examples/override.caddy-build.yaml) con `docker compose -f docker-compose.yml -f examples/override.caddy-build.yaml up -d --build caddy`. La configurazione standard e HTTPS funzionano con il solo Compose principale.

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
- **Upload** libero con `SQM_UP_MODE=full` anche durante le telefonate. `SQM_DOWN_MODE=responsive` regola il download quando aumenta il ritardo. L’avvio dello speedtest senza CAKE sospende temporaneamente la gestione. Il traffico della SIM rimane a consumo. Disattiva CAKE dal pannello prima di rimuovere l’estensione. Le statistiche risiedono sul volume `healing_state`.

### App Android 1.7.0

[Video delle transizioni](../assets/android-motion.mp4) · Anteprime della WebView in Chrome con contatti e messaggi di esempio.

| [Chiamate](../assets/android.png) | [Rubrica](../assets/android-book.png) |
| :---: | :---: |
| <a href="../assets/android.png"><img src="../assets/android.png" width="300" alt="Chiamate"></a> | <a href="../assets/android-book.png"><img src="../assets/android-book.png" width="300" alt="Rubrica"></a> |
| [SMS su Android](../assets/android-sms.png) | [Tastierino](../assets/android-keys.png) |
| <a href="../assets/android-sms.png"><img src="../assets/android-sms.png" width="300" alt="SMS su Android"></a> | <a href="../assets/android-keys.png"><img src="../assets/android-keys.png" width="300" alt="Tastierino"></a> |

| Conversazione SMS | Tema scuro |
| :---: | :---: |
| <a href="../assets/android-thread.png"><img src="../assets/android-thread.png" width="300" alt="Conversazione SMS"></a> | <a href="../assets/android-dark.png"><img src="../assets/android-dark.png" width="300" alt="Tema scuro"></a> |
