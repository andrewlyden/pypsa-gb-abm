"""NESO's trades on the interconnectors by month: Elexon DISBSAD (NESO's balancing services adjustments outside the BM),
assets whose prefix names an interconnector (IFD/IFG, I2D/I2G, ILD/ILG, IND/ING, IBD/IBG, IVD/IVG), split by side
(NESO buys: volume > 0; NESO sells: volume < 0) and by the system flag (system-flagged: constraints; else energy).
Public Elexon Insights API, no key, one day per request.

    python scripts/fetch_neso_ic_trades.py 2025 [OUTDIR]

writes data/outturn/neso_ic_trades_<year>.csv (month, side, flag, TWh, cost GBP m, volume-weighted price GBP/MWh).
"""
import json, sys, time, urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path
import pandas as pd

B = "https://data.elexon.co.uk/bmrs/api/v1/datasets/DISBSAD"
IC = r"^I[FNBV2L][DG]$"


def get_day(d):
    e = d + timedelta(days=1)
    url = f"{B}?from={d}T00:00Z&to={e}T00:00Z&format=json"
    for k in range(5):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "research-client"}),
                                        timeout=90) as r:
                return json.loads(r.read())["data"]
        except Exception:
            time.sleep(5 * (k + 1))
    raise RuntimeError(url)


def main():
    y = int(sys.argv[1])
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(__file__).resolve().parents[1] / "data" / "outturn"
    days = [date(y, 1, 1) + timedelta(days=i) for i in range((date(y + 1, 1, 1) - date(y, 1, 1)).days)]
    with ThreadPoolExecutor(6) as ex:
        recs = [r for day in ex.map(get_day, days) for r in day]
    d = pd.DataFrame(recs).drop_duplicates(["settlementDate", "settlementPeriod", "id"])
    d = d[d.settlementDate.str.startswith(str(y))]
    d = d[d.assetId.astype(str).str.split("-").str[0].str.match(IC, na=False)].copy()
    d["month"] = d.settlementDate.str[:7]
    d["side"] = d.volume.gt(0).map({True: "buy", False: "sell"})
    d["flag"] = d.soFlag.map({True: "system", False: "energy"})
    d["mwh"] = d.volume.abs()          # MWh in the settlement period: 2025 totals match NESO's own trading data
    #                                    (1.04 TWh bought, docs/evidence.md)
    g = d.groupby(["month", "side", "flag"]).agg(twh=("mwh", "sum"), cost_m=("cost", "sum"),
                                                 vol=("volume", "sum")).reset_index()
    g["price"] = (g.cost_m / g.vol).round(2)
    g = g.drop(columns="vol")
    g["twh"] /= 1e6
    g["cost_m"] /= 1e6
    g.round({"twh": 5, "cost_m": 4}).to_csv(out / f"neso_ic_trades_{y}.csv", index=False)
    s = g.groupby(["side", "flag"]).twh.sum().round(3)
    print(y, s.to_dict())


if __name__ == "__main__":
    main()
