// Piastra antenne 5G ricostruita dal G-code OrcaSlicer. Quote in mm.

/* [Piastra] */
// Stesso ingombro della base Raspberry Pi.
lunghezza_x = 156;
larghezza_y = 126;
spessore = 2;

/* [Antenne 5G] */
diametro_antenne = 6.5;
// Rientri del centro dei fori dai bordi della piastra.
rientro_antenne_x = 14;
rientro_antenne_y = 16;
// Spostamento in X di entrambe le antenne laterali verso quella centrale.
spostamento_laterali_x = 16;
// Spostamento in Y delle due laterali verso l'interno della piastra.
spostamento_laterali_y = 12;

/* [Fori per viti] */
diametro_viti_ventola = 3.4;
diametro_viti_supporto = 3.0;

/* [Distanziali M2.5] */
diametro_distanziali = 3.0;
// Stesso rientro dei centri dalla base Raspberry Pi.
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

// Tre antenne su un lato lungo e due sull'altro.
passo_antenne = lunghezza_x / 2 - rientro_antenne_x;
scarto_y_antenne = larghezza_y / 2 - rientro_antenne_y;
distanza_laterali_x = passo_antenne - spostamento_laterali_x;
scarto_y_laterali = scarto_y_antenne - spostamento_laterali_y;
fori_antenne = [
    centro + [-distanza_laterali_x, scarto_y_laterali],
    centro + [0, scarto_y_antenne],
    centro + [distanza_laterali_x, scarto_y_laterali],
    centro + [-passo_antenne / 2, -scarto_y_antenne],
    centro + [passo_antenne / 2, -scarto_y_antenne]
];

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

difference() {
    translate([angolo.x, angolo.y, 0])
        cube([lunghezza_x, larghezza_y, spessore]);

    foro_passante(centro, diametro_apertura_ventola);
    for (foro = fori_ventola) foro_passante(foro, diametro_viti_ventola, 64);
    for (foro = fori_supporto) foro_passante(foro, diametro_viti_supporto, 64);
    for (foro = fori_antenne) foro_passante(foro, diametro_antenne);
    for (foro = fori_distanziali) foro_passante(foro, diametro_distanziali, 64);
}
