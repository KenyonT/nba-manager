"""API do jogo, independente de servidor.

Usada pelo Flask (``app.py``) e também direto no navegador via Pyodide (GitHub Pages).
Cada chamada é ``GameAPI.handle(method, path, body) -> (status, dados)``.
"""
from __future__ import annotations

import json
import re
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.parse import parse_qs, urlsplit

from ..data import ROSTER_MIN, TEAMS
from ..engine import GameResult
from ..league import League
from ..models import Player, Team

ROUND_NAMES = ["1ª rodada", "Semifinais de conferência", "Finais de conferência", "Finais da NBA"]


class ApiError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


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
                ({"id": pid, "name": g.names[pid], **line} for pid, line in lines.items()),
                key=lambda r: -r["min"],
            )
            for team_id, lines in g.box.items()
        }
    return data


_STARS_CACHE: Optional[Dict[str, List[Dict[str, Any]]]] = None


def _real_stars() -> Dict[str, List[Dict[str, Any]]]:
    """Os 3 melhores jogadores reais de cada time (para a tela de escolha)."""
    global _STARS_CACHE
    if _STARS_CACHE is None:
        from ..generator import REAL_ROSTERS_FILE
        from ..models import Contract
        data = json.loads(REAL_ROSTERS_FILE.read_text(encoding="utf-8"))
        by_team: Dict[str, List[Dict[str, Any]]] = {}
        for row in data["players"]:
            p = Player(0, row["name"], row["pos"], row["age"], row["ratings"], 0, Contract(0, 0))
            by_team.setdefault(row["team"], []).append({"name": row["name"], "ovr": p.overall})
        _STARS_CACHE = {t: sorted(ps, key=lambda x: -x["ovr"])[:3] for t, ps in by_team.items()}
    return _STARS_CACHE


# ------------------------------------------------------------------ API
Route = Tuple[str, "re.Pattern[str]", Callable[..., Any]]


class GameAPI:
    def __init__(self, league: Optional[League] = None,
                 on_save: Optional[Callable[[League], None]] = None):
        self.league_obj = league
        self.on_save = on_save
        self.routes: List[Route] = []
        r = self._route
        r("GET", r"/api/franchises", self.franchises)
        r("GET", r"/api/state", self.state)
        r("POST", r"/api/new", self.new_game)
        r("GET", r"/api/teams", self.teams)
        r("GET", r"/api/team/(\w+)", self.team)
        r("POST", r"/api/starters", self.starters)
        r("POST", r"/api/sim", self.sim)
        r("GET", r"/api/standings", self.standings)
        r("GET", r"/api/leaders", self.leaders)
        r("GET", r"/api/games", self.games)
        r("GET", r"/api/game/(\d+)", self.game)
        r("GET", r"/api/player/(\d+)", self.player)
        r("GET", r"/api/free-agents", self.free_agents)
        r("POST", r"/api/sign", self.sign)
        r("POST", r"/api/release", self.release)
        r("POST", r"/api/trade/evaluate", self.trade_evaluate)
        r("POST", r"/api/trade", self.trade)
        r("GET", r"/api/playoffs", self.playoffs)
        r("POST", r"/api/advance", self.advance)

    def _route(self, method: str, pattern: str, fn: Callable[..., Any]) -> None:
        self.routes.append((method, re.compile(pattern + r"/?$"), fn))

    # ---------- despacho
    def handle(self, method: str, url: str, body: Optional[Dict[str, Any]] = None) -> Tuple[int, Any]:
        parts = urlsplit(url)
        query = {k: v[0] for k, v in parse_qs(parts.query).items()}
        for m, pattern, fn in self.routes:
            match = pattern.match(parts.path)
            if m == method.upper() and match:
                try:
                    return 200, fn(*match.groups(), body=body or {}, query=query)
                except ApiError as e:
                    return e.status, {"error": str(e)}
                except (KeyError, ValueError, TypeError) as e:
                    return 400, {"error": f"Requisição inválida: {e}"}
        return 404, {"error": "Rota não encontrada."}

    def handle_json(self, method: str, url: str, body_json: str = "") -> str:
        """Versão para o navegador: entra e sai texto JSON."""
        status, data = self.handle(method, url, json.loads(body_json) if body_json else None)
        return json.dumps({"status": status, "data": data})

    # ---------- helpers
    @property
    def lg(self) -> League:
        if self.league_obj is None:
            raise ApiError("Nenhum jogo em andamento.", 409)
        return self.league_obj

    def _save(self) -> None:
        if self.on_save and self.league_obj is not None:
            self.on_save(self.league_obj)

    def summary(self) -> Dict[str, Any]:
        lg = self.lg
        me = lg.my_team
        conf = lg.standings(me.conference)
        return {
            "season": lg.season, "season_label": lg.season_label, "real": bool(getattr(lg, "real", False)),
            "day": lg.day, "days": len(lg.schedule), "phase": lg.phase,
            "user_team": team_json(me),
            "conf_rank": conf.index(me) + 1,
            "champions": {str(k): v for k, v in lg.champions.items()},
            "news": list(reversed(lg.news[-15:])),
            "rules": {"cap": lg.cap, "tax": lg.tax, "roster_min": ROSTER_MIN, "roster_max": lg.roster_max},
        }

    # ---------- rotas
    def franchises(self, **_):
        stars = _real_stars()
        return [{"id": a, "city": c, "name": n, "conference": conf, "division": d,
                 "stars": stars.get(a, [])}
                for a, c, n, conf, d in TEAMS]

    def state(self, **_):
        if self.league_obj is None:
            return {"active": False}
        return {"active": True, **self.summary()}

    def new_game(self, body, **_):
        team = str(body.get("team", "")).upper()
        if team not in {t[0] for t in TEAMS}:
            raise ApiError("Time inválido.")
        seed = body.get("seed")
        self.league_obj = League.new(team, seed=int(seed) if seed not in (None, "") else None,
                                     real=bool(body.get("real", True)))
        self._save()
        return self.summary()

    def teams(self, **_):
        return [team_json(t) for t in self.lg.teams.values()]

    def team(self, team_id, **_):
        t = self.lg.teams.get(team_id.upper())
        if not t:
            raise ApiError("Time não encontrado.", 404)
        return team_json(t, roster=True)

    def starters(self, body, **_):
        ids = [int(i) for i in body.get("ids", [])]
        me = self.lg.my_team
        if ids and (len(ids) != 5 or not set(ids) <= {p.id for p in me.roster}):
            raise ApiError("Escolha exatamente 5 jogadores do seu elenco.")
        me.starters = ids
        self._save()
        return team_json(me, roster=True)

    def sim(self, body, **_):
        lg = self.lg
        mode = body.get("mode", "day")
        if lg.phase == "offseason":
            raise ApiError("Temporada encerrada: avance para a próxima.")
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
            raise ApiError("Modo inválido.")
        mine = [game_json(i, g) for i, g in enumerate(lg.results)
                if i >= before and lg.user_team in (g.home, g.away)]
        self._save()
        return {"state": self.summary(), "games": mine[-10:]}

    def standings(self, **_):
        return {conf: [team_json(t) for t in self.lg.standings(conf)] for conf in ("Leste", "Oeste")}

    def leaders(self, **_):
        return {stat: [player_json(p) for p in self.lg.leaders(stat, 10)]
                for stat in ("pts", "reb", "ast", "stl", "blk")}

    def games(self, query, **_):
        lg = self.lg
        team_id = query.get("team", lg.user_team).upper()
        limit = int(query.get("limit", 30))
        items = [game_json(i, g) for i, g in enumerate(lg.results) if team_id in (g.home, g.away)]
        return list(reversed(items[-limit:]))

    def game(self, idx, **_):
        idx = int(idx)
        if not 0 <= idx < len(self.lg.results):
            raise ApiError("Jogo não encontrado.", 404)
        return game_json(idx, self.lg.results[idx], box=True)

    def _find_player(self, pid: int) -> Optional[Player]:
        for t in self.lg.teams.values():
            for p in t.roster:
                if p.id == pid:
                    return p
        return next((p for p in self.lg.free_agents if p.id == pid), None)

    def player(self, pid, **_):
        lg = self.lg
        p = self._find_player(int(pid))
        if p is None:
            raise ApiError("Jogador não encontrado.", 404)
        team = lg.teams.get(p.team_id) if p.team_id else None

        seasons: List[Dict[str, Any]] = []
        # temporadas reais (Basketball-Reference style: uma linha por time + TOT)
        for row in getattr(p, "career", None) or []:
            v = row["v"]
            keys = ("gp", "gs", "min", "fgm", "fga", "tpm", "tpa", "ftm", "fta",
                    "orb", "drb", "ast", "stl", "blk", "tov", "pf", "pts")
            line = dict(zip(keys, v))
            line["reb"] = round(line["orb"] + line["drb"], 1)
            seasons.append({"season": row["s"], "team": row["t"], "source": "real", **line})
        # temporadas simuladas já encerradas
        for h in getattr(p, "history", None) or []:
            gp = h["gp"] or 1
            seasons.append({
                "season": h["season"], "team": h["team"], "source": "sim", "age": h.get("age"),
                "playoffs": h.get("playoffs"), "champion": h.get("champion"),
                "gp": h["gp"], "gs": None, "orb": None, "drb": None, "pf": None,
                **{k: round(h[k] / gp, 2) for k in ("min", "fgm", "fga", "tpm", "tpa", "ftm", "fta",
                                                    "reb", "ast", "stl", "blk", "tov", "pts")},
            })
        # temporada simulada em andamento
        st = p.season_stats
        if st["gp"] > 0:
            gp = st["gp"]
            seasons.append({
                "season": lg.season_label, "team": p.team_id or "FA", "source": "sim", "current": True,
                "age": p.age, "gp": gp, "gs": None, "orb": None, "drb": None, "pf": None,
                **{k: round(st[k] / gp, 2) for k in ("min", "fgm", "fga", "tpm", "tpa", "ftm", "fta",
                                                     "reb", "ast", "stl", "blk", "tov", "pts")},
            })

        # log de jogos da temporada simulada atual
        gamelog = []
        for idx, g in enumerate(lg.results):
            for team_id, lines in g.box.items():
                line = lines.get(p.id)
                if line is None:
                    continue
                home = team_id == g.home
                opp = g.away if home else g.home
                my, their = (g.home_score, g.away_score) if home else (g.away_score, g.home_score)
                gamelog.append({"idx": idx, "team": team_id, "opp": opp, "home": home,
                                "won": g.winner == team_id, "score": f"{my}-{their}",
                                "playoff": g.playoff, **line})

        return {
            **player_json(p),
            "team_name": team.full_name if team else "Agente livre",
            "real": bool(getattr(lg, "real", False)) and bool(getattr(p, "career", None) or getattr(p, "bio", None)),
            "bio": getattr(p, "bio", None) or {},
            "season_label": lg.season_label,
            "seasons": seasons,
            "gamelog": gamelog,
        }

    def free_agents(self, **_):
        fas = sorted(self.lg.free_agents, key=lambda p: p.overall, reverse=True)[:60]
        return [player_json(p) for p in fas]

    def _roster_action(self, msg: str):
        self._save()
        return {"message": msg, "team": team_json(self.lg.my_team, roster=True)}

    def sign(self, body, **_):
        return self._roster_action(self.lg.sign_free_agent(int(body["id"])))

    def release(self, body, **_):
        return self._roster_action(self.lg.release_player(int(body["id"])))

    def trade(self, body, **_):
        ok, msg = self.lg.propose_trade([int(i) for i in body.get("give", [])],
                                        str(body.get("other", "")).upper(),
                                        [int(i) for i in body.get("get", [])])
        if ok:
            self._save()
        return {"ok": ok, "message": msg}

    def trade_evaluate(self, body, **_):
        lg = self.lg
        everyone = {p.id: p for t in lg.teams.values() for p in t.roster}
        give = sum(lg.trade_value(everyone[i]) for i in body.get("give", []) if i in everyone)
        get = sum(lg.trade_value(everyone[i]) for i in body.get("get", []) if i in everyone)
        return {"give": round(give), "get": round(get), "likely": bool(get == 0 or give >= get * 1.05)}

    def playoffs(self, **_):
        return [
            {"name": ROUND_NAMES[i] if i < len(ROUND_NAMES) else f"Rodada {i + 1}",
             "series": [{"high": s.high, "low": s.low, "wins_high": s.wins_high,
                         "wins_low": s.wins_low, "winner": s.winner} for s in rnd]}
            for i, rnd in enumerate(self.lg.playoff_rounds)
        ]

    def advance(self, **_):
        lg = self.lg
        if lg.phase != "offseason":
            raise ApiError("Termine a temporada e os playoffs primeiro.")
        report = lg.advance_season()
        self._save()
        return {"report": report, "state": self.summary()}
