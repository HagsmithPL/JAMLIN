/* Adapted from Airwindows PurestDriveProc.cpp and ClipOnly2Proc.cpp.
 * Copyright (c) 2016 airwindows; repository MIT license, Copyright (c)
 * 2018 Chris Johnson. See LICENSE. No VST wrapper, denormal injection
 * or float dither. ClipOnly2 44.1k one-sample state, aligned by caller.
 */
static double aw_purest_drive(double x,double intensity,double *previous){
 double shaped=sin(x);
 double apply=fabs(*previous+shaped)*.5*intensity;
 *previous=shaped;
 return x*(1-apply)+shaped*apply;
}
typedef struct{double last;int pos,neg;} AWClip;
static double aw_clip_only_44100(double x,AWClip *s){
 x=fmax(-4,fmin(4,x));
 if(s->pos)s->last=x<s->last?.7058208+x*.2609148:.2491717+s->last*.7390851;
 s->pos=0;
 if(x>.9549925859){s->pos=1;x=.7058208+s->last*.2609148;}
 if(s->neg)s->last=x>s->last?-.7058208+x*.2609148:-.2491717+s->last*.7390851;
 s->neg=0;
 if(x<-.9549925859){s->neg=1;x=-.7058208+s->last*.2609148;}
 double y=s->last;s->last=x;return y;
}
