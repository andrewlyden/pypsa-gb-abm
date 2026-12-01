"""Accepted Balancing Mechanism volumes by BM unit type, side and flag (system-flagged vs energy), by day: Elexon BOAV
(acceptance volumes) joined to BOALF (acceptance flags) on BM unit and acceptance number. Public Elexon Insights API, no
key. Units classed as in scripts/elexon_stack_analysis.py (fuel type, else names: battery operators). Writes one CSV per
day to OUTDIR; data/outturn/bm_volumes_by_type_2025.csv is the monthly sum.

    python scripts/fetch_bm_volumes_by_type.py 2025-01-01 2025-12-31 OUTDIR
"""
import json, sys, time, urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import pandas as pd

B = "https://data.elexon.co.uk/bmrs/api/v1"
OUT = Path(sys.argv[3]) if len(sys.argv) > 3 else Path("boav_raw")


def get(url, tries=5):
    for t in range(tries):
        try:
            with urllib.request.urlopen(url, timeout=120) as r:
                return json.load(r)
        except Exception as e:
            time.sleep(3 * (t + 1))
    raise RuntimeError(url)


def cls_table():
    f = OUT / "bmunits.json"
    if not f.exists():
        f.write_text(json.dumps(get(f"{B}/reference/bmunits/all")))
    bm = pd.DataFrame(json.loads(f.read_text()))

    def cls(r):
        f = r["fuelType"] if isinstance(r["fuelType"], str) else None
        n = f"{r['bmUnitName'] or ''} {r['leadPartyName'] or ''}".lower()
        if f in ("CCGT", "OCGT", "PS", "NPSHYD", "WIND", "BIOMASS", "NUCLEAR", "COAL"): return f
        if f and f.startswith("INT") or r["bmUnitType"] == "I": return "IC"
        if any(k in n for k in ("bess", "battery", "storage", "energy park", "zenobe", "harmony", "gresham", "field",
                                "statkraft flex", "arenko", "pivot", "gridbeyond")): return "battery"
        if r["bmUnitType"] == "V": return "virtual"
        if f == "OTHER": return "other"
        return "unknown"
    bm["cls"] = bm.apply(cls, axis=1)
    return dict(zip(bm.elexonBmUnit, bm.cls))


def day(d, fuel):
    f = OUT / f"{d}.csv"
    if f.exists():
        return
    nxt = (pd.Timestamp(d) + pd.Timedelta(days=1)).strftime("%Y-%m-%d")
    # acceptances with delivery on day d (settlement date d); BOALF by time window, a day either side of the period
    fl = []
    for a, b in ((pd.Timestamp(d) - pd.Timedelta(hours=2), pd.Timestamp(d) + pd.Timedelta(hours=12)),
                 (pd.Timestamp(d) + pd.Timedelta(hours=12), pd.Timestamp(nxt) + pd.Timedelta(hours=2))):
        fl += get(f"{B}/datasets/BOALF?from={a:%Y-%m-%dT%H:%MZ}&to={b:%Y-%m-%dT%H:%MZ}&format=json")["data"]
    so = {(x["bmUnit"], x["acceptanceNumber"]): bool(x["soFlag"]) for x in fl}
    rows = []
    for side in ("offer", "bid"):
        for x in get(f"{B}/balancing/settlement/acceptance/volumes/all/{side}/{d}?format=json")["data"]:
            rows.append((fuel.get(x["bmUnit"], "unknown"), side, so.get((x["bmUnit"], x["acceptanceId"])),
                         float(x["totalVolumeAccepted"] or 0.0)))
    t = pd.DataFrame(rows, columns=["cls", "side", "so_flag", "mwh"])
    t["so_flag"] = t.so_flag.map({True: "so", False: "energy"}).fillna("unmatched")
    t.groupby(["cls", "side", "so_flag"]).mwh.sum().reset_index().to_csv(f, index=False)


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    fuel = cls_table()
    days = [x.strftime("%Y-%m-%d") for x in pd.date_range(sys.argv[1], sys.argv[2])]
    with ThreadPoolExecutor(4) as ex:
        for _ in ex.map(lambda d: day(d, fuel), days):
            pass
    print("done", len(list(OUT.glob("2025-*.csv"))))
