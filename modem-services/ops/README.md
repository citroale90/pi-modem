# Affidabilità

[Schermata desktop](../../docs/assets/reliability.png) · [Schermata mobile](../../docs/assets/reliability-mobile.png) · [English](README.en.md)

Le schermate usano dati simulati. La vista web è disponibile con il profilo di gestione. Nell’app Android 1.9.2 si apre dalle impostazioni. La panoramica resta dedicata ai valori in tempo reale.

## Come leggere la vista

- Scegli 24 ore, 7 giorni o 30 giorni. Le 24 barre dividono il periodo in intervalli uguali. Il verde indica risposte in tutti i campioni validi, l’ambra almeno una perdita su entrambe le sonde, il grigio nessuna misura valida.
- La disponibilità è la percentuale di campioni validi con almeno una risposta. Il tempo osservato è una stima della copertura basata sulla cadenza nominale di 30 secondi. Una percentuale alta con copertura bassa va interpretata con cautela.
- Due campioni negativi consecutivi confermano un’interruzione delle sonde. Il tempo medio include solo i recuperi osservati in continuità. Un intervallo senza misure interrompe la sequenza. La perdita del pannello, uno spegnimento o CAKE disattivato possono lasciare periodi grigi.
- Il pannello salva i campioni locali per 30 giorni in `/app/data/reliability.sqlite3`. Espone i 32 eventi più recenti nel periodo. La richiesta `GET /api/reliability?days=1` ammette anche 7 e 30. Il registro del supervisore distingue riavvio richiesto, controllo riuscito, errore ed esito non verificabile.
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

## Aggiornamento selettivo

Da `modem-services`, con il client Docker Compose collegato al motore corretto, esegui il controllo e poi scegli se aggiornare.

```sh
python3 -IB ops/update.py modem-ui --engine podman
python3 -IB ops/update.py modem-ui --engine podman --apply
```

Per Docker ometti `--engine podman`. Sono ammessi un servizio alla volta tra `modem-ui`, `autoheal` e `self-healing`. Il controllo verifica Compose, identità, hash di configurazione, stato iniziale, dispositivi e mount. Le porte pubblicate richiedono revisione manuale. Prima dell’applicazione verifica che non ci siano chiamate o manutenzioni in corso.

L’applicazione ricostruisce solo l’immagine locale e conserva un tag di recupero. Al fallimento del controllo ripristina l’immagine precedente e verifica il servizio. La procedura non modifica i sorgenti, il file di ambiente o gli override. Il ripristino dell’immagine non annulla modifiche ai file montati o migrazioni dei dati. Conserva una copia separata delle personalizzazioni. Se il ripristino fallisce, verifica il registro locale e il tag indicato dal comando prima di ulteriori interventi.
