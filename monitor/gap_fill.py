"""Fill a PAST session that Yahoo dropped, then run the unchanged pinned monitor.py.

Yahoo sometimes loses yesterday's daily row for every ticker (22 Dec 2026) and
restores it hours later. monitor.py correctly refuses to run on such a gap.
This wrapper supplies only the missing row, from Robinhood daily bars (stocks,
ETFs) and FRED NASDAQCOM (^IXIC). It never replaces a Yahoo value, never fills
today's session, and changes no rule. Any failed check leaves the gap open, so
monitor.py still answers DATA NOT READY.

  gap_fill.py --plan [--cache-dir D]           list missing sessions and symbols
  gap_fill.py --bars bars.csv <monitor args>   verify, fill, run monitor.py

bars.csv lines: SYMBOL,YYYY-MM-DD,close (adjustment none),close (adjustment all)
for the anchor session (last one Yahoo has before the gap) and each missing one.
"""
from pathlib import Path
import csv,hashlib,io,json,math,sys,urllib.request
import pandas as pd

MONITOR_SHA256='8f6035ffcef6f40e1cbbe9c9f3f869ffd2720f85614097e559e611105a3e12b1'
FUNDS=['SPY','QQQ','TQQQ','QLD','UPRO','SSO','IEF','USFR']
INDEX='^IXIC'
LOOKBACK=30        # sessions scanned for gaps
MAX_GAPS=2         # more than this is not a glitch: stay blocked
ANCHOR_TOL=.0005   # second source must equal Yahoo on the anchor session
DIVIDEND_TOL=.0005 # Robinhood adjusted/raw ratio, anchor vs missing session
INTRADAY_TOL=.0075 # filled close vs Yahoo's own last intraday price that day


class Reject(ValueError):pass


def close_to(a,b,tol):return math.isfinite(a) and math.isfinite(b) and b>0 and abs(a/b-1)<=tol


def dates(index):
    index=pd.DatetimeIndex(index)
    if index.tz is not None:index=index.tz_convert('America/New_York').tz_localize(None)
    return index.normalize()


def flat(frame):
    frame=frame.copy()
    if isinstance(frame.columns,pd.MultiIndex):frame.columns=frame.columns.get_level_values(0)
    frame.index=dates(frame.index)
    return frame


def find_gaps(frame,sessions):
    """Sessions with no close that lie BETWEEN sessions Yahoo does have."""
    have=frame.index[frame['Close'].notna()]
    if not len(have):return []
    return [s for s in sessions if s not in have and have.min()<s<have.max()]


def adjustment(frame,gap):
    """Yahoo adj/raw factor for the gap, from its neighbours. Ambiguity rejects."""
    good=frame[frame['Close'].notna()&frame['Adj Close'].notna()]
    before,after=good[good.index<gap],good[good.index>gap]
    if before.empty or after.empty:raise Reject('gap has no neighbour on both sides')
    fb=float(before['Adj Close'].iloc[-1]/before['Close'].iloc[-1])
    fa=float(after['Adj Close'].iloc[0]/after['Close'].iloc[0])
    if abs(fb-fa)<=1e-6:return fb
    div=frame['Dividends'].fillna(0) if 'Dividends' in frame else pd.Series(0.,index=frame.index)
    if gap not in frame.index and float(div.get(after.index[0],0))>0:return fb
    raise Reject('dividend near the gap; adjusted close is ambiguous')


def verified_bar(symbol,gap,frame,bars,intraday):
    """Return (raw,adjusted) for the gap or raise Reject."""
    anchor=frame.index[frame['Close'].notna()&(frame.index<gap)].max()
    try:(raw0,adj0),(raw,adj)=bars[symbol,anchor],bars[symbol,gap]
    except KeyError:raise Reject('second source lacks anchor or missing session')
    if not all(math.isfinite(v) and v>0 for v in (raw0,adj0,raw,adj)):raise Reject('invalid price')
    if not close_to(raw0,float(frame.loc[anchor,'Close']),ANCHOR_TOL):
        raise Reject(f'second source {raw0} differs from Yahoo on {anchor.date()}')
    if not close_to(adj/raw,adj0/raw0,DIVIDEND_TOL):raise Reject('dividend/split on the missing session or a mistyped price')
    if not close_to(raw,intraday,INTRADAY_TOL):raise Reject(f'{raw} differs from Yahoo intraday {intraday}')
    return raw,raw*adjustment(frame,gap)


def fill(frame,symbols,filled):
    """Write verified closes into empty cells only."""
    frame=frame.copy();multi=isinstance(frame.columns,pd.MultiIndex)
    adjusted='Adj Close' not in (frame.columns.get_level_values(0) if multi else frame.columns)
    for symbol in symbols:
        col=(lambda name:(name,symbol)) if multi else (lambda name:name)
        if col('Close') not in frame.columns:continue
        for (sym,gap),(raw,adj) in filled.items():
            if sym!=symbol:continue
            day=dates(frame.index);hit=day==gap
            if hit.any():key=frame.index[hit][0]
            else:key=gap.tz_localize(frame.index.tz) if frame.index.tz is not None else gap
            if key in frame.index and pd.notna(frame.loc[key,col('Close')]):continue
            frame.loc[key,col('Close')]=adj if adjusted else raw
            if not adjusted:frame.loc[key,col('Adj Close')]=adj
            for name in ('Dividends','Stock Splits','Capital Gains'):
                if col(name) in frame.columns and pd.isna(frame.loc[key,col(name)]):frame.loc[key,col(name)]=0.
            frame=frame.sort_index()
    return frame


def read_bars(path):
    out={}
    for row in csv.reader(Path(path).read_text().splitlines()):
        if not row or row[0].startswith('#'):continue
        symbol,day,raw,adj=(v.strip() for v in row)
        key=(symbol.upper(),pd.Timestamp(day))
        if key in out:raise Reject(f'duplicate bar {symbol} {day}')
        out[key]=(float(raw),float(adj))
    return out


def fred_bars(start):
    url='https://fred.stlouisfed.org/graph/fredgraph.csv?id=NASDAQCOM&cosd='+str(start.date())
    with urllib.request.urlopen(url,timeout=30) as r:rows=list(csv.reader(io.StringIO(r.read().decode())))[1:]
    return {(INDEX,pd.Timestamp(d)):(float(v),float(v)) for d,v in rows if v not in ('','.')}


def main(argv):
    here=Path(__file__).resolve().parent;monitor=here/'monitor.py'
    if not monitor.exists() or hashlib.sha256(monitor.read_bytes()).hexdigest()!=MONITOR_SHA256:
        print('DATA NOT READY: monitor.py integrity mismatch; no trade instruction.');return 2
    sys.path.insert(0,str(here))
    import exchange_calendars as xc,yfinance as yf
    import monitor as pinned
    plan='--plan' in argv;argv=[a for a in argv if a!='--plan'];bars_path=None
    if '--bars' in argv:
        i=argv.index('--bars');bars_path=argv[i+1];argv=argv[:i]+argv[i+2:]
    if plan==bool(bars_path):print('Use exactly one of --plan or --bars FILE');return 2
    cache=Path(argv[argv.index('--cache-dir')+1] if '--cache-dir' in argv else here/'.market_cache').resolve()
    cache.mkdir(parents=True,exist_ok=True)
    root,_=pinned.verified_bundle(None,cache/'code')
    basket=[h['ticker'] for h in json.loads((root/'top7_basket.json').read_text())['holdings']]
    symbols=FUNDS+[t for t in basket if t not in FUNDS]+[INDEX]
    today=pd.Timestamp(pd.Timestamp.now(tz='America/New_York').date());cal=xc.get_calendar('XNYS')
    sessions=[s for s in cal.sessions_in_range(today-pd.Timedelta(days=60),today) if s<today][-LOOKBACK:]
    download,history=yf.download,yf.Ticker.history
    frames,gaps={}, {}
    for s in symbols:
        frames[s]=flat(download(s,period='3mo',auto_adjust=False,actions=True,progress=False))
        gaps[s]=find_gaps(frames[s],sessions)
    missing=sorted({g for v in gaps.values() for g in v})
    if plan:
        print('MISSING_SESSIONS: '+(' '.join(str(g.date()) for g in missing) or 'none'))
        if missing:
            anchors=[frames[s].index[frames[s]['Close'].notna()&(frames[s].index<g)].max() for s in symbols for g in gaps[s]]
            print('ROBINHOOD_SYMBOLS: '+' '.join(s for s in symbols if gaps[s] and s!=INDEX))
            print(f'ROBINHOOD_RANGE: start_time={min(anchors).date()} end_time={(missing[-1]+pd.Timedelta(days=1)).date()}T00:00:00Z')
            if len(missing)>MAX_GAPS:print('TOO MANY GAPS: do not fill.')
        return 0
    filled={}
    if len(missing)>MAX_GAPS:print(f'GAP FILL REJECTED: {len(missing)} sessions missing')
    elif missing:
        bars=read_bars(bars_path)
        if gaps[INDEX]:
            try:bars.update(fred_bars(missing[0]-pd.Timedelta(days=10)))
            except Exception as exc:print(f'GAP FILL: FRED unavailable ({exc})')
        for s in symbols:
            for g in gaps[s]:
                try:
                    day=history(yf.Ticker(s),start=str(g.date()),end=str((g+pd.Timedelta(days=1)).date()),interval='5m')
                    if day is None or day.empty:raise Reject('no Yahoo intraday prices to verify against')
                    filled[s,g]=verified_bar(s,g,frames[s],bars,float(day['Close'].dropna().iloc[-1]))
                except Exception as exc:print(f'GAP FILL REJECTED {s} {g.date()}: {exc}')
        # All or nothing: never mix a filled ticker with one still missing that day.
        if len(filled)!=sum(map(len,gaps.values())):filled={}
    def patched_download(tickers,*a,**k):
        frame=download(tickers,*a,**k)
        if k.get('interval','1d')!='1d' or frame is None or frame.empty:return frame
        return fill(frame,[tickers] if isinstance(tickers,str) else list(tickers),filled)
    def patched_history(self,*a,**k):
        frame=history(self,*a,**k)
        if k.get('interval','1d')!='1d' or frame is None or frame.empty:return frame
        return fill(frame,[self.ticker],filled)
    yf.download,yf.Ticker.history=patched_download,patched_history
    try:rc=pinned.main('post',argv)
    finally:yf.download,yf.Ticker.history=download,history
    print('GAP_FILLED: '+(' '.join(sorted({str(g.date()) for _,g in filled})) or 'none'))
    return rc


if __name__=='__main__':
    try:sys.exit(main(sys.argv[1:]))
    except Exception as exc:print('DATA NOT READY: gap fill failed: '+str(exc)+'; no trade instruction.');sys.exit(2)
