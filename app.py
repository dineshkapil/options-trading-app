import streamlit as st
import yfinance as yf
import pandas as pd
import numpy as np
from datetime import datetime
import pytz

st.set_page_config(page_title="NIFTY Algo & Manual Pro", layout="wide")
st.title("NIFTY Options Pro: Auto Algo + Manual Execution")

IST = pytz.timezone('Asia/Kolkata')

def get_ist_now():
    return datetime.now(IST)

def get_ist_str():
    return get_ist_now().strftime("%Y-%m-%d %I:%M:%S %p")

# Indicators கணக்கிடும் பகுதி (Adaptive Volume 1-100 + EMA/SMA + Supertrend)
def add_indicators(df, ma_type, fast_len, slow_len, st_period, st_mult, vol_len):
    df = df.copy()
    if ma_type == "EMA":
        df['Fast_MA'] = df['Close'].ewm(span=fast_len, adjust=False).mean()
        df['Slow_MA'] = df['Close'].ewm(span=slow_len, adjust=False).mean()
    else:
        df['Fast_MA'] = df['Close'].rolling(window=fast_len).mean()
        df['Slow_MA'] = df['Close'].rolling(window=slow_len).mean()

    # முந்தைய 'vol_len' (1 to 100) கேண்டில்களின் சராசரி Volume (தற்போதைய கேண்டிலைத் தவிர்த்து)
    df['Vol_Avg'] = df['Volume'].shift(1).rolling(window=vol_len).mean()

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
def get_nifty_data(interval="5m"):
    # Timeframe-க்கு ஏற்ப சரியான Period தேர்வு
    period_map = {
        "1m": "5d", "2m": "5d", "5m": "15d", "10m": "15d",
        "15m": "30d", "1h": "60d", "1d": "1y", "1w": "2y", "1mo": "5y"
    }
    fetch_int = "5m" if interval == "10m" else interval
    p = period_map.get(interval, "15d")
    try:
        ticker = yf.Ticker("^NSEI")
        df = ticker.history(period=p, interval=fetch_int)
        if df.empty:
            return None
        if interval == "10m":
            df = df.resample("10min").agg({
                'Open': 'first', 'High': 'max', 'Low': 'min', 'Close': 'last', 'Volume': 'sum'
            }).dropna()
        return df
    except:
        return None

if "trades" not in st.session_state:
    st.session_state.trades = []
if "auto_running" not in st.session_state:
    st.session_state.auto_running = False

# ==================== SIDEBAR: AUTO ALGO SETTINGS ====================
with st.sidebar:
    st.header("🤖 AUTO-ALGO SETTINGS")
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
    
    allow_up_cross = st.checkbox("Allow UP Cross (CE Buy - Bullish)", value=True)
    allow_down_cross = st.checkbox("Allow DOWN Cross (PE Buy - Bearish)", value=True)

    st.subheader("3. Supertrend Filter")
    use_st = st.checkbox("Enable Supertrend Confirmation", value=True)
    c_s1, c_s2 = st.columns(2)
    st_period = c_s1.number_input("ST Period (ATR Candles)", min_value=2, max_value=100, value=10)
    st_mult = c_s2.number_input("ST Multiplier (Band Width)", min_value=0.5, max_value=10.0, value=3.0, step=0.5)

    st.subheader("4. Adaptive Volume Filter")
    use_vol = st.checkbox("Enable Volume Spike Filter", value=False)
    c_v1, c_v2 = st.columns(2)
    vol_period = c_v1.number_input("Prev Candles (1-100)", min_value=1, max_value=100, value=20)
    vol_mult = c_v2.number_input("Min Volume (x Avg)", min_value=0.5, max_value=10.0, value=1.2, step=0.1)

    st.subheader("5. Auto Time Windows (IST)")
    c_t1, c_t2 = st.columns(2)
    entry_from = c_t1.text_input("Auto Entry FROM", value="09:20")
    entry_to = c_t2.text_input("Auto Entry TO", value="14:45")
    
    c_t3, c_t4 = st.columns(2)
    exit_from = c_t3.text_input("Auto Exit FROM", value="09:20")
    exit_to = c_t4.text_input("Mandatory Square-Off", value="15:15")

# ==================== MAIN TABS ====================
tab1, tab2, tab3, tab4 = st.tabs([
    "🤖 1. AUTO ALGO TRADE",
    "🖐️ 2. MANUAL LIVE TRADE",
    "⏪ 3. HISTORICAL BACKTEST",
    "📒 4. AUTO-SAVED TRADE BOOK"
])

# -------------------- TAB 1: AUTO ALGO TRADE --------------------
with tab1:
    st.subheader("Automated Indicator Execution (Pre-Market & Live)")

    # புரியும் பெயர்கள் & தனித்தனி வண்ணங்கள்
    b_start, b_stop, b_scan = st.columns([1.2, 1.2, 1.5])
    if b_start.button("🟢 START AUTO-TRADING (ON)", type="primary", use_container_width=True):
        st.session_state.auto_running = True
    if b_stop.button("🔴 STOP AUTO-TRADING (OFF)", use_container_width=True):
        st.session_state.auto_running = False
    bg_scan = b_scan.checkbox("🔄 Live Background Scan (30s - Non-Blocking)", value=True)

    # Auto Option & Risk Settings
    st.markdown("### Auto Order Strike, Lots & Risk Setup")
    a1, a2, a3 = st.columns(3)
    strike_list = [
        "ATM",
        "ITM 1 (-50 CE / +50 PE)", "ITM 2 (-100 CE / +100 PE)", "ITM 3 (-150 CE / +150 PE)", "ITM 4 (-200 CE / +200 PE)", "ITM 5 (-250 CE / +250 PE)",
        "OTM 1 (+50 CE / -50 PE)", "OTM 2 (+100 CE / -100 PE)", "OTM 3 (+150 CE / -150 PE)", "OTM 4 (+200 CE / -200 PE)", "OTM 5 (+250 CE / -250 PE)",
        "Custom Strike Price"
    ]
    auto_strike_mode = a1.selectbox("Strike Selection", strike_list)
    custom_auto_strike = a2.number_input("Custom Strike (If selected)", value=25250, step=50)
    
    qty_mode = a3.radio("Size Input By", ["Lots (1 Lot = 65)", "Exact Qty"], horizontal=True)
    
    a4, a5, a6 = st.columns(3)
    if qty_mode == "Lots (1 Lot = 65)":
        auto_lots = a4.number_input("Number of Lots", min_value=1, max_value=100, value=1)
        auto_qty = auto_lots * 65
    else:
        auto_qty = a4.number_input("Total Quantity (Multiple of 65)", min_value=65, max_value=6500, value=65, step=65)

    auto_est_prem = a5.number_input("Est. Option Entry LTP (Rs.)", value=150.0, step=1.0)
    auto_sl_mode = a6.radio("Auto SL & Target By", ["Points", "Option Price"], horizontal=True)

    a7, a8 = st.columns(2)
    if auto_sl_mode == "Points":
        a_sl_pts = a7.number_input("Auto Stop-Loss (Points)", value=20.0, step=1.0)
        a_tgt_pts = a8.number_input("Auto Target (Points)", value=40.0, step=1.0)
        auto_sl_price = round(auto_est_prem - a_sl_pts, 2)
        auto_tgt_price = round(auto_est_prem + a_tgt_pts, 2)
    else:
        auto_sl_price = a7.number_input("Auto SL Price (Rs.)", value=130.0, step=1.0)
        auto_tgt_price = a8.number_input("Auto Target Price (Rs.)", value=190.0, step=1.0)

    st.caption(f"Auto Qty: {auto_qty} | SL Price: Rs.{auto_sl_price} | Target Price: Rs.{auto_tgt_price}")

    # Non-Blocking Fragment: மற்ற டேப்கள் மங்காமல் இது மட்டும் 30 வினாடிக்கு ஒருமுறை இயங்கும்
    @st.fragment(run_every=30 if (st.session_state.auto_running and bg_scan) else None)
    def live_auto_scanner():
        now_ist = get_ist_now()
        now_hm = now_ist.strftime("%H:%M")

        if st.session_state.auto_running:
            st.success(f"🟢 AUTO-TRADING IS ACTIVE (Watching {timeframe} candles) | IST: {now_ist.strftime('%H:%M:%S')}")
        else:
            st.error(f"🔴 AUTO-TRADING IS STOPPED (Click Green Button to Start) | IST: {now_ist.strftime('%H:%M:%S')}")

        raw_df = get_nifty_data(interval=timeframe)
        if raw_df is not None and len(raw_df) > max(slow_len, vol_period) + 2:
            df = add_indicators(raw_df, ma_type, fast_len, slow_len, st_period, st_mult, vol_period)
            curr = df.iloc[-1]
            prev = df.iloc[-2]
            spot = round(float(curr['Close']), 2)
            atm = round(spot / 50) * 50

            # தனித்தனி UP & DOWN Cross அடையாளம்
            up_cross = (prev['Fast_MA'] <= prev['Slow_MA']) and (curr['Fast_MA'] > curr['Slow_MA'])
            down_cross = (prev['Fast_MA'] >= prev['Slow_MA']) and (curr['Fast_MA'] < curr['Slow_MA'])

            if up_cross:
                cross_status = "⬆️ UP CROSSOVER (Bullish)"
            elif down_cross:
                cross_status = "⬇️ DOWN CROSSOVER (Bearish)"
            elif curr['Fast_MA'] > curr['Slow_MA']:
                cross_status = "Bullish Trend (No Fresh Cross)"
            else:
                cross_status = "Bearish Trend (No Fresh Cross)"

            m1, m2, m3, m4 = st.columns(4)
            m1.metric("NIFTY Spot", f"{spot} (ATM: {atm})")
            m2.metric(f"{ma_type} {fast_len} / {slow_len}", f"{round(curr['Fast_MA'],1)} / {round(curr['Slow_MA'],1)}")
            m3.metric("Crossover Status", cross_status)
            m4.metric("Supertrend", "🟢 BULLISH" if curr['ST_Bullish'] else "🔴 BEARISH")

            # Strike கணக்கீடு
            def resolve_strike(side):
                if auto_strike_mode == "Custom Strike Price":
                    return int(custom_auto_strike)
                if auto_strike_mode == "ATM":
                    return atm
                step_num = int(auto_strike_mode.split()[1]) * 50
                if "ITM" in auto_strike_mode:
                    return atm - step_num if side == "CE" else atm + step_num
                else:
                    return atm + step_num if side == "CE" else atm - step_num

            # 3:15 PM கட்டாய Auto Square-Off சோதனை
            for idx, tr in enumerate(st.session_state.trades):
                if tr['Status'] == "OPEN" and tr['Mode'] == "AUTO" and now_hm >= exit_to:
                    st.session_state.trades[idx]['Status'] = "CLOSED"
                    st.session_state.trades[idx]['Exit Time'] = now_ist.strftime("%I:%M:%S %p")
                    st.session_state.trades[idx]['Reason'] = f"Mandatory {exit_to} Square-Off"

            # Auto Entry சோதனை
            open_auto = [t for t in st.session_state.trades if t['Status'] == "OPEN" and t['Mode'] == "AUTO"]
            in_entry_window = (entry_from <= now_hm <= entry_to)

            st_bull_ok = curr['ST_Bullish'] if use_st else True
            st_bear_ok = (not curr['ST_Bullish']) if use_st else True
            vol_ok = (curr['Volume'] >= curr['Vol_Avg'] * vol_mult) if (use_vol and pd.notna(curr['Vol_Avg'])) else True

            if st.session_state.auto_running and in_entry_window and len(open_auto) == 0:
                ce_go = (up_cross and allow_up_cross) if use_ma else allow_up_cross
                pe_go = (down_cross and allow_down_cross) if use_ma else allow_down_cross

                if ce_go and st_bull_ok and vol_ok:
                    chosen_s = resolve_strike("CE")
                    st.session_state.trades.append({
                        "Date": now_ist.strftime("%Y-%m-%d"),
                        "Entry Time": now_ist.strftime("%I:%M:%S %p"),
                        "Exit Time": "-",
                        "Mode": "AUTO",
                        "Instrument": f"NIFTY {chosen_s} CE",
                        "Action": "BUY",
                        "Qty": auto_qty,
                        "Entry LTP": auto_est_prem,
                        "SL": auto_sl_price,
                        "Target": auto_tgt_price,
                        "Exit LTP": auto_est_prem,
                        "Charges": 80.0,
                        "Net PnL": -80.0,
                        "Status": "OPEN",
                        "Reason": f"Auto UP Cross ({ma_type} {fast_len}/{slow_len})"
                    })
                    st.toast(f"🚀 AUTO BUY: NIFTY {chosen_s} CE Executed!")

                elif pe_go and st_bear_ok and vol_ok:
                    chosen_s = resolve_strike("PE")
                    st.session_state.trades.append({
                        "Date": now_ist.strftime("%Y-%m-%d"),
                        "Entry Time": now_ist.strftime("%I:%M:%S %p"),
                        "Exit Time": "-",
                        "Mode": "AUTO",
                        "Instrument": f"NIFTY {chosen_s} PE",
                        "Action": "BUY",
                        "Qty": auto_qty,
                        "Entry LTP": auto_est_prem,
                        "SL": auto_sl_price,
                        "Target": auto_tgt_price,
                        "Exit LTP": auto_est_prem,
                        "Charges": 80.0,
                        "Net PnL": -80.0,
                        "Status": "OPEN",
                        "Reason": f"Auto DOWN Cross ({ma_type} {fast_len}/{slow_len})"
                    })
                    st.toast(f"🚀 AUTO BUY: NIFTY {chosen_s} PE Executed!")

    live_auto_scanner()

# -------------------- TAB 2: MANUAL LIVE TRADE --------------------
with tab2:
    st.subheader("Manual Live Order Entry (Independent of Indicators)")
    st.caption("TradingView / Zerodha சார்ட்டைப் பார்த்து நீங்களே சுயமாக ஆர்டர் போடும் பகுதி.")

    raw_m = get_nifty_data(interval="5m")
    m_spot = round(float(raw_m['Close'].iloc[-1]), 2) if raw_m is not None else 25250.0
    m_atm = round(m_spot / 50) * 50

    # ATM + 5 ITM + 5 OTM + Custom Strike பட்டியல்
    strike_options = [m_atm + (i * 50) for i in range(-5, 6)]
    
    mc1, mc2, mc3 = st.columns(3)
    use_custom_m = mc1.checkbox("Type Custom Strike Manually", value=False)
    if use_custom_m:
        m_strike = mc2.number_input("Enter Any Strike Price", value=int(m_atm), step=50)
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

    mc7, mc8 = st.columns(2)
    m_entry_ltp = mc7.number_input("Option Entry LTP (Rs.)", value=150.0, step=0.5, key="m_ent")
    m_sl_type = mc8.radio("Manual SL & Target Mode", ["Points", "Option Price"], horizontal=True, key="m_slm")

    mc9, mc10 = st.columns(2)
    if m_sl_type == "Points":
        m_sl_pts = mc9.number_input("Stop-Loss (Points)", value=20.0, step=1.0, key="m_slp")
        m_tgt_pts = mc10.number_input("Target (Points)", value=40.0, step=1.0, key="m_tgp")
        m_sl_price = round(m_entry_ltp - m_sl_pts, 2) if m_action == "BUY" else round(m_entry_ltp + m_sl_pts, 2)
        m_tgt_price = round(m_entry_ltp + m_tgt_pts, 2) if m_action == "BUY" else round(m_entry_ltp - m_tgt_pts, 2)
    else:
        m_sl_price = mc9.number_input("Stop-Loss Price (Rs.)", value=130.0, step=0.5, key="m_slpr")
        m_tgt_price = mc10.number_input("Target Price (Rs.)", value=190.0, step=0.5, key="m_tgpr")

    st.info(f"Manual Order Preview: NIFTY {m_strike} {m_type} ({m_action}) | Qty: {m_qty} | SL: Rs.{m_sl_price} | Target: Rs.{m_tgt_price}")

    mb1, mb2 = st.columns(2)
    if mb1.button("✅ Place Manual Paper Trade", type="primary", use_container_width=True):
        now_m_ist = get_ist_now()
        st.session_state.trades.append({
            "Date": now_m_ist.strftime("%Y-%m-%d"),
            "Entry Time": now_m_ist.strftime("%I:%M:%S %p"),
            "Exit Time": "-",
            "Mode": "MANUAL",
            "Instrument": f"NIFTY {m_strike} {m_type}",
            "Action": m_action,
            "Qty": m_qty,
            "Entry LTP": m_entry_ltp,
            "SL": m_sl_price,
            "Target": m_tgt_price,
            "Exit LTP": m_entry_ltp,
            "Charges": 80.0,
            "Net PnL": -80.0,
            "Status": "OPEN",
            "Reason": "Manual Live Entry"
        })
        st.success(f"Manual Trade Recorded: NIFTY {m_strike} {m_type} at Rs.{m_entry_ltp}")

    mb2.link_button("🚀 Open Zerodha Kite App", "https://zerodha.com", use_container_width=True)

# -------------------- TAB 3: HISTORICAL BACKTEST (FIXED HIGH/LOW & 3:15 PM EXIT) --------------------
with tab3:
    st.subheader("Accurate Backtest (Candle High/Low SL/Target + 3:15 PM Mandatory Exit)")
    st.caption("முந்தைய பேக்டெஸ்ட் பிழைகள் (Overnight & Close-only) சரிசெய்யப்பட்டு, Candle High/Low மற்றும் 3:15 PM Exit சேர்க்கப்பட்டுள்ளது.")

    if st.button("▶️ Run Accurate Historical Backtest", type="primary"):
        bt_raw = get_nifty_data(interval=timeframe)
        if bt_raw is not None and len(bt_raw) > max(slow_len, vol_period) + 5:
            bt_df = add_indicators(bt_raw, ma_type, fast_len, slow_len, st_period, st_mult, vol_period)
            bt_trades = []
            in_pos = False
            side = ""
            ent_spot = 0.0
            ent_time = ""

            sl_opt = a_sl_pts if auto_sl_mode == "Points" else abs(auto_est_prem - auto_sl_price)
            tgt_opt = a_tgt_pts if auto_sl_mode == "Points" else abs(auto_tgt_price - auto_est_prem)

            for i in range(max(slow_len, vol_period) + 1, len(bt_df)):
                row = bt_df.iloc[i]
                prev = bt_df.iloc[i-1]
                ts = bt_df.index[i]
                hm_str = ts.strftime("%H:%M")
                dt_str = ts.strftime("%Y-%m-%d %H:%M")

                up_x = (prev['Fast_MA'] <= prev['Slow_MA']) and (row['Fast_MA'] > row['Slow_MA'])
                dn_x = (prev['Fast_MA'] >= prev['Slow_MA']) and (row['Fast_MA'] < row['Slow_MA'])
                st_b = row['ST_Bullish'] if use_st else True
                st_s = (not row['ST_Bullish']) if use_st else True
                v_ok = (row['Volume'] >= row['Vol_Avg'] * vol_mult) if (use_vol and pd.notna(row['Vol_Avg'])) else True

                if not in_pos:
                    if entry_from <= hm_str <= entry_to:
                        if (up_x and allow_up_cross if use_ma else allow_up_cross) and st_b and v_ok:
                            in_pos = True
                            side = "BUY CE"
                            ent_spot = row['Close']
                            ent_time = dt_str
                        elif (dn_x and allow_down_cross if use_ma else allow_down_cross) and st_s and v_ok:
                            in_pos = True
                            side = "BUY PE"
                            ent_spot = row['Close']
                            ent_time = dt_str
                else:
                    # Candle High / Low அடிப்படையில் துல்லியமான SL & Target சோதனை (Delta = 0.5)
                    if side == "BUY CE":
                        worst_opt_pts = (row['Low'] - ent_spot) * 0.5
                        best_opt_pts = (row['High'] - ent_spot) * 0.5
                        close_opt_pts = (row['Close'] - ent_spot) * 0.5
                    else:
                        worst_opt_pts = (ent_spot - row['High']) * 0.5
                        best_opt_pts = (ent_spot - row['Low']) * 0.5
                        close_opt_pts = (ent_spot - row['Close']) * 0.5

                    reason = ""
                    final_pts = close_opt_pts

                    if worst_opt_pts <= -sl_opt:
                        final_pts = -sl_opt
                        reason = "Candle SL Hit"
                    elif best_opt_pts >= tgt_opt:
                        final_pts = tgt_opt
                        reason = "Candle Target Hit"
