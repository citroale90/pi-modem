// Piastra 5G per quattro antenne. Quote in mm.

/* [Piastra] */
// Stesso ingombro della base Raspberry Pi.
lunghezza_x = 156;
larghezza_y = 126;
spessore = 2;

/* [Antenne 5G] */
diametro_antenne = 6.5;
// Distanza tra i centri di due fori adiacenti, uguale in X e Y.
interasse_antenne = 84;

/* [Sigle incise sul lato antenne] */
profondita_incisione = 0.4;
dimensione_testo = 5;
// Indici delle prese del modem, vista dall'alto con le scritte leggibili.
porta_alto_sinistra = 2;  // [0,1,2,3]
porta_alto_destra = 3;    // [0,1,2,3]
porta_basso_sinistra = 0; // [0,1,2,3]
porta_basso_destra = 1;   // [0,1,2,3]

/* [Fori per viti] */
diametro_viti_ventola = 3.4;
diametro_viti_supporto = 3.0;

/* [Distanziali M2.5] */
diametro_distanziali = 3.0;
// Distanza dei centri dai bordi, come sulla base Raspberry Pi.
rientro_distanziali = 7;

/* [Hidden] */
centro = [60, 50];
angolo = centro - [lunghezza_x, larghezza_y] / 2;

// Apertura ventola e posizioni di fissaggio ricavate dal G-code.
diametro_apertura_ventola = 38;
interasse_viti_ventola = 32;
fori_supporto = [[30, 25], [90, 25], [30, 75], [90, 75]];
fori_ventola = [
    for (dx = [-1, 1], dy = [-1, 1])
        centro + [dx, dy] * (interasse_viti_ventola / 2)
];

// Ogni riga associa direzione X, direzione Y e numero della presa MHF4.
antenne = [
    [-1,  1, porta_alto_sinistra],
    [ 1,  1, porta_alto_destra],
    [-1, -1, porta_basso_sinistra],
    [ 1, -1, porta_basso_destra]
];
assert(profondita_incisione >= 0 && profondita_incisione < spessore,
       "La profondità delle sigle deve essere inferiore allo spessore.");
for (porta = [0:3])
    assert(len([for (a = antenne) if (a[2] == porta) a]) == 1,
           str("Assegnare ANT", porta, " a un solo foro."));

fori_distanziali = [
    for (x = [rientro_distanziali, lunghezza_x - rientro_distanziali],
         y = [rientro_distanziali, larghezza_y - rientro_distanziali])
        angolo + [x, y]
];

module foro_passante(posizione, diametro, facce = 0) {
    // Con facce = 0, conserva i profili dei fori antenna e dell'apertura ventola.
    translate([posizione.x, posizione.y, -0.1])
        cylinder(d = diametro, h = spessore + 0.2, $fn = facce, $fa = 12, $fs = 2);
}

module foro_con_sigla(antenna) {
    direzione = [antenna.x, antenna.y];
    foro = centro + direzione * (interasse_antenne / 2);
    foro_passante(foro, diametro_antenne);

    // Testo verso il bordo esterno per lasciare spazio al dado SMA.
    if (profondita_incisione > 0)
        translate([foro.x + antenna.x * 19, foro.y, spessore - profondita_incisione])
            linear_extrude(height = profondita_incisione + 0.1)
                text(str("ANT", antenna[2]), size = dimensione_testo,
                     font = "Liberation Sans:style=Bold", halign = "center", valign = "center",
                     $fn = 36);
}

difference() {
    translate([angolo.x, angolo.y, 0])
        cube([lunghezza_x, larghezza_y, spessore]);

    foro_passante(centro, diametro_apertura_ventola);
    for (foro = fori_ventola) foro_passante(foro, diametro_viti_ventola, 64);
    for (foro = fori_supporto) foro_passante(foro, diametro_viti_supporto, 64);
    for (antenna = antenne) foro_con_sigla(antenna);
    for (foro = fori_distanziali) foro_passante(foro, diametro_distanziali, 64);
}
