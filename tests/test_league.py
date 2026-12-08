import random
from collections import Counter

from nba_manager.engine import simulate_game
from nba_manager.generator import generate_league
from nba_manager.league import GAMES_PER_SEASON, League, build_schedule


def test_league_has_30_teams_with_valid_rosters():
    teams = generate_league(seed=1)
    assert len(teams) == 30
    assert all(13 <= len(t.roster) <= 15 for t in teams.values())


def test_schedule_gives_every_team_82_games():
    ids = list(generate_league(seed=1))
    sched = build_schedule(ids, random.Random(0))
    counts = Counter(t for day in sched for game in day for t in game)
    assert set(counts.values()) == {GAMES_PER_SEASON}


def test_game_produces_consistent_box_score():
    teams = generate_league(seed=3)
    res = simulate_game(teams["BOS"], teams["LAL"], random.Random(5))
    assert res.home_score != res.away_score
    for team_id, score in ((res.home, res.home_score), (res.away, res.away_score)):
        assert sum(l["pts"] for l in res.box[team_id].values()) == score


def test_full_season_playoffs_and_offseason():
    lg = League.new("BOS", seed=7)
    lg.sim_to_end_of_regular_season()
    assert lg.phase == "playoffs"
    assert all(t.wins + t.losses == GAMES_PER_SEASON for t in lg.teams.values())
    lg.sim_playoffs()
    assert lg.phase == "offseason" and 2026 in lg.champions
    lg.advance_season()
    assert lg.season == 2027 and lg.phase == "regular" and lg.day == 0
    assert all(13 <= len(t.roster) for t in lg.teams.values())


def test_sign_and_release():
    lg = League.new("BOS", seed=9)
    team = lg.my_team
    while len(team.roster) > 13:
        lg.release_player(team.roster[-1].id)
    cheapest = min(lg.free_agents, key=lambda p: p.contract.salary)
    lg.sign_free_agent(cheapest.id)
    assert cheapest in team.roster


def test_lopsided_trade_is_rejected():
    lg = League.new("BOS", seed=11)
    other = lg.teams["LAL"]
    worst_mine = min(lg.my_team.roster, key=lambda p: p.overall)
    best_theirs = max(other.roster, key=lambda p: p.overall)
    ok, _ = lg.propose_trade([worst_mine.id], "LAL", [best_theirs.id])
    assert not ok


def test_save_and_load(tmp_path):
    lg = League.new("MIA", seed=4)
    lg.sim_days(3)
    path = tmp_path / "s.pkl"
    lg.save(path)
    loaded = League.load(path)
    assert loaded.day == 3 and loaded.user_team == "MIA"


def test_real_league_loads_actual_nba_rosters():
    lg = League.new("DEN")
    assert lg.real and lg.cap > 150
    names = {p.name for t in lg.teams.values() for p in t.roster}
    assert len(names) > 400
    best = max((p for t in lg.teams.values() for p in t.roster), key=lambda p: p.overall)
    assert best.overall >= 85
    assert all(len(t.roster) <= lg.roster_max for t in lg.teams.values())


def test_fictional_league_names_are_unique():
    lg = League.new("BOS", seed=3, real=False)
    names = [p.name for t in lg.teams.values() for p in t.roster]
    assert len(names) == len(set(names))
