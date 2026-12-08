// NBA Manager — front-end
const $ = (sel, el = document) => el.querySelector(sel);
const $$ = (sel, el = document) => [...el.querySelectorAll(sel)];
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

let STATE = null;
let currentView = "dashboard";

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
  go("dashboard");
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

function go(view) {
  currentView = view;
  $$("#nav a").forEach((a) => a.classList.toggle("active", a.dataset.view === view));
  $("#view").innerHTML = `<div class="muted">Carregando…</div>`;
  VIEWS[view]().catch((e) => ($("#view").innerHTML = `<div class="card">${esc(e.message)}</div>`));
}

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
      ${g.box[team].map((p) => `<tr><td class="l name">${esc(p.name)}</td><td>${Math.round(p.min)}</td><td><b>${p.pts}</b></td>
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
        <td class="l name">${esc(p.name)}${p.starter ? '<span class="tag starter">TIT</span>' : ""}${p.injured ? `<span class="tag inj">🚑 ${p.injured}</span>` : ""}</td>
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
        ${ps.map((p, i) => `<tr class="${p.team === STATE.user_team.id ? "me" : ""}"><td class="l">${i + 1}. <span class="name">${esc(p.name)}</span> <span class="muted">${p.team}</span></td><td><b>${p.stats[k]}</b></td></tr>`).join("")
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
        ${fas.map((p) => `<tr><td class="l name">${esc(p.name)}</td><td>${p.pos}</td><td>${p.age}</td><td>${rcell(p.ovr)}</td><td>${rcell(p.pot)}</td>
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
        <td class="l name">${esc(p.name)}</td><td>${p.pos}</td><td>${p.age}</td><td>${rcell(p.ovr)}</td><td>${rcell(p.pot)}</td><td>${money(p.salary)}</td><td>${p.years}</td></tr>`).join("")}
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
    } else go(currentView);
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
