#include <cmath>
#include <cstdint>
#include <cstring>
#include <iostream>
#include <fstream>
#include <bitset>
#include <string_view>
#include <vector>
#include <deque>
#include <unordered_map>
#include <string>
using namespace std;
using S=string_view;
using U=uint64_t;
struct R {
 const unsigned char *b,*end;
 S v;U n=0;
 R(S s):b((const unsigned char*)s.data()),end(b+s.size()){}
 U num(){
  U x=0;
  for(int j=0;j<64;j+=7){if(b==end)throw 1;unsigned char u=*b++;x|=U(u&127)<<j;if(u<128)return x;}
  throw 2;
 }
 int next(){
  if(b>=end)return 0;
  unsigned t=unsigned(num());U size=0;
  switch(t&7){
   case 0:n=num();return t;
   case 1:size=8;break;case 2:size=num();break;
   case 5:size=4;break;default:throw 3;
  }
  if(size>U(end-b))throw 4;
  v=S((char*)b,size);b+=size;return t;
 }
 float fp(){float x;memcpy(&x,v.data(),4);return x;}
};
S field(S s,int tag){R r(s);while(int t=r.next())if(t==tag)return r.v;return {};}
U number(S s,int tag){R r(s);while(int t=r.next())if(t==tag)return r.n;return 0;}
struct City{
 int id=0,vs=0,us=0,as=0,ps=0,matched=0,matchdays=0;
 double y,x;
 bitset<128> vp,tu,a,fv,ft,pair;
 unordered_map<U,std::pair<unsigned,unsigned>> ids;
};
struct Stop {City*c;bool tu=false,sa=false,eta=false;};
struct Schedule {vector<City*> pts;unordered_map<S,Stop> ss;};
unordered_map<int,City> towns;
unordered_map<string,Schedule> sched;
deque<string> pool;
int hr,conf;
bool fresh;
U nowts;
#define API extern "C" __declspec(dllexport)
API int init(){
 ifstream loc("acentre.txt"),st("astops.txt",ios::binary);
 int i;string k,stop,str;double lat,lon;
 while(loc>>k>>i>>lat>>lon){
  City&c=towns[i];c.id=i;c.y=lat;c.x=lon;sched[k].pts.push_back(&c);
 }
 while(getline(st,k,'\t')&&getline(st,stop,'\t')&&getline(st,str)){
  i=stoi(str);auto &ss=sched[k].ss;
  auto it=ss.find(stop);
  if(it==ss.end()){pool.push_back(stop);ss.emplace(S(pool.back()),Stop{&towns.at(i)});}
  else if(it->second.c->id!=i)conf++;
 }
 return conf;
}
void vehicle(S mes,Schedule &s){
 R pos(field(mes,18));double y=999,x=999;
 while(int t=pos.next()){if(t==13)y=pos.fp();if(t==21)x=pos.fp();}
 if(y>90||x>180)return;
 double best=9,scale=111.195*cos(y*0.01745329251994);City*c=nullptr;
 for(auto z:s.pts){
  double a=(y-z->y)*111.195;
  if(a*a>=best)continue;
  double b=(x-z->x)*scale;
  if(a*a+b*b<best){best=a*a+b*b;c=z;}
 }
 if(!c)return;
 c->vp.set(hr);
 if(!fresh)return;
 U stamp=number(mes,40);
 if(stamp&&(stamp+900<nowts||stamp>nowts+900))return;
 c->fv.set(hr);
 S tid=field(field(mes,10),10);
 if(!tid.empty())c->ids[hash<S>{}(tid)].first|=1u<<((hr+17)%24);
}
void trip(S mes,Schedule &s){
 R tr(mes);U id=0;bool got=false;
 while(int m=tr.next()){
  if(m!=18)continue;
  R row(tr.v);S stop,arr;bool valid=false;
  while(int t=row.next()){
   if(t==34)stop=row.v;
   if(t==18){arr=row.v;valid=true;}
   if(t==26||(t==40&&row.n==1))valid=true;
  }
  if(stop.empty()||!valid)continue;
  auto it=s.ss.find(stop);if(it==s.ss.end())continue;
  auto &st=it->second;City*c=st.c;
  c->tu.set(hr);st.tu=true;
  if(!fresh||arr.empty())continue;
  U eta=number(arr,16);
  if(eta<=nowts||eta>nowts+7200)continue;
  c->ft.set(hr);st.eta=true;
  if(!got){S tid=field(field(mes,10),10);if(!tid.empty())id=hash<S>{}(tid);got=true;}
  if(id)c->ids[id].second|=1u<<((hr+17)%24);
 }
}
void alert(S mes,Schedule &s){
 R al(mes);
 while(int m=al.next())if(m==42){
  S stop=field(al.v,42);
  auto it=s.ss.find(stop);if(it==s.ss.end())continue;
  it->second.c->a.set(hr);it->second.sa=true;
 }
}
API int ingest(const char* k,int64_t ts,int64_t stamp,const char*ptr,size_t len){
 hr=int((ts-1797958800)/3600);nowts=ts;fresh=(stamp>=ts-900&&stamp<=ts+900);
 int cnt=0;Schedule &s=sched[k];
 try{
  R msg(S(ptr,len));
  while(int m=msg.next())if(m==18){
   cnt++;R e(msg.v);while(int t=e.next()){
    if(t==18+8)trip(e.v,s);
    if(t==34)vehicle(e.v,s);
    if(t==42)alert(e.v,s);
   }
  }
 }catch(...){return -1;}
 return cnt;
}
API void flushday(int offset){
 for(auto &it:towns){
  auto&c=it.second;bool touched=false;
  for(auto &j:c.ids){
   unsigned mask=j.second.first&j.second.second;
   if(mask){c.matched++;touched=true;
    for(int i=0;i<24;i++)if(mask&(1u<<i))c.pair.set(i+offset);
   }
  }
  c.matchdays+=touched;c.ids.clear();
 }
 ofstream o("acounts.tsv");
 for(auto&f:sched)for(auto &kv:f.second.ss){
  auto &s=kv.second;auto c=s.c;c->vs++;c->us+=s.tu;c->as+=s.sa;c->ps+=s.eta;
 }
 for(auto &kv:towns){
  auto &c=kv.second;
  o<<c.id<<'\t'<<c.vs<<'\t'<<c.us<<'\t'<<c.as<<'\t'<<c.ps<<'\t'<<c.matched<<'\t'<<c.matchdays<<'\t'<<c.vp<<'\t'<<c.tu<<'\t'<<c.a<<'\t'<<c.fv<<'\t'<<c.ft<<'\t'<<c.pair<<'\n';
  c.vs=c.us=c.as=c.ps=0;
 }
}
