"""Modelos de domínio: jogadores, times e contratos."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List

POSITIONS = ("PG", "SG", "SF", "PF", "C")

STAT_KEYS = ("gp", "min", "pts", "reb", "orb", "drb", "ast", "stl", "blk", "fgm", "fga",
             "tpm", "tpa", "ftm", "fta", "tov", "pf", "gs", "pm", "poss")


def blank_stats() -> Dict[str, float]:
    return {k: 0 for k in STAT_KEYS}


RATING_KEYS = (
    "three",       # arremesso de 3
    "mid",         # meia distância
    "inside",      # finalização no garrafão
    "passing",     # passe / criação
    "rebounding",  # rebote
    "defense",     # defesa
    "athleticism", # físico / velocidade
)


@dataclass
class Contract:
    salary: float  # milhões de US$ por temporada
    years: int


@dataclass
class Player:
    id: int
    name: str
    position: str
    age: int
    ratings: Dict[str, int]
    potential: int
    contract: Contract
    team_id: str | None = None
    injured_games: int = 0
    bio: Dict[str, Any] = field(default_factory=dict)        # dados pessoais (modo real)
    career: List[Dict[str, Any]] = field(default_factory=list)  # temporadas reais na NBA
    history: List[Dict[str, Any]] = field(default_factory=list)  # temporadas simuladas no jogo
    season_stats: Dict[str, float] = field(default_factory=blank_stats)
    playoff_stats: Dict[str, float] = field(default_factory=blank_stats)
    real_awards: List[Dict[str, str]] = field(default_factory=list)   # prêmios reais (ESPN)
    sim_awards: List[Dict[str, str]] = field(default_factory=list)    # prêmios ganhos no jogo
    real_playoffs: List[Dict[str, Any]] = field(default_factory=list)  # playoffs reais na NBA
    rookie: bool = False

    @property
    def overall(self) -> int:
        weights = {
            "PG": dict(three=1.2, mid=1.0, inside=0.7, passing=1.6, rebounding=0.4, defense=1.0, athleticism=1.1),
            "SG": dict(three=1.5, mid=1.2, inside=0.8, passing=0.9, rebounding=0.5, defense=1.0, athleticism=1.1),
            "SF": dict(three=1.1, mid=1.0, inside=1.0, passing=0.8, rebounding=0.8, defense=1.2, athleticism=1.1),
            "PF": dict(three=0.7, mid=0.9, inside=1.3, passing=0.6, rebounding=1.3, defense=1.1, athleticism=1.0),
            "C":  dict(three=0.4, mid=0.6, inside=1.6, passing=0.5, rebounding=1.6, defense=1.3, athleticism=0.9),
        }[self.position]
        total = sum(self.ratings[k] * w for k, w in weights.items())
        return round(total / sum(weights.values()))

    def per_game(self, key: str) -> float:
        gp = self.season_stats["gp"]
        return self.season_stats[key] / gp if gp else 0.0

    def reset_stats(self) -> None:
        self.season_stats = blank_stats()
        self.playoff_stats = blank_stats()


@dataclass
class Team:
    id: str          # sigla, ex.: "BOS"
    city: str
    name: str
    conference: str  # "Leste" / "Oeste"
    division: str
    roster: List[Player] = field(default_factory=list)
    wins: int = 0
    losses: int = 0
    starters: List[int] = field(default_factory=list)  # ids dos titulares

    @property
    def full_name(self) -> str:
        return f"{self.city} {self.name}"

    @property
    def payroll(self) -> float:
        return round(sum(p.contract.salary for p in self.roster), 1)

    @property
    def win_pct(self) -> float:
        g = self.wins + self.losses
        return self.wins / g if g else 0.0

    def available(self) -> List[Player]:
        return [p for p in self.roster if p.injured_games == 0]

    def rotation(self, size: int = 10) -> List[Player]:
        """Titulares definidos pelo usuário primeiro, depois os melhores disponíveis."""
        avail = self.available()
        by_id = {p.id: p for p in avail}
        starters = [by_id[i] for i in self.starters if i in by_id][:5]
        rest = sorted((p for p in avail if p not in starters), key=lambda p: p.overall, reverse=True)
        return (starters + rest)[:size]

    @property
    def rating(self) -> float:
        rot = self.rotation(8)
        if not rot:
            return 0.0
        weights = [1.0] * 5 + [0.6] * 3
        return sum(p.overall * w for p, w in zip(rot, weights)) / sum(weights[: len(rot)])
