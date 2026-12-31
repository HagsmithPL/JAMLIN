/* SPDX-License-Identifier: MIT
 * Compact original synthesis modes. No copied factory recordings or waveforms.
 * Mode units: 0..127 macro raw values, see mode-registry.json. */
#define CR_TAU 6.2831853071795864769f
#define CR_W 512
#define CR_BANDS 8
static float cr_table[CR_BANDS][4][CR_W+1];
static int cr_ready;
typedef struct {float ph[8],z[8],prev[6],age,glide;uint32_t rng,w;float *line;} CrState;
static CrState cr_state[NPART][NVOICE];
static float cr_last_pitch[NPART];
static uint64_t cr_clock[NPART];
static void cr_block(track_t*t){cr_clock[t-trk]+=CTL;}
static const char *const CR_MODES[]={"FM2","ADDITIVE","WAVETABLE","VECTOR","WSEQ","TERRAIN","VPS","FOLD","SYNC","ACID","GROWL","ENSEMBLE","TINE","BOW","BLOW","BYTEBEAT","CHAOS","INSECT","RAIN","CHIP","FM_DRUM","FOF","MATRIXFM","DIVIDER","HAND_DRUM","JAWARI","PSG","REED","RESON_KICK","METAL_HAT"};
static float cr_sin(float x){return sinf(CR_TAU*x);}
static float cr_wrap(float a){return a-floorf(a);}
static float cr_rand(CrState *s){uint32_t x=s->rng;x^=x<<13;x^=x>>17;x^=x<<5;s->rng=x;return (float)(x>>8)/8388608.0f-1.0f;}
static float cr_blep(float p,float d){if(p<d){p/=d;return p+p-p*p-1;}if(p>1-d){p=(p-1)/d;return p*p+p+p+1;}return 0;}
static float cr_saw(float p,float d){return 2*p-1-cr_blep(p,d);}
static float cr_pulse(float p,float d,float width){return (p<width?1.f:-1.f)+cr_blep(p,d)-cr_blep(cr_wrap(p-width),d);}
static void cr_tables(void){
 if(cr_ready)return;
 for(int b=0;b<CR_BANDS;b++){int hmax=1<<b;
  for(int i=0;i<=CR_W;i++){float p=(float)i/CR_W,sa=0,sq=0,tri=0;
   for(int h=1;h<=hmax;h++){
    float sn=cr_sin(p*h);sa-=sn/h;
    if(h&1){sq+=sn/h;tri+=((h&3)==1?1.f:-1.f)*sn/(h*h);}
   }
   cr_table[b][0][i]=cr_sin(p);cr_table[b][1][i]=sa*.6f;cr_table[b][2][i]=sq*.8f;cr_table[b][3][i]=tri*.8f;
  }
 }
 cr_ready=1;
}
static float cr_lookup(float p,float pos,float hz){
 int b=0;float n=FS*.43f/fmaxf(1,hz);while(b<CR_BANDS-1&&(1<<(b+1))<=n)b++;
 float q=cr_wrap(p)*CR_W;int i=(int)q;float f=q-i;
 float a=fminf(2.999f,fmaxf(0,pos*3));int k=(int)a;float t=a-k;
 float u=cr_table[b][k][i]+f*(cr_table[b][k][i+1]-cr_table[b][k][i]);
 float v=cr_table[b][k+1][i]+f*(cr_table[b][k+1][i+1]-cr_table[b][k+1][i]);return u+(v-u)*t;
}
/* Six operator delayed modulation matrix. All routes, ratios, waves, and carrier levels configurable by a native M record. */
typedef struct {float ratio[6],matrix[6][6],carrier[6];unsigned wave[6];int set;} CrMatrix;
static CrMatrix cr_matrix[NPART];
static void cr_note_on(track_t*t,voice_t*v){
 unsigned part=(unsigned)(t-trk),k=(unsigned)(v-t->v),mode=(unsigned)t->p[P_E0];
 CrState*s=&cr_state[part][k];float *line=s->line;memset(s,0,sizeof *s);s->line=line;s->rng=v->age*2654435761u|1u;
 if(mode==2||mode==3||mode==4||mode==10)cr_tables();
 if(mode==13||mode==14||mode==25||mode==27){if(!line){s->line=calloc(2048,sizeof(float));if(!s->line)abort();}else memset(line,0,2048*sizeof(float));}
 s->glide=cr_last_pitch[part]>0?cr_last_pitch[part]:(float)v->note;cr_last_pitch[part]=v->note;
 for(int j=0;j<8;j++)s->ph[j]=(mode==11?(j*.137f):0);
}
static float cr_wave(float p,unsigned w,float d){switch(w){case 1:return cr_saw(p,d);case 2:return cr_pulse(p,d,.5f);case 3:return 1-4*fabsf(p-.5f);case 4:return tanhf(3*cr_sin(p));default:return cr_sin(p);}}
static void cr_render(track_t*t,voice_t*v,int32_t*out,uint32_t n,const vmod_t*m){
 unsigned part=(unsigned)(t-trk),k=(unsigned)(v-t->v);CrState*s=&cr_state[part][k];int mode=t->p[P_E0];
 float a=t->p[P_E1]/127.f,b=t->p[P_E2]/127.f,c=t->p[P_E3]/127.f,d=t->p[P_E4]/127.f,e=t->p[P_E5]/127.f,f=t->p[P_E6]/127.f,h=t->p[P_E7]/127.f;
 float hz=(float)m->inc*FS/4294967296.0f,step=fminf(.45f,hz/FS),x=0;
 for(unsigned i=0;i<n;i++){
  float p=s->ph[0],q=s->ph[1],z=s->age,mod=cr_sin(s->ph[7]);x=0;
  float dp=step;
  switch(mode){
   case 0: /* 2-op PM */ x=cr_sin(p+(0.05f+5*b)*cr_sin(q)/(CR_TAU));s->ph[1]=cr_wrap(q+step*(.5f+7.5f*a));break;
   case 1:{/* harmonic/additive */int maxh=(int)fminf(24,FS*.44f/fmaxf(1,hz));float norm=0;
     for(int j=1;j<=maxh;j++){float amp=powf((float)j,-(.5f+2*a))*(j%2?1.f:1-b);x+=amp*cr_sin(p*j+(j-1)*c*mod);norm+=amp;}x/=fmaxf(1,norm);break;}
   case 2:x=cr_lookup(p,cr_wrap(a+.15f*b*mod),hz);break;
   case 3:{float xx=cr_wrap(a+.25f*c*mod),yy=b; x=(1-yy)*((1-xx)*cr_lookup(p,0,hz)+xx*cr_lookup(p,.333f,hz))+yy*((1-xx)*cr_lookup(p,.667f,hz)+xx*cr_lookup(p,1,hz));break;}
   case 4:{float index=floorf(z*(1+16*a))*.333333f;x=cr_lookup(p,cr_wrap(index),hz);break;}
   case 5:x=sinf((1+12*a)*cr_sin(p)+(1+7*b)*cosf(CR_TAU*q));s->ph[1]=cr_wrap(q+step*(1+2*c));break;
   case 6:{float pivot=.05f+.9f*a,split=.05f+.9f*b;float w=p<pivot?p*split/pivot:split+(p-pivot)*(1-split)/(1-pivot);x=cr_sin(w);break;}
   case 7:x=2*fabsf(cr_wrap((cr_sin(p)*(1+6*a)+1)*.25f)*2-1)-1; x=(1-b)*x+b*cr_sin(p)*cr_sin(q);s->ph[1]=cr_wrap(q+step*(1+5*c));break;
   case 8:x=cr_saw(q,fminf(.45f,step*(1+7*a)));s->ph[1]=cr_wrap(q+step*(1+7*a));if(p+step>=1)s->ph[1]=0;break;
   case 9:{/* accent and slide + nonlinear four-stage ladder */
     s->glide+=(v->note-s->glide)*(f>0?1.f/(1+f*FS*.12f):1.f); dp=fminf(.45f,440.f*exp2f((s->glide-69)/12)/FS);
     float cut=1-expf(-CR_TAU*(90+9000*(a*a)*(.25f+.75f*expf(-z*(1+12*c))))/FS);
     float inp=b>.5f?cr_pulse(p,dp,.48f):cr_saw(p,dp);float accent=1+2*d*v->vel/127.f;
     inp=tanhf(inp*accent-(.2f+3.2f*e)*s->z[3]);
     for(int j=0;j<4;j++){s->z[j]+=cut*(tanhf(inp)-tanhf(s->z[j]));inp=s->z[j];}x=s->z[3]*1.5f;break;}
   case 10:x=tanhf((cr_lookup(p,a,hz)+.5f*cr_sin(p+(1+6*b)*cr_sin(q))+.3f*cr_sin(q*.5f))* (1+6*c));s->ph[1]=cr_wrap(q+step*2);break;
   case 11:for(int j=0;j<6;j++){float det=(j-2.5f)*a*.008f;x+=cr_saw(s->ph[j],step*(1+det))*.15f;if(j)s->ph[j]=cr_wrap(s->ph[j]+step*(1+det));}x+=.1f*cr_sin(p);break;
   case 12:x=.7f*cr_sin(p+(1+5*a)*expf(-z*(3+8*b))*cr_sin(p))+.22f*cr_sin(q)*expf(-z*35)+.2f*cr_sin(p);s->ph[1]=cr_wrap(q+step*6.94f);x*=expf(-z*(.35f+2*d));x=tanhf(x*(1+2*c))*.7f;break;
   case 13:case 14:{/* nonlinear driven delay-line approximations, not calibrated acoustic models */
     unsigned len=(unsigned)fminf(2047,fmaxf(4,FS/fmaxf(hz,22.f)*(mode==14?.5f:1)));
     unsigned r=(s->w+2048-len)%2048;float y=s->line[r];float drive=mode==13?tanhf((.2f+a-y)*(2+10*b))-.5f*(.2f+a-y):tanhf((.5f+a)*cr_sin(p)-y*(.7f+b));
     float loss=.15f+.7f*c;s->z[0]+=loss*(y-s->z[0]);s->line[s->w]=tanhf(s->z[0]*(.93f+.066f*(1-d))+.15f*drive+.002f*cr_rand(s));s->w=(s->w+1)%2048;x=y*.8f;break;}
   case 15:{uint32_t tt=(uint32_t)(z*(4000+12000*a));uint32_t u=(tt*((tt>>5)|(tt>>8)))^(tt>>3);x=(float)(u&255)/127.5f-1; if(b>.5f)x=sinf(x*6);break;}
   case 16:{/* bounded nonlinear oscillator */float dt=.006f,xx=s->z[0],yy=s->z[1],zz=s->z[2];if(z==0){xx=.1f;yy=.1f;zz=.1f;}
     s->z[0]=fmaxf(-40,fminf(40,xx+dt*10*(yy-xx)));s->z[1]=fmaxf(-40,fminf(40,yy+dt*(xx*(18+10*a-zz)-yy)));s->z[2]=fmaxf(-40,fminf(40,zz+dt*(xx*yy-2.6667f*zz)));x=tanhf(s->z[0]*.15f)*cr_sin(p);break;}
   case 17:x=cr_sin(p*(1+floorf(6*a)))*powf(fmaxf(0,cr_sin(s->ph[7])),4+8*b);break;
   case 18:{float r=cr_rand(s);if(r>1-(.001f+a*.02f))s->z[0]=1;s->z[0]*=.997f-b*.01f;x=s->z[0]*r*.8f+cr_sin(p)*s->z[0]*.15f;break;}
   case 19:x=cr_pulse(p,step,.125f+.75f*a)*.65f+cr_sin(q)*.2f;s->ph[1]=cr_wrap(q+step*2);x=roundf(x*(2+14*b))/(2+14*b);break;
   case 20:x=cr_sin(p+(2+10*a)*cr_sin(q)*expf(-z*(6+15*d)))*expf(-z*(2+15*b))+.12f*cr_rand(s)*expf(-z*30);s->ph[1]=cr_wrap(q+step*(1+9*c));dp=step*(1+e*expf(-z*45));break;
   case 21:{/* formant-wavelet train */float t0=p/fmaxf(hz,1),ff=500+2200*a;x=expf(-t0*(300+2200*b))*cr_sin(t0*ff);x+=.35f*expf(-t0*1200)*cr_sin(t0*(1800+2500*c));break;}
   case 22:{float y[6]={0};CrMatrix*mx=&cr_matrix[part];float norm=0;
     for(int j=0;j<6;j++){float pm=0,ratio=mx->set?mx->ratio[j]:(j+1.f);for(int k2=0;k2<6;k2++)pm+=s->prev[k2]*(mx->set?mx->matrix[j][k2]:(k2==j+1?b:0.f));
      float st=fminf(.45f,step*ratio);y[j]=cr_wave(cr_wrap(s->ph[j]+pm*.25f),mx->set?mx->wave[j]:0,st);
      if(j)s->ph[j]=cr_wrap(s->ph[j]+st);else dp=st;
      float ca=mx->set?mx->carrier[j]:(j==0?1.f:0.f);x+=y[j]*ca;norm+=fabsf(ca);}
     memcpy(s->prev,y,sizeof y);x/=fmaxf(1,norm);break;}
   case 23:{/* shared running clock, equal-tempered top octave and octave division */
    float midi=69+12*log2f(fmaxf(hz,1)/440);int oct=(int)floorf(midi/12),pc=(int)roundf(midi)-12*oct;
    double top=440*exp2((pc+108-69)/12.);double freq=2000000./fmax(1.,round(2000000./top))*exp2(oct-9);
    double time=(double)(cr_clock[part]-CTL+i)/FS;float ph=(float)(time*freq-floor(time*freq));
    x=.42f*cr_pulse(ph, fminf(.45f,freq/FS),.5f)+.28f*a*cr_pulse(cr_wrap(ph*2),fminf(.45f,2*freq/FS),.5f)+.2f*b*cr_pulse(cr_wrap(ph*4),fminf(.45f,4*freq/FS),.5f);
    x+=.12f*c*cr_sin(ph);break;}
   case 24:{/* tension-dispersed membrane, strike position and hand damping */
    float ratios[4]={1,1.59f+ .4f*a,2.14f+.5f*b,3.17f+.5f*c};
    for(int j=0;j<4;j++){float ph=s->ph[j];x+=cr_sin(ph)*expf(-z*(3+16*d+5*j))*(1-.15f*j);if(j)s->ph[j]=cr_wrap(ph+fminf(.45f,step*ratios[j]));}
    x=.24f*x+.2f*cr_rand(s)*expf(-z*(40+80*f));break;}
   case 25:{/* plucked string with nonlinear buzzing bridge */
    unsigned len=(unsigned)fminf(2047,fmaxf(4,FS/fmaxf(hz,22.f)));float y=s->line[(s->w+2048-len)%2048];
    s->z[0]+=(.15f+.65f*b)*(y-s->z[0]);float strike=z<.008f?cr_rand(s)*(.25f+.5f*a):0;
    s->line[s->w]=tanhf(s->z[0]*(.985f+.013f*(1-d))+strike+.035f*c*fabsf(y));s->w=(s->w+1)%2048;x=y+.25f*tanhf(y*(2+8*c));break;}
   case 26:{/* programmable PSG clock divisors, duty shape, stepped register DAC and LFSR noise */
    unsigned div=(unsigned)fmaxf(1,roundf(2000000/(16*fmaxf(hz,1))));float fq=2000000.f/(16*div),ds=fminf(.45f,fq/FS);dp=ds;
    unsigned duty=(unsigned)fminf(3,floorf(a*4));float pulse=cr_pulse(p,ds,(float[]){.125f,.25f,.5f,.75f}[duty]);
    if(q+ds*(1+15*c)>=1){uint32_t bit=(s->rng^(s->rng>>1))&1;s->rng=(s->rng>>1)|(bit<<14);if(!(s->rng&32767))s->rng=1;}
    s->ph[1]=cr_wrap(q+ds*(1+15*c));float no=(s->rng&1)?1:-1;
    float waveform=b<.33f?pulse:b<.66f?1-4*fabsf(p-.5f):no;
    x=roundf((waveform*(1-d)+d*no)*15)/15;break;}
   case 27:{/* pressure-driven reed, simple reflection and bell loss */
    unsigned len=(unsigned)fminf(2047,fmaxf(4,FS/(2*fmaxf(hz,22.f))));float reflected=-s->line[(s->w+2048-len)%2048];float pressure=.15f+.8f*a;
    float diff=pressure-reflected,opening=fmaxf(0,1-fabsf(diff)*(.5f+2*b));float flow=opening*sqrtf(fabsf(diff))*(diff<0?-1:1);
    float y=tanhf(reflected*.92f+flow*.32f+.002f*c*cr_rand(s));s->z[0]+=(.12f+.75f*d)*(y-s->z[0]);s->line[s->w]=s->z[0];s->w=(s->w+1)%2048;x=y;break;}
   case 28:{/* triggered decaying resonant oscillator, sweep and impact */
    dp=fminf(.45f,step*exp2f((6+24*a)*expf(-z*(15+65*c))/12));
    float click=cr_rand(s)*expf(-z*(180+400*d));x=tanhf(cr_sin(p)*(1+3*f))*expf(-z*(3+24*b))+.22f*d*click;break;}
   case 29:{/* metallic oscillator bank with high-pass and decay */
    float ratios[6]={1,1.342f,1.681f,2.123f,2.54f,3.157f};float h=0;
    for(int j=0;j<6;j++){float st=fminf(.45f,step*(8+24*a)*ratios[j]);h+=cr_pulse(s->ph[j],st,.5f);if(j)s->ph[j]=cr_wrap(s->ph[j]+st);else dp=st;}
    h=h/6*(1-d)+cr_rand(s)*d;s->z[0]+=(.05f+.5f*c)*(h-s->z[0]);x=(h-s->z[0])*expf(-z*(5+45*b));break;}
  }
  s->ph[0]=cr_wrap(s->ph[0]+fminf(.45f,dp));s->ph[7]=cr_wrap(s->ph[7]+(.3f+17*c)/FS);s->age+=1.f/FS;
  /* one-pole tone; level macro has an explicit floor for default patch */
  s->z[7]+=(.05f+.94f*e)*(x-s->z[7]);float y=s->z[7]*(.1f+.75f*h);
  if(!isfinite(y))y=0;
  out[i]+=voice_amp((int32_t)(fm_clampf(y,-1,1)*32767),m,i);
 }
}
static const engine_t ENG_CREATIVE={.name="CREATIVE",.edit={
 {"MODE",F_ENUM,0,29,0,CR_MODES,0},{"A",F_PCT,0,127,64,0,0},{"B",F_PCT,0,127,52,0,0},{"C",F_PCT,0,127,32,0,0},
 {"D",F_PCT,0,127,32,0,0},{"E",F_PCT,0,127,96,0,0},{"F",F_PCT,0,127,0,0,0},{"LEVEL",F_PCT,0,127,96,0,0}},
 .note_on=cr_note_on,.render=cr_render,.block=cr_block};
