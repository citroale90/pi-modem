/* Lease-bound local DCI client, MPSS log B887 only. No raw records leave the callback.
   Field offsets checked against qcom-band-menu qbm_layouts.h, revision 4da72ab9.
   Unknown record versions, sizes and radio channels fail closed. */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <signal.h>
#include <unistd.h>
#include <pthread.h>
#include <dlfcn.h>
#include <sys/resource.h>

typedef unsigned char u8;
typedef struct { unsigned n[4],valid[4],bytes[4]; } Counts;
typedef struct { Counts bin[1]; unsigned rx[4],mismatch,seen,invalid,unsupported,ver,wrong,firstChannel,lastChannel; } Window;
static Window w;
static pthread_mutex_t mutex=PTHREAD_MUTEX_INITIALIZER;
static volatile sig_atomic_t done;
static long long start;
static int enabled;
static long long tick(void){
 struct timespec t;
 clock_gettime(CLOCK_MONOTONIC,&t);
 return 1000LL*t.tv_sec+t.tv_nsec/1000000;
}
static unsigned bits(const u8 *p,unsigned b,unsigned n){
 unsigned out=0;
 for(unsigned j=0;j<n;j++)out|=((p[(b+j)/8]>>((b+j)%8))&1u)<<j;
 return out;
}
static void decode(const u8 *p, int len, unsigned slot){
 if(slot>=1 || len<12 || bits(p,16,16)!=0xb887)return;
 w.seen++;
 if(bits(p,0,16)!=(unsigned)len || len<20){w.invalid++;return;}
 p+=12; len-=12;
 unsigned ver=bits(p,0,32); if(!w.ver)w.ver=ver;
 int hdr=0,step=0;
 if(ver>=0x20001 && ver<=0x20005){hdr=16;step=20;}
 if(ver==0x30000 || (ver>=0x30002 && ver<=0x30004)){hdr=8;step=20;}
 if(ver==0x30005 || ver==0x30006){hdr=8;step=24;}
 if(!hdr || w.ver!=ver){w.unsupported++;return;}
 if(len<hdr){w.invalid++;return;}
 int records=p[hdr-1],pos=hdr;
 Counts tmp={0}; unsigned channel=0;
 for(int r=0;r<records;r++){
  if(pos+8>len){w.invalid++;return;}
  int items=p[pos+4];pos+=8;
  if(items<1 || items>16 || items*step>len-pos){w.invalid++;return;}
  for(int j=0;j<items;j++,pos+=step){
   const u8 *t=p+pos;
   unsigned id=bits(t,114,4);
   if(id!=0 && id!=3)continue;
   unsigned arf=bits(t,42,22), size=bits(t,69,18), rb=bits(t,96,9), pci=bits(t,32,10);
   if(arf<620000 || arf>653333 || bits(t,29,1) || pci>1007 || rb>275 || !rb || !size){w.wrong++;continue;}
   unsigned k=bits(t,125,2);channel=arf;
   if(ver==0x20005){
    unsigned rxcount=bits(t,150,2);
    w.rx[rxcount]++;
    if(k>rxcount)w.mismatch++;
   }
   tmp.n[k]++;
   if(bits(t,128,1)){tmp.valid[k]++;tmp.bytes[k]+=size;}
  }
 }
 if(pos!=len){w.invalid++;return;}
 if(channel){if(!w.firstChannel)w.firstChannel=channel;w.lastChannel=channel;}
 for(int j=0;j<4;j++){
  w.bin[slot].n[j]+=tmp.n[j];w.bin[slot].valid[j]+=tmp.valid[j];w.bin[slot].bytes[j]+=tmp.bytes[j];
 }
}
static void rx(u8 *p,int n){
 if(!p||n<12||n>65535)return;
 pthread_mutex_lock(&mutex);
 if(enabled)decode(p,n,0);
 pthread_mutex_unlock(&mutex);
}
static void ignore(u8 *p,int n){(void)p;(void)n;}
static void stop(int s){(void)s;done=1;}
static void arr(const unsigned *v){printf("[%u,%u,%u,%u]",v[0],v[1],v[2],v[3]);}
typedef void (*cb)(u8*,int);
#define LOAD(name,ret,...) ret (*name)(__VA_ARGS__)=dlsym(lib,#name); if(!name)return 13
int main(int argc,char **argv){
 if(argc!=2)return 10;
 if(strcmp(argv[1],"live")!=0)return 11;
 struct rlimit zero={0,0};setrlimit(RLIMIT_CORE,&zero);
 signal(SIGTERM,stop);signal(SIGINT,stop);signal(SIGHUP,stop);signal(SIGPIPE,SIG_IGN);
 alarm(18);
 void *lib=dlopen("/usr/lib/libdiag.so.1",RTLD_NOW|RTLD_LOCAL); if(!lib)return 12;
 LOAD(Diag_LSM_Init,int,void*);LOAD(Diag_LSM_DeInit,int,void);
 LOAD(diag_register_dci_client,int,int*,uint16_t*,int,void*);
 LOAD(diag_release_dci_client,int,int*);
 LOAD(diag_register_dci_stream_proc,int,int,cb,cb);
 LOAD(diag_log_stream_config,int,int,int,uint16_t*,int);
 long elapsed=0;int id=0,sig=SIGCONT,rc=0,clear=-1,release=-1;uint16_t proc=2,code=0xb887;
 if(!Diag_LSM_Init(NULL))return 14;
 rc=diag_register_dci_client(&id,&proc,0,&sig);
 if(rc!=1001)goto out;
 rc=diag_register_dci_stream_proc(id,rx,ignore);
 if(rc!=1001)goto close_client;
 rc=diag_log_stream_config(id,1,&code,1);
 if(rc!=1001)goto close_client;
 pthread_mutex_lock(&mutex);start=tick();enabled=1;pthread_mutex_unlock(&mutex);
 puts("LAYER_READY");fflush(stdout);
 int previous=0;
 long long deadline=start+12000, interval=start;
 clock_t cpu=clock();
 while(!done && tick()<deadline){
  usleep(100000);
  if(access("stop",F_OK)==0)break;
  if(unlink("lease")==0){deadline=tick()+12000;alarm(18);}
  int limit=(int)((tick()-start)/100);
  if(limit-previous>=10){
   unsigned valid[4],receivers[4];
   pthread_mutex_lock(&mutex);
   memcpy(valid,w.bin[0].valid,sizeof valid);
   memcpy(receivers,w.rx,sizeof receivers);
   memset(&w.bin[0],0,sizeof w.bin[0]);
   memset(w.rx,0,sizeof w.rx);
   unsigned ver=w.ver,arf=w.lastChannel;
   int suspect=(ver && ver!=0x20005)||w.mismatch||w.unsupported||w.invalid||w.wrong;
   pthread_mutex_unlock(&mutex);
   if(suspect){puts("LAYER_UNKNOWN");fflush(stdout);break;}
   printf("LIVE [%d,%u,",limit,arf);arr(valid);putchar(',');arr(receivers);puts("]");if(fflush(stdout)==EOF || ferror(stdout))break;
   previous=limit;
  }
  long long span=tick()-interval;
  if((double)clock()-cpu>(double)CLOCKS_PER_SEC*(.18+.06*span/1000.0)){
   puts("LAYER_LIMIT");fflush(stdout);break;
  }
  if(span>=10000){interval=tick();cpu=clock();}
 }
 elapsed=(long)(tick()-start);
 pthread_mutex_lock(&mutex);enabled=0;pthread_mutex_unlock(&mutex);
 clear=diag_log_stream_config(id,0,&code,1);
close_client:
 release=diag_release_dci_client(&id);
out:
 Diag_LSM_DeInit();
 printf("FINISH [%d,%d,%d,%ld]\n",rc,clear,release,elapsed);
 fflush(stdout);
 return (rc==1001 && clear==1001 && release==1001)?0:15;
}
