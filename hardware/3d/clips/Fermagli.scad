// Fermagli coassiali per la placca Pi Modem ANT0–ANT3, unità mm.
// I cavi sono paralleli a Z. Posare il lato piano sul letto, senza supporti.
// Tutte le forcelle flettono nel piano XY. Niente viti o smontaggio degli SMA.
/* [Stampa] */
parte="telaio"; // [telaio,coppia,transizione,compatto,adesivo,provino,anteprima]
diametro=2.5; // [2.4:0.1:2.8]
interasse=84; // [70:1:100]
gioco_diametrale=0.7; // [0.6:0.1:0.9]
imbocco=1.96; // [1.8:0.02:2.2]
spessore=4.4; // [4:0.2:6]
/* [Hidden] */
$fn=40;
r=.76;
g=imbocco/2+r;
s=(diametro+gioco_diametrale)/2+r;
assert(diametro>imbocco && diametro-imbocco<=.85,"Verifica l'imbocco");
assert(diametro+gioco_diametrale<=3.7);
module ponte(a,b,ra,rb) {
 hull(){translate(a)circle(ra);translate(b)circle(rb);}
}
// Centro del cavo (0,0). Accesso da +X, invito raccordato.
// La spalla è piena solo alla radice. Il resto del braccio rimane libero.
module sede(){
 for(sign=[-1,1])scale([1,sign]) {
    ponte([-13,0],[-10.9,1.81],2.08,1.21);
    ponte([-11.1,1.81],[-8.75,1.76],1.16,r);
    ponte([-8.75,1.76],[-2.15,g],r,r);
    ponte([-2.15,g],[0,s+.10],r,r);
    ponte([0,s+.10],[2.15,g],r,r);
    ponte([2.15,g],[4.05,s+.54],r,.83);
 }
}
module fila(dx){
 for(u=[-1,1])translate([u*dx/2,0])scale([u,1])sede();
 if(dx>26)ponte([13-dx/2,0],[dx/2-13,0],2.08,2.08);
}
module quadro(dx,dy){
 assert(dx>=26 && dy>=12);
 for(v=[-1,1])translate([0,v*dy/2])fila(dx);
 for(x=dx==26?[0]:[13-dx/2,dx/2-13])
    ponte([x,-dy/2],[x,dy/2],2.08,2.08);
}
module raccorda() {offset(r=.42)offset(delta=-.42)offset(delta=-.30)offset(r=.30)children();}
module estrudi(h=spessore) {linear_extrude(h,convexity=12)raccorda()union()children();}
module pezzo(n){
 if(n=="telaio")estrudi()quadro(interasse,interasse);
 else if(n=="coppia")estrudi()fila(interasse);
 else if(n=="transizione")estrudi()quadro(48,48);
 else if(n=="compatto")estrudi()quadro(26,12);
 else if(n=="provino")estrudi(){sede();ponte([-18,0],[-13,0],3.1,2.08);}
 else if(n=="adesivo"){
    // Il dorso per biadesivo è la faccia piana 34 x 14 a Y=-16.
    estrudi(6){quadro(26,12);ponte([0,-6],[0,-14],2.08,3.8);}
    translate([-17,-16,0])cube([34,2.6,14]);
 } else assert(false,"Parte sconosciuta");
}
if(parte=="anteprima"){
 color("ivory")pezzo("telaio");
 for(x=[-1,1],y=[-1,1])color("#273142")
    translate([x*interasse/2,y*interasse/2,-15])cylinder(d=diametro,h=36);
}else pezzo(parte);
