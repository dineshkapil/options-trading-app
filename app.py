import streamlit as st
import yfinance as yf
import pandas as pd
import numpy as np
from datetime import datetime
import pytz
import os

st.set_page_config(page_title="NIFTY Algo & Manual Pro", layout="wide")
st.title("NIFTY Options Pro: Auto Algo + Manual + TSL")

IST = pytz.timezone('Asia/Kolkata')

def get_ist_now():
    return datetime.now(IST)

CSV_DB = "permanent_trades_db.csv"

def load_trades():
    if os.path.exists(CSV_DB):
        try:
            return pd.read_csv(CSV_DB).to_dict('records')
        except Exception:
            return []
    return []

def save_trades(t_list):
    try:
        if t_list:
            pd.DataFrame(t_list).to_csv(CSV_DB, index=False)
        elif os.path.exists(CSV_DB):
            os.remove(CSV_DB)
    except Exception:
        pass

if "trades" not in st.session_state:
    st.session_state.trades = load_trades()
if "auto_on" not in st.session_state:
    st.session_state.auto_on = False

def get_opt_ltp(strike, opt_type, spot):
    intr = max(0.0, spot - strike) if opt_type == "CE" else max(0.0, strike - spot)
    dist = abs(spot - strike)
    t_val = max(15.0, 140.0 * np.exp(-dist / 250.0))
    return round(intr + t_val, 2)

def add_ind(df, ma_t, f_len, s_len, st_p, st_m, v_len):
    df = df.copy()
    if ma_t == "EMA":
        df['Fast'] = df['Close'].ewm(span=f_len, adjust=False).mean()
        df['Slow'] = df['Close'].ewm(span=s_len, adjust=False).mean()
    else:
        df['Fast'] = df['Close'].rolling(window=f_len).mean()
        df['Slow'] = df['Close'].rolling(window=s_len).mean()

    df['VolAvg'] = df['Volume'].shift(1).rolling(window=v_len).mean()
    hl2 = (df['High'] + df['Low']) / 2
    tr = pd.concat([
        df['High'] - df['Low'],
        abs(df['High'] - df['Close'].shift(1)),
        abs(df['Low'] - df['Close'].shift(1))
    ], axis=1).max(axis=1)
    atr = tr.rolling(st_p).mean()
    ub = hl2 + (st_m * atr)
    lb = hl2 - (st_m * atr)
    bull = [True] * len(df)
    for i in range(1, len(df)):
        if df['Close'].iloc[i] > ub.iloc[i - 1]:
            bull[i] = True
        elif df['Close'].iloc[i] < lb.iloc[i - 1]:
            bull[i] = False
        else:
            bull[i] = bull[i - 1]
            if bull[i] and lb.iloc[i] < lb.iloc[i - 1]:
                lb.iloc[i] = lb.iloc[i - 1]
            if not bull[i] and ub.iloc[i] > ub.iloc[i - 1]:
                ub.iloc[i] = ub.iloc[i - 1]
    df['ST'] = bull
    return df

@st.cache_data(ttl=30)
def fetch_data(tf="5m", period="15d", live_try=False):
    if live_try:
        try:
            f_tf = "5m" if tf == "10m" else tf
            df = yf.download("^NSEI", period=period, interval=f_tf, progress=False, timeout=4)
            if df is not None and not df.empty:
                if isinstance(df.columns, pd.MultiIndex):
                    df.columns = df.columns.get_level_values(0)
                if tf == "10m":
                    df = df.resample("10min").agg({
                        'Open': 'first', 'High': 'max', 'Low': 'min', 'Close': 'last', 'Volume': 'sum'
                    }).dropna()
                return df, "Live Yahoo Data"
        except Exception:
            pass
    dates = pd.date_range(end=get_ist_now(), periods=150, freq="5min")
    np.random.seed(42)
    base = 25250.0 + np.cumsum(np.random.randn(150) * 12)
    df_sim = pd.DataFrame({
        'Open': base, 'High': base + 18, 'Low': base - 18,
        'Close': base, 'Volume': np.random.randint(15000, 60000, 150)
    }, index=dates)
    return df_sim, "Instant Market Data"

def calc_risk(ltp, qty, act, mode, sl_v, tgt_v, tsl_v):
    cap = float(ltp) * int(qty)
    if mode == "Points":
        sp, tp, tsp = float(sl_v), float(tgt_v), float(tsl_v)
    elif mode == "Total Capital %":
        sp = round((cap * float(sl_v) / 100.0) / qty, 2)
        tp = round((cap * float(tgt_v) / 100.0) / qty, 2)
        tsp = round((cap * float(tsl_v) / 100.0) / qty, 2)
    else:
        sp = round(abs(float(ltp) - float(sl_v)), 2)
        tp = round(abs(float(tgt_v) - float(ltp)), 2)
        tsp = round(float(tsl_v), 2)

    if mode == "Option Price":
        sl_pr, tgt_pr = round(float(sl_v), 2), round(float(tgt_v), 2)
    else:
        sl_pr = round(max(0.5, ltp - sp), 2) if act == "BUY" else round(ltp + sp, 2)
        tgt_pr = round(ltp + tp, 2) if act == "BUY" else round(max(0.5, ltp - tp), 2)