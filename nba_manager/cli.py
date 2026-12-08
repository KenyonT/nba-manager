"""Interface de linha de comando do NBA Manager."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import List

from .engine import GameResult
from .league import League
from .models import Player, Team

SAVE_DEFAULT = Path("save.pkl")


def ask(prompt: str) -> str:
    try:
        return input(prompt).strip()
    except EOFError:
        sys.exit(0)


def ask_int(prompt: str) -> int | None:
    v = ask(prompt)
    return int(v) if v.lstrip("-").isdigit() else None


# ---------------------------------------------------------------- telas
def show_roster(team: Team, cap: float = 165.0, tax: float = 201.0) -> None:
    starters = {p.id for p in team.rotation(5)}
    print(f"\n{team.full_name}  ({team.wins}-{team.losses})  "
          f"Folha: ${team.payroll}M / teto ${cap}M  |  Força: {team.rating:.1f}")
    print(f"{'ID':>4}  {'':2} {'Nome':<22}{'Pos':<4}{'Id':>3}{'OVR':>5}{'POT':>5}"
          f"{'3PT':>5}{'MID':>5}{'INS':>5}{'PAS':>5}{'REB':>5}{'DEF':>5}{'ATL':>5}"
          f"{'Salário':>10}{'Anos':>5}{'PPJ':>6}{'RPJ':>5}{'APJ':>5}")
    for p in sorted(team.roster, key=lambda p: (p.id not in starters, -p.overall)):
        r = p.ratings
        tag = "T" if p.id in starters else " "
        inj = "🚑" if p.injured_games else "  "
        print(f"{p.id:>4}  {tag}{inj}{p.name:<22}{p.position:<4}{p.age:>3}{p.overall:>5}{p.potential:>5}"
              f"{r['three']:>5}{r['mid']:>5}{r['inside']:>5}{r['passing']:>5}{r['rebounding']:>5}"
              f"{r['defense']:>5}{r['athleticism']:>5}"
              f"{'$' + str(p.contract.salary) + 'M':>10}{p.contract.years:>5}"
              f"{p.per_game('pts'):>6.1f}{p.per_game('reb'):>5.1f}{p.per_game('ast'):>5.1f}")
    if team.payroll > tax:
        print("⚠️  Acima da luxury tax!")


def show_standings(league: League) -> None:
    for conf in ("Leste", "Oeste"):
        print(f"\nConferência {conf}")
        print(f"{'#':>2}  {'Time':<28}{'V':>4}{'D':>4}{'%':>7}{'Força':>7}")
        for i, t in enumerate(league.standings(conf), 1):
            mark = " ◀" if t.id == league.user_team else ""
            line = "-" * 52 if i == 9 else None
            if line:
                print(line)
            print(f"{i:>2}  {t.full_name:<28}{t.wins:>4}{t.losses:>4}{t.win_pct:>7.3f}{t.rating:>7.1f}{mark}")


def show_leaders(league: League) -> None:
    for stat, label in (("pts", "Pontos"), ("reb", "Rebotes"), ("ast", "Assistências"),
                        ("stl", "Roubos"), ("blk", "Tocos")):
        print(f"\n{label} por jogo")
        for i, p in enumerate(league.leaders(stat, 5), 1):
            print(f"  {i}. {p.name:<22} {p.team_id}  {p.per_game(stat):.1f}")


def show_box(res: GameResult) -> None:
    print(f"\n{res.summary()}")
    for team_id, lines in res.box.items():
        print(f"\n  {team_id}")
        print(f"  {'Nome':<22}{'MIN':>5}{'PTS':>5}{'REB':>5}{'AST':>5}{'FG':>8}{'3P':>7}{'FT':>7}")
        for pid, l in sorted(lines.items(), key=lambda kv: -kv[1]["min"]):
            print(f"  {res.names[pid]:<22}{l['min']:>5.0f}{l['pts']:>5}{l['reb']:>5}{l['ast']:>5}"
                  f"{str(l['fgm']) + '-' + str(l['fga']):>8}{str(l['tpm']) + '-' + str(l['tpa']):>7}"
                  f"{str(l['ftm']) + '-' + str(l['fta']):>7}")


def show_my_last_games(league: League, n: int = 5) -> List[GameResult]:
    mine = [r for r in league.results if league.user_team in (r.home, r.away)][-n:]
    for i, r in enumerate(mine, 1):
        won = "V" if r.winner == league.user_team else "D"
        print(f"  {i}. [{won}] {r.summary()}")
    return mine


def show_playoffs(league: League) -> None:
    names = ["1ª rodada", "Semifinais de conferência", "Finais de conferência", "Finais da NBA"]
    for i, rnd in enumerate(league.playoff_rounds):
        print(f"\n{names[i] if i < len(names) else f'Rodada {i + 1}'}")
        for s in rnd:
            print(f"  {s}")


def list_free_agents(league: League, n: int = 20) -> None:
    fas = sorted(league.free_agents, key=lambda p: p.overall, reverse=True)[:n]
    print(f"\n{'ID':>4}  {'Nome':<22}{'Pos':<4}{'Id':>3}{'OVR':>5}{'POT':>5}{'Pede':>10}{'Anos':>5}")
    for p in fas:
        print(f"{p.id:>4}  {p.name:<22}{p.position:<4}{p.age:>3}{p.overall:>5}{p.potential:>5}"
              f"{'$' + str(p.contract.salary) + 'M':>10}{p.contract.years:>5}")


# ---------------------------------------------------------------- ações
def set_starters(league: League) -> None:
    team = league.my_team
    show_roster(team, league.cap, league.tax)
    raw = ask("\nIDs dos 5 titulares separados por espaço (vazio = automático): ")
    if not raw:
        team.starters = []
        print("Titulares automáticos (melhores overalls).")
        return
    ids = [int(x) for x in raw.split() if x.isdigit()]
    valid = {p.id for p in team.roster}
    if len(ids) != 5 or not set(ids) <= valid:
        print("Precisa de exatamente 5 IDs válidos do seu elenco.")
        return
    team.starters = ids
    print("Titulares definidos.")


def trade_menu(league: League) -> None:
    other = ask("Sigla do time parceiro (ex.: LAL): ").upper()
    if other not in league.teams or other == league.user_team:
        print("Time inválido.")
        return
    show_roster(league.teams[other], league.cap, league.tax)
    show_roster(league.my_team, league.cap, league.tax)
    give = [int(x) for x in ask("IDs que você ENVIA: ").split() if x.isdigit()]
    get = [int(x) for x in ask("IDs que você RECEBE: ").split() if x.isdigit()]
    _, msg = league.propose_trade(give, other, get)
    print(msg)


def market_menu(league: League) -> None:
    while True:
        print("\nMercado: [1] Ver agentes livres  [2] Contratar  [3] Dispensar  [4] Trocas  [0] Voltar")
        op = ask("> ")
        if op == "1":
            list_free_agents(league)
        elif op == "2":
            pid = ask_int("ID do agente livre: ")
            if pid is not None:
                print(league.sign_free_agent(pid))
        elif op == "3":
            pid = ask_int("ID do jogador a dispensar: ")
            if pid is not None:
                print(league.release_player(pid))
        elif op == "4":
            trade_menu(league)
        elif op == "0":
            return


def sim_menu(league: League) -> None:
    if league.phase == "offseason":
        print("Temporada encerrada. Use 'Avançar para a próxima temporada'.")
        return
    print("[1] 1 dia  [2] 7 dias  [3] até o fim da fase atual")
    op = ask("> ")
    if op == "1":
        league.sim_days(1)
    elif op == "2":
        league.sim_days(7)
    elif op == "3":
        if league.phase == "regular":
            league.sim_to_end_of_regular_season()
        else:
            league.sim_playoffs()
    print("\nÚltimos jogos do seu time:")
    show_my_last_games(league)
    if league.phase == "playoffs":
        show_playoffs(league)


def flush_news(league: League, seen: List[int]) -> None:
    for msg in league.news[seen[0]:]:
        print(f"📰 {msg}")
    seen[0] = len(league.news)


def main_loop(league: League, save_path: Path) -> None:
    seen = [len(league.news)]
    while True:
        team = league.my_team
        flush_news(league, seen)
        phase = {"regular": f"Temporada regular — dia {league.day}/{len(league.schedule)}",
                 "playoffs": "Playoffs", "offseason": "Offseason"}[league.phase]
        print(f"\n=== {team.full_name} ({team.wins}-{team.losses}) | {league.season_label} | {phase} ===")
        print("[1] Simular  [2] Elenco  [3] Titulares  [4] Classificação  [5] Líderes  "
              "[6] Box score  [7] Mercado  [8] Playoffs  [9] Próxima temporada  "
              "[s] Salvar  [q] Sair")
        op = ask("> ").lower()
        if op == "1":
            sim_menu(league)
        elif op == "2":
            code = ask("Sigla do time (vazio = o seu): ").upper() or league.user_team
            if code in league.teams:
                show_roster(league.teams[code], league.cap, league.tax)
        elif op == "3":
            set_starters(league)
        elif op == "4":
            show_standings(league)
        elif op == "5":
            show_leaders(league)
        elif op == "6":
            games = show_my_last_games(league)
            idx = ask_int("Qual jogo? ")
            if idx and 1 <= idx <= len(games):
                show_box(games[idx - 1])
        elif op == "7":
            market_menu(league)
        elif op == "8":
            show_playoffs(league) if league.playoff_rounds else print("Ainda não há playoffs.")
        elif op == "9":
            if league.phase != "offseason":
                print("Termine a temporada (e os playoffs) primeiro.")
            else:
                for line in league.advance_season():
                    print(f"  • {line}")
        elif op == "s":
            league.save(save_path)
            print(f"Jogo salvo em {save_path}.")
        elif op == "q":
            if ask("Salvar antes de sair? (s/n) ").lower() == "s":
                league.save(save_path)
            return


def choose_team() -> str:
    from .data import TEAMS
    for i, (abbr, city, name, conf, _) in enumerate(TEAMS, 1):
        print(f"{i:>2}. {abbr}  {city} {name} ({conf})")
    while True:
        v = ask("Escolha seu time (número ou sigla): ").upper()
        if v.isdigit() and 1 <= int(v) <= len(TEAMS):
            return TEAMS[int(v) - 1][0]
        if any(v == t[0] for t in TEAMS):
            return v


def main(argv: List[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="NBA Manager — simulador de gerência de basquete")
    parser.add_argument("--load", type=Path, help="carregar jogo salvo")
    parser.add_argument("--save", type=Path, default=SAVE_DEFAULT, help="arquivo de save")
    parser.add_argument("--seed", type=int, help="semente aleatória para uma nova liga")
    parser.add_argument("--team", help="sigla do seu time (pula a escolha)")
    parser.add_argument("--ficticio", action="store_true", help="liga com jogadores gerados em vez dos elencos reais")
    args = parser.parse_args(argv)

    print("🏀 NBA Manager\n")
    if args.load:
        league = League.load(args.load)
        print(f"Save carregado: {league.my_team.full_name}, temporada {league.season}.")
    else:
        team = args.team.upper() if args.team else choose_team()
        league = League.new(team, seed=args.seed, real=not args.ficticio)
        print(f"\nBem-vindo, GM do {league.my_team.full_name}!")
    main_loop(league, args.load or args.save)


if __name__ == "__main__":
    main()
