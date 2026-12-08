"""API do jogo, independente de servidor.

Usada pelo Flask (``app.py``) e também direto no navegador via Pyodide (GitHub Pages).
Cada chamada é ``GameAPI.handle(method, path, body) -> (status, dados)``.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.parse import parse_qs, urlsplit

from ..data import ROSTER_MIN, TEAMS
from ..engine import GameResult
from ..league import League
from ..models import Player, Team

# Dados do Basketball-Reference baixados por scripts/fetch_bbref.py: só existem na
# máquina de quem rodou o script (o arquivo não é versionado nem vai para o site).
BBREF_FILE = Path(__file__).resolve().parent.parent / "bbref_data.json"
_bbref_cache: Dict[str, Any] = {}


def bbref_for(name: str) -> Optional[Dict[str, Any]]:
    if "players" not in _bbref_cache:
        try:
            _bbref_cache["players"] = json.loads(BBREF_FILE.read_text(encoding="utf-8")).get("players", {})
        except (OSError, ValueError):
            _bbref_cache["players"] = {}
    return _bbref_cache["players"].get(name)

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
        for p in list(self.lg.free_agents) + list(getattr(self.lg, "retired", []) or []):
            if p.id == pid:
                return p
        return None

    @staticmethod
    def _real_rows(rows) -> List[Dict[str, Any]]:
        keys = ("gp", "gs", "min", "fgm", "fga", "tpm", "tpa", "ftm", "fta",
                "orb", "drb", "ast", "stl", "blk", "tov", "pf", "pts")
        # a temporada em que o simulador começa (e as seguintes) é jogada no simulador:
        # a linha real parcial dela não entra, senão a temporada apareceria duas vezes
        first_sim = League.__dataclass_fields__["season"].default
        out = []
        for row in rows or []:
            if int(row["s"][:4]) >= first_sim:
                continue
            line = dict(zip(keys, row["v"]))
            line["reb"] = round(line["orb"] + line["drb"], 1)
            out.append({"season": row["s"], "team": row["t"], "source": "real", "poss": None, "pm": None, **line})
        return out

    @staticmethod
    def _sim_row(season: str, team: str, totals: Dict[str, float], **extra) -> Dict[str, Any]:
        gp = totals.get("gp", 0) or 1
        per = {k: round(totals.get(k, 0) / gp, 3) for k in
               ("min", "fgm", "fga", "tpm", "tpa", "ftm", "fta", "orb", "drb", "reb",
                "ast", "stl", "blk", "tov", "pf", "pts", "pm", "poss")}
        has_split = "orb" in totals  # saves antigos não tinham rebote ofensivo/defensivo nem faltas
        if not has_split:
            for k in ("orb", "drb", "pf", "pm", "poss"):
                per[k] = None
        return {"season": season, "team": team, "source": "sim", "gp": int(totals.get("gp", 0)),
                "gs": int(totals["gs"]) if "gs" in totals else None, **per, **extra}

    def _similar(self, p: Player, n: int = 6) -> List[Dict[str, Any]]:
        """Jogadores com perfil de atributos parecido (como os "Similarity Scores")."""
        pool = [q for t in self.lg.teams.values() for q in t.roster] + list(self.lg.free_agents)
        def dist(q):
            d = sum((p.ratings[k] - q.ratings[k]) ** 2 for k in p.ratings) ** 0.5
            return d + abs(p.age - q.age) * 0.8 + (0 if q.position == p.position else 4)
        best = sorted((q for q in pool if q.id != p.id), key=dist)[:n]
        return [{"id": q.id, "name": q.name, "team": q.team_id, "pos": q.position, "age": q.age,
                 "ovr": q.overall, "score": round(max(0, 1000 - dist(q) * 12))} for q in best]

    def player(self, pid, **_):
        lg = self.lg
        p = self._find_player(int(pid))
        if p is None:
            raise ApiError("Jogador não encontrado.", 404)
        team = lg.teams.get(p.team_id) if p.team_id else None
        retired = p in (getattr(lg, "retired", []) or [])

        regular = self._real_rows(getattr(p, "career", None))
        playoffs = self._real_rows(getattr(p, "real_playoffs", None))
        highs, series, ranks = [], [], []
        for h in getattr(p, "history", None) or []:
            extra = {"age": h.get("age"), "champion": h.get("champion")}
            if h.get("gp"):
                regular.append(self._sim_row(h["season"], h["team"], h, **extra))
            if h.get("po"):
                playoffs.append(self._sim_row(h["season"], h["team"], h["po"], **extra))
            if h.get("highs"):
                highs.append({"season": h["season"], "team": h["team"], **h["highs"]})
            if h.get("series"):
                series.append({"season": h["season"], "team": h["team"], "series": h["series"],
                               "champion": h.get("champion")})
            for stat, rank in (h.get("ranks") or {}).items():
                ranks.append({"season": h["season"], "stat": stat, "rank": rank})

        # temporada em andamento
        st = p.season_stats
        po = getattr(p, "playoff_stats", None) or {}
        if st.get("gp"):
            regular.append(self._sim_row(lg.season_label, p.team_id or "FA", st, age=p.age, current=True))
        if po.get("gp"):
            playoffs.append(self._sim_row(lg.season_label, p.team_id or "FA", po, age=p.age, current=True))
            if p.team_id:
                series.append({"season": lg.season_label, "team": p.team_id,
                               "series": lg.series_for(p.team_id), "current": True,
                               "champion": lg.champions.get(lg.season) == p.team_id})
        cur_highs = lg.game_highs().get(p.id) if lg.results else None
        if cur_highs:
            highs.append({"season": lg.season_label, "team": p.team_id or "FA", "current": True, **cur_highs})

        # log de jogos da temporada atual
        gamelog = []
        for idx, g in enumerate(lg.results):
            for team_id, lines in g.box.items():
                line = lines.get(p.id)
                if line is None:
                    continue
                home = team_id == g.home
                my, their = (g.home_score, g.away_score) if home else (g.away_score, g.home_score)
                gamelog.append({"idx": idx, "team": team_id, "opp": g.away if home else g.home, "home": home,
                                "won": g.winner == team_id, "score": f"{my}-{their}",
                                "playoff": g.playoff, **line})

        awards = [{"season": a["season"], "award": a["award"], "source": "real"}
                  for a in getattr(p, "real_awards", None) or []]
        awards += [{"season": a["season"], "award": a["award"], "source": "sim"}
                   for a in getattr(p, "sim_awards", None) or []]
        txs = [t for t in getattr(lg, "transactions", None) or [] if p.id in t["pids"]]
        contract = [{"season": f"{lg.season + i}-{(lg.season + i + 1) % 100:02d}", "salary": p.contract.salary}
                    for i in range(max(p.contract.years, 0))] if not retired else []

        return {
            **player_json(p),
            "team_name": team.full_name if team else ("Aposentado" if retired else "Agente livre"),
            "retired": retired,
            "bio": getattr(p, "bio", None) or {},
            "season_label": lg.season_label,
            "regular": regular,
            "playoffs": playoffs,
            "gamelog": gamelog,
            "highs": highs,
            "series": series,
            "ranks": ranks,
            "awards": awards,
            "transactions": txs,
            "contract": contract,
            "similar": self._similar(p),
            "bbref": bbref_for(p.name),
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
