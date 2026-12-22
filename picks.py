"""Your picks, saved to my_picks.csv in the GitHub repository."""
import base64
import io
import pandas as pd
import requests
import streamlit as st

COLS = ["id", "start", "game", "type", "pick", "side", "line", "saved_at"]

def _call(method, **kw):
    url = f"https://api.github.com/repos/{st.secrets['GITHUB_REPO']}/contents/my_picks.csv"
    head = {"Authorization": f"Bearer {st.secrets['GITHUB_TOKEN']}"}
    return requests.request(method, url, headers=head, timeout=30, **kw)

def load():
    r = _call("GET")
    if r.status_code == 404:
        return pd.DataFrame(columns=COLS), None
    r.raise_for_status()
    text = base64.b64decode(r.json()["content"]).decode()
    return pd.read_csv(io.StringIO(text)), r.json()["sha"]

def save(new):
    old, sha = load()
    now = pd.Timestamp.now(tz="UTC")
    new = [p for p in new if pd.Timestamp(p["start"]) > now]  # no picks after tip-off
    if not new:
        return 0
    both = pd.DataFrame(new) if old.empty else pd.concat([old, pd.DataFrame(new)])
    both = both.drop_duplicates(["id", "type"], keep="last")
    body = {"message": "Save picks", "content": base64.b64encode(both.to_csv(index=False).encode()).decode()}
    if sha:
        body["sha"] = sha
    _call("PUT", json=body).raise_for_status()
    return len(new)

def grade(mine, games):
    g = games.set_index("id")
    results = []
    for p in mine.itertuples():
        result = "Pending"
        if p.id in g.index and g.loc[p.id, "status"] == "final":
            h, a = g.loc[p.id, "home_points"], g.loc[p.id, "away_points"]
            if p.type == "Spread":
                diff = (h - a + p.line) * (1 if p.side == "Home" else -1)
            else:
                diff = (h + a - p.line) * (1 if p.side == "Over" else -1)
            result = "Win" if diff > 0 else "Loss" if diff < 0 else "Push"
        results.append(result)
    return mine.assign(result=results)
