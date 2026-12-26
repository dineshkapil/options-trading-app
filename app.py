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

# ==================== INSTANT AUTO OPTION LTP ESTIMATOR ====================
@st.cache_data(ttl=15)
def get_live_option_ltp(strike, opt_type, spot_price):
    intrinsic = max(0.0, spot_price - strike) if opt_type == "CE" else max(0.0, strike - spot_price)
    dist = abs(spot_price - strike)
    time_val = max(15.0, 140.0 * np.exp(-dist / 250.0))
    return round(intrinsic + time_val, 2), "Auto-LTP"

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

# ==================== FAST DATA FETCHER WITH 5s TIMEOUT & FALLBACK ====================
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
    except:
        pass
    dates = pd.date_range(end=get_ist_now(), periods=100, freq="5min")
    np.random.seed(42)
    base = 25250.0 + np.cumsum(np.random.randn(100) * 8)
    return pd.DataFrame({
        'Open': base, 'High': base + 12, 'Low': base - 12, 'Close': base, 'Volume': np.random.randint(10000, 50000, 100)
    }, index=dates)

# ==================== CAPITAL % & POINTS & PRICE CALCULATOR ====================
def calc_levels(entry_ltp, qty, action, mode, sl_val, tgt_val, tsl_val):
    total_cap = entry_ltp * qty
    if mode == "Points":
        sl_pts, tgt_pts, tsl_pts = sl_val, tgt_val, tsl_val
    elif mode == "Total Capital %":
        sl_rs = total_cap * (sl_val / 100.0)
        tgt_rs = total_cap * (tgt_val / 100.0)
        tsl_rs = total_cap * (tsl_val / 100.0)
        sl_pts = round(sl_rs / qty, 2)
        tgt_pts = round(tgt_rs / qty, 2)
        tsl_pts = round(tsl_rs / qty, 2)
    else:
        sl_pts = round(abs(entry_ltp - sl_val), 2)
        tgt_pts = round(abs(tgt_val - entry_ltp), 2)
        tsl_pts = round(tsl_val, 2)

    if mode == "Option Price":
        sl_price = round(sl_val, 2)
        tgt_price = round(tgt_val, 2)
    else:
        sl_price = round(max(0.5, entry_ltp - sl_pts), 2) if action == "BUY" else round(entry_ltp + sl_pts, 2)
        tgt_price = round(entry_ltp + tgt_pts, 2) if action == "BUY" else round(max(0.5, entry_ltp - tgt_pts), 2)

    return total_cap, sl_price, tgt_price, sl_pts, tgt_pts, tsl_pts

# ==================== SIDEBAR: AUTO ALGO SETTINGS ====================
with st.sidebar:
    st.header("AUTO-ALGO SETTINGS")
    timeframe = st.selectbox(
        "1. Candle Timeframe",
        ["1m", "2m", "5m", "10m", "15m", "1h", "1d", "1w", "1mo"],
        index=2
    )

    st.subheader("2. Moving Average (Up & Down Cross)")
    use_ma = st.checkbox("Enable MA Crossover Rule", value=True)
    ma_type = st.radio("MA Type", ["EMA", "SMA"], horizontal=True)
    c_m1, c_m2 = st.columns(2)
    fast_len = c_m1.number_input("Fast MA", min_value=2, max_value=200, value=20)
    slow_len = c_m2.number_input("Slow MA", min_value=5, max_value=300, value=50)
    allow_up_cross = st.checkbox("Allow UP Cross (CE Buy)", value=True)
    allow_down_cross = st.checkbox("Allow DOWN Cross (PE Buy)", value=True)

    st.subheader("3. Supertrend Filter")
    use_st = st.checkbox("Enable Supertrend", value=True)
    c_s1, c_s2 = st.columns(2)
    st_period = c_s1.number_input("ST Period", min_value=2, max_value=100, value=10)
    st_mult = c_s2.number_input("ST Multiplier", min_value=0.5, max_value=10.0, value=3.0, step=0.5)

    st.subheader("4. Adaptive Volume Filter")
    use_vol = st.checkbox("Enable Volume Filter", value=False)
    c_v1, c_v2 = st.columns(2)
    vol_period = c_v1.number_input("Prev Candles (1-100)", min_value=1, max_value=100, value=20)
    vol_mult = c_v2.number_input("Min Vol (x Avg)", min_value=0.5, max_value=10.0, value=1.2, step=0.1)

    st.subheader("5. Auto Time Windows (IST)")
    c_t1, c_t2 = st.columns(2)
    entry_from = c_t1.text_input("Auto Entry FROM", value="09:20")
    entry_to = c_t2.text_input("Auto Entry TO", value="14:45")
    c_t3, c_t4 = st.columns(2)
    exit_from = c_t3.text_input("Auto Exit FROM", value="09:20")
    exit_to = c_t4.text_input("Mandatory Square-Off", value="15:15")

# ==================== MAIN TABS ====================
tab1, tab2, tab3, tab4 = st.tabs([
    "1. AUTO ALGO TRADE",
    "2. MANUAL LIVE TRADE",
    "3. HISTORICAL BACKTEST",
    "4. AUTO-SAVED TRADE BOOK"
])

raw_live = get_nifty_data(interval=timeframe)
live_spot = round(float(raw_live['Close'].iloc[-1]), 2) if (raw_live is not None and len(raw_live) > 0) else 25250.0
live_atm = round(live_spot / 50) * 50

# -------------------- TAB 1: AUTO ALGO TRADE --------------------
with tab1:
    st.subheader("Automated Indicator Execution (Auto-LTP + Capital % + Trailing SL)")

    b_start, b_stop, b_scan = st.columns([1.2, 1.2, 1.5])
    if b_start.button("START AUTO-TRADING (ON)", type="primary", use_container_width=True):
        st.session_state.auto_running = True
    if b_stop.button("STOP AUTO-TRADING (OFF)", use_container_width=True):
        st.session_state.auto_running = False
    bg_scan = b_scan.checkbox("Live Background Scan (30s - Non-Blocking)", value=True)

    a1, a2, a3 = st.columns(3)
    strike_list = [
        "ATM",
        "ITM 1 (-50 CE / +50 PE)", "ITM 2 (-100 CE / +100 PE)", "ITM 3 (-150 CE / +150 PE)", "ITM 4 (-200 CE / +200 PE)", "ITM 5 (-250 CE / +250 PE)",
        "OTM 1 (+50 CE / -50 PE)", "OTM 2 (+100 CE / -100 PE)", "OTM 3 (+150 CE / -150 PE)", "OTM 4 (+200 CE / -200 PE)", "OTM 5 (+250 CE / -250 PE)",
        "Custom Strike Price"
    ]
    auto_strike_mode = a1.selectbox("Auto Strike Selection", strike_list)
    custom_auto_strike = a2.number_input("Custom Strike (If selected)", value=int(live_atm), step=50)
    qty_mode = a3.radio("Size Input By", ["Lots (1 Lot = 65)", "Exact Qty"], horizontal=True)

    a4, a5 = st.columns(2)
    if qty_mode == "Lots (1 Lot = 65)":
        auto_lots = a4.number_input("Number of Lots", min_value=1, max_value=100, value=1)
        auto_qty = auto_lots * 65
    else:
        auto_qty = a4.number_input("Total Quantity (Multiple of 65)", min_value=65, max_value=6500, value=65, step=65)

    auto_sl_mode = a5.radio("Auto SL, Target & TSL Mode", ["Total Capital %", "Points", "Option Price"], horizontal=True)

    a6, a7, a8 = st.columns(3)
    if auto_sl_mode == "Total Capital %":
        a_sl_in = a6.number_input("Stop-Loss (% of Total Capital)", min_value=1.0, max_value=100.0, value=10.0, step=1.0)
        a_tgt_in = a7.number_input("Target (% of Total Capital)", min_value=1.0, max_value=500.0, value=25.0, step=1.0)
        a_tsl_in = a8.number_input("Trailing SL Step (% of Capital, 0=Off)", min_value=0.0, max_value=100.0, value=5.0, step=1.0)
    elif auto_sl_mode == "Points":
        a_sl_in = a6.number_input("Stop-Loss (Points)", min_value=1.0, max_value=500.0, value=20.0, step=1.0)
        a_tgt_in = a7.number_input("Target (Points)", min_value=1.0, max_value=1000.0, value=40.0, step=1.0)
        a_tsl_in = a8.number_input("Trailing SL Step (Points, 0=Off)", min_value=0.0, max_value=500.0, value=10.0, step=1.0)
    else:
        a_sl_in = a6.number_input("Stop-Loss Price (Rs.)", min_value=1.0, max_value=5000.0, value=130.0, step=1.0)
        a_tgt_in = a7.number_input("Target Price (Rs.)", min_value=1.0, max_value=5000.0, value=190.0, step=1.0)
        a_tsl_in = a8.number_input("Trailing SL Step (Points, 0=Off)", min_value=0.0, max_value=500.0, value=10.0, step=1.0)

    def resolve_strike(side, atm_val):
        if auto_strike_mode == "Custom Strike Price":
            return int(custom_auto_strike)
        if auto_strike_mode == "ATM":
            return atm_val
        step_num = int(auto_strike_mode.split()[1]) * 50
        if "ITM" in auto_strike_mode:
            return atm_val - step_num if side == "CE" else atm_val + step_num
        else:
            return atm_val + step_num if side == "CE" else atm_val - step_num

    prev_ce_s = resolve_strike("CE", live_atm)
    prev_pe_s = resolve_strike("PE", live_atm)
    ce_ltp_now, src_tag = get_live_option_ltp(prev_ce_s, "CE", live_spot)
    pe_ltp_now, _ = get_live_option_ltp(prev_pe_s, "PE", live_spot)

    cap_ce, sl_p_ce, tgt_p_ce, sl_pt_ce, tgt_pt_ce, tsl_pt_ce = calc_levels(
        ce_ltp_now, auto_qty, "BUY", auto_sl_mode, a_sl_in, a_tgt_in, a_tsl_in
    )
    st.info(
        f"Auto Strike Preview ({src_tag}) -> CE: {prev_ce_s} CE @ Rs.{ce_ltp_now} (Capital: Rs.{round(cap_ce,1)} | SL: Rs.{sl_p_ce} [-{sl_pt_ce}pts] | Tgt: Rs.{tgt_p_ce} [+{tgt_pt_ce}pts] | TSL: {tsl_pt_ce}pts)  ||  PE: {prev_pe_s} PE @ Rs.{pe_ltp_now}"
    )

    @st.fragment(run_every=30 if (st.session_state.auto_running and bg_scan) else None)
    def live_auto_scanner():
        now_ist = get_ist_now()
        now_hm = now_ist.strftime("%H:%M")

        if st.session_state.auto_running:
            st.success(f"AUTO-TRADING IS ACTIVE ({timeframe}) | IST: {now_ist.strftime('%H:%M:%S')}")
        else:
            st.error(f"AUTO-TRADING IS STOPPED | IST: {now_ist.strftime('%H:%M:%S')}")

        raw_df = get_nifty_data(interval=timeframe)
        if raw_df is not None and len(raw_df) > max(slow_len, vol_period) + 2:
            df = add_indicators(raw_df, ma_type, fast_len, slow_len, st_period, st_mult, vol_period)
            curr = df.iloc[-1]
            prev = df.iloc[-2]
            spot = round(float(curr['Close']), 2)
            atm = round(spot / 50) * 50

            up_cross = (prev['Fast_MA'] <= prev['Slow_MA']) and (curr['Fast_MA'] > curr['Slow_MA'])
            down_cross = (prev['Fast_MA'] >= prev['Slow_MA']) and (curr['Fast_MA'] < curr['Slow_MA'])

            m1, m2, m3, m4 = st.columns(4)
            m1.metric("NIFTY Spot", f"{spot} (ATM: {atm})")
            m2.metric(f"{ma_type} {fast_len}/{slow_len}", f"{round(curr['Fast_MA'],1)} / {round(curr['Slow_MA'],1)}")
            m3.metric("Cross Signal", "UP CROSS" if up_cross else ("DOWN CROSS" if down_cross else "Waiting Cross"))
            m4.metric("Supertrend", "BULLISH" if curr['ST_Bullish'] else "BEARISH")

            changed = False
            for idx, tr in enumerate(st.session_state.trades):
                if tr['Status'] == "OPEN" and tr['Mode'] == "AUTO":
                    parts = tr['Instrument'].split()
                    s_val, o_type = int(parts[1]), parts[2]
                    cur_opt_ltp, _ = get_live_option_ltp(s_val, o_type, spot)
                    st.session_state.trades[idx]['Exit LTP'] = cur_opt_ltp

                    tsl_step = float(tr.get('TSL Pts', 0.0))
                    if tsl_step > 0 and cur_opt_ltp > float(tr.get('Highest LTP', tr['Entry LTP'])):
                        st.session_state.trades[idx]['Highest LTP'] = cur_opt_ltp
                        new_sl = round(cur_opt_ltp - float(tr['SL Pts']), 2)
                        if new_sl > float(tr['SL']):
                            st.session_state.trades[idx]['SL'] = new_sl

                    raw_p = (cur_opt_ltp - float(tr['Entry LTP'])) * int(tr['Qty'])
                    st.session_state.trades[idx]['Net PnL'] = round(raw_p - 80.0, 2)

                    if cur_opt_ltp <= float(st.session_state.trades[idx]['SL']):
                        st.session_state.trades[idx]['Status'] = "CLOSED"
                        st.session_state.trades[idx]['Exit Time'] = now_ist.strftime("%I:%M:%S %p")
                        st.session_state.trades[idx]['Reason'] = "AUTO SL / TSL HIT"
                    elif cur_opt_ltp >= float(tr['Target']):
                        st.session_state.trades[idx]['Status'] = "CLOSED"
                        st.session_state.trades[idx]['Exit Time'] = now_ist.strftime("%I:%M:%S %p")
                        st.session_state.trades[idx]['Reason'] = "AUTO TARGET HIT"
                    elif now_hm >= exit_to:
                        st.session_state.trades[idx]['Status'] = "CLOSED"
                        st.session_state.trades[idx]['Exit Time'] = now_ist.strftime("%I:%M:%S %p")
                        st.session_state.trades[idx]['Reason'] = f"Mandatory {exit_to} Exit"
                    changed = True

            open_auto = [t for t in st.session_state.trades if t['Status'] == "OPEN" and t['Mode'] == "AUTO"]
            in_entry_window = (entry_from <= now_hm <= entry_to)
            st_bull_ok = curr['ST_Bullish'] if use_st else True
            st_bear_ok = (not curr['ST_Bullish']) if use_st else True
            vol_ok = (curr['Volume'] >= curr['Vol_Avg'] * vol_mult) if (use_vol and pd.notna(curr['Vol_Avg'])) else True

            if st.session_state.auto_running and in_entry_window and len(open_auto) == 0:
                ce_go = (up_cross and allow_up_cross) if use_ma else allow_up_cross
                pe_go = (down_cross and allow_down_cross) if use_ma else allow_down_cross

                if (ce_go and st_bull_ok and vol_ok) or (pe_go and st_bear_ok and vol_ok):
                    side = "CE" if (ce_go and st_bull_ok) else "PE"
                    chosen_s = resolve_strike(side, atm)
                    auto_entry_ltp, _ = get_live_option_ltp(chosen_s, side, spot)
                    tot_c, sl_p, tgt_p, sl_pt, tgt_pt, tsl_pt = calc_levels(
                        auto_entry_ltp, auto_qty, "BUY", auto_sl_mode, a_sl_in, a_tgt_in, a_tsl_in
                    )
                    st.session_state.trades.append({
                        "Date": now_ist.strftime("%Y-%m-%d"),
                        "Entry Time": now_ist.strftime("%I:%M:%S %p"),
                        "Exit Time": "-",
                        "Mode": "AUTO",
                        "Instrument": f"NIFTY {chosen_s} {side}",
                        "Action": "BUY",
                        "Qty": auto_qty,
                        "Capital": round(tot_c, 2),
                        "Entry LTP": auto_entry_ltp,
                        "Highest LTP": auto_entry_ltp,
                        "SL": sl_p,
                        "Target": tgt_p,
                        "SL Pts": sl_pt,
                        "TSL Pts": tsl_pt,
                        "Exit LTP": auto_entry_ltp,
                        "Charges": 80.0,
                        "Net PnL": -80.0,
                        "Status": "OPEN",
                        "Reason": f"Auto {side} ({ma_type} {fast_len}/{slow_len})"
                    })
                    changed = True
                    st.toast(f"AUTO BUY: NIFTY {chosen_s} {side} @ Rs.{auto_entry_ltp}!")

            if changed:
                save_trades(st.session_state.trades)

    live_auto_scanner()

# -------------------- TAB 2: MANUAL LIVE TRADE --------------------
with tab2:
    st.subheader("Manual Live Order Entry (Manual LTP + Auto SL/Target/TSL + Instant Exit)")

    strike_options = [live_atm + (i * 50) for i in range(-5, 6)]
    mc1, mc2, mc3 = st.columns(3)
    use_custom_m = mc1.checkbox("Type Custom Strike Manually", value=False)
    if use_custom_m:
        m_strike = mc2.number_input("Enter Any Strike Price", value=int(live_atm), step=50)
    else:
        m_strike = mc2.selectbox("Select Strike (ATM & ±5 Strikes)", strike_options, index=5)

    m_type = mc3.selectbox("Option Type", ["CE", "PE"], key="m_opt")

    mc4, mc5, mc6 = st.columns(3)
    m_action = mc4.selectbox("Action", ["BUY", "SELL"], key="m_act")
    m_size_type = mc5.radio("Input By", ["Lots", "Qty"], horizontal=True, key="m_sz")
    if m_size_type == "Lots":
        m_lots = mc6.number_input("Lots (1 Lot = 65)", min_value=1, max_value=100, value=1, key="m_lt")
        m_qty = m_lots * 65
    else:
        m_qty = mc6.number_input("Quantity", min_value=65, max_value=6500, value=65, step=65, key="m_qt")

    sug_ltp, _ = get_live_option_ltp(m_strike, m_type, live_spot)
    mc7, mc8 = st.columns(2)
    m_entry_ltp = mc7.number_input("Manual Entry Option LTP (Rs.)", min_value=0.5, value=float(sug_ltp), step=0.5, key="m_ent")
    m_sl_mode = mc8.radio("Manual SL, Target & TSL Mode", ["Total Capital %", "Points", "Option Price"], horizontal=True, key="m_slm")

    mc9, mc10, mc11 = st.columns(3)
    if m_sl_mode == "Total Capital %":
        m_sl_in = mc9.number_input("Stop-Loss (% of Capital)", min_value=1.0, max_value=100.0, value=10.0, step=1.0, key="m_slc")
        m_tgt_in = mc10.number_input("Target (% of Capital)", min_value=1.0, max_value=500.0, value=25.0, step=1.0, key="m_tgc")
        m_tsl_in = mc11.number_input("Trailing SL (% of Capital, 0=Off)", min_value=0.0, max_value=100.0, value=5.0, step=1.0, key="m_tsc")
    elif m_sl_mode == "Points":
        m_sl_in = mc9.number_input("Stop-Loss (Points)", min_value=1.0, max_value=500.0, value=20.0, step=1.0, key="m_slp")
        m_tgt_in = mc10.number_input("Target (Points)", min_value=1.0, max_value=1000.0, value=40.0, step=1.0, key="m_tgp")
        m_tsl_in = mc11.number_input("Trailing SL (Points, 0=Off)", min_value=0.0, max_value=500.0, value=10.0, step=1.0, key="m_tsp")
    else:
        m_sl_in = mc9.number_input("Stop-Loss Price (Rs.)", min_value=0.5, value=max(1.0, m_entry_ltp - 20.0), step=0.5, key="m_slpr")
        m_tgt_in = mc10.number_input("Target Price (Rs.)", min_value=0.5, value=m_entry_ltp + 40.0, step=0.5, key="m_tgpr")