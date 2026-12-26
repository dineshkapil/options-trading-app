NIFTY PAPER PRO - 5 TABS
========================
Phone-ல் ZIP download செய்யவும்; Laptop-க்கு copy செய்து Extract செய்யவும்.
Python 3.11 / 3.12 install செய்யவும்.
Folder-ல் Command Prompt / Terminal திறந்து:
  python -m pip install -r requirements.txt
  python -m streamlit run app.py
Windows-ல் python வேலை செய்யாவிட்டால் py பயன்படுத்தவும்.

5 TABS:
1 AUTO ALGO
2 MANUAL PAPER + ZERODHA KITE LINK
3 HISTORICAL BACKTEST
4 SQLITE TRADE BOOK + CSV EXPORT
5 ENGINE CONTROL CENTER

engines.py-ல் 4 தனித்தனி classes உள்ளன:
PaperTradingEngine, MarketDataEngine, OrderExecutionInterface, RiskManagementEngine.
OrderExecutionInterface live API செய்யவில்லை; PaperOrderExecutor மட்டும் இயங்கும்.

IMPORTANT:
Option Premium உண்மையான LTP அல்ல; formula model. P&L/backtest உண்மையான வருமானம் அல்ல.
Market feed இல்லாவிட்டால் auto trades நடக்காது.
Auto scan browser session திறந்திருக்கும் வரை மட்டுமே; laptop off/sleep ஆனால் இயங்காது.
Yahoo intraday history-க்கு கால வரம்புகள் உள்ளன.
SQLite database இந்த folder-ல் paper_trades.sqlite3 என உருவாகும்.
Old CSV history தானாக import செய்யப்படாது.
Market hours basic Mon-Fri; exchange holidays தனியாக சரிபார்க்கப்படவில்லை.
TSL uses discrete activation steps. Price updates sampled every 30 seconds, so intrabar touches may be missed.
Zerodha button opens website only; no order placement.
API later connect செய்வதற்கு முன் broker authentication, fills, retries, order reconciliation, holidays, kill switch ஆகியவற்றை உருவாக்கி test செய்ய வேண்டும்.
