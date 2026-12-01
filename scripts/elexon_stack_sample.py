"""Fetch Elexon system-price stacks (accepted offers and bids: unit, final price, SO/STOR/CADL flags, NIV- and
PAR-adjusted volumes) for one day in seven of 2025, and the BMU reference. Usage: python scripts/elexon_stack_sample.py RAWDIR
(resumable; raw files are not kept in the repo). Source: Elexon Insights API, balancing/settlement/stack and
reference/bmunits (BMRS licence). Summarised by scripts/elexon_stack_analysis.py."""
import sys
RAW = sys.argv[1] if len(sys.argv) > 1 else 'stack_raw'
import json, time, urllib.request, sys, os
import pandas as pd
os.makedirs(RAW, exist_ok=True)
if not os.path.exists(f"{RAW}/bmunits.json"):
    req = urllib.request.Request("https://data.elexon.co.uk/bmrs/api/v1/reference/bmunits/all", headers={"User-Agent": "ukabm-data"})
    with urllib.request.urlopen(req, timeout=120) as r:
        open(f"{RAW}/bmunits.json", "wb").write(r.read())
API = "https://data.elexon.co.uk/bmrs/api/v1/balancing/settlement/stack/all/{side}/{d}/{sp}"
days = pd.date_range("2025-01-03", "2025-12-31", freq="7D")
keep = ["settlementDate", "settlementPeriod", "id", "soFlag", "storProviderFlag", "cadlFlag", "repricedIndicator",
        "originalPrice", "finalPrice", "volume", "nivAdjustedVolume", "parAdjustedVolume", "reserveScarcityPrice"]
for d in days:
    ds = d.strftime("%Y-%m-%d"); out = f"{RAW}/stack_{ds}.csv"
    if os.path.exists(out):
        continue
    rows = []
    nsp = 50 if d.strftime("%m-%d") == "10-26" else (46 if d.strftime("%m-%d") == "03-30" else 48)
    for sp in range(1, nsp + 1):
        for side in ("offer", "bid"):
            for attempt in range(4):
                try:
                    req = urllib.request.Request(API.format(side=side, d=ds, sp=sp), headers={"User-Agent": "ukabm-data"})
                    with urllib.request.urlopen(req, timeout=60) as r:
                        data = json.loads(r.read()).get("data", [])
                    break
                except Exception as e:
                    time.sleep(2 + 3 * attempt); data = []
            for x in data:
                rows.append({**{k: x.get(k) for k in keep}, "side": side})
    pd.DataFrame(rows).to_csv(out, index=False)
    print(ds, len(rows), flush=True)
print("done")
