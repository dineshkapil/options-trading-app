import os,json,sqlite3
import pandas as pd
import streamlit as st
from engines import (MarketDataEngine as Market,RiskManagementEngine as Risk,PaperTradingEngine as Paper,PaperOrderExecutor,OrderExecutionInterface,now,open_market,parse_time,indicators,signal)

st.set_page_config(page_title='NIFTY Paper Pro | 5 Tabs',layout='wide')
st.title('NIFTY Options Pro: Paper Trading + Modular Engines')
st.warning('PAPER MODE ONLY. Yahoo NIFTY spot is not an option quote. Premium and P&L are simulated. No real orders are sent.')
DB=os.path.join(os.path.dirname(__file__),'paper_trades.sqlite3')
def connect():
    c=sqlite3.connect(DB,timeout=10)
    c.execute('CREATE TABLE IF NOT EXISTS trades (id TEXT PRIMARY KEY,payload TEXT NOT NULL)')
    return c
def load():
    with connect() as c:return [json.loads(x[0]) for x in c.execute('SELECT payload FROM trades ORDER BY id')]
def save():
    with connect() as c:
        for t in st.session_state.trades:c.execute('INSERT OR REPLACE INTO trades VALUES (?,?)',(t['ID'],json.dumps(t)))
@st.cache_data(ttl=25,show_spinner=False)
def fetch(tf,period):return Market.spot(tf,period)
if 'trades' not in st.session_state:st.session_state.trades=load()
if 'auto_on' not in st.session_state:st.session_state.auto_on=False
if 'last_bar' not in st.session_state:st.session_state.last_bar=None
executor=PaperOrderExecutor()

with st.sidebar:
    st.header('AUTO ALGO SETTINGS')
    tf=st.selectbox('Candle timeframe',['1m','2m','5m','10m','15m','1h','1d','1w','1mo'],index=2)
    use_ma=st.checkbox('Enable MA Cross',True);ma=st.radio('MA Type',['EMA','SMA'],horizontal=True)
    f=st.number_input('Fast MA',2,200,20);s=st.number_input('Slow MA',5,300,50)
    up=st.checkbox('UP Cross CE',True);down=st.checkbox('DOWN Cross PE',True)
    use_st=st.checkbox('Enable Supertrend',True);stp=st.number_input('ST Period',2,100,10);stm=st.number_input('ST Mult',.5,10.,3.,.5)
    use_vol=st.checkbox('Enable Volume',False);vl=st.number_input('Prev Candles',1,100,20);vm=st.number_input('Min Volume x',.5,10.,1.2,.1)
    ef=st.text_input('Entry FROM IST','09:20');et=st.text_input('Entry TO IST','14:45')
    xf=st.text_input('Exit FROM IST','09:20');xt=st.text_input('Square-Off IST','15:15')
    times=[parse_time(x) for x in [ef,et,xf,xt]]
    if any(x is None for x in times):st.error('Invalid time. Use HH:MM')

period='5d' if tf in ('1m','2m') else ('1mo' if tf in ('5m','10m','15m') else '6mo')
try:
    raw=fetch(tf,period);spot=float(raw.Close.iloc[-1]);atm=round(spot/50)*50;feed_ok=True
except Exception as e:
    raw=None;spot=None;atm=25000;feed_ok=False;st.error('Market data unavailable: '+str(e))

tabs=st.tabs(['1. AUTO ALGO','2. MANUAL LIVE PAPER','3. HISTORICAL BACKTEST','4. AUTO-SAVED TRADE BOOK','5. ENGINE CONTROL CENTER'])
with tabs[0]:
    c1,c2=st.columns(2)
    if c1.button('START AUTO',type='primary'):st.session_state.auto_on=True
    if c2.button('STOP AUTO'):st.session_state.auto_on=False
    refresh=st.checkbox('Auto Scan every 30 seconds (browser must stay open)',True)
    strike_mode=st.selectbox('Strike Selection',['ATM']+[f'{a} {i}' for a in ('ITM','OTM') for i in range(1,6)]+['Custom Strike'])
    custom=st.number_input('Custom Strike',value=int(atm),step=50)
    qmode=st.radio('Size By',['Lots','Exact Qty'],horizontal=True)
    lotsize=st.number_input('Paper lot size (editable)',1,1000,65)
    qty=st.number_input('Lots',1,100,1)*lotsize if qmode=='Lots' else st.number_input('Total Qty',1,100000,65)
    rm=st.radio('SL, Target, TSL Mode',['Total Capital %','Points','Option Price'],horizontal=True)
    a,b,c=st.columns(3)
    sl=a.number_input('SL',min_value=.5,value=10. if rm=='Total Capital %' else (20. if rm=='Points' else 130.),step=.5)
    tg=b.number_input('Target',min_value=.5,value=25. if rm=='Total Capital %' else (40. if rm=='Points' else 190.),step=.5)
    trail=c.number_input('TSL activation/step',min_value=0.,value=5. if rm=='Total Capital %' else 10.,step=.5)
    def strike_for(side,base):
        if strike_mode=='Custom Strike':return int(custom)
        if strike_mode=='ATM':return int(base)
        typ,n=strike_mode.split();delta=int(n)*50
        return int(base+delta*((-1 if side=='CE' else 1) if typ=='ITM' else (1 if side=='CE' else -1)))
    @st.fragment(run_every=30 if refresh else None)
    def scan():
        n=now();st.caption('Scan IST: '+n.strftime('%Y-%m-%d %H:%M:%S'))
        try:
            bars=fetch(tf,period);price=float(bars.Close.iloc[-1]);base=round(price/50)*50
        except Exception as e:
            st.error('Feed error. Auto entries/exits paused: '+str(e));return
        st.metric('Last NIFTY Spot',f'₹{price:,.2f}');st.caption('Candle: '+str(bars.index[-1]))
        st.info(f'Model CE ₹{Market.option_model(price,strike_for("CE",base),"CE")} | Model PE ₹{Market.option_model(price,strike_for("PE",base),"PE")}')
        if open_market(n):
            changed=False
            for t in st.session_state.trades:
                if t['Status']!='OPEN':continue
                parts=t['Instrument'].split();p=Market.option_model(price,int(parts[1]),parts[2])
                square=all(times) and n.time()>=times[2] and n.time()>=times[3]
                changed=Risk.mark(t,p,n,force=square) or changed
            if changed:save()
        if not st.session_state.auto_on:st.info('AUTO OFF; open positions still monitored during market hours.');return
        if not (all(times) and open_market(n) and times[0]<=n.time()<=times[1]):st.info('Entry window closed.');return
        if tf in ('1d','1w','1mo'):st.warning('Use intraday timeframe for auto entry.');return
        if any(t['Status']=='OPEN' and t['Mode']=='AUTO' for t in st.session_state.trades):return
        d=indicators(bars.iloc[:-1],ma,f,s,stp,stm,vl)
        side=signal(d,use_ma,use_st,use_vol,up,down,vm)
        key=(tf,str(d.index[-1]))
        if side and st.session_state.last_bar!=key:
            strike=strike_for(side,base);price_option=Market.option_model(price,strike,side)
            try:t=Paper.create('AUTO','BUY',strike,side,qty,price_option,rm,sl,tg,trail,'Auto paper signal',n)
            except ValueError as e:st.error(str(e));return
            executor.place_order(t);st.session_state.trades.append(t);save();st.session_state.last_bar=key
            st.success('Paper entry: '+t['Instrument'])
        else:st.caption('No new eligible closed-candle signal.')
    scan()
    if st.button('Refresh Market Data Now'):fetch.clear();st.rerun()

with tabs[1]:
    st.subheader('Manual Paper Trade')
    manual_custom=st.checkbox('Type Custom Strike')
    if manual_custom:ms=st.number_input('Any Strike',value=int(atm),step=50)
    else:ms=st.selectbox('ATM ±5 Strikes',[int(atm+i*50) for i in range(-5,6)],index=5)
    side=st.selectbox('Option Type',['CE','PE']);action=st.selectbox('Action',['BUY','SELL'])
    mqmode=st.radio('Manual Size By',['Lots','Qty'],horizontal=True)
    mq=st.number_input('Manual Lots',1,100,1)*lotsize if mqmode=='Lots' else st.number_input('Manual Qty',1,100000,65)
    suggested=Market.option_model(spot,ms,side) if feed_ok else 150.
    entry=st.number_input('Manual Entry Premium ₹',min_value=.5,value=float(suggested),step=.5)
    mode=st.radio('Manual Risk Mode',['Total Capital %','Points','Option Price'],horizontal=True)
    a,b,c=st.columns(3)
    msl=a.number_input('Manual SL',min_value=.5,value=10. if mode=='Total Capital %' else (20. if mode=='Points' else max(.5,entry-20) if action=='BUY' else entry+20),key='manual_sl')
    mtg=b.number_input('Manual Target',min_value=.5,value=25. if mode=='Total Capital %' else (40. if mode=='Points' else entry+40 if action=='BUY' else max(.5,entry-40)),key='manual_target')
    mts=c.number_input('Manual TSL',min_value=0.,value=5. if mode=='Total Capital %' else 10.,key='manual_tsl')
    try:
        stop,target,_,_=Risk.levels(entry,action,mode,msl,mtg,mts)
        st.info(f'Capital ₹{entry*mq:,.2f} | SL ₹{stop} | Target ₹{target}')
        if st.button('PLACE MANUAL PAPER ORDER',type='primary'):
            t=Paper.create('MANUAL',action,ms,side,mq,entry,mode,msl,mtg,mts,'Manual paper entry')
            executor.place_order(t);st.session_state.trades.append(t);save();st.rerun()
    except ValueError as e:st.error(str(e))
    st.link_button('OPEN ZERODHA KITE WEBSITE (external, no order connection)','https://kite.zerodha.com/')
    st.subheader('Active Open Positions / Instant Exit')
    for t in st.session_state.trades:
        if t['Status']!='OPEN':continue
        with st.container(border=True):
            st.write(t['Mode'],t['Instrument'],t['Action'],'Entry',t['Entry LTP'],'SL',t['SL'],'Target',t['Target'])
            ex=st.number_input('Manual Exit LTP',min_value=.5,value=float(t['Exit LTP']),key='exit'+t['ID'])
            if st.button('SELL TO EXIT' if t['Action']=='BUY' else 'BUY TO EXIT',key='close'+t['ID']):
                Risk.mark(t,ex,force=True);save();st.rerun()

with tabs[2]:
    st.subheader('Historical Backtest | Illustrative Option Premium')
    days=st.selectbox('Historical Days',['5d','1mo','3mo','6mo','1y'],index=1)
    btf=st.selectbox('Backtest Timeframe',['5m','15m','1h','1d'])
    if st.button('RUN HISTORICAL BACKTEST NOW',type='primary'):
        try:
            hist=fetch(btf,days);d=indicators(hist,ma,f,s,stp,stm,vl)
            results=[];position=None
            for i in range(max(f,s,stp,vl)+2,len(d)-1):
                row=d.iloc[i];stamp=d.index[i];clock=stamp.time()
                if position:
                    p=Market.option_model(float(row.Close),position['strike'],position['side'])
                    force=bool(all(times) and btf!='1d' and clock>=times[3])
                    Risk.mark(position['trade'],p,stamp.to_pydatetime(),force=force)
                    if position['trade']['Status']=='CLOSED':results.append(position['trade'].copy());position=None
                if position is None and (btf=='1d' or (all(times) and times[0]<=clock<=times[1])):
                    side=signal(d.iloc[:i+1],use_ma,use_st,use_vol,up,down,vm)
                    if side:
                        sp=float(row.Close);strike=strike_for(side,round(sp/50)*50)
                        try:t=Paper.create('BACKTEST','BUY',strike,side,qty,Market.option_model(sp,strike,side),rm,sl,tg,trail,'Backtest',stamp.to_pydatetime())
                        except ValueError:continue
                        position={'trade':t,'strike':strike,'side':side}
            if results:
                df=pd.DataFrame(results)
                c1,c2,c3=st.columns(3)
                c1.metric('Trades',len(df));c2.metric('Win Rate',f"{100*(df['Net PnL']>0).mean():.1f}%")
                c3.metric('Model Net P&L',f"₹{df['Net PnL'].sum():,.2f}")
                st.dataframe(df,use_container_width=True)
            else:st.info('No closed signals found.')
            st.caption('Close-only model; not real option candles. Intraday requests beyond Yahoo retention may fail.')
        except Exception as e:st.error('Backtest failed: '+str(e))

with tabs[3]:
    st.subheader('Permanent Paper Trade Book (SQLite)')
    if st.session_state.trades:
        df=pd.DataFrame(st.session_state.trades)
        st.metric('Net Paper P&L (open + closed)',f"₹{df['Net PnL'].sum():,.2f}")
        st.dataframe(df,use_container_width=True)
        st.download_button('Download Backup CSV',df.to_csv(index=False).encode(),file_name='nifty_paper_trades.csv',mime='text/csv')
        if st.checkbox('Confirm delete all paper history') and st.button('Clear All History'):
            with connect() as c:c.execute('DELETE FROM trades')
            st.session_state.trades=[];st.rerun()
    else:st.info('No paper trades yet.')

with tabs[4]:
    st.subheader('Engine Control Center | Future API Architecture')
    st.success('ACTIVE MODE: PAPER ONLY | Live broker execution disabled')
    st.write('**1. Paper Trading Engine:** simulated entries and saved trades, `PaperTradingEngine`.')
    st.write('**2. Market Data Engine:** Yahoo NIFTY spot + clearly labelled option premium model, `MarketDataEngine`.')
    st.write('**3. Order Execution Interface:** `OrderExecutionInterface` and `PaperOrderExecutor`; no broker credentials or real-order methods.')
    st.write('**4. Risk Management Engine:** SL, target, BUY/SELL TSL and square-off checks, `RiskManagementEngine`.')
    st.divider()
    st.metric('Open paper positions',sum(t['Status']=='OPEN' for t in st.session_state.trades))
    st.metric('Total paper positions',len(st.session_state.trades))
    st.write('Auto engine:', 'ON' if st.session_state.auto_on else 'OFF')
    st.write('Market data:', 'Available' if feed_ok else 'Unavailable')
    st.write('Current mode: PAPER (locked)')
    st.info('A future real broker adapter needs separate authentication, real option quotes, order confirmation, reconciliation, idempotency, exchange holidays and emergency stop. This tab does not enable real trading.')
    if st.button('TEST PAPER ORDER INTERFACE'):
        st.json(executor.get_order_status('DEMO-ONLY'))
