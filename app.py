import pandas as pd
import streamlit as st
from model import predict, win_prob, H2H_WEIGHT

st.title("College basketball predictor")
teams = pd.read_csv("teams.csv").set_index("team")
games, odds = pd.read_csv("games.csv"), pd.read_csv("odds.csv")
confs = sorted(teams.conference.unique())
chosen = st.multiselect("Conferences", confs, default=[c for c in confs if c in ("Big Ten", "B1G")]) or confs
pool = sorted(teams[teams.conference.isin(chosen)].index)
weight = st.slider("Head-to-head weight", 0.0, 0.5, H2H_WEIGHT, 0.05)

def lines(home, away, kind):
    x = odds[(odds.home == home) & (odds.away == away) & (odds.kind == kind)]
    s, t = x.spread.median(), x.total.median()
    return ("-" if pd.isna(s) else f"{s:+.1f}"), ("-" if pd.isna(t) else f"{t:.1f}")

def row(home, away, neutral):
    m, t, n = predict(teams, games, home, away, neutral, weight)
    book, market = lines(home, away, "book"), lines(home, away, "market")
    return {"Game": f"{away} {'vs' if neutral else 'at'} {home}",
            "Model spread": f"{home} {-m:+.1f}", "Book spread": book[0], "Market spread": market[0],
            "Model total": f"{t:.1f}", "Book total": book[1], "Market total": market[1],
            "Home win": f"{win_prob(m):.0%}", "Meetings": n}

st.subheader("Upcoming games")
st.caption("Spreads are for the home team. Lines are from the last daily update.")
days = st.slider("Days ahead", 1, 14, 7)
when = pd.to_datetime(games.start, utc=True)
now = pd.Timestamp.now(tz="UTC")
up = games[(when > now) & (when < now + pd.Timedelta(days=days))
           & (games.home.isin(pool) | games.away.isin(pool))].sort_values("start")
rows = []
for g in up.itertuples():
    date = pd.Timestamp(g.start).tz_convert("US/Eastern").strftime("%a %b %d")
    rows.append({"Date": date, **row(g.home, g.away, g.neutral)})
st.dataframe(pd.DataFrame(rows), hide_index=True)

st.subheader("Any matchup")
home = st.selectbox("Home team", pool, index=0)
away = st.selectbox("Away team", sorted(teams.index), index=1)
neutral = st.checkbox("Neutral site")
if home != away:
    st.dataframe(pd.DataFrame([row(home, away, neutral)]).T.astype(str))

st.subheader("Power rankings")
rank = teams.loc[pool].copy()
rank["net"] = rank.adj_off - rank.adj_def
st.dataframe(rank.sort_values("net", ascending=False)[["conference", "net", "adj_off", "adj_def", "tempo"]].round(1))

st.subheader("Track record")
done = pd.read_csv("predictions.csv").dropna(subset=["actual"])
if done.empty:
    st.info("No graded picks yet.")
else:
    st.write(f"{len(done)} games, winners picked: {(done.pred * done.actual > 0).mean():.0%}")
    st.write(f"Average margin miss: {(done.pred - done.actual).abs().mean():.1f}")
    v = done.dropna(subset=["line_margin"])
    edge, result = v.pred - v.line_margin, v.actual - v.line_margin
    graded = (edge != 0) & (result != 0)
    if graded.any():
        st.write(f"Against the spread: {(edge[graded] * result[graded] > 0).mean():.0%} of {graded.sum()}")
        st.write(f"Book's margin miss on those games: {(v.line_margin - v.actual).abs().mean():.1f}")
