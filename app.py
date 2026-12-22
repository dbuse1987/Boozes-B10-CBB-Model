import math
import pandas as pd
import streamlit as st

HOME_EDGE = 3.0  # points; an assumption to test

st.title("Big Ten matchup predictor")
data = pd.read_csv("teams.csv").dropna(subset=["adj_off", "adj_def", "tempo"])
if len(data) < 2:
    st.info("No stats yet. Run the update job or edit teams.csv on GitHub.")
    st.stop()
data["net"] = data["adj_off"] - data["adj_def"]
teams = data.set_index("team")
names = sorted(teams.index)

a = st.selectbox("Team A", names, index=0)
b = st.selectbox("Team B", names, index=1)
site = st.radio("Location", ["Neutral", f"{a} home", f"{b} home"])

if a == b:
    st.warning("Pick two different teams.")
else:
    ta, tb = teams.loc[a], teams.loc[b]
    margin = (ta.net - tb.net) * (ta.tempo + tb.tempo) / 200
    if site == f"{a} home":
        margin += HOME_EDGE
    elif site == f"{b} home":
        margin -= HOME_EDGE
    prob = 1 / (1 + math.exp(-margin / 6.5))
    winner = a if margin >= 0 else b
    st.subheader(f"{winner} by {abs(margin):.1f}")
    st.write(f"Estimated win chance: {max(prob, 1 - prob):.0%}")

st.subheader("Power rankings")
table = data.sort_values("net", ascending=False)[["team", "net", "adj_off", "adj_def", "tempo"]]
table.columns = ["Team", "Net", "Offense", "Defense", "Tempo"]
table.index = range(1, len(table) + 1)
st.dataframe(table.round(1))
if "updated" in data and data["updated"].notna().any():
    st.caption(f"Stats from CollegeBasketballData.com, updated {data['updated'].dropna().iloc[0]}")
