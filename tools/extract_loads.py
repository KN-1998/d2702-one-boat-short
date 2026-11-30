"""Optional: read a WSF public Tableau .hyper extract locally. Never export operator comments or update-account fields."""
from pathlib import Path
import argparse,csv,datetime as dt
from tableauhyperapi import HyperProcess,Connection,Telemetry
COLS=['Operating Date','Route Abbreviated','Departure Terminal','Scheduled Departure Time','Actual Vessel','sailing_Status','Mismatched data','Vehicle Capacity','Veh Traf per Sailing','Veh Pax per Sailing','Walk-ons','Total Ridership per Sailing']
if __name__=='__main__':
 ap=argparse.ArgumentParser();ap.add_argument('hyper',type=Path);a=ap.parse_args();root=Path(__file__).resolve().parents[1]
 with HyperProcess(Telemetry.DO_NOT_SEND_USAGE_DATA_TO_TABLEAU,parameters={'log_config':''}) as h,Connection(h.endpoint,str(a.hyper.resolve())) as c:
  q='SELECT '+','.join('"'+x+'"' for x in COLS)+''' FROM "Extract"."Extract" WHERE "Route Abbreviated" IN ('SEA-BI','SEA-BR') AND "Operating Date" BETWEEN DATE '2026-08-11' AND DATE '2026-08-22' '''
  out=[]
  for d,r,s,t,v,status,match,cap,car,pax,foot,total in c.execute_list_query(q):
   dd=d.to_date();m=t.hour*60+t.minute;civil=dd+dt.timedelta(days=int(m<180));week=next((dt.date(2026,8,i) for i in (12,19) if 0<=(civil-dt.date(2026,8,i)).days<4),None)
   if week:out.append((str(week),1440*(civil-week).days+m,r[4:],{'Colman Dock':'SEA','Bainbridge':'BI','Bremerton':'BR'}[s],v,status,match,cap,car,pax,foot,total))
 with (root/'data/observed_loads.csv').open('w',newline='',encoding='utf8') as f:
  w=csv.writer(f);w.writerow(('week','planned_min','route','origin','hull','status','match','rated_car_spaces','vehicles','extra_persons','walk','total'));w.writerows(sorted(out,key=lambda x:tuple(str(y) for y in x)))
