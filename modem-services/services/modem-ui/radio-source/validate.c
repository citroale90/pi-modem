#define main internal_main
#include "layers.c"
#undef main
#include <assert.h>
static void set(u8 *p,int pos,unsigned val){for(int k=0;k<32;k++)if((val>>k)&1)p[(pos+k)/8]|=1<<((pos+k)%8);}
int main(void){
 for(int h=8;h<=16;h+=8){
  memset(&w,0,sizeof(w));
  for(int n=0;n<4;n++){
   u8 buf[128]={0};int len=12+h+8+20;
   set(buf,0,len);set(buf,16,0xb887);set(buf+12,0,h==8?0x30004:0x20004);
   buf[12+h-1]=1;buf[12+h+4]=1;
   u8 *it=buf+12+h+8;
   set(it,42,640608);set(it,69,1000);set(it,96,60);set(it,125,n);set(it,128,1);
   decode(buf,len,0);
   assert(w.bin[0].valid[n]==1&&w.bin[0].bytes[n]==1000);
   for(int i=1;i<len;i++){buf[0]=i;decode(buf,i,0);}
   assert(w.bin[0].n[n]==1);
   buf[0]=len;set(it,114,1);decode(buf,len,0);assert(w.bin[0].n[n]==1);
  }
  assert(w.firstChannel==640608);
 }
 puts("layouts, 1-4 layers, truncation and control exclusion OK");
}
