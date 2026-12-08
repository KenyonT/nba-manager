"""Motor de simulação de partidas, posse a posse."""
from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Dict, List

from .models import Player, Team

# minutos-alvo por posição na rotação (soma = 240)
MINUTES = [35, 34, 33, 32, 30, 22, 18, 15, 12, 9]


BOX_KEYS = ("min", "pts", "reb", "orb", "drb", "ast", "stl", "blk", "fgm", "fga",
            "tpm", "tpa", "ftm", "fta", "tov", "pf", "gs", "pm", "poss")
FOUL_OUT = 6


def _blank_line() -> Dict[str, float]:
    return {k: 0 for k in BOX_KEYS}


@dataclass
class GameResult:
    home: str
    away: str
    home_score: int
    away_score: int
    overtimes: int = 0
    playoff: bool = False
    box: Dict[str, Dict[int, Dict[str, float]]] = field(default_factory=dict)
    names: Dict[int, str] = field(default_factory=dict)

    @property
    def winner(self) -> str:
        return self.home if self.home_score > self.away_score else self.away

    @property
    def loser(self) -> str:
        return self.away if self.home_score > self.away_score else self.home

    def summary(self) -> str:
        ot = f" ({self.overtimes}OT)" if self.overtimes else ""
        return f"{self.away} {self.away_score} @ {self.home} {self.home_score}{ot}"


class GameSim:
    HOME_ADV = 0.007

    def __init__(self, home: Team, away: Team, rng: random.Random | None = None):
        self.rng = rng or random.Random()
        self.teams = {"home": home, "away": away}
        self.rot = {side: t.rotation(10) for side, t in self.teams.items()}
        self.box = {side: {p.id: _blank_line() for p in self.rot[side]} for side in self.teams}
        for side in self.teams:  # os 5 primeiros da rotação são os titulares
            for p in self.rot[side][:5]:
                self.box[side][p.id]["gs"] = 1
        self.score = {"home": 0, "away": 0}
        self.total_poss = 0
        # peso de tempo em quadra de cada jogador ≈ minutos / 48
        self.share = {
            side: {p.id: MINUTES[i] / 48 for i, p in enumerate(self.rot[side])}
            for side in self.teams
        }

    # ---------- helpers ----------
    def _on_floor(self, side: str) -> List[Player]:
        """Sorteia 5 jogadores ponderando pelo tempo de quadra esperado (sem os eliminados por faltas)."""
        players = [p for p in self.rot[side] if self.box[side][p.id]["pf"] < FOUL_OUT]
        if len(players) < 5:
            players = self.rot[side]
        trouble = {4: 0.6, 5: 0.25}  # técnico poupa quem está pendurado em faltas
        weights = [self.share[side][p.id] * trouble.get(int(self.box[side][p.id]["pf"]), 1.0) for p in players]
        chosen: List[Player] = []
        pool = list(zip(players, weights))
        while len(chosen) < min(5, len(players)):
            total = sum(w for _, w in pool)
            r = self.rng.uniform(0, total)
            acc = 0.0
            for i, (p, w) in enumerate(pool):
                acc += w
                if r <= acc:
                    chosen.append(p)
                    pool.pop(i)
                    break
        return chosen

    def _pick(self, players: List[Player], key) -> Player:
        weights = [max(1.0, key(p)) for p in players]
        return self.rng.choices(players, weights=weights, k=1)[0]

    @staticmethod
    def _team_defense(players: List[Player]) -> float:
        return sum(p.ratings["defense"] * 0.7 + p.ratings["athleticism"] * 0.3 for p in players) / len(players)

    # ---------- posse ----------
    def _foul(self, defense: List[Player], db, inside: bool = False) -> None:
        """Falta cometida por um defensor (piores defensores e pivôs, no garrafão, fazem mais)."""
        def weight(p):
            w = 100 - p.ratings["defense"] * 0.4
            return w + (p.ratings["rebounding"] - 40) * 0.25 if inside else w
        fouler = self._pick(defense, weight)
        db[fouler.id]["pf"] += 1

    def _possession(self, off: str, deff: str) -> None:
        offense = self._on_floor(off)
        defense = self._on_floor(deff)
        before = self.score[off]
        self._play_possession(off, deff, offense, defense)
        diff = self.score[off] - before
        self.total_poss += 1
        for p in offense:
            line = self.box[off][p.id]
            line["poss"] += 1
            line["pm"] += diff
        for p in defense:
            line = self.box[deff][p.id]
            line["poss"] += 1
            line["pm"] -= diff

    def _play_possession(self, off: str, deff: str, offense: List[Player], defense: List[Player]) -> None:
        rng = self.rng
        ob, db = self.box[off], self.box[deff]
        d_rating = self._team_defense(defense)
        adv = self.HOME_ADV if off == "home" else -self.HOME_ADV

        if rng.random() < 0.08:  # falta sem arremesso (reposição, bloqueio, mão na bola...)
            self._foul(defense, db)

        for _ in range(4):  # até 3 rebotes ofensivos na mesma posse
            # turnover
            ball = self._pick(offense, lambda p: p.ratings["passing"] + p.overall)
            tov_chance = 0.135 - (ball.ratings["passing"] - 60) * 0.0012 + (d_rating - 60) * 0.0012
            if rng.random() < tov_chance:
                ob[ball.id]["tov"] += 1
                if rng.random() < 0.55:
                    stealer = self._pick(defense, lambda p: p.ratings["defense"] + p.ratings["athleticism"])
                    db[stealer.id]["stl"] += 1
                return

            shooter = self._pick(offense, lambda p: max(p.overall - 35, 1) ** 1.3)
            r = shooter.ratings
            # escolha do tipo de arremesso
            w3 = max(2, r["three"] - 40) * 1.5
            wmid = max(2, r["mid"] - 40) * 0.6
            win = max(2, r["inside"] - 35) * 1.3
            shot = rng.choices(["3", "mid", "in"], weights=[w3, wmid, win])[0]

            base = {"3": 0.355, "mid": 0.42, "in": 0.60}[shot]
            skill = {"3": r["three"], "mid": r["mid"], "in": r["inside"]}[shot]
            pct = base + (skill - 60) * 0.004 - (d_rating - 60) * 0.0035 + adv

            # falta no arremesso
            foul_rate = {"3": 0.02, "mid": 0.06, "in": 0.16}[shot] + (r["athleticism"] - 60) * 0.001
            if rng.random() < foul_rate:
                self._foul(defense, db, inside=shot == "in")
                n_ft = 3 if shot == "3" else 2
                ft_pct = 0.44 + r["mid"] * 0.0047 + (r["three"] - 60) * 0.001
                ft_pct = min(0.94, max(0.45, ft_pct))
                made = sum(rng.random() < ft_pct for _ in range(n_ft))
                ob[shooter.id]["fta"] += n_ft
                ob[shooter.id]["ftm"] += made
                ob[shooter.id]["pts"] += made
                self.score[off] += made
                return

            # toco
            blocker = self._pick(defense, lambda p: p.ratings["defense"] + p.ratings["rebounding"] - 80)
            blk_chance = {"3": 0.01, "mid": 0.035, "in": 0.09}[shot] * (blocker.ratings["defense"] / 65)
            ob[shooter.id]["fga"] += 1
            if shot == "3":
                ob[shooter.id]["tpa"] += 1
            if rng.random() < blk_chance:
                db[blocker.id]["blk"] += 1
            elif rng.random() < pct:
                pts = 3 if shot == "3" else 2
                ob[shooter.id]["fgm"] += 1
                ob[shooter.id]["pts"] += pts
                if shot == "3":
                    ob[shooter.id]["tpm"] += 1
                self.score[off] += pts
                if rng.random() < 0.62:
                    passer_pool = [p for p in offense if p is not shooter] or offense
                    passer = self._pick(passer_pool, lambda p: (p.ratings["passing"] - 40) ** 2)
                    ob[passer.id]["ast"] += 1
                return

            # rebote
            o_reb = sum(p.ratings["rebounding"] for p in offense)
            d_reb = sum(p.ratings["rebounding"] for p in defense)
            if rng.random() < 0.26 * (o_reb / d_reb):
                grabber = self._pick(offense, lambda p: p.ratings["rebounding"] - 30)
                ob[grabber.id]["reb"] += 1
                ob[grabber.id]["orb"] += 1
                continue
            grabber = self._pick(defense, lambda p: p.ratings["rebounding"] - 30)
            db[grabber.id]["reb"] += 1
            db[grabber.id]["drb"] += 1
            return

    def _period(self, possessions: int) -> None:
        sides = ["away", "home"] if self.rng.random() < 0.5 else ["home", "away"]
        for i in range(possessions * 2):
            off = sides[i % 2]
            deff = sides[(i + 1) % 2]
            self._possession(off, deff)

    # ---------- jogo ----------
    def play(self) -> GameResult:
        pace = self.rng.gauss(100, 3)
        self._period(round(pace))
        overtimes = 0
        while self.score["home"] == self.score["away"]:
            overtimes += 1
            self._period(round(pace * 5 / 48))
        total_min = 48 + 5 * overtimes
        for side in self.teams:  # minutos proporcionais às posses em quadra
            for p in self.rot[side]:
                line = self.box[side][p.id]
                line["min"] = round(line["poss"] / max(self.total_poss, 1) * total_min, 1)

        home, away = self.teams["home"], self.teams["away"]
        names = {p.id: p.name for side in self.rot for p in self.rot[side]}
        return GameResult(
            home=home.id, away=away.id,
            home_score=self.score["home"], away_score=self.score["away"],
            overtimes=overtimes,
            box={home.id: self.box["home"], away.id: self.box["away"]},
            names=names,
        )


def simulate_game(home: Team, away: Team, rng: random.Random | None = None) -> GameResult:
    return GameSim(home, away, rng).play()
