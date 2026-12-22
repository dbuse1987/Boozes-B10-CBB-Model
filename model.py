import math

HOME_EDGE = 3.0
H2H_WEIGHT = 0.2  # share of the past-meeting surprise to carry forward

def base(h, a, neutral, avg):
    """Home margin and total from two team rows."""
    poss = (h["tempo"] + a["tempo"]) / 2
    margin = ((h["adj_off"] - h["adj_def"]) - (a["adj_off"] - a["adj_def"])) * poss / 100
    total = (h["adj_off"] + h["adj_def"] + a["adj_off"] + a["adj_def"] - 2 * avg) * poss / 100
    return margin + (0 if neutral else HOME_EDGE), total

def predict(teams, games, home, away, neutral, weight=H2H_WEIGHT):
    """teams: DataFrame indexed by team. games: this season's games."""
    avg = teams["adj_off"].mean()
    margin, total = base(teams.loc[home], teams.loc[away], neutral, avg)
    past = games[(games.status == "final") & (
        ((games.home == home) & (games.away == away)) | ((games.home == away) & (games.away == home)))]
    miss_m, miss_t = [], []
    for g in past.itertuples():
        m, t = base(teams.loc[g.home], teams.loc[g.away], g.neutral, avg)
        sign = 1 if g.home == home else -1
        miss_m.append(sign * (g.home_points - g.away_points - m))
        miss_t.append(g.home_points + g.away_points - t)
    n = len(miss_m)
    if n:  # one meeting counts half as much as many would
        shrink = weight * n / (n + 1)
        margin += shrink * sum(miss_m) / n
        total += shrink * sum(miss_t) / n
    return margin, total, n

def win_prob(margin):
    return 1 / (1 + math.exp(-margin / 6.5))
