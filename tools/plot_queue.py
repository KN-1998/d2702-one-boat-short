from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from model import Case,simulate,R
import csv
cases=[('surge_only',Case(shock='surge')),('combined',Case()),('two_passenger_boats',Case(foot=2))];r=[]
for name,c in cases:
 o,_,q=simulate(c,True);q=[a for a in q if a[0]>=0];r.append((name,q))
colors=['#116d6e','#ae422d','#575399'];s=['<svg xmlns="http://www.w3.org/2000/svg" width="920" height="390" viewBox="0 0 920 390"><title>Seattle to Bremerton model queue, same quarterly surge cohort</title><rect width="100%" height="100%" fill="white"/><g font-family="Arial" fill="#192832"><text x="65" y="34" font-size="21">When the berth reopens, the queue does not disappear</text><text x="65" y="57" font-size="13">Seattle → Bremerton · quarterly demand scenario · after-event queue, not observed people</text>'];X=lambda t:65+800*t/5760;top=max(a[3] for _,q in r for a in q);top=500*((top+499)//500);Y=lambda y:305-208*y/top
for i in range(5):
 y=top*i/4;s.append(f'<path d="M65 {Y(y):.2f}h800" stroke="#e4e7e9"/><text x="54" y="{Y(y)+4:.2f}" text-anchor="end" font-size="11">{int(y)}</text>')
for t in (0,24,48,72,96):s.append(f'<text x="{X(t*60):.1f}" y="325" text-anchor="middle" font-size="12">{t} h</text>')
for i,(label,q) in enumerate(r):
 d=f'M{X(q[0][0]):.1f} {Y(q[0][3]):.1f}'+''.join(f'H{X(a[0]):.1f}V{Y(a[3]):.1f}' for a in q[1:]);s.append(f'<path d="{d}" fill="none" stroke="{colors[i]}" stroke-width="1.5"/><path d="M{70+i*260} 360h25" stroke="{colors[i]}" stroke-width="3"/><text x="{103+i*260}" y="364" font-size="13">{label.replace("_"," ")}</text>')
x=X(4080);s.append(f'<path d="M{x:.1f} 92v213" stroke="#3d4040" stroke-dasharray="4 4"/><text x="{x:.1f}" y="86" text-anchor="middle" font-size="11">berth reopens, hour 68</text></g></svg>');(R/'docs/queue.svg').write_text(''.join(s),encoding='utf8')
