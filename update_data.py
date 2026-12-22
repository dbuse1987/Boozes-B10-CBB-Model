import datetime
import os
import sys
import pandas as pd
import requests

API = "https://api.collegebasketballdata.com"
SEASON = 2027  # 2026-27
TEAMS = ["Illinois", "Indiana", "Iowa", "Maryland", "Michigan", "Michigan State",
         "Minnesota", "Nebraska", "Northwestern", "Ohio State", "Oregon", "Penn State",
         "Purdue", "Rutgers", "UCLA", "USC", "Washington", "Wisconsin"]
key = os.environ.get("CBBD_API_KEY", "").strip()
if not key:
    sys.exit("CBBD_API_KEY secret is missing.")

def get(path):
    r = requests.get(API + path, params={"season": SEASON},
                     headers={"Authorization": f"Bearer {key}"}, timeout=60)
    r.raise_for_status()
    return {row["team"]: row for row in r.json()}

ratings = get("/ratings/adjusted")
stats = get("/stats/team/season")
rows, problems = [], []
today = datetime.date.today().isoformat()
for team in TEAMS:
    try:
        rows.append({"team": team,
                     "adj_off": float(ratings[team]["offensiveRating"]),
                     "adj_def": float(ratings[team]["defensiveRating"]),
                     "tempo": float(stats[team]["pace"]),
                     "updated": today})
    except (KeyError, TypeError) as e:
        problems.append(f"{team}: missing {e}")
if problems:
    sys.exit("teams.csv left unchanged:\n" + "\n".join(problems))
pd.DataFrame(rows).to_csv("teams.csv", index=False)
print("Saved 18 teams")
