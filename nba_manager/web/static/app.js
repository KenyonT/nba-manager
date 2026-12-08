// NBA Manager — front-end
const $ = (sel, el = document) => el.querySelector(sel);
const $$ = (sel, el = document) => [...el.querySelectorAll(sel)];
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

let STATE = null;
let currentView = "dashboard";
let currentArg = null;
const plink = (id, name) => `<a class="plink" data-player="${id}">${esc(name)}</a>`;

// ------------------------------------------------------------------ backend
// Dois modos: servidor Flask local (/api/*) ou Python rodando no navegador (Pyodide),
// usado quando o site está hospedado como arquivos estáticos (GitHub Pages).
const PYODIDE_URL = "https://cdn.jsdelivr.net/pyodide/v0.26.4/full/";
const SAVE_KEY = "nba_manager_save_v1";
let backend = null; // "server" | "browser"
let pyApi = null;

function loading(text) {
  const el = $("#loading");
  if (text === false) return el.classList.add("hidden");
  $("#loading-text").textContent = text;
  el.classList.remove("hidden");
}
const nextFrame = () => new Promise((r) => setTimeout(r, 30));

async function detectBackend() {
  try {
    const res = await fetch("api/state");
    if (res.ok && (res.headers.get("content-type") || "").includes("json")) return "server";
  } catch (_) { /* sem servidor */ }
  return "browser";
}

async function bootPython() {
  loading("Carregando o motor do jogo (Python no navegador)… a primeira vez pode levar alguns segundos.");
  await new Promise((resolve, reject) => {
    const s = document.createElement("script");
    s.src = PYODIDE_URL + "pyodide.js";
    s.onload = resolve;
    s.onerror = () => reject(new Error("Não foi possível baixar o Pyodide."));
    document.head.appendChild(s);
  });
  const py = await loadPyodide({ indexURL: PYODIDE_URL });
  const files = await (await fetch("py/files.json", { cache: "no-cache" })).json();
  for (const f of files) {
    const code = await (await fetch("py/" + f, { cache: "no-cache" })).text();
    const path = "/home/pyodide/" + f;
    py.FS.mkdirTree(path.split("/").slice(0, -1).join("/"));
    py.FS.writeFile(path, code);
  }
  pyApi = py.runPython(`
import base64, sys, js
sys.path.insert(0, "/home/pyodide")
from nba_manager.league import League
from nba_manager.web.api import GameAPI

KEY = "${SAVE_KEY}"

def _save(lg):
    js.localStorage.setItem(KEY, base64.b64encode(lg.to_bytes()).decode())

def _load():
    raw = js.localStorage.getItem(KEY)
    if not raw:
        return None
    try:
        return League.from_bytes(base64.b64decode(raw))
    except Exception:
        return None

GameAPI(_load(), on_save=_save)
`);
  loading(false);
}

async function api(path, body) {
  const method = body === undefined ? "GET" : "POST";
  if (backend === "browser") {
    if (method === "POST") {
      if ($("#loading").classList.contains("hidden")) loading("Processando…");
      await nextFrame();
    }
    try {
      const out = JSON.parse(pyApi.handle_json(method, "/" + path, body === undefined ? "" : JSON.stringify(body)));
      if (out.status !== 200) throw new Error(out.data.error || "Erro");
      return out.data;
    } finally { if (method === "POST") loading(false); }
  }
  const opts = method === "GET" ? {} : {
    method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  };
  const res = await fetch(path, opts);
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || "Erro");
  return data;
}

function toast(msg) {
  const t = $("#toast");
  t.textContent = msg;
  t.classList.remove("hidden");
  clearTimeout(toast._t);
  toast._t = setTimeout(() => t.classList.add("hidden"), 3500);
}

const ratingClass = (v) => (v >= 80 ? "e" : v >= 70 ? "g" : v >= 60 ? "a" : v >= 50 ? "b" : "p");
const rcell = (v) => `<span class="r ${ratingClass(v)}">${v}</span>`;
const money = (v) => `$${Number(v).toFixed(1)}M`;
const pct = (v) => v.toFixed(3).replace(/^0/, "");

// ------------------------------------------------------------------ setup
async function showSetup() {
  $("#game").classList.add("hidden");
  $("#setup").classList.remove("hidden");
  const list = await api("api/franchises");
  let chosen = null;
  const byConf = { Leste: [], Oeste: [] };
  list.forEach((f) => byConf[f.conference].push(f));
  const isReal = () => $("input[name=mode]:checked").value === "real";
  const renderList = () => {
    $("#franchise-list").innerHTML = Object.entries(byConf).map(([conf, teams]) => `
      <div><h3>Conferência ${conf}</h3><div class="franchise-grid">
        ${teams.map((f) => `<button class="franchise ${f.id === chosen ? "selected" : ""}" data-id="${f.id}"><b>${f.id}</b><span>${esc(f.city)} ${esc(f.name)}</span>
          ${isReal() && f.stars.length ? `<span class="stars">${f.stars.map((p) => `${esc(p.name)} ${p.ovr}`).join("<br>")}</span>` : ""}</button>`).join("")}
      </div></div>`).join("");
    bindFranchises();
  };
  function bindFranchises() {
    $$(".franchise").forEach((b) => b.onclick = () => {
      $$(".franchise").forEach((x) => x.classList.remove("selected"));
      b.classList.add("selected");
      chosen = b.dataset.id;
      $("#start-btn").disabled = false;
    });
  }
  $$("input[name=mode]").forEach((r) => (r.onchange = renderList));
  renderList();
  $("#start-btn").onclick = async () => {
    STATE = await api("api/new", { team: chosen, seed: $("#seed").value, real: isReal() });
    STATE.active = true;
    startGame();
  };
}

// ------------------------------------------------------------------ shell
function startGame() {
  $("#setup").classList.add("hidden");
  $("#game").classList.remove("hidden");
  renderShell();
  const [v, a] = parseHash();
  render(v, a);
}

function renderShell() {
  const s = STATE, t = s.user_team;
  $("#my-team").innerHTML = `
    <div class="abbr">${t.id}</div>
    <div>${esc(t.full_name)}</div>
    <div class="rec">${t.wins}-${t.losses}</div>
    <div class="muted">${s.conf_rank}º no ${t.conference} · Força ${t.rating}</div>`;
  const phaseName = { regular: "Temporada regular", playoffs: "Playoffs", offseason: "Offseason" }[s.phase];
  const progress = s.phase === "regular" ? (100 * s.day / s.days) : 100;
  $("#phase-info").innerHTML = `
    <div class="phase-title">Temporada ${s.season_label} · ${phaseName}${s.phase === "regular" ? ` — dia ${s.day}/${s.days}` : ""}</div>
    <div class="progress"><div style="width:${progress}%"></div></div>`;
  const off = s.phase === "offseason";
  $$("[data-sim]").forEach((b) => b.classList.toggle("hidden", off));
  $("#advance-btn").classList.toggle("hidden", !off);
  $("#sim-phase").textContent = s.phase === "playoffs" ? "Simular playoffs" : "Até os playoffs";
  $$("[data-sim='week']").forEach((b) => b.classList.toggle("hidden", off || s.phase === "playoffs"));
}

const HASH_NAMES = { player: "jogador" };
function hashFor(view, arg) {
  return "#/" + (HASH_NAMES[view] || view) + (arg != null ? "/" + arg : "");
}
function parseHash() {
  const [name, arg] = location.hash.replace(/^#\/?/, "").split("/");
  const view = Object.keys(HASH_NAMES).find((k) => HASH_NAMES[k] === name) || name;
  return VIEWS[view] ? [view, arg ?? null] : ["dashboard", null];
}
function go(view, arg = null) {
  const h = hashFor(view, arg);
  if (location.hash !== h) { location.hash = h; return; } // hashchange chama render()
  render(view, arg);
}
function render(view, arg) {
  currentView = view;
  currentArg = arg;
  $$("#nav a").forEach((a) => a.classList.toggle("active", a.dataset.view === view));
  $("#view").innerHTML = `<div class="muted">Carregando…</div>`;
  window.scrollTo(0, 0);
  VIEWS[view](arg).catch((e) => ($("#view").innerHTML = `<div class="card">${esc(e.message)}</div>`));
}
window.addEventListener("hashchange", () => {
  if (!STATE || !STATE.active || $("#game").classList.contains("hidden")) return;
  const [v, a] = parseHash();
  render(v, a);
});
// clique em qualquer nome de jogador abre a página dele (fase de captura: vem antes dos cliques de linha)
document.addEventListener("click", (e) => {
  const a = e.target.closest("[data-player]");
  if (!a) return;
  e.preventDefault();
  e.stopPropagation();
  $("#modal").classList.add("hidden");
  go("player", a.dataset.player);
}, true);

async function refreshState() {
  const s = await api("api/state");
  STATE = s;
  renderShell();
}

// ------------------------------------------------------------------ componentes
function gameRow(g, teamId) {
  const home = g.home === teamId;
  const opp = home ? g.away : g.home;
  const won = g.winner === teamId;
  const my = home ? g.home_score : g.away_score;
  const their = home ? g.away_score : g.home_score;
  const ot = g.overtimes ? ` (${g.overtimes}OT)` : "";
  return `<div class="game-row" data-game="${g.idx}">
      <span class="${won ? "W" : "L"}">${won ? "V" : "D"}</span>
      <span>${home ? "vs" : "@"} <b>${opp}</b>${g.playoff ? ' <span class="tag">PO</span>' : ""}</span>
      <span><b>${my}</b>-${their}${ot}</span></div>`;
}

function bindGameRows(root = document) {
  $$("[data-game]", root).forEach((r) => (r.onclick = () => openBox(r.dataset.game)));
}

async function openBox(idx) {
  const g = await api(`api/game/${idx}`);
  const table = (team) => `
    <h3>${team}</h3><div class="table-wrap"><table>
      <tr><th class="l">Jogador</th><th>MIN</th><th>PTS</th><th>REB</th><th>AST</th><th>STL</th><th>BLK</th><th>TOV</th><th>FG</th><th>3P</th><th>FT</th></tr>
      ${g.box[team].map((p) => `<tr><td class="l name">${plink(p.id, p.name)}</td><td>${Math.round(p.min)}</td><td><b>${p.pts}</b></td>
        <td>${p.reb}</td><td>${p.ast}</td><td>${p.stl}</td><td>${p.blk}</td><td>${p.tov}</td>
        <td>${p.fgm}-${p.fga}</td><td>${p.tpm}-${p.tpa}</td><td>${p.ftm}-${p.fta}</td></tr>`).join("")}
    </table></div>`;
  $("#modal-body").innerHTML = `
    <div class="scoreline"><span>${g.away} ${g.away_score}</span><span class="muted">@</span><span>${g.home} ${g.home_score}</span>
    ${g.overtimes ? `<span class="muted">${g.overtimes}OT</span>` : ""}</div>
    ${table(g.away)}<br>${table(g.home)}`;
  $("#modal").classList.remove("hidden");
}

function rosterTable(team, { selectable = false, selected = new Set(), actions = null } = {}) {
  return `<div class="table-wrap"><table>
    <tr><th class="l">Jogador</th><th>Pos</th><th>Idade</th><th>OVR</th><th>POT</th>
      <th>3PT</th><th>MID</th><th>INS</th><th>PAS</th><th>REB</th><th>DEF</th><th>ATL</th>
      <th>Salário</th><th>Anos</th><th>J</th><th>PTS</th><th>REB</th><th>AST</th>${actions ? "<th></th>" : ""}</tr>
    ${team.roster.map((p) => `
      <tr class="${selectable ? "clickable" : ""} ${selected.has(p.id) ? "sel" : ""}" data-pid="${p.id}">
        <td class="l name">${plink(p.id, p.name)}${p.starter ? '<span class="tag starter">TIT</span>' : ""}${p.injured ? `<span class="tag inj">🚑 ${p.injured}</span>` : ""}</td>
        <td>${p.pos}</td><td>${p.age}</td><td>${rcell(p.ovr)}</td><td>${rcell(p.pot)}</td>
        <td>${p.ratings.three}</td><td>${p.ratings.mid}</td><td>${p.ratings.inside}</td><td>${p.ratings.passing}</td>
        <td>${p.ratings.rebounding}</td><td>${p.ratings.defense}</td><td>${p.ratings.athleticism}</td>
        <td>${money(p.salary)}</td><td>${p.years}</td><td>${p.stats.gp}</td>
        <td>${p.stats.pts}</td><td>${p.stats.reb}</td><td>${p.stats.ast}</td>
        ${actions ? `<td>${actions(p)}</td>` : ""}
      </tr>`).join("")}
  </table></div>`;
}

// ------------------------------------------------------------------ views
const VIEWS = {
  async dashboard() {
    const [team, games, standings] = await Promise.all([
      api(`api/team/${STATE.user_team.id}`), api("api/games?limit=8"), api("api/standings"),
    ]);
    const s = STATE, r = s.rules;
    const best = [...team.roster].sort((a, b) => b.stats.pts - a.stats.pts)[0];
    const conf = standings[team.conference];
    const champs = Object.entries(s.champions).map(([y, t]) => `${y}: <b>${t}</b>`).join(" · ");
    $("#view").innerHTML = `
      <div class="cards">
        <div class="card stat-card"><div class="label">Campanha</div><div class="value">${team.wins}-${team.losses}</div><div class="sub">${s.conf_rank}º na conferência ${team.conference}</div></div>
        <div class="card stat-card"><div class="label">Força do time</div><div class="value">${team.rating}</div><div class="sub">média ponderada da rotação</div></div>
        <div class="card stat-card"><div class="label">Folha salarial</div><div class="value">${money(team.payroll)}</div><div class="sub">teto ${money(r.cap)} · tax ${money(r.tax)}</div></div>
        <div class="card stat-card"><div class="label">Cestinha</div><div class="value">${best ? best.stats.pts : 0}</div><div class="sub">${best ? esc(best.name) : "-"} (PPJ)</div></div>
      </div>
      <div class="grid-2">
        <div class="card"><h3>Últimos jogos</h3><div class="game-list">${games.map((g) => gameRow(g, team.id)).join("") || '<span class="muted">Nenhum jogo ainda. Clique em “Simular”.</span>'}</div></div>
        <div class="card"><h3>Conferência ${team.conference}</h3>${standingsTable(conf.slice(0, 10))}</div>
      </div>
      <div class="grid-2">
        <div class="card"><h3>Notícias</h3><ul class="news">${s.news.map((n) => `<li>${esc(n)}</li>`).join("") || '<li class="muted">Sem notícias.</li>'}</ul></div>
        <div class="card"><h3>Campeões</h3>${champs || '<span class="muted">Nenhum campeão ainda.</span>'}</div>
      </div>`;
    bindGameRows();
  },

  async roster() {
    const team = await api(`api/team/${STATE.user_team.id}`);
    const starters = new Set(team.roster.filter((p) => p.starter).map((p) => p.id));
    const render = () => {
      $("#view").innerHTML = `
        <div class="card">
          <div class="trade-bar"><h2>${esc(team.full_name)} — elenco (${team.roster.length})</h2>
            <div class="sim-buttons"><span class="muted">Clique nos jogadores para escolher 5 titulares (${starters.size}/5)</span>
              <button class="btn small" id="auto-starters">Automático</button>
              <button class="btn small primary" id="save-starters" ${starters.size === 5 ? "" : "disabled"}>Salvar titulares</button></div></div>
          ${rosterTable({ ...team, roster: team.roster.map((p) => ({ ...p, starter: starters.has(p.id) })) }, {
            selectable: true,
            actions: (p) => `<button class="btn small danger" data-release="${p.id}">Dispensar</button>`,
          })}
        </div>`;
      $$("tr[data-pid]").forEach((tr) => (tr.onclick = (e) => {
        if (e.target.closest("[data-release]")) return;
        const id = Number(tr.dataset.pid);
        if (starters.has(id)) starters.delete(id);
        else if (starters.size < 5) starters.add(id);
        render();
      }));
      $("#auto-starters").onclick = async () => { await api("api/starters", { ids: [] }); toast("Titulares automáticos."); go("roster"); };
      $("#save-starters").onclick = async () => { await api("api/starters", { ids: [...starters] }); toast("Titulares salvos!"); go("roster"); };
      $$("[data-release]").forEach((b) => (b.onclick = async () => {
        const p = team.roster.find((x) => x.id === Number(b.dataset.release));
        if (!confirm(`Dispensar ${p.name}?`)) return;
        const r = await api("api/release", { id: p.id });
        toast(r.message); await refreshState(); go("roster");
      }));
    };
    render();
  },

  async games() {
    const teams = await api("api/teams");
    const sel = VIEWS.games.team || STATE.user_team.id;
    const games = await api(`api/games?team=${sel}&limit=120`);
    $("#view").innerHTML = `
      <div class="card">
        <div class="trade-bar"><h2>Jogos</h2>
          <select id="games-team">${teams.map((t) => `<option value="${t.id}" ${t.id === sel ? "selected" : ""}>${esc(t.full_name)}</option>`).join("")}</select></div>
        <div class="game-list">${games.map((g) => gameRow(g, sel)).join("") || '<span class="muted">Nenhum jogo.</span>'}</div>
      </div>`;
    $("#games-team").onchange = (e) => { VIEWS.games.team = e.target.value; go("games"); };
    bindGameRows();
  },

  async standings() {
    const st = await api("api/standings");
    $("#view").innerHTML = `<div class="grid-2">${Object.entries(st).map(([c, teams]) =>
      `<div class="card"><h3>Conferência ${c}</h3>${standingsTable(teams, true)}</div>`).join("")}</div>`;
    $$("tr[data-team]").forEach((tr) => (tr.onclick = () => openTeam(tr.dataset.team)));
  },

  async leaders() {
    const L = await api("api/leaders");
    const labels = { pts: "Pontos", reb: "Rebotes", ast: "Assistências", stl: "Roubos", blk: "Tocos" };
    $("#view").innerHTML = `<div class="cards">${Object.entries(L).map(([k, ps]) => `
      <div class="card"><h3>${labels[k]} por jogo</h3><table>
        ${ps.map((p, i) => `<tr class="${p.team === STATE.user_team.id ? "me" : ""}"><td class="l">${i + 1}. <span class="name">${plink(p.id, p.name)}</span> <span class="muted">${p.team}</span></td><td><b>${p.stats[k]}</b></td></tr>`).join("")
        || '<tr><td class="l muted">Sem dados ainda.</td></tr>'}
      </table></div>`).join("")}</div>`;
  },

  async market() {
    const [fas, team] = await Promise.all([api("api/free-agents"), api(`api/team/${STATE.user_team.id}`)]);
    const r = STATE.rules;
    const space = r.cap - team.payroll;
    $("#view").innerHTML = `
      <div class="cards">
        <div class="card stat-card"><div class="label">Folha</div><div class="value">${money(team.payroll)}</div></div>
        <div class="card stat-card"><div class="label">Espaço no teto</div><div class="value" style="color:${space >= 0 ? "var(--win)" : "var(--loss)"}">${money(space)}</div><div class="sub">contratos até $2.0M sempre cabem</div></div>
        <div class="card stat-card"><div class="label">Elenco</div><div class="value">${team.roster.length}/${r.roster_max}</div></div>
      </div>
      <div class="card"><h3>Agentes livres</h3><div class="table-wrap"><table>
        <tr><th class="l">Jogador</th><th>Pos</th><th>Idade</th><th>OVR</th><th>POT</th><th>3PT</th><th>INS</th><th>PAS</th><th>REB</th><th>DEF</th><th>Pede</th><th>Anos</th><th></th></tr>
        ${fas.map((p) => `<tr><td class="l name">${plink(p.id, p.name)}</td><td>${p.pos}</td><td>${p.age}</td><td>${rcell(p.ovr)}</td><td>${rcell(p.pot)}</td>
          <td>${p.ratings.three}</td><td>${p.ratings.inside}</td><td>${p.ratings.passing}</td><td>${p.ratings.rebounding}</td><td>${p.ratings.defense}</td>
          <td>${money(p.salary)}</td><td>${p.years}</td><td><button class="btn small primary" data-sign="${p.id}">Contratar</button></td></tr>`).join("")}
      </table></div></div>`;
    $$("[data-sign]").forEach((b) => (b.onclick = async () => {
      const res = await api("api/sign", { id: Number(b.dataset.sign) });
      toast(res.message); await refreshState(); go("market");
    }));
  },

  async trade() {
    const teams = (await api("api/teams")).filter((t) => t.id !== STATE.user_team.id);
    const other = VIEWS.trade.other || teams[0].id;
    const [mine, theirs] = await Promise.all([api(`api/team/${STATE.user_team.id}`), api(`api/team/${other}`)]);
    const give = new Set(), get = new Set();
    const mini = (team, set, side) => `<div class="table-wrap"><table>
      <tr><th class="l">Jogador</th><th>Pos</th><th>Idade</th><th>OVR</th><th>POT</th><th>Salário</th><th>Anos</th></tr>
      ${team.roster.map((p) => `<tr class="clickable ${set.has(p.id) ? "sel" : ""}" data-side="${side}" data-pid="${p.id}">
        <td class="l name">${plink(p.id, p.name)}</td><td>${p.pos}</td><td>${p.age}</td><td>${rcell(p.ovr)}</td><td>${rcell(p.pot)}</td><td>${money(p.salary)}</td><td>${p.years}</td></tr>`).join("")}
    </table></div>`;
    const render = async () => {
      const sum = (team, set) => team.roster.filter((p) => set.has(p.id)).reduce((a, p) => a + p.salary, 0);
      let evalTxt = "Selecione jogadores dos dois lados.";
      if (give.size && get.size) {
        const ev = await api("api/trade/evaluate", { give: [...give], get: [...get] });
        evalTxt = ev.likely ? "✅ Proposta parece interessante para eles." : "❌ Provavelmente vão recusar — ofereça mais valor.";
      }
      $("#view").innerHTML = `
        <div class="card trade-bar">
          <label>Time parceiro <select id="trade-team">${teams.map((t) => `<option value="${t.id}" ${t.id === other ? "selected" : ""}>${esc(t.full_name)} (${t.wins}-${t.losses})</option>`).join("")}</select></label>
          <div class="meter"><div>Você envia <b>${money(sum(mine, give))}</b> · recebe <b>${money(sum(theirs, get))}</b></div><div class="muted">${evalTxt}</div></div>
          <button class="btn primary" id="propose" ${give.size && get.size ? "" : "disabled"}>Propor troca</button>
        </div>
        <div class="trade-cols">
          <div class="card"><h3>Você envia — ${mine.id}</h3>${mini(mine, give, "give")}</div>
          <div class="card"><h3>Você recebe — ${theirs.id}</h3>${mini(theirs, get, "get")}</div>
        </div>`;
      $("#trade-team").onchange = (e) => { VIEWS.trade.other = e.target.value; go("trade"); };
      $$("tr[data-side]").forEach((tr) => (tr.onclick = () => {
        const set = tr.dataset.side === "give" ? give : get;
        const id = Number(tr.dataset.pid);
        set.has(id) ? set.delete(id) : set.add(id);
        render();
      }));
      $("#propose").onclick = async () => {
        const res = await api("api/trade", { other, give: [...give], get: [...get] });
        toast(res.message);
        if (res.ok) { await refreshState(); go("trade"); }
      };
    };
    render();
  },

  async playoffs() {
    const rounds = await api("api/playoffs");
    if (!rounds.length) {
      $("#view").innerHTML = `<div class="card"><h2>Playoffs</h2><p class="muted">Os playoffs começam depois do dia ${STATE.days}. Os 8 melhores de cada conferência se classificam.</p></div>`;
      return;
    }
    const champ = STATE.champions[STATE.season];
    $("#view").innerHTML = `
      ${champ ? `<div class="card champion">🏆 <b>${champ}</b> campeão de ${STATE.season_label}!</div>` : ""}
      <div class="card"><div class="bracket">${rounds.map((r) => `
        <div><h3>${r.name}</h3>${r.series.map((s) => `
          <div class="series">
            <div class="${s.winner === s.high ? "won" : ""}"><span>${s.high}</span><span>${s.wins_high}</span></div>
            <div class="${s.winner === s.low ? "won" : ""}"><span>${s.low}</span><span>${s.wins_low}</span></div>
          </div>`).join("")}</div>`).join("")}</div></div>`;
  },
};

// ------------------------------------------------------------------ página do jogador
// Estrutura inspirada nas páginas de jogador do Basketball-Reference.
const POS_NAMES = { PG: "Armador", SG: "Ala-armador", SF: "Ala", PF: "Ala-pivô", C: "Pivô" };
const RATING_LABELS = [["three", "Arremesso de 3"], ["mid", "Média distância"], ["inside", "Garrafão"],
  ["passing", "Passe"], ["rebounding", "Rebote"], ["defense", "Defesa"], ["athleticism", "Físico"]];
const MONTHS = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"];
const STAT_NAMES = { pts: "Pontos", reb: "Rebotes", ast: "Assistências", stl: "Roubos", blk: "Tocos" };
const AWARD_PT = {
  "MVP": "MVP", "Finals MVP": "MVP das Finais", "Defensive Player of the Year": "Defensor do Ano",
  "Rookie of the Year": "Calouro do Ano", "Sixth Man of the Year": "Sexto Homem do Ano",
  "Most Improved Player": "Jogador que Mais Evoluiu", "All-NBA 1st Team": "All-NBA 1º Time",
  "All-NBA 2nd Team": "All-NBA 2º Time", "All-NBA 3rd Team": "All-NBA 3º Time",
  "All-Defensive 1st Team": "All-Defensive 1º Time", "All-Defensive 2nd Team": "All-Defensive 2º Time",
  "All-Rookie 1st Team": "All-Rookie 1º Time", "All-Rookie 2nd Team": "All-Rookie 2º Time",
  "All-Star MVP": "MVP do All-Star", "Clutch Player of the Year": "Jogador Decisivo do Ano",
  "NBA Cup All-Tournament Team": "Seleção da NBA Cup", "NBA Cup MVP": "MVP da NBA Cup",
  "NBA Eastern Conference Finals MVP": "MVP das Finais do Leste", "NBA Western Conference Finals MVP": "MVP das Finais do Oeste",
  "Twyman-Stokes Teammate of the Year Award": "Companheiro do Ano (Twyman-Stokes)",
};
const PACE_EST = 99; // posses por 48 min usadas para estimar "por 100 posses" das temporadas reais

const div0 = (a, b) => (b ? a / b : null);
const f1 = (v) => (v == null || Number.isNaN(v) ? "" : v.toFixed(1));
const f0 = (v) => (v == null || Number.isNaN(v) ? "" : Math.round(v).toString());
const p3 = (v) => (v == null || Number.isNaN(v) ? "" : v.toFixed(3).replace(/^0/, ""));
const sgn = (v) => (v == null || Number.isNaN(v) ? "" : (v > 0 ? "+" : "") + v.toFixed(1));

function heightCm(disp) {
  const m = /(\d+)'\s*(\d+)/.exec(disp || "");
  return m ? Math.round((Number(m[1]) * 12 + Number(m[2])) * 2.54) : null;
}
function weightKg(disp) {
  const m = /(\d+)/.exec(disp || "");
  return m ? Math.round(Number(m[1]) * 0.4536) : null;
}
function ageAt(born, isoDate) {
  if (!born) return null;
  const b = new Date(born + "T00:00:00"), d = new Date(isoDate + "T00:00:00");
  let a = d.getFullYear() - b.getFullYear();
  if (d.getMonth() < b.getMonth() || (d.getMonth() === b.getMonth() && d.getDate() < b.getDate())) a--;
  return a;
}
// idade na temporada: idade em 1º de fevereiro do ano em que ela termina
const seasonAge = (born, season) => ageAt(born, `${Number(season.slice(0, 4)) + 1}-02-01`);
const awardName = (a) => AWARD_PT[a] || a;

// junta linhas (médias por jogo) ponderando pelos jogos; "gs" é total de jogos como titular
function aggregate(rows) {
  const keys = ["min", "fgm", "fga", "tpm", "tpa", "ftm", "fta", "orb", "drb", "reb", "ast", "stl", "blk", "tov", "pf", "pts", "pm", "poss"];
  const gp = rows.reduce((a, r) => a + r.gp, 0);
  const out = { gp, gs: rows.every((r) => r.gs != null) ? rows.reduce((a, r) => a + r.gs, 0) : null };
  for (const k of keys) {
    out[k] = gp && rows.every((r) => r[k] != null) ? rows.reduce((a, r) => a + r[k] * r.gp, 0) / gp : null;
  }
  return out;
}
// linhas que contam na carreira: a linha TOT substitui as linhas por time de uma mesma temporada
function careerRows(rows) {
  const bySeason = {};
  rows.forEach((r) => (bySeason[r.season + r.source] ||= []).push(r));
  return Object.values(bySeason).flatMap((rs) => rs.find((r) => r.team === "TOT") ? [rs.find((r) => r.team === "TOT")] : rs);
}

const STAT_TABS = {
  pergame: "Por jogo", totals: "Totais", per36: "Por 36 min", per100: "Por 100 posses", advanced: "Avançadas",
};

function mult(r, tab) {
  if (tab === "totals") return r.gp;
  if (tab === "per36") return div0(36, r.min);
  if (tab === "per100") {
    const poss = r.poss != null ? r.poss : (r.min / 48) * PACE_EST;
    return div0(100, poss);
  }
  return 1;
}

function statHead(tab) {
  const lead = `<th class="l">Temp.</th><th>Idade</th><th class="l">Time</th><th>J</th>`;
  if (tab === "advanced") {
    return `<tr>${lead}<th>MIN</th><th title="True Shooting %">TS%</th><th title="Effective FG%">eFG%</th>
      <th title="Tentativas de 3 / arremessos">3PAr</th><th title="Lances livres / arremessos">FTr</th>
      <th title="Erros a cada 100 jogadas">TOV%</th><th>AST/TOV</th><th title="Game Score por jogo">GmSc</th>
      <th title="Saldo de pontos com o jogador em quadra (só jogo simulado)">+/-</th></tr>`;
  }
  return `<tr>${lead}<th>JT</th><th>MIN</th>
    <th>FG</th><th>FGA</th><th>FG%</th><th>3P</th><th>3PA</th><th>3P%</th><th>2P</th><th>2PA</th><th>2P%</th><th>eFG%</th>
    <th>FT</th><th>FTA</th><th>FT%</th><th>ORB</th><th>DRB</th><th>TRB</th><th>AST</th><th>STL</th><th>BLK</th><th>TOV</th><th>PF</th><th>PTS</th></tr>`;
}

function statCells(r, tab) {
  const efg = div0(r.fgm + 0.5 * r.tpm, r.fga);
  if (tab === "advanced") {
    const ts = div0(r.pts, 2 * (r.fga + 0.44 * r.fta));
    const gmsc = r.pf == null ? null : r.pts + 0.4 * r.fgm - 0.7 * r.fga - 0.4 * (r.fta - r.ftm) + 0.7 * r.orb + 0.3 * r.drb + r.stl + 0.7 * r.ast + 0.7 * r.blk - 0.4 * r.pf - r.tov;
    return `<td>${f1(r.min)}</td><td>${p3(ts)}</td><td>${p3(efg)}</td><td>${p3(div0(r.tpa, r.fga))}</td><td>${p3(div0(r.fta, r.fga))}</td>
      <td>${f1(100 * div0(r.tov, r.fga + 0.44 * r.fta + r.tov))}</td><td>${f1(div0(r.ast, r.tov))}</td><td>${f1(gmsc)}</td><td>${sgn(r.pm)}</td>`;
  }
  const m = mult(r, tab) ?? 0;
  const fmt = tab === "totals" ? f0 : f1;
  const v = (x) => (x == null ? "" : fmt(x * m));
  const fg2m = r.fgm - r.tpm, fg2a = r.fga - r.tpa;
  const minCell = tab === "totals" ? f0(r.min * r.gp) : tab === "pergame" ? f1(r.min) : "";
  return `<td>${r.gs == null ? "" : f0(r.gs)}</td><td>${minCell}</td>
    <td>${v(r.fgm)}</td><td>${v(r.fga)}</td><td>${p3(div0(r.fgm, r.fga))}</td>
    <td>${v(r.tpm)}</td><td>${v(r.tpa)}</td><td>${p3(div0(r.tpm, r.tpa))}</td>
    <td>${v(fg2m)}</td><td>${v(fg2a)}</td><td>${p3(div0(fg2m, fg2a))}</td><td>${p3(efg)}</td>
    <td>${v(r.ftm)}</td><td>${v(r.fta)}</td><td>${p3(div0(r.ftm, r.fta))}</td>
    <td>${v(r.orb)}</td><td>${v(r.drb)}</td><td>${v(r.reb)}</td><td>${v(r.ast)}</td><td>${v(r.stl)}</td><td>${v(r.blk)}</td>
    <td>${v(r.tov)}</td><td>${v(r.pf)}</td><td><b>${v(r.pts)}</b></td>`;
}

function seasonTable(pl, tab, kind) {
  const rows = pl[kind];
  if (!rows.length) return `<p class="muted">${kind === "playoffs" ? "Nunca jogou playoffs." : "Sem estatísticas ainda."}</p>`;
  const born = pl.bio.born;
  const line = (r) => {
    const age = r.age ?? (born ? seasonAge(born, r.season) : "");
    const tags = (r.source === "sim" ? ' <span class="tag sim">SIM</span>' : "") + (r.current ? ' <span class="tag">atual</span>' : "") + (r.champion && kind === "playoffs" ? " 🏆" : "");
    return `<tr class="${r.team === "TOT" ? "tot" : ""}"><td class="l">${r.season}${tags}</td><td>${age ?? ""}</td><td class="l">${r.team}</td><td>${r.gp}</td>${statCells(r, tab)}</tr>`;
  };
  const careerLine = (label, rs) => {
    if (!rs.length) return "";
    const c = aggregate(careerRows(rs));
    const n = new Set(rs.map((r) => r.season)).size;
    return `<tr class="career"><td class="l">${label}</td><td></td><td class="l">${n} temp.</td><td>${c.gp}</td>${statCells(c, tab)}</tr>`;
  };
  return `<div class="table-wrap"><table class="stats">${statHead(tab)}${rows.map(line).join("")}
    ${careerLine("Carreira NBA", rows.filter((r) => r.source === "real"))}${careerLine("No jogo (simulado)", rows.filter((r) => r.source === "sim"))}
  </table></div>`;
}

function highsTable(pl, kind) {
  const rows = pl.highs.filter((h) => h[kind === "playoffs" ? "po" : "reg"]);
  if (!rows.length) return '<p class="muted">Sem jogos registrados no simulador.</p>';
  const cols = [["min", "MIN"], ["fgm", "FG"], ["fga", "FGA"], ["tpm", "3P"], ["tpa", "3PA"], ["ftm", "FT"], ["fta", "FTA"],
    ["orb", "ORB"], ["drb", "DRB"], ["reb", "TRB"], ["ast", "AST"], ["stl", "STL"], ["blk", "BLK"], ["tov", "TOV"], ["pf", "PF"], ["pts", "PTS"]];
  const body = rows.map((h) => {
    const x = h[kind === "playoffs" ? "po" : "reg"];
    return `<tr><td class="l">${h.season} <span class="tag sim">SIM</span>${h.current ? ' <span class="tag">atual</span>' : ""}</td><td class="l">${h.team}</td>${cols.map(([k]) => `<td>${k === "pts" ? `<b>${f0(x[k])}</b>` : f0(x[k])}</td>`).join("")}</tr>`;
  }).join("");
  const best = {};
  rows.forEach((h) => { const x = h[kind === "playoffs" ? "po" : "reg"]; cols.forEach(([k]) => (best[k] = Math.max(best[k] ?? -Infinity, x[k] ?? 0))); });
  return `<div class="table-wrap"><table class="stats"><tr><th class="l">Temp.</th><th class="l">Time</th>${cols.map(([, l]) => `<th>${l}</th>`).join("")}</tr>
    ${body}<tr class="career"><td class="l">Carreira</td><td></td>${cols.map(([k]) => `<td>${f0(best[k])}</td>`).join("")}</tr></table></div>`;
}

function bling(awards) {
  const count = {};
  awards.forEach((a) => {
    const n = awardName(a.award);
    (count[n] ||= []).push(a.season);
  });
  const order = ["Campeão da NBA", "MVP", "MVP das Finais", "Defensor do Ano", "Calouro do Ano", "Sexto Homem do Ano"];
  const names = Object.keys(count).sort((a, b) => ((order.indexOf(a) + 1 || 99) - (order.indexOf(b) + 1 || 99)) || count[b].length - count[a].length);
  return names.map((n) => {
    const ss = count[n];
    const label = ss.length > 1 ? `${ss.length}x ${n}` : `${ss[0]} ${n}`;
    return `<span class="bling ${n.startsWith("Campeão") ? "gold" : ""}" title="${esc(ss.join(", "))}">${esc(label)}</span>`;
  }).join("");
}


// ---------- dados do Basketball-Reference (só na versão local, se scripts/fetch_bbref.py foi rodado)
const BB_TABLE = { pergame: "per_game_stats", totals: "totals_stats", per36: "per_minute_stats", per100: "per_poss", advanced: "advanced", shooting: "shooting" };
const BB_HIDE = new Set(["comp_name_abbr", "lg_id", "league"]);

function bbTable(t, { linkIds = false } = {}) {
  if (!t || !t.rows.length) return null;
  const n = t.cols.length;
  const keep = t.cols.map((c, i) => [c, i]).filter(([c]) => !BB_HIDE.has(c[0]));
  const left = new Set(["year_id", "season", "team_name_abbr", "team", "team_id", "pos", "player", "awards", "ps_round", "opp_name_abbr", "series_result", "team_name"]);
  const cell = (r, c, i) => {
    let v = esc(r[i] ?? "");
    if (linkIds && c[0] === "player" && typeof r[r.length - 1] === "string" && r.length > n) v = `<span>${v}</span>`;
    return `<td class="${left.has(c[0]) ? "l" : ""}">${v}</td>`;
  };
  const line = (r, cls = "") => `<tr class="${cls} ${r[n] === 1 ? "partial" : ""}">${keep.map(([c, i]) => cell(r, c, i)).join("")}</tr>`;
  return `<div class="table-wrap"><table class="stats bb">
    <tr>${keep.map(([c]) => `<th class="${left.has(c[0]) ? "l" : ""}" title="${esc(c[2] || "")}">${esc(c[1])}</th>`).join("")}</tr>
    ${t.rows.map((r) => line(r)).join("")}${t.foot.map((r) => line(r, "career")).join("")}</table></div>`;
}

const simOnly = (pl) => ({ ...pl, regular: pl.regular.filter((r) => r.source === "sim"), playoffs: pl.playoffs.filter((r) => r.source === "sim") });

function statsBlock(pl, tab, kind) {
  if (!pl.bbref) return seasonTable(pl, tab, kind);
  const t = pl.bbref.tables[BB_TABLE[tab] + (kind === "playoffs" ? "_post" : "")];
  const real = bbTable(t) || `<p class="muted">${kind === "playoffs" ? "Nunca jogou playoffs." : "Sem dados."}</p>`;
  const sim = simOnly(pl);
  const simRows = sim[kind].length && tab !== "shooting"
    ? `<h4 class="sub">No simulador <span class="tag sim">SIM</span></h4>${seasonTable(sim, tab, kind)}` : "";
  return real + simRows;
}

function highsBlock(pl, kind) {
  if (!pl.bbref) return highsTable(pl, kind);
  const t = bbTable(pl.bbref.tables[kind === "playoffs" ? "highs-playoffs" : "highs-reg-season"]);
  const simHas = pl.highs.some((h) => h[kind === "playoffs" ? "po" : "reg"]);
  return (t || '<p class="muted">Sem dados.</p>') + (simHas ? `<h4 class="sub">No simulador <span class="tag sim">SIM</span></h4>${highsTable(pl, kind)}` : "");
}

function bbBling(meta) {
  return (meta.bling || []).map((x) => `<span class="bling ${/champ$/i.test(x.text) && !/scoring|assist|rebound|steal|block/i.test(x.text) ? "gold" : ""}" title="${esc(x.tip)}">${esc(x.text)}</span>`).join("");
}

function bbHeader(pl, m) {
  const row = (label, v) => (v ? `<p><b>${label}:</b> ${esc(v)}</p>` : "");
  return `
    ${m.pronunciation ? `<p class="muted">Pronúncia: ${esc(m.pronunciation)}</p>` : ""}
    ${m.nicknames ? `<p class="muted">(${esc(m.nicknames)})</p>` : ""}
    <p><b>Posição:</b> ${esc(m.position || pl.pos)}${m.shoots ? ` ▪ <b>Arremessa com a:</b> ${m.shoots === "Right" ? "direita" : m.shoots === "Left" ? "esquerda" : esc(m.shoots)}` : ""}</p>
    ${m.size ? `<p>${esc(m.size)}</p>` : ""}
    <p><b>Time:</b> ${pl.team ? `<a class="team-link" data-team="${pl.team}">${esc(pl.team_name)}</a>` : esc(pl.team_name)}</p>
    ${row("Nascimento", m.born_text)}${row("Universidade", m.college)}${row("Ensino médio", m.high_school)}
    ${row("Draft", m.draft)}${row("Estreia na NBA", m.debut)}${row("Experiência", m.experience)}
    ${row("Parentes", m.relatives)}${row("Hall da Fama", m.hall_of_fame)}`;
}

VIEWS.player = async (id) => {
  const pl = await api(`api/player/${id}`);
  const b = pl.bio || {};
  const cm = heightCm(b.height), kg = weightKg(b.weight);
  const today = new Date().toISOString().slice(0, 10);
  const born = b.born ? new Date(b.born + "T00:00:00") : null;
  const bornTxt = born ? `${born.getDate()} de ${MONTHS[born.getMonth()]} de ${born.getFullYear()} (${ageAt(b.born, today)} anos)${b.birthplace ? ` em ${esc(b.birthplace)}` : ""}` : null;
  const initials = pl.name.split(" ").map((w) => w[0]).slice(0, 2).join("");
  const draft = b.draft ? esc(b.draft).replace(/Rd (\d+), Pk (\d+)/, "$1ª rodada, $2ª escolha") : (pl.real ? "Não draftado" : null);

  const cur = pl.regular.find((r) => r.current);
  const firstReal = pl.regular.find((r) => r.source === "real");
  const debut = b.debut || (firstReal ? `temporada ${firstReal.season}` : null);
  const realRows = pl.regular.filter((r) => r.source === "real");
  const career = pl.regular.length ? aggregate(careerRows(realRows.length ? realRows : pl.regular)) : null;
  const sumCol = (label, r) => !r ? "" : `<div class="sum-col"><div class="sum-h">${label}</div>
      <div><span>J</span><b>${r.gp}</b></div><div><span>PTS</span><b>${f1(r.pts)}</b></div><div><span>REB</span><b>${f1(r.reb)}</b></div>
      <div><span>AST</span><b>${f1(r.ast)}</b></div><div><span>FG%</span><b>${f1(100 * div0(r.fgm, r.fga))}</b></div>
      <div><span>3P%</span><b>${f1(100 * div0(r.tpm, r.tpa))}</b></div><div><span>FT%</span><b>${f1(100 * div0(r.ftm, r.fta))}</b></div>
      <div><span>eFG%</span><b>${f1(100 * div0(r.fgm + 0.5 * r.tpm, r.fga))}</b></div></div>`;

  const last5 = pl.gamelog.slice(-5).reverse();
  const logRow = (g, i) => `<tr class="clickable" data-game="${g.idx}"><td class="l">${i}${g.playoff ? ' <span class="tag">PO</span>' : ""}</td>
      <td class="l">${g.home ? "" : "@"}${g.opp}</td><td class="l"><span class="${g.won ? "W" : "L"}">${g.won ? "V" : "D"}</span> ${g.score}</td>
      <td>${g.gs ? "*" : ""}</td><td>${Math.round(g.min)}</td><td><b>${g.pts}</b></td><td>${g.reb}</td><td>${g.ast}</td><td>${g.stl}</td><td>${g.blk}</td>
      <td>${g.fgm}-${g.fga}</td><td>${g.tpm}-${g.tpa}</td><td>${g.ftm}-${g.fta}</td><td>${g.tov}</td><td>${g.pf ?? ""}</td><td>${g.pm != null ? (g.pm > 0 ? "+" : "") + g.pm : ""}</td></tr>`;
  const logHead = `<tr><th class="l">#</th><th class="l">Adv.</th><th class="l">Res.</th><th title="Titular">T</th><th>MIN</th><th>PTS</th><th>REB</th><th>AST</th><th>STL</th><th>BLK</th><th>FG</th><th>3P</th><th>FT</th><th>TOV</th><th>PF</th><th>+/-</th></tr>`;

  const awardsBySeason = {};
  pl.awards.forEach((a) => (awardsBySeason[a.season] ||= []).push(a));
  pl.ranks.forEach((r) => (awardsBySeason[r.season] ||= []).push({ rank: r }));
  const honors = Object.keys(awardsBySeason).sort().reverse().map((season) => `<li><b>${season}</b>: ${awardsBySeason[season].map((a) => a.rank
      ? `${a.rank.rank}º em ${STAT_NAMES[a.rank.stat] || a.rank.stat} por jogo <span class="tag sim">SIM</span>`
      : `${esc(awardName(a.award))}${a.source === "sim" ? ' <span class="tag sim">SIM</span>' : ""}`).join(" · ")}</li>`).join("");

  let tab = VIEWS.player.tab || "pergame";
  let kind = VIEWS.player.kind || "regular";
  const section = (idName, title, body, extra = "") => `<div class="card section" id="${idName}"><div class="trade-bar"><h3>${title}</h3>${extra}</div>${body}</div>`;

  $("#view").innerHTML = `
    <div class="player-top"><button class="btn small ghost" id="back-btn">← Voltar</button>
      <nav class="jump">${[["s-stats", "Estatísticas"], ["s-highs", "Recordes"], ["s-series", "Playoffs"], ["s-similar", "Parecidos"], ["s-honors", "Prêmios"], ["s-tx", "Transações"], ["s-salary", "Salários"]].map(([i, l]) => `<a data-jump="${i}">${l}</a>`).join("")}</nav></div>
    <div class="card player-head">
      ${pl.bbref?.meta?.photo ? `<img class="headshot" src="${esc(pl.bbref.meta.photo)}" alt="" referrerpolicy="no-referrer">` : ""}
      <div class="avatar ${pl.bbref?.meta?.photo ? "hidden" : ""}">${b.jersey ? `<span class="jersey">#${esc(b.jersey)}</span>` : ""}<span>${esc(initials)}</span></div>
      <div class="bio">
        <h1>${esc(pl.name)}</h1>
        ${pl.bbref ? bbHeader(pl, pl.bbref.meta) : `<p><b>Posição:</b> ${POS_NAMES[pl.pos] || pl.pos} (${pl.pos})${b.jersey ? ` ▪ <b>Camisa:</b> ${esc(b.jersey)}` : ""}</p>
        ${b.height ? `<p>${esc(b.height)}, ${esc(b.weight || "")} <span class="muted">(${cm ? (cm / 100).toFixed(2).replace(".", ",") + " m" : ""}${kg ? `, ${kg} kg` : ""})</span></p>` : ""}
        <p><b>Time:</b> ${pl.team ? `<a class="team-link" data-team="${pl.team}">${esc(pl.team_name)}</a>` : esc(pl.team_name)}</p>
        ${bornTxt ? `<p><b>Nascimento:</b> ${bornTxt}</p>` : `<p><b>Idade:</b> ${pl.age} anos</p>`}
        ${"college" in b ? `<p><b>Universidade:</b> ${esc(b.college || "—")}</p>` : ""}
        ${draft ? `<p><b>Draft:</b> ${draft}</p>` : ""}
        ${debut ? `<p><b>Estreia na NBA:</b> ${debut}</p>` : ""}
        ${b.experience != null ? `<p><b>Experiência:</b> ${b.experience ? `${b.experience} temporada${b.experience > 1 ? "s" : ""}` : "calouro"}</p>` : ""}`}
        ${pl.retired ? "" : `<p><b>Contrato:</b> ${money(pl.salary)} por temporada · ${pl.years} ano${pl.years > 1 ? "s" : ""} restante${pl.years > 1 ? "s" : ""}</p>`}
        ${pl.injured ? `<p class="L">🚑 Lesionado: fora por ${pl.injured} jogo(s)</p>` : ""}
      </div>
      <div class="ovr-box"><div class="label">OVR</div><div class="big">${rcell(pl.ovr)}</div><div class="label">POT</div><div>${rcell(pl.pot)}</div></div>
    </div>
    ${pl.bbref ? `<div class="bling-row">${bbBling(pl.bbref.meta)}${bling(pl.awards.filter((a) => a.source === "sim"))}</div>`
      : pl.awards.length ? `<div class="bling-row">${bling(pl.awards)}</div>` : ""}

    ${(cur || career) ? `<div class="card summary">${sumCol(`${pl.season_label} (simulada)`, cur)}${sumCol(realRows.length ? "Carreira NBA" : "Carreira", career)}</div>` : ""}

    <div class="grid-2 player-grid">
      <div class="card"><h3>Atributos</h3>
        ${RATING_LABELS.map(([k, l]) => `<div class="rbar"><span>${l}</span><div class="bar"><div class="${ratingClass(pl.ratings[k])}" style="width:${pl.ratings[k]}%"></div></div><b>${pl.ratings[k]}</b></div>`).join("")}
      </div>
      <div class="card"><h3>Últimos 5 jogos</h3>
        ${last5.length ? `<div class="table-wrap"><table>${logHead}${last5.map((g, i) => logRow(g, pl.gamelog.length - i)).join("")}</table></div>
          ${pl.gamelog.length > 5 ? `<details class="fulllog"><summary>Ver log completo da temporada (${pl.gamelog.length} jogos)</summary>
            <div class="table-wrap gamelog"><table>${logHead}${pl.gamelog.map((g, i) => logRow(g, i + 1)).reverse().join("")}</table></div></details>` : ""}`
          : '<p class="muted">Ainda não entrou em quadra nesta temporada.</p>'}
      </div>
    </div>

    ${section("s-stats", "Estatísticas", `<div id="season-table">${statsBlock(pl, tab, kind)}</div>
      <p class="muted small-note">Temporadas reais: ${pl.bbref ? "Basketball-Reference (arquivo local, uso pessoal)" : "dados da ESPN"}. <span class="tag sim">SIM</span> = temporada simulada no jogo.
      "Por 100 posses" das temporadas reais é estimado (ritmo de ${PACE_EST} posses por jogo).</p>`,
      `<div class="tabs">
        <span class="seg">${["regular", "playoffs"].map((k) => `<button class="tab ${k === kind ? "active" : ""}" data-kind="${k}">${k === "regular" ? "Temporada regular" : "Playoffs"}</button>`).join("")}</span>
        ${Object.entries(pl.bbref ? { ...STAT_TABS, shooting: "Arremessos" } : STAT_TABS).map(([k, l]) => `<button class="tab ${k === tab ? "active" : ""}" data-tab="${k}">${l}</button>`).join("")}</div>`)}

    ${section("s-highs", "Recordes em jogos", `<div id="highs-table">${highsBlock(pl, kind)}</div>`)}

    ${section("s-series", "Séries de playoffs", (pl.bbref && bbTable(pl.bbref.tables["playoffs_series"]) ? bbTable(pl.bbref.tables["playoffs_series"]) + '<h4 class="sub">No simulador <span class="tag sim">SIM</span></h4>' : "") + (pl.series.length ? `<div class="table-wrap"><table>
        <tr><th class="l">Temp.</th><th class="l">Time</th><th class="l">Rodada</th><th class="l">Adversário</th><th class="l">Resultado</th></tr>
        ${pl.series.slice().reverse().flatMap((s) => s.series.map((x) => `<tr><td class="l">${s.season} <span class="tag sim">SIM</span></td><td class="l">${s.team}</td><td class="l">${x.round}</td><td class="l">${x.opp}</td>
          <td class="l">${x.won == null ? `em andamento (${x.w}-${x.l})` : `<span class="${x.won ? "W" : "L"}">${x.won ? "Venceu" : "Perdeu"}</span> ${x.w}-${x.l}`}${x.won && x.round === "Finais da NBA" ? " 🏆" : ""}</td></tr>`)).join("")}
      </table></div>` : '<p class="muted">Nenhuma série de playoff no simulador ainda.</p>'))}

    ${section("s-similar", "Jogadores parecidos", (pl.bbref && bbTable(pl.bbref.tables["sims-career"]) ? `<h4 class="sub">Carreiras parecidas (Basketball-Reference)</h4>${bbTable(pl.bbref.tables["sims-career"])}<h4 class="sub">Na liga do simulador</h4>` : "") + `<p class="muted small-note" style="margin-top:0">Perfil de atributos, idade e posição mais próximos na liga atual.</p>
      <div class="table-wrap"><table><tr><th class="l">Jogador</th><th class="l">Time</th><th>Pos</th><th>Idade</th><th>OVR</th><th>Semelhança</th></tr>
      ${pl.similar.map((q) => `<tr><td class="l name">${plink(q.id, q.name)}</td><td class="l">${q.team || "FA"}</td><td>${q.pos}</td><td>${q.age}</td><td>${rcell(q.ovr)}</td><td>${q.score}</td></tr>`).join("")}</table></div>`)}

    ${section("s-honors", "Prêmios, rankings e honrarias", honors ? `<ul class="honors">${honors}</ul>` : '<p class="muted">Nenhum prêmio ainda.</p>')}
    ${pl.bbref && pl.bbref.tables["all_star"] ? section("s-allstar", "All-Star Games", bbTable(pl.bbref.tables["all_star"])) : ""}

    ${section("s-tx", "Transações", pl.transactions.length ? `<ul class="honors">${pl.transactions.slice().reverse().map((t) => `<li><b>${t.season}</b>${t.phase === "offseason" ? " (offseason)" : t.day ? ` (dia ${t.day})` : ""}: ${esc(t.text)}</li>`).join("")}</ul>`
      : '<p class="muted">Nenhuma transação registrada no simulador.</p>')}

    ${section("s-salary", "Salários e contrato atual", pl.contract.length ? `<div class="table-wrap"><table>
        <tr><th class="l">Temporada</th><th class="l">Time</th><th>Salário</th></tr>
        ${pl.contract.map((c) => `<tr><td class="l">${c.season}</td><td class="l">${pl.team || "—"}</td><td>${money(c.salary)}</td></tr>`).join("")}
        <tr class="career"><td class="l">Total</td><td></td><td>${money(pl.contract.reduce((a, c) => a + c.salary, 0))}</td></tr></table></div>`
      : '<p class="muted">Sem contrato.</p>')
      + (pl.bbref?.contract ? `<h4 class="sub">Contrato real (Basketball-Reference)</h4><div class="table-wrap"><table>
          <tr>${pl.bbref.contract.head.map((h, i) => `<th class="${i ? "" : "l"}">${esc(h)}</th>`).join("")}</tr>
          ${pl.bbref.contract.rows.map((r) => `<tr>${r.map((c, i) => `<td class="${i ? "" : "l"}">${esc(c)}</td>`).join("")}</tr>`).join("")}</table></div>
          ${pl.bbref.contract.notes.length ? `<ul class="muted small-note">${pl.bbref.contract.notes.map((n) => `<li>${esc(n)}</li>`).join("")}</ul>` : ""}` : "")
      + (pl.bbref && bbTable(pl.bbref.tables["all_salaries"]) ? `<h4 class="sub">Salários na carreira</h4>${bbTable(pl.bbref.tables["all_salaries"])}` : "")}`;

  const redraw = () => {
    $("#season-table").innerHTML = statsBlock(pl, tab, kind);
    $("#highs-table").innerHTML = highsBlock(pl, kind);
    $$("[data-tab]").forEach((x) => x.classList.toggle("active", x.dataset.tab === tab));
    $$("[data-kind]").forEach((x) => x.classList.toggle("active", x.dataset.kind === kind));
  };
  $$("[data-tab]").forEach((btn) => (btn.onclick = () => { tab = VIEWS.player.tab = btn.dataset.tab; redraw(); }));
  $$("[data-kind]").forEach((btn) => (btn.onclick = () => { kind = VIEWS.player.kind = btn.dataset.kind; redraw(); }));
  $$("[data-jump]").forEach((a) => (a.onclick = () => $("#" + a.dataset.jump).scrollIntoView({ behavior: "smooth" })));
  $("#back-btn").onclick = () => (history.length > 1 ? history.back() : go("dashboard"));
  $$(".team-link").forEach((a) => (a.onclick = () => openTeam(a.dataset.team)));
  bindGameRows($("#view"));
};

function standingsTable(teams, full = false) {
  return `<div class="table-wrap"><table>
    <tr><th class="l">#</th><th class="l">Time</th><th>V</th><th>D</th><th>%</th><th>Força</th>${full ? "<th>Folha</th>" : ""}</tr>
    ${teams.map((t, i) => `<tr data-team="${t.id}" class="clickable ${t.id === STATE.user_team.id ? "me" : ""} ${i === 7 ? "cut" : ""}">
      <td class="l">${i + 1}</td><td class="l name">${esc(t.full_name)}</td><td>${t.wins}</td><td>${t.losses}</td><td>${pct(t.pct)}</td><td>${t.rating}</td>
      ${full ? `<td>${money(t.payroll)}</td>` : ""}</tr>`).join("")}
  </table></div>`;
}

async function openTeam(id) {
  const team = await api(`api/team/${id}`);
  $("#modal-body").innerHTML = `<h2>${esc(team.full_name)} <span class="muted">${team.wins}-${team.losses} · Força ${team.rating} · ${money(team.payroll)}</span></h2>${rosterTable(team)}`;
  $("#modal").classList.remove("hidden");
}

// ------------------------------------------------------------------ ações globais
$$("#nav a").forEach((a) => (a.onclick = () => go(a.dataset.view)));
$("#modal-close").onclick = () => $("#modal").classList.add("hidden");
$("#modal").onclick = (e) => { if (e.target.id === "modal") $("#modal").classList.add("hidden"); };
document.addEventListener("keydown", (e) => { if (e.key === "Escape") $("#modal").classList.add("hidden"); });

$$("[data-sim]").forEach((b) => (b.onclick = async () => {
  $$("[data-sim]").forEach((x) => (x.disabled = true));
  if (b.dataset.sim === "phase") {
    loading(STATE.phase === "playoffs" ? "Simulando os playoffs…" : "Simulando o resto da temporada… isso pode levar alguns segundos.");
  }
  try {
    const res = await api("api/sim", { mode: b.dataset.sim });
    STATE = { active: true, ...res.state };
    renderShell();
    const w = res.games.filter((g) => g.winner === STATE.user_team.id).length;
    if (res.games.length) toast(`${res.games.length} jogo(s): ${w}V ${res.games.length - w}D`);
    if (STATE.phase === "offseason" && STATE.champions[STATE.season]) {
      toast(`🏆 ${STATE.champions[STATE.season]} é o campeão de ${STATE.season}!`);
      go("playoffs");
    } else render(currentView, currentArg);
  } catch (e) { toast(e.message); }
  loading(false);
  $$("[data-sim]").forEach((x) => (x.disabled = false));
}));

$("#advance-btn").onclick = async () => {
  const res = await api("api/advance", {});
  STATE = { active: true, ...res.state };
  renderShell();
  go("dashboard");
  if (res.report.length) {
    $("#modal-body").innerHTML = `<h2>Offseason ${STATE.season - 1}</h2><ul class="news">${res.report.map((r) => `<li>${esc(r)}</li>`).join("")}</ul>`;
    $("#modal").classList.remove("hidden");
  }
};

$("#new-game-btn").onclick = () => { if (confirm("Começar um novo jogo? O atual será substituído.")) showSetup(); };

(async function init() {
  try {
    backend = await detectBackend();
    if (backend === "browser") await bootPython();
    STATE = await api("api/state");
    loading(false);
    if (STATE.active) startGame(); else showSetup();
  } catch (e) {
    loading("Erro ao iniciar: " + e.message);
  }
})();
