"""engine.py - the PREDICTION MATH.

This file contains only "pure functions": give them numbers, they return
numbers. They never read a database, never call the internet, and never change
anything outside themselves. That makes every formula easy to test by hand,
e.g. open a Python shell and run: elo_to_win_prob(100)  ->  about 0.64

Abbreviations used in this file (full glossary is in the chat reply):
  Elo   = a rating system named after its inventor, Arpad Elo. One number per
          team; higher = stronger. Only the DIFFERENCE between teams matters.
  EWMA  = Exponentially Weighted Moving Average (a rolling average that
          counts recent games more than old ones).
  BPM   = Box Plus/Minus, a player stat: how many points per 100 possessions
          the player adds versus an average player.
  K     = the "K-factor", how strongly one result moves a rating.
  SD    = standard deviation, how spread out a set of numbers is.
  HCA   = home-court advantage.
  pts   = points.   off/def = offensive/defensive rating (points scored/allowed).
"""
import math  # gives us math.log (natural log), math.erf and math.sqrt

# ---- Tunable constants -----------------------------------------------------
# These are reasonable starting guesses, NOT values fitted to real data.
# A "backtest" (replaying past seasons) is how you would tune them properly.
HOME_COURT_ELO = 70      # HCA in Elo points; 70 Elo is about 2.5 points of margin
ELO_PER_POINT = 28.5     # exchange rate: roughly 28.5 Elo points = 1 point on the scoreboard
K_FACTOR = 20            # K: bigger = ratings react faster to each result (and get twitchier)
EWMA_ALPHA = 0.10        # weight given to the newest game in a rolling average (10%)
ELO_WEIGHT = 0.7         # final probability = 70% from Elo + 30% from the efficiency view
SPREAD_SD = 12.0         # SD of NBA game margins around the predicted spread (about 12 pts)
BPM_TO_ELO = 12.0        # how many Elo points one unit of "BPM x minutes share" is worth
MAX_INJURY_PENALTY = 250 # safety cap so a long injury list can't give absurd numbers
# How much of a player's impact is removed for each availability status.
# QUESTIONABLE = 0.5 means "50/50 he plays", so we remove half the impact.
STATUS_WEIGHT = {"ACTIVE": 0.0, "QUESTIONABLE": 0.5, "OUT": 1.0}


def elo_to_win_prob(gap):
    """Convert an Elo gap (home minus away, after adjustments) into the
    probability that the home team wins.

    Formula: 1 / (1 + 10^(-gap/400)). This is an S-shaped curve (a "logistic"
    curve), so the result always stays between 0 and 1:
        gap   0 -> 50%      gap +100 -> ~64%      gap +400 -> ~91%
    The 400 is just the traditional Elo scale: every 400 points of gap
    multiplies the odds by 10."""
    return 1 / (1 + 10 ** (-gap / 400))


def spread_to_win_prob(margin, sd=SPREAD_SD):
    """Convert an expected point margin (positive = home favoured) into a win
    probability.

    Idea: the real final margin is roughly bell-shaped (a "normal
    distribution") centred on the predicted margin, with a spread of about
    12 points (sd). The home team wins whenever the real margin is above 0,
    so the win chance is the share of the bell curve that sits above 0.
    math.erf ("error function") is the maths tool that measures that area.
        margin 0 -> 50%      margin +3 -> ~60%      margin +10 -> ~80%"""
    return 0.5 * (1 + math.erf(margin / (sd * math.sqrt(2))))


def rest_adjustment(days_since_last):
    """Elo points added/removed for rest. `days_since_last` is the number of
    calendar days since the team's previous FINAL game:
        1 = they played yesterday (a back-to-back, "B2B")."""
    if days_since_last is None:      # no earlier result on record: make no adjustment
        return 0
    if days_since_last == 1:
        return -20                   # B2B: tired legs
    return 5 if days_since_last >= 3 else 0  # 3+ days gap = well rested; 2 days = normal


def injury_penalty(players):
    """Total Elo points a team loses to absent players (returns a negative
    number, or 0 if everybody is ACTIVE).

    For each player:  impact = BPM x (minutes / 36) x BPM_TO_ELO x status weight
      - BPM says how good the player is.
      - minutes/36 scales it by workload: a 34-minute star matters more than a
        12-minute reserve. (36 is a typical "starter" minutes load.)
      - status weight is 0 / 0.5 / 1 for ACTIVE / QUESTIONABLE / OUT.
    max(bpm, 0): a below-average (negative BPM) player is treated as zero
    impact, so sitting a bad player can never RAISE the team's rating."""
    total = 0.0
    for p in players:
        impact = max(p["bpm"], 0) * p["minutes"] / 36
        total += impact * BPM_TO_ELO * STATUS_WEIGHT[p["status"]]
    return -min(total, MAX_INJURY_PENALTY)   # cap the loss, then make it negative


def predict(home, away):
    """Main prediction. `home` and `away` are dicts with these keys:
         elo, off, def, players (list of dicts), days_since
    Returns every intermediate number so the UI can show the full "bridge"."""
    rest_h, rest_a = rest_adjustment(home["days_since"]), rest_adjustment(away["days_since"])
    inj_h, inj_a = injury_penalty(home["players"]), injury_penalty(away["players"])

    # Step 1: plain rating gap before any situational tweaks.
    base_gap = home["elo"] - away["elo"]
    # Step 2: add home court, then the DIFFERENCE in rest and in injuries.
    # (Home's injuries are negative, so subtracting away's negative injuries
    # correctly turns an away-team injury into an advantage for home.)
    gap = base_gap + HOME_COURT_ELO + (rest_h - rest_a) + (inj_h - inj_a)

    # Second opinion from rolling efficiency. "Net rating" = points scored
    # minus points allowed; the difference between the two teams' net ratings
    # is already measured in points of margin. We add the same situational
    # adjustments (home court, rest, injuries), converted from Elo into points.
    net_diff = (home["off"] - home["def"]) - (away["off"] - away["def"])
    eff_margin = net_diff + (gap - base_gap) / ELO_PER_POINT
    elo_margin = gap / ELO_PER_POINT   # the Elo view of the expected margin, in points

    elo_prob, eff_prob = elo_to_win_prob(gap), spread_to_win_prob(eff_margin)
    return {
        "base_gap": base_gap, "hca": HOME_COURT_ELO, "rest_adj": rest_h - rest_a,
        "injury_adj": inj_h - inj_a, "gap": gap,
        "elo_prob": elo_prob, "eff_prob": eff_prob,
        # Final = weighted blend of the two views (70% Elo / 30% efficiency).
        "home_prob": ELO_WEIGHT * elo_prob + (1 - ELO_WEIGHT) * eff_prob,
        "margin": ELO_WEIGHT * elo_margin + (1 - ELO_WEIGHT) * eff_margin,  # >0: home favoured
    }


def margin_multiplier(margin, winner_gap):
    """Margin-of-victory damping for Elo updates (the idea comes from public
    sports-forecasting models). It scales how big a rating change is.
      - math.log(margin + 1): the natural logarithm gives "diminishing
        returns". A 20-point win counts more than a 10-point win but NOT
        twice as much. (+1 avoids log(0) for a 0-point margin.)
      - the fraction at the end shrinks the update when the winner was already
        a big favourite (large positive winner_gap), so a strong team cannot
        pile up rating by thrashing weak teams. If the winner was an underdog
        (negative gap) the update is boosted instead."""
    return math.log(margin + 1) * 2.2 / (0.001 * winner_gap + 2.2)


def ewma(old, new, alpha=EWMA_ALPHA):
    """Exponentially Weighted Moving Average, one step.
    The newest value gets weight `alpha` (0.10) and the old average keeps the
    rest (0.90). Repeating this gives older games smaller and smaller weight
    (0.9 per game), so recent form matters most. Example: average 119.2 and
    a new game of 100 -> 0.1*100 + 0.9*119.2 = 117.28.
    Big advantage: you only need to store ONE number, not every past game."""
    return alpha * new + (1 - alpha) * old


def apply_result(home, away, pred, home_pts, away_pts):
    """Compute the new ratings after a final score.
    `pred` MUST be the prediction made BEFORE the game (the "surprise" is
    result minus expectation, so using a post-game prediction would be wrong).
    Elo update:  new Elo = old Elo + K x multiplier x (actual - expected)
      actual   = 1 if home won, else 0
      expected = pre-game home win probability from Elo
    We use the injury-adjusted expectation, so losing without your star
    costs less rating than losing at full strength."""
    if home_pts == away_pts:
        raise ValueError("A basketball game cannot end in a tie")
    home_won = home_pts > away_pts
    # Gap from the WINNER's point of view, used by the damping formula above.
    winner_gap = pred["gap"] if home_won else -pred["gap"]
    mult = margin_multiplier(abs(home_pts - away_pts), winner_gap)
    delta = K_FACTOR * mult * ((1 if home_won else 0) - pred["elo_prob"])
    # Points per game stands in for per-100-possession efficiency in this
    # prototype; a real feed (e.g. nba_api) would supply true ratings.
    # "Zero-sum": whatever the home team gains in Elo the away team loses
    # (home +delta, away -delta), so total rating in the league stays constant.
    return {
        "home": {"elo": home["elo"] + delta, "off": ewma(home["off"], home_pts), "def": ewma(home["def"], away_pts)},
        "away": {"elo": away["elo"] - delta, "off": ewma(away["off"], away_pts), "def": ewma(away["def"], home_pts)},
    }
