# CrowdSec per modem-services

[English](README.en.md) · [Configurazione di esempio](policy.example.yaml) · [Guida generale](../../docs/it/GUIDA.md)

Il Compose compila **Caddy con il modulo CrowdSec incluso** quando si seleziona Caddy. La demo iniziale resta indipendente. Il Caddyfile locale non carica il filtro. Per attivarlo occorrono un'identità web e la direttiva `crowdsec` nei siti da proteggere. Il modulo non abilita automaticamente il WAF AppSec.

## Quali blocchi vengono applicati

| Evento | Comportamento |
| --- | --- |
| `crowdsecurity/http-crawl-non_statics` su un singolo IP con remediation attiva | Decisione `throttle` su tutti i siti con il filtro, HTTP 429 con Retry-After |
| Recidiva sullo stesso IP e scenario nelle ultime 24 ore | 5 minuti, 30 minuti, 2 ore e poi 24 ore |
| Altri scenari, autenticazioni, CVE e intervalli di rete | Profili nativi conservati. Il firewall applica solo `ban` |
| Avatar Nextcloud Mail, opzionale | Solo GET con indirizzo codificato, host esatto, nessuna query e stato 200, 204, 304 o 499 vengono classificati come immagini |

Il filtro opera per IP. Un indirizzo mobile condiviso può rappresentare più dispositivi. Nessuna esenzione per operatore, cookie o user-agent. Un ban di rete resta efficace anche per i servizi esterni al filtro HTTP. Il parser degli avatar lascia invariati i controlli di accesso e gli errori. La revoca manuale conserva la cronologia.

## Prima installazione

Eseguire da `modem-services` su Linux con Python 3.11+, PyYAML, Compose e il client del motore. Chi usa il socket del motore amministra l'host. Tenere un accesso locale di recupero. Il firewall richiede iptables e ipset disponibili nel kernel. Prima di abilitare il firewall verificare la compatibilità con le regole e le catene esistenti.

1. Partire da `.env.example` se manca `.env`. Impostare `CADDY=1` e `CROWDSEC=1`. Lasciare vuoto `FIREWALL` fino alla registrazione. Il laboratorio usa anche l'immagine del pannello. Mantenere i nomi predefiniti oppure adeguare i nomi in YAML. Usare `engine: podman` quando il client nativo gestisce i container.

```sh
umask 077
mkdir -p local
test -e local/crowdsec.yaml || cp crowdsec/policy.example.yaml local/crowdsec.yaml
docker compose build caddy
docker compose up -d caddy crowdsec
docker compose exec -T crowdsec cscli lapi status
docker compose exec -T caddy caddy list-modules | grep -Fx http.handlers.crowdsec
python3 -B crowdsec/manage.py register
```

2. Attendere la disponibilità della LAPI prima di registrare le identità. Il comando `register` scrive la chiave web nel volume Caddy con permessi privati. Per una nuova identità firewall eseguire `docker compose exec -T crowdsec cscli bouncers add pdm-firewall -o raw` in un terminale privato e salvare il risultato esclusivamente in `PDM_BOUNCER_KEY` nel file `.env` con permessi 600. Conservare un'identità già registrata e indicarne il nome in YAML. Mai condividere le due chiavi. Evitare di pubblicare l'output espanso di Compose.
3. Per HTTPS privato adattare [Caddyfile.example](Caddyfile.example) in `local/Caddyfile`. Configurare certificato e chiave come nella [guida HTTPS](../../android/README.md), `PDM_HOST`, `PDM_TLS_BIND`, `PDM_TLS_DIR` e `PDM_CADDYFILE=./local/Caddyfile`. Mantenere il pannello su una rete fidata e predisporre autenticazione prima di qualsiasi esposizione esterna. Su siti preesistenti integrare il blocco globale e la direttiva HTTP mantenendo TLS, autenticazione, AppSec e le route. Escludere dal filtro web gli endpoint VPN se devono restare raggiungibili durante un 429. Il controllo `minimum_handlers` conta i gestori HTTP. Verificare anche la selezione dei siti.
4. Impostare `FIREWALL=1` e verificare il piano prima della ricreazione. La configurazione predefinita [firewall.yaml](firewall.yaml) viene montata in sola lettura. Per configurazioni proprie usare `PDM_FIREWALL_CONFIG`. Conservare il solo tipo `ban` e almeno INPUT e FORWARD. Controllare anche DOCKER-USER se presente. Attendere almeno due intervalli di polling dopo l'avvio.

```sh
docker compose config -q
docker compose --dry-run up -d
docker compose up -d caddy crowdsec crowdsec-firewall-bouncer
python3 -B crowdsec/manage.py plan
python3 -B crowdsec/manage.py lab
python3 -B crowdsec/manage.py apply
python3 -B crowdsec/manage.py check
```

## Opzioni e manutenzione

Modificare solo `local/crowdsec.yaml` e ripetere piano, applicazione e controllo. Il gestore conserva le durate native e rifiuta profili incompatibili o notifiche personalizzate non gestite. Con `web.scenarios: []` anche il crawl torna ai profili ordinari. Le durate accettano interi con suffisso s, m o h. La chiave web e l'intervallo di polling sono definiti nel Caddyfile. Mantenere i periodi di polling sotto i 35 secondi per la verifica di attività.

- **Mail**. Impostare `mail.hostname` e `mail.enabled: true`. I test simulano 128 richieste con `cscli explain`. Per disinstallare il parser disattivarlo mantenendo lo stesso nome e host prima di modificarli.
- **Avvisi**. Attivare `notifications.enabled` solo se esiste nel volume `/etc/crowdsec/notifications/` il file del plugin HTTP ntfy indicato nel YAML. Usare lo stesso nome, POST, URL HTTPS sul dominio configurato e intestazione Authorization di tipo Bearer. Il token e il canale rimangono nel file privato. Verificare che il plugin HTTP sia installato. Il corpo contiene solo tipo e durata. Nessuna notifica reale di prova.
- **Revoca locale**. `python3 -B crowdsec/manage.py list` mostra gli ID, gli IP e la durata residua dei blocchi web locali. `python3 -B crowdsec/manage.py revoke-web ID IP` richiede entrambi i valori e rifiuta ban, CIDR, decisioni esterne e altri scenari. Attendere il polling.
- **Ripristino**. `apply` salva i file cambiati in `local/crowdsec-state/`, valida prima di ricaricare il solo CrowdSec e tenta il ritorno automatico in caso di errore. `python3 -B crowdsec/manage.py rollback ID` verifica le impronte e ripristina i file gestiti. Conservare anche la versione corrispondente del YAML locale. Il rollback non sostituisce le chiavi né modifica il firewall o il Caddyfile.
- **Aggiornamenti**. Conservare `.env`, `local/`, configurazioni private, database CrowdSec e volumi Caddy. Installare il modulo aggiornato col Compose principale, senza il vecchio override di build. Controllare il piano, ricompilare Caddy con `docker compose build --pull caddy`, quindi ricreare i servizi interessati in manutenzione. Evitare la rimozione dei volumi. Ripetere `check` e `lab`. Il laboratorio richiede la politica progressiva e usa container temporanei su loopback, chiavi fittizie, un ricevitore locale e un firewall in uno spazio di rete separato.

[Profili CrowdSec](https://docs.crowdsec.net/docs/local_api/profiles/format/) · [Identità dei componenti](https://docs.crowdsec.net/docs/local_api/bouncers/) · [Modulo Caddy](https://github.com/hslatman/caddy-crowdsec-bouncer)
