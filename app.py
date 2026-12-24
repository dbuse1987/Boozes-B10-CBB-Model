import pandas as pd
import streamlit as st
import picks
from model import predict, win_prob, H2H_WEIGHT

st.title("College basketball predictor")
teams = pd.read_csv("teams.csv").set_index("team")
games, odds = pd.read_csv("games.csv"), pd.read_csv("odds.csv")
confs = sorted(teams.conference.unique())
chosen = st.multiselect("Conferences", confs, default=confs) or confs
pool = sorted(teams[teams.conference.isin(chosen)].index)
weight = st.slider("Head-to-head weight", 0.0, 0.5, H2H_WEIGHT, 0.05)

def lines(home, away, kind):
    x = odds[(odds.home == home) & (odds.away == away) & (odds.kind == kind)]
    s, t = x.spread.median(), x.total.median()
    return ("-" if pd.isna(s) else f"{s:+.1f}"), ("-" if pd.isna(t) else f"{t:.1f}")

def row(home, away, neutral, start=None):
    m, t, n = predict(teams, games, home, away, neutral, weight, start=start)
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
spread_min = st.slider("Spread edge threshold (points)", 2.5, 8.0, 3.5, 0.5)
total_min = st.slider("Total edge threshold (points)", 2.5, 8.0, 5.0, 0.5)
only_flagged = st.checkbox("Show only flagged games")
rows, info = [], []
for g in up.itertuples():
    date = pd.Timestamp(g.start).tz_convert("America/New_York").strftime("%a %b %d")
    m, t, _ = predict(teams, games, g.home, g.away, g.neutral, weight, start=g.start)
    x = odds[(odds.home == g.home) & (odds.away == g.away) & (odds.kind == "book")]
    se, te = m + x.spread.median(), t - x.total.median()  # NaN when there is no line
    spread_hit, total_hit = abs(se) >= spread_min, abs(te) >= total_min
    if only_flagged and not (spread_hit or total_hit):
        continue
    rows.append({"Spread pick": None, "Total pick": None,
                 "Spread edge": "-" if pd.isna(se) else f"{'Home' if se > 0 else 'Away'} {abs(se):.1f}",
                 "Total edge": "-" if pd.isna(te) else f"{'Over' if te > 0 else 'Under'} {abs(te):.1f}",
                 "Date": date, **row(g.home, g.away, g.neutral, g.start)})
    info.append(g)
table = pd.DataFrame(rows)

def highlight(col):
    limit = spread_min if col.name == "Spread edge" else total_min
    return ["background-color: #ffd54f; color: black" if v != "-" and float(v.split()[1]) >= limit else ""
            for v in col]

styled = table.style.apply(highlight, subset=["Spread edge", "Total edge"]) if rows else table
edited = st.data_editor(
    styled, hide_index=True,
    key=f"picks_{days}_{'_'.join(chosen)}_{'_'.join(str(g.id) for g in info)}",
    disabled=[c for c in table.columns if c not in ("Spread pick", "Total pick")],
    column_config={"Spread pick": st.column_config.SelectboxColumn(options=["Home", "Away"]),
                   "Total pick": st.column_config.SelectboxColumn(options=["Over", "Under"])})
code = st.text_input("Passcode", type="password")
if st.button("Save picks"):
    new = []
    for g, (_, r) in zip(info, edited.iterrows()):
        x = odds[(odds.home == g.home) & (odds.away == g.away) & (odds.kind == "book")]
        for kind, col, line in (("Spread", "Spread pick", x.spread.median()), ("Total", "Total pick", x.total.median())):
            side = r[col]
            if pd.isna(side):
                continue
            if pd.isna(line):
                st.warning(f"No book line yet, not saved: {r['Game']} ({kind})")
                continue
            if kind == "Spread":
                label = f"{g.home} {line:+.1f}" if side == "Home" else f"{g.away} {-line:+.1f}"
            else:
                label = f"{side} {line:.1f}"
            new.append({"id": g.id, "start": g.start, "game": r["Game"], "type": kind, "pick": label,
                        "side": side, "line": line, "saved_at": pd.Timestamp.now(tz="UTC").isoformat()})
    if code != st.secrets["PASSCODE"]:
        st.error("Wrong passcode.")
    else:
        st.success(f"Saved {picks.save(new)} picks.")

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

st.subheader("Model track record")
done = pd.read_csv("predictions.csv").dropna(subset=["actual"])

def summary(name, x, pred, line, actual):
    edge, result = x[pred] - x[line], x[actual] - x[line]
    wins, losses = int((edge * result > 0).sum()), int((edge * result < 0).sum())
    pushes = int(((result == 0) & (edge != 0)).sum())
    gap = "-"
    if len(x):
        diff = (x[pred] - x[actual]).abs().mean() - (x[line] - x[actual]).abs().mean()
        gap = "Even" if abs(diff) < 0.05 else f"{'Book' if diff > 0 else 'Model'} by {abs(diff):.1f}"
    return {"Edge": name, "Games": len(x), "W-L-P": f"{wins}-{losses}-{pushes}",
            "Win %": f"{wins / (wins + losses):.0%}" if wins + losses else "-",
            "Units": f"{wins * 100 / 110 - losses:+.1f}", "Miss gap": gap}

def show(rows):
    st.dataframe(pd.DataFrame(rows), hide_index=True)

def section(pred, line, actual, limit):
    v = done.dropna(subset=[pred, line, actual])
    size = (v[pred] - v[line]).abs().round(1)
    st.write("**All graded games with a line**")
    show([summary("All", v, pred, line, actual)])
    st.write(f"**Flagged games ({limit}+)**")
    show([summary(f"{limit}+", v[size >= limit], pred, line, actual)])
    st.write("**By edge size**")
    groups = [("Under 2.5", size < 2.5), ("2.5 to 3.4", (size >= 2.5) & (size < 3.5)),
              ("3.5 to 4.9", (size >= 3.5) & (size < 5)), ("5 and up", size >= 5)]
    show([summary(n, v[m], pred, line, actual) for n, m in groups])
    st.caption("Units: 1 unit risked per pick at -110. Miss gap: who was closer to the final, and by how many points.")

if done.empty:
    st.info("No graded picks yet.")
else:
    spreads, totals = st.tabs(["Spreads", "Totals"])
    with spreads:
        st.write(f"Winners picked straight up: {(done.pred * done.actual > 0).mean():.0%} of {len(done)}")
        section("pred", "line_margin", "actual", spread_min)
    with totals:
        section("pred_total", "line_total", "actual_total", total_min)

st.subheader("My track record")
mine, _ = picks.load()
if mine.empty:
    st.info("No saved picks yet.")
else:
    mine = picks.grade(mine, games)
    for kind in ("Spread", "Total"):
        n = mine[mine.type == kind].result.value_counts()
        st.write(f"{kind}s: {n.get('Win', 0)} wins, {n.get('Loss', 0)} losses, {n.get('Push', 0)} pushes, {n.get('Pending', 0)} pending")
    st.dataframe(mine.sort_values("start", ascending=False)[["game", "type", "pick", "result"]], hide_index=True)
