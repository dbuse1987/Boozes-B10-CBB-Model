import datetime as dt
import os
import pandas as pd
import requests
from model import predict

API, SEASON = "https://api.collegebasketballdata.com", 2027
KEY, ODDS_KEY = os.environ["CBBD_API_KEY"], os.environ.get("ODDS_API_KEY")
now = pd.Timestamp.now(tz="UTC")

def cbbd(path, **params):
    r = requests.get(API + path, params={"season": SEASON, **params},
                     headers={"Authorization": f"Bearer {KEY}"}, timeout=60)
    r.raise_for_status()
    return r.json()

# Ratings for every team
pace = {s["team"]: s.get("pace") for s in cbbd("/stats/team/season")}
teams = pd.DataFrame([{"team": x["team"], "conference": x.get("conference"),
                       "adj_off": x.get("offensiveRating"), "adj_def": x.get("defensiveRating"),
                       "tempo": pace.get(x["team"]), "updated": dt.date.today().isoformat()}
                      for x in cbbd("/ratings/adjusted")]).dropna()
assert len(teams) > 300, f"Only {len(teams)} teams returned; files left unchanged"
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
def school(name):  # "Purdue Boilermakers" -> "Purdue"
    hits = [t for t in T.index if name == t or name.startswith(t + " ")]
    return max(hits, key=len) if hits else None

odds = []
if ODDS_KEY:
    r = requests.get("https://api.the-odds-api.com/v4/sports/basketball_ncaab/odds", timeout=60,
                     params={"apiKey": ODDS_KEY, "regions": "us,us_ex",
                             "markets": "spreads,totals", "oddsFormat": "american"})
    if r.ok:
        for e in r.json():
            home, away = school(e["home_team"]), school(e["away_team"])
            if not (home and away):
                print("No team match:", e["away_team"], "at", e["home_team"])
                continue
            for b in e["bookmakers"]:
                row = {"home": home, "away": away, "start": e["commence_time"], "source": b["title"],
                       "kind": "market" if b["key"] in ("kalshi", "polymarket", "novig", "prophetx", "betopenly") else "book"}
                for m in b["markets"]:
                    for o in m["outcomes"]:
                        if m["key"] == "spreads" and o["name"] == e["home_team"]:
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
        m, t, _ = predict(T, games, g.home, g.away, g.neutral)
        line = odds[(odds.home == g.home) & (odds.away == g.away) & (odds.kind == "book")]
        saved[g.id] = {"id": g.id, "start": g.start, "home": g.home, "away": g.away, "neutral": g.neutral,
                       "pred": round(m, 1), "pred_total": round(t, 1),
                       "line_margin": -line.spread.median(), "line_total": line.total.median()}
    elif g.id in saved and g.status == "final":
        saved[g.id]["actual"] = g.home_points - g.away_points
        saved[g.id]["actual_total"] = g.home_points + g.away_points
pd.DataFrame(saved.values(), columns=["id", "start", "home", "away", "neutral", "pred", "pred_total",
             "line_margin", "line_total", "actual", "actual_total"]).to_csv("predictions.csv", index=False)
print(f"{len(teams)} teams, {len(games)} games, {len(odds)} lines")
