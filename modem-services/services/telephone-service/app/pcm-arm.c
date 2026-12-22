// SIM8200 M44A, tinyalsa. No file I/O, network, mixer or call control.
// The parent supplies 20 ms frames only for its own answered call.
#include <pthread.h>
#include <stdint.h>
#include <stdlib.h>
#include <unistd.h>
#include <string.h>
#include <errno.h>
#include <stdio.h>
#include <signal.h>
struct pcm;
struct config {
    unsigned channels,rate,period,count,format,start,stop,silence,silence_size,avail_min;
};
extern struct pcm *pcm_open(unsigned,unsigned,unsigned,struct config *);
extern int pcm_is_ready(struct pcm *);
extern int pcm_close(struct pcm *);
extern int pcm_readi(struct pcm *,void *,unsigned);
extern int pcm_writei(struct pcm *,const void *,unsigned);
extern const char *pcm_get_error(struct pcm *);
extern unsigned pcm_get_buffer_size(struct pcm *);
static pthread_mutex_t lock=PTHREAD_MUTEX_INITIALIZER;
static int N=160;
enum { DOWN=1, ACK=2, ERROR=3 };
static void send_frame(uint32_t type,uint32_t param,const void *payload) {
    uint32_t msg[2+320/2]={type,param};
    size_t left=8;
    if(payload){memcpy(msg+2,payload,2*N);left+=2*N;}
    pthread_mutex_lock(&lock);
    char *ptr=(char *)msg;
    while(left){
        ssize_t n=write(1,ptr,left);
        if(n<0 && errno==EINTR)continue;
        if(n<=0)_exit(0);
        ptr+=n;left-=n;
    }
    pthread_mutex_unlock(&lock);
}
static void fail(unsigned error){
    send_frame(ERROR,error,NULL);
    _exit(1);
}
static void *downlink(void *rx){
    int16_t data[N];
    for(;;){
        int pos=0;
        while(pos<N){
            int n=pcm_readi(rx,data+pos,N-pos);
            if(n<=0 || n>N-pos)fail(3);
            pos+=n;
        }
        send_frame(DOWN,sizeof(data),data);
    }
    return NULL;
}
int main(int argc,char **argv){
    if(argc!=2)return 2;
    int hd=!strcmp(argv[1],"--check-hd") || !strcmp(argv[1],"--call-hd");
    N=hd?320:160;
    int check=!strcmp(argv[1],"--check") || !strcmp(argv[1],"--check-hd"),probe=!strcmp(argv[1],"--probe");
    if(!check && !probe && !hd && strcmp(argv[1],"--call"))return 2;
    signal(SIGALRM,SIG_DFL);
    alarm(4);
    struct pcm *tx=NULL;
    if(!check){
        struct config in={1,N*50,N,4,0,0,0,0,0,0},out=in;
        struct pcm *rx=pcm_open(0,0,0x10000000,&in);
        tx=pcm_open(0,8,0,&out);
        if(probe){
            printf("rx=%s tx=%s\n",pcm_is_ready(rx)?"ready":pcm_get_error(rx),
                   pcm_is_ready(tx)?"ready":pcm_get_error(tx));
            if(pcm_is_ready(rx)&&pcm_is_ready(tx))
                printf("buffers=%u/%u\n",pcm_get_buffer_size(rx),pcm_get_buffer_size(tx));
            if(pcm_is_ready(tx)){
                int16_t silence[320]={0};
                for(int i=0;i<10;i++){
                    int n=pcm_writei(tx,silence,N);
                    printf(" %d",n);
                    if(n<0){printf(" %s",pcm_get_error(tx));break;}
                }
                printf("\n");
            }
            pcm_close(rx);pcm_close(tx);
            return 0;
        }
        if(!pcm_is_ready(rx))fail(1);
        if(!pcm_is_ready(tx))fail(2);
        pthread_t reader;
        if(pthread_create(&reader,NULL,downlink,rx))fail(5);
    }
    for(;;){
        int16_t frame[N];
        size_t used=0;
        while(used<sizeof(frame)){
            ssize_t n=read(0,((char*)frame)+used,sizeof(frame)-used);
            if(n<0 && errno==EINTR)continue;
            if(n<=0)_exit(0);
            used+=n;
        }
        if(check)send_frame(DOWN,sizeof(frame),frame);
        else {
            int pos=0;
            while(pos<N){
                int n=pcm_writei(tx,frame+pos,N-pos);
                // M44A tinyalsa: first successful write after prepare returns
                // ioctl status (zero), subsequent writes return frame count.
                if(n<0 || n>N-pos)fail(4);
                if(n==0)break;
                pos+=n;
            }
        }
        alarm(3);
        unsigned peak=0;
        for(int i=0;i<N;i++){unsigned a=abs(frame[i]);if(a>peak)peak=a;}
        send_frame(ACK,peak,NULL);
    }
}
