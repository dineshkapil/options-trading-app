import os,json,hmac
import streamlit as st
import pandas as pd
import core as E
st.set_page_config(page_title='NIFTY Paper Cloud Pro',layout='wide')
E.init()
secret=os.getenv('APP_PASSWORD','')
if not secret:
 st.error('Set APP_PASSWORD environment variable before using this app.');st.stop()
if not st.session_state.get('authenticated',False):
 st.title('NIFTY Paper Pro | Private Login')
 with st.form('login'):
  pw=st.text_input('Password',type='password')
  if st.form_submit_button('Login'):
   if hmac.compare_digest(pw,secret):st.session_state.authenticated=True;st.rerun()
   else:st.error('Incorrect password')
 st.stop()
st.title('NIFTY Options Pro | PAPER ONLY')
st.warning('No broker orders. Option premiums are MODELLED, not actual exchange option LTP. Simulated P&L and backtest are not actual trading results.')

@st.cache_data(ttl=25,show_spinner=False)
def spot_data(tf='5m',period='5d'):return E.fetch(tf,period)
try:
 df=spot_data();spot=float(df.Close.iloc[-1]);atm=round(spot/50)*50;feed=True
except Exception as exc:
 spot=None;atm=25000;feed=False;st.error('Yahoo data unavailable: '+str(exc))

with st.sidebar:
 st.header('AUTO ALGO SETTINGS')
 name=st.text_input('Strategy Name','My Strategy')
 tf=st.selectbox('Candle Timeframe',['1m','2m','5m','10m','15m','1h'],index=2)
 use_ma=st.checkbox('Enable MA Cross',True);ma=st.radio('MA Type',['EMA','SMA'],horizontal=True)
 fast=st.number_input('Fast MA',2,200,20);slow=st.number_input('Slow MA',5,300,50)
 use_st=st.checkbox('Enable Supertrend',True)
 st_period=st.number_input('ST Period',2,100,10);st_mult=st.number_input('ST Mult',.5,10.,3.,.5)
 use_vol=st.checkbox('Enable Volume',False);vol_len=st.number_input('Prev Candles',1,100,20);vol_mult=st.number_input('Min Volume x',.5,10.,1.2,.1)
 st.subheader('Previous Day High / Low Breakout')
 breakout=st.selectbox('Previous Day Close Condition',['None','Above Previous High','Below Previous Low'])
 if feed:
  previous=E.previous_levels(df,E.now())
  if previous:
   ph,pl,pday=previous
   st.info(f'Previous session {pday}: High ₹{ph:,.2f} | Low ₹{pl:,.2f}')
   st.write('Last candle close above previous high:', 'YES' if spot>ph else 'NO')
   st.write('Last candle close below previous low:', 'YES' if spot<pl else 'NO')
 st.subheader('Entry / Exit Time (IST)')
 ef=st.text_input('Entry FROM','09:20');et=st.text_input('Entry TO','14:45');xt=st.text_input('Square-Off','15:15')
 st.caption('All strategy settings are saved separately when you create a strategy.')

alltabs=st.tabs(['1. AUTO ALGO','2. MANUAL PAPER','3. HISTORICAL BACKTEST','4. TRADE BOOK','5. ENGINE CONTROL CENTER'])
with alltabs[0]:
 st.subheader('Create Independent Auto Algo')
 direction=st.radio('Trade Side',['Both CE & PE','CE Only','PE Only'],horizontal=True)
 allow_ce=direction!='PE Only';allow_pe=direction!='CE Only'
 strike=st.selectbox('Strike Selection',['ATM']+[f'{a} {i}' for a in ('ITM','OTM') for i in range(1,6)]+['Custom Strike'])
 custom=st.number_input('Custom Strike',value=int(atm),step=50)
 qmode=st.radio('Size By',['Lots','Exact Qty'],horizontal=True)
 lot_size=st.number_input('Paper Lot Size',1,1000,65)
 qty=st.number_input('Lots',1,100,1)*lot_size if qmode=='Lots' else st.number_input('Exact Quantity',1,100000,65)
 max_entries=st.number_input('Maximum Entries Per Day (per Algo)',1,100,2)
 risk_mode=st.radio('SL / Target / TSL Mode',['Total Capital %','Points','Option Price'],horizontal=True)
 a,b,c=st.columns(3)
 sl=a.number_input('SL',min_value=.5,value=10. if risk_mode=='Total Capital %' else (20. if risk_mode=='Points' else 130.),step=.5)
 target=b.number_input('Target',min_value=.5,value=25. if risk_mode=='Total Capital %' else (40. if risk_mode=='Points' else 190.),step=.5)
 trail=c.number_input('TSL Activation / Step',min_value=0.,value=5. if risk_mode=='Total Capital %' else 10.,step=.5)
 try:valid=all(E.parse_hm(x) for x in [ef,et,xt]) and E.parse_hm(ef)<E.parse_hm(et)<E.parse_hm(xt)
 except ValueError:valid=False
 if not valid:st.error('Time settings must be HH:MM, Entry FROM < Entry TO < Square-Off')
 if st.button('CREATE NEW ALGO',type='primary',disabled=not valid):
  cfg=dict(tf=tf,use_ma=use_ma,ma=ma,fast=fast,slow=slow,use_st=use_st,st_period=st_period,st_mult=st_mult,use_vol=use_vol,vol_len=vol_len,vol_mult=vol_mult,breakout=breakout,direction=direction,allow_ce=allow_ce,allow_pe=allow_pe,strike=strike,custom=custom,qty=qty,max_entries=max_entries,risk=dict(mode=risk_mode,sl=sl,target=target,trail=trail),entry_from=ef,entry_to=et,exit_to=xt)
  E.create_strategy(name,cfg);st.success('Strategy created. START it below.');st.rerun()
 st.divider()
 st.subheader('Saved Independent Algos')
 allstr=E.strategies()
 if not allstr:st.info('Create your first algo above.')
 for item in allstr:
  cfg=json.loads(item['config']);sid=item['id']
  with st.container(border=True):
   st.write('**'+item['name']+'**', '🟢 RUNNING' if item['enabled'] else '⚪ STOPPED')
   st.caption(f"{cfg['direction']} | {cfg['tf']} | Max {cfg['max_entries']} entries/day | {cfg['breakout']}")
   with E.db() as conn:
    used=conn.execute('SELECT COUNT(*) FROM trades WHERE strategy_id=? AND substr(entry_at,1,10)=?',(sid,E.now().date().isoformat())).fetchone()[0]
   st.write(f'Today: {used} / {cfg["max_entries"]} entries')
   col1,col2,col3=st.columns(3)
   if col1.button('START ALGO',key='start'+sid,disabled=bool(item['enabled'])):E.toggle(sid,True);st.rerun()
   if col2.button('STOP ALGO',key='stop'+sid,disabled=not bool(item['enabled'])):E.toggle(sid,False);st.rerun()
   if col3.button('DELETE STOPPED ALGO',key='delete'+sid,disabled=bool(item['enabled'])):E.remove(sid);st.rerun()
 st.caption('START/STOP controls are at the bottom of the Auto Algo tab. Stopping prevents new entries; open positions remain monitored.')

with alltabs[1]:
 st.subheader('Manual Entry | Automatic SL, Target & TSL')
 side=st.selectbox('Option Type',['CE','PE']);action=st.selectbox('Action',['BUY','SELL'])
 custom_on=st.checkbox('Type Custom Strike')
 ms=st.number_input('Manual Strike',value=int(atm),step=50) if custom_on else st.selectbox('ATM ±5',[int(atm+i*50) for i in range(-5,6)],index=5)
 mqmode=st.radio('Manual Size By',['Lots','Qty'],horizontal=True)
 mq=st.number_input('Manual Lots',1,100,1)*lot_size if mqmode=='Lots' else st.number_input('Manual Qty',1,100000,65)
 suggested=E.model_price(spot,ms,side) if feed else 150.
 price=st.number_input('Manual Entry Premium ₹',min_value=.5,value=float(suggested),step=.5)
 m_mode=st.radio('Manual Risk Mode',['Total Capital %','Points','Option Price'],horizontal=True)
 a,b,c=st.columns(3)
 m_sl=a.number_input('Manual SL',min_value=.5,value=10. if m_mode=='Total Capital %' else (20. if m_mode=='Points' else max(.5,price-20) if action=='BUY' else price+20),key='msl')
 m_tg=b.number_input('Manual Target',min_value=.5,value=25. if m_mode=='Total Capital %' else (40. if m_mode=='Points' else price+40 if action=='BUY' else max(.5,price-40)),key='mtg')
 m_ts=c.number_input('Manual TSL',min_value=0.,value=5. if m_mode=='Total Capital %' else 10.,key='mts')
 risk=dict(mode=m_mode,sl=m_sl,target=m_tg,trail=m_ts)
 try:
  slp,tgp,_,_=E.levels(price,action,m_mode,m_sl,m_tg,m_ts)
  st.info(f'Capital ₹{price*mq:,.2f} | SL ₹{slp} | Target ₹{tgp}')
  if st.button('PLACE MANUAL PAPER ENTRY',type='primary'):
   E.entry_trade(None,'MANUAL',spot or 0,ms,side,action,mq,risk,manual_price=price);st.success('Manual paper entry saved; worker monitors SL/Target/TSL.');st.rerun()
 except ValueError as exc:st.error(str(exc))
 st.subheader('Open Paper Positions')
 for tr in E.trades():
  if tr['status']!='OPEN':continue
  with st.container(border=True):
   st.write(tr['mode'],tr['instrument'],tr['action'],'Entry:',tr['entry'],'SL:',tr['sl'],'Target:',tr['target'])
   exitp=st.number_input('Manual Exit Premium',min_value=.5,value=float(tr['price']),key='exit'+tr['id'])
   if st.button('EXIT PAPER POSITION',key='close'+tr['id']):E.manual_exit(tr['id'],exitp);st.rerun()
 st.divider()
 st.link_button('Zerodha Kite','https://kite.zerodha.com/')
 st.link_button('Dhan Web','https://web.dhan.co/')
 st.link_button('Angel One','https://www.angelone.in/')
 st.caption('External links only. No account connection or real order placement.')

with alltabs[2]:
 st.subheader('Historical Model Backtest')
 st.caption('Illustrative option model using candle-close marks. No actual option quotes or intrabar SL fills.')
 period=st.selectbox('Historical Days',['5d','1mo','3mo','6mo','1y'])
 btf=st.selectbox('Backtest Timeframe',['5m','15m','1h','1d'])
 if st.button('RUN HISTORICAL BACKTEST'):
  try:
   hist=spot_data(btf,period)
   cfg=dict(tf=btf,use_ma=use_ma,ma=ma,fast=fast,slow=slow,use_st=use_st,st_period=st_period,st_mult=st_mult,use_vol=use_vol,vol_len=vol_len,vol_mult=vol_mult,allow_ce=allow_ce,allow_pe=allow_pe)
   d=E.indicators(hist,cfg);rows=[];position=None
   for i in range(max(fast,slow,st_period,vol_len)+2,len(d)-1):
    r=d.iloc[i];stamp=d.index[i]
    if position:
     p=E.model_price(float(r.Close),position['strike'],position['side'])
     # Model exit only at candle close, not real OHLC option fills.
     entry=position['entry'];buy=True
     high=max(position['high'],p);position['high']=high
     step=position['step'];dist=position['dist']
     if step>0 and high-entry>=step:position['sl']=max(position['sl'],entry-dist+int((high-entry)/step)*step)
     reason='SL' if p<=position['sl'] else ('TARGET' if p>=position['target'] else ('TIME' if btf!='1d' and stamp.time()>=E.parse_hm(xt) else ''))
     if reason:
      rows.append(dict(Entry=position['date'],Exit=str(stamp),Side=position['side'],Strike=position['strike'],PremiumEntry=entry,PremiumExit=p,NetPnL=round((p-entry)*qty-80,2),Reason=reason));position=None
    if position is None and (btf=='1d' or E.parse_hm(ef)<=stamp.time()<=E.parse_hm(et)):
     sg=E.signal(d.iloc[:i+1],cfg)
     if sg and (direction=='Both CE & PE' or (direction=='CE Only' and sg=='CE') or (direction=='PE Only' and sg=='PE')):
      s=E.strike_for(float(r.Close),sg,strike,custom);entry=E.model_price(float(r.Close),s,sg)
      try:stop,targ,dist,step=E.levels(entry,'BUY',risk_mode,sl,target,trail)
      except ValueError:continue
      position=dict(side=sg,strike=s,entry=entry,sl=stop,target=targ,dist=dist,step=step,high=entry,date=str(stamp))
   if rows:
    result=pd.DataFrame(rows);st.metric('Trades',len(result));st.metric('Win Rate',f"{100*(result.NetPnL>0).mean():.1f}%");st.metric('Model P&L',f"₹{result.NetPnL.sum():,.2f}");st.dataframe(result,use_container_width=True)
   else:st.info('No closed trades found.')
  except Exception as exc:st.error(str(exc))

with alltabs[3]:
 st.subheader('Auto-Saved Paper Trade Book')
 rows=E.trades()
 if rows:
  tdf=pd.DataFrame(rows);st.metric('Model Net P&L (open + closed)',f"₹{tdf.pnl.sum():,.2f}")
  st.dataframe(tdf,use_container_width=True)
  st.download_button('Download CSV Backup',tdf.to_csv(index=False).encode(),file_name='nifty_paper_trades.csv',mime='text/csv')
 else:st.info('No paper trades yet.')

with alltabs[4]:
 st.subheader('Engine Control Center')
 st.success('PAPER EXECUTION ONLY. Future API integration is not enabled.')
 st.write('**Paper Trading Engine:** persistent paper positions and per-strategy limits.')
 st.write('**Market Data Engine:** Yahoo NIFTY spot, previous session levels, model premium.')
 st.write('**Order Execution Interface:** simulated SQLite orders only; no broker API.')
 st.write('**Risk Management Engine:** automatic SL/Target/TSL and square-off.')
 st.metric('Running Algos',sum(bool(x['enabled']) for x in E.strategies()))
 st.metric('Open Positions',sum(x['status']=='OPEN' for x in E.trades()))
 st.write('Worker last heartbeat:',E.getstate('heartbeat','Not started'))
 st.write('Worker status:',E.getstate('worker_status','Not started'))
 st.write('Last spot:',E.getstate('spot','Unavailable'))
 st.caption('Worker is a separate server process. Screen/browser can be off if the cloud service stays running. Market data outages and server restarts can interrupt scans.')
 if st.button('↻ Refresh Market Data Now'):
  spot_data.clear();st.rerun()
 if st.button('Logout'):st.session_state.authenticated=False;st.rerun()
