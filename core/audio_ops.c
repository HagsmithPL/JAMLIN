/* SPDX-License-Identifier: MIT
 * Stereo sample events, bandlimited resampling, variable time/pitch mapping,
 * and causal delayed-edge modular routing. Original DSP, no bundled assets. */
static long long scanint(FILE*f,long long lo,long long hi){long long v;if(fscanf(f,"%lld",&v)!=1||v<lo||v>hi)fail("invalid operation integer");return v;}
static double scandbl(FILE*f,double lo,double hi){double v;if(fscanf(f,"%lf",&v)!=1||!isfinite(v)||v<lo||v>hi)fail("invalid operation number");return v;}
static FILE*read_config(const char*p){FILE*f=fopen(p,"r");if(!f)fail("operation config");return f;}
static void finish_config(FILE*f){char c;if(fscanf(f," %c",&c)!=EOF||ferror(f))fail("extra operation data");fclose(f);}
static float sinc_at(Audio a,double pos,int c,double speed,size_t lo,size_t hi){
 if(!isfinite(pos)||pos<(double)lo||pos>=(double)hi)return 0;
 if(speed<=1.00001&&fabs(pos-round(pos))<1e-8)return sample(a,(int64_t)llround(pos),c);
 /* 24-tap raised cosine window, cutoff shrinks for downsampling. */
 int64_t j=(int64_t)floor(pos);double cutoff=fmin(1.,1./speed),sum=0,norm=0;
 for(int k=-11;k<=12;k++){int64_t at=j+k;double d=pos-at;if(fabs(d)>=12)continue;double s=d*cutoff*TAU*.5;
  double w=(fabs(s)<1e-8?cutoff:sin(s)/(d*TAU*.5))*(.5+.5*cos(d*TAU/24));
  if(at>=(int64_t)lo&&(uint64_t)at<hi)sum+=w*sample(a,at,c);norm+=w;}
 return fabs(norm)>1e-8?(float)(sum/norm):0;
}
static Audio resample(Audio a,double rate){double step=rate/FS;size_t n=(size_t)fmax(1,round(a.n/step));Audio o=new_audio(n,a.ch);
 for(size_t i=0;i<n;i++)for(int c=0;c<a.ch;c++)o.v[i*a.ch+c]=sinc_at(a,i*step,c,step,0,a.n);
 free(a.v);return o;
}
typedef struct{double frame,x,y,z;} Point3;
static Point3 point3(Point3 *p,int n,double f){if(n==1||f<=p[0].frame)return p[0];int lo=0,hi=n;while(lo+1<hi){int mid=(lo+hi)/2;if(p[mid].frame<=f)lo=mid;else hi=mid;}if(hi==n)return p[lo];double t=(f-p[lo].frame)/(p[hi].frame-p[lo].frame);return(Point3){f,p[lo].x+(p[hi].x-p[lo].x)*t,p[lo].y+(p[hi].y-p[lo].y)*t,p[lo].z+(p[hi].z-p[lo].z)*t};}
static Audio sample_events(const char*cfg,int ns,char **paths){
 if(ns<1||ns>64)fail("sample source count");Audio *src=alloc(ns,sizeof(*src));size_t mem=0;
 for(int j=0;j<ns;j++){src[j]=read_raw(paths[j],2);mem+=src[j].n*8;if(mem>128u*1024u*1024u)fail("aggregate sampler source storage exceeds 128 MiB");}
 FILE*f=read_config(cfg);size_t length=scanint(f,1,MAX_FRAMES),count=scanint(f,1,30000);Audio o=new_audio(length,2);uint64_t work=0;
 for(size_t ev=0;ev<count;ev++){
  int si=scanint(f,0,ns-1);Audio a=src[si];size_t at=scanint(f,0,length-1),dur=scanint(f,1,length-at);
  size_t start=scanint(f,0,a.n-1),end=scanint(f,start+1,a.n);int mode=scanint(f,0,3),reverse=scanint(f,0,1);
  size_t ls=scanint(f,start,end-1),le=scanint(f,ls+1,end),cross=scanint(f,0,(le-ls)/2);
  double step=scandbl(f,1./1024,128),gain=scandbl(f,0,16),pan=scandbl(f,-1,1);
  size_t attack=scanint(f,0,dur),release=scanint(f,0,length-at-dur);int np=scanint(f,1,4096);
  if((work+=dur+release)>FS*6000ull)fail("sampler work limit");Point3 *points=alloc(np,sizeof(*points));
  for(int j=0;j<np;j++){points[j].frame=scanint(f,j?(long long)points[j-1].frame+1:0,j?(long long)(dur+release):0);
   points[j].x=scandbl(f,-48,48);points[j].y=scandbl(f,0,4);points[j].z=scandbl(f,-1,1);}
  double pos=reverse?end-1:start;int dir=reverse?-1:1;double span=le-ls;
  for(size_t i=0;i<dur+release;i++){
   Point3 pt=point3(points,np,i);double speed=step*exp2(pt.x/12);if(speed>128||speed<1./1024)fail("sample instantaneous pitch out of range");
   double amp=gain*pt.y*(attack?fmin(1.,(double)(i+1)/attack):1.);
   if(i>=dur)amp*=release?1.-(double)(i-dur+1)/release:0;
   double pn=lim(pan+pt.z,-1,1),gl=cos((pn+1)*TAU/8)*1.41421356237,gr=sin((pn+1)*TAU/8)*1.41421356237;
   if(pos<start||pos>=end)break;
   for(int c=0;c<2;c++){
    float x=sinc_at(a,pos,c,speed,start,end);
    if((mode==1||(mode==3&&i<dur))&&cross){if(dir>0&&pos>=le-cross&&pos<le){double k=(pos-(le-cross))/cross;x=(float)(x*(1-k)+sinc_at(a,ls+pos-(le-cross),c,speed,start,end)*k);}
     else if(dir<0&&pos>=ls&&pos<ls+cross){double k=(ls+cross-pos)/cross;x=(float)(x*(1-k)+sinc_at(a,le-cross+pos-ls,c,speed,start,end)*k);}}
    o.v[2*(at+i)+c]+=(float)(x*amp*(c?gr:gl));
   }
   pos+=dir*speed;
   if(mode==1||(mode==3&&i+1<dur)){double period=span-cross;if(dir>0&&pos>=le)pos=ls+cross+fmod(pos-le,period);if(dir<0&&pos<ls)pos=le-cross-1e-6-fmod(ls-pos,period);}
   if(mode==2&&((dir>0&&pos>=le)||(dir<0&&pos<ls))){double t=dir>0?pos-ls:2*span-(pos-ls);t=fmod(t,2*span);if(t<0)t+=2*span;dir=t<span?1:-1;pos=ls+(t<span?t:2*span-t);if(pos>=le)pos=le-1e-6;}
  }free(points);
 }finish_config(f);for(int j=0;j<ns;j++)free(src[j].v);free(src);return o;
}
/* Arbitrary increasing (output,input) map; independent pitch curve. A
 * phase-vocoder tracks instantaneous frequency per input bin and remaps bins.
 * Optional envelope compensation: 0=none, 1=preserve coarse envelope. */
static double map_value(Point3*p,int n,double f){if(f<p[0].frame){double slope=(p[1].x-p[0].x)/(p[1].frame-p[0].frame);return p[0].x+(f-p[0].frame)*slope;}if(f>p[n-1].frame){double slope=(p[n-1].x-p[n-2].x)/(p[n-1].frame-p[n-2].frame);return p[n-1].x+(f-p[n-1].frame)*slope;}return point3(p,n,f).x;}
static double wrap_phase(double p){return remainder(p,TAU);}
static Audio phasewarp(Audio a,const char*cfg){
 FILE*f=read_config(cfg);size_t length=scanint(f,1,MAX_FRAMES);int nm=scanint(f,2,4096),np=scanint(f,1,4096);float preserve=scandbl(f,0,1);
 Point3*m=alloc(nm,sizeof(*m)),*pitch=alloc(np,sizeof(*pitch));for(int j=0;j<nm;j++){m[j].frame=scanint(f,j?(long long)m[j-1].frame+1:0,j?(long long)length:0);m[j].x=scandbl(f,j?m[j-1].x:0,a.n);}
 if(m[nm-1].frame!=length)fail("warp map must end at length");
 for(int j=0;j<np;j++){pitch[j].frame=scanint(f,j?(long long)pitch[j-1].frame+1:0,j?(long long)length:0);pitch[j].x=scandbl(f,-36,36);}
 finish_config(f);const int n=2048,h=256,bins=n/2+1;Audio o=new_audio(length,a.ch);
 float *w=alloc(length,sizeof(float)),*last=alloc(bins,sizeof(float)),*acc=alloc(bins,sizeof(float)),*freq=alloc(bins,sizeof(float)),*env=alloc(bins,sizeof(float)),*prefix=alloc(bins+1,sizeof(float));
 float complex *sp=alloc(n,sizeof(*sp)),*dst=alloc(n,sizeof(*dst));float *win=alloc(n,sizeof(float));for(int j=0;j<n;j++)win[j]=.5f-.5f*cosf((float)TAU*j/n);
 for(int c=0;c<a.ch;c++){double before=0;int first=1;memset(acc,0,bins*sizeof(float));memset(freq,0,bins*sizeof(float));
  for(int64_t t=0;t<(int64_t)length+n/2;t+=h){double in=map_value(m,nm,t),advance=in-before;double ratio=exp2(point3(pitch,np,t).x/12);
   for(int j=0;j<n;j++)sp[j]=interp(a,in+j-n/2,c)*win[j];fft(sp,n,0);memset(dst,0,n*sizeof(*dst));prefix[0]=0;
   for(int k=0;k<bins;k++)prefix[k+1]=prefix[k]+cabsf(sp[k]);for(int k=0;k<bins;k++){int lo=k>12?k-12:0,hi=k+13<bins?k+13:bins;env[k]=(prefix[hi]-prefix[lo])/(hi-lo);}
   for(int k=0;k<bins;k++){float phase=cargf(sp[k]),mag=cabsf(sp[k]),omega=(float)(TAU*k/n);if(first){acc[k]=phase;freq[k]=omega;}else if(advance>.001){freq[k]=omega+wrap_phase(phase-last[k]-omega*advance)/advance;}last[k]=phase;
    if(!first)acc[k]=(float)wrap_phase(acc[k]+freq[k]*ratio*h);double ix=k*ratio;if(ix>=bins-1)continue;int j=(int)ix;float frac=ix-j;
    if(preserve>0){float desired=env[j]*(1-frac)+env[j+1]*frac;mag*=powf(lim(desired/fmaxf(.0001f,env[k]),.08f,12),preserve);}
    float complex z=mag*(cosf(acc[k])+I*sinf(acc[k]));dst[j]+=z*(1-frac);dst[j+1]+=z*frac;
   }dst[0]=crealf(dst[0]);dst[n/2]=crealf(dst[n/2]);for(int k=1;k<n/2;k++)dst[n-k]=conjf(dst[k]);fft(dst,n,1);
   for(int j=0;j<n;j++){int64_t k=t+j-n/2;if(k>=0&&(uint64_t)k<length){o.v[k*a.ch+c]+=crealf(dst[j])*win[j];if(!c)w[k]+=win[j]*win[j];}}
   before=in;first=0;
  }
 }for(size_t i=0;i<length;i++)for(int c=0;c<a.ch;c++)o.v[i*a.ch+c]/=fmaxf(.001f,w[i]);free(m);free(pitch);free(w);free(last);free(acc);free(freq);free(env);free(prefix);free(sp);free(dst);free(win);free(a.v);return o;
}
/* Programmable graph with explicit delay per edge. Instantaneous edges forward
 * only; cyclic edges must delay at least one frame. Saturated finite headroom. */
typedef struct{int from,to;size_t delay,pos;float gain,*line;} NetEdge;
static Audio network(const char*cfg,int ns,char**paths){
 if(ns<1||ns>32)fail("network source count");Audio a[32]={{0}};size_t mem=0;
 for(int j=0;j<ns;j++){a[j]=read_raw(paths[j],2);mem+=8*a[j].n;if(mem>128u*1024u*1024u)fail("network input budget");}
 FILE*f=read_config(cfg);size_t length=scanint(f,1,MAX_FRAMES);int nn=scanint(f,1,64),ne=scanint(f,1,256),output=scanint(f,0,nn-1);
 int type[64],source[64];float par[64],val[64][2]={{0}},state[64][2]={{0}};NetEdge*edges=alloc(ne,sizeof(*edges));
 for(int j=0;j<nn;j++){type[j]=scanint(f,0,5);source[j]=scanint(f,0,ns-1);par[j]=scandbl(f,-16,16);}
 for(int j=0;j<ne;j++){NetEdge*e=&edges[j];e->from=scanint(f,0,nn-1);e->to=scanint(f,0,nn-1);e->delay=scanint(f,0,FS*5);e->gain=scandbl(f,-4,4);if(!e->delay&&e->from>=e->to)fail("instantaneous graph cycle");if(e->delay){mem+=e->delay*8;if(mem>128u*1024u*1024u)fail("network delay budget");e->line=alloc(e->delay*2,sizeof(float));}}
 finish_config(f);Audio o=new_audio(length,2);for(size_t i=0;i<length;i++){
  memset(val,0,sizeof(val));for(int j=0;j<ne;j++){NetEdge*e=&edges[j];if(e->delay)for(int c=0;c<2;c++)val[e->to][c]+=e->gain*e->line[e->pos*2+c];}
  for(int j=0;j<nn;j++){for(int c=0;c<2;c++){float x=val[j][c];switch(type[j]){
    case 0:x+=sample(a[source[j]],i,c)*par[j];break;case 1:x*=par[j];break;case 2:state[j][c]+=lim(par[j],.0001f,1)*(x-state[j][c]);x=state[j][c];break;
    case 3:x=tanhf(x*par[j]);break;case 4:state[j][c]+=lim(par[j],.0001f,1)*(x-state[j][c]);x-=state[j][c];break;case 5:break;}
   val[j][c]=lim(x,-16,16);}
   for(int k=0;k<ne;k++){NetEdge*e=&edges[k];if(e->from==j&&!e->delay)for(int c=0;c<2;c++)val[e->to][c]+=val[j][c]*e->gain;}
  }for(int c=0;c<2;c++)o.v[2*i+c]=val[output][c];for(int j=0;j<ne;j++){NetEdge*e=&edges[j];if(e->delay){for(int c=0;c<2;c++)e->line[2*e->pos+c]=val[e->from][c];e->pos=(e->pos+1)%e->delay;}}
 }for(int j=0;j<ne;j++)free(edges[j].line);for(int j=0;j<ns;j++)free(a[j].v);free(edges);return o;
}
#include "acoustic.c"
static int audio_cli(int ac,char**av){
 Audio a={0};const char*out=NULL;
 if(!strcmp(av[1],"--resample")){if(ac!=6)fail("resample INPUT OUTPUT CHANNELS RATE");int ch=atoi(av[4]),rate=atoi(av[5]);if((ch!=1&&ch!=2)||rate<1000||rate>384000)fail("input format");a=resample(read_raw(av[2],ch),rate);out=av[3];}
 else if(!strcmp(av[1],"--sample")){if(ac<5)fail("sample OUTPUT CONFIG INPUT...");a=sample_events(av[3],ac-4,av+4);out=av[2];}
 else if(!strcmp(av[1],"--warp")){if(ac!=6)fail("warp INPUT OUTPUT CHANNELS CONFIG");int ch=atoi(av[4]);if(ch!=1&&ch!=2)fail("channels");a=phasewarp(read_raw(av[2],ch),av[5]);out=av[3];}
 else if(!strcmp(av[1],"--network")){if(ac<5)fail("network OUTPUT CONFIG INPUT...");a=network(av[3],ac-4,av+4);out=av[2];}
 else if(!strcmp(av[1],"--strings")){if(ac!=4&&ac!=5)fail("strings OUTPUT CONFIG [EXCITATION]");Audio x=ac==5?read_raw(av[4],2):(Audio){0};a=string_render(av[3],x);out=av[2];}
 else if(!strcmp(av[1],"--amp-model")){if(ac!=5)fail("amp-model INPUT OUTPUT CONFIG");a=amp_model(read_raw(av[2],2),av[4]);out=av[3];}
 else if(!strcmp(av[1],"--sympathetic")){if(ac!=5)fail("sympathetic INPUT OUTPUT CONFIG");a=sympathetic(read_raw(av[2],2),av[4]);out=av[3];}
 else return 0;
 write_raw(a,out);stats(a);free(a.v);return 1;
}
