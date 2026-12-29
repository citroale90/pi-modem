# Pi Modem · Piastre e supporti per antenne

[English](README.en.md) · [Pi Modem](../../README.md) · [Guida illustrata R3.1 e dima A4](shelf-r3.1/Montaggio-R3.1.pdf)

Per la torre con Raspberry Pi 5 stampa **una base e una delle due piastre superiori**. La mensola orientabile è un progetto separato per quattro antenne con piede. Per installare il software puoi fare a meno di tutte le parti stampate.

## Piastre della torre

![Vista dall’alto dei due STL. A sinistra quattro fori incisi ANT2 e ANT3 in alto, ANT0 e ANT1 in basso. A destra cinque fori senza scritte.](plates/compare.svg)

Gli anelli verdi evidenziano i passaggi SMA. La vista deriva dagli STL e serve per confrontare i modelli.

| Pezzo | Come riconoscerlo | Sorgente | Stampa |
|---|---|---|---|
| **4 antenne con sigle** | ANT0–ANT3 incise di 0,4 mm. Interasse 84 × 84 mm | [SCAD](plates/placca_5g_ant0_ant3.scad) | [STL](plates/placca_5g_ant0_ant3.stl) |
| **5 antenne senza sigle** | Disposizione 3 + 2. I due fori laterali della fila da tre rientrano di 16 mm in X e 12 mm in Y rispetto alla prima revisione | [SCAD](plates/placca_antenne_5g.scad) | [STL](plates/placca_antenne_5g.stl) |
| **Base Raspberry Pi 5** | Fori scheda Ø3,2 mm su 58 × 49 mm. Verifica gli interassi prima di riutilizzare una base precedente | [SCAD](plates/placca_base_pi.scad) | [STL](plates/placca_base_pi.stl) |

Tutte e tre le piastre misurano **156 × 126 × 2 mm**. I quattro distanziali M2,5 passano in fori Ø3 mm a 7 mm dai bordi, con interassi 142 × 112 mm. Le piastre superiori hanno un’apertura centrale Ø38 mm, fori ventola Ø3,4 mm su 32 × 32 mm e fissaggi del supporto su 60 × 50 mm.

- **Prima di stampare** misura il filetto SMA e lo spazio necessario per dado e rondella. Il diametro nominale è 6,5 mm. Il profilo poligonale degli STL ammette un cerchio inscritto di circa 6,24 mm prima delle tolleranze di stampa. Fai una prova su un singolo foro se sei vicino al limite.
- **Prima di cablare** confronta le sigle con le porte del tuo modem. Sono riferimenti meccanici. Puoi cambiare gli indici `porta_*` nello SCAD senza spostare i fori. Per riprodurre le incisioni usa Liberation Sans Bold.

## Fermagli per i quattro coassiali

[Progetto P2S](clips/Fermagli-5G-P2S.3mf) · [SCAD](clips/Fermagli.scad) · [6 STL](clips/STL)

<p align="center">
  <a href="clips/Coppie.png"><img src="clips/Coppie.png" width="48%" alt="Barrette separate per le due coppie di cavi"></a>
  <a href="clips/Montaggio.png"><img src="clips/Montaggio.png" width="48%" alt="Telaio unico con quattro fermagli"></a>
</p>

1. Misura la guaina sul tratto libero. Il modello è per Ø2,5 mm. Prova il piatto 1 in PLA per gli ingombri e il 2 in PETG-GF per la flessione. Inserisci il cavo di lato. Deve scorrere senza segni o schiacciamenti.
2. Scegli il piatto 4 per due barrette a quote diverse, una per ANT0–ANT1 e una per ANT2–ANT3. Usa il telaio del piatto 3 se i quattro tratti rettilinei sono alla stessa altezza.
3. Il piatto 5 riunisce una guida di transizione e due guide compatte. Il 6 offre due guide per biadesivo. Lascia libero il flusso della ventola e mantieni i connettori senza trazione. Questi fermagli servono solo a guidare i cavi.

## Mensola orientabile R3.1

**[Guida di montaggio in italiano](shelf-r3.1/Montaggio-R3.1.pdf)** · [English guide](shelf-r3.1/Assembly-R3.1.pdf) · [SCAD](shelf-r3.1/Mensola.scad) · [14 STL](shelf-r3.1/STL)

<p align="center">
  <a href="shelf-r3.1/Orientata.png"><img src="shelf-r3.1/Orientata.png" width="48%" alt="Mensola orientata su staffa e contropiastra"></a>
  <a href="shelf-r3.1/Aperta.png"><img src="shelf-r3.1/Aperta.png" width="48%" alt="Guscio sollevato per accedere alle quattro sedi"></a>
</p>

Controlla il [piede Ø35 mm](shelf-r3.1/Sede.png), la [sezione della sede](shelf-r3.1/Sezione.png) e lo [snodo](shelf-r3.1/Snodo.png). Per la dima stampa la pagina 5 del PDF in A4 al 100%. Misura la linea di 100 mm e confronta i due centri a 144 mm con la staffa reale.

| Progetto P2S | Cosa stampare |
|---|---|
| [R3.1 completa, 10 piatti](shelf-r3.1/Mensola-R3.1-P2S-10-piatti-12h.3mf) | Piatti 1–4 per le prove in PLA. In PETG-GF, 5 per quattro perni e fermo lungo, 6 per l’asse, 7 per la staffa, 8 per la contropiastra, 9 per il guscio e 10 per la mensola |
| [Staffa 36%](shelf-r3.1/Staffa-R3.1-P2S-36.3mf) | Ricambio singolo con riempimento cubico, come il piatto 7 |
| [Staffa 40%](shelf-r3.1/Staffa-R3.1-P2S-40.3mf) | Stessa geometria, riempimento rettilineo alternativo. Scegli una sola staffa |

Il piatto più lungo del progetto completo richiede circa 11 h 27 min secondo lo slicer. Il riferimento a 12 ore nel nome riguarda il singolo piatto. Servono due bulloni passanti M5, rondelle larghe, dadi autobloccanti, una spina inox Ø8 × 160 mm sotto testa e una coppiglia a R. La spina PLA del piatto 2 serve soltanto per le prove.

### Spina di orientamento in PETG-GF

[Progetto P2S](pin-petg-gf/Spina-R31-P2S.3mf) · [SCAD](pin-petg-gf/Spina-R31.scad) · [3 STL](pin-petg-gf/STL) · [Inserimento](pin-petg-gf/01-Inserimento.png) · [Aggancio](pin-petg-gf/02-Aggancio.png)

Questa variante da collaudare a banco sostituisce solo la spina di orientamento e la coppiglia. **Lascia montati l’asse portante Ø22 e il suo fermo lungo**.

1. Stampa il provino e la forcina del piatto 1. Prova il passaggio in un solo braccio della staffa e l’aggancio a pezzi freddi. Fermati se compaiono crepe, serve forza o la forcina si sfila.
2. Stampa la spina lunga e la sua forcina sul piatto 2. Mantieni la spina distesa al 100%, strati da 0,20 mm, cinque pareti e riempimento pieno.
3. Sostieni la mensola. Infila la spina dall’alto con il piano lungo verso il pannello e la freccia verso il basso, sul lato dell’asse. Controlla che sotto sporgano circa 12 mm. Spingi la forcina dall’asse verso il pannello fino all’aggancio dei due denti. Verifica la ritenuta.

La verifica geometrica copre sette posizioni da −45° a +45° a passi di 15° e l’apertura del guscio da 0° a 90°. Restano da verificare sul pezzo reale la resistenza, l’usura e la tenuta all’esterno.

## File e verifiche

- Apri i 3MF **come progetti** in Bambu Studio. Controlla P2S, ugello da 0,4 mm, PEI testurizzato e materiali assegnati prima di rifare lo slicing. I profili usano TINMORRY PETG-GF White e, dove previsto, Generic PLA. Le piastre della torre sono distribuite in SCAD e STL.
- [Tempi e consumi stimati per piatto](estimates.csv). Lo slicing di tutti i 20 piatti è riuscito. L’avviso CLI `Invalid T command (T65535)` corrisponde al rientro del filamento nell’AMS nel profilo P2S originale, dopo l’ultimo strato. Gli archivi non contengono file G-code pronti per la stampa né credenziali.
- I 26 STL sono stati confrontati con le esportazioni OpenSCAD e i 33 oggetti dei progetti con i rispettivi STL. Se modifichi uno SCAD, rigenera gli STL, sostituiscili nel progetto e controlla di nuovo gli accoppiamenti.
- Per verificare i file scaricati esegui `shasum -a 256 -c SHA256SUMS` da questa cartella. Per esportare una parte singola usa ad esempio `openscad -D 'parte="staffa"' -o staffa.stl shelf-r3.1/Mensola.scad`.
