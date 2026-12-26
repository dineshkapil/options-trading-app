"""Four independent interfaces. Only paper execution is implemented."""
import math
from datetime import datetime, time
from zoneinfo import ZoneInfo
import pandas as pd
import yfinance as yf
IST=ZoneInfo('Asia/Kolkata')

def now(): return datetime.now(IST)
def parse_time(s):
    try: return datetime.strptime(s,'%H:%M').time()
    except ValueError: return None

def open_market(t=None):
    t=t or now()
    return t.weekday()<5 and time(9,15)<=t.time()<=time(15,30)

class MarketDataEngine:
    @staticmethod
    def spot(tf='5m', period='5d'):
        interval={'10m':'5m','1h':'60m','1w':'1wk'}.get(tf,tf)
        d=yf.download('^NSEI',period=period,interval=interval,progress=False,threads=False,timeout=10,auto_adjust=False,multi_level_index=False)
        if d is None or d.empty: raise RuntimeError('Yahoo spot data unavailable')
        if isinstance(d.columns,pd.MultiIndex): d.columns=d.columns.get_level_values(0)
        d=d[['Open','High','Low','Close','Volume']].dropna().copy()
        d.index=d.index.tz_localize(IST) if d.index.tz is None else d.index.tz_convert(IST)
        if tf=='10m':
            d=d.resample('10min',origin='start_day',offset='15min').agg({'Open':'first','High':'max','Low':'min','Close':'last','Volume':'sum'}).dropna()
        if len(d)<3: raise RuntimeError('Not enough candles')
        return d
    @staticmethod
    def option_model(spot,strike,side):
        intrinsic=max(0,spot-strike) if side=='CE' else max(0,strike-spot)
        return round(intrinsic+max(15,140*math.exp(-abs(spot-strike)/250)),2)

class RiskManagementEngine:
    @staticmethod
    def levels(entry,action,mode,sl,target,trail):
        if mode=='Total Capital %': sd=entry*sl/100;td=entry*target/100;step=entry*trail/100
        elif mode=='Points': sd,td,step=sl,target,trail
        else: sd=abs(entry-sl);td=abs(target-entry);step=trail
        if mode=='Option Price': stop,goal=float(sl),float(target)
        elif action=='BUY': stop=max(.5,entry-sd);goal=entry+td
        else: stop=entry+sd;goal=max(.5,entry-td)
        if not ((stop<entry<goal) if action=='BUY' else (goal<entry<stop)):
            raise ValueError('Invalid SL/Target direction for '+action)
        return round(stop,2),round(goal,2),round(sd,2),round(step,2)
    @staticmethod
    def mark(tr,price,ts=None,force=False):
        if tr['Status']!='OPEN': return False
        ts=ts or now();entry=float(tr['Entry LTP']);price=float(price);buy=tr['Action']=='BUY'
        dist=float(tr['SL Pts']);step=float(tr['TSL Pts'])
        if buy:
            peak=max(float(tr['Highest LTP']),price);tr['Highest LTP']=peak
            if step>0 and peak-entry>=step:
                tr['SL']=round(max(float(tr['SL']),entry-dist+math.floor((peak-entry)/step)*step),2)
            reason='SL / TSL' if price<=tr['SL'] else ('TARGET' if price>=tr['Target'] else '')
            pnl=(price-entry)*tr['Qty']
        else:
            trough=min(float(tr['Lowest LTP']),price);tr['Lowest LTP']=trough
            if step>0 and entry-trough>=step:
                tr['SL']=round(min(float(tr['SL']),entry+dist-math.floor((entry-trough)/step)*step),2)
            reason='SL / TSL' if price>=tr['SL'] else ('TARGET' if price<=tr['Target'] else '')
            pnl=(entry-price)*tr['Qty']
        tr['Exit LTP']=price;tr['Net PnL']=round(pnl-tr['Charges'],2)
        if force and not reason: reason='MANUAL / TIME EXIT'
        if reason:
            tr['Status']='CLOSED';tr['Exit Time']=ts.strftime('%H:%M:%S');tr['Reason']=reason
        return True

class PaperTradingEngine:
    @staticmethod
    def create(mode,action,strike,side,qty,price,risk_mode,sl,target,trail,reason,ts=None):
        ts=ts or now();stop,goal,dist,step=RiskManagementEngine.levels(price,action,risk_mode,sl,target,trail)
        return {'ID':ts.strftime('%Y%m%d%H%M%S%f'),'Date':ts.strftime('%Y-%m-%d'),'Entry Time':ts.strftime('%H:%M:%S'),'Exit Time':'-','Mode':mode,'Instrument':f'NIFTY {int(strike)} {side}','Action':action,'Qty':int(qty),'Capital':round(price*qty,2),'Entry LTP':float(price),'Highest LTP':float(price),'Lowest LTP':float(price),'SL':stop,'Target':goal,'SL Pts':dist,'TSL Pts':step,'Exit LTP':float(price),'Charges':80.,'Net PnL':-80.,'Status':'OPEN','Reason':reason,'Price Source':'MODELLED (NOT LIVE OPTION LTP)'}

class OrderExecutionInterface:
    """A future broker adapter must implement this interface; not connected here."""
    def place_order(self,order): raise NotImplementedError('Live API disabled. Paper mode only.')
    def cancel_order(self,order_id): raise NotImplementedError('Live API disabled. Paper mode only.')
    def get_order_status(self,order_id): raise NotImplementedError('Live API disabled. Paper mode only.')

class PaperOrderExecutor(OrderExecutionInterface):
    def place_order(self,order): return {'accepted':True,'order':order,'mode':'PAPER'}
    def cancel_order(self,order_id): return {'accepted':False,'reason':'Paper positions use simulated exits'}
    def get_order_status(self,order_id): return {'mode':'PAPER','order_id':order_id}

def indicators(df,ma,fast,slow,period,mult,vol_len):
    d=df.copy()
    if ma=='EMA':
        d['Fast']=d.Close.ewm(span=fast,adjust=False).mean();d['Slow']=d.Close.ewm(span=slow,adjust=False).mean()
    else:
        d['Fast']=d.Close.rolling(fast).mean();d['Slow']=d.Close.rolling(slow).mean()
    d['VolAvg']=d.Volume.shift(1).rolling(vol_len).mean()
    pc=d.Close.shift(1)
    tr=pd.concat([d.High-d.Low,(d.High-pc).abs(),(d.Low-pc).abs()],axis=1).max(axis=1)
    atr=tr.ewm(alpha=1/period,adjust=False,min_periods=period).mean()
    upper=(d.High+d.Low)/2+mult*atr;lower=(d.High+d.Low)/2-mult*atr
    trend=[True]*len(d)
    for i in range(1,len(d)):
        if pd.isna(atr.iloc[i]):continue
        if pd.notna(upper.iloc[i-1]) and upper.iloc[i]>=upper.iloc[i-1] and d.Close.iloc[i-1]<=upper.iloc[i-1]: upper.iloc[i]=upper.iloc[i-1]
        if pd.notna(lower.iloc[i-1]) and lower.iloc[i]<=lower.iloc[i-1] and d.Close.iloc[i-1]>=lower.iloc[i-1]: lower.iloc[i]=lower.iloc[i-1]
        if pd.notna(upper.iloc[i-1]) and d.Close.iloc[i]>upper.iloc[i-1]:trend[i]=True
        elif pd.notna(lower.iloc[i-1]) and d.Close.iloc[i]<lower.iloc[i-1]:trend[i]=False
        else:trend[i]=trend[i-1]
    d['ST']=trend;d['ATR']=atr
    return d

def signal(d,use_ma,use_st,use_vol,up_ok,down_ok,vol_mult):
    if len(d)<2:return None
    a,b=d.iloc[-2],d.iloc[-1]
    if pd.isna(b.Fast) or pd.isna(b.Slow) or pd.isna(b.ATR):return None
    if use_vol and (pd.isna(b.VolAvg) or b.Volume<b.VolAvg*vol_mult):return None
    up=(a.Fast<=a.Slow and b.Fast>b.Slow) if use_ma else True
    down=(a.Fast>=a.Slow and b.Fast<b.Slow) if use_ma else True
    if up and up_ok and (not use_st or b.ST):return 'CE'
    if down and down_ok and (not use_st or not b.ST):return 'PE'
    return None
