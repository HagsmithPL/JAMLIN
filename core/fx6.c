/* SPDX-License-Identifier: MIT
 * Small original production DSP extensions. Shared algorithms, not branded
 * hardware circuit or standards-certified emulations. */
static Audio spectral_morph(Audio a,Audio side,float p,float q,float r,float mix){
 enum{N=1024,H=256};Audio o=new_audio(a.n,a.ch);float*w=alloc(a.n,sizeof(float));float complex x[N],y[N];float base[4]={p,q,r,mix};
 for(int c=0;c<a.ch;c++)for(int64_t st=-(N-H);st<(int64_t)a.n;st+=H){
  size_t at=st<0?0:st;p=auto_norm(0,at,base[0]);q=auto_norm(1,at,base[1]);r=auto_norm(2,at,base[2]);mix=auto_norm(3,at,base[3]);
  for(int j=0;j<N;j++){float win=.5f-.5f*cosf((float)TAU*j/N);x[j]=sample(a,st+j,c)*win;y[j]=side.v?sample(side,st+j,c)*win:0;}fft(x,N,0);if(side.v)fft(y,N,0);else memcpy(y,x,sizeof y);
  for(int j=0;j<=N/2;j++){float ix=lim(j*exp2f((q-.5f)*2),0,N/2);int k=(int)ix;float frac=ix-k;float complex z=y[k]*(1-frac)+y[k<N/2?k+1:k]*frac;
   float mag=cabsf(x[j]),target=cabsf(z),phase=cargf(x[j]),diff=remainderf(cargf(z)-phase,(float)TAU);float blend=p*mix;
   float m=mag+(target-mag)*blend;phase+=diff*r*blend;x[j]=m*(cosf(phase)+I*sinf(phase));if(j&&j<N/2)x[N-j]=conjf(x[j]);else x[j]=crealf(x[j]);}
  fft(x,N,1);for(int j=0;j<N;j++){int64_t i=st+j;if(i>=0&&(uint64_t)i<a.n){float win=.5f-.5f*cosf((float)TAU*j/N);o.v[i*a.ch+c]+=win*crealf(x[j]);if(!c)w[i]+=win*win;}}
 }for(size_t i=0;i<a.n;i++)for(int c=0;c<a.ch;c++)o.v[i*a.ch+c]/=fmaxf(.001f,w[i]);free(w);free(a.v);return o;
}
static Audio lpc_voice(Audio a,Audio side,float p,float q,float r,float mix){
 enum{N=512,ORDER=18,H=128};Audio o=new_audio(a.n,a.ch);float base[4]={p,q,r,mix};float history[2][ORDER]={{0}},coef[ORDER+1]={0},phase=0,energy=0;int order=12;
 for(size_t i=0;i<a.n;i++){
  if(!(i%H)){p=auto_norm(0,i,base[0]);q=auto_norm(1,i,base[1]);r=auto_norm(2,i,base[2]);mix=auto_norm(3,i,base[3]);order=6+(int)(r*12);
   float buf[N],corr[ORDER+1]={0},a0[ORDER+1]={1},a1[ORDER+1]={0};float mean=0;
   for(int j=0;j<N;j++){buf[j]=mono(a,(int64_t)i+j-N/2);mean+=buf[j];}mean/=N;
   for(int j=0;j<N;j++)buf[j]=(buf[j]-mean)*(.54f-.46f*cosf((float)TAU*j/(N-1)));
   for(int k=0;k<=order;k++)for(int j=k;j<N;j++)corr[k]+=buf[j]*buf[j-k];
   float err=corr[0]+1e-7f;for(int k=1;k<=order;k++){
    float sum=corr[k];for(int j=1;j<k;j++)sum+=a0[j]*corr[k-j];float reflect=lim(-sum/err,-.94f,.94f);
    memcpy(a1,a0,sizeof a0);for(int j=1;j<k;j++)a1[j]=a0[j]+reflect*a0[k-j];a1[k]=reflect;memcpy(a0,a1,sizeof a0);err=fmaxf(1e-7f,err*(1-reflect*reflect));
   }for(int k=1;k<=ORDER;k++)coef[k]=k<=order?a0[k]*powf(.98f,k):0;energy=sqrtf(fmaxf(0,err/N));
  }
  float hz=ntargets?440*exp2f((target_note(i,60,0)-69)/12):55+495*p;hz=lim(hz,20,3500);phase+=hz/FS;float pulse=0;if(phase>=1){phase-=1;pulse=sqrtf(FS/hz);}
  float ex=energy*((1-q)*pulse+q*noise()*1.7f);
  for(int c=0;c<a.ch;c++){float y=side.v?sample(side,i,c)*energy*4:ex;for(int k=1;k<=order;k++)y-=coef[k]*history[c][k-1];y=lim(y,-4,4);memmove(history[c]+1,history[c],(ORDER-1)*sizeof(float));history[c][0]=y;o.v[i*a.ch+c]=(1-mix)*a.v[i*a.ch+c]+mix*y;}
 }free(a.v);return o;
}
/* Four-delay scattering network (orthogonal matrix), distinct diffusion,
 * plate/spring coloration and octave-swept regenerative read mode. */
static Audio spaceverb(Audio a,float p,float q,float r,float mix){
 Audio o=new_audio(a.n,a.ch);size_t cap=16384;float *line=alloc(4*cap,sizeof(float));float damp[4]={0},ap[4]={0},base[4]={p,q,r,mix};unsigned w=0;float phase=0;
 for(size_t i=0;i<a.n;i++){
  if(!(i%32)){p=auto_norm(0,i,base[0]);q=auto_norm(1,i,base[1]);r=auto_norm(2,i,base[2]);mix=auto_norm(3,i,base[3]);}
  int mode=(int)fmin(3,floor(p*4));float lens[][4]={{997,1429,1867,2137},{1429,1999,2719,3253},{631,877,1163,1301},{1987,2801,3571,4441}};float v[4],fb=.22f+.74f*q;
  phase+=1.f/1024;if(phase>=1)phase-=1;
  for(int j=0;j<4;j++){float *b=line+j*cap;float delay=lens[mode][j],rp=w+cap-delay;unsigned k=(unsigned)rp%cap;float x=b[k];
   if(mode==3){float p1=phase,p2=fmodf(phase+.5f,1);float read1=w+cap-delay-1024*(1-p1),read2=w+cap-delay-1024*(1-p2);size_t i1=(size_t)read1%cap,i2=(size_t)read2%cap;float f1=read1-floorf(read1),f2=read2-floorf(read2);float a1=.5f-.5f*cosf((float)TAU*p1);float y=(b[i1]*(1-f1)+b[(i1+1)%cap]*f1)*a1+(b[i2]*(1-f2)+b[(i2+1)%cap]*f2)*(1-a1);x=.65f*x+.35f*y;}
   if(mode==2){float y=-.55f*x+ap[j];ap[j]=x+.55f*y;x=y;}
   damp[j]+=(.05f+.89f*r)*(x-damp[j]);v[j]=damp[j];}
  float l=sample(a,i,0),rr=sample(a,i,a.ch-1),u[4]={l,rr,l,-rr};
  float h[4]={v[0]+v[1]+v[2]+v[3],v[0]-v[1]+v[2]-v[3],v[0]+v[1]-v[2]-v[3],v[0]-v[1]-v[2]+v[3]};
  for(int j=0;j<4;j++)line[j*cap+w]=lim(.18f*u[j]+fb*.5f*h[j],-8,8);w=(w+1)%cap;
  for(int c=0;c<a.ch;c++)o.v[i*a.ch+c]=(1-mix)*sample(a,i,c)+mix*(c?(v[1]+v[3]):(v[0]+v[2]))*.7f;
 }free(line);free(a.v);return o;
}
/* Fourfold, 16-tap sinc interpolation estimate, then lookahead and a final
 * global correction. Not a certified true-peak meter. */
static float peak4(Audio a,size_t i,int c){float max=fabsf(sample(a,i,c));for(int ph=1;ph<4;ph++){double x=i+ph*.25;float y=sinc_at(a,x,c,1,0,a.n);max=fmaxf(max,fabsf(y));}return max;}
static Audio true_limit(Audio a,float p,float q,float r,float mix){
 Audio o=new_audio(a.n,a.ch);float *peak=alloc(a.n,sizeof(float)),g=1,base[4]={p,q,r,mix};size_t look=128,imax=0;
 for(size_t i=0;i<a.n;i++){for(int c=0;c<a.ch;c++)peak[i]=fmaxf(peak[i],peak4(a,i,c));}
 for(size_t i=0;i<a.n;i++){
  if(!(i%32)){p=auto_norm(0,i,base[0]);q=auto_norm(1,i,base[1]);r=auto_norm(2,i,base[2]);mix=auto_norm(3,i,base[3]);}
  size_t right=i+look<a.n?i+look:a.n-1;if(i==0||imax<i){imax=i;for(size_t j=i;j<=right;j++)if(peak[j]>peak[imax])imax=j;}else if(peak[right]>peak[imax])imax=right;
  float ceil=.05f+.94f*p,drive=1+7*q,dest=fminf(1,ceil/fmaxf(1e-7f,peak[imax]*drive));g=dest<g?dest:g+(.00003f+.005f*(1-r))*(dest-g);
  for(int c=0;c<a.ch;c++)o.v[i*a.ch+c]=sample(a,i,c)*(1-mix+mix*drive*g);
 }if(!(automation_mask&((1u<<0)|(1u<<3)))&&base[3]>=.9999f){float mx=0;for(size_t i=0;i<o.n;i++)for(int c=0;c<o.ch;c++)mx=fmaxf(mx,peak4(o,i,c));float ceiling=.05f+.94f*base[0];if(mx>ceiling)for(size_t i=0;i<o.n*o.ch;i++)o.v[i]*=ceiling/mx;}
 free(peak);free(a.v);return o;
}
/* General small per-sample effects: channel balance/matrix, complementary
 * split, independent band comp, SVF cascades, quantization, BBD and binaural. */
static Audio fx6_simple(Audio a,int id,float p,float q,float r,float mix){
 Audio o=new_audio(a.n,a.ch);float z[2][16]={{0}},base[4]={p,q,r,mix},phase=0;size_t cap=8192,w=0;float*delay=(id==BBD||id==BINAURAL)?alloc(cap*a.ch,sizeof(float)):NULL;
 for(size_t i=0;i<a.n;i++){
  if(!(i%32)){p=auto_norm(0,i,base[0]);q=auto_norm(1,i,base[1]);r=auto_norm(2,i,base[2]);mix=auto_norm(3,i,base[3]);}
  float lr[2]={sample(a,i,0),sample(a,i,a.ch-1)},mid=(lr[0]+lr[1])*.5f,sd=(lr[0]-lr[1])*.5f;phase+=(.1f+3*q)/FS;if(phase>=1)phase-=1;
  for(int c=0;c<a.ch;c++){float x=lr[c],y=x,*s=z[c];
   switch(id){
   case BALANCE:{int mode=(int)fminf(3,floorf(r*4));if(mode==0)y=(mid+(c?-sd:sd)*q*2)*(c?fminf(1,p*2):fminf(1,(1-p)*2));else if(mode==1)y=c?sd:mid;else if(mode==2)y=lr[0]+(c?-1:1)*lr[1];else y=lr[1-c];break;}
   case TILT:{float f=1-expf((float)-TAU*(80+7000*p*p)/FS);s[0]+=f*(x-s[0]);float g=powf(10,(q-.5f)*2.4f);y=s[0]/g+(x-s[0])*g;y=(1-r)*y+r*tanhf(y);break;}
   case CROSSOVER:case MULTICOMP:{float fl=id==CROSSOVER?40+1960*p*p:180,fh=id==CROSSOVER?fmaxf(fl+30,1000+17000*q*q):2500;float a1=1-expf((float)-TAU*fl/FS),a2=1-expf((float)-TAU*fh/FS);s[0]+=a1*(x-s[0]);s[1]+=a2*(x-s[1]);float b[3]={s[0],s[1]-s[0],x-s[1]};
    if(id==CROSSOVER)y=b[(int)fminf(2,floorf(r*3))];else {float threshold[3]={.01f+.6f*p*p,.01f+.6f*q*q,.01f+.6f*r*r};y=0;for(int j=0;j<3;j++){s[2+j]+=(fabsf(b[j])>s[2+j]?.04f:.001f)*(fabsf(b[j])-s[2+j]);float g=powf(fminf(1,threshold[j]/fmaxf(1e-6f,s[2+j])),.75f);y+=g*b[j];}}break;}
   case FILTER24:{float cut=30*powf(400,p),g=tanf((float)(TAU*.5)*cut/FS),k=2-1.94f*q;int mode=(int)fminf(7,floorf(r*8));float input=x;
    for(int t=0;t<(mode>=5?2:1);t++){float u=(s[t*2]+g*(input-s[t*2+1]))/(1+g*(g+k)),v=s[t*2+1]+g*u;s[t*2]=2*u-s[t*2];s[t*2+1]=2*v-s[t*2+1];float hi=input-k*u-v;if(mode==0)y=v;else if(mode==1)y=hi;else if(mode==2)y=u;else if(mode==3)y=hi+v;else if(mode==4)y=input+u*q*2;else y=mode==5?v:mode==6?hi:tanhf(v*1.5f);input=y;}break;}
   case DITHER:{int bits=2+(int)(p*14);float step=ldexpf(1,1-bits);float n=(noise()+noise())*.5f*step*r;float in=x+(q>.5f?s[0]*.8f:0)+n;y=roundf(in/step)*step;s[0]=lim(x-y,-step,step);break;}
   case BBD:{float rate=.07f+.7f*(1-p),lag=(.006f+.065f*p+.004f*sinf((float)TAU*phase))*FS;s[0]+=rate;if(s[0]>=1){s[0]-=1;s[1]=tanhf(x*1.6f);}float rp=w+cap-lag;unsigned j=(unsigned)rp%cap;float f=rp-floorf(rp);float wet=delay[j*a.ch+c]*(1-f)+delay[((j+1)%cap)*a.ch+c]*f;s[2]+=(.04f+.35f*(1-p))*(wet-s[2]);delay[w*a.ch+c]=lim(s[1]+s[2]*r*.72f,-2,2);y=s[2];break;}
   case BINAURAL:{float az=p*2-1,near=(c?az:-az),lag=fmaxf(0,-near)*.00065f*FS;float rp=w+cap-lag;unsigned j=(unsigned)rp%cap;float f=rp-floorf(rp);delay[w*a.ch+c]=x*(1-q)+mid*q;float wet=delay[j*a.ch+c]*(1-f)+delay[((j+1)%cap)*a.ch+c]*f;float coeff=.07f+.86f*(near+1)*.5f;s[0]+=coeff*(wet-s[0]);y=wet*(1-r*fmaxf(0,-near))+s[0]*r*fmaxf(0,-near);y*=1+.35f*near;break;}
   }o.v[i*a.ch+c]=x*(1-mix)+y*mix;
  }w=(w+1)%cap;
 }free(delay);free(a.v);return o;
}
