"""
NSE + BSE Auto Screener  ->  screener.html (interactive, dark UI)
Install:  pip install pandas requests yfinance
Run:      python screener.py            (scans everything, opens screener.html)
Daily:    schedule with cron / Task Scheduler after 4 PM IST.
"""
import io, json, webbrowser, requests, pandas as pd, yfinance as yf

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

def universe():
    n = nse_universe()
    try:
        b = bse_universe()
        b = b[~b["isin"].isin(n["isin"])]                  # BSE-only stocks (no NSE listing)
    except Exception as e:
        print("BSE list failed, continuing with NSE only:", e); b = n.iloc[0:0]
    return pd.concat([n, b], ignore_index=True)

def pct(c, n):
    return round((c.iloc[-1] / c.iloc[-1 - n] - 1) * 100, 2) if len(c) > n else None

def scan(u, chunk=400):
    rows, meta = [], u.set_index("ticker")
    tickers = list(meta.index)
    for i in range(0, len(tickers), chunk):
        part = tickers[i:i + chunk]
        print(f"Downloading {i + len(part)}/{len(tickers)}")
        data = yf.download(part, period="5mo", interval="1d", group_by="ticker",
                           threads=True, progress=False, auto_adjust=False)
        for t in part:
            try:
                x = data[t].dropna(subset=["Close"]); c, v = x["Close"], x["Volume"]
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
<title>Market Screener</title><style>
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
<div class=sub style="font-size:12px">BTST score (max 5): day gain 1.5%+, volume 1.5x average, close in top 20% of day range, close above 20-day high, close above 20-day average with positive week. SL = day low, Target = 1.5x risk. Top 15 stocks of your current filter and sort are shown in green boxes (#1 to #15). Rule-based screen only, not investment advice.</div><div class=f>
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
<label>&nbsp;<button onclick="R()">Apply</button></label></div>
<div class=w><table><thead><tr><th>Stock<th>Price<th>1D %<th>Volume<th>Vol×<th>Weekly %<th>Monthly %<th>Quarterly %<th>BTST ★<th>SL ₹<th>Target ₹</tr></thead>
<tbody id=t></tbody></table></div>
<script>
const D=__DATA__,G="__TS__";let key="d";
const $=i=>document.getElementById(i),n=i=>$(i).value===""?null:+$(i).value;
const H=x=>x.w>=3&&x.m>=8&&x.q>=15;const c=x=>x==null?"<small>–</small>":`<span class="${x>=0?'g':'r'}">${x>0?'+':''}${x}%</span>`;
function P(o){["d","w","m","q3","vr","p","v","sc"].forEach(i=>$(i).value="");$("s").value=o.sort||"d";
 for(const k in o)if(k!="sort")$(k=="q"?"q3":k).value=o[k];R()}
function R(){const q=$("q").value.toLowerCase(),e=$("e").value,f={p:n("p"),v:n("v"),vr:n("vr"),d:n("d"),w:n("w"),m:n("m"),q:n("q3"),sc:n("sc")};
 key=$("s").value;
 let r=D.filter(x=>(!q||(x.s+x.n).toLowerCase().includes(q))&&(!e||x.e==e)&&
  Object.entries(f).every(([k,v])=>v==null||(x[k]!=null&&x[k]>=v)));
 r.sort((a,b)=>(b[key]??-1e9)-(a[key]??-1e9));
 $("sub").textContent=`${r.length} of ${D.length} stocks match · data as of ${G} · v3`;
 $("t").innerHTML=r.slice(0,500).map((x,i)=>`<tr class="${i<15?'top':''}"><td><b class="${x.d>=0?'g':'r'}">${x.s}</b>${i<15?'<span class=tag>#'+(i+1)+'</span>':''} <small>${x.e} · ${x.n.slice(0,26)}</small>
 <td>₹${x.p.toLocaleString("en-IN")}<td>${c(x.d)}<td>${x.v.toLocaleString("en-IN")}
 <td>${x.vr??"–"}<td>${c(x.w)}<td>${c(x.m)}<td>${c(x.q)}<span class=bar style="width:${Math.min(Math.max(x.q||0,0),60)}px"></span><td>${"★".repeat(x.sc)}<small> ${x.sc}/5</small><td>${x.sl}<td>${x.tg}`).join("")}
document.querySelectorAll("th").forEach((h,i)=>h.onclick=()=>{const k=[0,"p","d","v","vr","w","m","q","sc"][i];if(k){$("s").value=k;R()}});
P({d:0,w:0,m:0,q:0});
</script>"""

if __name__ == "__main__":
    import datetime as dt
    rows = scan(universe())
    html = HTML.replace("__DATA__", json.dumps(rows)).replace("__TS__", dt.datetime.now().strftime("%d %b %Y %H:%M"))
    open("index.html", "w", encoding="utf-8").write(html)
    print(f"Done: {len(rows)} stocks -> index.html")
    import os
    if not os.getenv("CI"): webbrowser.open("index.html")
