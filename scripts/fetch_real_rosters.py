"""Baixa os elencos reais da NBA (API pública da ESPN) e calcula as notas dos jogadores.

Gera ``nba_manager/real_rosters.json``, usado pelo jogo no modo "elencos reais".

As notas são derivadas das estatísticas das últimas temporadas (ponderadas por minutos,
com mais peso para a temporada atual):
  * 3PT — aproveitamento de 3 (ajustado pelo volume de tentativas) e volume
  * MID — lance livre e aproveitamento de 2 pontos (proxy de arremesso de média distância)
  * INS — aproveitamento de 2, lances livres cavados, pontos e altura
  * PAS — assistências por 36 min e relação assistência/erro
  * REB — rebotes por 36 min (ofensivos valem mais) e altura
  * DEF — roubos, tocos, altura e minutos
  * ATL — idade, roubos, rebotes ofensivos e lances livres cavados
Depois os atributos são ajustados para que o overall corresponda à produção real do
jogador (Game Score por jogo).

Uso:
    python3 scripts/fetch_real_rosters.py [--cache pasta]
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from datetime import date
from pathlib import Path
from typing import Dict, List, Optional

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from nba_manager.models import Contract, Player  # noqa: E402

OUT = ROOT / "nba_manager" / "real_rosters.json"
ROSTER_URL = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/teams/{tid}/roster"
STATS_URL = "https://site.web.api.espn.com/apis/common/v3/sports/basketball/nba/athletes/{pid}/stats"
PLAYOFF_STATS_URL = STATS_URL + "?seasontype=3"
ATHLETE_URL = "https://site.web.api.espn.com/apis/common/v3/sports/basketball/nba/athletes/{pid}"
AWARDS_URL = "https://sports.core.api.espn.com/v2/sports/basketball/leagues/nba/athletes/{pid}/awards?limit=200"
AWARD_URL = "https://sports.core.api.espn.com/v2/sports/basketball/leagues/nba/seasons/{season}/awards/{aid}"

# id da ESPN -> sigla usada no jogo
ESPN_TEAMS = {
    1: "ATL", 2: "BOS", 17: "BKN", 30: "CHA", 4: "CHI", 5: "CLE", 6: "DAL", 7: "DEN", 8: "DET",
    9: "GSW", 10: "HOU", 11: "IND", 12: "LAC", 13: "LAL", 29: "MEM", 14: "MIA", 15: "MIL",
    16: "MIN", 3: "NOP", 18: "NYK", 25: "OKC", 19: "ORL", 20: "PHI", 21: "PHX", 22: "POR",
    23: "SAC", 24: "SAS", 28: "TOR", 26: "UTA", 27: "WAS",
}

SEASON_WEIGHTS = [1.0, 0.7, 0.35]  # temporada atual, anterior, retrasada
RATING_KEYS = ("three", "mid", "inside", "passing", "rebounding", "defense", "athleticism")


def fetch_extract(url: str, cache: Optional[Path], key: str, pick) -> dict:
    """Baixa um JSON grande e guarda no cache só o pedaço que interessa."""
    if cache:
        f = cache / f"{key}.json"
        if f.exists():
            return json.loads(f.read_text())
    data = pick(fetch_json(url, None, key))
    if cache:
        cache.mkdir(parents=True, exist_ok=True)
        (cache / f"{key}.json").write_text(json.dumps(data))
    return data


def season_label(end_year: int) -> str:
    return f"{end_year - 1}-{end_year % 100:02d}"


_AWARD_NAMES: Dict[str, str] = {}


def award_list(pid: str, cache: Optional[Path]) -> List[dict]:
    """Prêmios da carreira: [{"season": "2015-16", "award": "MVP"}, ...]."""
    import re
    refs = fetch_extract(AWARDS_URL.format(pid=pid), cache, f"awards_{pid}",
                         lambda d: [it.get("$ref", "") for it in d.get("items", [])])
    out = []
    for ref in refs:
        m = re.search(r"seasons/(\d+)/awards/(\d+)", ref)
        if not m:
            continue
        season, aid = m.group(1), m.group(2)
        if aid not in _AWARD_NAMES:
            info = fetch_extract(AWARD_URL.format(season=season, aid=aid), cache, f"award_{aid}",
                                 lambda d: {"name": d.get("name")})
            _AWARD_NAMES[aid] = info.get("name") or f"Prêmio {aid}"
        out.append({"season": season_label(int(season)), "award": _AWARD_NAMES[aid]})
    return sorted(out, key=lambda a: a["season"])


def fetch_json(url: str, cache: Optional[Path], key: str) -> dict:
    if cache:
        f = cache / f"{key}.json"
        if f.exists():
            return json.loads(f.read_text())
    data: dict = {}
    for attempt in range(4):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "nba-manager-roster-import"})
            with urllib.request.urlopen(req, timeout=30) as r:
                data = json.load(r)
            break
        except urllib.error.HTTPError as e:
            if e.code == 404:  # jogador sem estatísticas (ex.: calouro)
                break
            if attempt == 3:
                raise
            time.sleep(1.5 * (attempt + 1))
        except Exception:
            if attempt == 3:
                raise
            time.sleep(1.5 * (attempt + 1))
    if cache:
        cache.mkdir(parents=True, exist_ok=True)
        (cache / f"{key}.json").write_text(json.dumps(data))
    time.sleep(0.05)
    return data


# ------------------------------------------------------------------ estatísticas
def _split(v: str) -> tuple[float, float]:
    a, b = v.split("-")
    return float(a), float(b)


def season_lines(stats_json: dict) -> List[Dict[str, float]]:
    """Médias por temporada (mais recente primeiro), juntando passagens por vários times."""
    cat = next((c for c in stats_json.get("categories", []) if c["name"] == "averages"), None)
    if not cat:
        return []
    labels = cat["labels"]
    by_season: Dict[str, Dict[str, float]] = {}
    for st in cat.get("statistics", []):
        if not st.get("teamId"):  # linha de "Totals" de quem jogou por mais de um time
            continue
        row = dict(zip(labels, st["stats"]))
        season = st.get("season", {}).get("displayName", "?")
        try:
            gp = float(row["GP"])
            fgm, fga = _split(row["FG"])
            tpm, tpa = _split(row["3PT"])
            ftm, fta = _split(row["FT"])
            line = {
                "min": float(row["MIN"]), "fgm": fgm, "fga": fga, "tpm": tpm, "tpa": tpa,
                "ftm": ftm, "fta": fta, "orb": float(row["OR"]), "drb": float(row["DR"]),
                "ast": float(row["AST"]), "blk": float(row["BLK"]), "stl": float(row["STL"]),
                "pf": float(row["PF"]), "tov": float(row["TO"]), "pts": float(row["PTS"]),
            }
        except (KeyError, ValueError):
            continue
        tot = by_season.setdefault(season, {"gp": 0.0, **{k: 0.0 for k in line}})
        tot["gp"] += gp
        for k, v in line.items():
            tot[k] += v * gp
    out = []
    for season in sorted(by_season, reverse=True):
        tot = by_season[season]
        gp = tot["gp"]
        if gp > 0:
            out.append({"season": season, "gp": gp, **{k: v / gp for k, v in tot.items() if k != "gp"}})
    return out


CAREER_KEYS = ("GP", "GS", "MIN", "FG", "3PT", "FT", "OR", "DR", "AST", "STL", "BLK", "TO", "PF", "PTS")


def career_rows(stats_json: dict) -> List[dict]:
    """Linhas de carreira (médias por jogo) como no Basketball-Reference: uma por time e
    temporada, mais uma linha TOT quando o jogador passou por mais de um time."""
    cat = next((c for c in stats_json.get("categories", []) if c["name"] == "averages"), None)
    if not cat:
        return []
    labels = cat["labels"]
    rows = []
    for st in cat.get("statistics", []):
        row = dict(zip(labels, st["stats"]))
        try:
            vals = []
            for k in CAREER_KEYS:
                if k in ("FG", "3PT", "FT"):
                    vals.extend(_split(row[k]))
                else:
                    vals.append(float(row[k]))
        except (KeyError, ValueError):
            continue
        tid = st.get("teamId")
        team = ESPN_TEAMS.get(int(tid), "?") if tid else "TOT"
        rows.append({"s": st.get("season", {}).get("displayName", "?"), "t": team, "v": vals})
    return rows


def athlete_extra(pid: str, cache: Optional[Path]) -> dict:
    def pick(d):
        ath = d.get("athlete") or {}
        return {"draft": ath.get("displayDraft"), "debut": ath.get("debutYear")}
    return fetch_extract(ATHLETE_URL.format(pid=pid), cache, f"athlete_{pid}", pick)


def bio_of(a: dict) -> dict:
    bp = a.get("birthPlace") or {}
    place = ", ".join(x for x in (bp.get("city"), bp.get("state"), bp.get("country")) if x)
    return {
        "jersey": a.get("jersey"),
        "height": a.get("displayHeight"),
        "weight": a.get("displayWeight"),
        "born": (a.get("dateOfBirth") or "")[:10] or None,
        "birthplace": place or None,
        "college": (a.get("college") or {}).get("name"),
        "experience": int((a.get("experience") or {}).get("years") or 0),
    }


def blend(lines: List[Dict[str, float]]) -> Optional[Dict[str, float]]:
    """Média ponderada (por minutos jogados e recência) das últimas temporadas."""
    keys = ("min", "fgm", "fga", "tpm", "tpa", "ftm", "fta", "orb", "drb",
            "ast", "blk", "stl", "pf", "tov", "pts")
    acc = {k: 0.0 for k in keys}
    wsum = games = 0.0
    for line, w in zip(lines, SEASON_WEIGHTS):
        weight = w * line["gp"] * max(line["min"], 1)
        if weight <= 0:
            continue
        for k in keys:
            acc[k] += line[k] * weight
        wsum += weight
        games += line["gp"] * w
    if wsum == 0:
        return None
    res = {k: v / wsum for k, v in acc.items()}
    res["games"] = games
    return res


# ------------------------------------------------------------------ notas
def clamp(v: float, lo: float = 25, hi: float = 99) -> int:
    return int(max(lo, min(hi, round(v))))


def ovr(position: str, ratings: Dict[str, int]) -> int:
    return Player(0, "", position, 27, ratings, 0, Contract(0, 0)).overall


def raw_ratings(s: Dict[str, float], height_in: float, age: int) -> Dict[str, float]:
    m = max(s["min"], 6.0)

    def per36(k: str) -> float:
        return s[k] * 36 / m

    g = s["games"]
    tpa, tpm = s["tpa"], s["tpm"]
    fga2 = max(s["fga"] - tpa, 0.01)
    fg2 = (s["fgm"] - tpm) / fga2
    # regressão à média: poucas tentativas puxam o % para a média da liga
    tp_pct = (tpm * g + 0.34 * 60) / (tpa * g + 60)
    fg2_reg = (fg2 * fga2 * g + 0.52 * 80) / (fga2 * g + 80)
    ft_pct = (s["ftm"] * g + 0.75 * 40) / (s["fta"] * g + 40)
    h = height_in - 78  # polegadas acima de 6'6"

    return dict(
        three=40 + (tp_pct - 0.30) * 260 + min(per36("tpa"), 10) * 2.6,
        mid=40 + (ft_pct - 0.65) * 120 + (fg2_reg - 0.48) * 70 + min(per36("fga"), 20) * 0.8,
        inside=38 + (fg2_reg - 0.45) * 160 + per36("fta") * 2.2 + per36("pts") * 0.5 + h * 0.7,
        passing=36 + per36("ast") * 4.6 + min(s["ast"] / max(s["tov"], 0.3), 4) * 3,
        rebounding=30 + per36("orb") * 6.5 + per36("drb") * 3.0 + h * 0.6,
        defense=42 + per36("stl") * 7 + per36("blk") * 6 + h * 0.5 + min(s["min"], 36) * 0.35,
        athleticism=66 - max(0, age - 27) * 1.8 + per36("stl") * 3 + per36("orb") * 1.5
        + per36("fta") * 1.2 - max(0, h) * 0.4,
    )


def game_score(s: Dict[str, float]) -> float:
    return (s["pts"] + 0.4 * s["fgm"] - 0.7 * s["fga"] - 0.4 * (s["fta"] - s["ftm"])
            + 0.7 * s["orb"] + 0.3 * s["drb"] + s["stl"] + 0.7 * s["ast"] + 0.7 * s["blk"]
            - 0.4 * s["pf"] - s["tov"])


def production(s: Dict[str, float]) -> float:
    """Game Score por jogo, encolhido em direção a um reserva para quem jogou pouco."""
    g = s["games"]
    return game_score(s) * g / (g + 15) + 3.0 * 15 / (g + 15)


def overall_target(prod: float) -> float:
    """Game Score por jogo -> overall. Linear para separar bem as estrelas:
    ≈25 (MVP) -> 96, ≈18 (all-star) -> 81, ≈11 (titular) -> 66, ≈5 (reserva) -> 53."""
    return max(40.0, min(97.0, 42 + prod * 2.15))


def position_for(espn_pos: str, s: Optional[Dict[str, float]], height_in: float) -> str:
    p = (espn_pos or "").upper()
    if p in ("PG", "SG", "SF", "PF", "C"):
        return p
    m = max(s["min"], 6.0) if s else 1
    ast36 = s["ast"] * 36 / m if s else 0
    reb36 = (s["orb"] + s["drb"]) * 36 / m if s else 0
    if p == "G":
        return "PG" if ast36 >= 5.5 or height_in <= 75 else "SG"
    if p == "F":
        return "PF" if height_in >= 81 or reb36 >= 9 else "SF"
    if p == "C":
        return "C"
    return "SF"


def fit_ratings(raw: Dict[str, float], position: str, target: float) -> Dict[str, int]:
    """Mantém o perfil (pontos fortes/fracos) e ajusta o nível para o overall alvo."""
    base = ovr(position, {k: clamp(v) for k, v in raw.items()})
    ratings = {k: clamp(target + (v - base) * 0.75) for k, v in raw.items()}
    for _ in range(25):
        diff = target - ovr(position, ratings)
        if abs(diff) < 0.5:
            break
        ratings = {k: clamp(v + diff) for k, v in ratings.items()}
    return ratings


# ------------------------------------------------------------------ principal
def build(cache: Optional[Path]) -> dict:
    out = []
    for tid, abbr in ESPN_TEAMS.items():
        roster = fetch_json(ROSTER_URL.format(tid=tid), cache, f"roster_{tid}")
        athletes = roster.get("athletes", [])
        for a in athletes:
            stats = fetch_json(STATS_URL.format(pid=a["id"]), cache, f"stats_{a['id']}")
            po_stats = fetch_extract(PLAYOFF_STATS_URL.format(pid=a["id"]), cache, f"po_{a['id']}",
                                     lambda d: {"categories": [c for c in d.get("categories", [])
                                                               if c.get("name") == "averages"]})
            extra = athlete_extra(a["id"], cache)
            awards = award_list(a["id"], cache)
            s = blend(season_lines(stats))
            height = float(a.get("height") or 78)
            age = int(a.get("age") or 25)
            experience = int((a.get("experience") or {}).get("years") or 0)
            pos = position_for((a.get("position") or {}).get("abbreviation", ""), s, height)
            if s:
                target = overall_target(production(s))
                raw = raw_ratings(s, height, age)
            else:  # calouro / sem jogos na NBA
                target = 47 + min(max(height - 76, 0), 6) * 0.3
                raw = {k: 50.0 for k in RATING_KEYS}
                raw["athleticism"] = 64.0
            ratings = fit_ratings(raw, pos, target)
            overall = ovr(pos, ratings)
            youth = max(0, 26 - age)
            potential = clamp(overall + youth * (2.2 if not s else 1.6) + (3 if experience <= 1 else 0))
            contract = a.get("contract") or {}
            salary = contract.get("salary")
            years = contract.get("yearsRemaining")
            out.append({
                "name": a["fullName"], "team": abbr, "pos": pos, "age": age,
                "ratings": ratings, "potential": max(potential, overall),
                "salary": round(salary / 1e6, 1) if salary else None,
                "years": int(years) if years else None,
                "bio": {**bio_of(a), **extra},
                "career": career_rows(stats),
                "playoffs": career_rows(po_stats),
                "awards": awards,
            })
        print(f"{abbr}: {len(athletes)} jogadores", file=sys.stderr)
    out.sort(key=lambda x: (x["team"], -ovr(x["pos"], x["ratings"])))
    return {
        "source": "ESPN (API pública); notas calculadas das estatísticas das últimas 3 temporadas",
        "updated": date.today().isoformat(),
        "players": out,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", type=Path, help="pasta para guardar as respostas da API")
    args = ap.parse_args()
    data = build(args.cache)
    OUT.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")))
    print(f"{len(data['players'])} jogadores salvos em {OUT}")


if __name__ == "__main__":
    main()
