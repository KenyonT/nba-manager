"""Servidor web do NBA Manager: API JSON + página única."""
from __future__ import annotations

import argparse
import threading
from pathlib import Path
from typing import Any, Dict, Optional

from flask import Flask, jsonify, request, send_from_directory

from ..data import LUXURY_TAX, ROSTER_MAX, ROSTER_MIN, SALARY_CAP, TEAMS
from ..engine import GameResult
from ..league import League
from ..models import Player, Team

STATIC = Path(__file__).parent / "static"
ROUND_NAMES = ["1ª rodada", "Semifinais de conferência", "Finais de conferência", "Finais da NBA"]


# ------------------------------------------------------------------ serialização
def player_json(p: Player, starters: Optional[set] = None) -> Dict[str, Any]:
    stats = {k: round(p.per_game(k), 1) for k in ("pts", "reb", "ast", "stl", "blk", "min")}
    s = p.season_stats
    stats["gp"] = int(s["gp"])
    stats["fg"] = round(100 * s["fgm"] / s["fga"], 1) if s["fga"] else 0.0
    stats["tp"] = round(100 * s["tpm"] / s["tpa"], 1) if s["tpa"] else 0.0
    return {
        "id": p.id, "name": p.name, "pos": p.position, "age": p.age,
        "ovr": p.overall, "pot": p.potential, "ratings": p.ratings,
        "salary": p.contract.salary, "years": p.contract.years,
        "team": p.team_id, "injured": p.injured_games,
        "starter": bool(starters and p.id in starters),
        "stats": stats,
    }


def team_json(t: Team, roster: bool = False) -> Dict[str, Any]:
    data = {
        "id": t.id, "city": t.city, "name": t.name, "full_name": t.full_name,
        "conference": t.conference, "division": t.division,
        "wins": t.wins, "losses": t.losses, "pct": round(t.win_pct, 3),
        "rating": round(t.rating, 1), "payroll": t.payroll, "roster_size": len(t.roster),
    }
    if roster:
        starters = {p.id for p in t.rotation(5)}
        players = sorted(t.roster, key=lambda p: (p.id not in starters, -p.overall))
        data["roster"] = [player_json(p, starters) for p in players]
    return data


def game_json(idx: int, g: GameResult, box: bool = False) -> Dict[str, Any]:
    data = {
        "idx": idx, "home": g.home, "away": g.away,
        "home_score": g.home_score, "away_score": g.away_score,
        "overtimes": g.overtimes, "playoff": g.playoff, "winner": g.winner,
    }
    if box:
        data["box"] = {
            team_id: sorted(
                ({"id": pid, "name": g.names[pid], **{k: v for k, v in line.items()}}
                 for pid, line in lines.items()),
                key=lambda r: -r["min"],
            )
            for team_id, lines in g.box.items()
        }
    return data


# ------------------------------------------------------------------ app
def create_app(save_path: Path = Path("save.pkl")) -> Flask:
    app = Flask(__name__, static_folder=str(STATIC), static_url_path="/static")
    state: Dict[str, Optional[League]] = {"league": League.load(save_path) if save_path.exists() else None}
    lock = threading.Lock()

    def league() -> League:
        lg = state["league"]
        if lg is None:
            raise LookupError
        return lg

    @app.errorhandler(LookupError)
    def no_league(_):
        return jsonify(error="Nenhum jogo em andamento."), 409

    def summary(lg: League) -> Dict[str, Any]:
        me = lg.my_team
        conf = lg.standings(me.conference)
        return {
            "season": lg.season, "day": lg.day, "days": len(lg.schedule), "phase": lg.phase,
            "user_team": team_json(me),
            "conf_rank": conf.index(me) + 1,
            "champions": {str(k): v for k, v in lg.champions.items()},
            "news": list(reversed(lg.news[-15:])),
            "rules": {"cap": SALARY_CAP, "tax": LUXURY_TAX, "roster_min": ROSTER_MIN, "roster_max": ROSTER_MAX},
        }

    @app.get("/")
    def index():
        return send_from_directory(STATIC, "index.html")

    @app.get("/api/franchises")
    def franchises():
        return jsonify([{"id": a, "city": c, "name": n, "conference": conf, "division": d}
                        for a, c, n, conf, d in TEAMS])

    @app.get("/api/state")
    def get_state():
        lg = state["league"]
        return jsonify(active=False) if lg is None else jsonify(active=True, **summary(lg))

    @app.post("/api/new")
    def new_game():
        body = request.get_json(force=True)
        team = str(body.get("team", "")).upper()
        if team not in {t[0] for t in TEAMS}:
            return jsonify(error="Time inválido."), 400
        seed = body.get("seed")
        with lock:
            state["league"] = League.new(team, seed=int(seed) if seed not in (None, "") else None)
            state["league"].save(save_path)
            return jsonify(summary(state["league"]))

    @app.get("/api/teams")
    def teams():
        return jsonify([team_json(t) for t in league().teams.values()])

    @app.get("/api/team/<team_id>")
    def team(team_id: str):
        t = league().teams.get(team_id.upper())
        return (jsonify(team_json(t, roster=True)) if t else (jsonify(error="Time não encontrado."), 404))

    @app.post("/api/starters")
    def starters():
        ids = [int(i) for i in request.get_json(force=True).get("ids", [])]
        with lock:
            me = league().my_team
            if ids and (len(ids) != 5 or not set(ids) <= {p.id for p in me.roster}):
                return jsonify(error="Escolha exatamente 5 jogadores do seu elenco."), 400
            me.starters = ids
            return jsonify(team_json(me, roster=True))

    @app.post("/api/sim")
    def sim():
        mode = request.get_json(force=True).get("mode", "day")
        with lock:
            lg = league()
            if lg.phase == "offseason":
                return jsonify(error="Temporada encerrada: avance para a próxima."), 400
            before = len(lg.results)
            if mode == "day":
                lg.sim_days(1)
            elif mode == "week":
                lg.sim_days(7)
            elif mode == "phase":
                if lg.phase == "regular":
                    lg.sim_to_end_of_regular_season()
                else:
                    lg.sim_playoffs()
            else:
                return jsonify(error="Modo inválido."), 400
            mine = [game_json(i, g) for i, g in enumerate(lg.results)
                    if i >= before and lg.user_team in (g.home, g.away)]
            lg.save(save_path)
            return jsonify(state=summary(lg), games=mine[-10:])

    @app.get("/api/standings")
    def standings():
        lg = league()
        return jsonify({conf: [team_json(t) for t in lg.standings(conf)] for conf in ("Leste", "Oeste")})

    @app.get("/api/leaders")
    def leaders():
        lg = league()
        return jsonify({stat: [player_json(p) for p in lg.leaders(stat, 10)]
                        for stat in ("pts", "reb", "ast", "stl", "blk")})

    @app.get("/api/games")
    def games():
        lg = league()
        team_id = request.args.get("team", lg.user_team).upper()
        limit = int(request.args.get("limit", 30))
        items = [game_json(i, g) for i, g in enumerate(lg.results) if team_id in (g.home, g.away)]
        return jsonify(list(reversed(items[-limit:])))

    @app.get("/api/game/<int:idx>")
    def game(idx: int):
        lg = league()
        if not 0 <= idx < len(lg.results):
            return jsonify(error="Jogo não encontrado."), 404
        return jsonify(game_json(idx, lg.results[idx], box=True))

    @app.get("/api/free-agents")
    def free_agents():
        fas = sorted(league().free_agents, key=lambda p: p.overall, reverse=True)[:60]
        return jsonify([player_json(p) for p in fas])

    def _action(fn):
        with lock:
            lg = league()
            msg = fn(lg)
            lg.save(save_path)
            return jsonify(message=msg, team=team_json(lg.my_team, roster=True))

    @app.post("/api/sign")
    def sign():
        pid = int(request.get_json(force=True)["id"])
        return _action(lambda lg: lg.sign_free_agent(pid))

    @app.post("/api/release")
    def release():
        pid = int(request.get_json(force=True)["id"])
        return _action(lambda lg: lg.release_player(pid))

    @app.post("/api/trade")
    def trade():
        body = request.get_json(force=True)
        with lock:
            lg = league()
            ok, msg = lg.propose_trade([int(i) for i in body.get("give", [])],
                                       str(body.get("other", "")).upper(),
                                       [int(i) for i in body.get("get", [])])
            if ok:
                lg.save(save_path)
            return jsonify(ok=ok, message=msg)

    @app.post("/api/trade/evaluate")
    def trade_evaluate():
        body = request.get_json(force=True)
        lg = league()
        all_players = {p.id: p for t in lg.teams.values() for p in t.roster}
        give = sum(lg.trade_value(all_players[i]) for i in body.get("give", []) if i in all_players)
        get = sum(lg.trade_value(all_players[i]) for i in body.get("get", []) if i in all_players)
        return jsonify(give=round(give), get=round(get), likely=bool(get == 0 or give >= get * 1.05))

    @app.get("/api/playoffs")
    def playoffs():
        lg = league()
        return jsonify([
            {"name": ROUND_NAMES[i] if i < len(ROUND_NAMES) else f"Rodada {i + 1}",
             "series": [{"high": s.high, "low": s.low, "wins_high": s.wins_high,
                         "wins_low": s.wins_low, "winner": s.winner} for s in rnd]}
            for i, rnd in enumerate(lg.playoff_rounds)
        ])

    @app.post("/api/advance")
    def advance():
        with lock:
            lg = league()
            if lg.phase != "offseason":
                return jsonify(error="Termine a temporada e os playoffs primeiro."), 400
            report = lg.advance_season()
            lg.save(save_path)
            return jsonify(report=report, state=summary(lg))

    return app


def main() -> None:
    parser = argparse.ArgumentParser(description="NBA Manager — site")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=5000)
    parser.add_argument("--save", type=Path, default=Path("save.pkl"))
    args = parser.parse_args()
    app = create_app(args.save)
    print(f"🏀 NBA Manager rodando em http://{args.host}:{args.port}")
    app.run(host=args.host, port=args.port, debug=False)


if __name__ == "__main__":
    main()
