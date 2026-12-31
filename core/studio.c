/* SPDX-License-Identifier: MIT
 * Original offline DSP building blocks. Named ranges generated from studio.py.
 * Algorithms are independently authored from standard DSP techniques, not copied
 * from GPL/AGPL plugin implementations. libebur128 retains its own MIT notice.
 */
#include "studio_spec.h"
#include "ebur128.h"
#ifndef M_PI
#define M_PI 3.14159265358979323846
#endif
typedef struct{size_t t;double v;} StPoint;
typedef struct{StPoint *x;size_t n,cap,k;} StLane;
typedef struct{const StudioSpec *spec;double p[ST_MAX];StLane lane[ST_MAX];int active[ST_MAX],na;} StCfg;
static void st_read(StCfg*s,const char*path){
 FILE*f=fopen(path,"r");if(!f)fail("studio config");char buf[256],kind,extra;int i;unsigned long long t;double v;size_t count=0;
 while(fgets(buf,sizeof(buf),f)){if(strlen(buf)==sizeof(buf)-1&&buf[sizeof(buf)-2]!='\n')fail("studio line");
  if(buf[0]=='\n')continue;
  if(sscanf(buf," %c",&kind)!=1)fail("studio config row");
  if(kind=='P'){if(sscanf(buf," P %d %lf %c",&i,&v,&extra)!=2||i<0||i>=s->spec->n||!isfinite(v)||v<s->spec->p[i][1]||v>s->spec->p[i][2])fail("studio param");s->p[i]=v;}
  else if(kind=='A'){if(sscanf(buf," A %d %llu %lf %c",&i,&t,&v,&extra)!=3||i<0||i>=s->spec->n||!s->spec->p[i][3]||t>=MAX_FRAMES||!isfinite(v)||v<s->spec->p[i][1]||v>s->spec->p[i][2]||++count>30000)fail("studio automation");
   StLane*l=&s->lane[i];if(l->n&&t<=l->x[l->n-1].t)fail("studio automation order");
   if(l->n==l->cap){l->cap=l->cap?l->cap*2:16;StPoint*x=realloc(l->x,l->cap*sizeof(*x));if(!x)fail("studio lane allocation");l->x=x;}
   l->x[l->n++]=(StPoint){(size_t)t,v};
  }else fail("studio config kind");
 }fclose(f);
 for(i=0;i<s->spec->n;i++)if(s->lane[i].n){StLane*l=&s->lane[i];if(l->x[0].t){StPoint*x=realloc(l->x,(l->n+1)*sizeof(*x));if(!x)fail("studio initial point");l->x=x;memmove(x+1,x,l->n*sizeof(*x));x[0]=(StPoint){0,s->p[i]};l->n++;}s->active[s->na++]=i;}
}
static void st_tick(StCfg*s,size_t t){for(int j=0;j<s->na;j++){int i=s->active[j];StLane*l=&s->lane[i];while(l->k+1<l->n&&l->x[l->k+1].t<=t)l->k++;StPoint a=l->x[l->k];s->p[i]=a.v;if(l->k+1<l->n){StPoint b=l->x[l->k+1];s->p[i]+=(b.v-a.v)*(double)(t-a.t)/(b.t-a.t);}}}
static double st_db(double x){return 20*log10(fmax(1e-12,fabs(x)));}
static double st_gain(double d){return pow(10,d/20);}
static double st_coef(double ms){return exp(-1/(FS*.001*fmax(.001,ms)));}
static double st_lp(double f){return 1-exp(-TAU*f/FS);}
static double st_smooth(double cur,double val,double coeff){return val+coeff*(cur-val);}
typedef struct{double b0,b1,b2,a1,a2,z1,z2;} StBQ;
static void st_bq(StBQ*b,int type,double hz,double q,double db){
 double w=TAU*hz/FS,c=cos(w),a=sin(w)/(2*q),A=pow(10,db/40),k=2*sqrt(A)*a;
 double b0=1,b1=0,b2=0,a0=1,a1=0,a2=0;
 switch(type){
 case 1:b0=1+a*A;b1=-2*c;b2=1-a*A;a0=1+a/A;a1=-2*c;a2=1-a/A;break;
 case 2:b0=A*((A+1)-(A-1)*c+k);b1=2*A*((A-1)-(A+1)*c);b2=A*((A+1)-(A-1)*c-k);a0=(A+1)+(A-1)*c+k;a1=-2*((A-1)+(A+1)*c);a2=(A+1)+(A-1)*c-k;break;
 case 3:b0=A*((A+1)+(A-1)*c+k);b1=-2*A*((A-1)+(A+1)*c);b2=A*((A+1)+(A-1)*c-k);a0=(A+1)-(A-1)*c+k;a1=2*((A-1)-(A+1)*c);a2=(A+1)-(A-1)*c-k;break;
 case 4:b0=(1+c)/2;b1=-(1+c);b2=b0;a0=1+a;a1=-2*c;a2=1-a;break;
 case 5:b0=(1-c)/2;b1=1-c;b2=b0;a0=1+a;a1=-2*c;a2=1-a;break;
 case 6:b0=1;b1=-2*c;b2=1;a0=1+a;a1=-2*c;a2=1-a;break;
 case 7:b0=1-a;b1=-2*c;b2=1+a;a0=1+a;a1=-2*c;a2=1-a;break;
 case 8:b0=a;b1=0;b2=-a;a0=1+a;a1=-2*c;a2=1-a;break;
 }b->b0=b0/a0;b->b1=b1/a0;b->b2=b2/a0;b->a1=a1/a0;b->a2=a2/a0;
}
static double st_filter(StBQ*b,double x){double y=b->b0*x+b->z1;b->z1=b->b1*x-b->a1*y+b->z2;b->z2=b->b2*x-b->a2*y;return y;}
static double st_over(double x,double k){if(k<=0)return fmax(0,x);if(x<=-k/2)return 0;if(x>=k/2)return x;double y=x+k/2;return y*y/(2*k);}
static double st_curve(double level,const double*p,int mode){double x=level-p[0],g;
 if(mode==1)g=-(p[1]-1)*st_over(-x,p[2]);else if(mode==2)g=(1-1/p[1])*st_over(-x,p[2]);else g=-(1-1/p[1])*st_over(x,p[2]);
 return fmax(-p[6],fmin(p[6],g));
}
static Audio st_compress(Audio a,Audio side,StCfg*s){
 Audio o=new_audio(a.n,a.ch);double hp[2]={0},rms[2]={0},env[2]={0};
 for(size_t i=0;i<a.n;i++){st_tick(s,i);double*p=s->p,at=st_coef(p[3]),rel=st_coef(p[4]),rm=st_coef(p[8]),hf=st_lp(p[10]);double key[2],gain[2];long ahead=lround(p[11]*FS*.001);
  for(int c=0;c<a.ch;c++){double x=sample(side.v?side:a,i+ahead,c);hp[c]+=hf*(x-hp[c]);if(p[10]>0)x-=hp[c];rms[c]=st_smooth(rms[c],x*x,rm);key[c]=p[7]>=.5?sqrt(fmax(0,rms[c])):fabs(x);}
  double shared=a.ch==2?fmax(key[0],key[1]):key[0];
  for(int c=0;c<a.ch;c++){double g=st_curve(st_db(key[c]*(1-p[9])+shared*p[9]),p,(int)p[12]);env[c]=st_smooth(env[c],g,fabs(g)>fabs(env[c])?at:rel);gain[c]=st_gain(env[c]+p[5]);o.v[i*a.ch+c]=sample(a,i,c)*(1-p[13]+p[13]*gain[c]);}
 }free(a.v);return o;
}
static Audio st_eq(Audio a,Audio side,StCfg*s){
 Audio o=new_audio(a.n,a.ch);StBQ f[8][2]={0},det[8][2]={0};double e[8]={0},dyn[8]={0};
 for(size_t i=0;i<a.n;i++){st_tick(s,i);double y[2]={sample(a,i,0),sample(a,i,a.ch-1)},key[2]={sample(side.v?side:a,i,0),sample(side.v?side:a,i,a.ch-1)};
  for(int b=0;b<8;b++){double*p=s->p+1+9*b;int type=(int)p[0],channel=(int)p[1];if(!type)continue;double l=y[0],r=y[1],k0=key[0],k1=key[1];
   if(channel>=3&&a.ch==2){l=(y[0]+y[1])*.5;r=(y[0]-y[1])*.5;k0=(key[0]+key[1])*.5;k1=(key[0]-key[1])*.5;}
   if(!(i%16)){st_bq(&det[b][0],8,p[2],p[3],0);st_bq(&det[b][1],8,p[2],p[3],0);}
   double z0=st_filter(&det[b][0],k0),z1=st_filter(&det[b][1],k1),level=channel==1||channel==3?fabs(z0):channel==2||channel==4?fabs(z1):fmax(fabs(z0),fabs(z1));
   e[b]=st_smooth(e[b],level,st_coef(level>e[b]?p[7]:p[8]));double amt=fmin(1,fmax(0,(st_db(e[b])-p[6])/18));dyn[b]=p[5]*amt;
   if(!(i%16)){st_bq(&f[b][0],type,p[2],p[3],lim(p[4]+dyn[b],-36,36));st_bq(&f[b][1],type,p[2],p[3],lim(p[4]+dyn[b],-36,36));}
   if(channel!=2&&channel!=4)l=st_filter(&f[b][0],l);if(channel!=1&&channel!=3)r=st_filter(&f[b][1],r);
   if(channel>=3&&a.ch==2){y[0]=l+r;y[1]=l-r;}else{y[0]=l;y[1]=r;}
  }for(int c=0;c<a.ch;c++)o.v[i*a.ch+c]=sample(a,i,c)*(1-s->p[0])+y[c]*s->p[0];
 }free(a.v);return o;
}
/* LR4 crossover with a matched upper-frequency allpass on the lower branch.
 * Recombined dry is flat in magnitude, not zero-phase. */
typedef struct{StBQ lo[2],hi[2];} StLR;
static void st_lr_init(StLR*f,double hz){for(int j=0;j<2;j++){st_bq(&f->lo[j],5,hz,.7071067811865,0);st_bq(&f->hi[j],4,hz,.7071067811865,0);}}
static void st_split(StLR*f,double x,double*l,double*h){*l=st_filter(&f->lo[1],st_filter(&f->lo[0],x));*h=st_filter(&f->hi[1],st_filter(&f->hi[0],x));}
static Audio st_multi(Audio a,StCfg*s){
 if(s->p[0]>=s->p[1]*.8)fail("crossover order");
 StLR f[2][3]={0};double e[3]={0},env[3]={0};Audio o=new_audio(a.n,a.ch);
 for(int c=0;c<a.ch;c++){st_lr_init(&f[c][0],s->p[0]);st_lr_init(&f[c][1],s->p[1]);st_lr_init(&f[c][2],s->p[1]);}
 for(size_t i=0;i<a.n;i++){st_tick(s,i);double v[2][3]={{0}},g[3],wet=s->p[2];
  for(int c=0;c<a.ch;c++){double l,h,x,y;st_split(&f[c][0],sample(a,i,c),&l,&h);st_split(&f[c][1],h,&v[c][1],&v[c][2]);st_split(&f[c][2],l,&x,&y);v[c][0]=x+y;}
  for(int b=0;b<3;b++){double*p=s->p+3+b*7,k=fabs(v[0][b]);if(a.ch==2)k=fmax(k,fabs(v[1][b]));e[b]=st_smooth(e[b],k*k,st_coef(8));double z=st_curve(st_db(sqrt(e[b])),p,0);env[b]=st_smooth(env[b],z,st_coef(z<env[b]?p[3]:p[4]));g[b]=1-wet+wet*st_gain(env[b]+p[5]);}
  for(int c=0;c<a.ch;c++)o.v[i*a.ch+c]=wet==0?sample(a,i,c):v[c][0]*g[0]+v[c][1]*g[1]+v[c][2]*g[2];
 }free(a.v);return o;
}
static double st_truepeak(Audio a){
 ebur128_state*m=ebur128_init(a.ch,FS,EBUR128_MODE_TRUE_PEAK);if(!m)fail("meter init");double peak=0,x=0;float tail[64]={0};if(ebur128_add_frames_float(m,a.v,a.n)||ebur128_add_frames_float(m,tail,32))fail("meter add");for(int c=0;c<a.ch;c++){if(ebur128_true_peak(m,c,&x))fail("peak");peak=fmax(peak,x);}ebur128_destroy(&m);return peak;
}
static Audio st_limit(Audio a,StCfg*s){
 Audio o=new_audio(a.n,a.ch);size_t look=(size_t)lround(s->p[2]*FS*.001),*deque=alloc(look+2,sizeof(size_t)),cap=look+2,head=0,tail=0,right=0;float *peak=alloc(a.n,sizeof(float));double g=1;int fixed=!s->lane[0].n&&!s->lane[4].n&&s->p[4]>=.99999;
 // Precompute a windowed-sinc polyphase intersample estimate; independent final
 // libebur128 true-peak check handles residual errors and gain modulation.
 double k[4][24];for(int ph=1;ph<4;ph++){double norm=0;for(int j=0;j<24;j++){double x=j-11-ph*.25,w=.5+.5*cos(TAU*x/24);k[ph][j]=w*sin(M_PI*x)/(M_PI*x);norm+=k[ph][j];}for(int j=0;j<24;j++)k[ph][j]/=norm;}
 for(size_t i=0;i<a.n;i++)for(int c=0;c<a.ch;c++){double p=fabs(sample(a,i,c));for(int ph=1;ph<4;ph++){double v=0;for(int j=0;j<24;j++)v+=k[ph][j]*sample(a,(int64_t)i+j-11,c);p=fmax(p,fabs(v));}peak[i]=fmax(peak[i],p);}
 for(size_t i=0;i<a.n;i++){
  st_tick(s,i);double*p=s->p,drive=st_gain(p[1]),ceiling=st_gain(p[0]-.005);
  while(head!=tail&&deque[head]<i)head=(head+1)%cap;
  size_t end=i+look<a.n?i+look:a.n-1;
  while(right<=end){while(head!=tail&&peak[deque[(tail+cap-1)%cap]]<=peak[right])tail=(tail+cap-1)%cap;deque[tail]=right++;tail=(tail+1)%cap;}
  double next=fmin(1,ceiling/fmax(1e-12,peak[deque[head]]*drive));
  // Attack anticipates future peaks; release shortens on small gain recovery.
  if(next<g)g=st_smooth(g,next,st_coef(fmax(.01,p[2]*.22)));else g=st_smooth(g,next,st_coef(p[3]));
  g=fmin(g,fmin(1,ceiling/fmax(1e-12,peak[i]*drive)));
  for(int c=0;c<a.ch;c++)o.v[i*a.ch+c]=sample(a,i,c)*(1-p[4]+p[4]*drive*g);
 }if(fixed){double mx=st_truepeak(o),ceiling=st_gain(s->p[0]-.005);if(mx>ceiling)for(size_t j=0;j<o.n*o.ch;j++)o.v[j]*=ceiling/mx;}
 free(deque);free(peak);free(a.v);return o;
}
/* Antiderivative antialiasing, first-order divided differences. The analytical
 * integrals are for standard tanh, softsign, sine and hard clipping functions. */
static double st_shape(double x,int mode){switch(mode){case 1:return x/(1+fabs(x));case 2:return sin(x);case 3:return lim(x,-1,1);default:return tanh(x);}}
static double st_integral(double x,int mode){double a=fabs(x);switch(mode){case 1:return a-log1p(a);case 2:return -cos(x);case 3:return a<=1?.5*a*a:a-.5;default:return a+log1p(exp(-2*a))-log(2);}}
static double st_adaa(double x,double old,int mode){double d=x-old;return fabs(d)<1e-5?st_shape((x+old)*.5,mode):(st_integral(x,mode)-st_integral(old,mode))/d;}
static Audio st_color(Audio a,StCfg*s){
 int os=(int)s->p[3],mode=(int)s->p[2];if(os!=1&&os!=2&&os!=4)fail("oversample");Audio o=new_audio(a.n,a.ch);
 double lp[2]={0},old[2]={0},prev[2]={0};int radius=os==1?0:8*os,taps=radius*2+1;
 double*ring=alloc((size_t)taps*a.ch,sizeof(double)),*h=alloc(taps,sizeof(double)),sum=0;
 for(int j=-radius;j<=radius;j++){double x=(double)j/os,w=radius?(.5+.5*cos(M_PI*j/radius)):1;double val=j?sin(M_PI*.9*x)/(M_PI*x):.9;h[j+radius]=w*val;sum+=w*val;}for(int j=0;j<taps;j++)h[j]/=sum;
 // Render oversampled grid with a delayed FIR decimator; compensate delay by
 // indexing output at the centre. Bounded ring memory independent of song length.
 int64_t end=(int64_t)a.n*os+radius;for(int64_t k=-radius;k<end;k++){size_t frame=k<0?0:(size_t)k/os;if(frame>=a.n)frame=a.n-1;st_tick(s,frame);double*p=s->p;size_t w=(size_t)(k+radius)%taps;
  for(int c=0;c<a.ch;c++){double x=os==1?sample(a,k,c):sinc_at(a,(double)k/os,c,1,0,a.n);x=x*st_gain(p[0])+p[1];double y=st_adaa(x,old[c],mode)-st_shape(p[1],mode);old[c]=x;ring[w*a.ch+c]=y;}
  int64_t center=k-radius;if(center<0||center%os||center/os>=(int64_t)a.n)continue;size_t i=center/os; // automation for wet/output read on delayed iteration, <= 8 frames late
  for(int c=0;c<a.ch;c++){double y=0;for(int j=0;j<taps;j++)y+=h[j]*ring[((w+taps+1+j)%taps)*a.ch+c];lp[c]+=st_lp(s->p[5])*(y-lp[c]);y=lp[c]*st_gain(s->p[4]);o.v[i*a.ch+c]=(1-s->p[6])*sample(a,i,c)+s->p[6]*y;}
 }free(ring);free(h);free(a.v);return o;
}
static Audio st_tape(Audio a,StCfg*s){
 Audio o=new_audio(a.n,a.ch);double phase=0,flt[2]={0},old[2]={0};StBQ head[2]={0};
 for(size_t i=0;i<a.n;i++){st_tick(s,i);double*p=s->p;phase+=TAU*p[7]/FS;if(phase>TAU)phase-=TAU;double delay=(sin(phase)*p[5]+sin(TAU*6.17*i/FS)*p[6])*FS*.001;
  for(int c=0;c<a.ch;c++){if(!(i%16))st_bq(&head[c],1,p[3],.8,p[2]);double x=interp(a,i+delay,c),y=st_filter(&head[c],x);y=y*st_gain(p[0])+p[1];double z=st_adaa(y,old[c],0)-tanh(p[1]);old[c]=y;flt[c]+=st_lp(p[4])*(z-flt[c]);o.v[i*a.ch+c]=sample(a,i,c)*(1-p[9])+p[9]*flt[c]*st_gain(p[8]);}
 }free(a.v);return o;
}
static double st_read_delay(float*d,size_t n,size_t w,double delay){delay=fmax(1,fmin(n-2,delay));double r=w+ (double)n-delay;size_t j=(size_t)r%n;double f=r-floor(r);return d[j]*(1-f)+d[(j+1)%n]*f;}
static Audio st_delay(Audio a,StCfg*s){
 size_t cap=FS*2+16,w=0;float*l[2]={alloc(cap,sizeof(float)),alloc(cap,sizeof(float))};double phase=0,hp[2]={0},lp[2]={0};Audio o=new_audio(a.n,a.ch);
 for(size_t i=0;i<a.n;i++){st_tick(s,i);double*p=s->p,y[2]={0};phase+=TAU*p[4]/FS;if(phase>TAU)phase-=TAU;
  for(int c=0;c<a.ch;c++){double wet=st_read_delay(l[c],cap,w,(p[c]+p[5]*sin(phase+c*M_PI*.5))*FS*.001);hp[c]+=st_lp(p[6])*(wet-hp[c]);lp[c]+=st_lp(p[7])*(wet-(p[6]>0?hp[c]:0)-lp[c]);y[c]=lp[c];}
  for(int c=0;c<a.ch;c++){double feed=y[c]*(1-p[3])+y[a.ch-1-c]*p[3],drive=st_gain(p[8]);l[c][w]=lim(sample(a,i,c)+p[2]*(p[8]>0?tanh(feed*drive)/drive:feed),-64,64);o.v[i*a.ch+c]=sample(a,i,c)*(1-p[9])+p[9]*y[c];}w=(w+1)%cap;
 }free(l[0]);free(l[1]);free(a.v);return o;
}
static void st_hadamard(double*x){for(int step=1;step<8;step*=2)for(int i=0;i<8;i+=2*step)for(int j=i;j<i+step;j++){double a=x[j],b=x[j+step];x[j]=a+b;x[j+step]=a-b;}for(int i=0;i<8;i++)x[i]*=.3535533905932738;}
static Audio st_space(Audio a,StCfg*s){
 static const int lens[8]={1493,1723,2029,2281,2593,2857,3187,3511};double n[8],damp[8]={0},phase=0;size_t cap=(size_t)(4000*s->p[0])+200,w=0;float*line[8];for(int j=0;j<8;j++){n[j]=lens[j]*s->p[0];line[j]=alloc(cap,sizeof(float));}
 Audio o=new_audio(a.n,a.ch);
 for(size_t i=0;i<a.n;i++){st_tick(s,i);double*p=s->p,v[8],f[8],wet[2]={0};phase+=TAU*p[6]/FS;if(phase>TAU)phase-=TAU;
  double pre=p[3]*FS*.001,x[2]={interp(a,i-pre,0),interp(a,i-pre,a.ch-1)};
  for(int j=0;j<8;j++){v[j]=st_read_delay(line[j],cap,w,n[j]+p[7]*FS*.001*sin(phase*(1+.03*j)+j*1.724));damp[j]+=st_lp(p[2])*(v[j]-damp[j]);f[j]=damp[j];}
  st_hadamard(f);for(int j=0;j<8;j++){double decay=exp(-log(1000)*n[j]/(p[1]*FS)),inject=x[j%2]*((j&2)?-.23:.23);line[j][w]=lim(inject+decay*(p[5]*f[j]+(1-p[5])*damp[j]),-64,64);wet[0]+=v[j]*((j&1)?-.25:.25);wet[1]+=v[j]*((j&2)?-.25:.25);}
  double mid=(wet[0]+wet[1])*.5,sd=(wet[0]-wet[1])*.5*p[8];
  for(int c=0;c<a.ch;c++){double early=0;for(int j=0;j<4;j++)early+=interp(a,i-pre-(j*7+8+c*3)*FS*.001*p[0],c)*(.25/(j+1));o.v[i*a.ch+c]=sample(a,i,c)*(1-p[9])+p[9]*(mid+(c?-sd:sd)+p[4]*early);}
  w=(w+1)%cap;
 }for(int j=0;j<8;j++)free(line[j]);free(a.v);return o;
}
typedef struct{int age,len;double pos,step,pan;} StGrain;
static Audio st_grains(Audio a,StCfg*s){
 Audio o=new_audio(a.n,a.ch);StGrain gr[128]={0};double counter=1;int size=(int)round(s->p[0]*FS*.001);rnd=(uint32_t)s->p[10]+1;
 for(size_t i=0;i<a.n;i++){st_tick(s,i);double*p=s->p;counter+=p[1]/FS;
  if(counter>=1){counter-=1;for(int j=0;j<128;j++)if(gr[j].age>=gr[j].len){double speed=pow(2,(p[3]+noise()*p[4])/12);if((noise()+1)*.5<p[6])speed=-speed;double pos=(1-p[7])*(i-p[2]*FS*.001)+p[7]*(p[8]*(a.n-1));pos+=noise()*p[5]*FS*.001;gr[j]=(StGrain){0,size,pos,speed,noise()*p[9]};break;}}
  double y[2]={0},ws=0;for(int j=0;j<128;j++){StGrain*g=&gr[j];if(g->age>=g->len)continue;double w=.5-.5*cos(TAU*g->age/g->len);for(int c=0;c<a.ch;c++){double pan=a.ch==2?sqrt(fmax(0,1+(c?g->pan:-g->pan))):1;y[c]+=sinc_at(a,g->pos+g->age*g->step,c,fabs(g->step),0,a.n)*w*pan;}ws+=w;g->age++;}
  for(int c=0;c<a.ch;c++)o.v[i*a.ch+c]=(1-p[11])*sample(a,i,c)+p[11]*y[c]/fmax(1,ws);
 }free(a.v);return o;
}
static Audio st_spectrum(Audio a,Audio side,StCfg*s){
 size_t n=(size_t)s->p[8];if(n<256||n>4096||(n&(n-1)))fail("studio fft size");size_t hop=n/4;Audio o=new_audio(a.n,a.ch);float*ws=alloc(a.n,sizeof(float)),*win=alloc(n,sizeof(float)),*mag=alloc(n/2+1,sizeof(float)),*frozen=alloc((n/2+1)*a.ch,sizeof(float));
 float complex*x=alloc(n,sizeof(*x)),*y=alloc(n,sizeof(*y));for(size_t j=0;j<n;j++)win[j]=.5-.5*cos(TAU*j/n);
 // Anchor is fixed per analysis frame; when automated, recapture on the hop.
 for(int64_t t=-(int64_t)(n-hop);t<(int64_t)a.n;t+=hop){st_tick(s,t<0?0:(size_t)t);double*p=s->p;int64_t anchor=(int64_t)(p[1]*(a.n-1))-n/2;
  for(int c=0;c<a.ch;c++){
   for(size_t j=0;j<n;j++)x[j]=sample(a,t+j,c)*win[j];fft(x,n,0);
   if(p[0]>0){for(size_t j=0;j<n;j++)y[j]=sample(a,anchor+j,c)*win[j];fft(y,n,0);for(size_t j=0;j<=n/2;j++)frozen[c*(n/2+1)+j]=cabsf(y[j]);}
   if(side.v&&p[2]>0){for(size_t j=0;j<n;j++)y[j]=sample(side,t+j,c)*win[j];fft(y,n,0);}
   for(size_t j=0;j<=n/2;j++)mag[j]=cabsf(x[j]);
   for(size_t j=0;j<=n/2;j++){double hz=(double)j*FS/n,m=mag[j],avg=0;int cnt=0;
    for(int k=-3;k<=3;k++)if((int)j+k>=0&&(int)j+k<=(int)n/2){avg+=mag[(int)j+k];cnt++;}
    m=(1-p[3])*m+p[3]*avg/cnt;if(p[0]>0)m=(1-p[0])*m+p[0]*frozen[c*(n/2+1)+j];if(side.v)m=(1-p[2])*m+p[2]*cabsf(y[j]);
    m*=st_gain(lim(p[4]*log2(fmax(50,hz)/1000),-48,48));if(hz<p[6]||hz>p[7])m=0;
    double angle=cargf(x[j])+p[5]*noise()*M_PI;float complex z=m*(cos(angle)+I*sin(angle));if(!j||j==n/2)z=crealf(z);x[j]=z;if(j&&j<n/2)x[n-j]=conjf(z);
   }fft(x,n,1);for(size_t j=0;j<n;j++){int64_t f=t+j;if(f>=0&&(size_t)f<a.n){o.v[f*a.ch+c]+=crealf(x[j])*win[j];if(!c)ws[f]+=win[j]*win[j];}}
  }
 }
 // Automation consumed during STFT; reset lane cursors before final per-frame mix.
 for(int j=0;j<s->na;j++)s->lane[s->active[j]].k=0;
 for(size_t i=0;i<a.n;i++){st_tick(s,i);for(int c=0;c<a.ch;c++)o.v[i*a.ch+c]=(1-s->p[9])*sample(a,i,c)+s->p[9]*o.v[i*a.ch+c]/fmax(.00001,ws[i]);}
 free(x);free(y);free(ws);free(win);free(mag);free(frozen);free(a.v);return o;
}
static Audio st_shift(Audio a,StCfg*s){
 Audio o=new_audio(a.n,a.ch);double phase[2]={0},h[64];for(int j=1;j<64;j+=2)h[j]=2/(M_PI*j)*(.5+.5*cos(M_PI*j/64));
 for(size_t i=0;i<a.n;i++){st_tick(s,i);double*p=s->p;for(int c=0;c<a.ch;c++){double x=sample(a,i,c),hil=0;for(int j=1;j<64;j+=2)hil+=h[j]*(sample(a,(int64_t)i-j,c)-sample(a,(int64_t)i+j,c));double y=x*cos(phase[c])-hil*sin(phase[c]);y=(1-p[1])*y+p[1]*x*cos(phase[c]);o.v[i*a.ch+c]=(1-p[3])*x+p[3]*y;phase[c]=remainder(phase[c]+TAU*(p[0]+(c?1:-1)*p[2]*.5)/FS,TAU);}}
 free(a.v);return o;
}
static Audio st_stereo(Audio a,StCfg*s){
 if(a.ch==1)return a;Audio o=new_audio(a.n,2);StBQ high={0};size_t cap=FS/40+4,w=0;float*delay[2]={alloc(cap,sizeof(float)),alloc(cap,sizeof(float))};
 for(size_t i=0;i<a.n;i++){st_tick(s,i);double*p=s->p,l=sample(a,i,0),r=sample(a,i,1),mid=(l+r)*.5,sd=(l-r)*.5;
  if(!(i%16))st_bq(&high,4,fmax(1,p[2]),.70710678,0);
  double side=st_filter(&high,sd);sd=(p[2]>0?side:sd)*p[0]*(1-2*p[3]);
  double yl=mid+sd,yr=mid-sd;delay[0][w]=yl;delay[1][w]=yr;
  if(p[4]>0)yr=st_read_delay(delay[1],cap,w,p[4]*FS*.001);
  if(p[4]<0)yl=st_read_delay(delay[0],cap,w,-p[4]*FS*.001);
  yl*=fmin(1,1-p[1]);yr*=fmin(1,1+p[1]);o.v[2*i]=l*(1-p[5])+yl*p[5];o.v[2*i+1]=r*(1-p[5])+yr*p[5];w=(w+1)%cap;
 }free(delay[0]);free(delay[1]);free(a.v);return o;
}
static Audio st_transients(Audio a,StCfg*s){
 Audio o=new_audio(a.n,a.ch);double f[2]={0},sl[2]={0};for(size_t i=0;i<a.n;i++){st_tick(s,i);double*p=s->p,y[2];for(int c=0;c<a.ch;c++){double x=fabs(sample(a,i,c)),shared=a.ch==2?fmax(fabs(sample(a,i,0)),fabs(sample(a,i,1))):x;x=x*(1-p[4])+shared*p[4];f[c]=st_smooth(f[c],x,st_coef(p[2]));sl[c]=st_smooth(sl[c],x,st_coef(p[3]));double e=lim((f[c]-sl[c])/fmax(.0001,f[c]+sl[c]),-1,1);double db=p[0]*fmax(0,e)*2+p[1]*(1-fmin(1,fmax(0,e)*2));y[c]=sample(a,i,c)*st_gain(db);o.v[i*a.ch+c]=sample(a,i,c)*(1-p[5])+p[5]*y[c];}}
 free(a.v);return o;
}
#include "donors/airwindows/native_colors.h"
static Audio st_air_drive(Audio a,StCfg*s){
 Audio o=new_audio(a.n,a.ch);double prev[2]={0};for(size_t i=0;i<a.n;i++){st_tick(s,i);double*p=s->p;for(int c=0;c<a.ch;c++){double x=sample(a,i,c),y=aw_purest_drive(x*st_gain(p[1]),p[0],&prev[c])*st_gain(p[2]);o.v[i*a.ch+c]=(1-p[3])*x+p[3]*y;}}free(a.v);return o;
}
static Audio st_air_clip(Audio a,StCfg*s){
 Audio o=new_audio(a.n,a.ch);AWClip z[2]={0};double mix=0,outgain=1;
 for(size_t i=0;i<=a.n;i++){if(i<a.n)st_tick(s,i);double*p=s->p;for(int c=0;c<a.ch;c++){double wet=aw_clip_only_44100(sample(a,i,c)*st_gain(p[0]),&z[c]);if(i)o.v[(i-1)*a.ch+c]=(1-mix)*sample(a,i-1,c)+mix*outgain*wet;}mix=p[2];outgain=st_gain(p[1]);}free(a.v);return o;
}
/* An analysis/synthesis filter bank vocoder: envelope from modulator, independently
 * tuned carrier bands; formant shift changes analysis-to-synthesis mapping. */
static Audio st_vocoder(Audio a,Audio side,StCfg*s){
 if(!side.v)fail("vocoder modulator");int bands=(int)s->p[0];if(bands<8||bands>32)fail("vocoder bands");StBQ an[32][2]={0},car[32][2]={0},hi[2]={0};double env[32][2]={{0}},norm[32];Audio o=new_audio(a.n,a.ch);
 for(int b=0;b<bands;b++)norm[b]=s->p[1]*pow(s->p[2]/s->p[1],(b+.5)/bands);
 for(size_t i=0;i<a.n;i++){st_tick(s,i);double*p=s->p,attack=st_coef(p[4]),release=st_coef(p[5]);
  if(!(i%16))for(int c=0;c<a.ch;c++){st_bq(&hi[c],4,4500,.707,0);for(int b=0;b<bands;b++){st_bq(&an[b][c],8,lim(norm[b]/pow(2,p[3]/12),30,20000),p[6],0);st_bq(&car[b][c],8,norm[b],p[6],0);}}
  for(int c=0;c<a.ch;c++){double x=sample(a,i,c),m=sample(side,i,c),y=0;for(int b=0;b<bands;b++){double z=fabs(st_filter(&an[b][c],m));env[b][c]=st_smooth(env[b][c],z,z>env[b][c]?attack:release);y+=st_filter(&car[b][c],x)*env[b][c]*3;}y+=st_filter(&hi[c],m)*p[7];o.v[i*a.ch+c]=x*(1-p[9])+p[9]*y*st_gain(p[8]);}
 }free(a.v);return o;
}
/* Driven resonant mode bank. Pole radius controlled by RT60, stable bounded
 * Hz automation, side distribution and damping. */
static Audio st_resonance(Audio a,StCfg*s){
 Audio o=new_audio(a.n,a.ch);double re[6][2]={{0}},im[6][2]={{0}},lp[2]={0};
 for(size_t i=0;i<a.n;i++){st_tick(s,i);double*p=s->p,r=exp(-log(1000)/(p[0]*FS)),sum[2]={0};
  for(int c=0;c<a.ch;c++){double x=sample(a,i,c)*st_gain(p[3]);lp[c]+=st_lp(p[1])*(x-lp[c]);
   for(int j=0;j<6;j++){double f=p[5+2*j]*(1+(c?1:-1)*p[2]*.001*(j+1)),w=TAU*f/FS,rr=re[j][c],ii=im[j][c];re[j][c]=r*(rr*cos(w)-ii*sin(w))+(1-r)*lp[c];im[j][c]=r*(rr*sin(w)+ii*cos(w));sum[c]+=re[j][c]*st_gain(p[6+2*j])*2;}
   o.v[i*a.ch+c]=sample(a,i,c)*(1-p[4])+sum[c]*p[4];
  }
 }free(a.v);return o;
}
static void st_printnum(double x){if(isfinite(x))printf("%.10g",x);else printf("null");}
static void st_meter(const char*path,int ch){
 FILE*f=fopen(path,"rb");if(!f)fail("meter input");if(fseek(f,0,SEEK_END))fail("meter seek");long bytes=ftell(f);if(bytes<=0||bytes%(ch*4)||(unsigned long)(bytes/(ch*4))>MAX_FRAMES)fail("meter bounds");rewind(f);
 size_t frames=0;ebur128_state*m=ebur128_init(ch,FS,EBUR128_MODE_I|EBUR128_MODE_LRA|EBUR128_MODE_TRUE_PEAK);if(!m)fail("meter init");
 float data[8820];unsigned char raw[35280];double total=0,peak=0,ll=0,rr=0,xy=0,band[3]={0},lo[2]={0},hi[2]={0},lcoef=st_lp(200),hcoef=st_lp(2000),maxm=-INFINITY,maxs=-INFINITY;
 for(;;){size_t n=fread(raw,4*ch,4410,f);if(!n)break;for(size_t j=0;j<n;j++){for(int c=0;c<ch;c++){size_t k=j*ch+c,q=k*4;uint32_t v=(uint32_t)raw[q]|(uint32_t)raw[q+1]<<8|(uint32_t)raw[q+2]<<16|(uint32_t)raw[q+3]<<24;double x=(int32_t)v/32768.;data[k]=x;total+=x*x;peak=fmax(peak,fabs(x));lo[c]+=lcoef*(x-lo[c]);hi[c]+=hcoef*(x-hi[c]);double b[3]={lo[c],hi[c]-lo[c],x-hi[c]};for(int k2=0;k2<3;k2++)band[k2]+=b[k2]*b[k2];}if(ch==2){double l=data[j*2],r=data[j*2+1];ll+=l*l;rr+=r*r;xy+=l*r;}}frames+=n;if(ebur128_add_frames_float(m,data,n))fail("meter samples");double z;if(frames>=FS*.4&&!ebur128_loudness_momentary(m,&z))maxm=fmax(z,maxm);if(frames>=FS*3&&!ebur128_loudness_shortterm(m,&z))maxs=fmax(z,maxs);}
 fclose(f);double lu=-INFINITY,mom=-INFINITY,shortt=-INFINITY,lra=NAN,tp=0,x;if(frames>=FS*.4){ebur128_loudness_global(m,&lu);ebur128_loudness_momentary(m,&mom);}if(frames>=FS*3){ebur128_loudness_shortterm(m,&shortt);ebur128_loudness_range(m,&lra);}
 // Flush interpolation for peak only after recording loudness statistics.
 memset(data,0,64*sizeof(float));if(ebur128_add_frames_float(m,data,32))fail("meter flush");for(int c=0;c<ch;c++){if(ebur128_true_peak(m,c,&x))fail("meter peak");tp=fmax(tp,x);}ebur128_destroy(&m);
 printf("{\"frames\":%zu,\"channels\":%d,\"sample_rate\":%d,\"peak_dbfs\":%.9g,\"rms_dbfs\":%.9g,\"true_peak_dbtp\":%.9g,\"correlation\":",frames,ch,FS,st_db(peak),st_db(sqrt(total/(frames*ch))),st_db(tp));st_printnum(ll*rr>0?xy/sqrt(ll*rr):NAN);
 printf(",\"integrated_lufs\":");st_printnum(lu);printf(",\"loudness_estimate_lufs\":");st_printnum(lu);printf(",\"momentary_lufs\":");st_printnum(mom);printf(",\"shortterm_lufs\":");st_printnum(shortt);printf(",\"max_momentary_lufs\":");st_printnum(maxm);printf(",\"max_shortterm_lufs\":");st_printnum(maxs);printf(",\"lra_lu\":");st_printnum(lra);
 printf(",\"band_rms_dbfs\":{\"low_approx_under_200\":%.9g,\"mid_approx_200_2000\":%.9g,\"high_approx_over_2000\":%.9g},\"qualified\":\"libebur128 R128 implementation; band estimates approximate; not laboratory certified\"}\n",st_db(sqrt(band[0]/(frames*ch))),st_db(sqrt(band[1]/(frames*ch))),st_db(sqrt(band[2]/(frames*ch))));
}
static int studio_cli(int ac,char**av){
 if(!strcmp(av[1],"--meter")){if(ac!=4)fail("meter args");int ch=atoi(av[2]);if(ch!=1&&ch!=2)fail("meter channel");st_meter(av[3],ch);return 1;}
 if(strcmp(av[1],"--studio"))return 0;if(ac!=7&&ac!=8)fail("studio arguments");int ch=atoi(av[3]);if(ch!=1&&ch!=2)fail("studio channel");const StudioSpec*sp=NULL;for(size_t j=0;j<sizeof(studio_specs)/sizeof(studio_specs[0]);j++)if(!strcmp(av[2],studio_specs[j].name))sp=&studio_specs[j];if(!sp)fail("studio processor");
 StCfg s={0};s.spec=sp;for(int j=0;j<sp->n;j++)s.p[j]=sp->p[j][0];st_read(&s,av[6]);Audio a=read_raw(av[4],ch),side={0};if(ac==8)side=read_raw(av[7],ch);
 const char*n=sp->name;
 if(!strcmp(n,"compress"))a=st_compress(a,side,&s);else if(!strcmp(n,"limit"))a=st_limit(a,&s);else if(!strcmp(n,"equalizer"))a=st_eq(a,side,&s);else if(!strcmp(n,"multiband"))a=st_multi(a,&s);else if(!strcmp(n,"color"))a=st_color(a,&s);else if(!strcmp(n,"tape"))a=st_tape(a,&s);else if(!strcmp(n,"mod_delay"))a=st_delay(a,&s);else if(!strcmp(n,"space"))a=st_space(a,&s);else if(!strcmp(n,"grains"))a=st_grains(a,&s);else if(!strcmp(n,"spectrum"))a=st_spectrum(a,side,&s);else if(!strcmp(n,"shift"))a=st_shift(a,&s);else if(!strcmp(n,"stereo"))a=st_stereo(a,&s);else if(!strcmp(n,"transients"))a=st_transients(a,&s);else if(!strcmp(n,"air_drive"))a=st_air_drive(a,&s);else if(!strcmp(n,"air_clip"))a=st_air_clip(a,&s);else if(!strcmp(n,"vocoder"))a=st_vocoder(a,side,&s);else if(!strcmp(n,"resonance"))a=st_resonance(a,&s);else fail("studio dispatch");
 write_raw(a,av[5]);stats(a);free(a.v);free(side.v);for(int j=0;j<sp->n;j++)free(s.lane[j].x);return 1;
}
