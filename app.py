import streamlit as st
import yfinance as yf
import pandas as pd
import numpy as np
import requests
from datetime import datetime
import pytz
import os

st.set_page_config(page_title="NIFTY Algo & Manual Pro v5", layout="wide")

IST = pytz.timezone('Asia/Kolkata')

def get_ist_now():
    return datetime.now(IST)

# ==================== LOGIN / LOGOUT SYSTEM ====================
if "authenticated" not in st.session_state:
    st.session_state.authenticated = False

app_pwd = st.secrets.get("APP_PASSWORD", "1234")

if not st.session_state.authenticated:
    st.title("🔒 NIFTY Options Pro - Secure Login")
    col_l1, col_l2, col_l3 = st.columns([1, 2, 1])
    with col_l2:
        pwd_input = st.text_input("Enter App Password", type="password")
        if st.button("Login", type="primary", use_container_width=True):
            if pwd_input == app_pwd:
                st.session_state.authenticated = True
                st.rerun()
            else:
                st.error("Incorrect Password! Try again.")
    st.stop()

# ==================== HEADER & LOGOUT ====================
h_col1, h_col2 = st.columns([5, 1])
h_col1.title("NIFTY Options Pro v5: Auto Algo + Manual + TSL")
if h_col2.button("🚪 Logout", use_container_width=True):
    st.session_state.authenticated = False
    st.rerun()

# ==================== AUTO-SAVE PERSISTENT STORAGE ====================
CSV_DB_FILE = "permanent_trades_db.csv"

def load_trades():
    if os.path.exists(CSV_DB_FILE):
        try:
            return pd.read_csv(CSV_DB_FILE).to_dict('records')
        except:
            return []
    return []

def save_trades(trades_list):
    if trades_list:
        pd.DataFrame(trades_list).to_csv(CSV_DB_FILE, index=False)

if "trades" not in st.session_state:
    st.session_state.trades = load_trades()
if "auto_running" not in st.session_state:
    st.session_state.auto_running = False

# ==================== LIVE OPTION CHAIN & ESTIMATOR ====================
@st.cache_data(ttl=15)
def get_live_option_ltp(strike, opt_type, spot_price):
    # 1. NSE நேரடி Option Chain-இல் இருந்து LTP எடுக்க முயற்சிக்கும்
    try:
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
            "Accept-Language": "en-US,en;q=0.9"
        }
        session = requests.Session()
        session.get("https://nseindia.com", headers=headers, timeout=4)
        res = session.get("https://nseindia.com", headers=headers, timeout=4).json()
        for item in res['records']['data']:
            if item.get('strikePrice') == int(strike) and opt_type in item:
                ltp = float(item[opt_type]['lastPrice'])
                if ltp > 0:
                    return round(ltp, 2), "NSE Live"
    except:
        pass

    # 2. NSE கிடைக்காத நேரத்தில் (விடுமுறை/தாமதம்) Spot அடிப்படையில் துல்லியமான Option LTP கணிப்பு
    intrinsic = max(0.0, spot_price - strike) if opt_type == "CE" else max(0.0, strike - spot_price)
    dist = abs(spot_price - strike)
    time_val = max(15.0, 140.0 * np.exp(-dist / 250.0))
    return round(intrinsic + time_val, 2), "Auto-Est LTP"

# ==================== INDICATORS ENGINE ====================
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
    atr = tr.rol
