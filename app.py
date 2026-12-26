import streamlit as st
import yfinance as yf
import pandas as pd
import numpy as np
from datetime import datetime
import pytz
import time

st.set_page_config(page_title="Algo Trigger & Backtest Engine", layout="wide")
st.title("NIFTY Options Algo Trigger & Backtest Engine")

IST = pytz.timezone('Asia/Kolkata')

def get_ist_now():
    return datetime.now(IST)

def get_ist_str():
    return get_ist_now().strftime("%Y-%m-%d %I:%M:%S %p")

# Indicators கணக்கிடும் பகுதி (EMA/SMA + Supertrend + Volume)
def add_indicators(df, ma_type, fast_len, slow_len, st_period, st_mult, vol_len):
    df = df.copy()
    if ma_type == "EMA":
        df['Fast_MA'] = df['Close'].ewm(span=fast_len, adjust=False).mean()
        df['Slow_MA'] = df['Close'].ewm(span=slow_len, adjust=False).mean()
    else:
        df['Fast_MA'] = df['Close'].rolling(window=fast_len).mean()
        df['Slow_MA'] = df['Close'].rolling(window=slow_len).mean()

    df['Vol_Avg'] = df['Volume'].rolling(window=vol_len).mean()

    # Supertrend
    hl2 = (df['High'] + df['Low']) / 2
    tr1 = df['High'] - df['Low']
    tr2 = abs(df['High'] - df['Close'].shift(1))
    tr3 = abs(df['Low'] - df['Close'].shift(1))
    tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
    atr = tr.rolling(st_period).mean()

    ub = hl2 + (st_mult * atr)
    lb = hl2 - (st_mult * atr)
    st_bull = [True] * len(df)

    for i in range(1, len(df)):
        if df['Close'].iloc[i] > ub.iloc[i-1]:
            st_bull[i] = True
        elif df['Close'].iloc[i] < lb.iloc[i-1]:
            st_bull[i] = False
        else:
            st_bull[i] = st_bull[i-1]
            if st_bull[i] and lb.iloc[i] < lb.iloc[i-1]:
                lb.iloc[i] = lb.iloc[i-1]
            if not st_bull[i] and ub.iloc[i] > ub.iloc[i-1]:
                ub.iloc[i] = ub.iloc[i-1]

    df['ST_Bullish'] = st_bull
    return df

@st.cache_data(ttl=15)
def get_nifty_data(period="5d", interval="5m"):
    try:
        ticker = yf.Ticker("^NSEI")
        df = ticker.history(period=period, interval=interval)
        return df if not df.empty else None
    except:
        return None

if "trades" not in st.session_state:
    st.session_state.trades = []
if "auto_armed" not in st.session_state:
    st.session_state.auto_armed = False

# ==================== SIDEBAR: CUSTOM STRATEGY BUILDER ====================
with st.sidebar:
    st.header("1. Custom Indicator Rules")
    timeframe = st.selectbox("Candle Timeframe", ["5m", "15m", "1h"], index=0)
    
    use_ma = st.checkbox("Use Moving Average Crossover", value=True)
    ma_type = st.radio("MA Type", ["EMA", "SMA"], horizontal=True)
    c_ma1, c_ma2 = st.columns(2)
    fast_len = c_ma1.number_input("Fast MA (eg: 20, 21)", min_value=2, max_value=200, value=20)
    slow_len = c_ma2.number_input("Slow MA (eg: 30, 50)", min_value=5, max_value=300, value=50)

    use_st = st.checkbox("Use Supertrend Filter", value=True)
    c_st1, c_st2 = st.columns(2)
    st_period = c_st1.number_input("ST Period", min_value=2, max_value=50, value=10)
    st_mult = c_st2.number_input("ST Multiplier", min_value=1.0, max_value=10.0, value=3.0, step=0.5)

    use_vol = st.checkbox("Use Volume Filter", value=False)
    vol_mult = st.number_input("Min Volume (x Avg)", min_value=0.5, max_value=5.0, value=1.2, step=0.1)

    st.divider()
    st.header("2. Option & Risk Settings")
    strike_choice = st.selectbox("Strike Selection", ["ATM", "ITM (1 Strike Deep)", "ITM (2 Strikes Deep)", "OTM (1 Strike)"])
    lots = st.number_input("Lots (1 Lot = 65 Qty)", min_value=1, max_value=50, value=1)
    qty = lots * 65
    sl_pts = st.number_input("Stop-Loss (Option Points)", min_value=5.0, max_value=200.0, value=20.0, step=1.0)
    tgt_pts = st.number_input("Target (Option Points)", min_value=5.0, max_value=500.0, value=40.0, step=1.0)
    
    st.divider()
    st.header("3. Time Window (IST)")
    entry_start = st.text_input("Allow Entry After (HH:MM)", value="09:20")
    auto_exit_time = st.text_input("Auto Square-Off Time (HH:MM)", value="15:15")

# ==================== MAIN TABS ====================
tab1, tab2, tab3 = st.tabs(["⚡ Pre-Market Auto Trigger", "⏪ Historical Backtest", "📒 Auto-Saved Trade Book"])

# -------------------- TAB 1: AUTO TRIGGER --------------------
with tab1:
    st.subheader("Live Condition Monitor & Auto-Order Trigger")
    
    col_t1, col_t2, col_t3 = st.columns(3)
    if col_t1.button("ARM AUTO-TRIGGER (Start)", type="primary", use_container_width=True):
        st.session_state.auto_armed = True
    if col_t2.button("DISARM (Stop)", use_container_width=True):
        st.session_state.auto_armed = False
    auto_scan = col_t3.checkbox("Auto-Scan every 30 sec", value=False)

    st.info(f"Trigger Status: {'🟢 ARMED & WATCHING MARKET' if st.session_state.auto_armed else '🔴 DISARMED (Setup Mode)'} | Current IST: {get_ist_now().strftime('%H:%M:%S')}")

    raw_df = get_nifty_data(period="5d", interval=timeframe)
    if raw_df is not None and len(raw_df) > slow_len + 5:
        df = add_indicators(raw_df, ma_type, fast_len, slow_len, st_period, st_mult, 20)
        curr = df.iloc[-1]
        prev = df.iloc[-2]

        spot = round(float(curr['Close']), 2)
        atm = round(spot / 50) * 50

        # Strike கணக்கீடு
        def get_selected_strike(opt_type):
            if strike_choice == "ATM":
                return atm
            elif strike_choice == "ITM (1 Strike Deep)":
                return atm - 50 if opt_type == "CE" else atm + 50
            elif strike_choice == "ITM (2 Strikes Deep)":
                return atm - 100 if opt_type == "CE" else atm + 100
            else:
                return atm + 50 if opt_type == "CE" else atm - 50

        # Crossover & Condition Logic
        bull_cross = (prev['Fast_MA'] <= prev['Slow_MA']) and (curr['Fast_MA'] > curr['Slow_MA'])
        bear_cross = (prev['Fast_MA'] >= prev['Slow_MA']) and (curr['Fast_MA'] < curr['Slow_MA'])
        
        bull_trend = curr['Fast_MA'] > curr['Slow_MA']
        bear_trend = curr['Fast_MA'] < curr['Slow_MA']

        st_ok_bull = curr['ST_Bullish'] if use_st else True
        st_ok_bear = (not curr['ST_Bullish']) if use_st else True
        vol_ok = (curr['Volume'] >= curr['Vol_Avg'] * vol_mult) if (use_vol and curr['Vol_Avg'] > 0) else True

        m1, m2, m3, m4 = st.columns(4)
        m1.metric("NIFTY Spot", f"{spot}")
        m2.metric(f"Fast {ma_type} ({fast_len})", f"{round(curr['Fast_MA'], 2)}")
        m3.metric(f"Slow {ma_type} ({slow_len})", f"{round(curr['Slow_MA'], 2)}")
        m4.metric("Supertrend", "BULLISH" if curr['ST_Bullish'] else "BEARISH")

        # Trigger Execution Check
        now_hhmm = get_ist_now().strftime("%H:%M")
        in_time = (entry_start <= now_hhmm <= auto_exit_time)
        open_trades = [t for t in st.session_state.trades if t['Status'] == "OPEN"]

        if st.session_state.auto_armed and in_time and len(open_trades) == 0:
            ce_trigger = (bull_cross if use_ma else bull_trend) and st_ok_bull and vol_ok
            pe_trigger = (bear_cross if use_ma else bear_trend) and st_ok_bear and vol_ok

            if ce_trigger or pe_trigger:
                side = "CE" if ce_trigger else "PE"
                chosen_strike = get_selected_strike(side)
                est_prem = 150.0
                st.session_state.trades.append({
                    "Date": get_ist_now().strftime("%Y-%m-%d"),
                    "Entry Time": get_ist_now().strftime("%I:%M:%S %p"),
                    "Exit Time": "-",
                    "Instrument": f"NIFTY {chosen_strike} {side}",
                    "Action": "BUY",
                    "Qty": qty,
                    "Spot Entry": spot,
                    "Entry Prem": est_prem,
                    "SL Prem": est_prem - sl_pts,
                    "Target Prem": est_prem + tgt_pts,
                    "Exit Prem": est_prem,
                    "Charges": 80.0,
                    "Net PnL": -80.0,
                    "Status": "OPEN",
                    "Reason": f"Auto {side} Trigger ({ma_type} {fast_len}/{slow_len})"
                })
                st.success(f"🚀 AUTO TRIGGER FIRED: BUY NIFTY {chosen_strike} {side} at Spot {spot}!")

        st.divider()
        c_man1, c_man2, c_man3 = st.columns(3)
        if c_man1.button("Test CE Trigger Now (Simulated)", use_container_width=True):
            s = get_selected_strike("CE")
            st.session_state.trades.append({
                "Date": get_ist_now().strftime("%Y-%m-%d"),
                "Entry Time": get_ist_now().strftime("%I:%M:%S %p"),
                "Exit Time": "-",
                "Instrument": f"NIFTY {s} CE",
                "Action": "BUY",
                "Qty": qty,
                "Spot Entry": spot,
                "Entry Prem": 150.0,
                "SL Prem": 150.0 - sl_pts,
                "Target Prem": 150.0 + tgt_pts,
                "Exit Prem": 150.0,
                "Charges": 80.0,
                "Net PnL": -80.0,
                "Status": "OPEN",
                "Reason": "Test CE Trigger"
            })
            st.rerun()

        if c_man2.button("Test PE Trigger Now (Simulated)", use_container_width=True):
            s = get_selected_strike("PE")
            st.session_state.trades.append({
                "Date": get_ist_now().strftime("%Y-%m-%d"),
                "Entry Time": get_ist_now().strftime("%I:%M:%S %p"),
                "Exit Time": "-",
                "Instrument": f"NIFTY {s} PE",
                "Action": "BUY",
                "Qty": qty,
                "Spot Entry": spot,
                "Entry Prem": 150.0,
                "SL Prem": 150.0 - sl_pts,
                "Target Prem": 150.0 + tgt_pts,
                "Exit Prem": 150.0,
                "Charges": 80.0,
                "Net PnL": -80.0,
                "Status": "OPEN",
                "Reason": "Test PE Trigger"
            })
            st.rerun()

        c_man3.link_button("Open Zerodha Kite App", "https://zerodha.com", use_container_width=True)

    if auto_scan:
        time.sleep(30)
        st.cache_data.clear()
        st.rerun()

# -------------------- TAB 2: HISTORICAL BACKTEST --------------------
with tab2:
    st.subheader("Backtest Your Custom Rules on Historical NIFTY Data")
    bt_days = st.selectbox("Select Historical Period", ["5d", "15d", "30d", "60d"], index=2)
    
    if st.button("Run Backtest Now", type="primary"):
        bt_raw = get_nifty_data(period=bt_days, interval=timeframe)
        if bt_raw is not None and len(bt_raw) > slow_len + 5:
            bt_df = add_indicators(bt_raw, ma_type, fast_len, slow_len, st_period, st_mult, 20)
            bt_results = []
            in_pos = False
            pos_type = ""
            entry_spot = 0.0
            entry_dt = ""

            for i in range(slow_len + 1, len(bt_df)):
                row = bt_df.iloc[i]
                prev_row = bt_df.iloc[i-1]
                dt_str = str(bt_df.index[i])[:16]
                
                bull_x = (prev_row['Fast_MA'] <= prev_row['Slow_MA']) and (row['Fast_MA'] > row['Slow_MA'])
                bear_x = (prev_row['Fast_MA'] >= prev_row['Slow_MA']) and (row['Fast_MA'] < row['Slow_MA'])
                st_b = row['ST_Bullish'] if use_st else True
                st_s = (not row['ST_Bullish']) if use_st else True

                if not in_pos:
                    if bull_x and st_b:
                        in_pos = True
                        pos_type = "BUY CE"
                        entry_spot = row['Close']
                        entry_dt = dt_str
                    elif bear_x and st_s:
                        in_pos = True
                        pos_type = "BUY PE"
                        entry_spot = row['Close']
                        entry_dt = dt_str
                else:
                    # Opposite cross அல்லது SL/Target அடிப்படையில் Exit கணக்கீடு (Spot Move * 0.5 Delta)
                    spot_diff = (row['Close'] - entry_spot) if pos_type == "BUY CE" else (entry_spot - row['Close'])
                    est_opt_pts = spot_diff * 0.5
                    
                    exit_reason = ""
                    if est_opt_pts <= -sl_pts:
                        est_opt_pts = -sl_pts
                        exit_reason = "SL Hit"
                    elif est_opt_pts >= tgt_pts:
                        est_opt_pts = tgt_pts
                        exit_reason = "Target Hit"
                    elif (pos_type == "BUY CE" and bear_x) or (pos_type == "BUY PE" and bull_x):
                        exit_reason = "Reverse Cross"

                    if exit_reason:
                        net_rs = round((est_opt_pts * qty) - 80.0, 2)
                        bt_results.append({
                            "Entry Time": entry_dt,
                            "Exit Time": dt_str,
                            "Signal": pos_type,
                            "Spot Entry": round(entry_spot, 1),
                            "Spot Exit": round(row['Close'], 1),
                            "Est Opt Pts": round(est_opt_pts, 1),
                            "Net PnL (After Rs.80)": net_rs,
                            "Exit Reason": exit_reason
                        })
                        in_pos = False

            if bt_results:
                res_df = pd.DataFrame(bt_results)
                wins = len(res_df[res_df['Net PnL (After Rs.80)'] > 0])
                total = len(res_df)
                win_rate = round((wins / total) * 100, 1)
                net_profit = round(res_df['Net PnL (After Rs.80)'].sum(), 2)

                b_m1, b_m2, b_m3 = st.columns(3)
                b_m1.metric("Total Signals Found", f"{total}")
                b_m2.metric("Win Rate", f"{win_rate}%")
                b_m3.metric("Net Backtest PnL", f"Rs. {net_profit}")
                st.dataframe(res_df, use_container_width=True)
            else:
                st.warning("No crossover signals matched in this period. Try changing MA lengths or turning off Supertrend filter.")

# -------------------- TAB 3: AUTO-SAVE TRADE BOOK --------------------
with tab3:
    st.subheader("Permanent Trade Book & Auto-Save Sync")
    
    # பழைய CSV-ஐ மீண்டும் ஏற்றும் வசதி
    up_csv = st.file_uploader("Restore Previous Trade History (CSV)", type=["csv"])
    if up_csv is not None and st.button("Load History"):
        st.session_state.trades = pd.read_csv(up_csv).to_dict('records')
        st.success("History Loaded!")

    if st.session_state.trades:
        for i, t in enumerate(st.session_state.trades):
            if t['Status'] == "OPEN":
                with st.expander(f"OPEN: {t['Instrument']} | Entry: {t['Entry Prem']} | SL: {t['SL Prem']} | Tgt: {t['Target Prem']}", expanded=True):
                    c_p1, c_p2 = st.columns([2, 1])
                    new_prem = c_p1.number_input("Update Current Option Premium (Rs.)", value=float(t['Exit Prem']), step=1.0, key=f"prem_{i}")
                    st.session_state.trades[i]['Exit Prem'] = new_prem
                    
                    # Auto SL / Target / Time Square-off Check
                    now_hm = get_ist_now().strftime("%H:%M")
                    if new_prem <= t['SL Prem']:
                        st.session_state.trades[i]['Status'] = "CLOSED"
                        st.session_state.trades[i]['Exit Time'] = get_ist_now().strftime("%I:%M:%S %p")
                        st.session_state.trades[i]['Reason'] = "AUTO SL HIT"
                        st.rerun()
                    elif new_prem >= t['Target Prem']:
                        st.session_state.trades[i]['Status'] = "CLOSED"
                        st.session_state.trades[i]['Exit Time'] = get_ist_now().strftime("%I:%M:%S %p")
                        st.session_state.trades[i]['Reason'] = "AUTO TARGET HIT"
                        st.rerun()
                    elif now_hm >= auto_exit_time:
                        st.session_state.trades[i]['Status'] = "CLOSED"
                        st.session_state.trades[i]['Exit Time'] = get_ist_now().strftime("%I:%M:%S %p")
                        st.session_state.trades[i]['Reason'] = "AUTO TIME EXIT"
                        st.rerun()

                    if c_p2.button("Exit Trade Now", key=f"exit_btn_{i}"):
                        st.session_state.trades[i]['Status'] = "CLOSED"
                        st.session_state.trades[i]['Exit Time'] = get_ist_now().strftime("%I:%M:%S %p")
                        st.session_state.trades[i]['Reason'] = "Manual Exit"
                        st.rerun()

                    pnl = ((new_prem - t['Entry Prem']) * t['Qty']) - 80.0
                    st.session_state.trades[i]['Net PnL'] = round(pnl, 2)

        t_df = pd.DataFrame(st.session_state.trades)
        st.metric("Total Net PnL (After Rs.80/trade)", f"Rs. {round(t_df['Net PnL'].sum(), 2)}")
        st.dataframe(t_df, use_container_width=True)

        # அழியாமல் சேமிக்க CSV Download
        csv_bytes = t_df.to_csv(index=False).encode('utf-8')
        st.download_button(
            label="💾 Save / Download All Trades (CSV)",
            data=csv_bytes,
            file_name=f"nifty_algo_trades_{get_ist_now().strftime('%Y%m%d')}.csv",
            mime="text/csv",
            use_container_width=True
        )
    else:
        st.info("No trades yet. Arm the Auto-Trigger in Tab 1 or click 'Test CE/PE Trigger' to see how it works.")
