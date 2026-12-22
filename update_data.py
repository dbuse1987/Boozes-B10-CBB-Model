import datetime
import io
import sys
import pandas as pd
import requests

URL = "https://barttorvik.com/2027_team_results.csv"  # 2026-27 season

r = requests.get(URL, timeout=60, headers={"User-Agent": "big-ten-predictor (personal project)"})
r.raise_for_status()
if r.text.lstrip().startswith("<"):
    sys.exit("Got a web page instead of a CSV (the site may be blocking automated requests).")

df = pd.read_csv(io.StringIO(r.text), index_col=False)
df.columns = [c.strip().lower() for c in df.columns]
tempo = next((c for c in ("adjt", "adj. t.", "adj_t", "adjtempo") if c in df.columns), None)
missing = [c for c in ("team", "conf", "adjoe", "adjde") if c not in df.columns]
if missing or tempo is None:
    sys.exit(f"Column names differ from expected. Found: {list(df.columns)}")

big = df[df["conf"] == "B10"][["team", "adjoe", "adjde", tempo]].copy()
big.columns = ["team", "adj_off", "adj_def", "tempo"]
ok = (
    len(big) == 18
    and big[["adj_off", "adj_def"]].apply(lambda s: s.between(60, 160)).all().all()
    and big["tempo"].between(50, 90).all()
)
if not ok:
    sys.exit("Data looks wrong, so teams.csv was left unchanged:\n" + big.to_string())

big["updated"] = datetime.date.today().isoformat()
big.to_csv("teams.csv", index=False)
print("Saved 18 teams")
