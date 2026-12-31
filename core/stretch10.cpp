/* SPDX-License-Identifier: MIT
 * Optional native Signalsmith backend, no JUCE, no plug-in framework. */
#include "donors/signalsmith-stretch/signalsmith-stretch.h"
#include <fstream>
#include <iostream>
#include <vector>
#include <cmath>
#include <cstdint>
#include <stdexcept>
#include <string>
int main(int ac,char**av){
 try{
  if(ac!=7)throw std::runtime_error("stretch input output tempo semitones formant_preserve formant_semitones");
  double tempo=std::stod(av[3]),pitch=std::stod(av[4]),formant=std::stod(av[6]);int preserve=std::stoi(av[5]);
  if(!std::isfinite(tempo)||!std::isfinite(pitch)||!std::isfinite(formant)||tempo<.125||tempo>8||std::abs(pitch)>36||std::abs(formant)>24||(preserve!=0&&preserve!=1))throw std::runtime_error("stretch bounds");
  std::ifstream file(av[1],std::ios::binary|std::ios::ate);auto length=file.tellg();
  if(length<=0||length%8||length>44100LL*600*8)throw std::runtime_error("input length");
  int n=length/8,nout=std::max(1,(int)std::llround(n/tempo));if(nout>44100*600)throw std::runtime_error("output length");
  signalsmith::stretch::SignalsmithStretch<float> stretch(271828L);stretch.presetDefault(2,44100);stretch.setTransposeSemitones(pitch);stretch.setFormantFactor(std::pow(2,formant/12),preserve);
  int padded=std::max(n,stretch.outputSeekLength(tempo)+16),outp=std::max(nout,(int)std::llround(padded/tempo));
  // Planar input/output, explicit length cap and zero padding for short local samples.
  if((int64_t)(padded+outp)*8>512LL*1024*1024)throw std::runtime_error("stretch memory cap");
  std::vector<std::vector<float>> in(2,std::vector<float>(padded)),out(2,std::vector<float>(outp));
  file.seekg(0);for(int i=0;i<n;i++)for(int c=0;c<2;c++){unsigned char b[4];file.read((char*)b,4);if(!file)throw std::runtime_error("input read");uint32_t u=(uint32_t)b[0]|(uint32_t)b[1]<<8|(uint32_t)b[2]<<16|(uint32_t)b[3]<<24;in[c][i]=std::clamp((int32_t)u/32768.f,-64.f,64.f);}
  if(!stretch.exact(in,padded,out,outp))throw std::runtime_error("stretch rejected short input");
  std::ofstream dest(av[2],std::ios::binary);for(int i=0;i<nout;i++)for(int c=0;c<2;c++){float v=out[c][i];if(!std::isfinite(v))throw std::runtime_error("nonfinite output");uint32_t u=(uint32_t)(int32_t)std::lround(std::clamp(v,-64.f,64.f)*32768);unsigned char b[4]={(unsigned char)u,(unsigned char)(u>>8),(unsigned char)(u>>16),(unsigned char)(u>>24)};dest.write((char*)b,4);}
  if(!dest)throw std::runtime_error("output write");
  std::cout<<"{\"frames\":"<<nout<<",\"backend\":\"Signalsmith Stretch\",\"channels\":2,\"sample_rate\":44100,\"length_policy\":\"exact padded offline\"}\n";
 }catch(const std::exception&e){std::cerr<<e.what()<<"\n";return 1;}
}
