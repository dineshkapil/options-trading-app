"""Paper-only strategy engine. No broker trading implementation."""
import os,sqlite3,json,uuid,math,time as tm
from datetime import datetime,timedelta,time
from zoneinfo import ZoneInfo
import pandas as pd
import yfinance as yf
IST=ZoneInfo('Asia/Kolkata')
DB=os.getenv('PAPER_DB','paper_cloud.sqlite3')
def now():return datetime.now(IST)
def db():
 c=sqlite3.connect(DB,timeout=20);c.row_factory=sqlite3.Row;c.execute('PRAGMA busy_timeout=20000');c.execute('PRAGMA journal_mode=WAL');return c
def init():
 with db() as c:
  c.execute('CREATE TABLE IF NOT EXISTS strategies(id TEXT PRIMARY KEY,name TEXT,config TEXT,enabled INTEGER DEFAULT 0,created TEXT)')
  c.execute('CREATE TABLE IF NOT EXISTS trades(id TEXT PRIMARY KEY,strategy_id TEXT,mode TEXT,instrument TEXT,side TEXT,action TEXT,qty INTEGER,entry REAL,price REAL,sl REAL,target REAL,sl_distance REAL,trail_step REAL,high REAL,low REAL,status TEXT,pnl REAL,charges REAL,entry_at TEXT,exit_at TEXT,reason TEXT)')
  c.execute('CREATE TABLE IF NOT EXISTS state(key TEXT PRIMARY KEY,value TEXT)')
  if 'offset' not in [r['name'] for r in c.execute('PRAGMA table_info(trades)')]:c.execute('ALTER TABLE trades ADD COLUMN offset REAL')
def setstate(k,v):
 with db() as c:c.execute('INSERT OR REPLACE INTO state VALUES (?,?)',(k,str(v)))
def getstate(k,default=''):
 with db() as c:
  row=c.execute('SELECT value FROM state WHERE key=?',(k,)).fetchone();return row['value'] if row else default
def strategies():
 with db() as c:return [dict(x) for x in c.execute('SELECT * FROM strategies ORDER BY created DESC')]
def trades():
 with db() as c:return [dict(x) for x in c.execute('SELECT * FROM trades ORDER BY entry_at DESC')]
def create_strategy(name,config):
 sid=uuid.uuid4().hex
 with db() as c:c.execute('INSERT INTO strategies VALUES (?,?,?,?,?)',(sid,name,json.dumps(config),0,now().isoformat()))
 return sid
def toggle(sid,enabled):
 with db() as c:c.execute('UPDATE strategies SET enabled=? WHERE id=?',(int(enabled),sid))
def remove(sid):
 with db() as c:c.execute('DELETE FROM strategies WHERE id=?',(sid,))
def parse_hm(s):return datetime.strptime(s,'%H:%M').time()
def market_hours(n):return n.weekday()<5 and time(9,15)<=n.time()<=time(15,30)
def model_price(spot,strike,side):
 intrinsic=max(0,spot-strike) if side=='CE' else max(0,strike-spot)
 return round(intrinsic+max(15,140*math.exp(-abs(spot-strike)/250)),2)
def strike_for(spot,side,selection,custom):
 atm=round(spot/50)*50
 if selection=='Custom Strike':return int(custom)
 if selection=='ATM':return int(atm)
 typ,n=selection.split();step=int(n)*50
 return int(atm+step*((-1 if side=='CE' else 1) if typ=='ITM' else (1 if side=='CE' else -1)))
def levels(entry,action,mode,sl,tgt,trail):
 if mode=='Total Capital %':sd=entry*sl/100;td=entry*tgt/100;step=entry*trail/100
 elif mode=='Points':sd=sl;td=tgt;step=trail
 else:sd=abs(entry-sl);td=abs(tgt-entry);step=trail
 if mode=='Option Price':stop=float(sl);goal=float(tgt)
 elif action=='BUY':stop=max(.5,entry-sd);goal=entry+td
 else:stop=entry+sd;goal=max(.5,entry-td)
 if not ((stop<entry<goal) if action=='BUY' else (goal<entry<stop)):raise ValueError('SL/Target direction invalid')
 return round(stop,2),round(goal,2),round(sd,2),round(step,2)
def entry_trade(strategy_id,mode,spot,strike,side,action,qty,risk,n=None,manual_price=None):
 n=n or now();price=float(manual_price) if manual_price is not None else model_price(spot,strike,side)
 sl,tg,dist,step=levels(price,action,risk['mode'],risk['sl'],risk['target'],risk['trail'])
 tid=uuid.uuid4().hex
 # Gap between typed premium and model premium; NULL if spot is unknown.
 offset=price-model_price(spot,strike,side) if spot and spot>0 else None
 with db() as c:
  c.execute('INSERT INTO trades VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',(tid,strategy_id,mode,f'NIFTY {strike} {side}',side,action,int(qty),price,price,sl,tg,dist,step,price,price,'OPEN',-80.,80.,n.isoformat(),None,'PAPER ENTRY',offset))
 return tid
def mark_trade(row,price,n,force=False,why='MANUAL / SQUARE OFF'):
 price=float(price);entry=float(row['entry']);buy=row['action']=='BUY';dist=float(row['sl_distance']);step=float(row['trail_step']);sl=float(row['sl'])
 high=max(float(row['high']),price);low=min(float(row['low']),price)
 if buy:
  if step>0 and high-entry>=step:sl=max(sl,entry-dist+math.floor((high-entry)/step)*step)
  reason='SL / TSL' if price<=sl else ('TARGET' if price>=row['target'] else '')
  pnl=(price-entry)*row['qty']-row['charges']
 else:
  if step>0 and entry-low>=step:sl=min(sl,entry+dist-math.floor((entry-low)/step)*step)
  reason='SL / TSL' if price>=sl else ('TARGET' if price<=row['target'] else '')
  pnl=(entry-price)*row['qty']-row['charges']
 if force and not reason:reason=why
 with db() as c:
  c.execute('UPDATE trades SET price=?,sl=?,high=?,low=?,pnl=?,status=?,exit_at=?,reason=? WHERE id=? AND status="OPEN"',(price,round(sl,2),high,low,round(pnl,2),'CLOSED' if reason else 'OPEN',n.isoformat() if reason else None,reason or row['reason'],row['id']))
def manual_exit(tid,price):
 with db() as c:r=c.execute('SELECT * FROM trades WHERE id=? AND status="OPEN"',(tid,)).fetchone()
 if r:mark_trade(dict(r),price,now(),True)
def deadline(entry_at,exit_hm):
 """Square-off moment for a position opened at entry_at."""
 e=datetime.fromisoformat(entry_at);d=e.date()
 if d.weekday()<5:
  if e.time()<parse_hm(exit_hm):return datetime.combine(d,parse_hm(exit_hm),IST)
  if e.time()<=time(15,30):return datetime.combine(d,time(15,30),IST)
 d+=timedelta(days=1)
 while d.weekday()>4:d+=timedelta(days=1)
 return datetime.combine(d,parse_hm(exit_hm),IST)
def exit_time(t):
 # Includes stopped algos, so their own square-off time still applies.
 for x in strategies():
  if x['id']==t['strategy_id']:return json.loads(x['config']).get('exit_to','15:15')
 return '15:15'
def square_off_overdue(n):
 # No usable live price: close overdue positions at the last recorded mark.
 for t in trades():
  if t['status']=='OPEN' and n>=deadline(t['entry_at'],exit_time(t)):
   mark_trade(t,t['price'],n,True,'SQUARE OFF @ LAST KNOWN PRICE')
def mark_price(t,spot):
 _,strike,side=t['instrument'].split();model=model_price(spot,int(strike),side)
 offset=t['offset']
 if offset is None:
  offset=t['price']-model if t['mode']=='MANUAL' else 0
  with db() as c:c.execute('UPDATE trades SET offset=? WHERE id=?',(offset,t['id']))
 return max(.05,round(model+offset,2))
def indicators(d,c):
 d=d.copy();f=int(c['fast']);s=int(c['slow'])
 if c['ma']=='EMA':d['fast']=d.Close.ewm(span=f,adjust=False).mean();d['slow']=d.Close.ewm(span=s,adjust=False).mean()
 else:d['fast']=d.Close.rolling(f).mean();d['slow']=d.Close.rolling(s).mean()
 d['volavg']=d.Volume.shift(1).rolling(int(c['vol_len'])).mean()
 prev=d.Close.shift(1)
 tr=pd.concat([d.High-d.Low,(d.High-prev).abs(),(d.Low-prev).abs()],axis=1).max(axis=1)
 atr=tr.ewm(alpha=1/int(c['st_period']),adjust=False,min_periods=int(c['st_period'])).mean()
 u=(d.High+d.Low)/2+float(c['st_mult'])*atr;l=(d.High+d.Low)/2-float(c['st_mult'])*atr
 bull=[True]*len(d)
 for i in range(1,len(d)):
  if pd.isna(atr.iloc[i]):continue
  if pd.notna(u.iloc[i-1]) and u.iloc[i]>=u.iloc[i-1] and d.Close.iloc[i-1]<=u.iloc[i-1]:u.iloc[i]=u.iloc[i-1]
  if pd.notna(l.iloc[i-1]) and l.iloc[i]<=l.iloc[i-1] and d.Close.iloc[i-1]>=l.iloc[i-1]:l.iloc[i]=l.iloc[i-1]
  if pd.notna(u.iloc[i-1]) and d.Close.iloc[i]>u.iloc[i-1]:bull[i]=True
  elif pd.notna(l.iloc[i-1]) and d.Close.iloc[i]<l.iloc[i-1]:bull[i]=False
  else:bull[i]=bull[i-1]
 d['bull']=bull;d['atr']=atr
 return d
def signal(d,c):
 if len(d)<2:return None
 a,b=d.iloc[-2],d.iloc[-1]
 if pd.isna(b['slow']) or pd.isna(b['atr']):return None
 if c['use_vol'] and (pd.isna(b['volavg']) or b.Volume<b['volavg']*c['vol_mult']):return None
 up=(a['fast']<=a['slow'] and b['fast']>b['slow']) if c['use_ma'] else True
 down=(a['fast']>=a['slow'] and b['fast']<b['slow']) if c['use_ma'] else True
 if up and c['allow_ce'] and (not c['use_st'] or b['bull']):return 'CE'
 if down and c['allow_pe'] and (not c['use_st'] or not b['bull']):return 'PE'
 return None
def fetch(tf='5m',period='5d'):
 interval={'10m':'5m','1h':'60m'}.get(tf,tf)
 d=yf.download('^NSEI',period=period,interval=interval,auto_adjust=False,progress=False,threads=False,timeout=10,multi_level_index=False)
 if d is None or d.empty:raise RuntimeError('Yahoo feed empty')
 if isinstance(d.columns,pd.MultiIndex):d.columns=d.columns.get_level_values(0)
 d=d[['Open','High','Low','Close','Volume']].dropna()
 d.index=d.index.tz_localize(IST) if d.index.tz is None else d.index.tz_convert(IST)
 if tf=='10m':d=d.resample('10min',origin='start_day',offset='15min').agg({'Open':'first','High':'max','Low':'min','Close':'last','Volume':'sum'}).dropna()
 return d
def previous_levels(d,n):
 # Last completed session, not the current day.
 previous=d[d.index.date<n.date()]
 if previous.empty:return None
 date=previous.index[-1].date();session=previous[previous.index.date==date]
 return float(session.High.max()),float(session.Low.min()),str(date)
def scan_once():
 n=now();setstate('heartbeat',n.isoformat())
 if not market_hours(n):square_off_overdue(n);setstate('worker_status','Market closed');return
 enabled=[(x,json.loads(x['config'])) for x in strategies() if x['enabled']]
 opened=[t for t in trades() if t['status']=='OPEN']
 if not enabled and not opened:setstate('worker_status','No active strategies/positions');return
 # All paper marks use NIFTY spot model, not real option quotes.
 periods={c['tf'] for _,c in enabled};periods.add('5m')
 try:bars={tf:fetch(tf,'5d' if tf in ('1m','2m') else '1mo') for tf in periods}
 except Exception:square_off_overdue(n);raise
 latest=bars['5m'];spot=float(latest.Close.iloc[-1]);setstate('spot',spot);setstate('spot_at',str(latest.index[-1]))
 # Reject stale spot feed, e.g. holidays / network cache.
 if n-latest.index[-1].to_pydatetime()>timedelta(minutes=20):square_off_overdue(n);setstate('worker_status','STALE FEED - paused');return
 for t in opened:
  mark_trade(t,mark_price(t,spot),n,n>=deadline(t['entry_at'],exit_time(t)))
 for strategy,c in enabled:
  if not(parse_hm(c['entry_from'])<=n.time()<=parse_hm(c['entry_to'])):continue
  with db() as conn:
   count=conn.execute('SELECT COUNT(*) FROM trades WHERE strategy_id=? AND substr(entry_at,1,10)=?',(strategy['id'],n.date().isoformat())).fetchone()[0]
   active=conn.execute('SELECT COUNT(*) FROM trades WHERE strategy_id=? AND status="OPEN"',(strategy['id'],)).fetchone()[0]
  if count>=int(c['max_entries']) or active:continue
  d=bars[c['tf']]
  if len(d)<max(c['slow'],c['st_period'],c['vol_len'])+3:continue
  # Ignore latest potentially incomplete candle.
  closed=d.iloc[:-1]
  lastbar=closed.index[-1]
  if n-lastbar.to_pydatetime()>timedelta(minutes=30):continue
  sig=signal(indicators(closed,c),c)
  if sig is None:continue
  if c['direction']=='CE Only' and sig!='CE':continue
  if c['direction']=='PE Only' and sig!='PE':continue
  prev=previous_levels(d,n)
  if c['breakout']!='None':
   if prev is None:continue
   close=float(closed.Close.iloc[-1]);high,low,_=prev
   if c['breakout']=='Above Previous High' and not(close>high):continue
   if c['breakout']=='Below Previous Low' and not(close<low):continue
  marker='last_'+strategy['id']
  if getstate(marker)==str(lastbar):continue
  strike=strike_for(spot,sig,c['strike'],c['custom'])
  try:entry_trade(strategy['id'],'AUTO',spot,strike,sig,'BUY',c['qty'],c['risk'],n)
  except ValueError as e:setstate('worker_status',str(e));continue
  setstate(marker,str(lastbar))
 setstate('worker_status','Scan OK')
