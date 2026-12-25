import streamlit as st
import yfinance as yf
import pandas as pd
from datetime import datetime
import pytz

st.set_page_config(page_title="Options Trading App", layout="centered")
st.title("Options Trading App (Paper + Zerodha)")

IST = pytz.timezone('Asia/Kolkata')

def get_ist_time():
    return datetime.now(IST).strftime("%I:%M:%S %p")

@st.cache_data(ttl=30)
def get_nifty_price():
    try:
        nifty = yf.Ticker("^NSEI")
        data = nifty.history(period="1d", interval="1m")
        return round(float(data['Close'].iloc[-1]), 2), get_ist_time()
    except:
        return 25250.00, get_ist_time()

nifty_ltp, last_updated = get_nifty_price()
atm_strike = round(nifty_ltp / 50) * 50

col1, col2, col3 = st.columns(3)
col1.metric("Live NIFTY 50", f"Rs. {nifty_ltp}")
col2.metric("ATM Strike", f"{atm_strike}")
col3.metric("Last Updated (IST)", last_updated)

if st.button("Refresh Live Price & Time"):
    st.cache_data.clear()
    st.rerun()

st.divider()

st.subheader("New Order Details")
c1, c2 = st.columns(2)
strike = c1.number_input("Strike Price", value=int(atm_strike), step=50)
opt_type = c2.selectbox("Option Type", ["CE", "PE"])

c3, c4, c5 = st.columns(3)
action = c3.selectbox("Action", ["BUY", "SELL"])
qty = c4.number_input("Quantity (1 Lot = 65)", value=65, step=65)
entry_price = c5.number_input("Entry Price (Rs.)", value=150.0, step=1.0)

sl_mode = st.radio("Stop-Loss & Target Mode", ["By Points", "By Price"], horizontal=True)

c6, c7 = st.columns(2)
if sl_mode == "By Points":
    sl_val = c6.number_input("Stop-Loss (Points)", value=20.0, step=1.0)
    tgt_val = c7.number_input("Target (Points)", value=40.0, step=1.0)
    sl_price = round(entry_price - sl_val, 2) if action == "BUY" else round(entry_price + sl_val, 2)
    tgt_price = round(entry_price + tgt_val, 2) if action == "BUY" else round(entry_price - tgt_val, 2)
else:
    default_sl = max(1.0, entry_price - 20.0) if action == "BUY" else entry_price + 20.0
    default_tgt = entry_price + 40.0 if action == "BUY" else max(1.0, entry_price - 40.0)
    sl_price = c6.number_input("Stop-Loss Price (Rs.)", value=float(default_sl), step=1.0)
    tgt_price = c7.number_input("Target Price (Rs.)", value=float(default_tgt), step=1.0)

st.caption(f"Calculated Levels -> SL Price: Rs. {sl_price} | Target Price: Rs. {tgt_price} | Charges: Buy Rs.40 + Sell Rs.40 = Rs.80")

if "trades" not in st.session_state:
    st.session_state.trades = []

b1, b2 = st.columns(2)

if b1.button("Place Paper Trade", use_container_width=True):
    st.session_state.trades.append({
        "Entry Time": get_ist_time(),
        "Exit Time": "Open",
        "Strike": f"NIFTY {strike} {opt_type}",
        "Action": action,
        "Qty": qty,
        "Entry": entry_price,
        "SL Price": sl_price,
        "Target Price": tgt_price,
        "Exit Price": entry_price,
        "Charges": 80.0,
        "Gross PnL": 0.0,
        "Net PnL": -80.0
    })
    st.success(f"Paper Order Placed at {get_ist_time()}: NIFTY {strike} {opt_type}")

b2.link_button("Open Zerodha Kite", "https://zerodha.com", use_container_width=True)

st.divider()

st.subheader("Paper Trades History & Net PnL Book")
if st.session_state.trades:
    for i, t in enumerate(st.session_state.trades):
        with st.expander(f"{t['Entry Time']} | {t['Strike']} ({t['Action']}) | Status: {t['Exit Time']}", expanded=True):
            col_e1, col_e2 = st.columns([2, 1])
            curr_price = col_e1.number_input(
                f"Current / Exit Price ({t['Strike']})",
                value=float(t['Exit Price']),
                step=1.0,
                key=f"exit_{i}"
            )
            if col_e2.button("Close / Exit Trade", key=f"close_btn_{i}"):
                st.session_state.trades[i]['Exit Time'] = get_ist_time()
                st.rerun()

            st.session_state.trades[i]['Exit Price'] = curr_price
            if t['Action'] == "BUY":
                gross_pnl = (curr_price - t['Entry']) * t['Qty']
            else:
                gross_pnl = (t['Entry'] - curr_price) * t['Qty']
            
            net_pnl = gross_pnl - 80.0
            st.session_state.trades[i]['Gross PnL'] = round(gross_pnl, 2)
            st.session_state.trades[i]['Net PnL'] = round(net_pnl, 2)
            
            if net_pnl >= 0:
                st.success(f"Gross PnL: Rs. {round(gross_pnl, 2)} | Charges: -Rs. 80 | Net Profit: +Rs. {round(net_pnl, 2)}")
            else:
                st.error(f"Gross PnL: Rs. {round(gross_pnl, 2)} | Charges: -Rs. 80 | Net Loss: -Rs. {abs(round(net_pnl, 2))}")

    df = pd.DataFrame(st.session_state.trades)
    m1, m2 = st.columns(2)
    m1.metric("Total Gross PnL", f"Rs. {round(df['Gross PnL'].sum(), 2)}")
    m2.metric("Total Net PnL (After Rs.80/trade)", f"Rs. {round(df['Net PnL'].sum(), 2)}")
    st.dataframe(df, use_container_width=True)
else:
    st.info("No paper trades yet. Click 'Place Paper Trade' above to start.")