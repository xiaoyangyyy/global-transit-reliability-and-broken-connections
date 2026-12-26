"""Single-process, volume-bound transit archive. Python 3.11, Windows."""
import os,sys,time,json,datetime as dt,zipfile,hashlib,sqlite3,io,gzip,threading,shutil,stat,socket,ipaddress,urllib.parse as url
from pathlib import Path
import concurrent.futures as cf
from email.utils import parsedate_to_datetime
APP=Path(__file__).resolve().parent
sys.path[:0]=[str(APP/'lib'),str(APP/'packages')]
import requests,zstandard as zs
from google.transit import gtfs_realtime_pb2 as pb
UTC=dt.timezone.utc
STOP=threading.Event()
THREAD=threading.local()
def now():return int(time.time())
def utc(t=None):return dt.datetime.fromtimestamp(now() if t is None else t,UTC).isoformat(timespec='seconds')
def digest(data):return hashlib.sha256(data).hexdigest()
def check_folder(p):
 s=os.lstat(p)
 if not stat.S_ISDIR(s.st_mode) or getattr(s,'st_file_attributes',0)&1024:raise PermissionError('unexpected path')
def plain(p):
 if os.path.lexists(p):
  s=os.lstat(p)
  if not stat.S_ISREG(s.st_mode) or s.st_nlink>1 or getattr(s,'st_file_attributes',0)&1024:raise PermissionError('unexpected file')
class Disk:
 def __init__(self,cfg):
  self.vol=cfg['volume'];self.serial=cfg['serial'];self.root=Path(self.vol)/cfg['folder']
  self.mark=cfg['mark']; self.minfree=cfg['reserve']
  self.verify()
 def verify(self,extra=0):
  if STOP.is_set():raise InterruptedError
  if os.stat(self.vol).st_dev!=self.serial:raise OSError('volume identity')
  check_folder(self.root)
  p=self.root/'ARCHIVE_ID.txt';plain(p)
  if p.read_text(encoding='ascii')!=self.mark:raise OSError('marker mismatch')
  if (self.root/'PAUSE.txt').exists():raise InterruptedError
  free=shutil.disk_usage(self.vol).free
  if free<self.minfree+extra:raise OSError('reserve')
  return free
 def folder(self,sub):
  p=self.root/sub;p.mkdir(exist_ok=True);check_folder(p);return p
def replace(p,b):
 plain(p);tmp=p.with_name(p.name+'.next');plain(tmp)
 with tmp.open('wb')as f:
  f.write(b);f.flush();os.fsync(f.fileno())
 os.replace(tmp,p)
def dump(p,o):replace(p,json.dumps(o,ensure_ascii=False,indent=1).encode('utf8'))
def lock(d):
 p=d.root/'writer.lock';plain(p);f=p.open('a+b')
 try:
  if os.name=='nt':
   import msvcrt
   f.seek(0);msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
  else:
   import fcntl
   fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
 except OSError:
  f.close()
  raise OSError('Cannot lock archive. Check for another running collector.') from None
 return f
def untrusted(url0):
 p=url.urlsplit(url0)
 if p.scheme!='https' or p.port not in (None,443) or p.username or p.password or not p.hostname:return True
 return not all(ipaddress.ip_address(a[4][0]).is_global for a in socket.getaddrinfo(p.hostname,443,type=socket.SOCK_STREAM))
class HTTPFail(Exception):
 def __init__(self,status,retry=0):self.status=status;self.retry=retry
def response(u,h,timeout):
 if not hasattr(THREAD,'client'):
  THREAD.client=requests.Session();THREAD.client.trust_env=False
  THREAD.client.headers.update({'User-Agent':'TransitReliabilityArchive/1.0 (+open-data collection)','Accept-Encoding':'gzip, deflate'})
 for _ in range(5):
  if untrusted(u):raise HTTPFail('url_not_public')
  res=THREAD.client.get(u,timeout=(8,timeout),stream=True,allow_redirects=False,headers=h)
  if res.status_code in [301,302,303,307,308]:
   dest=url.urljoin(u,res.headers.get('Location',''));res.close()
   if url.urlsplit(dest).hostname!=url.urlsplit(u).hostname:h={k:v for k,v in h.items() if not k.startswith('X-BusOne')}
   u=dest;continue
  if res.status_code in (200,206,304):return res
  v=res.headers.get('Retry-After','');res.close()
  try:delay=int(v) if v.isnumeric() else int(parsedate_to_datetime(v).timestamp()-time.time())
  except Exception:delay=0
  raise HTTPFail('http_'+str(res.status_code),max(delay,0))
 raise HTTPFail('redirect_loop')
def conditional(prev):
 if prev.get('etag'):return {'If-None-Match':prev['etag']}
 if prev.get('modified'):return {'If-Modified-Since':prev['modified']}
 return {}
def stamps(r):
 return {'etag':r.headers.get('ETag',''),'modified':r.headers.get('Last-Modified','')}
def parse(b):
 limit=96*1024**2
 if b[:2]==b'\x1f\x8b':
  with gzip.GzipFile(fileobj=io.BytesIO(b))as z:b=z.read(limit+1)
 if not b or len(b)>limit or b[:1]!=b'\x0a':raise HTTPFail('not_gtfsrt')
 a=pb.FeedMessage.FromString(b)
 if not a.IsInitialized() or not a.header.gtfs_realtime_version:raise HTTPFail('invalid_gtfsrt')
 ts=a.header.timestamp
 sizes=[0,0,0,0,0,0,0]
 for e in a.entity:
  if e.HasField('trip_update'):
   q=e.trip_update;sizes[0]+=1;sizes[3]+=len(q.stop_time_update)
   sizes[4]+=int(q.trip.schedule_relationship==3)
  if e.HasField('vehicle'):
   sizes[1]+=1;sizes[5]+=int(e.vehicle.HasField('position'))
  if e.HasField('alert'):sizes[2]+=1
  if e.is_deleted:sizes[6]+=1
 return b,dict(feed_ts=ts,entities=len(a.entity),tu=sizes[0],vp=sizes[1],sa=sizes[2],stop_updates=sizes[3],canceled=sizes[4],positions=sizes[5],deleted=sizes[6],incrementality=int(a.header.incrementality))
def realtime(item,prev,config):
 hdr=conditional(prev)
 if url.urlsplit(item['url']).hostname=='proxy.busone.app' and config.get('contact'):
  hdr.update({'X-BusOne-Client':'TransitReliabilityArchive '+config['contact'],'X-BusOne-Use':config['mode']})
 with response(item['url'],hdr,22) as r:
  if r.status_code==304:
   if not prev.get('sha256'):raise HTTPFail('invalid_304')
   return dict(result='unchanged')
  if r.status_code!=200:raise HTTPFail('partial_http')
  if 'text/html' in r.headers.get('Content-Type',''):raise HTTPFail('html')
  buf=bytearray()
  for part in r.iter_content(131072):
   if STOP.is_set():raise InterruptedError()
   buf.extend(part)
   if len(buf)>64*1024**2:raise HTTPFail('size_limit')
  received=now()
  b,details=parse(bytes(buf))
  sha=digest(b)
  fresh=prev.get('sha256')!=sha
  if not hasattr(THREAD,'z'):THREAD.z=zs.ZstdCompressor(level=5,write_checksum=True)
  data=THREAD.z.compress(b) if fresh else None
  return dict(result='saved' if fresh else 'unchanged',received=received,data=data,sha256=sha,raw_bytes=len(b),**stamps(r),**details)
def timetable(d,item,prev):
 k=item['id'];path=d.folder('schedules');part=d.folder('partial')
 tmp=part/(k+'.part');tag=part/(k+'.validator')
 plain(tmp);plain(tag)
 hdr=conditional(prev);hdr['Accept-Encoding']='identity'
 offset=tmp.stat().st_size if tmp.exists() else 0
 etag=tag.read_text(encoding='utf8') if tag.exists() else ''
 if offset and etag and not etag.startswith('W/'):
  hdr={'Range':f'bytes={offset}-','If-Range':etag,'Accept-Encoding':'identity'}
 else:offset=0
 d.verify(1500000000)
 try:res=response(item['url'],hdr,55)
 except HTTPFail as e:
  if e.status=='http_416':replace(tag,b'')
  raise
 with res as r:
  if r.status_code==304 and prev.get('file') and (path/prev['file']).is_file():return dict(result='unchanged')
  if r.status_code==206:
   if not offset or not r.headers.get('Content-Range','').startswith(f'bytes {offset}-') or r.headers.get('ETag')!=etag:
    replace(tag,b'');raise HTTPFail('range_mismatch')
  elif r.status_code==200:offset=0
  else:raise HTTPFail('no_valid_schedule')
  if not offset:
   with tmp.open('wb'):pass
   replace(tag,r.headers.get('ETag','').encode('utf8'))
  with tmp.open('ab')as f:
   next_check=0
   for part in r.iter_content(262144):
    if STOP.is_set():raise InterruptedError()
    if f.tell()>=next_check:
     d.verify(1500000000);next_check=f.tell()+8388608
    if f.tell()+len(part)>1300000000:raise HTTPFail('size_limit')
    f.write(part)
   f.flush();os.fsync(f.fileno())
  try:
   with zipfile.ZipFile(tmp)as z:
    names={q.lower().split('/')[-1]for q in z.namelist()}
    if not {'stops.txt','routes.txt','trips.txt','stop_times.txt'}<=names:raise HTTPFail('missing_gtfs_tables')
  except Exception:replace(tag,b'');raise
  with tmp.open('rb')as f:sha=hashlib.file_digest(f,'sha256').hexdigest()
  target=path/(k+'_'+sha+'.zip');plain(target)
  n=tmp.stat().st_size
  if not target.exists():tmp.rename(target)
  elif target.stat().st_size==n:
   with target.open('rb')as f:
    if hashlib.file_digest(f,'sha256').hexdigest()!=sha:raise HTTPFail('archive_conflict')
   tmp.unlink()
  else:raise HTTPFail('archive_conflict')
  return dict(result='saved' if sha!=prev.get('sha256') else 'unchanged',sha256=sha,raw_bytes=n,file=target.name,**stamps(r))
def get(d,item,prev,cfg):
 try:
  value=timetable(d,item,prev) if item['kind']=='GTFS' else realtime(item,prev,cfg)
  value.setdefault('received',now())
  return value
 except HTTPFail as ex:return dict(result=ex.status,retry=ex.retry,received=now())
 except Exception as ex:return dict(result=type(ex).__name__,received=now())
class Archive:
 def __init__(self,d):
  self.d=d;self.con=None;self.date=''
 def put(self,k,result,state):
  t=result['received'];day=utc(t)[:10];buf=result.pop('data',None)
  if self.date!=day:
   if self.con:self.con.close()
   p=self.d.folder('realtime')/(day+'.sqlite3');plain(p)
   for suffix in ['-journal','-wal','-shm']:plain(Path(str(p)+suffix))
   self.con=sqlite3.connect(str(p),timeout=15)
   self.con.executescript('''
   PRAGMA trusted_schema=OFF; PRAGMA temp_store=MEMORY; PRAGMA journal_mode=DELETE; PRAGMA synchronous=FULL;
   CREATE TABLE IF NOT EXISTS blobs(sha256 TEXT PRIMARY KEY, protobuf_zstd BLOB NOT NULL) WITHOUT ROWID;
   CREATE TABLE IF NOT EXISTS observations(id INTEGER PRIMARY KEY,feed TEXT,received_utc INTEGER,result TEXT,sha256 TEXT,feed_utc INTEGER,entities INTEGER,tu INTEGER,vp INTEGER,sa INTEGER,stop_updates INTEGER,canceled INTEGER,positions INTEGER,deleted INTEGER,incrementality INTEGER,raw_bytes INTEGER,stored_bytes INTEGER);
   CREATE INDEX IF NOT EXISTS series ON observations(feed,received_utc);
   ''');self.date=day
  c=self.con
  ins=0
  if buf is not None:
   ins=c.execute('INSERT OR IGNORE INTO blobs VALUES(?,?)',(result['sha256'],buf)).rowcount
  ok=result['result'] in ['saved','unchanged']
  meta={**state,**result}if ok else {}
  c.execute('INSERT INTO observations VALUES(NULL,'+','.join('?'*16)+')',[k,t,result['result']]+[meta.get(z)for z in ('sha256','feed_ts','entities','tu','vp','sa','stop_updates','canceled','positions','deleted','incrementality','raw_bytes')]+[len(buf)*ins if buf else 0])
  return len(buf)*ins if buf else 0
 def flush(self):
  if self.con:self.con.commit()
 def close(self):
  if self.con:self.con.close()
def update(state,v,item,stored):
 t=v['received'];ok=v['result'] in ('saved','unchanged');code=v['result']
 p=state.copy()
 p.update(v);p['attempts']=p.get('attempts',0)+1;p['failures']=0 if ok else p.get('failures',0)+1
 delay=item['seconds']
 if ok:
  p['last_ok']=t
  if code=='saved':
   p['distinct_updates']=p.get('distinct_updates',0)+1;p['last_change']=t
   p['stored_bytes']=p.get('stored_bytes',0)+stored
  if item['kind']!='GTFS':
   if p.get('entities',0)==0:delay=max(delay,300)
   if p.get('feed_ts',0)>0 and t-p['feed_ts']>3600:delay=max(delay,900)
   if p.get('raw_bytes',0)>5000000:delay=max(delay,900)
   if t-p.get('last_change',t)>1800:delay=max(delay,600)
 else:
  delay=max(item['seconds'],min(21600,120*2**min(8,p['failures'])),v.get('retry',0))
  if code in ('http_401','http_403','http_404','http_410','http_451'):delay=max(delay,86400)
  if code=='http_429':delay=max(delay,1800)
  if code in ('not_gtfsrt','invalid_gtfsrt','html','DecodeError','missing_gtfs_tables'):delay=max(delay,3600)
 p['next']=t+delay
 return p
def status(d,items,states,started,free,writing):
 rt=[x for x in items if x['kind']!='GTFS']
 st=[x for x in items if x['kind']=='GTFS']
 def done(x):return states.get(x['id'],{}).get('last_ok',0)>0
 def nonempty(x):return done(x) and states[x['id']].get('entities',0)>0
 def cnt(q,fn):return sum(int(fn(i))for i in q)
 summary={'utc':utc(),'pid':os.getpid(),'started_utc':started,'state':writing,'free_GB':round(free/1e9,2),'reserve_GB':d.minfree/1e9,
 'realtime_feeds':len(rt),'realtime_valid_ever':cnt(rt,done),'realtime_latest_nonempty':cnt(rt,nonempty),
 'realtime_has_changes':cnt(rt,lambda x:states.get(x['id'],{}).get('distinct_updates',0)>=2),
 'realtime_payload_bytes':sum(states.get(x['id'],{}).get('stored_bytes',0) for x in rt),
 'schedule_feeds':len(st),'schedule_saved':cnt(st,done),'schedule_latest_bytes':sum(states.get(x['id'],{}).get('raw_bytes',0)for x in st),
 'rt_recent_15min':cnt(rt,lambda x:now()-states.get(x['id'],{}).get('last_ok',0)<=900),
 'rt_fresh_nonempty_15min':cnt(rt,lambda x:nonempty(x)and abs(now()-states[x['id']].get('feed_ts',0))<=900 and now()-states[x['id']]['last_ok']<=900)}
 dump(d.root/'status.json',summary)
def run(d,cfg):
 started=utc();guard=lock(d)
 z=d.root/'state.json';plain(z)
 states=json.loads(z.read_text(encoding='utf8')) if z.exists() else {}
 archive=Archive(d)
 items=cfg['realtime']+cfg['static']
 assert len(set(i['id']for i in items))==len(items)
 hosts={i['id']:url.urlsplit(i['url']).hostname for i in items}
 delayed={};busy=set();inflight={};active=set();last_save=0;last_flush=0
 pool=cf.ThreadPoolExecutor(6);staticpool=cf.ThreadPoolExecutor(1)
 free=d.verify(1600000000)
 try:
  while True:
   tick=time.time()
   free=d.verify()
   if free<=d.minfree+1600000000:
    archive.flush();dump(z,states);status(d,items,states,started,free,'reserve_reached');return
   for fut in list(inflight):
    if not fut.done():continue
    item=inflight.pop(fut);k=item['id'];host=hosts[k];active.remove(k);busy.remove(host)
    val=fut.result();prev=states.get(k,{})
    if val['result']=='http_429':delayed[host]=tick+max(1800,val.get('retry',0))
    if val['result'] in ('http_401','http_403'):delayed[host]=tick+60
    if item['kind']=='GTFS':
     stored=val.get('raw_bytes',0)
     if val['result']=='saved':
      hist=d.root/'schedule_history.jsonl';plain(hist)
      with hist.open('a',encoding='utf8')as f:f.write(json.dumps(dict(id=k,**val))+'\n')
    else:stored=archive.put(k,val,prev)
    states[k]=update(prev,val,item,stored)
   if tick-last_flush>=3:archive.flush();last_flush=tick
   if tick-last_save>=20:
    archive.flush();dump(z,states);status(d,items,states,started,free,'running');last_save=tick
   waiting=sorted((i for i in items if i['id']not in active and states.get(i['id'],{}).get('next',0)<=tick),key=lambda i:states.get(i['id'],{}).get('next',0))
   for item in waiting:
    k=item['id'];host=hosts[k];isgt=item['kind']=='GTFS'
    if host in busy or delayed.get(host,0)>tick:continue
    if not isgt and sum(x['kind']!='GTFS' for x in inflight.values())>=6:continue
    busy.add(host);active.add(k)
    delayed[host]=tick+(1.7 if isgt else 0.85)
    inflight[(staticpool if isgt else pool).submit(get,d,item,states.get(k,{}),cfg)]=item
   time.sleep(0.4)
 finally:
  STOP.set()
  archive.close();pool.shutdown(wait=True,cancel_futures=True);staticpool.shutdown(wait=True,cancel_futures=True)
  guard.close()
def launch():
 settings=APP/'active.json'
 if not settings.exists()or (APP/'PAUSED').exists():return
 cfg=json.loads(settings.read_text(encoding='utf8'))
 disk=Disk(cfg)
 data=(APP/'feeds.json').read_bytes()
 if digest(data)!=cfg['config_sha']:raise RuntimeError('config changed')
 run(disk,json.loads(data))
if __name__=='__main__':
 try:launch()
 except (InterruptedError,FileNotFoundError):pass

