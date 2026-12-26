from pathlib import Path
import collections,json,datetime
import csv,io,zipfile
ROOT=Path(__file__).resolve().parents[1]
W=ROOT/'data'/'summary'

with zipfile.ZipFile(ROOT/'survey'/'Transit_metadata_CSV.zip') as archive:
 t={k:list(csv.reader(io.StringIO(archive.read(k+'.csv').decode('utf-8-sig')))) for k in ('千城普查','增补候选')}
days=json.loads((W/'asums.json').read_text())
part=W/'endpart'
def combined():
 base=[line.split()for line in (W/'acounts.tsv').read_text().splitlines()]
 if not (part/'asums.json').exists():return base
 days.extend(json.loads((part/'asums.json').read_text()))
 last={line.split()[0]:line.split()for line in (part/'acounts.tsv').read_text().splitlines()}
 def merge(a,b):
  assert len(a)==13 and a[:2]==b[:2]
  return a[:2]+[str(max(int(x),int(y)))for x,y in zip(a[2:5],b[2:5])]+[str(int(x)+int(y))for x,y in zip(a[5:7],b[5:7])]+[format(int(x,2)|int(y,2),'0128b')for x,y in zip(a[7:],b[7:])]
 return [merge(r,last[r[0]])for r in base]
orig=set(str(x[22])for x in t['千城普查'][1:])
meta={str(x[22]):x for cat in ['千城普查','增补候选'] for x in t[cat][1:]}
assert len(orig)==1000 and len(meta)==1644
def fmt(v):return datetime.datetime.fromtimestamp(v,datetime.timezone.utc).strftime('%Y-%m-%d %H:%M:%S')
def calc():
 rows=[]
 for line in combined():
  gid,s,u,a,p,m,d,vh,uh,ah,fv,ft,ph=line
  s,u,a,p,m,d=map(int,(s,u,a,p,m,d))
  v,uhrs,ah,fv,ft,ph=[int(x,2)for x in (vh,uh,ah,fv,ft,ph)]
  assert s>=u>=p and a<=s and (ph&(fv&ft))==ph and (ft&uhrs)==ft and (fv&v)==fv and bool(m)==bool(ph)
  h=ph.bit_count()
  band=0 if h>=30 and d>=3 and p>=50 and m>=100 else 1 if v and uhrs else 2 if uhrs else 3 if v else 4 if a else 5 if s else 6
  info=meta[gid]; x=dict(k=info[11],name=info[2],cc=info[3],country=info[1])

  rows.append(dict(gid=gid,n=x['name'],cc=x['cc'],c=x['country'],o=int(gid in orig),k=x['k'],pub=info[12],b=band,s=s,u=u,a=a,p=p,m=m,d=d,h=h,v=v.bit_count(),t=uhrs.bit_count(),both=(uhrs&v).bit_count(),fv=fv.bit_count(),ft=ft.bit_count(),time=''.join('3' if ph>>i&1 else '2' if (v&uhrs)>>i&1 else '1' if (v|uhrs)>>i&1 else '0'for i in range(84))))
 assert len(rows)==1644
 return sorted(rows,key=lambda r:(r['b'],-r['h'],-r['m'],-r['p'],-r['s'],r['n']))
rows=calc()
def summary(rr):
 r=collections.Counter(x['b']for x in rr)
 return [len(rr),sum(x['b']<6 for x in rr),sum(x['s']>0 for x in rr),sum(x['b']<=3 for x in rr),len(set(x['cc']for x in rr if x['b']<=3)),sum(x['m']>0 for x in rr),[r[i]for i in range(7)]]
if __name__=='__main__':
 print('UTC',fmt(days[0][4]),fmt(days[-1][5]),sum(x[2]for x in days))
 for group in (rows,[x for x in rows if x['o']],[x for x in rows if not x['o']]):print(summary(group))
 for x in rows[:24]:print(*(x[k]for k in 'n cc o h d m p s a v t'.split()))
