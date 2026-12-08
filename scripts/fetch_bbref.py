"""Baixa dados das páginas de jogador do Basketball-Reference para USO PESSOAL/LOCAL.

O resultado vai para nba_manager/bbref_data.json, que NÃO é versionado (.gitignore)
nem publicado no site estático (scripts/build_site.py o ignora). Só a versão
local do jogo (python -m nba_manager.web.app) usa esse arquivo.

Respeita o limite do site (no máximo ~20 acessos por minuto): espera alguns
segundos entre cada página e guarda tudo em cache, então pode ser interrompido
e retomado sem baixar de novo o que já veio.

Uso:
    python3 scripts/fetch_bbref.py                # todos os jogadores dos elencos reais
    python3 scripts/fetch_bbref.py --limit 5      # teste rápido
    python3 scripts/fetch_bbref.py --delay 4      # mais devagar
"""
from __future__ import annotations

import argparse
import html
import json
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.request
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REAL_FILE = ROOT / "nba_manager" / "real_rosters.json"
OUT_FILE = ROOT / "nba_manager" / "bbref_data.json"
CACHE = ROOT / ".bbref_cache"
BASE = "https://www.basketball-reference.com"
USER_AGENT = "nba-manager (script pessoal; uso local)"
SEASON_END = 2027  # temporada 2026-27 → página /teams/XXX/2027.html
TEAM_CODES = {"BKN": "BRK", "CHA": "CHO", "PHX": "PHO"}

STAT_TABLES = ("per_game_stats", "totals_stats", "per_minute_stats", "per_poss", "advanced", "shooting")
PLAYER_TABLES = [*STAT_TABLES, *(t + "_post" for t in STAT_TABLES),
                 "highs-reg-season", "highs-playoffs", "playoffs_series", "all_star", "all_salaries", "sims-career"]


class Blocked(Exception):
    pass


_last = [0.0]


def fetch(path: str, delay: float) -> str:
    """Página do Basketball-Reference, com cache em disco e espera entre acessos."""
    CACHE.mkdir(exist_ok=True)
    f = CACHE / (re.sub(r"[^A-Za-z0-9]+", "_", path).strip("_") + ".html")
    if f.exists():
        return f.read_text(encoding="utf-8")
    wait = _last[0] + delay - time.time()
    if wait > 0:
        time.sleep(wait)
    req = urllib.request.Request(BASE + path, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            text = r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        _last[0] = time.time()
        if e.code == 429:
            raise Blocked("O Basketball-Reference pediu para parar (HTTP 429). Espere uma hora e rode de novo;"
                          " o que já baixou fica no cache.") from e
        if e.code == 404:
            return ""
        raise
    _last[0] = time.time()
    f.write_text(text, encoding="utf-8")
    return text


def uncomment(page: str) -> str:
    # várias tabelas do site vêm dentro de comentários HTML
    return page.replace("<!--", "").replace("-->", "")


class TableParser(HTMLParser):
    """Extrai tabelas pelo id: colunas (data-stat, rótulo, dica) e linhas (data-stat → texto)."""

    def __init__(self, wanted):
        super().__init__(convert_charrefs=True)
        self.wanted = set(wanted)
        self.tables = {}
        self.cur = None
        self.section = None
        self.row = None
        self.cell = None
        self.header_rows = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "table" and a.get("id") in self.wanted:
            self.cur = {"cols": [], "rows": [], "foot": []}
            self.tables[a["id"]] = self.cur
            self.header_rows = []
        if self.cur is None:
            return
        if tag in ("thead", "tbody", "tfoot"):
            self.section = tag
        elif tag == "tr":
            self.row = {"_cls": a.get("class") or "", "_cells": []}
        elif tag in ("th", "td") and self.row is not None:
            self.cell = {"stat": a.get("data-stat") or "", "text": "", "tip": a.get("data-tip") or "",
                         "csv": a.get("data-append-csv") or "", "href": ""}
        elif tag == "a" and self.cell is not None and not self.cell["href"]:
            self.cell["href"] = a.get("href") or ""

    def handle_data(self, data):
        if self.cell is not None:
            self.cell["text"] += data

    def handle_endtag(self, tag):
        if self.cur is None:
            return
        if tag in ("th", "td") and self.cell is not None:
            self.cell["text"] = " ".join(self.cell["text"].split())
            self.row["_cells"].append(self.cell)
            self.cell = None
        elif tag == "tr" and self.row is not None:
            cells, cls = self.row["_cells"], self.row["_cls"]
            self.row = None
            if self.section == "thead":
                self.header_rows.append(cells)
            elif "thead" in cls or "over_header" in cls:
                pass
            elif cells:
                line = {c["stat"]: c["text"] for c in cells if c["stat"]}
                for c in cells:
                    if c["csv"]:
                        line["_id"] = c["csv"]
                    if c["href"].startswith("/players/") and "_id" not in line:
                        line["_id"] = c["href"].rsplit("/", 1)[-1].replace(".html", "")
                if "partial_table" in cls:
                    line["_partial"] = 1
                (self.cur["foot"] if self.section == "tfoot" else self.cur["rows"]).append(line)
        elif tag == "table":
            if self.header_rows:
                last = self.header_rows[-1]
                self.cur["cols"] = [[c["stat"], c["text"], re.sub(r"<[^>]+>", " ", html.unescape(c["tip"])).strip()]
                                    for c in last if c["stat"]]
            self.cur = None


def tables_of(page: str, ids):
    p = TableParser(ids)
    p.feed(uncomment(page))
    return p.tables


def text_of(fragment: str) -> str:
    t = " ".join(html.unescape(re.sub(r"<[^>]+>", " ", fragment)).replace("\xa0", " ").split())
    return re.sub(r"\s+([,.)])", r"\1", t).replace("( ", "(")


def parse_meta(page: str) -> dict:
    out = {}
    m = re.search(r'<div id="meta">(.*?)</div><!-- div#meta -->', page, re.S)
    if not m:
        return out
    meta = re.sub(r"<script.*?</script>", "", m.group(1), flags=re.S)
    img = re.search(r"<img[^>]+src='([^']+headshots[^']+)'", meta)
    if img:
        out["photo"] = img.group(1)
    paras = [text_of(p) for p in re.findall(r"<p[^>]*>(.*?)</p>", meta, re.S)]
    for t in paras:
        def after(label):
            mm = re.search(label + r"\s*:\s*(.*?)(?:\s*▪|$)", t)
            return mm.group(1).strip() if mm else None
        if t.startswith("Pronunciation"):
            out["pronunciation"] = t.split(":", 1)[1].strip()
        elif t.startswith("(") and t.endswith(")"):
            out["nicknames"] = t[1:-1]
        elif "Position:" in t:
            out["position"] = after("Position")
            out["shoots"] = after("Shoots")
        elif re.match(r"^\d+-\d+,", t):
            out["size"] = t
            cm = re.search(r"\((\d+)cm,\s*(\d+)kg\)", t)
            if cm:
                out["height_cm"], out["weight_kg"] = int(cm.group(1)), int(cm.group(2))
        elif t.startswith("Born"):
            out["born_text"] = re.sub(r"\s[a-z]{2}$", "", t.split(":", 1)[1].strip())
            place = re.search(r"\bin (.+)$", out["born_text"])
            if place:
                out["birthplace"] = place.group(1)
        elif t.startswith(("College", "Colleges")):
            out["college"] = t.split(":", 1)[1].strip()
        elif t.startswith("High School"):
            out["high_school"] = t.split(":", 1)[1].strip()
        elif t.startswith("Draft"):
            out["draft"] = t.split(":", 1)[1].strip()
        elif t.startswith("NBA Debut"):
            out["debut"] = t.split(":", 1)[1].strip()
        elif t.startswith(("Experience", "Career Length")):
            out["experience"] = t.split(":", 1)[1].strip()
        elif t.startswith("Relatives"):
            out["relatives"] = t.split(":", 1)[1].strip()
        elif t.startswith("Hall of Fame"):
            out["hall_of_fame"] = t.split(":", 1)[1].strip()
    birth = re.search(r'data-birth="([\d-]+)"', meta)
    if birth:
        out["born"] = birth.group(1)
    b = re.search(r'<ul id="bling">(.*?)</ul>', page, re.S)
    if b:
        out["bling"] = [{"text": text_of(li.group(2)), "tip": html.unescape(li.group(1) or "")}
                        for li in re.finditer(r'<li(?:[^>]*data-tip="([^"]*)")?[^>]*>(.*?)</li>', b.group(1), re.S)]
    return out


def compact(table: dict) -> dict:
    """Linhas como listas alinhadas às colunas (arquivo bem menor); some com linhas vazias."""
    stats = [c[0] for c in table["cols"]]
    def pack(rows):
        return [[r.get(k, "") for k in stats] + ([1] if r.get("_partial") else []) + ([r["_id"]] if r.get("_id") else [])
                for r in rows if any(r.get(k) for k in stats)]
    return {"cols": table["cols"], "rows": pack(table["rows"]), "foot": pack(table["foot"])}


def parse_contract(page: str) -> dict | None:
    m = re.search(r'<table[^>]*id="contracts_[a-z]+"[^>]*>(.*?)</table>(.*?<ul class=.bullets.>(.*?)</ul>)?',
                  uncomment(page), re.S)
    if not m:
        return None
    rows = [[text_of(c) for c in re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", tr, re.S)]
            for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", m.group(1), re.S)]
    notes = [text_of(li) for li in re.findall(r"<li>(.*?)</li>", m.group(3) or "", re.S)]
    return {"head": rows[0], "rows": rows[1:], "notes": notes} if rows else None


def player_data(page: str) -> dict:
    tables = {k: compact(t) for k, t in tables_of(page, PLAYER_TABLES).items()}
    data = {"meta": parse_meta(page), "tables": tables}
    contract = parse_contract(page)
    if contract:
        data["contract"] = contract
    return data


def norm(name: str) -> str:
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"\b(jr|sr|ii|iii|iv)\b\.?", "", s)
    return re.sub(r"[^a-z]", "", s)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--delay", type=float, default=3.5, help="segundos entre acessos (mínimo 3.1)")
    ap.add_argument("--limit", type=int, default=0, help="baixar só os N primeiros jogadores (teste)")
    args = ap.parse_args()
    delay = max(args.delay, 3.1)

    players = json.loads(REAL_FILE.read_text(encoding="utf-8"))["players"]
    out = json.loads(OUT_FILE.read_text(encoding="utf-8")) if OUT_FILE.exists() else {"players": {}}
    out["source"] = "Basketball-Reference (uso pessoal, não redistribuir)"

    # 1) elencos dos times → id do jogador no Basketball-Reference
    ids, all_ids = {}, {}
    try:
        for team in sorted({p["team"] for p in players}):
            code = TEAM_CODES.get(team, team)
            roster = tables_of(fetch(f"/teams/{code}/{SEASON_END}.html", delay), ["roster"]).get("roster")
            for row in (roster or {}).get("rows", []):
                if row.get("_id"):
                    ids[(team, norm(row.get("player", "")))] = row["_id"]
                    all_ids.setdefault(norm(row.get("player", "")), row["_id"])
            print(f"elenco {code}: {len((roster or {}).get('rows', []))} jogadores", flush=True)

        # 2) página de cada jogador
        todo = players[: args.limit] if args.limit else players
        missing = []
        for i, p in enumerate(todo, 1):
            key = norm(p["name"])
            pid = ids.get((p["team"], key)) or all_ids.get(key)
            if not pid:
                missing.append(p["name"])
                continue
            page = fetch(f"/players/{pid[0]}/{pid}.html", delay)
            if not page:
                missing.append(p["name"])
                continue
            out["players"][p["name"]] = {"id": pid, **player_data(page)}
            if i % 10 == 0 or i == len(todo):
                OUT_FILE.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
                print(f"{i}/{len(todo)} jogadores", flush=True)
    except Blocked as e:
        print(e, file=sys.stderr)
    finally:
        out["updated"] = time.strftime("%Y-%m-%d")
        OUT_FILE.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"{len(out['players'])} jogadores em {OUT_FILE}")
    if missing:
        print("Sem página encontrada:", ", ".join(missing))


if __name__ == "__main__":
    main()
