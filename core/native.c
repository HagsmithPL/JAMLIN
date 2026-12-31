/* SPDX-License-Identifier: MIT
 * Offline serial multi-engine host for the unmodified Felucca DSP.
 * Upstream DSP copyright (c) 2026 Leo Kuroshita (@kurogedelic), Hügelton Instruments.
 * See upstream/LICENSE.
 */
#define _POSIX_C_SOURCE 200809L
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <ctype.h>
#include <errno.h>
#include <time.h>
#include <math.h>
#include <sys/resource.h>
#define NPART 16
#define NVOICE 16
#include "fe_tables.h"
#include "upstream/src/felucca_engine.h"
enum { P_ATK,P_REL,P_FTYPE,P_E0,P_E1,P_E2,P_E3,P_E4,P_E5,P_E6,P_E7,P_COUNT };
typedef struct track { int16_t p[P_COUNT]; voice_t v[NVOICE]; uint8_t ext[16],lmute; int pitchbend; } track_t;
static track_t trk[NPART];
#include "upstream/src/dsp.c"
#include "upstream/src/eng_analog.c"
#include "upstream/src/eng_phase.c"
#include "upstream/src/eng_lofi.c"
#include "upstream/src/eng_trio.c"
#include "upstream/src/eng_wheel.c"
#include "upstream/src/eng_noise.c"

/* Desktop adapters for Nullwave MPL DSP: no hardware fastmath, no fixed chip pools. */
#define PLAT_POOL
#define PLAT_RAM_CODE
static inline float fm_clampf(float a,float lo,float hi){return fminf(fmaxf(a,lo),hi);}
#define fm_exp2f exp2f
#define fm_expf expf
#define fm_cosf cosf
#define fm_tanhf tanhf
#define fm_minf fminf
#define fm_maxf fmaxf
#define fm_fabsf fabsf
static inline float fm_sin_pi(float a){return sinf(3.14159265358979323846f*a);}
#include "donors/nullwave/eng_super.c"
#include "donors/nullwave/eng_voice.c"
#include "donors/nullwave/eng_phys.c"
#include "donors/nullwave/eng_drum.c"
#include "donors/nullwave/eng_fm6.c"
#include "creative.c"
static void die(const char*);
#include "asset.c"
#include "phoneme.c"

#define MAX_EVENTS 30000
#define MAX_SAMPLES (FS*300u)
#define ENV_MAX (1<<24)
static const engine_t *const engines[]={&ENG_ANALOG,&ENG_LOFI,&ENG_TRIO,&ENG_WHEEL,&ENG_NOISE,&ENG_PHASE,&ENG_SUPER,&ENG_VOICE,&ENG_PHYS,&ENG_DRUM,&ENG_FM6,&ENG_CREATIVE,&ENG_ASSET,&ENG_PHONEME};
typedef struct { uint32_t on, off; unsigned track,note,vel,order; } Event;
typedef struct { uint32_t off, birth; unsigned event; int32_t release_step,last; } Slot;
typedef struct {
 const engine_t *e; uint32_t attack,decay,release,bend_time,serial;
 int32_t sustain,fenv,bend16;
 Slot slot[NVOICE]; FILE *file; uint64_t voice_blocks,peak;
 unsigned max_active;
} Part;
static Part p[NPART];
static Event events[MAX_EVENTS];
typedef struct{unsigned event;uint32_t offset;int bend,level;} VoicePoint;
static VoicePoint vp[MAX_EVENTS];static unsigned nv,first_vp[MAX_EVENTS],count_vp[MAX_EVENTS];
static int vp_order(const void *a,const void *b){const VoicePoint*x=a,*y=b;if(x->event!=y->event)return x->event<y->event?-1:1;return x->offset<y->offset?-1:x->offset>y->offset;}

typedef struct{uint32_t block,seq;unsigned track,param;int value;} Automation;
static Automation autos[MAX_EVENTS];static unsigned na;
static unsigned nt,ne;
static uint32_t nblocks;
static void die(const char*s){fprintf(stderr,"error: %s\n",s);exit(1);}
static uint32_t ceilblock(uint32_t n){return (n+CTL-1)/CTL;}
static uint32_t msblock(long ms){uint32_t n=ceilblock((uint32_t)((uint64_t)ms*FS/1000));return n?n:1;}
static long integer(char **q,long lo,long hi){
 char*end;errno=0;long x=strtol(*q,&end,10);
 if(errno||end==*q||(*end&&!isspace((unsigned char)*end))||x<lo||x>hi)die("invalid or out-of-range integer");
 *q=end;return x;
}
static void endline(char *q){while(isspace((unsigned char)*q))q++;if(*q)die("extra field");}
static int order(const void*a,const void*b){
 const Event*x=a,*y=b;
 if(x->on!=y->on)return x->on<y->on?-1:1;
 return x->order<y->order?-1:x->order>y->order;
}
static int auto_order(const void*a,const void*b){
 const Automation*x=a,*y=b;if(x->block!=y->block)return x->block<y->block?-1:1;return x->seq<y->seq?-1:x->seq>y->seq;
}
static void load(const char *filename){
 FILE*f=fopen(filename,"r");if(!f)die("cannot open timeline");
 char line[512];
 while(fgets(line,sizeof line,f)){
  if(!strchr(line,'\n')&&!feof(f))die("line too long");
  char*q=line;while(isspace((unsigned char)*q))q++;
  if(!*q||*q=='#')continue;
  char type=*q++;
  if(!isspace((unsigned char)*q))die("expected record type and whitespace");
  if(type=='L'){
   if(nblocks)die("duplicate length");
   nblocks=ceilblock((uint32_t)integer(&q,1,MAX_SAMPLES));
  }else if(type=='T'){
   unsigned i=(unsigned)integer(&q,0,NPART-1);
   if(ne||i!=nt)die("tracks must be contiguous and before notes");
   Part*c=&p[i];track_t*t=&trk[i];
   unsigned e=(unsigned)integer(&q,0,NELEM(engines)-1);c->e=engines[e]; memset(t->ext,100,sizeof t->ext);
   c->attack=msblock(integer(&q,0,10000));
   c->decay=msblock(integer(&q,0,10000));
   c->sustain=(int32_t)(integer(&q,0,1000)*((int64_t)ENV_MAX)/1000);
   c->release=msblock(integer(&q,0,10000));
   c->fenv=(int32_t)integer(&q,-127,127);
   c->bend16=(int32_t)integer(&q,-768,768);
   c->bend_time=msblock(integer(&q,0,10000));
   t->p[P_FTYPE]=(int16_t)integer(&q,0,2);
   for(unsigned k=0;k<8;k++)t->p[P_E0+k]=(int16_t)integer(&q,c->e->edit[k].min,c->e->edit[k].max);
   nt++;
  }else if(type=='A'){
   unsigned i=(unsigned)integer(&q,0,NPART-1);if(i>=nt||ne||p[i].e!=&ENG_ASSET)die("asset record needs preceding asset track");
   int type=(int)integer(&q,1,2),root=(int)integer(&q,0,127),preset=(int)integer(&q,0,65535);
   while(isspace((unsigned char)*q))q++;
   char*end=q+strlen(q);while(end>q&&isspace((unsigned char)end[-1]))*--end=0;
   if(!*q)die("empty asset path");
   asset_load(i,type,root,preset,q);q=end;
  }else if(type=='M'){
   unsigned i=(unsigned)integer(&q,0,NPART-1);if(i>=nt||ne||p[i].e!=&ENG_CREATIVE||trk[i].p[P_E0]!=22)die("matrix record needs MATRIXFM track");
   CrMatrix*mx=&cr_matrix[i];if(mx->set)die("duplicate matrix");
   for(int j=0;j<6;j++)mx->ratio[j]=integer(&q,1,16000)/1000.f;
   for(int j=0;j<6;j++)mx->wave[j]=(unsigned)integer(&q,0,4);
   for(int j=0;j<6;j++)mx->carrier[j]=integer(&q,-1000,1000)/1000.f;
   for(int j=0;j<6;j++)for(int k=0;k<6;k++)mx->matrix[j][k]=integer(&q,-8000,8000)/1000.f;
   mx->set=1;
  }else if(type=='U'){
   unsigned i=(unsigned)integer(&q,0,NPART-1);
   if(i>=nt||ne||na>=MAX_EVENTS||!nblocks)die("invalid automation record");
   uint32_t b=ceilblock((uint32_t)integer(&q,0,MAX_SAMPLES-1));unsigned k=(unsigned)integer(&q,0,8);
   if(b>=nblocks||(k==0&&p[i].e!=&ENG_PHONEME)||(p[i].e==&ENG_FM6&&k==7))die("automation mode/slot or timing unsupported");
   int value=(int)(k==8?integer(&q,-768,768):integer(&q,p[i].e->edit[k].min,p[i].e->edit[k].max));
   autos[na]=(Automation){b,na,i,k,value};na++;
  }else if(type=='N'){
   if(!nt||!nblocks||ne==MAX_EVENTS)die("notes require tracks and length");
   uint32_t st=(uint32_t)integer(&q,0,MAX_SAMPLES-1);
   uint32_t len=(uint32_t)integer(&q,1,MAX_SAMPLES-st);
   unsigned i=(unsigned)integer(&q,0,nt-1);
   unsigned note=(unsigned)integer(&q,0,127),vel=(unsigned)integer(&q,1,127);
   uint32_t on=ceilblock(st),off=ceilblock(st+len);
   if(off<=on)off=on+1;
   if(off+p[i].release+1>=nblocks)die("note/release extends past timeline; leave tail");
   events[ne]=(Event){on,off,i,note,vel,ne};ne++;
  }else if(type=='X'){
   if(!ne||nv>=MAX_EVENTS)die("expression needs notes");
   unsigned ev=integer(&q,0,ne-1);uint32_t off=ceilblock(integer(&q,0,MAX_SAMPLES-1));int bend=integer(&q,-768,768),level=integer(&q,0,1000);
   if(off>events[ev].off-events[ev].on)die("expression outside note");
   vp[nv++]=(VoicePoint){ev,off,bend,level};
  }else die("unknown record type");
  endline(q);
 }
 if(ferror(f)||fclose(f)||!ne||!nt||!nblocks)die("empty or invalid timeline");
 for(unsigned i=0;i<nt;i++)if(p[i].e==&ENG_ASSET&&!assets[i].type)die("asset track missing file");
 qsort(vp,nv,sizeof *vp,vp_order);for(unsigned j=0;j<nv;j++){unsigned ev=vp[j].event;if(!count_vp[ev]){first_vp[ev]=j;if(vp[j].offset)die("expression start must be zero");}else if(vp[j].offset==vp[j-1].offset)die("duplicate expression block");count_vp[ev]++;}
 qsort(events,ne,sizeof *events,order);qsort(autos,na,sizeof *autos,auto_order);
}
static void note_start(unsigned i,const Event*ev,uint32_t b){
 track_t*t=&trk[i];Part*c=&p[i];unsigned k=0;
 while(k<NVOICE&&t->v[k].active)k++;
 if(k==NVOICE)die("voice capacity exceeded (held/releasing voices)");
 voice_t*v=&t->v[k];memset(v,0,sizeof *v);
 v->note=(uint8_t)ev->note;v->vel=(uint8_t)ev->vel;
 v->gate=1;v->active=1;v->stage=1;
 v->age=++c->serial+(i+1)*65536u;v->pitch16=v->pitch_cur=(int32_t)ev->note*16;
 c->e->note_on(t,v);
 c->slot[k]=(Slot){.off=ev->off,.birth=b,.event=ev->order};
}
static int32_t env_step(voice_t*v,const Part*c,const Slot*s){
 if(v->stage==1){
  v->env+=(ENV_MAX+(int32_t)c->attack-1)/(int32_t)c->attack;
  if(v->env>=ENV_MAX){v->env=ENV_MAX;v->stage=2;}
 }else if(v->stage==2&&v->env>c->sustain){
  int32_t step=(ENV_MAX-c->sustain+(int32_t)c->decay-1)/(int32_t)c->decay;
  v->env=clamp(v->env-step,c->sustain,ENV_MAX);
 }else if(v->stage==3)v->env=clamp(v->env-s->release_step,0,ENV_MAX);
 return v->env>>9;
}
static void release_notes(unsigned i,uint32_t b){
 Part*c=&p[i];track_t*t=&trk[i];
 for(unsigned k=0;k<NVOICE;k++){
  voice_t*v=&t->v[k];Slot*s=&c->slot[k];
  if(v->active&&v->gate&&b>=s->off){
   v->gate=0;v->stage=3;
   s->release_step=(v->env+(int32_t)c->release-1)/(int32_t)c->release;
   if(s->release_step<1)s->release_step=1;
  }
 }
}
static unsigned process(unsigned i,uint32_t b){
 Part*c=&p[i];track_t*t=&trk[i];int32_t out[CTL]={0};
 unsigned active=0;
 if(c->e->block)c->e->block(t);
 for(unsigned k=0;k<NVOICE;k++){
  voice_t*v=&t->v[k];Slot*s=&c->slot[k];if(!v->active)continue;
  active++;
  int32_t env=env_step(v,c,s),amp=c->e->amp?c->e->amp(t,v,env):env;
  if(!v->active)amp=0;
  uint32_t elapsed=b-s->birth;
  int32_t bend=0;
  if(c->bend16&&elapsed<c->bend_time){
   int32_t f=(int32_t)(((uint64_t)(c->bend_time-elapsed)*32768)/c->bend_time);
   int32_t cube=mulq15(mulq15(f,f),f);
   bend=mulq15(c->bend16,cube);
  }
  int vbend=0,vlevel=1000;unsigned nn=count_vp[s->event];
  if(nn){VoicePoint *x=vp+first_vp[s->event];unsigned lo=0,hi=nn;while(lo+1<hi){unsigned mid=(lo+hi)/2;if(x[mid].offset<=elapsed)lo=mid;else hi=mid;}vbend=x[lo].bend;vlevel=x[lo].level;if(hi<nn){int64_t num=elapsed-x[lo].offset,den=x[hi].offset-x[lo].offset;vbend+=(x[hi].bend-vbend)*num/den;vlevel+=(x[hi].level-vlevel)*num/den;}}
  vmod_t m={0};m.pitch16=clamp(v->pitch16+bend+t->pitchbend+vbend,0,2047);
  m.inc=pitch_inc((uint32_t)m.pitch16);
  m.amp0=s->last;m.amp1=amp*v->vel/127; if(nn)m.amp1=m.amp1*vlevel/1000;
  m.cutoff=(int32_t)((int64_t)c->fenv*env*256/32768);
  m.shape=64<<8;m.envq15=env;
  if(m.amp0||m.amp1||v->active){c->e->render(t,v,out,CTL,&m);c->voice_blocks++;}
  s->last=m.amp1;
  if(v->stage==3&&!v->env){v->stage=0;v->active=0;}
 }
 if(c->e->post)c->e->post(t,out,CTL);
 unsigned char bytes[CTL*4];
 for(unsigned k=0;k<CTL;k++){
  int64_t x=out[k];if(x<0)x=-x;if((uint64_t)x>c->peak)c->peak=(uint64_t)x;
  uint32_t w=(uint32_t)out[k];for(unsigned j=0;j<4;j++)bytes[4*k+j]=(unsigned char)(w>>(8*j));
 }
 if(fwrite(bytes,1,sizeof bytes,c->file)!=sizeof bytes)die("stem write failed");
 if(active>c->max_active)c->max_active=active;
 return active;
}
static double now(void){struct timespec t;if(clock_gettime(CLOCK_MONOTONIC,&t))die("clock failed");return t.tv_sec+t.tv_nsec*1e-9;}

/* Describe actual compiled engine descriptors. Host values remain raw integers;
   dynamic labels may differ per mode, so report that fact separately. */
static void json_string(const char *s) {
 if(!s){fputs("null",stdout);return;}
 putchar('"');
 for(;*s;s++){unsigned char c=(unsigned char)*s;
  if(c=='"'||c=='\\')putchar('\\');
  if(c<32)printf("\\u%04x",c);else putchar(c);
 }
 putchar('"');
}
static void describe(void) {
 static const char *fmt[]={"int","pct_raw","bipct_raw","time_raw","lfo_hz_raw","cutoff_raw","db_raw","semitones","enum","bpm_raw","note","onoff","octave","steps"};
 static const char *id[]={"analog","lofi","trio","wheel","noise","phase","super","voice","phys","drum","fm6","creative","asset","phoneme"};
 printf("{\"abi\":\"felucca-nullwave-serial-0.6\",\"sample_rate\":%u,\"block_frames\":%u,\"max_tracks\":%u,\"max_voices_per_track\":%u,\"max_events\":%u,\"max_samples\":%u,\"engines\":[",FS,CTL,NPART,NVOICE,MAX_EVENTS,MAX_SAMPLES);
 for(unsigned i=0;i<NELEM(engines);i++){
  const engine_t *e=engines[i];
  if(i)putchar(',');
  fputs("{\"id\":",stdout);json_string(id[i]);printf(",\"native_index\":%u,\"name\":",i);json_string(e->name);
  printf(",\"dynamic_descriptors\":%s,\"upstream_poly_hint\":%u,\"params\":[",e->desc?"true":"false",e->poly);
  for(unsigned k=0;k<8;k++){
   const param_desc_t *d=&e->edit[k];
   if(k)putchar(',');
   printf("{\"index\":%u,\"label\":",k);json_string(d->label);
   fputs(",\"format\":",stdout);json_string(d->fmt<NELEM(fmt)?fmt[d->fmt]:"unknown");
   printf(",\"min\":%d,\"max\":%d,\"default\":%d,\"unit\":",d->min,d->max,d->def);json_string(d->unit);
   if(d->fmt==F_ENUM&&d->names){
    fputs(",\"choices\":[",stdout);
    for(int a=d->min;a<=d->max;a++){if(a>d->min)putchar(',');json_string(d->names[a-d->min]);}
    putchar(']');
   }
   putchar('}');
  }
  printf("],\"preset_count\":%u}",e->npresets);
 }
 puts("]}");
}

static void sf2_export(const char *path,const char *preset,const char *out){
 KSf2 sf;char *q=(char*)preset;unsigned pr=integer(&q,0,65535);endline(q);
 if(k_sf2_load(path,&sf,32u*1024u*1024u)||pr>=sf.npresets)die("SF2 preset or sample budget");
 FILE*f=fopen(out,"wb");if(!f)die("SF2 output");
 for(unsigned i=0;i<sf.nsmpl;i++){uint32_t x=(uint32_t)(int32_t)sf.smpl[i];unsigned char b[4]={x,x>>8,x>>16,x>>24};if(fwrite(b,1,4,f)!=4||fwrite(b,1,4,f)!=4)die("SF2 write");}
 if(fclose(f))die("SF2 close");
 KSf2Preset*p=&sf.presets[pr];if(p->nzone>64)die("SF2 graph preset exceeds 64 zones");
 printf("{\"frames\":%u,\"zones\":[",sf.nsmpl);
 for(unsigned i=0;i<p->nzone;i++){KSf2Zone*z=&sf.zones[p->zone0+i];
  if(z->end<=z->start||z->end>sf.nsmpl||z->rate<1000||z->rate>384000)die("unsupported SF2 zone");
  printf("%s{\"key\":[%u,%u],\"velocity\":[%u,%u],\"root\":%u,\"start\":%u,\"end\":%u,\"rate\":%u,\"tune_cents\":%d,\"gain_db\":%.6f,\"pan\":%.6f",i?",":"",z->lokey,z->hikey,z->lovel?z->lovel:1,z->hivel,z->root,z->start,z->end,z->rate,z->tune,-z->atten/10.,z->pan/500.);
  if(z->loop&&z->lstart>=z->start&&z->lend<=z->end&&z->lend>z->lstart)printf(",\"loop\":[%u,%u,\"forward\",0]",z->lstart,z->lend);
  putchar('}');
 }puts("]}");k_sf2_free(&sf);
}
int main(int argc,char**argv){
 if(argc==5&&!strcmp(argv[1],"--sf2-export")){sf2_export(argv[2],argv[3],argv[4]);return 0;}
 if(argc==2&&!strcmp(argv[1],"--describe")){describe();return 0;}
 if(argc<3||argc>4)die("usage: ensemble timeline.txt stem_directory [solo_track]");
 for(unsigned i=0;i<NPART;i++)fm6_own[i]=FM6_FACTORY[0];
 load(argv[1]);int solo=-1;
 if(argc==4){char*q=argv[3];solo=(int)integer(&q,0,nt-1);endline(q);}
 for(unsigned i=0;i<nt;i++)if(solo<0||solo==(int)i){
  char path[4096];int n=snprintf(path,sizeof path,"%s/stem-%02u.raw",argv[2],i);
  if(n<0||(size_t)n>=sizeof path)die("stem path too long");
  p[i].file=fopen(path,"wb");if(!p[i].file)die("cannot create stem");
 }
 unsigned cursor=0,acur=0,maxvoices=0;uint64_t six_blocks=0;double start=now();
 for(uint32_t b=0;b<nblocks;b++){
  while(acur<na&&autos[acur].block==b){Automation*a=&autos[acur++];if(a->param==8)trk[a->track].pitchbend=a->value;else trk[a->track].p[P_E0+a->param]=(int16_t)a->value;}
  for(unsigned i=0;i<nt;i++)if(p[i].file)release_notes(i,b);
  while(cursor<ne&&events[cursor].on==b){
   unsigned i=events[cursor].track;if(p[i].file)note_start(i,&events[cursor],b);cursor++;
  }
  unsigned voices=0,mask=0;
  for(unsigned i=0;i<nt;i++)if(p[i].file){
   unsigned n=process(i,b);voices+=n;
   if(n)for(unsigned k=0;k<6;k++)if(p[i].e==engines[k])mask|=1u<<k;
  }
  if(voices>maxvoices)maxvoices=voices;
  if(mask==63)six_blocks++;
 }
 double elapsed=now()-start;struct rusage ru;if(getrusage(RUSAGE_SELF,&ru))die("rusage failed");
 printf("{\"sample_rate\":%u,\"samples\":%u,\"tracks\":%u,\"events\":%u,\"seconds\":%.6f,\"rss_kib\":%ld,\"max_voices\":%u,\"six_engine_blocks\":%llu,\"parts\":[",FS,nblocks*CTL,nt,ne,elapsed,ru.ru_maxrss,maxvoices,(unsigned long long)six_blocks);
 unsigned n=0;
 for(unsigned i=0;i<nt;i++)if(p[i].file){
  if(fclose(p[i].file))die("stem close failed");
  printf("%s{\"index\":%u,\"engine\":\"%s\",\"peak\":%llu,\"voice_blocks\":%llu,\"max_voices\":%u}",n++?",":"",i,p[i].e->name,(unsigned long long)p[i].peak,(unsigned long long)p[i].voice_blocks,p[i].max_active);
 }
 for(unsigned i=0;i<nt;i++){for(unsigned j=0;j<NVOICE;j++)free(cr_state[i][j].line);if(assets[i].type==1)k_wav_free(&assets[i].wav);else if(assets[i].type==2)k_sf2_free(&assets[i].sf);}
 puts("]}");return 0;
}
