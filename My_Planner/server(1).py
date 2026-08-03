#!/usr/bin/env python3
"""Local same-origin server for Jackie's Planner using public, no-key sources."""
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from urllib.parse import urlparse, parse_qs, quote
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError
from pathlib import Path
from datetime import datetime, timedelta, timezone
import json, os, time, re, xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parent
UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36'
CACHE = {}
ETF_SYMBOLS = {'BND', 'SPY', 'VIXY'}

def fetch(url, ttl=900):
    now = time.time(); item = CACHE.get(url)
    if item and now - item[0] < ttl:
        return item[1]
    req = Request(url, headers={
        'User-Agent': UA,
        'Accept': 'application/json, text/plain, */*',
        'Origin': 'https://www.nasdaq.com',
        'Referer': 'https://www.nasdaq.com/'
    })
    with urlopen(req, timeout=25) as r:
        data = r.read()
    CACHE[url] = (now, data)
    return data

def jfetch(url, ttl=900):
    return json.loads(fetch(url, ttl).decode('utf-8'))

def clean_num(value):
    if value is None: return None
    if isinstance(value, (int, float)): return float(value)
    if isinstance(value, dict): value = value.get('value') or value.get('raw')
    if value is None: return None
    s = str(value).strip().replace('$','').replace(',','').replace('%','')
    if not s or s.lower() in {'n/a','na','--','data unavailable'}: return None
    mult = 1
    if s[-1:].upper() in {'K','M','B','T'}:
        mult = {'K':1e3,'M':1e6,'B':1e9,'T':1e12}[s[-1].upper()]; s = s[:-1]
    try: return float(s) * mult
    except ValueError: return None

def asset_class(symbol):
    return 'etf' if symbol.upper() in ETF_SYMBOLS else 'stocks'

def nd(url, ttl=900):
    payload = jfetch(url, ttl)
    if payload.get('status',{}).get('rCode') not in (None, 200):
        raise ValueError(payload.get('message') or 'Nasdaq returned an error')
    if payload.get('data') is None:
        raise ValueError(payload.get('message') or 'Nasdaq returned no data')
    return payload['data']

def nasdaq_info(symbol):
    ac = asset_class(symbol)
    return nd(f'https://api.nasdaq.com/api/quote/{quote(symbol)}/info?assetclass={ac}', 300)

def nasdaq_summary(symbol):
    ac = asset_class(symbol)
    return nd(f'https://api.nasdaq.com/api/quote/{quote(symbol)}/summary?assetclass={ac}', 600)

def nasdaq_historical(symbol, years):
    ac = asset_class(symbol)
    end = datetime.now().date(); start = end - timedelta(days=max(7, int(years * 366)))
    url = (f'https://api.nasdaq.com/api/quote/{quote(symbol)}/historical?assetclass={ac}'
           f'&fromdate={start:%Y-%m-%d}&todate={end:%Y-%m-%d}&limit=5000')
    data = nd(url, 3600)
    rows = (((data.get('tradesTable') or {}).get('rows')) or [])
    points = []
    for row in reversed(rows):
        dt = row.get('date'); close = clean_num(row.get('close') or row.get('lastSalePrice'))
        if not dt or close is None: continue
        parsed = None
        for fmt in ('%m/%d/%Y','%m/%d/%y','%Y-%m-%d'):
            try: parsed = datetime.strptime(dt, fmt).replace(tzinfo=timezone.utc); break
            except ValueError: pass
        if parsed: points.append({'time': int(parsed.timestamp()), 'price': close})
    return points

def nasdaq_intraday(symbol):
    ac = asset_class(symbol)
    data = nd(f'https://api.nasdaq.com/api/quote/{quote(symbol)}/chart?assetclass={ac}&charttype=rs', 120)
    rows = data.get('chart') or data.get('chartData') or data.get('data') or []
    points = []
    if isinstance(rows, dict): rows = rows.get('rows') or rows.get('data') or []
    for row in rows if isinstance(rows, list) else []:
        price = clean_num(row.get('y') or row.get('price') or row.get('value') or row.get('close'))
        stamp = row.get('x') or row.get('time') or row.get('timestamp') or row.get('dateTime')
        if price is None or stamp is None: continue
        ts = None
        if isinstance(stamp, (int,float)):
            ts = int(stamp / 1000 if stamp > 10**12 else stamp)
        else:
            text = str(stamp).replace('Z','+00:00')
            try: ts = int(datetime.fromisoformat(text).timestamp())
            except ValueError:
                for fmt in ('%m/%d/%Y %I:%M:%S %p','%m/%d/%Y %I:%M %p','%I:%M %p'):
                    try:
                        d = datetime.strptime(text, fmt)
                        if fmt == '%I:%M %p': d = datetime.combine(datetime.now().date(), d.time())
                        ts = int(d.replace(tzinfo=timezone.utc).timestamp()); break
                    except ValueError: pass
        if ts: points.append({'time': ts, 'price': price})
    return points

def nasdaq_news(symbol):
    # Public Nasdaq article feed used by Nasdaq symbol pages.
    url = f'https://api.nasdaq.com/api/news/topic/articlebysymbol?q={quote(symbol)}%7C{asset_class(symbol)}&offset=0&limit=6'
    try:
        data = nd(url, 900)
        rows = data.get('rows') or data.get('articles') or []
        result = []
        for n in rows:
            headline = n.get('title') or n.get('headline')
            link = n.get('url') or n.get('link')
            if link and link.startswith('/'):
                link = 'https://www.nasdaq.com' + link
            published = n.get('published') or n.get('created') or n.get('date')
            result.append({'headline': headline, 'publisher': n.get('publisher') or n.get('source') or 'Nasdaq', 'publishedText': published, 'link': link})
        return [x for x in result if x['headline'] and x['link']], None
    except Exception as e:
        return [], f'Nasdaq company-news source failed: {e}'

def nasdaq_earnings_forecast(symbol):
    data = nd(f'https://api.nasdaq.com/api/analyst/{quote(symbol)}/earnings-forecast', 21600)
    qf = data.get('quarterlyForecast') or {}
    rows = qf.get('rows') or []
    for row in rows:
        fiscal_end = str(row.get('fiscalEnd') or '').strip()
        if fiscal_end:
            return {
                'timestamp': None,
                'text': f'{fiscal_end} (consensus forecast quarter end)',
                'source': 'Nasdaq public analyst earnings forecast endpoint'
            }
    return None

def stock(symbol, rng):
    info = nasdaq_info(symbol); summary = nasdaq_summary(symbol)
    pd = info.get('primaryData') or {}; sd = summary.get('summaryData') or {}
    price = clean_num(pd.get('lastSalePrice'))
    change = clean_num(pd.get('netChange'))
    pct = clean_num(pd.get('percentageChange'))
    highlow = ((sd.get('TodayHighLow') or {}).get('value') or '').replace('$','').split('/')
    wk = ((sd.get('FiftTwoWeekHighLow') or {}).get('value') or '').replace('$','').split('/')
    earnings = None
    earnings_source_error = None
    try:
        earnings = nasdaq_earnings_forecast(symbol)
    except Exception as e:
        earnings_source_error = f'Nasdaq analyst earnings forecast source failed: {e}'
    q = {
        'companyName': info.get('companyName') or symbol,
        'exchangeName': ((sd.get('Exchange') or {}).get('value')),
        'price': price, 'change': change, 'changePercent': pct,
        'marketCap': clean_num(sd.get('MarketCap')),
        'dayHigh': clean_num(highlow[0]) if len(highlow)>0 else None,
        'dayLow': clean_num(highlow[1]) if len(highlow)>1 else None,
        'previousClose': clean_num(sd.get('PreviousClose')),
        'volume': clean_num(sd.get('ShareVolume')),
        'fiftyTwoWeekHigh': clean_num(wk[0]) if len(wk)>0 else None,
        'fiftyTwoWeekLow': clean_num(wk[1]) if len(wk)>1 else None,
        'earningsDate': earnings['timestamp'] if earnings else None,
        'earningsDateText': earnings['text'] if earnings else None,
        'earningsDateSource': earnings['source'] if earnings else None,
        'earningsDateSourceError': earnings_source_error
    }
    history = nasdaq_intraday(symbol) if rng == '1d' else nasdaq_historical(symbol, {'1mo':0.1,'1y':1,'5y':5}.get(rng,1))
    news, news_error = nasdaq_news(symbol)
    delayed_text = pd.get('lastTradeTimestamp') or 'Delay status unavailable'
    return {
        'quote': q, 'history': history, 'news': news, 'newsError': news_error,
        'source': 'Nasdaq public quote, summary, chart, historical, news, and earnings calendar endpoints',
        'delayedText': delayed_text, 'updatedAt': int(time.time()*1000)
    }

def treasury_latest():
    year = time.gmtime().tm_year
    url = f'https://home.treasury.gov/resource-center/data-chart-center/interest-rates/pages/xml?data=daily_treasury_yield_curve&field_tdr_date_value={year}'
    root = ET.fromstring(fetch(url, 3600)); rows=[]
    for props in root.findall('.//{http://www.w3.org/2005/Atom}entry/{http://www.w3.org/2005/Atom}content/{http://schemas.microsoft.com/ado/2007/08/dataservices/metadata}properties'):
        rows.append({el.tag.split('}')[-1]:el.text for el in props})
    if not rows: raise ValueError('Treasury feed returned no rows')
    vals=rows[-1]; return float(vals['BC_2YEAR']),float(vals['BC_10YEAR'])

def nasdaq_index(symbol):
    data = nd(f'https://api.nasdaq.com/api/quote/{quote(symbol)}/info?assetclass=index', 300)
    pd = data.get('primaryData') or {}
    return clean_num(pd.get('lastSalePrice')), clean_num(pd.get('percentageChange'))

def fred_series_values(series_id, ttl=3600):
    # Public CSV endpoint from FRED (no API key required).
    url = f'https://fred.stlouisfed.org/graph/fredgraph.csv?id={quote(series_id)}'
    text = fetch(url, ttl).decode('utf-8', errors='replace')
    values = []
    for line in text.splitlines()[1:]:
        parts = line.split(',', 1)
        if len(parts) != 2:
            continue
        val = clean_num(parts[1])
        if val is not None:
            values.append(val)
    if not values:
        raise ValueError(f'FRED series {series_id} returned no usable values')
    return values

def fred_vix_latest():
    return fred_series_values('VIXCLS')[-1]

def fred_sp500_daily_change_pct():
    vals = fred_series_values('SP500')
    if len(vals) < 2:
        raise ValueError('FRED SP500 returned fewer than 2 values')
    prev, last = vals[-2], vals[-1]
    if prev == 0:
        raise ValueError('FRED SP500 previous close is zero')
    return (last - prev) / prev * 100.0

def macro():
    out={'sources':{}}
    try:
        vix,_ = nasdaq_index('VIX'); out['vix']=vix; out['sources']['vix']='Source: Nasdaq public index quote endpoint · delay shown by Nasdaq when available'
    except Exception as nasdaq_err:
        try:
            pd = (nasdaq_info('VIXY').get('primaryData') or {})
            out['vix'] = clean_num(pd.get('lastSalePrice'))
            out['sources']['vix'] = 'Source: Nasdaq VIX index endpoint failed; fallback uses Nasdaq VIXY ETF last sale as volatility proxy'
        except Exception as etf_err:
            try:
                out['vix'] = fred_vix_latest()
                out['sources']['vix'] = 'Source: FRED VIXCLS daily close (fallback from Nasdaq index and VIXY ETF sources)'
            except Exception as fred_err:
                out['sources']['vix']=f'Source failed: Nasdaq VIX — {nasdaq_err}; Nasdaq VIXY ETF — {etf_err}; FRED VIXCLS — {fred_err}'
    try:
        _,pct = nasdaq_index('SPX'); out['sp500Change']=pct; out['sources']['sp500Change']='Source: Nasdaq public S&P 500 index quote endpoint · delay shown by Nasdaq when available'
    except Exception as nasdaq_err:
        try:
            pd = (nasdaq_info('SPY').get('primaryData') or {})
            out['sp500Change'] = clean_num(pd.get('percentageChange'))
            out['sources']['sp500Change'] = 'Source: Nasdaq S&P 500 index endpoint failed; fallback uses Nasdaq SPY ETF daily % change as S&P 500 proxy'
        except Exception as etf_err:
            try:
                out['sp500Change'] = fred_sp500_daily_change_pct()
                out['sources']['sp500Change'] = 'Source: FRED SP500 daily close % change (fallback from Nasdaq index and SPY ETF sources)'
            except Exception as fred_err:
                out['sources']['sp500Change']=f'Source failed: Nasdaq S&P 500 — {nasdaq_err}; Nasdaq SPY ETF — {etf_err}; FRED SP500 — {fred_err}'
    try:
        y2,y10=treasury_latest(); out.update(twoYear=y2,tenYear=y10,spread=y10-y2)
        src='Source: U.S. Department of the Treasury daily yield curve'; out['sources'].update(twoYear=src,tenYear=src,spread=src)
    except Exception as e:
        msg=f'Source failed: U.S. Treasury — {e}'; out['sources'].update(twoYear=msg,tenYear=msg,spread=msg)
    return out

def fed():
    url='https://www.federalreserve.gov/feeds/press_all.xml'; root=ET.fromstring(fetch(url,1800)); items=[]
    for it in root.findall('.//item')[:10]:
        items.append({'title':it.findtext('title'),'link':it.findtext('link'),'published':it.findtext('pubDate')})
    return {'items':items,'updatedAt':int(time.time()*1000)}

class Handler(SimpleHTTPRequestHandler):
    def __init__(self,*a,**kw): super().__init__(*a,directory=str(ROOT),**kw)

    def translate_path(self, path):
        path = path.split('?', 1)[0].split('#', 1)[0]
        if path in ('/', '/index.html'):
            return str(ROOT / 'index(30).html')
        return super().translate_path(path)

    def send_json(self,obj,status=200):
        data=json.dumps(obj).encode(); self.send_response(status); self.send_header('Content-Type','application/json; charset=utf-8'); self.send_header('Cache-Control','no-store'); self.send_header('Content-Length',str(len(data))); self.end_headers(); self.wfile.write(data)
    def do_GET(self):
        p=urlparse(self.path)
        if not p.path.startswith('/api/'): return super().do_GET()
        try:
            if p.path=='/api/health': return self.send_json({'ok':True,'service':'jackies-planner','timestamp':int(time.time()*1000)})
            if p.path=='/api/stock':
                q=parse_qs(p.query); sym=(q.get('symbol') or [''])[0].upper(); rng=(q.get('range') or ['1d'])[0]
                if not sym: return self.send_json({'error':'Missing ticker symbol'},400)
                return self.send_json(stock(sym,rng))
            if p.path=='/api/macro': return self.send_json(macro())
            if p.path=='/api/fed': return self.send_json(fed())
            return self.send_json({'error':'Unknown API route'},404)
        except (HTTPError,URLError,TimeoutError,ValueError,KeyError,ET.ParseError) as e: return self.send_json({'error':f'Public source failed: {e}'},502)
        except Exception as e: return self.send_json({'error':f'Unexpected data error: {e}'},500)

if __name__=='__main__':
    host = os.getenv('HOST', '127.0.0.1')
    port = int(os.getenv('PORT', '4173'))
    public_host = 'localhost' if host in ('127.0.0.1', '0.0.0.0') else host
    print(f"Jackie's Planner: http://{public_host}:{port}/index.html")
    ThreadingHTTPServer((host, port), Handler).serve_forever()
