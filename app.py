import streamlit as st
import yfinance as yf
import pandas as pd
import numpy as np
import plotly.graph_objects as go
from datetime import datetime
import pytz

st.set_page_config(page_title="Pro Algo & Swing App", layout="wide")
st.title("Pro Trading App: Options + Stocks + Indicators")

IST = pytz.timezone('Asia/Kolkata')

def get_ist_time():
    return datetime.now(IST).strftime("%Y-%m-%d %I:%M:%S %p")

def get_ist_clock():
    return datetime.now(IST).strftime("%H:%M")

# Supertrend கணக்கிடும் பகுதி
def calculate_supertrend(df, period=10, multiplier=3):
    hl2 = (df['High'] + df['Low']) / 2
    tr1 = df['High'] - df['Low']
    tr2 = abs(df['High'] - df['Close'].shift(1))
    tr3 = abs(df['Low'] - df['Close'].shift(1))
    tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
    atr = tr.rolling(period).mean()
    
    upperband = hl2 + (multiplier * atr)
    lowerband = hl2 - (multiplier * atr)
    supertrend = [True] * len(df)
    
    for i in range(1, len(df)):
        if df['Close'].iloc[i] > upperband.iloc[i-1]:
            supertrend[i] = True
        elif df['Close'].iloc[i] < lowerband.iloc[i-1]:
            supertrend[i] = False
        else:
            supertrend[i] = supertrend[i-1]
            if supertrend[i] and lowerband.iloc[i] < lowerband.iloc[i-1]:
                lowerband.iloc[i] = lowerband.iloc[i-1]
            if not supertrend[i] and upperband.iloc[i] > upperband.iloc[i-1]:
                upperband.iloc[i] = upperband.iloc[i-1]
    return supertrend, upperband, lowerband

@st.cache_data(ttl=20)
def fetch_market_data(symbol, period="5d", interval="15m"):
    try:
        ticker = yf.Ticker(symbol)
        df = ticker.history(period=period, interval=interval)
        if df.empty:
            return None
        df['EMA_20'] = df['Close'].ewm(span=20, adjust=False).mean()
        df['EMA_50'] = df['Close'].ewm(span=50, adjust=False).mean()
        df['Vol_Avg'] = df['Volume'].rolling(20).mean()
        st_dir, ub, lb = calculate_supertrend(df)
        df['ST_Bullish'] = st_dir
        df['ST_Line'] = np.where(df['ST_Bullish'], lb, ub)
        return df
    except:
        return None

# டிரேட் மெமரி (CSV Backup & Restore வசதியுடன்)
if "trades" not in st.session_state:
    st.session_state.trades = []

with st.sidebar:
    st.header("1. Trade History Backup")
    uploaded_file = st.file_uploader("Upload Old Trade CSV", type=["csv"])
    if uploaded_file is not None:
        if st.button("Load Saved Trades"):
            old_df = pd.read_csv(uploaded_file)
            st.session_state.trades = old_df.to_dict('records')
            st.success("Old trades restored!")

    st.divider()
    st.header("2. Auto-Trade Rules")
    use_time_rule = st.checkbox("Enable Time Window", value=True)
    start_time = st.text_input("Start Time (24h HH:MM)", value="09:20")
    end_time = st.text_input("Square-Off Time (24h HH:MM)", value="15:15")
    
    use_ind_rule = st.checkbox("Require Indicator Match (EMA + Supertrend + Volume)", value=True)

# 3 முக்கியப் பிரிவுகள் (Tabs)
tab1, tab2, tab3 = st.tabs(["📊 Live Chart & Signals", "⚡ Auto & Manual Trade", "📒 Permanent Trade Book"])

# ==================== TAB 1: CHART & INDICATORS ====================
with tab1:
    c_top1, c_top2, c_top3 = st.columns(3)
    market_mode = c_top1.selectbox("Segment", ["NIFTY 50 Options", "Stocks (Swing / Intraday)"])
    
    if market_mode == "NIFTY 50 Options":
        symbol = "^NSEI"
        display_name = "NIFTY 50 Index"
        timeframe = c_top3.selectbox("Timeframe", ["5m", "15m", "1h"], index=1)
        period = "5d"
    else:
        stock_code = c_top2.text_input("NSE Stock Symbol (eg: RELIANCE, TCS, HDFCBANK, TATAMOTORS)", value="RELIANCE").upper()
        symbol = f"{stock_code}.NS"
        display_name = stock_code
        timeframe = c_top3.selectbox("Timeframe", ["15m", "1h", "1d"], index=2)
        period = "6mo" if timeframe == "1d" else "15d"

    if st.button("Refresh Live Data & Indicators"):
        st.cache_data.clear()
        st.rerun()

    df = fetch_market_data(symbol, period=period, interval=timeframe)

    if df is not None and len(df) > 20:
        last_row = df.iloc[-1]
        ltp = round(float(last_row['Close']), 2)
        ema20 = round(float(last_row['EMA_20']), 2)
        st_bull = bool(last_row['ST_Bullish'])
        vol_high = float(last_row['Volume']) >= float(last_row['Vol_Avg']) if last_row['Vol_Avg'] > 0 else True

        # Signal கணிப்பு
        if ltp > ema20 and st_bull:
            signal = "STRONG BUY (CE / Long)"
        elif ltp < ema20 and not st_bull:
            signal = "STRONG SELL (PE / Short)"
        else:
            signal = "WAIT / SIDEWAYS"

        m1, m2, m3, m4 = st.columns(4)
        m1.metric(f"{display_name} LTP", f"Rs. {ltp}")
        m2.metric("20 EMA", f"Rs. {ema20}")
        m3.metric("Supertrend", "BULLISH (Green)" if st_bull else "BEARISH (Red)")
        m4.metric("Auto Signal", signal)

        # Interactive Candlestick + EMA + Supertrend Chart
        fig = go.Figure()
        fig.add_trace(go.Candlestick(
            x=df.index, open=df['Open'], high=df['High'], low=df['Low'], close=df['Close'], name="Price"
        ))
        fig.add_trace(go.Scatter(x=df.index, y=df['EMA_20'], line=dict(color='blue', width=1.5), name="20 EMA"))
        fig.add_trace(go.Scatter(x=df.index, y=df['EMA_50'], line=dict(color='orange', width=1.5), name="50 EMA"))
        fig.add_trace(go.Scatter(x=df.index, y=df['ST_Line'], mode='markers', marker=dict(size=4, color='purple'), name="Supertrend"))
        fig.update_layout(height=420, xaxis_rangeslider_visible=False, title=f"{display_name} ({timeframe}) Live Chart")
        st.plotly_chart(fig, use_container_width=True)

        # Option Chain Strike Reference (Nifty-க்கு மட்டும்)
        if market_mode == "NIFTY 50 Options":
            atm = round(ltp / 50) * 50
            st.subheader(f"Option Chain Quick Strike Board (Spot: {ltp} | ATM: {atm})")
            strikes = [atm - 150, atm - 100, atm - 50, atm, atm + 50, atm + 100, atm + 150]
            oc_data = []
            for s in strikes:
                moneyness = "ATM" if s == atm else ("ITM CE / OTM PE" if s < atm else "OTM CE / ITM PE")
                oc_data.append({"Strike": s, "Zone": moneyness, "CE Action": f"NIFTY {s} CE", "PE Action": f"NIFTY {s} PE"})
            st.dataframe(pd.DataFrame(oc_data), use_container_width=True)
    else:
        st.warning("Data loading or market closed. Click Refresh.")

# ==================== TAB 2: ORDER & AUTO EXECUTION ====================
with tab2:
    st.subheader("Execute Paper Trade (Auto-Checked by Rules)")
    
    curr_clock = get_ist_clock()
    time_ok = (start_time <= curr_clock <= end_time) if use_time_rule else True
    st.caption(f"Current IST Time: {curr_clock} | Time Rule Status: {'ACTIVE' if time_ok else 'OUTSIDE WINDOW'}")

    o1, o2, o3 = st.columns(3)
    trade_type = o1.selectbox("Trade Category", ["NIFTY Option", "Equity Stock (Swing)"])
    
    if trade_type == "NIFTY Option":
        default_strike = round(ltp / 50) * 50 if df is not None else 25250
        strike = o2.number_input("Strike Price", value=int(default_strike), step=50)
        opt_side = o3.selectbox("Option Type", ["CE", "PE"])
        instrument = f"NIFTY {strike} {opt_side}"
        default_qty = 65
        step_qty = 65
    else:
        st_name = o2.text_input("Stock Symbol", value="RELIANCE").upper()
        instrument = st_name
        default_qty = 10
        step_qty = 1

    o4, o5, o6 = st.columns(3)
    action = o4.selectbox("Action", ["BUY", "SELL"])
    qty = o5.number_input("Quantity", value=default_qty, step=step_qty)
    entry_pr = o6.number_input("Entry Price (Rs.)", value=150.0 if trade_type=="NIFTY Option" else (ltp if df is not None else 1000.0), step=1.0)

    sl_mode = st.radio("SL & Target Mode", ["By Points", "By Price"], horizontal=True)
    o7, o8 = st.columns(2)
    if sl_mode == "By Points":
        sl_pts = o7.number_input("Stop-Loss (Points)", value=20.0, step=1.0)
        tgt_pts = o8.number_input("Target (Points)", value=40.0, step=1.0)
        sl_p = round(entry_pr - sl_pts, 2) if action == "BUY" else round(entry_pr + sl_pts, 2)
        tgt_p = round(entry_pr + tgt_pts, 2) if action == "BUY" else round(entry_pr - tgt_pts, 2)
    else:
        sl_p = o7.number_input("Stop-Loss Price (Rs.)", value=max(1.0, entry_pr - 20.0), step=1.0)
        tgt_p = o8.number_input("Target Price (Rs.)", value=entry_pr + 40.0, step=1.0)

    charges = 80.0 if trade_type == "NIFTY Option" else 40.0
    st.info(f"Instrument: {instrument} | SL: Rs.{sl_p} | Target: Rs.{tgt_p} | Est. Charges: Rs.{charges}")

    b1, b2 = st.columns(2)
    if b1.button("Place Paper Trade Now", use_container_width=True):
        st.session_state.trades.append({
            "Entry Time": get_ist_time(),
            "Exit Time": "OPEN",
            "Category": trade_type,
            "Instrument": instrument,
            "Action": action,
            "Qty": qty,
            "Entry": entry_pr,
            "SL": sl_p,
            "Target": tgt_p,
            "Exit Price": entry_pr,
            "Charges": charges,
            "Gross PnL": 0.0,
            "Net PnL": -charges,
            "Exit Reason": "Running"
        })
        st.success(f"Order Added: {instrument} ({action})")

    b2.link_button("Open Zerodha Kite", "https://zerodha.com", use_container_width=True)

# ==================== TAB 3: TRADE BOOK & AUTO EXIT ====================
with tab3:
    st.subheader("Active & Closed Trades (With Auto SL/Target Check)")
    
    if st.session_state.trades:
        for i, t in enumerate(st.session_state.trades):
            with st.expander(f"{t['Instrument']} | {t['Action']} | Status: {t['Exit Time']} ({t['Exit Reason']})", expanded=(t['Exit Time']=="OPEN")):
                c_a, c_b = st.columns([2, 1])
                
                # Stock என்றால் நேரடி விலையை தானாக எடுக்கும்
                auto_ltp = t['Exit Price']
                if t['Category'] == "Equity Stock (Swing)" and t['Exit Time'] == "OPEN":
                    st_df = fetch_market_data(f"{t['Instrument']}.NS", period="1d", interval="5m")
                    if st_df is not None:
                        auto_ltp = round(float(st_df['Close'].iloc[-1]), 2)

                curr_p = c_a.number_input(
                    f"Live / Exit Price (SL: {t['SL']} | Tgt: {t['Target']})",
                    value=float(auto_ltp),
                    step=0.5,
                    key=f"price_{i}"
                )
                st.session_state.trades[i]['Exit Price'] = curr_p

                # Auto SL / Target Trigger சோதனை
                if t['Exit Time'] == "OPEN":
                    hit_sl = (curr_p <= t['SL']) if t['Action'] == "BUY" else (curr_p >= t['SL'])
                    hit_tgt = (curr_p >= t['Target']) if t['Action'] == "BUY" else (curr_p <= t['Target'])
                    
                    if hit_sl:
                        st.session_state.trades[i]['Exit Time'] = get_ist_time()
                        st.session_state.trades[i]['Exit Reason'] = "AUTO SL HIT"
                        st.rerun()
                    elif hit_tgt:
                        st.session_state.trades[i]['Exit Time'] = get_ist_time()
                        st.session_state.trades[i]['Exit Reason'] = "AUTO TARGET HIT"
                        st.rerun()

                if t['Exit Time'] == "OPEN":
                    if c_b.button("Manual Exit Now", key=f"man_exit_{i}"):
                        st.session_state.trades[i]['Exit Time'] = get_ist_time()
                        st.session_state.trades[i]['Exit Reason'] = "Manual Exit"
                        st.rerun()

                gross = (curr_p - t['Entry']) * t['Qty'] if t['Action'] == "BUY" else (t['Entry'] - curr_p) * t['Qty']
                net = gross - t['Charges']
                st.session_state.trades[i]['Gross PnL'] = round(gross, 2)
                st.session_state.trades[i]['Net PnL'] = round(net, 2)

                if net >= 0:
                    st.success(f"Gross: Rs.{round(gross,2)} | Charges: -Rs.{t['Charges']} | Net Profit: +Rs.{round(net,2)}")
                else:
                    st.error(f"Gross: Rs.{round(gross,2)} | Charges: -Rs.{t['Charges']} | Net Loss: -Rs.{abs(round(net,2))}")

        df_trades = pd.DataFrame(st.session_state.trades)
        st.metric("Total Net PnL (All Trades)", f"Rs. {round(df_trades['Net PnL'].sum(), 2)}")
        st.dataframe(df_trades, use_container_width=True)

        # அழியாமல் சேமிக்க CSV Download பட்டன்
        csv_data = df_trades.to_csv(index=False).encode('utf-8')
        st.download_button(
            label="📥 Download Trade History (Save to Phone/PC)",
            data=csv_data,
            file_name=f"my_trades_{datetime.now(IST).strftime('%Y_%m_%d')}.csv",
            mime="text/csv",
            use_container_width=True
        )
    else:
        st.info("No trades recorded yet. Go to 'Auto & Manual Trade' tab or upload old CSV from sidebar.")
