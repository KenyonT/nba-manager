"""Geração procedural da liga e dos jogadores."""
from __future__ import annotations

import random
from itertools import count
from typing import Dict

import json
from pathlib import Path

from .data import NAME_POOL_WEIGHTS, NAME_POOLS, TEAMS
from .models import POSITIONS, RATING_KEYS, Contract, Player, Team

# Perfil médio de cada posição (deslocamento em relação à média)
POSITION_BIAS = {
    "PG": dict(three=6, mid=4, inside=-6, passing=12, rebounding=-12, defense=0, athleticism=6),
    "SG": dict(three=8, mid=6, inside=-2, passing=2, rebounding=-8, defense=0, athleticism=4),
    "SF": dict(three=2, mid=2, inside=2, passing=0, rebounding=0, defense=4, athleticism=4),
    "PF": dict(three=-4, mid=0, inside=6, passing=-4, rebounding=8, defense=2, athleticism=0),
    "C":  dict(three=-12, mid=-6, inside=10, passing=-6, rebounding=14, defense=6, athleticism=-4),
}

_ids = count(1)


def reserve_ids_above(max_id: int) -> None:
    """Garante que novos jogadores não colidam com ids já existentes (ex.: após carregar um save)."""
    global _ids
    _ids = count(max_id + 1)


_used_names: set[str] = set()
REAL_ROSTERS_FILE = Path(__file__).parent / "real_rosters.json"


def random_name(rng: random.Random) -> str:
    """Nome de jogador gerado, sem repetir nomes já usados na liga."""
    origins = list(NAME_POOL_WEIGHTS)
    weights = [NAME_POOL_WEIGHTS[o] for o in origins]
    for _ in range(50):
        first, last = NAME_POOLS[rng.choices(origins, weights)[0]]
        name = f"{rng.choice(first)} {rng.choice(last)}"
        if name not in _used_names:
            break
    _used_names.add(name)
    return name


def _clamp(v: float, lo: int = 25, hi: int = 99) -> int:
    return max(lo, min(hi, round(v)))


def generate_player(rng: random.Random, tier: float | None = None, position: str | None = None,
                    age: int | None = None) -> Player:
    position = position or rng.choice(POSITIONS)
    age = age if age is not None else rng.randint(19, 36)
    # tier: nível base do jogador (≈ 45 reserva fraco, ≈ 80 estrela)
    tier = tier if tier is not None else rng.gauss(58, 8)
    bias = POSITION_BIAS[position]
    ratings = {k: _clamp(rng.gauss(tier + bias[k], 6)) for k in RATING_KEYS}
    youth_bonus = max(0, 27 - age) * rng.uniform(1.0, 2.5)
    p = Player(
        id=next(_ids),
        name=random_name(rng),
        position=position,
        age=age,
        ratings=ratings,
        potential=0,
        contract=Contract(0, 0),
    )
    p.potential = _clamp(p.overall + youth_bonus, hi=99)
    p.contract = Contract(salary=estimate_salary(p), years=rng.randint(1, 5))
    return p


def estimate_salary(p: Player) -> float:
    """Salário estimado (em milhões) a partir do overall e idade."""
    ovr = p.overall
    base = 1.1 + max(0, ovr - 45) ** 2.2 / 62
    if p.age >= 32:
        base *= 0.8
    return round(min(base, 55.0), 1)


def generate_league(seed: int | None = None) -> Dict[str, Team]:
    rng = random.Random(seed)
    teams: Dict[str, Team] = {}
    for abbr, city, name, conf, div in TEAMS:
        team = Team(id=abbr, city=city, name=name, conference=conf, division=div)
        # 2 de cada posição + 3 extras, com uma estrela e alguns titulares
        tiers = [rng.gauss(74, 5)] + [rng.gauss(64, 4) for _ in range(4)] + \
                [rng.gauss(56, 5) for _ in range(5)] + [rng.gauss(49, 4) for _ in range(4)]
        positions = list(POSITIONS) * 2 + [rng.choice(POSITIONS) for _ in range(4)]
        rng.shuffle(positions)
        for tier, pos in zip(tiers, positions):
            player = generate_player(rng, tier=tier, position=pos)
            player.team_id = abbr
            team.roster.append(player)
        teams[abbr] = team
    return teams


def generate_free_agents(rng: random.Random, n: int = 40) -> list[Player]:
    return [generate_player(rng, tier=rng.gauss(50, 6)) for _ in range(n)]


def generate_draft_class(rng: random.Random, n: int = 60) -> list[Player]:
    prospects = []
    for _ in range(n):
        p = generate_player(rng, tier=rng.gauss(50, 7), age=rng.randint(19, 22))
        p.contract = Contract(salary=0, years=0)
        prospects.append(p)
    return sorted(prospects, key=lambda p: p.potential + p.overall, reverse=True)


def load_real_league() -> Dict[str, Team]:
    """Monta a liga com os elencos reais da NBA (arquivo gerado por scripts/fetch_real_rosters.py)."""
    data = json.loads(REAL_ROSTERS_FILE.read_text(encoding="utf-8"))
    teams: Dict[str, Team] = {
        abbr: Team(id=abbr, city=city, name=name, conference=conf, division=div)
        for abbr, city, name, conf, div in TEAMS
    }
    for row in data["players"]:
        team = teams.get(row["team"])
        if team is None:
            continue
        p = Player(
            id=next(_ids), name=row["name"], position=row["pos"], age=row["age"],
            ratings=dict(row["ratings"]), potential=row["potential"], contract=Contract(0, 0),
            team_id=team.id, bio=row.get("bio") or {}, career=row.get("career") or [],
            real_playoffs=row.get("playoffs") or [], real_awards=row.get("awards") or [],
            rookie=(row.get("bio") or {}).get("experience") == 0,
        )
        salary = row.get("salary")
        if salary is None:  # contrato não informado: two-way/mínimo ou estimativa
            salary = estimate_salary(p) if p.overall >= 62 else 1.3
        p.contract = Contract(salary=salary, years=row.get("years") or 1)
        _used_names.add(p.name)
        team.roster.append(p)
    return teams
