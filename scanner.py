import yfinance as yf
import pandas as pd
import os
from datetime import datetime
import pytz

IST = pytz.timezone('Asia/Kolkata')
now = datetime.now(IST)

ticker = yf.Ticker("^NSEI")
df = ticker.history(period="5d", interval="5m")
if not df.empty and len(df) > 50:
    df['EMA20'] = df['Close'].ewm(span=20, adjust=False).mean()
    df['EMA50'] = df['Close'].ewm(span=50, adjust=False).mean()
    curr, prev = df.iloc[-1], df.iloc[-2]
    up_x = (prev['EMA20'] <= prev['EMA50']) and (curr['EMA20'] > curr['EMA50'])
    dn_x = (prev['EMA20'] >= prev['EMA50']) and (curr['EMA20'] < curr['EMA50'])

    if up_x or dn_x:
        side = "CE" if up_x else "PE"
        spot = round(float(curr['Close']), 2)
        atm = round(spot / 50) * 50
        row = {
            "Date": now.strftime("%Y-%m-%d"),
            "Entry Time": now.strftime("%I:%M:%S %p"),
            "Exit Time": "-",
            "Mode": "BG-BOT",
            "Instrument": f"NIFTY {atm} {side}",
            "Action": "BUY",
            "Qty": 65,
            "Capital": 11050.0,
            "Entry LTP": 170.0,
            "Highest LTP": 170.0,
            "SL": 153.0,
            "Target": 212.5,
            "SL Pts": 17.0,
            "TSL Pts": 8.5,
            "Exit LTP": 170.0,
            "Charges": 80.0,
            "Net PnL": -80.0,
            "Status": "OPEN",
            "Reason": "GitHub 24/7 Auto Cross"
        }
        db = "permanent_trades_db.csv"
        old = pd.read_csv(db) if os.path.exists(db) else pd.DataFrame()
        pd.concat([old, pd.DataFrame([row])], ignore_index=True).to_csv(db, index=False)
