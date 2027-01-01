# Affidabilità

[Schermata desktop](../../docs/assets/reliability.png) · [Schermata mobile](../../docs/assets/reliability-mobile.png) · [English](README.en.md)

Le schermate usano dati simulati. La vista web è disponibile con il profilo di gestione. Nell’app Android 1.9.2 si apre dalle impostazioni. La panoramica resta dedicata ai valori in tempo reale.

## Come leggere la vista

- Scegli 24 ore, 7 giorni o 30 giorni. Le 24 barre dividono il periodo in intervalli uguali. Il verde indica connettività osservata, l’ambra almeno una caduta WAN e il grigio nessun riscontro.
- La disponibilità è il tempo online diviso per il tempo osservato. Ogni risposta positiva copre al massimo i successivi 30 secondi e si ferma alla misura seguente. Un singolo ping fallito o un campione assente resta incerto. Due campioni negativi consecutivi confermano una caduta. Le interruzioni mobili e gli intervalli senza IPv4 valgono anche quando CAKE è in attesa.
- Un episodio sovrapposto compare una volta sola. Per la durata hanno precedenza gli orari IPv4, poi il modem, poi le sonde. Il tempo medio di ripristino comprende solo episodi iniziati e conclusi con certezza nel periodo. Per la disponibilità si usa soltanto la parte nel periodo. Valuta sempre anche la copertura, soprattutto se i campioni iniziano dopo gli eventi storici.
- Il registro associa un cambio IP entro 60 secondi dal ritorno dell’indirizzo. I cambi isolati, Ethernet, gli aggiornamenti e gli interventi del self-healing restano distinti dal conteggio WAN. Una richiesta di riavvio priva di riscontro rimane non verificata.
- La vista web usa `timeline` (fino a 256 voci). `events` conserva le 32 voci compatibili con Android 1.9.2. La richiesta `GET /api/reliability?days=1` ammette anche 7 e 30. I campioni SQLite durano 30 giorni. Lo storico locale conserva fino a 50 intervalli per sorgente mobile e 256 cadute Ethernet.
- Il riquadro di alimentazione riporta la corrente dichiarata al boot. La tensione minima dipende dal campionamento disponibile. I flag USB possono restare memorizzati per l’intero avvio. Il traffico concomitante aiuta a indagare e da solo non identifica una causa elettrica.
- La sezione radio aggrega campioni con almeno 10 Mbps in download per profilo LTE consentito. Mostra medie e massimo dei layer prevalenti rilevati dalla diagnostica MIMO già in corso. Una banda consentita può restare inattiva. Valuta insieme segnale, traffico e latenza.

## Configurazione

Usa il file [di esempio](../.env.example). La telemetria di base riutilizza le sonde di `compose.sqm.yml`. Il grafico non esegue speedtest. Con il volume predefinito `reports` il supervisore scrive i controlli in un volume che il pannello monta in sola lettura.

Per i dati dell’host e il registro degli aggiornamenti imposta `PDM_REPORTS=./local/observe` e crea la cartella prima di ricreare i due servizi. L’unità utente presuppone che il progetto sia sotto `~/Docker/modem-services`. Adatta il percorso in un override systemd se necessario.

```sh
mkdir -p local/observe ~/.config/systemd/user
install -m 644 ops/observe.service ~/.config/systemd/user/pi-modem-observe.service
systemctl --user daemon-reload
systemctl --user enable --now pi-modem-observe.service
systemctl --user is-active pi-modem-observe.service
```

Per l’avvio senza sessione interattiva verifica che il gestore utente parta al boot. Il lettore usa sysfs, il device tree e, se presente, `/run/pi-power-watch/local.json`. Le funzioni opzionali possono rimanere assenti.

### Watchdog Duo

Sul testimone con il servizio Duo già attivo, installa `duo_status.py` in `/usr/local/lib/pi-modem/` e le due unità `duo-export.*` in `/etc/systemd/system/`. Ricarica systemd e abilita `duo-export.timer`. Ogni 15 secondi l’esportatore controlla l’identificativo del boot e la freschezza dello stato. Esporta esclusivamente stati, blocco e istante della misura. Non pilota relè e non pubblica notifiche.

Sul modem genera una coppia Ed25519 dedicata in `local/duo/observer` con cartella privata. Mantieni la chiave privata sul modem. Sul testimone aggiungi la sola chiave pubblica al file authorized_keys dell’utente di lettura, sulla stessa riga dopo questo prefisso obbligatorio.

```text
restrict,command="/usr/bin/cat /run/pi-modem-duo.json"
```

Configura l’alias SSH `witness` in `local/duo/config`. Specifica HostName, User, IdentityFile, IdentitiesOnly yes, StrictHostKeyChecking yes e UserKnownHostsFile. Verifica prima la chiave host tramite un canale fidato. Con `ssh -T -F local/duo/config witness status` e sostituendo status con true devi ricevere soltanto lo stesso schema JSON. Un dato scaduto appare come assente. Per revocare l’accesso rimuovi quella riga dal testimone.

### Servizi e DNS

- Nel supervisore in rete host imposta `PDM_TERMIX_PORT` per verificare la risposta HTTP locale e `PDM_RUSTDESK=1` per verificare le porte TCP 21115–21119 e il listener UDP 21116. Tre esiti negativi consecutivi confermano il guasto. Le sonde restano informative e lasciano il recupero dei servizi esterni al loro gestore.
- Per il controllo DNS locale inserisci il nome del pannello e l’IPv4 atteso, separati da uno spazio, in `local/panel-dns`. Il pannello riceve il solo esito.
- Solo sulla LAN dedicata del router DHCP incluso, `PDM_PANEL_FQDN` abilita la porta DNS 53 sull’interfaccia LAN, registra il gateway, annuncia il gateway come DNS e inoltra le altre richieste a `PDM_DNS`. Prima verifica conflitti sulla porta, resolver e firewall LAN. Lascia il campo vuoto se gestisci già DNS altrove. Il resolver del sistema operativo va configurato separatamente.

## Recupero e apprendimento

Affida ogni servizio a un solo responsabile. Le etichette Autoheal del pannello e del supervisore si attivano rispettivamente con `PDM_AUTOHEAL` e `PDM_RECOVERY_AUTOHEAL`. Mantieni entrambi esclusi da `heal` se usi queste etichette. Il supervisore ricontrolla i servizi, rispetta le protezioni, prenota il cooldown prima del riavvio e ricontrolla la salute in un ciclo successivo. Un timeout del comando conserva il cooldown. Il riavvio dell’host resta subordinato alla politica locale. Watchdog Duo resta indipendente.

Nella vista Connessione i picchi e il numero di osservazioni sono esatti per i campioni accettati. P50, P95 e P99 sono approssimati con intervalli logaritmici. Il salvataggio avviene ogni cinque minuti. Lo storico importato è parziale ed escluso dai confronti. Per ogni profilo servono due giorni distinti negli ultimi sette alla stessa ora locale e almeno 30 misure valide per fascia. Sono preferibili almeno il 15% di velocità in più senza aumento del ritardo, oppure almeno il 25% e 15 ms in meno con perdita di velocità entro il 3%.

`SQM_DEGRADE=0` lascia il suggerimento in sola lettura. Se abilitato, l’intervento per degrado richiede anche il consenso della gerarchia esistente, profilo preferito B7, n78, conferme di rallentamento, DDNS coerente, quiete e assenza di chiamate e sessioni interattive rilevate. Un suggerimento diverso dal successivo profilo di recupero non viene applicato. Resta separata la gestione della perdita di connettività.

## RPS e IRQ sul modem

Nel profilo standard entrambe le opzioni sono `unmanaged`. Per un Pi a quattro core con una sola coda QMI, verifica che `PDM_WWAN` e `PDM_CONTROL_PORT` identifichino la stessa interfaccia USB. I valori predefiniti sono `wwan0` e `cdc-wdm0`. In `.env` usa assegnazioni semplici, senza virgolette.

1. Da `modem-services`, esegui `bash start_system.sh --check` per leggere la maschera e il core effettivo. Il comando non scrive sul sistema.
2. Per ripartire i flussi in ricezione sui quattro core imposta `WWAN_RPS_MODE=all`. Per assegnare al core 2 l’interrupt di un controller xHCI dedicato imposta anche `WWAN_USB_IRQ_CPU=2`.
3. A linea libera esegui `sudo bash start_system.sh` e ripeti il controllo. La maschera attesa è `f`. Verifica anche **Diagnostica** e `journalctl -u pi-modem-rx.service`.

Lo script installa una copia di proprietà di root in `/usr/local/sbin/pi-modem-rx`. Una regola udev avvia il servizio temporaneo al boot e quando riappare la radio. Il numero di IRQ viene cercato ogni volta. Un controller condiviso o ambiguo mantiene la propria affinità. Le maschere personalizzate restano intatte. Dopo modifiche alla configurazione o allo script ripeti il passo 3. Non servono container privilegiati.

Per annullare la configurazione gestita, applica prima `WWAN_USB_IRQ_CPU=default` mantenendo `all`, poi applica `WWAN_RPS_MODE=off`. Infine rimetti entrambe le opzioni su `unmanaged` e rilancia lo script per rimuovere i file gestiti. La sola rimozione lascia inalterati i valori in memoria.

## Selezione adattiva delle bande

In **Connessione → Bande e misure 5G** puoi confrontare B7, B3 e B1+B3+B7, tutte con n78 NSA. Sono le bande consentite. La rete decide quali aggregare. Il pannello mostra giorni validi, velocità, latenza sotto carico, punteggi e motivo dell’ultima decisione. Un trattino indica che mancano dati.

La funzione è facoltativa e usa il ciclo e il volume di `self-healing` già presenti. Parti da un modem SIMCom compatibile con uno dei tre profili riconosciuti, gestione e dati reali attivi, `SELF_HEALING=1`, `compose.sqm.yml` e SQM operativo. Verifica prima le sonde, la telefonia locale, il watchdog e il DDNS (`PDM_DDNS_STATUS`, `PDM_DDNS_OWNERS`). `PDM_QMI` deve essere un dispositivo locale come `/dev/cdc-wdm0` e corrispondere a `PDM_CONTROL_PORT=cdc-wdm0` e alla stessa radio di `PDM_WWAN`. Il proxy hotplug da solo non basta.

- Imposta `WWAN_BAND_POLICY=adaptive` nel file `.env`. Con `SQM_DEGRADE=0` osservi il confronto. Per autorizzare i cambi servono `SQM_DEGRADE=1` e `PDM_HEAL_ACTIONS=true`. Quest’ultimo abilita anche le riparazioni già configurate. Se usi il filtro dei socket, rigenera e ricarica le regole dopo le modifiche a Compose. Applica la configurazione ai servizi interessati.
- Lascia `SQM_TRIALS=off` per usare lo storico senza avviare prove automatiche. Con `active` il supervisore può misurare il profilo attivo quando mancano dati. Con `pair` può anche provare temporaneamente un’alternativa e confrontarla sullo stesso server. Per le prove servono `PDM_ACTIONS=true` e il pannello compilato con `PDM_SPEEDTEST=true`. Verifica prima licenza e condizioni della CLI Ookla. Di norma è consentita una sessione automatica ogni 24 ore, con una o due prove e CAKE attivo. Il supervisore interrompe ogni prova quando rileva 50 secondi o 350 MB di traffico sulla WAN. I contatori sono campionati e il consumo effettivo può superare la soglia.
- Per ogni profilo usa la stessa ora locale degli ultimi sette giorni e almeno due giorni validi. Calcola la mediana dei P95 giornalieri con almeno 30 misure per direzione. La latenza è la media dei due P95 sotto carico. Esclude le importazioni parziali. Una prova automatica completa può coprire un giorno mancante, senza contarlo due volte. Il punteggio assegna 55 punti al download, 30 all’upload e 15 alla latenza. Per ogni velocità divide il valore per il massimo del confronto. Per il ritardo divide il minimo per il valore misurato.
- Serve un vantaggio relativo **superiore al 15%**. Dopo un cambio basato sullo storico controlla il traffico reale per almeno cinque minuti. Se manca la conferma entro mezz’ora o il risultato è insufficiente, richiede il ripristino alla prima occasione sicura. In modalità `pair` torna indietro anche se la seconda prova è incompleta o il server cambia. Attende almeno un’ora fra decisioni concluse e nuove selezioni, con al massimo due nuove selezioni in 24 ore. Il passaggio da B3 a multibanda richiede un passaggio intermedio su B7.

Il supervisore attende una linea stabile e libera, n78 presente, DDNS sincronizzato e telemetria recente. Chiamate, sessioni interattive rilevate e test in corso rinviano le operazioni, incluso il ripristino. Senza storico di altri profili, con `off` o `active` può restare indefinitamente sul profilo attuale. Non richiede rinnovi IP. Cambiare banda può comunque interrompere la connessione o cambiare l’IP. Per disattivare la selezione, attendi la fine di una prova e ripristina la politica precedente e `SQM_TRIALS=off`. La disattivazione non forza una banda.

### Settimana di apprendimento

Con `SQM_TRIALS=pair`, imposta in `.env` la data del primo giorno in `SQM_LEARN_FROM` (formato `AAAA-MM-GG`) e applica la configurazione a `self-healing`. Verifica il fuso orario del servizio. Una data vuota, errata o scaduta mantiene il limite ordinario. La configurazione pubblica lascia le prove spente.

Per sette giorni di calendario il supervisore può confrontare i profili due volte nelle ultime 24 ore, una volta tra le **09:00 e le 10:00** e una tra le **21:00 e le 22:00**, a distanza di almeno otto ore. Per ciascuna fascia sceglie prima l’alternativa con meno giorni validi, poi quella provata meno di recente. Il limite complessivo resta di due nuove selezioni in 24 ore, comprese quelle suggerite dallo storico. Due coppie possono consumare circa 1,4 GB al giorno.

Il supervisore prenota il tentativo prima della prima misura. Anche un tentativo interrotto consuma il suo posto. Riserva gli ultimi 15 minuti per completare il confronto. Se la linea è occupata, salta la fascia senza recuperarla. Se la seconda prova non può partire in tempo dopo un cambio, chiede il ripristino appena è sicuro. Le stesse protezioni valgono per entrambe le fasce.

In **Connessione** controlla il giorno di apprendimento, la data di ritorno alla frequenza ordinaria e la prossima possibilità di avvio in ora locale del modem. All’ottavo giorno torna il limite di una coppia ogni 24 ore dall’ultimo tentativo. Riavvii e aggiornamenti mantengono le date. Non servono timer aggiuntivi.

Una seconda lettura dopo 250 ms distingue una connessione SSH in uscita chiusa senza dati da una sessione persistente e ricompone un messaggio periodico del relay locale arrivato in due parti. Se mancano dati o si rileva attività, la prova resta bloccata. La voce **Ultima prova interrotta** conserva un motivo sintetico, data e profilo, senza indirizzi o testo della sessione. I limiti restano 50 secondi e 350 MB per prova.

### SSH locale durante le misure

Se un sistema di inventario apre periodicamente SSH, puoi consentire alla singola misura automatica già avviata di terminare. La decisione riguarda la provenienza della connessione TCP, indipendentemente da utente e chiave. Non modifica gli accessi SSH. L’impostazione predefinita continua a proteggere tutte le sessioni.

Nell’overlay SQM configura il file privato `.env` come nell’esempio fittizio. Usa l’IPv4 del modem, una o più reti private distinte in formato CIDR senza spazi e la porta SSH effettiva. Escludi la rete di transito del router e le reti VPN. Su [Pi-Dock-Wifi](https://github.com/citroale90/pi-dock-wifi/blob/main/docs/it/RETE.md#ssh-verso-pi-modem) imposta gli stessi tre valori se il NAT nasconde l’origine.

```dotenv
SQM_SSH_LAN_IP=10.80.0.1
SQM_SSH_LAN_CIDRS=10.21.0.0/24,10.22.0.0/24
SQM_SSH_PORT=22
```

Verifica sul modem che `ip route get 10.21.0.5` e `ip route get 10.22.0.5` tornino tramite il router. Se manca una rotta, predisponila nella configurazione persistente della tua rete prima di togliere il NAT. Non usare l’IP comune del router come rete locale attendibile. Se una VPN o un proxy presenta lo stesso indirizzo di un client ammesso, lascia disattivata l’opzione.

| Sessioni rilevate | Avvio e cambio banda | Misura automatica in corso |
|---|---|---|
| Solo SSH locale riconosciuto | In attesa | Prosegue |
| SSH via VPN, origine nascosta, altra sessione interattiva o relay attivo | In attesa | Si interrompe |
| SSH locale insieme ad accesso remoto, telefonata o dati non verificabili | In attesa | Si interrompe |

Per verificare senza traffico di prova, apri una nuova sessione SSH diretta. In **Connessione** attendi la dicitura **SSH locale**. Ripeti tramite VPN e controlla che la dicitura scompaia. Le connessioni già aperte possono mantenere il vecchio NAT. Per tornare alla modalità prudente svuota i due campi LAN e ricrea `self-healing`, poi disattiva l’eccezione sul router. Nessuna modifica alle impostazioni del server SSH.

### Come leggere il confronto

In **Connessione** controlla il profilo attivo, la modalità di prova e il motivo dell’attesa. Con i valori predefiniti anche una sessione SSH inattiva resta protetta. Per il solo relay locale sulla porta configurata, dopo 90 secondi di osservazione il supervisore distingue le connessioni inattive e i piccoli messaggi periodici dal traffico di una sessione. Dati mancanti, una nuova connessione o altro traffico sospendono la selezione. Il controllo usa contatori in memoria.

Lo storico degli speedtest mostra profilo, cella, canali e segnale quando il modem conferma lo stesso contesto radio a inizio e fine prova. Per le misure precedenti il pannello cerca almeno un minuto di osservazioni coerenti per lato, senza chiamate, interruzioni o cambio IP rilevati nella finestra. Lascia senza attribuzione le prove dubbie. Il supervisore riceve solo profilo, orario, velocità e latenza di un massimo di 30 prove manuali recenti con CAKE attivo. Un test completo può coprire un giorno mancante dopo il traffico reale e le prove automatiche. Ogni giorno pesa una sola volta per profilo e fascia oraria.

In **Affidabilità**, con SQM e diagnostica MIMO abilitati, il pannello legge tramite QMI i quattro ricevitori durante download da 10 Mbit/s, anche a pagina chiusa. Confronta gruppi di dieci misure a parità di profilo, cella LTE, canale 5G e fascia di velocità (sotto o da 50 Mbit/s). Evidenzia un ricevitore se resta almeno 10 dB sotto il migliore in almeno otto letture complete su dieci. I layer compaiono solo se misurati dalla diagnostica dal vivo. Uno scarto persistente merita una verifica delle antenne e dei cavi.

Nel registro eventi espandi una disconnessione per vedere la sequenza delle osservazioni disponibili. Il controllo delle rotte Caddy riguarda la configurazione locale. La raggiungibilità dall’esterno richiede una verifica separata. Il pannello conserva le nuove osservazioni per 30 giorni nello stesso database di affidabilità.

## Aggiornamento selettivo

Da `modem-services`, con il client Docker Compose collegato al motore corretto, esegui il controllo e poi scegli se aggiornare.

```sh
python3 -IB ops/update.py modem-ui --engine podman
python3 -IB ops/update.py modem-ui --engine podman --apply
```

Per Docker ometti `--engine podman`. Sono ammessi un servizio alla volta tra `modem-ui`, `autoheal` e `self-healing`. Il controllo verifica Compose, identità, hash di configurazione, stato iniziale, dispositivi e mount. Le porte pubblicate richiedono revisione manuale. Prima dell’applicazione verifica che non ci siano chiamate o manutenzioni in corso.

L’applicazione ricostruisce solo l’immagine locale e conserva un tag di recupero. Al fallimento del controllo ripristina l’immagine precedente e verifica il servizio. La procedura non modifica i sorgenti, il file di ambiente o gli override. Il ripristino dell’immagine non annulla modifiche ai file montati o migrazioni dei dati. Conserva una copia separata delle personalizzazioni. Se il ripristino fallisce, verifica il registro locale e il tag indicato dal comando prima di ulteriori interventi.

## Radio e latenza

Nel pannello web, apri **Affidabilità → Radio e latenza**. Con SQM e servizio telefonico attivi, ogni campione con stato di chiamata verificato può contribuire alla mediana e al 95° percentile della latenza WAN. Il p95 compare da 20 misure valide per gruppo. Il confronto usa la risposta più rapida tra le sonde disponibili. Un’interruzione senza risposta resta nel calcolo della disponibilità.

| Gruppo | Condizione |
| --- | --- |
| A riposo | Nessuna chiamata, download sotto 5 Mbps e upload sotto 1 Mbps |
| Sotto carico | Nessuna chiamata, almeno 20 Mbps in download o 5 in upload |
| Chiamata | Chiamata confermata, sotto entrambe le soglie di carico |
| Chiamata sotto carico | Chiamata confermata e almeno una soglia di carico raggiunta |

Il traffico intermedio fuori chiamata e i dati con stato telefonico ignoto restano fuori dai quattro gruppi. La tabella SQLite aggiuntiva conserva istante, stato booleano e RSRQ per 30 giorni. I dati precedenti conservano la loro validità per la disponibilità WAN. Per confrontare le antenne usa le medie RSRQ e SINR dello stesso profilo con campioni freschi, a parità di fascia oraria e carico. Sposta una sola antenna alla volta. Questi confronti lasciano invariati CAKE e bande.

## Controlli locali

Comandi da `modem-services`. Usa `PDM_REPORTS=./local/observe` nel file `.env` e ricrea i servizi interessati quando cambia il mount. La dashboard legge il riepilogo per sette minuti. Il processo di osservazione passiva resta separato dal controllo che accede al motore.

```sh
umask 077
mkdir -p local/observe
cp -n ops/assurance.example.json local/assurance.json
```

Su Linux verifica che il pannello possa leggere i rapporti e che il supervisore possa scriverli. Con motore rootful senza rimappatura, container con UID 0 e directory dell’operatore in modalità 0700, concedi l’accesso mirato con `setfacl -m u:0:rwx local/observe` se necessario. Con rimappatura usa l’UID effettivo sull’host. Il mount del pannello resta in sola lettura. Non estendere i permessi alla directory `local/` o alla mappa privata.

Modifica la [mappa di esempio](assurance.example.json) nella copia privata. Elimina le sezioni che non usi. `scan` legge il risultato di ClamAV e `delivery` legge la coda del [supervisore CrowdSec](../crowdsec/README.md). Per un’installazione ntfy esterna indica `docker` o `podman`, il nome del container e per ogni account dedicato i topic **finali**, dopo eventuali regole di instradamento. Non inserire password o token.

Esegui `python3 -IB ops/check_access.py` come operatore autorizzato al motore. Verifica le regole esplicite di sola scrittura. Il controllo riutilizza un esito positivo per 15 minuti e salva solo stati, tempi e codici in `local/observe/assurance.json`. Se mancano permessi, rivedi prima la mappa. Solo `python3 -IB ops/check_access.py --grant-missing` aggiunge i diritti mancanti su topic esatti per account esistenti. Account amministrativi, regole extra e wildcard richiedono revisione manuale. Il comando non revoca permessi e non invia messaggi.

Se usi il timer di sicurezza, ripeti `sh services/self-healing/security/install.sh` dopo avere aggiornato i file. Il controllo facoltativo viene eseguito dopo la supervisione. Rimuovi eventuali vecchi override duplicati di questo controllo. In alternativa pianifica il comando di sola lettura ogni due minuti. Per disattivarlo sposta la mappa fuori da `local/assurance.json` e sospendi eventuali esecuzioni separate.

Dopo il primo controllo esegui le verifiche per i servizi abilitati.

```sh
docker compose exec -T modem-ui test -r /run/pdm-report/assurance.json
docker compose exec -T self-healing test -w /run/pdm-report
```

### Scansione facoltativa

Lo stack [ClamAV e Ofelia](antivirus/compose.yaml) è separato. Avvia il primo collaudo con una directory di prova e un utente ordinario su Linux. Mantieni le tre variabili per i successivi comandi. Il primo avvio richiede accesso a Internet per le firme.

```sh
mkdir -p local/antivirus/results local/antivirus/schedule local/scan-example
printf '%s\n' 'ClamAV sample' > local/scan-example/sample.txt
export AV_SCAN_ROOT="$PWD/local/scan-example" AV_UID="$(id -u)" AV_GID="$(id -g)"
docker compose -f ops/antivirus/compose.yaml config -q
docker compose -f ops/antivirus/compose.yaml up -d --build
docker compose -f ops/antivirus/compose.yaml ps
touch local/antivirus/schedule/request
```

Attendi il caricamento delle firme e verifica `local/antivirus/results/status.json`. Il controllo di salute richiede PONG e firme giornaliere di età inferiore a sette giorni. Il test iniziale può già essere partito nella finestra di recupero. Tra due tentativi devono passare sei ore. Ofelia, senza rete o socket del motore, richiede una scansione il lunedì alle 03:00 UTC. Dopo otto giorni senza successo il recupero avviene tra le 01:00 e le 06:00 UTC. Un rilevamento richiede esame manuale. La scansione conserva i soli conteggi, tempi ed esiti, dura al massimo dieci ore e usa al massimo una CPU. Nessun file rilevato viene eliminato.

Scegli una directory esplicita, leggibile e priva di socket amministrativi. Modifica `AV_SCAN_ROOT` e ripeti `up -d`. Il bind è in sola lettura, la scansione resta sul filesystem selezionato. Per la radice Linux esamina prima i mount sensibili e usa anche `-f ops/antivirus/host-root.yaml` dopo aver creato `local/antivirus/empty-run` vuota per mascherare `/run`. L’accesso alla radice espone file riservati allo scanner. Per rendere ripetibile la versione di Ofelia imposta `AV_SCHEDULER_IMAGE` a un digest verificato. Per fermare lo stack usa gli stessi file con `down` e conserva il volume delle firme.

## Filtro dei socket

Il [file aggiuntivo](../compose.guard.yml) abilita la gestione del pannello e sostituisce i bind sul motore con directory separate in sola lettura. Il servizio sul sistema ospitante conserva i privilegi del motore. I log consultabili e i metadati possono contenere dati sensibili. Limita l’accesso al pannello. Il filtro non isola servizi che possiedono già privilegi host.

1. Usa Linux, Compose, awk, Python 3.11+ e Go 1.22 o successivo. Abilita l’avvio persistente delle unità utente. Aggiungi `compose.guard.yml` in fondo a `COMPOSE_FILE` in `.env`, per esempio `COMPOSE_FILE=docker-compose.yml:compose.guard.yml`. Mantieni gli altri file necessari. Con motore rootful imposta `PDM_GUARD_GID` al GID numerico del gruppo primario dell’operatore, preferibilmente dedicato. Con namespace utente verifica la mappatura. Il genitore privato resta 0700, le directory dei ruoli 0710 e i socket 0660.
2. Genera la politica. Per Beszel esterno aggiungi `--beszel` e monta soltanto `local/guard/beszel-agent` in sola lettura, indicando al client il suo `engine.sock`. Questa opzione consente lettura di statistiche, log, processi e metadati di tutti i container.

```sh
umask 077
mkdir -p local/guard
chmod 700 local/guard
docker compose config -q
python3 -IB ops/guard/generate.py
(cd ops/guard && go test ./... && go build -trimpath -o ../../local/guard/broker .)
```

3. Esamina `policy.next`. L’interfaccia eredita i servizi visibili, le azioni esplicitamente abilitate e i comandi diagnostici previsti. Il supervisore può riavviare solo i servizi riparabili con azioni abilitate. Autoheal può riavviare una sola volta per autorizzazione un ID osservato come non sano con etichetta `pdm.autoheal=true`. La politica scade per quell’ID dopo due minuti. Per la prima installazione adatta i percorsi e `PDM_ENGINE_SOCKET` nell’[unità utente](guard/pdm-guard.service). Il modello usa Podman rootful. Per Docker seleziona il socket Unix corretto.

```sh
mv local/guard/policy.next local/guard/policy.json
mkdir -p ~/.config/systemd/user
install -m 600 ops/guard/pdm-guard.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now pdm-guard.service
systemctl --user status pdm-guard.service
curl -fsS --max-time 4 --unix-socket local/guard/modem-ui/engine.sock http://localhost/_ping
docker compose --dry-run up -d
```

4. Verifica la risposta `OK` e il piano. In manutenzione ricrea solo i servizi attivi coinvolti con `docker compose up -d --no-deps` seguito dai loro nomi. Verifica stato, log del filtro e diagnostica. Dopo modifiche a nomi, permessi, moduli o programmi diagnostici rigenera e confronta la politica, conserva la precedente e riavvia il filtro dopo la sostituzione. Per tornare indietro ripristina la politica precedente oppure ripristina la configurazione Compose salvata, ricrea i soli consumatori e disattiva il filtro dopo averli scollegati. Controlla i privilegi dei socket ripristinati.

## Diagnostica 3.21

- **Latenza.** La riga sotto carico comprende tre gruppi disgiunti. Solo download, solo upload ed entrambe le direzioni usano le soglie di 20 e 5 Mbps. Le righe di chiamata restano separate. La colonna oltre 100 ms conta campioni, il p95 richiede almeno 20 misure per gruppo.
- **CAKE.** Con `SQM_DOWN_MODE=full` il campo `shadow_down` di `GET /api/sqm` stima il limite che proporrebbe il regolatore. Un valore nullo indica che non propone un limite. Il calcolo lascia libero il download. In `autorate` il regolatore conserva il picco di riferimento durante il trasferimento e rivaluta la capacità dopo 30 secondi senza variazioni del limite sotto congestione. Per un confronto usa finestre con segnale e carico simili, valuta velocità utile e latenza e conserva il profilo iniziale se il beneficio non si ripete.
- **Memoria.** L’osservatore distingue swap logica, RAM compressa occupata da zram, scambi nell’intervallo, attesa per memoria e arresti OOM. I picchi durante la scansione dipendono dai campioni disponibili dal suo avvio. Se mancano dati, verifica le sorgenti prima di cambiare i limiti. Puoi indicare il rapporto dello scanner con `PDM_SCAN_STATUS` nell’unità dell’osservatore.
- **Servizi.** Il pannello condivide le letture contemporanee dell’elenco e indica l’età dell’ultimo successo quando disponibile. Le azioni non si basano su una lista scaduta. Il filtro dei socket registra le letture di stato da un secondo in su per ruolo e tipo, senza parametri. Se usi il socket diretto controlla i permessi di gruppo di Autoheal dopo la rimozione delle capability. Il filtro rimane consigliato.
- **Processi.** Il supervisore antivirus raccoglie i figli terminati. Per il proxy segui [Caddy e init](#caddy-e-init).
- **Registri.** Se Podman scrive gli stessi controlli nel journal e in syslog, puoi [filtrare la seconda copia](#podman-e-syslog).

## Caddy e init

Il nuovo `.env.example` propone `PDM_CADDY_INIT=true`. Caddy resta facoltativo. Quando lo abiliti, il processo init del runtime riceve i segnali e raccoglie i processi orfani terminati. Con un vecchio `.env` che omette la variabile o la lascia vuota, Compose mantiene `false`. Per attivare la funzione aggiungi la riga al file esistente.

Prima di ricreare il proxy, verifica il supporto di init con l’immagine locale già compilata. Da `modem-services`, usa il motore della tua installazione (`podman` oppure `docker`).

```sh
podman run --rm --network none --pull=never --init --entrypoint /bin/sh \
  localhost/pi-modem-caddy:local -ec 'cat /proc/1/comm && caddy version'
```

Se Podman segnala che manca il programma init, installa `catatonit` tramite la distribuzione e ripeti il controllo oppure imposta `PDM_CADDY_INIT=false`. Usa il client Compose collegato allo stesso motore. Salva la configurazione precedente e pianifica una breve interruzione HTTPS. Con `CADDY=1` e l’immagine già presente, applica solo la modifica al proxy.

```sh
docker compose config --quiet
docker compose up -d --no-deps --no-build --pull never --force-recreate caddy
docker compose exec -T caddy cat /proc/1/comm
docker compose ps caddy
```

Con Podman puoi vedere `podman-init` come PID 1. Verifica lo stato `healthy`, le risposte HTTPS dei servizi abituali e, se configurato, CrowdSec con `python3 -B crowdsec/manage.py observe`. Per tornare indietro ripristina il valore precedente e ripeti la ricreazione selettiva.

## Podman e syslog

Il [filtro facoltativo](35-pdm-podman.conf) riguarda solo gli eventi `container health_status` di Podman con esito `healthy`, zero errori consecutivi e priorità `notice`, `info` o `debug`. Passano ancora i controlli negativi, gli avvisi, gli errori, gli avvii e gli arresti. Anche il primo successo dopo un guasto resta nel journal. La regola agisce sulle nuove scritture e non elimina i file precedenti.

1. Verifica che il journal conservi gli eventi per il tempo necessario e che syslog ne riceva una seconda copia. Per consultare lo storico usa `journalctl -t podman PODMAN_EVENT=health_status --since '10 minutes ago'`.
2. Controlla l’ordine delle regole. `stop` interrompe **tutte** le azioni successive per gli eventi selezionati. Installa il filtro dopo le destinazioni di sicurezza e prima della copia generale di syslog solo se nessuna destinazione successiva richiede quegli eventi.
3. Dalla cartella `modem-services` esegui il test su socket privato. Se il sistema limita l’accesso di rsyslog ai file temporanei, usa la prova isolata del [workflow](../../.github/workflows/ci.yml) mantenendo le protezioni dell’host. Conserva una copia di ogni configurazione da sostituire.

```sh
python3 -IB tests/check_rsyslog.py
sudo install -m 0644 ops/35-pdm-podman.conf /etc/rsyslog.d/35-pdm-podman.conf
sudo rsyslogd -N1 && sudo systemctl restart rsyslog.service
```

Controlla che i successi continuino nel journal, che spariscano i duplicati in syslog e che gli altri messaggi arrivino normalmente. Se la validazione fallisce o per annullare, sposta il nuovo file fuori dai percorsi inclusi, ripristina l’eventuale copia precedente e ripeti il controllo prima di riavviare rsyslog.

## Verifica della copia

Nell’unità dell’osservatore, `PDM_EXPORT_MARKER` può indicare un file con l’istante Unix dell’ultima esportazione riuscita. `PDM_EXPORT_STATUS` accetta una ricevuta JSON con `state` (`preparing`, `running`, `success`, `failed`), `started_at`, `completed_at` e, se disponibili, `phase` e `phase_at` in formato ISO 8601 con fuso orario per le date. Il journal registra la durata tra i passaggi osservati. Senza fasi intermedie conosce solo il totale. Un passaggio più breve del campionamento può sfuggire.

Sul server di backup usa una copia già completata, in sola lettura. Esempio dalla cartella `modem-services` con `EXPORT` impostato sulla radice esportata del progetto.

Il Compose standard usa il volume `dashboard`. L’esempio presuppone che il backup ne abbia esportato il contenuto in `services/modem-ui/data/`. Se il tuo strumento usa un’altra struttura, adatta i percorsi relativi nel comando e nel servizio. Non usare il volume attivo.

```sh
python3 -IB ops/restore_check.py "${EXPORT:?}" \
  services/modem-ui/data/reliability.sqlite3 services/modem-ui/data/modem-ui.sqlite3 \
  --require docker-compose.yml --report ./restore.json
```

Il test esegue `integrity_check` su copie temporanee, controlla la presenza delle tabelle e rifiuta database non autonomi, oltre 512 MiB o più vecchi di 192 ore. Adegua l’età con `--max-age-hours`. Aggiungi `--require` per ogni file indispensabile, compresa la policy del filtro se la conservi nel backup. Il test non prova un ripristino completo del sistema o di PostgreSQL.

Per il controllo settimanale facoltativo copia lo script in `/usr/local/lib/pi-modem/`, le due unità `restore-check.*` in `/etc/systemd/system/` e imposta `EXPORT=/mnt/backup/modem-services` in `/etc/pi-modem-restore.conf`. Usa un percorso leggibile dall’utente dinamico, senza rendere pubblici i backup. Se necessario usa un gruppo dedicato in `SupplementaryGroups`. Verifica prima il servizio con `systemctl daemon-reload` e `systemctl start restore-check.service`, poi `systemctl enable --now restore-check.timer`. Pubblica sul modem solo il rapporto `/var/lib/pi-modem-restore/restore.json` tramite il tuo canale protetto, come `local/observe/restore.json` leggibile dal pannello. Scade dopo 31 giorni. Per sospendere usa `systemctl disable --now restore-check.timer`.

## Recuperare lo storico esistente

I file locali del modem vengono letti automaticamente. Per importare anche le coppie di perdita e ritorno del collegamento dai file `kern.log*` e i riavvii L2 da `logs/healing.log*`, esegui una sola volta dalla directory `modem-services` sull’host. Sostituisci `eth0` con la porta fisica verso il router. Servono l’accesso in lettura ai log e lo stesso fuso orario usato dal supervisore. Conserva una copia del precedente import prima di ripetere l’operazione. Il file contiene solo orari, categorie ed esiti degli ultimi 30 giorni.

```bash
umask 077
mkdir -p local/observe
tmp=$(mktemp local/observe/events.XXXXXXXX)
python3 -IB ops/import_events.py --lan eth0 > "$tmp" &&
    mv "$tmp" local/observe/reliability-history.json
```
