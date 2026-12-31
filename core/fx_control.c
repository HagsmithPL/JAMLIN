/* SPDX-License-Identifier: MIT
 * Linear frame-addressed effect automation, independent ordered lanes. */
typedef struct {size_t frame;int value;} FxPoint;
typedef struct {FxPoint *v;size_t n;} FxLane;
static FxLane lanes[16];static unsigned automation_mask;
static void read_automation(const char*path,size_t length){
 FILE*f=fopen(path,"r");if(!f)fail("cannot open automation");unsigned long long frame;int k,v,rc;size_t count=0;
 while((rc=fscanf(f,"%llu %d %d",&frame,&k,&v))==3){
  if(++count>30000||frame>=length||k<0||k>=16||v<0||v>32767)fail("automation range");
  FxLane*l=&lanes[k];if(l->n&&frame<=l->v[l->n-1].frame)fail("automation lane must have ascending unique frames");
  FxPoint*next=realloc(l->v,(l->n+1)*sizeof(*next));if(!next)fail("allocation failed");l->v=next;l->v[l->n++]=(FxPoint){(size_t)frame,v};automation_mask|=1u<<k;
 }if(rc!=EOF||ferror(f)||fclose(f))fail("malformed automation");
}
static float auto_raw(int k,size_t f,float base){
 FxLane*l=&lanes[k];if(!l->n)return base;
 if(f<l->v[0].frame)return base+(l->v[0].value-base)*(float)f/l->v[0].frame;
 size_t lo=0,hi=l->n;while(lo+1<hi){size_t m=(lo+hi)/2;if(l->v[m].frame<=f)lo=m;else hi=m;}
 FxPoint a=l->v[lo];if(hi==l->n)return a.value;FxPoint b=l->v[hi];return a.value+(b.value-a.value)*(float)(f-a.frame)/(b.frame-a.frame);
}
static float auto_norm(int k,size_t f,float base){return auto_raw(k,f,base*32767.f)/32767.f;}
static void check_auto(unsigned mask){if(automation_mask&~mask)fail("automation lane unsupported by effect");}
