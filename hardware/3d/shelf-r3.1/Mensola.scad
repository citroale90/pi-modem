// Pi Modem | Quattro antenne verticali | Mensola orientabile R3.1 | quote in mm
// X lungo la fila, Y verso l'esterno, Z verticale. Esportazione F6.
// Anteprima e assi servono al controllo. Le altre parti sono orientate per la stampa.
/* [Parte] */
parte="anteprima"; // [anteprima,mensola,guscio,perno,contropiastra,provino,prova_cerniera,staffa,asse,fermo_asse,spina_prova,provino_snodo,provino_staffa,lato_fisso,lato_mobile]
azimut=30; // [-45:15:45]
apertura=0; // [0:1:90]
/* [Sede del piede] */
diametro=35; // [33:0.1:37]
// Bicchiere rigido aperto per l'uscita del cavo
altezza_sede=36; // [33:1:42]
gioco=0.55; // [0.35:0.05:0.85]
/* [Perni] */
foro_perno=6.7; // [6.4:0.1:7]
/* [Snodo verticale] */
// Giochi diametrali, mm
gioco_asse=0.8; // [0.5:0.1:1.2]
gioco_spina=0.7; // [0.4:0.1:1.0]
/* [Hidden] */
$fn=80;
eps=.05;
piano=6.4;
R=diametro/2+gioco;
assert(diametro>=33 && diametro<=37 && altezza_sede>=33 && altezza_sede<=42);
module X(x,l){translate([x,0,0])multmatrix([[0,0,1,0],[1,0,0,0],[0,1,0,0],[0,0,0,1]])linear_extrude(l)children();}
module sim(){for(s=[-1,1])scale([s,1,1])children();}
module rr(w,h,r){offset(r=r)square([w-2*r,h-2*r],center=true);}
module quattro(){for(i=[0:3])translate([(i-1.5)*59,35.2+(i%2==0?32:0),0])children();}
module arco(a,b){
 translate([0,0,piano-.2]) linear_extrude(altezza_sede+.2)
 polygon(concat([for(i=[a:1:b])[R*cos(i),R*sin(i)]],
 [for(i=[b:-1:a])[(R+2.6)*cos(i),(R+2.6)*sin(i)]]));
}
// Il piede entra dall'alto. L'apertura anteriore e' larga circa 11 mm.
// Il limite superiore a guscio chiuso impedisce l'estrazione verticale nominale.
module sede(){arco(108,432);}
// Il connettore entra da sopra. Il cavo esce davanti al piede e scende sotto il piano.
module scarichi(){
 translate([0,43,-eps])linear_extrude(piano+2*eps)rr(15,26,6);
 translate([0,0,-eps])cylinder(d=4,h=piano+2*eps);
 translate([0,-23,-eps])cylinder(d=4,h=piano+2*eps);
}

module mozzi(){
 sim(){
 X(110,10)polygon([[7,127],[42,162],[42,195],[29,195],[26,192],[26,165],[7,165]]);
 X(110,10)polygon([[98,6],[118,6],[118,23],[98,23]]);
 }}
// Sede a baionetta. Alette orizzontali per inserimento, verticali per fermo.
module chiave(){union(){circle(d=foro_perno);square([10.6,4.2],center=true);}}
module fori_assi(){sim()for(p=[[32,189],[108,14.5]])X(108,20)translate(p)chiave();}
// Schienale chiuso a nervature. I vani terminano con una rampa a 45 gradi.
// Resta uno strato continuo da 2 mm. Sono esclusi il rotore, i mozzi e le costole.
module alleggerisci_dorso(){
 sim(){
 for(v=[[4,55,115,153],[4,55,157,200],[66,105,14,57],
        [66,105,61,106],[66,105,110,153],[66,105,157,200]])
  X(v[0],v[1]-v[0]) polygon([[2,v[2]],[8.1,v[2]],[8.1,v[3]-6.1],[2,v[3]]]);
 }}
module mensola(){
 difference(){
 union(){
 translate([0,66,0])linear_extrude(piano)rr(240,132,5);
 // Schienale e labbro superiore stampati insieme al piano.
 X(-120,240)polygon([[0,0],[8,0],[8,195],[20,207],[20,211],[0,211]]);
 for(x=[-59,0,59])X(x-4.5,9)polygon([[7,6],[54,6],[54,12],[10,94],[7,94]]);
 quattro()sede();
 mozzi();
 }
 fori_assi();quattro()scarichi();alleggerisci_dorso();
 }}
// Taglio del volume interno. Fianchi sovrapposti allo schienale, gonna sotto il piano.
// Pelle continua da 1,70 mm con bordi e reticolo a spessore pieno.
// Il guscio si stampa sulla faccia frontale. Rampe sui fianchi in direzione -Y.
module vani_guscio(){
 // Pannelli frontali, reticolo ortogonale interno
 for(i=[0:3],j=[0:3]) translate([-87+58*i,134.3,25+47*j])
  rotate([90,0,0])linear_extrude(2)rr(54.8,43.8,3);
 // Fianchi. Lasciare fasce piene intorno alle quattro baionette.
 sim()for(d=[[8,63],[67,128]],h=[[5,52],[56,102],[106,150],[154,190]])
  if(!(d[0]==8 && h[0]==154) && !(d[0]==67 && h[0]==5))
   corte(h[0],h[1]-h[0])polygon([[120.8,d[0]],[122.3,d[0]+1.5],[122.3,d[1]],[120.8,d[1]]]);
 // Cielo chiuso. Superficie inclinata parallela all'esterno.
 for(i=[0:3], y=[[23,72],[76,128]])
  let(a=y[0],b=y[1],za=198.77-(a-15)*4.5/121,zb=198.77-(b-15)*4.5/121)
   X(-114.4+i*58+(i==0?8:0),54.8-((i==0||i==3)?8:0))polygon([[a,za-2],[a+2,za-0.08],[b,zb],[b,zb-2]]);
}
module guscio_pelle(){
 difference(){
 X(-124,248)polygon([[.9,-4],[136,-4],[136,196],[15,200.5],[15,183],[.9,168.9]]);
 X(-121,242)polygon([[-2,-6],[133,-6],[133,193.1],[12,197.61],[-2,197.61]]);
 fori_assi();vani_guscio();
 }}
// Traversi profondi fra le tasche. Il bordo basso resta libero per la rotazione.
module guscio_montato(){
 union(){
 guscio_pelle();
 for(x=[-58,0,58])translate([x-1.2,129,29])cube([2.4,4.4,158]);
 for(z=[48.5,95.5,142.5])translate([-116,129,z-1.2])cube([232,4.4,2.4]);
 }}
// Perno con due alette rigide e impugnatura parallela alle alette.
// La faccia piana inferiore evita supporti nella stampa.
module perno(){
 difference(){
 union(){
 X(0,3.2)rr(16,7,2);
 X(3,18.9)circle(r=3);
 X(18.9,3)rr(9.6,3.48,.6);

 }
 translate([-1,-11,-10])cube([30,22,8.35]);
 }}
module assi(basso=true){
 sim()for(p=basso?[[32,189],[108,14.5]]:[[32,189]])translate([128,p[0],p[1]])mirror([1,0,0])rotate([90,0,0])perno();
}
// Contropiastra. Appoggio continuo sull'armadio, zone piene per rondelle e bordi.
module contro(){difference(){
 linear_extrude(8)rr(196,88,8);
 sim()translate([72,0,-1])cylinder(d=5.6,h=10);
 for(x=[-26,26],y=[-19,19])translate([x,y,3.2])linear_extrude(6)rr(46,32,5);
}}
module provino(){
 difference(){union(){translate([0,16,0])linear_extrude(piano)rr(54,94,4);sede();} scarichi();}
}
module prova_cerniera(){
 for(a=[[0,10],[11,3]])difference(){
 X(a[0],a[1])square([20,18]);
 X(-1,18)translate([10,9])chiave();}
}
module anteprima(){
 color("#216070")mensola();
 quattro()translate([0,0,piano])color("#252831"){
 cylinder(d=diametro,h=12);
 cylinder(d1=diametro*.75,d2=10,h=45);
 translate([0,0,12])linear_extrude(148)rr(22,10,4);}
 color("#f2a640")assi(apertura==0);
 color("#a4c6c3")translate([0,32,189])rotate([apertura,0,0])translate([0,-32,-189])guscio_montato();
}
// R3.1. Origine sull'asse verticale al piano inferiore della mensola.
// Parete a Y=-92. Schienale a Y=28 al centro. Quota Z dei bulloni invariata.
distanza=92;
retro=28;
raggio=54;
H=108.8;
sp=20;
livello=H+1.2;
sommo=livello+sp;
assert(abs(azimut)<=45 && azimut%15==0);
assert(apertura>=0 && apertura<=90);
assert(gioco_asse>=0.5 && gioco_asse<=1.2 && gioco_spina>=0.4 && gioco_spina<=1);
module corte(z,h){translate([0,0,z])linear_extrude(h)children();}
module ventaglio(r){
 polygon(concat([[0,0]],[for(a=[-55:1:55])[r*sin(a),-r*cos(a)]]));
}
module canale_asse(){translate([0,0,-sp-1])cylinder(d=22+gioco_asse,h=sommo+sp+2);}
module guida(){translate([0,-raggio,-sp-1])cylinder(d=8+gioco_spina,h=sommo+sp+2);}
// Due settori indicizzati, collegati dalla nervatura centrale.
// Il settore sopra cresce gradualmente per la stampa dal basso.
module rotore(){
 difference(){
 union(){
 corte(0,H)hull(){circle(r=21);translate([0,retro+1])square([104,2],center=true);}
 corte(0,H)hull(){circle(r=16);translate([0,-raggio])circle(r=12);}
 corte(0,21)ventaglio(64);
 hull(){
 for(q=[-40,-32])corte(43,.5)translate([0,q])circle(r=11.8);
 corte(88,H-88)ventaglio(64);
 }
 }
 canale_asse();
 for(a=[-45:15:45])rotate([0,0,a]){
 guida();
 translate([0,-raggio,H-1])cylinder(d1=8+gioco_spina,d2=11,h=1.1);
 // Sul settore inferiore foro cilindrico continuo, senza gradini interni.
 }
 }}
module supporto(){union(){translate([0,retro,0])mensola();rotore();}}
// La forcella si stampa appoggiata sul dorso. Montanti laterali a tutta altezza.
// I due risalti interni intercettano la coda tra i settori a fine corsa.
module forcella(){
 difference(){
 union(){
 translate([0,-distanza+12,55])rotate([90,0,0])linear_extrude(12)
 hull(){
 rr(136,150,6);
 sim()translate([72,-1])circle(r=26);
 }
 for(z=[-sp,livello])corte(z,sp)hull(){
 circle(r=22); translate([0,-61])square([122,46],center=true);}
 sim(){
 translate([49,-83,-1])cube([12,34,livello+2]);
 translate([51.1,-82,24])cube([9.9,48,17]);
 }
 }
 sim()translate([72,-distanza-1,54])rotate([-90,0,0])cylinder(d=5.6,h=14);
 // Finestra centrale fra i due montanti. I bracci restano continui.
 translate([0,-78,55])rotate([90,0,0])linear_extrude(16)rr(78,82,16);
 canale_asse();guida();
 }}
// Asse portante 22, testa in appoggio sulla forcella, fermo trasversale sotto.
module asse(){
 difference(){
 union(){
 translate([0,0,-44])cylinder(d=22,h=sommo+44.5);
 translate([0,0,sommo])cylinder(d=34,h=7);
 }
 X(-13,26)translate([0,-32])chiave();
 }}
module fermo_asse(){
 difference(){
 union(){X(0,3.2)rr(16,7,2);X(3,26.3)circle(r=3);X(26.3,3)rr(9.6,3.48,.6);}
 translate([-1,-11,-10])cube([34,22,8.35]);
 }}
// Per uso esterno scegliere una spina inox liscia con testa e coppiglia.
// Riferimento 8 x 160 utili, foro trasversale 3,2 a 155 dal sottotesta.
module spina(){
 difference(){
 union(){
 translate([0,0,-30])cylinder(d1=6,d2=8,h=1);
 translate([0,0,-29])cylinder(d=8,h=159.4);
 translate([0,0,sommo])cylinder(d=17,h=10);
 }
 X(-6,12)translate([0,-25])circle(d=3.2);
 }}
module fermo_in_sede(){translate([14.7,0,-32])mirror([1,0,0])rotate([90,0,0])fermo_asse();}
module provino_snodo(){
 difference(){
 translate([0,-27,0])linear_extrude(14)rr(38,88,5);
 translate([0,0,-1])cylinder(d=22+gioco_asse,h=16);
 translate([0,-raggio,-1])cylinder(d=8+gioco_spina,h=16);
 }}
module vista_snodo(){
 color("#366c75")forcella();
 color("#ebae50")asse();
 color("#ebae50")fermo_in_sede();
 color("#abb7c0")translate([0,-raggio,0])spina();
 rotate([0,0,azimut]){
 color("#216070")rotore();
 translate([0,retro,0])anteprima();
 }}

// Sezioni a grandezza reale del fianco destro. Stesso orientamento dei pezzi finali.
// Il piccolo piede esteso del provino fisso serve solo ad aderire al piatto.
module lato_fisso(){
 intersection(){
  mensola();
  union(){
   translate([109.6,-1,-1])cube([20,140,214]);
   translate([96,-1,-1])cube([30,140,piano+1]);
  }
 }
}
module lato_mobile(){
 intersection(){
  guscio_montato();
  translate([107,-1,-6])cube([20,140,210]);
 }
}
if(parte=="lato_fisso")lato_fisso();
else if(parte=="lato_mobile")translate([0,4,136])rotate([-90,0,0])lato_mobile();
else if(parte=="mensola")supporto();
else if(parte=="staffa")translate([0,0,distanza])rotate([90,0,0])forcella();
else if(parte=="asse")translate([0,0,sommo+7])rotate([180,0,0])asse();
else if(parte=="spina_prova")translate([0,0,sommo+10])rotate([180,0,0])spina();
else if(parte=="fermo_asse")translate([0,0,1.65])fermo_asse();
else if(parte=="provino_snodo")provino_snodo();
// Stesso campione orientato come la staffa, per verificare i fori orizzontali.
else if(parte=="provino_staffa")translate([0,0,71])rotate([90,0,0])provino_snodo();
else if(parte=="staffa_montato")forcella();
else if(parte=="asse_montato")asse();
else if(parte=="spina_montato")translate([0,-raggio,0])spina();
else if(parte=="fermo_montato")fermo_in_sede();
else if(parte=="rotore_montato")rotore();
else if(parte=="guscio")translate([0,4,136])rotate([-90,0,0])guscio_montato();
else if(parte=="perno")translate([0,0,1.65])perno();
else if(parte=="contropiastra")contro();
else if(parte=="provino")provino();
else if(parte=="prova_cerniera")prova_cerniera();
else if(parte=="guscio_montato")guscio_montato();
else if(parte=="assi")assi(false);
else if(parte=="fermi")assi();
else if(parte=="anteprima")vista_snodo();
else assert(false,"Parte sconosciuta");
