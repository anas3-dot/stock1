"""
NSE + BSE Auto Screener  ->  screener.html (interactive, dark UI)
Install:  pip install pandas requests yfinance
Run:      python screener.py            (scans everything, opens screener.html)
Daily:    schedule with cron / Task Scheduler after 4 PM IST.
"""
import io, json, os, webbrowser, datetime as dt, requests, pandas as pd, yfinance as yf

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36",
      "Accept-Language": "en-US,en;q=0.9"}

def nse_universe():
    s = requests.Session(); s.headers.update(UA)
    s.get("https://www.nseindia.com", timeout=20)          # cookie warm-up
    r = s.get("https://nsearchives.nseindia.com/content/equities/EQUITY_L.csv", timeout=30)
    d = pd.read_csv(io.StringIO(r.text)); d.columns = [c.strip() for c in d.columns]
    d = d[d["SERIES"].str.strip() == "EQ"]
    return pd.DataFrame({"name": d["NAME OF COMPANY"], "isin": d["ISIN NUMBER"],
                         "symbol": d["SYMBOL"], "ticker": d["SYMBOL"] + ".NS", "ex": "NSE"})

def bse_universe():
    url = ("https://api.bseindia.com/BseIndiaAPI/api/ListofScripData/w"
           "?Group=&Scripcode=&industry=&segment=Equity&status=Active")
    h = {**UA, "Referer": "https://www.bseindia.com/", "Origin": "https://www.bseindia.com"}
    d = pd.DataFrame(requests.get(url, headers=h, timeout=30).json())
    return pd.DataFrame({"name": d["Issuer_Name"], "isin": d["ISIN_NUMBER"],
                         "symbol": d["scrip_id"], "ticker": d["SCRIP_CD"].astype(str) + ".BO", "ex": "BSE"})

def nse_live():
    """Live price/volume/high/low straight from nseindia.com (Nifty Total Market = ~750 stocks)."""
    s = requests.Session()
    s.headers.update({**UA, "Accept": "application/json",
                      "Referer": "https://www.nseindia.com/market-data/live-equity-market"})
    s.get("https://www.nseindia.com", timeout=20)
    j = s.get("https://www.nseindia.com/api/equity-stockIndices",
              params={"index": "NIFTY TOTAL MARKET"}, timeout=30).json()
    try: tdate = dt.datetime.strptime(j["timestamp"][:11], "%d-%b-%Y").date()
    except Exception: tdate = dt.datetime.now(dt.timezone(dt.timedelta(hours=5, minutes=30))).date()
    live = {}
    for d in j["data"]:
        if d["symbol"].startswith("NIFTY") or not d.get("lastPrice"): continue
        live[d["symbol"]] = {"Open": float(d.get("open") or 0), "High": float(d.get("dayHigh") or 0),
                             "Low": float(d.get("dayLow") or 0), "Close": float(d["lastPrice"]),
                             "Volume": float(d.get("totalTradedVolume") or 0)}
    if len(live) < 100: raise ValueError("NSE returned too little data")
    return live, tdate

def universe():
    try:
        u = _universe(); u.to_csv("universe.csv", index=False); return u
    except Exception as e:
        print("Stock list fetch failed, using saved copy:", e)
        return pd.read_csv("universe.csv")

def _universe():
    n = nse_universe()
    try:
        b = bse_universe()
        b = b[~b["isin"].isin(n["isin"])]                  # BSE-only stocks (no NSE listing)
    except Exception as e:
        print("BSE list failed, continuing with NSE only:", e); b = n.iloc[0:0]
    return pd.concat([n, b], ignore_index=True)

def pct(c, n):
    return round((c.iloc[-1] / c.iloc[-1 - n] - 1) * 100, 2) if len(c) > n else None

def scan(u, live=None, tdate=None, chunk=400):
    rows, meta = [], u.set_index("ticker")
    tickers = list(meta.index)
    for i in range(0, len(tickers), chunk):
        part = tickers[i:i + chunk]
        print(f"Downloading {i + len(part)}/{len(tickers)}")
        data = yf.download(part, period="5mo", interval="1d", group_by="ticker",
                           threads=True, progress=False, auto_adjust=False)
        for t in part:
            try:
                x = data[t].dropna(subset=["Close"])
                lv = live.get(meta.at[t, "symbol"]) if live and t.endswith(".NS") else None
                if lv:                                   # put NSE's live candle on top of Yahoo history
                    if len(x) and x.index[-1].date() == tdate: x = x.iloc[:-1]
                    x = x.reset_index(drop=True); x.loc[len(x)] = pd.Series(lv)
                c, v = x["Close"], x["Volume"]
                if len(c) < 6: continue
                avg = v.iloc[-21:-1].mean()
                hh, ll, cl = x["High"], x["Low"], c.iloc[-1]
                rng = hh.iloc[-1] - ll.iloc[-1]
                cp = (cl - ll.iloc[-1]) / rng if rng > 0 else 0.5
                vr = v.iloc[-1] / avg if avg else 0
                sc = sum([(pct(c, 1) or 0) >= 1.5, vr >= 1.5, cp >= 0.8, cl > hh.iloc[-21:-1].max(),
                          cl > c.iloc[-20:].mean() and (pct(c, 5) or 0) > 0])
                sl = round(float(ll.iloc[-1]), 2)
                b = {"sc": int(sc), "sl": sl, "tg": round(float(cl) + 1.5 * (float(cl) - sl), 2)}
                rows.append({"s": meta.at[t, "symbol"], "n": meta.at[t, "name"], "e": meta.at[t, "ex"],
                             "p": round(c.iloc[-1], 2), "d": pct(c, 1), "v": int(v.iloc[-1]),
                             "vr": round(v.iloc[-1] / avg, 2) if avg else None,
                             "w": pct(c, 5), "m": pct(c, 21), "q": pct(c, 63), **b})
            except Exception:
                continue
    return rows

HTML = """<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>Market Screener</title><link rel=manifest href=manifest.json><meta name=theme-color content="#3b5bdb"><link rel=apple-touch-icon href=icon-192.png><meta name=apple-mobile-web-app-capable content=yes><meta name=mobile-web-app-capable content=yes><style>
:root{--bg:#f4f6fb;--card:#ffffff;--b:#e1e6f0;--t:#14182b;--m:#6a7592;--g:#0f9d58;--r:#e5384d;--a:#3b5bdb}
*{box-sizing:border-box}body{margin:0;background:radial-gradient(1200px 600px at 10% -10%,#e3eaff,transparent),var(--bg);
color:var(--t);font:700 14px system-ui,sans-serif;padding:20px}
h1{margin:0 0 4px;font-size:26px;background:linear-gradient(90deg,#6c8cff,#22d38a);-webkit-background-clip:text;color:transparent}
.sub{color:var(--m);margin-bottom:16px}.f{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:10px;
background:var(--card);border:1px solid var(--b);border-radius:14px;padding:14px;margin-bottom:14px}
label{display:flex;flex-direction:column;gap:4px;color:var(--m);font-size:11px;text-transform:uppercase;letter-spacing:.05em}
input,select{background:#fff;border:1px solid var(--b);color:var(--t);border-radius:8px;padding:8px}
button{background:var(--a);border:0;color:#fff;border-radius:8px;padding:8px 12px;cursor:pointer;font-weight:600}
.chips{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:12px}.chip{background:var(--card);border:1px solid var(--b);
border-radius:20px;padding:6px 12px;cursor:pointer;color:var(--m)}.chip:hover{color:var(--t);border-color:var(--a)}
.w{overflow:auto;border:1px solid var(--b);border-radius:14px;background:var(--card);max-height:70vh}
table{border-collapse:separate;border-spacing:0;width:100%}th,td{padding:9px 12px;text-align:right;white-space:nowrap;border-bottom:1px solid #edf0f7}
th{position:sticky;top:0;background:#f0f3fa;color:var(--m);cursor:pointer;font-size:12px}
td:first-child,th:first-child{text-align:left}tr:hover td{background:#f5f8ff}
.g{color:var(--g)}.r{color:var(--r)}small{color:var(--m)}
.bar{display:inline-block;height:6px;border-radius:3px;background:var(--g);vertical-align:middle;margin-left:6px}
input,select,button{font-weight:700}
tr.top td{background:linear-gradient(90deg,#d6f5e4,#eefbf3);border-top:2px solid var(--g);border-bottom:2px solid var(--g);font-size:15px}
tr.top td:first-child{border-left:2px solid var(--g);border-radius:12px 0 0 12px}
tr.top td:last-child{border-right:2px solid var(--g);border-radius:0 12px 12px 0}
tr.top:hover td{background:#c8f0da}
.tag{background:var(--g);color:#fff;border-radius:10px;padding:2px 8px;font-size:10px;margin-left:6px;box-shadow:0 0 10px rgba(15,157,88,.6)}
td:first-child,th:first-child{position:sticky;left:0;z-index:1}td:first-child{background:var(--card)}th:first-child{z-index:3}
summary{list-style:none}summary::-webkit-details-marker{display:none}
@media(max-width:600px){body{padding:12px}th,td{padding:8px 7px;font-size:12px}.nm{display:none}h1{font-size:22px}tr.top td{font-size:13px}}
</style>
<h1>📈 NSE + BSE Screener</h1><div class=sub id=sub></div>
<div class=chips>
<span class=chip onclick="P({d:0,w:0,m:0,q:0})">🚀 Up in all timeframes</span>
<span class=chip onclick="P({d:0,vr:2})">🔊 Volume shockers</span>
<span class=chip onclick="P({w:5,m:10})">⚡ Strong momentum</span>
<span class=chip onclick="P({q:20,m:5})">🏆 Quarterly leaders</span>
<span class=chip onclick="P({w:3,m:8,q:15,sort:'q'})">🔥 High Growth Spotlight</span>
<span class=chip onclick="P({sc:4,p:20,v:100000,vr:1,sort:'sc'})">🌙 BTST Calls</span>
<span class=chip onclick="P({})">✖ Reset</span></div>
<div class=sub style="font-size:12px">BTST score (max 5): day gain 1.5%+, volume 1.5x average, close in top 20% of day range, close above 20-day high, close above 20-day average with positive week. SL = day low, Target = 1.5x risk. Top 15 stocks of your current filter and sort are shown in green boxes (#1 to #15). Rule-based screen only, not investment advice.</div><details id=fd open><summary class=chip style="display:inline-block;margin-bottom:10px">⚙ Filters</summary><div class=f>
<label>Search<input id=q placeholder="symbol / name"></label>
<label>Exchange<select id=e><option value="">All</option><option>NSE</option><option>BSE</option></select></label>
<label>Min price ₹<input id=p type=number></label><label>Min volume<input id=v type=number></label>
<label>Vol / 20d avg ≥<input id=vr type=number step=.1></label>
<label>1D change % ≥<input id=d type=number step=.1></label>
<label>BTST score ≥<input id=sc type=number></label>
<label>Weekly % ≥<input id=w type=number step=.1></label>
<label>Monthly % ≥<input id=m type=number step=.1></label>
<label>Quarterly % ≥<input id=q3 type=number step=.1></label>
<label>Sort by<select id=s><option value=d>1D %</option><option value=w>Weekly %</option><option value=m>Monthly %</option>
<option value=q>Quarterly %</option><option value=sc>BTST score</option><option value=v>Volume</option><option value=vr>Vol ratio</option><option value=p>Price</option></select></label>
<label>&nbsp;<button onclick="R()">Apply</button></label></div></details>
<div class=w><table><thead><tr><th>Stock<th>Price<th>1D %<th>Volume<th>Vol×<th>Weekly %<th>Monthly %<th>Quarterly %<th>BTST ★<th>SL ₹<th>Target ₹</tr></thead>
<tbody id=t></tbody></table></div>
<script>
let D=__DATA__,G="__TS__";let key="d";
const $=i=>document.getElementById(i),n=i=>$(i).value===""?null:+$(i).value;
const H=x=>x.w>=3&&x.m>=8&&x.q>=15;const c=x=>x==null?"<small>–</small>":`<span class="${x>=0?'g':'r'}">${x>0?'+':''}${x}%</span>`;
function P(o){["d","w","m","q3","vr","p","v","sc"].forEach(i=>$(i).value="");$("s").value=o.sort||"d";
 for(const k in o)if(k!="sort")$(k=="q"?"q3":k).value=o[k];R()}
function R(){const q=$("q").value.toLowerCase(),e=$("e").value,f={p:n("p"),v:n("v"),vr:n("vr"),d:n("d"),w:n("w"),m:n("m"),q:n("q3"),sc:n("sc")};
 key=$("s").value;
 let r=D.filter(x=>(!q||(x.s+x.n).toLowerCase().includes(q))&&(!e||x.e==e)&&
  Object.entries(f).every(([k,v])=>v==null||(x[k]!=null&&x[k]>=v)));
 r.sort((a,b)=>(b[key]??-1e9)-(a[key]??-1e9));
 $("sub").textContent=`${MO()?"🟢 LIVE · auto-refresh":"⚪ Market closed"} · ${r.length} of ${D.length} stocks match · updated ${G} · v5`;
 $("t").innerHTML=r.slice(0,500).map((x,i)=>`<tr class="${i<15?'top':''}"><td><b class="${x.d>=0?'g':'r'}">${x.s}</b>${i<15?'<span class=tag>#'+(i+1)+'</span>':''} <small>${x.e}</small><small class=nm> · ${x.n.slice(0,26)}</small>
 <td>₹${x.p.toLocaleString("en-IN")}<td>${c(x.d)}<td>${x.v.toLocaleString("en-IN")}
 <td>${x.vr??"–"}<td>${c(x.w)}<td>${c(x.m)}<td>${c(x.q)}<span class=bar style="width:${Math.min(Math.max(x.q||0,0),60)}px"></span><td>${"★".repeat(x.sc)}<small> ${x.sc}/5</small><td>${x.sl}<td>${x.tg}`).join("")}
document.querySelectorAll("th").forEach((h,i)=>h.onclick=()=>{const k=[0,"p","d","v","vr","w","m","q","sc"][i];if(k){$("s").value=k;R()}});
P({d:0,w:0,m:0,q:0});
if(innerWidth<700)$("fd").open=false;
function MO(){const t=new Date(Date.now()+(new Date().getTimezoneOffset()+330)*60000),m=t.getHours()*60+t.getMinutes();return t.getDay()>0&&t.getDay()<6&&m>=555&&m<=930}
async function L(){try{const r=await fetch("data.json?t="+Date.now(),{cache:"no-store"});const j=await r.json();D=j.rows;G=j.ts;R()}catch(e){}}
setInterval(L,120000);document.addEventListener("visibilitychange",()=>{if(!document.hidden)L()});L();
if("serviceWorker" in navigator)navigator.serviceWorker.register("sw.js");
</script>"""

ICONS = {"icon-192.png": "iVBORw0KGgoAAAANSUhEUgAAAMAAAADAAgMAAAAvsoSUAAAADFBMVEX////W3fdifOI7W9vGSPL6AAAC3UlEQVR42u2Yr3LbQBDGP8mpm46JQUBZAgpc1FfQAxR4pqCkILgFzhvYL1FWYJopaGlJnUfwAxioLNMxCPDUTmzdBpx0f6S70x7tnJBH9k/3fbt7qz1nhLgrRwISkIAEJCABCUhAAv4r4Pile49CV4EXn1u3gsABQBsJAjspwkKCwLrRna3UvaDpB2X0PS9Kd+rTPjYP4i42cdHATxZQOPwHgavYWrqIBV7FArk2MeZF6dc0Ehj+uJ1G7QciolsAwJxVfACAD7F7+hALbOyk5/wqYpoW8mdqy2V9R0sxkM9lS9rHdj7pOeMDbc99HurMZoK7Qv08vqR9bLvfxgLLtqQe0001D07MFZrHnXEl7WPfcVsO8PSx49mQ5CjvBWb6fVNHaBR4A1XG1xUAnFtA7vL5z/J80ROlLUA3pudPPVt0YShYNG3j0u9ByPxrz/nJAjqSngClSagWPvZ7uAcAfDM8Z+HElQCaOG0B4DoDMPWbrlvcTHkmWhhtqWO6qp8zauCcqETunzV2ap/U8Ijo0QhSJ0qbRumNzvPwb+lPnOrSI6LSepO4JQlj70rPqzBgvD1mjecgYIgdVbDq2m16CQATmbujexhwWPgtnV+7PLckVQCQ61mv67kF7KRsbb3jueVhI2UPi8B40k3b3Jg/LykoqWqqSGmahyUdAWAIaE1FWFKpVKx9nu0Vlmr7TuqpG8EVhI68KDyeLdMHQ8Xa49mSdDIiP/F5Rnv6f1fLK9yeLUmFqWIN4GUYqMwmSQe3Z9PDvkmbHCiLusD9Hko7kGu9mmeFpdo1AIC3ejX3ClafJyL6unKtoCeBx3MAecU/Wt775nkf8AAAb/oPN3baVr2juPIgBiwLWtLRV/8+4AQAryOArZ0276U8/Lkyh03mEX8Y85/AuJ5b2MCZ52ToTdyBlTY7cYy0GZLyglF5Vi2Vri4UagLiO+f3/Weg9IdUAhKQgAQkIAEJSEDc9Qx9+FOdN78vugAAAABJRU5ErkJggg==", "icon-512.png": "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"}
SW = ('const C="scr-v1";self.addEventListener("install",e=>self.skipWaiting());'
      'self.addEventListener("activate",e=>e.waitUntil(clients.claim()));'
      'self.addEventListener("fetch",e=>{if(e.request.method!=="GET")return;'
      'e.respondWith(fetch(e.request).then(r=>{const c=r.clone();caches.open(C).then(x=>x.put(e.request,c));return r})'
      '.catch(()=>caches.match(e.request)))});')

def write_app_files():
    import base64
    for n, b in ICONS.items(): open(n, "wb").write(base64.b64decode(b))
    open("sw.js", "w").write(SW)
    json.dump({"name": "Market Screener", "short_name": "Screener", "start_url": "./", "scope": "./",
               "display": "standalone", "background_color": "#ffffff", "theme_color": "#3b5bdb",
               "icons": [{"src": n, "sizes": n.split("-")[1][:-4] + "x" + n.split("-")[1][:-4], "type": "image/png"} for n in ICONS]},
              open("manifest.json", "w"))

if __name__ == "__main__":
    import datetime as dt
    live, tdate, SRC = None, None, "Yahoo Finance"
    try:
        live, tdate = nse_live(); SRC = "NSE India live + Yahoo history"
    except Exception as e:
        print("NSE live failed, using Yahoo only:", e)
    rows = scan(universe(), live, tdate)
    TS = dt.datetime.now(dt.timezone(dt.timedelta(hours=5, minutes=30))).strftime("%d %b %Y %H:%M IST") + " · " + SRC
    json.dump({"ts": TS, "rows": rows}, open("data.json", "w"))
    html = HTML.replace("__DATA__", json.dumps(rows)).replace("__TS__", TS)
    open("index.html", "w", encoding="utf-8").write(html)
    write_app_files()
    print(f"Done: {len(rows)} stocks -> index.html")
    import os
    if not os.getenv("CI"): webbrowser.open("index.html")
