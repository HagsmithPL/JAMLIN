/* SPDX-License-Identifier: MIT
 * Offline monophonic periodicity analysis and pitch-synchronous OLA.
 * No learned weights or dependency. Unvoiced input passes through. */
#define PITCH_HOP 256
typedef struct {float hz,confidence;} PitchFrame;
typedef struct {size_t frame;float midi;} Target;
static Target targets[30000];static size_t ntargets;static unsigned scale_mask=4095;
static float mono(Audio a,int64_t t){return (sample(a,t,0)+sample(a,t,a.ch-1))*.5f;}
static PitchFrame estimate_pitch(Audio a,int64_t center){
 enum{WIN=512,MIN=11,MAX=184};float x[WIN+MAX],corr[MAX+1]={0},mean=0,energy=0;
 for(int i=0;i<WIN+MAX;i++){int64_t t=center+(i-(WIN+MAX)/2)*4;x[i]=.25f*(mono(a,t)+mono(a,t+1)+mono(a,t+2)+mono(a,t+3));mean+=x[i];}
 mean/=WIN+MAX;for(int i=0;i<WIN+MAX;i++)x[i]-=mean;
 for(int i=0;i<WIN;i++)energy+=x[i]*x[i];
 if(energy<1e-5f)return (PitchFrame){0,0};
 float best=0;int lag=MIN;
 for(int j=MIN;j<=MAX;j++){float ab=0,b2=0;for(int i=0;i<WIN;i++){ab+=x[i]*x[i+j];b2+=x[i+j]*x[i+j];}corr[j]=ab/sqrtf(fmaxf(1e-15f,energy*b2));if(corr[j]>best){best=corr[j];lag=j;}}
 if(best<.72f)return (PitchFrame){0,best};
 for(int j=MIN+1;j<MAX;j++)if(corr[j]>=best*.92f&&corr[j]>=corr[j-1]&&corr[j]>=corr[j+1]){lag=j;break;}
 float frac=0;if(lag>MIN&&lag<MAX){float z=corr[lag-1]-2*corr[lag]+corr[lag+1];if(fabsf(z)>1e-7f)frac=lim(.5f*(corr[lag-1]-corr[lag+1])/z,-.5f,.5f);}
 return (PitchFrame){FS/(4*(lag+frac)),best};
}
static float nearest_note(float midi){
 int n=(int)roundf(midi),best=n;float err=1e9f;
 for(int j=n-12;j<=n+12;j++){int k=(j%12+12)%12;if((scale_mask&(1u<<k))&&fabsf(j-midi)<err){best=j;err=fabsf(j-midi);}}
 return best;
}
static void read_targets(const char*path,size_t length){
 FILE*f=fopen(path,"r");if(!f)fail("cannot open target notes");unsigned long long at;float note;int rc;
 while((rc=fscanf(f,"%llu %f",&at,&note))==2){if(ntargets==30000||at>=length||!isfinite(note)||note<0||note>127||(ntargets&&at<=targets[ntargets-1].frame))fail("invalid target note timeline");targets[ntargets++]=(Target){(size_t)at,note};}
 if(rc!=EOF||ferror(f)||fclose(f)||!ntargets||targets[0].frame!=0)fail("target notes must start at frame 0");
}
static float target_note(size_t at,float midi,float param){
 if(!ntargets)return param>0?param*127.f:nearest_note(midi);
 size_t lo=0,hi=ntargets;while(lo+1<hi){size_t mid=(lo+hi)/2;if(targets[mid].frame<=at)lo=mid;else hi=mid;}return targets[lo].midi;
}
static Audio tune(Audio a,float p,float q,float r,float mix){
 size_t n=(a.n+PITCH_HOP-1)/PITCH_HOP+1;PitchFrame *f=alloc(n,sizeof(*f));
 for(size_t i=0;i<n;i++)f[i]=estimate_pitch(a,(int64_t)i*PITCH_HOP);
 Audio o=new_audio(a.n,a.ch);float*w=alloc(a.n,sizeof(float));double center=0;float corrected=0;float base[4]={p,q,r,mix};
 while(center<a.n+800){
  size_t ix=(size_t)center/PITCH_HOP;if(ix>=n)ix=n-1;PitchFrame pf=f[ix];
  if(pf.hz<55||pf.confidence<.72f){center+=64;corrected=0;continue;}
  p=auto_norm(0,(size_t)center,base[0]);q=auto_norm(1,(size_t)center,base[1]);r=auto_norm(2,(size_t)center,base[2]);
  float raw=69+12*log2f(pf.hz/440.f),target=target_note((size_t)center,raw,p);
  float desired=raw+q*(target-raw);if(!corrected)corrected=desired;
  float ip=FS/pf.hz,op=FS/(440*exp2f((corrected-69)/12));
  op=lim(op,20,1500);float smooth=1-expf(-op/(1+FS*.15f*r));corrected+=smooth*(desired-corrected);
  op=lim(FS/(440*exp2f((corrected-69)/12)),20,1500);
  int64_t seed=(int64_t)llround(center),mark=seed;float mx=-1e30f;
  for(int j=-(int)roundf(ip*.5f);j<=(int)roundf(ip*.5f);j++){float x=mono(a,seed+j);if(x>mx){mx=x;mark=seed+j;}}
  float l=mono(a,mark-1),m=mono(a,mark),rr=mono(a,mark+1),d=l-2*m+rr;
  float delta=fabsf(d)>1e-8f?lim(.5f*(l-rr)/d,-.5f,.5f):0;
  float radius=fmaxf(ip,op);int64_t from=(int64_t)floor(center-radius),to=(int64_t)ceil(center+radius);
  for(int64_t i=from;i<=to;i++){if(i<0||(uint64_t)i>=a.n)continue;float off=(float)(i-center);if(fabsf(off)>radius)continue;float win=.5f+.5f*cosf((float)(TAU*.5)*off/radius);w[i]+=win;for(int c=0;c<a.ch;c++)o.v[i*a.ch+c]+=interp(a,mark+delta+off,c)*win;}
  center+=op;
 }
 for(size_t i=0;i<a.n;i++){size_t k=i/PITCH_HOP;float u=(float)(i%PITCH_HOP)/PITCH_HOP;float conf=f[k].confidence*(1-u)+f[k+1].confidence*u;float wet=lim((conf-.72f)/.15f,0,1)*auto_norm(3,i,base[3]);
  if(auto_norm(1,i,base[1])==0||w[i]<.05f)wet=0;for(int c=0;c<a.ch;c++)o.v[i*a.ch+c]=a.v[i*a.ch+c]*(1-wet)+wet*o.v[i*a.ch+c]/fmaxf(.05f,w[i]);}
 free(f);free(w);free(a.v);return o;
}
/* Frequency-domain formant-envelope warp; pitch bins retain original phases.
 * A short smoothing kernel estimates the spectral envelope, not a vocal tract model. */
static Audio formant(Audio a,float p,float q,float r,float mix){
 const int n=1024,hop=256;Audio o=new_audio(a.n,a.ch);float *weight=alloc(a.n,sizeof(float));float complex x[n];float env[n/2+1],mag[n/2+1],prefix[n/2+2];float base[4]={p,q,r,mix};float ratio=exp2f((p-.5f)*2.f);
 int width=3+(int)(q*22);for(int c=0;c<a.ch;c++)for(int64_t st=-(n-hop);st<(int64_t)a.n;st+=hop){
  size_t at=st<0?0:(size_t)st;p=auto_norm(0,at,base[0]);q=auto_norm(1,at,base[1]);r=auto_norm(2,at,base[2]);mix=auto_norm(3,at,base[3]);ratio=exp2f((p-.5f)*2.f);width=3+(int)(q*22);
  for(int j=0;j<n;j++)x[j]=sample(a,st+j,c)*(.5f-.5f*cosf((float)TAU*j/n));fft(x,n,0);
  prefix[0]=0;for(int j=0;j<=n/2;j++){mag[j]=cabsf(x[j]);prefix[j+1]=prefix[j]+mag[j];}
  for(int j=0;j<=n/2;j++){int l=j-width<0?0:j-width,h=j+width>n/2?n/2:j+width;env[j]=(prefix[h+1]-prefix[l])/(h-l+1);}
  for(int j=0;j<=n/2;j++){float v=lim(j/ratio,0,n/2);int k=(int)v;float e=env[k]*(1-(v-k))+env[k<n/2?k+1:k]*(v-k);float g=lim(e/fmaxf(.0001f,env[j]),.1f,5);g=powf(g,.25f+.75f*r);x[j]*=1+mix*(g-1);if(j&&j<n/2)x[n-j]=conjf(x[j]);}
  fft(x,n,1);for(int j=0;j<n;j++){int64_t i=st+j;if(i>=0&&(uint64_t)i<a.n){float w=.5f-.5f*cosf((float)TAU*j/n);o.v[i*a.ch+c]+=crealf(x[j])*w;if(!c)weight[i]+=w*w;}}
 }for(size_t i=0;i<a.n;i++)for(int c=0;c<a.ch;c++)o.v[i*a.ch+c]/=fmaxf(.001f,weight[i]);free(weight);free(a.v);return o;
}
