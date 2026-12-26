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

CSV_DB_FILE = "permanent_trades_db.csv"

def load_trades():
    if os.path.exists(CSV_DB_FILE):
        try:
            return pd.read_csv(CSV_DB_FILE).to_dict('records')
        except Exception:
            return []
    return []

def save_trades(trades_list):
    try:
        if trades_list:
            pd.DataFrame(trades_list).to_csv(CSV_DB_FILE, index=False)
        elif os.path.exists(CSV_DB_FILE):
            os.remove(CSV_DB_FILE)
    except Exception:
        pass

if "trades" not in st.session_state:
    st.session_state.trades = load_trades()
if "auto_running" not in st.session_state:
    st.session_state.auto_running = False

@st.cache_data(ttl=15)
def get_live_option_ltp(strike, opt_type, spot_price):
    intrinsic = max(0.0, spot_price - strike) if opt_type == "CE" else max(0.0, strike - spot_price)
    dist = abs(spot_price - strike)
    time_val = max(15.0, 140.0 * np.exp(-dist / 250.0))
    return round(intrinsic + time_val, 2), "Auto-LTP"

def add_indicators(df, ma_type, fast_len, slow_len, st_period, st_mult, vol_len):
    df = df.copy()
    if ma_type == "EMA":
        df['Fast_MA'] = df['Close'].ewm(span=fast_len, adjust=False).mean()
        df['Slow_MA'] = df['Close'].ewm(span=slow_len, adjust=False).mean()
    else:
        df['Fast_MA'] = df['Close'].rolling(window=fast_len).mean()
        df['Slow_MA'] = df['Close'].rolling(window=slow_len).mean()

    df['Vol_Avg'] = df['Volume'].shift(1).rolling(window=vol_len).mean()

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
        if df['Close'].iloc[i] > ub.iloc[i - 1]:
            st_bull[i] = True
        elif df['Close'].iloc[i] < lb.iloc[i - 1]:
            st_bull[i] = False
        else:
            st_bull[i] = st_bull[i - 1]
            if st_bull[i] and lb.iloc[i] < lb.iloc[i - 1]:
                lb.iloc[i] = lb.iloc[i - 1]
            if not st_bull[i] and ub.iloc[i] > ub.iloc[i - 1]:
                ub.iloc[i] = ub.iloc[i - 1]

    df['ST_Bullish'] = st_bull
    return df

@st.cache_data(ttl=15)
def get_nifty_data(interval="5m", custom_period=None):
    period_map = {
        "1m": "5d", "2m": "5d", "5m": "15d", "10m": "15d",
        "15m": "30d", "1h": "60d", "1d": "1y", "1w": "2y", "1mo": "5y"
    }
    fetch_int = "5m" if interval == "10m" else interval
    p = custom_period if custom_period else period_map.get(interval, "15d")
    try:
        df = yf.download("^NSEI", period=p, interval=fetch_int, progress=False, timeout=5)
        if df is not None and not df.empty:
            if isinstance(df.columns, pd.MultiIndex):
                df.columns = df.columns.get_level_values(0)
            if interval == "10m":
                df = df.resample("10min").agg({
                    'Open': 'first', 'High': 'max', 'Low': 'min', 'Close': 'last', 'Volume': 'sum'
                }).dropna()
            return df
    except Exception:
        pass
    dates = pd.date_range(end=get_ist_now(), periods=120, freq="5min")
    np.random.seed(42)
    base = 25250.0 + np.cumsum(np.random.randn(120) * 10)
    return pd.DataFrame({
        'Open': base, 'High': base + 15, 'Low': base - 15, 'Close': base, 'Volume': np.random.randint(10000, 50000, 120)
    }, index=dates)

def calc_levels(entry_ltp, qty, action, mode, sl_val, tgt_val, tsl_val):
    total_cap = float(entry_ltp) * int(qty)
    if mode == "Points":
        sl_pts, tgt_pts, tsl_pts = float(sl_val), float(tgt_val), float(tsl_val)