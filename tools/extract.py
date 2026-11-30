"""Optional provenance step (PyMuPDF 1.26.4). Input: two official BTTT PDFs."""
import sys,re,csv,hashlib
from pathlib import Path
from datetime import datetime
import pymupdf
R=Path(__file__).resolve().parents[1]; rows=[]
for route,fn in zip(('BI','BR'),sys.argv[1:],strict=True):
 doc=pymupdf.open(fn)
 for page in doc:
  words=page.get_text('words'); heads=sorted((w[1],w[4]) for w in words if w[4]=='Departing');assert heads
  for x,y,_,__,t,*_ in words:
   if x>90 or not re.fullmatch(r'\d\d:\d\d',t):continue
   ap=[w[4] for w in words if 50<w[0]<95 and abs(w[1]-y)<2 and w[4] in ('AM','PM')];assert len(ap)==1
   clock=datetime.strptime(t+' '+ap[0],'%I:%M %p'); minute=clock.hour*60+clock.minute
   src='SEA' if page.number==0 and (len(heads)==1 or y<heads[1][0]) else route
   grades=[w for w in words if 100<w[0]<450 and abs(w[1]-y)<2 and w[4] in ('UF','SF','OF','LF')];assert grades,(route,t)
   for w in grades:
    day=round((w[0]-112)/52);assert 0<=day<=6 and abs(w[0]-(112+day*52))<4
    rows.append((route,src,day,minute,w[4]))
 print(route,hashlib.sha256(Path(fn).read_bytes()).hexdigest())
assert len({r[:4] for r in rows})==len(rows)
with (R/'data/summer.csv').open('w',newline='') as f:
 w=csv.writer(f);w.writerow(('route','origin','service_weekday','minute','vehicle_grade'));w.writerows(sorted(rows))
print(len(rows),'directional weekday departures')
