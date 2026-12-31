/* SPDX-License-Identifier: MIT
 * Native sample playback, grain, slice and user wavetable host for MPL Fune file parsers. */
#include "donors/sample/k_wav.h"
#include "donors/sample/k_sf2.h"
#include "donors/sample/k_slice.h"
typedef struct{KWav wav;KSf2 sf;int type,root,preset;uint32_t onset[K_ONSET_MAX];uint16_t strength[K_ONSET_MAX];int non;} Asset;
static Asset assets[NPART];static size_t asset_bytes;
typedef struct{double pos,step,grainpos[4];uint32_t grainage[4],grainlen;uint32_t start,end,ls,le,rate,age;int ch,loop,reverse,tune0,cycle;float gain;const int16_t*data;} Av;
static Av av[NPART][NVOICE];
static const char*const AS_MODE[]={"SAMPLE","GRAIN","SLICE","WAVETABLE","SF2","WAVETABLE_BANK"};
static const char*const AS_LOOP[]={"OFF","FILE","FULL"};
static void asset_load(unsigned i,int type,int root,int preset,const char*path){
 Asset*a=&assets[i];int err;size_t left=128u*1024u*1024u-asset_bytes;
 if(a->type||!left)die("duplicate asset or aggregate budget exceeded");
 a->root=root;a->preset=preset;
 if(type==1){err=k_wav_load(path,&a->wav,left);if(err||a->wav.rate<1000||a->wav.rate>384000||a->wav.nframes<2)die("invalid/unsupported WAV asset");
  asset_bytes+=(size_t)a->wav.nframes*a->wav.channels*2;
  if(trk[i].p[P_E0]==5&&(preset<16||preset>8192||a->wav.nframes%preset||a->wav.nframes/preset<2))die("wavetable bank needs at least two equal cycles");
  a->non=k_onsets(a->wav.frames,a->wav.nframes,a->wav.channels,a->wav.rate,a->onset,a->strength,K_ONSET_MAX);
 }else{err=k_sf2_load(path,&a->sf,left);if(err||preset<0||((uint32_t)preset)>=a->sf.npresets)die("invalid SF2 or preset");asset_bytes+=a->sf.bytes;}
 a->type=type;
}
static void asset_note(track_t*t,voice_t*v){
 unsigned i=t-trk,k=v-t->v;Asset*a=&assets[i];Av*s=&av[i][k];memset(s,0,sizeof *s);v->s[7]=(int32_t)(v->age*2654435761u)|1;int mode=t->p[P_E0];
 if(!a->type)return;
 int root=a->root;float tune=0;s->gain=1;
 if(a->type==2){
  int z=k_sf2_zone(&a->sf,(uint32_t)a->preset,v->note,v->vel);if(z<0)return;
  KSf2Zone*p=&a->sf.zones[z];s->data=a->sf.smpl;s->start=p->start;s->end=p->end;s->ls=p->lstart;s->le=p->lend;s->loop=p->loop;s->ch=1;s->rate=p->rate;root=p->root;tune=p->tune/100.f;s->gain=powf(10.f,-p->atten/200.f);
 }else{
  KWav*w=&a->wav;s->data=w->frames;s->end=w->nframes;s->rate=w->rate;s->ch=w->channels;s->loop=t->p[P_E3]==2||(t->p[P_E3]==1&&w->has_loop);
  s->ls=t->p[P_E3]==1&&w->has_loop?w->loop_start:0;s->le=t->p[P_E3]==1&&w->has_loop?w->loop_end:w->nframes;
  if(mode==2){int64_t bounds[65];int count=k_slice_bounds(0,w->nframes,2+t->p[P_E4]*62/127,a->onset,a->strength,t->p[P_E6]>63?a->non:0,bounds);int j=k_slice_of(v->note,root,count);s->start=(uint32_t)bounds[j];s->end=(uint32_t)bounds[j+1];s->loop=0;root=v->note;}
  if(mode==3){s->loop=1;s->ls=0;s->le=s->end;}
  if(mode==5){s->cycle=a->preset;s->loop=1;s->ls=0;s->le=s->cycle;}
 }
 if(s->end<=s->start+1||s->rate==0||s->rate>384000){s->data=NULL;return;}
 s->reverse=t->p[P_E2]>63;s->tune0=t->p[P_E1];
 s->step=(double)s->rate/FS*exp2((v->note-root+tune+t->p[P_E1])/12.);
 if(mode==5)s->step=s->cycle*440*exp2((v->note-69+t->p[P_E1])/12.)/FS;
 if(mode==3)s->step=(double)(s->end-s->start)*440*exp2((v->note-69+t->p[P_E1])/12.)/FS;
 s->pos=s->reverse?(mode==5?(uint32_t)s->cycle-1:s->end-1):s->start;
 s->grainlen=(uint32_t)(FS*(.015+.15*t->p[P_E4]/127.));for(int j=0;j<4;j++){s->grainage[j]=(uint32_t)((uint64_t)s->grainlen*j/4);s->grainpos[j]=s->start+(s->end-s->start-1)*t->p[P_E5]/127.;}
}
static inline float asset_read(const Av*s,double pos){
 if(!isfinite(pos)||pos<s->start||pos>=s->end)return 0;
 uint32_t i=(uint32_t)pos,j=i+1<s->end?i+1:i;float f=(float)(pos-i);float x=s->data[i*s->ch],y=s->data[j*s->ch];
 if(s->ch==2){x=(x+s->data[i*2+1])*.5f;y=(y+s->data[j*2+1])*.5f;}
 return (x+(y-x)*f)/32768.f;
}
static float cycle_read(const Av*s,unsigned cycle,unsigned len,double pos,double speed){
 unsigned base=cycle*len;int j=(int)floor(pos);float frac=pos-j;
 if(speed<=1)return asset_read(s,base+(unsigned)j)*(1-frac)+asset_read(s,base+(j+1)%len)*frac;
 double sum=0,norm=0,cut=1/speed;
 for(int k=-7;k<=8;k++){double d=pos-j-k;if(fabs(d)>=8)continue;double x=3.141592653589793*d*cut,w=(fabs(x)<1e-8?cut:sin(x)/(3.141592653589793*d))*(.5+.5*cos(3.141592653589793*d/8));int at=(j+k)%(int)len;if(at<0)at+=len;sum+=asset_read(s,base+at)*w;norm+=w;}
 return fabs(norm)>1e-8?(float)(sum/norm):0;
}
static void asset_render(track_t*t,voice_t*v,int32_t*out,uint32_t n,const vmod_t*m){
 Av*s=&av[t-trk][v-t->v];if(!s->data)return;
 int mode=t->p[P_E0];float level=t->p[P_E7]/127.f*s->gain;
 double step=s->step*exp2((m->pitch16-v->note*16)/192.+(t->p[P_E1]-s->tune0)/12.);
 if(mode==5&&s->cycle){unsigned nc=s->end/s->cycle;float scan=(nc-1)*t->p[P_E5]/127.f;unsigned a=(unsigned)scan,b=a+1<nc?a+1:a;float g=scan-a;
  for(unsigned i=0;i<n;i++){double pos=s->pos;float x=cycle_read(s,a,s->cycle,pos,step),y=cycle_read(s,b,s->cycle,pos,step);out[i]+=voice_amp((int32_t)(fm_clampf((x+(y-x)*g)*level,-1,1)*32767),m,i);s->pos=fmod(s->pos+step*(t->p[P_E2]>63?-1:1),s->cycle);if(s->pos<0)s->pos+=s->cycle;}return;}
 for(unsigned i=0;i<n;i++){float x=0;
  if(mode==1){for(int g=0;g<4;g++){
    if(s->grainage[g]>=s->grainlen){s->grainage[g]=0;double span=s->end-s->start-1;
     float jitter=(float)((noise32(&v->s[7])>>8)&65535)/65535.f-.5f;
     double p=t->p[P_E5]/127.+jitter*t->p[P_E6]/127.;s->grainpos[g]=s->start+span*fmin(1,fmax(0,p));}
    float w=.5f-.5f*cosf(CR_TAU*s->grainage[g]/s->grainlen);
    x+=asset_read(s,s->grainpos[g])*w*.5f;s->grainpos[g]+=step*(s->reverse?-1:1);
    if(s->grainpos[g]>=s->end)s->grainpos[g]=s->start;
    if(s->grainpos[g]<s->start)s->grainpos[g]=s->end-1;
    s->grainage[g]++;
   }
  }else{
   x=asset_read(s,s->pos);s->pos+=step*(s->reverse?-1:1);
   if(s->loop&&s->le>s->ls){
    double length=s->le-s->ls;if(!s->reverse&&s->pos>=s->le)s->pos=s->ls+fmod(s->pos-s->ls,length);
    if(s->reverse&&s->pos<s->ls)s->pos=s->le-1-fmod(s->ls-s->pos,length);
   }else if(s->pos<0||s->pos>s->end+1)s->pos=s->reverse?-1.0:(double)s->end;
  }
  out[i]+=voice_amp((int32_t)(fm_clampf(x*level,-1,1)*32767),m,i);
 }
}
static const engine_t ENG_ASSET={.name="ASSET",.edit={
 {"MODE",F_ENUM,0,5,0,AS_MODE,0},{"TUNE",F_SEMI,-24,24,0,0,0},{"REVERSE",F_PCT,0,127,0,0,0},
 {"LOOP",F_ENUM,0,2,0,AS_LOOP,0},{"SIZE",F_PCT,0,127,64,0,0},{"POS",F_PCT,0,127,64,0,0},{"JITTER_ONSET",F_PCT,0,127,64,0,0},{"LEVEL",F_PCT,0,127,100,0,0}},
 .note_on=asset_note,.render=asset_render,.sampled=1};
