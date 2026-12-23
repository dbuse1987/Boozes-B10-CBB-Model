import datetime as dt
import os
import re
import pandas as pd
import requests
from model import predict, OFF_K, DEF_K

API, SEASON = "https://api.collegebasketballdata.com", 2027
KEY, ODDS_KEY = os.environ["CBBD_API_KEY"], os.environ.get("ODDS_API_KEY")
now = pd.Timestamp.now(tz="UTC")

def cbbd(path, **params):
    r = requests.get(API + path, params={"season": SEASON, **params},
                     headers={"Authorization": f"Bearer {KEY}"}, timeout=60)
    r.raise_for_status()
    return r.json()

# Ratings for every team
stats = {s["team"]: s for s in cbbd("/stats/team/season")}
pace = {t: s.get("pace") for t, s in stats.items()}
teams = pd.DataFrame([{"team": x["team"], "conference": x.get("conference"),
                       "adj_off": x.get("offensiveRating"), "adj_def": x.get("defensiveRating"),
                       "tempo": pace.get(x["team"]), "updated": dt.date.today().isoformat()}
                      for x in cbbd("/ratings/adjusted")]).dropna()
assert len(teams) > 300, f"Only {len(teams)} teams returned; files left unchanged"

# Three-point regression: points per 100 possessions to add to offense and defense
raw = []
for t in teams.team:
    s = stats[t]
    own, opp = s["teamStats"], s["opponentStats"]
    raw.append({"m": own["threePointFieldGoals"]["made"], "a": own["threePointFieldGoals"]["attempted"],
                "om": opp["threePointFieldGoals"]["made"], "oa": opp["threePointFieldGoals"]["attempted"],
                "o2m": opp["twoPointFieldGoals"]["made"], "o2a": opp["twoPointFieldGoals"]["attempted"],
                "poss": s["pace"] * s["games"]})  # approximate possessions
x = pd.DataFrame(raw, index=teams.index)
lg3, lg2 = x.m.sum() / x.a.sum(), x.o2m.sum() / x.o2a.sum()
pct = (x.m + OFF_K * lg3) / (x.a + OFF_K)
expected = lg3 + 0.3 * (x.o2m / x.o2a - lg2)  # 2P defense informs expected 3P defense
opp_pct = (x.om + DEF_K * expected) / (x.oa + DEF_K)
teams["off_shift"] = (300 * (pct * x.a - x.m) / x.poss).fillna(0).round(2)
teams["def_shift"] = (300 * (opp_pct * x.oa - x.om) / x.poss).fillna(0).round(2)
assert teams[["off_shift", "def_shift"]].abs().max().max() < 15, "Shooting data looks wrong"
teams.to_csv("teams.csv", index=False)
T = teams.set_index("team")

# All games from Nov 1 to two weeks ahead, fetched in chunks to avoid result limits
found, start = {}, pd.Timestamp(f"{SEASON-1}-11-01", tz="UTC")
while start < now + pd.Timedelta(days=14):
    end = start + pd.Timedelta(days=14)
    for g in cbbd("/games", startDateRange=start.strftime("%Y-%m-%dT00:00:00Z"),
                  endDateRange=end.strftime("%Y-%m-%dT00:00:00Z")):
        if g["homeTeam"] in T.index and g["awayTeam"] in T.index:
            found[g["id"]] = {"id": g["id"], "start": g["startDate"], "home": g["homeTeam"],
                              "away": g["awayTeam"], "neutral": bool(g.get("neutralSite")),
                              "status": g.get("status"), "home_points": g.get("homePoints"),
                              "away_points": g.get("awayPoints")}
    start = end
games = pd.DataFrame(found.values())
games.to_csv("games.csv", index=False)

# Lines: sportsbooks (us) and prediction markets (us_ex)
def school(name):  # "Oregon St Beavers" -> "Oregon State"
    name = re.sub(r"(?<= )St\.?(?= |$)", "State", name)  # leaves "St. John's" alone
    hits = [t for t in T.index if name == t or name.startswith(t + " ")]
    return max(hits, key=len) if hits else None

pairs = set(zip(games.home, games.away))
odds = []
if ODDS_KEY:
    r = requests.get("https://api.the-odds-api.com/v4/sports/basketball_ncaab/odds", timeout=60,
                     params={"apiKey": ODDS_KEY, "regions": "us,us_ex",
                             "markets": "spreads,totals", "oddsFormat": "american"})
    if r.ok:
        for e in r.json():
            home_name = e["home_team"]
            home, away = school(home_name), school(e["away_team"])
            if (home, away) not in pairs and (away, home) in pairs:  # sources disagree on home team
                home, away, home_name = away, home, e["away_team"]
            if (home, away) not in pairs:
                print("No team match:", e["away_team"], "at", e["home_team"])
                continue
            for b in e["bookmakers"]:
                row = {"home": home, "away": away, "start": e["commence_time"], "source": b["title"],
                       "kind": "market" if b["key"] in ("kalshi", "polymarket", "novig", "prophetx", "betopenly") else "book"}
                for m in b["markets"]:
                    for o in m["outcomes"]:
                        if m["key"] == "spreads" and o["name"] == home_name:
                            row["spread"] = o["point"]
                        if m["key"] == "totals" and o["name"] == "Over":
                            row["total"] = o["point"]
                odds.append(row)
    else:
        print("Odds request failed with status", r.status_code)  # never print the URL: it has the key
odds = pd.DataFrame(odds, columns=["home", "away", "start", "source", "kind", "spread", "total"])
odds.to_csv("odds.csv", index=False)

# Track record: save picks before tip-off, grade finished games
log = pd.read_csv("predictions.csv") if os.path.exists("predictions.csv") else pd.DataFrame()
saved = {int(x["id"]): x for x in log.to_dict("records")}
for g in games.itertuples():
    if pd.Timestamp(g.start) > now:
        m, t, _ = predict(T, games, g.home, g.away, g.neutral, start=g.start)
        old_m, old_t, _ = predict(T, games, g.home, g.away, g.neutral, extras=False)
        line = odds[(odds.home == g.home) & (odds.away == g.away) & (odds.kind == "book")]
        saved[g.id] = {"id": g.id, "start": g.start, "home": g.home, "away": g.away, "neutral": g.neutral,
                       "pred": round(m, 1), "pred_total": round(t, 1),
                       "pred_old": round(old_m, 1), "pred_total_old": round(old_t, 1),
                       "line_margin": -line.spread.median(), "line_total": line.total.median()}
    elif g.id in saved and g.status == "final":
        saved[g.id]["actual"] = g.home_points - g.away_points
        saved[g.id]["actual_total"] = g.home_points + g.away_points
pd.DataFrame(saved.values(), columns=["id", "start", "home", "away", "neutral", "pred", "pred_total",
             "line_margin", "line_total", "actual", "actual_total", "pred_old", "pred_total_old"]).to_csv("predictions.csv", index=False)
print(f"{len(teams)} teams, {len(games)} games, {len(odds)} lines")
