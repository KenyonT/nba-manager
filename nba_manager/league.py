"""Estado da liga: calendário, classificação, playoffs, mercado e offseason."""
from __future__ import annotations

import pickle
import random
import zlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from .data import (LUXURY_TAX, REAL_LUXURY_TAX, REAL_ROSTER_MAX, REAL_SALARY_CAP, ROSTER_MAX,
                   ROSTER_MIN, SALARY_CAP)
from .engine import GameResult, simulate_game
from .generator import (estimate_salary, load_real_league, reserve_ids_above, generate_draft_class, generate_free_agents,
                        generate_league)
from .models import Contract, Player, Team

GAMES_PER_SEASON = 82


def build_schedule(team_ids: List[str], rng: random.Random) -> List[List[Tuple[str, str]]]:
    """Round-robin (método do círculo) repetido; cada dia todos os times jogam.

    Retorna uma lista de dias, cada dia é uma lista de (mandante, visitante).
    """
    ids = list(team_ids)
    rng.shuffle(ids)
    n = len(ids)
    rounds: List[List[Tuple[str, str]]] = []
    cycle = 0
    while len(rounds) < GAMES_PER_SEASON:
        arr = ids[:]
        for r in range(n - 1):
            day = []
            for i in range(n // 2):
                a, b = arr[i], arr[n - 1 - i]
                flip = (r + i + cycle) % 2 == 0
                day.append((a, b) if flip else (b, a))
            rounds.append(day)
            arr = [arr[0]] + [arr[-1]] + arr[1:-1]
            if len(rounds) == GAMES_PER_SEASON:
                break
        cycle += 1
    rng.shuffle(rounds)
    return rounds


@dataclass
class Series:
    high: str  # melhor seed (mando)
    low: str
    wins_high: int = 0
    wins_low: int = 0

    @property
    def done(self) -> bool:
        return self.wins_high == 4 or self.wins_low == 4

    @property
    def winner(self) -> Optional[str]:
        if self.wins_high == 4:
            return self.high
        if self.wins_low == 4:
            return self.low
        return None

    def __str__(self) -> str:
        return f"{self.high} {self.wins_high} x {self.wins_low} {self.low}"


@dataclass
class League:
    teams: Dict[str, Team]
    user_team: str
    season: int = 2026
    day: int = 0
    phase: str = "regular"  # regular | playoffs | offseason
    seed: Optional[int] = None
    schedule: List[List[Tuple[str, str]]] = field(default_factory=list)
    results: List[GameResult] = field(default_factory=list)
    free_agents: List[Player] = field(default_factory=list)
    playoff_rounds: List[List[Series]] = field(default_factory=list)
    champions: Dict[int, str] = field(default_factory=dict)
    news: List[str] = field(default_factory=list)
    real: bool = False  # True = elencos reais da NBA

    def __post_init__(self):
        self.rng = random.Random(self.seed)
        if not self.schedule:
            self.schedule = build_schedule(list(self.teams), self.rng)
        if not self.free_agents:
            self.free_agents = generate_free_agents(self.rng)

    # ------------------------------------------------------------ criação
    @classmethod
    def new(cls, user_team: str, seed: Optional[int] = None, real: bool = True) -> "League":
        teams = load_real_league() if real else generate_league(seed)
        return cls(teams=teams, user_team=user_team, seed=seed, real=real)

    # regras (dependem do modo; getattr mantém compatibilidade com saves antigos)
    @property
    def cap(self) -> float:
        return REAL_SALARY_CAP if getattr(self, "real", False) else SALARY_CAP

    @property
    def tax(self) -> float:
        return REAL_LUXURY_TAX if getattr(self, "real", False) else LUXURY_TAX

    @property
    def roster_max(self) -> int:
        return REAL_ROSTER_MAX if getattr(self, "real", False) else ROSTER_MAX

    @property
    def season_label(self) -> str:
        return f"{self.season}-{(self.season + 1) % 100:02d}"

    @property
    def my_team(self) -> Team:
        return self.teams[self.user_team]

    def log(self, msg: str) -> None:
        self.news.append(f"[{self.season} D{self.day}] {msg}")

    # ------------------------------------------------------------ jogos
    def _play(self, home_id: str, away_id: str) -> GameResult:
        home, away = self.teams[home_id], self.teams[away_id]
        res = simulate_game(home, away, self.rng)
        self._apply_injuries(home)
        self._apply_injuries(away)
        return res

    def _record_stats(self, res: GameResult) -> None:
        for team_id, lines in res.box.items():
            team = self.teams[team_id]
            by_id = {p.id: p for p in team.roster}
            for pid, line in lines.items():
                p = by_id.get(pid)
                if not p:
                    continue
                p.season_stats["gp"] += 1
                for k, v in line.items():
                    p.season_stats[k] += v

    def _apply_injuries(self, team: Team) -> None:
        for p in team.roster:
            if p.injured_games > 0:
                p.injured_games -= 1
            elif self.rng.random() < 0.004:
                p.injured_games = self.rng.choice([1, 2, 3, 5, 8, 15, 30])
                if team.id == self.user_team:
                    self.log(f"{p.name} se lesionou e ficará fora por {p.injured_games} jogos.")

    def sim_day(self) -> List[GameResult]:
        if self.phase == "playoffs":
            return self._sim_playoff_day()
        if self.phase != "regular":
            return []
        day_results = []
        for home_id, away_id in self.schedule[self.day]:
            res = self._play(home_id, away_id)
            self.teams[res.winner].wins += 1
            self.teams[res.loser].losses += 1
            self._record_stats(res)
            day_results.append(res)
        self.results.extend(day_results)
        self.day += 1
        if self.day >= len(self.schedule):
            self.start_playoffs()
        return day_results

    def sim_days(self, n: int) -> None:
        for _ in range(n):
            if self.phase == "offseason":
                break
            self.sim_day()

    def sim_to_end_of_regular_season(self) -> None:
        while self.phase == "regular":
            self.sim_day()

    # ------------------------------------------------------------ classificação
    def standings(self, conference: Optional[str] = None) -> List[Team]:
        teams = [t for t in self.teams.values() if conference is None or t.conference == conference]
        return sorted(teams, key=lambda t: (t.win_pct, t.wins, t.rating), reverse=True)

    def leaders(self, stat: str, n: int = 10, min_games: int = 5) -> List[Player]:
        players = [p for t in self.teams.values() for p in t.roster if p.season_stats["gp"] >= min_games]
        return sorted(players, key=lambda p: p.per_game(stat), reverse=True)[:n]

    # ------------------------------------------------------------ playoffs
    def start_playoffs(self) -> None:
        self.phase = "playoffs"
        first_round = []
        for conf in ("Leste", "Oeste"):
            seeds = [t.id for t in self.standings(conf)[:8]]
            for hi, lo in ((0, 7), (3, 4), (2, 5), (1, 6)):
                first_round.append(Series(seeds[hi], seeds[lo]))
        self.playoff_rounds = [first_round]
        self.log("Fim da temporada regular. Começam os playoffs!")

    def _sim_playoff_day(self) -> List[GameResult]:
        current = self.playoff_rounds[-1]
        out = []
        for s in current:
            if s.done:
                continue
            game_no = s.wins_high + s.wins_low
            high_home = game_no in (0, 1, 4, 6)
            home, away = (s.high, s.low) if high_home else (s.low, s.high)
            res = self._play(home, away)
            if res.winner == s.high:
                s.wins_high += 1
            else:
                s.wins_low += 1
            res.playoff = True
            out.append(res)
        self.results.extend(out)
        if all(s.done for s in current):
            winners = [s.winner for s in current]
            if len(winners) == 1:
                champ = winners[0]
                self.champions[self.season] = champ
                self.log(f"🏆 {self.teams[champ].full_name} são os campeões de {self.season}!")
                self.phase = "offseason"
            else:
                nxt = []
                for a, b in zip(winners[::2], winners[1::2]):
                    ta, tb = self.teams[a], self.teams[b]
                    hi, lo = (a, b) if ta.win_pct >= tb.win_pct else (b, a)
                    nxt.append(Series(hi, lo))
                self.playoff_rounds.append(nxt)
        return out

    def sim_playoffs(self) -> None:
        while self.phase == "playoffs":
            self.sim_day()

    # ------------------------------------------------------------ mercado
    def can_afford(self, team: Team, salary: float) -> bool:
        return team.payroll + salary <= self.cap or salary <= 2.0  # contrato mínimo sempre cabe

    def sign_free_agent(self, player_id: int, team_id: Optional[str] = None) -> str:
        team = self.teams[team_id or self.user_team]
        fa = next((p for p in self.free_agents if p.id == player_id), None)
        if fa is None:
            return "Jogador não encontrado no mercado."
        if len(team.roster) >= self.roster_max:
            return f"Elenco cheio ({self.roster_max} jogadores)."
        if not self.can_afford(team, fa.contract.salary):
            return "Sem espaço no teto salarial."
        self.free_agents.remove(fa)
        fa.team_id = team.id
        team.roster.append(fa)
        self.log(f"{team.id} contratou {fa.name} (${fa.contract.salary}M x {fa.contract.years}a).")
        return f"{fa.name} contratado!"

    def release_player(self, player_id: int, team_id: Optional[str] = None) -> str:
        team = self.teams[team_id or self.user_team]
        p = next((p for p in team.roster if p.id == player_id), None)
        if p is None:
            return "Jogador não está no elenco."
        if len(team.roster) <= ROSTER_MIN:
            return f"Elenco mínimo é de {ROSTER_MIN} jogadores."
        team.roster.remove(p)
        team.starters = [i for i in team.starters if i != p.id]
        p.team_id = None
        self.free_agents.append(p)
        self.log(f"{team.id} dispensou {p.name}.")
        return f"{p.name} dispensado."

    @staticmethod
    def trade_value(p: Player) -> float:
        age_factor = 1.0 + max(0, 27 - p.age) * 0.04 - max(0, p.age - 30) * 0.07
        value = (max(0, p.overall - 40) ** 2) * age_factor + max(0, p.potential - p.overall) * 3
        return value - p.contract.salary * 4

    def propose_trade(self, give_ids: List[int], other_team: str, get_ids: List[int]) -> Tuple[bool, str]:
        me, them = self.my_team, self.teams[other_team]
        give = [p for p in me.roster if p.id in give_ids]
        get = [p for p in them.roster if p.id in get_ids]
        if len(give) != len(give_ids) or len(get) != len(get_ids) or not give or not get:
            return False, "Seleção de jogadores inválida."
        out_sal = sum(p.contract.salary for p in give)
        in_sal = sum(p.contract.salary for p in get)
        # regra simplificada de equiparação salarial
        if me.payroll - out_sal + in_sal > self.cap and in_sal > out_sal * 1.25 + 0.1:
            return False, "Salários não batem (acima do teto, máx. 125% do que envia)."
        if len(me.roster) - len(give) + len(get) > self.roster_max or \
           len(them.roster) - len(get) + len(give) > self.roster_max:
            return False, f"Algum elenco passaria de {self.roster_max} jogadores."
        value_in = sum(self.trade_value(p) for p in give)
        value_out = sum(self.trade_value(p) for p in get)
        if value_in < value_out * 1.05:
            return False, f"{them.full_name} recusou a proposta."
        for p in give:
            me.roster.remove(p)
            them.roster.append(p)
            p.team_id = them.id
        for p in get:
            them.roster.remove(p)
            me.roster.append(p)
            p.team_id = me.id
        me.starters = [i for i in me.starters if i not in give_ids]
        them.starters = [i for i in them.starters if i not in get_ids]
        self.log(f"TROCA: {me.id} envia {', '.join(p.name for p in give)} "
                 f"para {them.id} por {', '.join(p.name for p in get)}.")
        return True, "Troca aceita!"

    # ------------------------------------------------------------ offseason
    def _develop(self, p: Player) -> None:
        rng = self.rng
        if p.age <= 24:
            delta = rng.gauss(3.0, 2.0)
        elif p.age <= 28:
            delta = rng.gauss(1.0, 1.5)
        elif p.age <= 31:
            delta = rng.gauss(-0.5, 1.5)
        else:
            delta = rng.gauss(-2.5, 1.5)
        gap = p.potential - p.overall
        if delta > 0 and gap <= 0:
            delta *= 0.3
        for k in p.ratings:
            p.ratings[k] = max(25, min(99, round(p.ratings[k] + delta + rng.gauss(0, 1.2))))
        p.age += 1
        p.potential = max(p.overall, p.potential - (1 if p.age > 27 else 0))

    def advance_season(self) -> List[str]:
        """Progressão, aposentadorias, contratos, draft e reinício da temporada."""
        if self.phase != "offseason":
            raise RuntimeError("A temporada ainda não terminou.")
        report: List[str] = []
        rng = self.rng
        self._archive_season()
        draft_order = [t.id for t in sorted(self.teams.values(), key=lambda t: (t.win_pct, t.rating))]

        for team in self.teams.values():
            for p in list(team.roster):
                self._develop(p)
                if p.age >= 35 and rng.random() < 0.5 or p.age >= 39:
                    team.roster.remove(p)
                    if team.id == self.user_team:
                        report.append(f"{p.name} se aposentou.")
                    continue
                p.contract.years -= 1
                if p.contract.years <= 0:
                    # renovação automática se o time puder e quiser
                    new_sal = estimate_salary(p)
                    keep = p.overall >= 55 and rng.random() < 0.7
                    if team.id == self.user_team:
                        keep = p.overall >= 50  # o usuário pode dispensar depois
                    if keep and (team.payroll - p.contract.salary + new_sal) <= self.tax * 1.15:
                        p.contract = Contract(new_sal, rng.randint(1, 4))
                        if team.id == self.user_team:
                            report.append(f"{p.name} renovou: ${new_sal}M x {p.contract.years}a.")
                    else:
                        team.roster.remove(p)
                        p.team_id = None
                        p.contract = Contract(estimate_salary(p), rng.randint(1, 3))
                        self.free_agents.append(p)
                        if team.id == self.user_team:
                            report.append(f"{p.name} saiu como agente livre.")
                p.reset_stats()
            team.starters = [i for i in team.starters if any(p.id == i for p in team.roster)]

        for p in self.free_agents:
            self._develop(p)
            p.reset_stats()

        # draft (2 rodadas)
        prospects = generate_draft_class(rng, 60)
        pick_no = 0
        for rnd in range(2):
            for team_id in draft_order:
                team = self.teams[team_id]
                pick = prospects.pop(0)
                pick_no += 1
                rookie_sal = round(max(1.1, 10.5 - pick_no * 0.3), 1) if rnd == 0 else 1.1
                pick.contract = Contract(rookie_sal, 4 if rnd == 0 else 2)
                pick.team_id = team.id
                team.roster.append(pick)
                if team.id == self.user_team:
                    report.append(f"Draft: escolha #{pick_no} — {pick.name} ({pick.position}, "
                                  f"OVR {pick.overall}, POT {pick.potential}).")

        # ajusta elencos de todos os times (IA) entre 13 e 15
        self.free_agents.extend(generate_free_agents(rng, 20))
        for team in self.teams.values():
            self._ai_balance_roster(team, is_user=team.id == self.user_team)

        # reinicia temporada
        for team in self.teams.values():
            team.wins = team.losses = 0
        self.season += 1
        self.day = 0
        self.phase = "regular"
        self.results.clear()
        self.playoff_rounds.clear()
        self.schedule = build_schedule(list(self.teams), rng)
        self.log(f"Começa a temporada {self.season}!")
        return report

    def _archive_season(self) -> None:
        """Guarda a linha da temporada (totais) no histórico de cada jogador."""
        playoff_teams = {t for rnd in self.playoff_rounds for sr in rnd for t in (sr.high, sr.low)}
        champion = self.champions.get(self.season)
        everyone = [(t.id, p) for t in self.teams.values() for p in t.roster] + \
                   [(p.team_id or "FA", p) for p in self.free_agents]
        for team_id, p in everyone:
            if p.season_stats["gp"] <= 0:
                continue
            if not hasattr(p, "history") or p.history is None:
                p.history = []
            p.history.append({
                "season": self.season_label, "team": team_id, "age": p.age, "ovr": p.overall,
                "playoffs": team_id in playoff_teams, "champion": team_id == champion,
                **{k: v for k, v in p.season_stats.items()},
            })

    def _ai_balance_roster(self, team: Team, is_user: bool = False) -> None:
        while len(team.roster) > self.roster_max and not is_user:
            worst = min(team.roster, key=lambda p: p.overall + (p.potential - p.overall) * 0.5)
            team.roster.remove(worst)
            worst.team_id = None
            self.free_agents.append(worst)
        while len(team.roster) < ROSTER_MIN:
            options = sorted((p for p in self.free_agents if self.can_afford(team, p.contract.salary)),
                             key=lambda p: p.overall, reverse=True)
            if not options:
                cheapest = min(self.free_agents, key=lambda p: p.contract.salary)
                cheapest.contract = Contract(1.1, 1)
                options = [cheapest]
            p = options[0]
            self.free_agents.remove(p)
            p.team_id = team.id
            team.roster.append(p)

    # ------------------------------------------------------------ persistência
    def to_bytes(self) -> bytes:
        return zlib.compress(pickle.dumps(self), 6)

    @staticmethod
    def from_bytes(data: bytes) -> "League":
        try:
            raw = zlib.decompress(data)
        except zlib.error:  # saves antigos, sem compressão
            raw = data
        league: League = pickle.loads(raw)
        ids = [p.id for t in league.teams.values() for p in t.roster] + [p.id for p in league.free_agents]
        reserve_ids_above(max(ids, default=0))
        return league

    def save(self, path: str | Path) -> None:
        Path(path).write_bytes(self.to_bytes())

    @staticmethod
    def load(path: str | Path) -> "League":
        return League.from_bytes(Path(path).read_bytes())
