/* SPDX-License-Identifier: MIT
 * Original compact source-filter phoneme instrument. Approximate articulatory
 * categories, not a trained speech model or a human voice clone. */
typedef struct {float f[3],voiced,air,gain;} Phone;
static const char *const phone_names[]={"A","E","I","O","U","AE","AH","UH","M","N","NG","L","R","W","Y","S","SH","F","H","Z","V","TH","P","T","K","B","D","G","CH","J","SIL",NULL};
static const Phone phones[]={
 {{760,1200,2700},1,.02,1},{{470,1950,2650},1,.02,1},{{290,2350,3100},1,.02,1},
 {{500,900,2500},1,.02,1},{{310,700,2250},1,.02,1},{{640,1800,2600},1,.02,1},
 {{610,1350,2550},1,.03,1},{{410,1100,2450},1,.02,1},
 {{270,1000,2200},1,.01,.40},{{300,1700,2600},1,.01,.45},{{310,2200,2700},1,.01,.35},
 {{360,1450,2700},1,.02,.75},{{420,1250,1700},1,.03,.8},{{300,650,2250},1,.02,.8},
 {{300,2250,3050},1,.02,.8},{{1800,4400,7000},0,1,.85},{{1000,2700,4500},0,1,.9},
 {{1100,3300,5600},0,.75,.65},{{800,1700,3100},0,.7,.6},{{1300,4300,6800},.35,.7,.7},
 {{700,2800,4800},.5,.5,.65},{{1000,3500,5700},.1,.75,.6},
 {{500,1300,3000},0,.8,.65},{{900,3500,6500},0,1,.75},{{1000,2200,4200},0,1,.75},
 {{450,1100,2700},.5,.5,.7},{{800,2900,5000},.5,.7,.7},{{900,2000,3200},.5,.7,.7},
 {{1200,2700,5000},0,1,.85},{{700,2500,4400},.45,.8,.8},{{400,1250,2500},0,0,0}};
static float ph_get(int32_t *s){float x;memcpy(&x,s,4);return x;}
static void ph_set(int32_t *s,float x){memcpy(s,&x,4);}
static void phone_on(track_t*t,voice_t*v){unsigned id=t->p[P_E1];v->ph[2]=id|(id<<5)|((id>=22&&id<=27?0u:1023u)<<10);v->s[7]=(int32_t)(v->age*2246822519u)|1;}
static void phone_render(track_t*t,voice_t*v,int32_t*out,uint32_t n,const vmod_t*m){
 unsigned id=t->p[P_E1],old=v->ph[2]&31,prev=(v->ph[2]>>5)&31,age=v->ph[2]>>10;
 if(id!=old){prev=old;old=id;age=0;}
 float trans=16.f+12.f*t->p[P_E6],g=fminf(1.f,age/trans);
 const Phone*a=&phones[prev],*b=&phones[id];float f[3],damp[3],shift=exp2f(t->p[P_E2]/12.f);
 for(int j=0;j<3;j++){float hz=(a->f[j]+g*(b->f[j]-a->f[j]))*shift;f[j]=2*sinf(3.14159265359f*fminf(hz,7500)/FS);damp[j]=.42f-.0025f*t->p[P_E5];}
 float voiced=a->voiced+g*(b->voiced-a->voiced),air=a->air+g*(b->air-a->air),gain=a->gain+g*(b->gain-a->gain);
 if(id>=22&&id<=27){float burst=age<300?age/300.f:expf(-(age-300)/450.f);air*=burst;voiced*=.3f+.7f*burst;}
 float vib=sinf(v->ph[1]*(6.28318530718f/4294967296.f))*t->p[P_E4]*.00035f;
 uint32_t inc=(uint32_t)fmin(4294967295.0,(double)m->inc*exp2f(vib));
 v->ph[1]+=(uint32_t)(4294967296.0*(3+t->p[P_E7]*.04)*n/FS);
 float low=ph_get(&v->s[6]);float brightness=.06f+.006f*t->p[P_E3];
 for(unsigned i=0;i<n;i++){
  v->ph[0]+=inc;float phase=v->ph[0]*(1.f/4294967296.f);
  float glottal=phase<.55f?sinf(phase*3.14159265f/.55f):-.18f*sinf((phase-.55f)*3.14159265f/.45f);
  float noise=((int32_t)(noise32(&v->s[7])>>16)-32768)/32768.f;
  low+=brightness*(glottal-low);float src=voiced*(low-.20f)+noise*(air*.55f+.0014f*t->p[P_E0]*voiced);
  float sum=0;for(int j=0;j<3;j++){float l=ph_get(&v->s[j*2]),z=ph_get(&v->s[j*2+1]);z+=f[j]*(src-l-damp[j]*z);l+=f[j]*z;if(!isfinite(z)||fabsf(z)>12||fabsf(l)>12)z=l=0;ph_set(&v->s[j*2],l);ph_set(&v->s[j*2+1],z);sum+=z*(j==0?1:j==1?.72f:.46f);}
  out[i]+=voice_amp((int32_t)fmaxf(-32767,fminf(32767,sum*gain*21000)),m,i);
 }
 ph_set(&v->s[6],low);age=age<1000000?age+n:1000000;v->ph[2]=id|(prev<<5)|(age<<10);
}
static const engine_t ENG_PHONEME={.name="PHONEME",.page_title={"ARTICULATION","VOICE"},
 .edit={{"BREATH",F_PCT,0,127,12,NULL,NULL},{"PHONE",F_ENUM,0,30,0,phone_names,NULL},
 {"FORMANT",F_INT,-12,12,0,NULL,"st"},{"BRIGHT",F_PCT,0,127,75,NULL,NULL},
 {"VIB_DEPTH",F_PCT,0,127,0,NULL,NULL},{"RESONANCE",F_PCT,0,127,50,NULL,NULL},
 {"TRANSITION",F_PCT,0,127,35,NULL,NULL},{"VIB_RATE",F_PCT,0,127,55,NULL,NULL}},
 .poly=16,.note_on=phone_on,.render=phone_render};
