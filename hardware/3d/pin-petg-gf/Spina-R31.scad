// Mensola antenne R3.1 | Spina di indicizzazione e forcina | PETG-GF
// Quote in mm. Vista "montata" nello stesso riferimento dell'assieme R3.1.
// Il piano lungo del gambo guarda l'armadio. La freccia guarda chi monta.
// Il provino ha punta e sezione identiche alla spina lunga, con testa ridotta.
parte = "piatto"; // [piatto,spina,fermo,provino,prova,montata,esploso]
diametro = 8.00; // [7.8:0.05:8.1]
luce_forcina = 6.20; // [6.1:0.05:6.4]
gola_denti = 5.10; // [5.0:0.05:5.4]
spessore_fermo = 4; // [3.8:0.2:4.2]

/* [Hidden] */
$fn=96;
r=diametro/2;
piano=3.2;
pacco=150;
corto=24;
collo=5.8;
spalla1=.9;
spalla2=6.7;
quota=(spalla1+spalla2)/2;
extra=12;
raccordo=.4;
e=.01;
assert(r>=3.89 && r<=4.06);
assert(spessore_fermo+2*raccordo < spalla2-spalla1);
assert(gola_denti<collo && collo<luce_forcina && luce_forcina<diametro-1.4);
module coppia(){children();mirror([0,1,0])children();}
module arrotondato(x0,x1,w,rad){
 hull()for(x=[x0+rad,x1-rad], y=[-w/2+rad,w/2-rad])translate([x,y])circle(r=rad,$fn=40);
}
// Cilindro orizzontale lungo X. La base e le due faccette a 45 gradi
// restano entro l'inviluppo da 8, senza materiale di supporto.
module profilo(){
 a=sqrt(r*r-piano*piano)+piano-.04;
 polygon([[-a+piano+1,-piano-1],[a-piano-1,-piano-1],[a+5,5],[-a-5,5]]);
}
module albero(L){
 difference(){
  intersection(){
   translate([-1,0,0])rotate([90,0,90])linear_extrude(L+extra+2)profilo();
   rotate([0,90,0])rotate_extrude(convexity=4)
     polygon([[0,-.5],[r,-.5],[r,L+extra-1.4],[r-1.4,L+extra],[0,L+extra]]);
  }
  // Due piani opposti solo sotto il braccio inferiore. Le spalle esterne
  // sono ortogonali al gambo per trattenere la forcina in direzione assiale.
  coppia()translate([L+spalla1,collo/2,-6])linear_extrude(12)
    offset(r=raccordo,$fn=32)offset(delta=-raccordo)square([spalla2-spalla1,5]);
 }
}
module testa(test=false){
 l=test?6:11; w=test?13:20; h=test?7.2:13.2; sm=.8;
 difference(){
  translate([0,0,-piano-.5])union(){
   h=h+.5;
   linear_extrude(h-sm)arrotondato(-l,0,w,2);
   hull(){
    translate([0,0,h-sm-e])linear_extrude(e)arrotondato(-l,0,w,2);
    translate([0,0,h-e])linear_extrude(e)arrotondato(-l+sm,-sm,w-2*sm,2-sm);
   }
  }
  if(!test)translate([-5.5,0,h-piano-.6])linear_extrude(1)
   polygon([[-3.4,-1],[-.6,-1],[-.6,-3.3],[3.3,0],[-.6,3.3],[-.6,1],[-3.4,1]]);
 }
}
module spina(L=pacco){
 intersection(){
  union(){testa(L!=pacco); albero(L);}
  translate([-15,-15,-piano])cube([L+extra+17,30,20]);
 }
}
// Forcina stampata distesa. Denti verso -Y, impugnatura verso +Y.
// Il dito centrale impedisce di oltrepassare la posizione di arresto.
module forcina2d(){
 i=luce_forcina/2;
 module lato(){
  translate([i,-7.3])square([2,22.3]);
  hull(){
   translate([gola_denti/2+.63,-3.78])circle(r=.63,$fn=48);
   translate([i+.26,-6.9])circle(r=.26,$fn=32);
   translate([i+.30,-2.83])circle(r=.30,$fn=32);
  }
 }
 difference(){
  offset(r=.35,$fn=32)offset(delta=-.35)offset(delta=-.55)offset(r=.55,$fn=32)union(){
   lato();mirror([1,0,0])lato();
   translate([-1.45,r+.32])square([2.9,15-r-.32]);
   translate([0,18])square([16,8],center=true);
   hull()for(x=[-6.5,6.5])translate([x,18])circle(r=4,$fn=56);
  }
  hull()for(x=[-3.8,3.8])translate([x,18.3])circle(r=1.8,$fn=44);
 }
}
module fermo(){linear_extrude(spessore_fermo)forcina2d();}
module stampa(test=false){
 L=test?corto:pacco;
 translate([((test?6:11)-L-extra)/2,0,piano])spina(L);
}
module montata(aperta=false){
 color("Snow")multmatrix([[0,-1,0,0],[0,0,1,-54],[-1,0,0,130],[0,0,0,1]])spina();
 color("DarkOrange")translate([0,-54+(aperta?16:0),-20-quota-spessore_fermo/2])fermo();
}
if(parte=="spina")stampa();
else if(parte=="provino")stampa(true);
else if(parte=="fermo")fermo();
else if(parte=="montata" || parte=="esploso")montata(parte=="esploso");
else if(parte=="piatto" || parte=="prova"){
 translate([0,16,0])stampa(parte=="prova");
 translate([0,-16,0])rotate([0,0,90])fermo();
}
else assert(false,"Parte non riconosciuta");
