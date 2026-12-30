// Aggravation admin portal: list games and bug reports, watch a game live, or step through a
// report's game from the first deal. Both use the same viewer: the game's history (every hand
// dealt, every card played, every fold, with a snapshot of the pegs) is turned into "frames".

// The board, colours and drawing helpers (HEX, lighten, svg, drawBoardArt...) come from the game's own
// js/boardart.js, and the moving pegs (animateLegs) from js/peganim.js. admin.html loads both first.

// Every colour on either board, and the seats of the game being viewed (set by useBoard).
const ALL_COLORS = ["RED", "GREEN", "ORANGE", "BLUE", "YELLOW", "PURPLE"];
let COLORS = ["RED", "GREEN", "BLUE", "YELLOW"];
const SUIT = { S: "♠", H: "♥", D: "♦", C: "♣" };
const ZONE = { b: "base", t: "track", h: "home" };
const REFRESH_MS = 5000;
const VERSION_CHECK_MS = 30000;

const $ = (id) => document.getElementById(id);
const title = (s) => (s ? s.charAt(0) + s.slice(1).toLowerCase() : "");
const key = (color, num) => `${color}:${num}`;
const label = (card) => card.slice(0, -1) + (SUIT[card.slice(-1)] || "?");
const isRed = (card) => "HD".includes(card.slice(-1));

function el(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined) e.textContent = text;
  return e;
}

let adminKey = sessionStorage.aggAdminKey || "";
let layout = null;
const layouts = {}; // both boards, by number of players

// Show the 4- or 6-player board (the board is redrawn the next time it's needed).
function useBoard(seats) {
  const next = layouts[seats] || layouts[4];
  if (next === layout) return;
  layout = next;
  COLORS = layout.order;
  gPegs = null;
}
let refreshTimer = null;
let statuses = ["Reported", "Reviewed+Bug", "Reviewed-Closed"]; // replaced by the server's list
let closedStatuses = ["Reviewed-Closed"];
let reportRows = []; // the last list of bug reports, filtered on the page
let historyRows = []; // the last list of finished games, filtered on the page
let historyTotal = 0; // how many finished games there are (only the newest are listed)

// ---------- Staying on the current version ----------

// The server links this file as admin.js?v=<version> (freshness.py). When the server's version
// changes, reload to get the new page. Where you are (the #live/#report/#game address) and your
// key survive a reload; the list filters are kept for it here. An unsaved review comment would
// be lost, so the reload waits until it's saved or put back.
const pageVersion = new URL(import.meta.url).searchParams.get("v");
const FILTERS = ["status-filter", "hide-closed", "history-filter"];

async function checkVersion() {
  let version;
  try { ({ version } = await (await fetch("/api/version", { cache: "no-store" })).json()); }
  catch { return; } // the server may be restarting; try again next time
  if (!pageVersion || !version || version === pageVersion) return;
  if (reviewUnsaved()) {
    $("review-note").textContent = "The admin portal was updated: it will reload once this review is saved";
    return;
  }
  if ($("message-text").value.trim()) return; // half-written: reload once it's sent or cleared
  sessionStorage.aggAdminFilters = JSON.stringify(Object.fromEntries(
    FILTERS.map((id) => [id, $(id).type === "checkbox" ? $(id).checked : $(id).value])));
  location.reload();
}
setInterval(checkVersion, VERSION_CHECK_MS);
document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible") checkVersion(); });

function restoreFilters() {
  let saved;
  try { saved = JSON.parse(sessionStorage.aggAdminFilters || "null"); } catch { saved = null; }
  delete sessionStorage.aggAdminFilters;
  if (!saved) return;
  for (const id of FILTERS) {
    if (!(id in saved)) continue;
    if ($(id).type === "checkbox") $(id).checked = !!saved[id];
    else if ([...$(id).options].some((o) => o.value === saved[id])) $(id).value = saved[id];
  }
}

// ---------- Talking to the server ----------

async function api(path, method = "GET", body = undefined) {
  const headers = { "X-Admin-Key": adminKey };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const r = await fetch(path, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) });
  if (r.status === 401) { signOut("That admin key isn't right"); throw new Error("unauthorized"); }
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || `Error ${r.status}`);
  return r.json();
}

function showScreen(name) {
  for (const id of ["login", "lists", "viewer"]) $(id).classList.toggle("hidden", id !== name);
}

// ---------- Signing in ----------

async function signIn() {
  adminKey = $("key").value.trim();
  if (!adminKey) return;
  try {
    await api("/api/check");
  } catch { return; }
  sessionStorage.aggAdminKey = adminKey;
  $("login-error").textContent = "";
  await loadStatuses();
  openLists();
}

function signOut(message = "") {
  adminKey = "";
  delete sessionStorage.aggAdminKey;
  closeViewer();
  clearInterval(refreshTimer);
  showScreen("login");
  $("login-error").textContent = message;
  $("key").focus();
}

$("sign-in").onclick = signIn;
$("key").addEventListener("keydown", (e) => { if (e.key === "Enter") signIn(); });
$("sign-out").onclick = () => signOut();

// A message from "Admin" in every game's chat.
$("message-form").onsubmit = async (e) => {
  e.preventDefault();
  const button = $("message-form").querySelector("button");
  button.disabled = true; // no sending it twice
  try {
    const { games } = await api("/api/message", "POST", { text: $("message-text").value });
    $("message-text").value = "";
    $("message-note").textContent = games ? `Sent to ${games} room${games === 1 ? "" : "s"}` : "No rooms to send it to right now";
  } catch (err) {
    if (err.message !== "unauthorized") $("message-note").textContent = `Not sent: ${err.message}`;
  }
  button.disabled = false;
};

// ---------- Lists: games in progress, bug reports ----------

function openLists() {
  closeViewer();
  showScreen("lists");
  history.replaceState(null, "", "/");
  refreshLists();
  clearInterval(refreshTimer);
  refreshTimer = setInterval(refreshLists, REFRESH_MS);
}

function ago(seconds) {
  if (seconds < 60) return `${seconds}s ago`;
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m ago`;
  return `${Math.floor(seconds / 3600)}h ${Math.floor((seconds % 3600) / 60)}m ago`;
}

function playersCell(seats) {
  const td = el("td");
  for (const c of Object.keys(seats)) {
    const s = seats[c];
    const who = el("div", "who" + (s.kind === "human" && !s.connected ? " away" : ""));
    const dot = el("span", "dot");
    dot.style.background = HEX[c];
    who.appendChild(dot);
    who.appendChild(document.createTextNode(
      s.kind === "empty" ? "(empty)" : s.kind === "computer" ? "Computer" : s.name + (s.connected ? "" : " (away)")));
    td.appendChild(who);
  }
  return td;
}

async function refreshLists() {
  try {
    const [{ rooms }, { reports }, finished, stats] = await Promise.all(
      [api("/api/rooms"), api("/api/reports"), api("/api/history"), api("/api/stats")]);
    $("lists-error").textContent = "";
    const tbody = $("rooms");
    tbody.innerHTML = "";
    for (const r of rooms) {
      const tr = el("tr");
      tr.appendChild(el("td", "mono", r.code));
      tr.appendChild(playersCell(r.seats));
      const status = r.phase === "lobby" ? "Waiting room"
        : r.phase === "over" ? `Over - ${r.winners.map(title).join(" & ")} won`
        : `Deal ${r.deal}, hand ${r.hand}`;
      tr.appendChild(el("td", "", `${status}\n${r.people} connected`)).style.whiteSpace = "pre-line";
      tr.appendChild(el("td", "", String(r.plays)));
      tr.appendChild(el("td", "", ago(r.idle_seconds)));
      tr.onclick = () => openLive(r.code);
      tbody.appendChild(tr);
    }
    $("room-count").textContent = rooms.length ? `(${rooms.length})` : "";
    $("no-rooms").classList.toggle("hidden", rooms.length > 0);

    reportRows = reports;
    renderReports();
    historyRows = finished.games;
    historyTotal = finished.total;
    renderHistory();
    renderStats(stats);
  } catch (e) {
    if (e.message !== "unauthorized") $("lists-error").textContent = `Couldn't load: ${e.message}`;
  }
}

function statusChip(status) {
  const cls = status === "Reported" ? "s-reported" : closedStatuses.includes(status) ? "s-closed" : "s-bug";
  return el("span", `status ${cls}`, status);
}

// The bug report list, filtered by status and (optionally) without the closed ones.
function renderReports() {
  const want = $("status-filter").value, hideClosed = $("hide-closed").checked;
  const shown = reportRows.filter((r) => (!want || r.status === want) && !(hideClosed && r.closed));
  const rbody = $("reports");
  rbody.innerHTML = "";
  for (const r of shown) {
    const tr = el("tr");
    tr.appendChild(el("td", "", (r.time || "").replace("T", " ").replace("Z", " UTC")));
    tr.appendChild(el("td", "mono", r.code || ""));
    const from = r.reporter ? `${r.reporter.name}${r.reporter.seat ? ` (${title(r.reporter.seat)})` : ""}` : "";
    tr.appendChild(el("td", "", from));
    const desc = el("td", "desc", r.description);
    if (r.comment) desc.appendChild(el("div", "comment", `Comment: ${r.comment}`));
    tr.appendChild(desc);
    const st = el("td");
    st.appendChild(statusChip(r.status));
    tr.appendChild(st);
    tr.appendChild(el("td", "", String(r.plays)));
    tr.onclick = () => openReport(r.id);
    rbody.appendChild(tr);
  }
  const hidden = reportRows.length - shown.length;
  $("report-count").textContent = reportRows.length
    ? `(${shown.length}${hidden ? ` shown, ${hidden} filtered out` : ""})` : "";
  const none = $("no-reports");
  none.textContent = reportRows.length ? "No reports match the filter." : "No bug reports yet.";
  none.classList.toggle("hidden", shown.length > 0);
}

// ---------- Finished games and stats ----------

const OUTCOME = { won: "Played to the end", abandoned: "Abandoned", replaced: "Replaced (restore)" };
const MODE = { single: "Single player", multi: "Multiplayer", computers: "Computers only" };
const when = (iso) => (iso || "").replace("T", " ").replace("Z", " UTC");

function duration(seconds) {
  if (seconds < 60) return `${seconds}s`;
  const m = Math.round(seconds / 60);
  return m < 60 ? `${m} min` : `${Math.floor(m / 60)}h ${m % 60}m`;
}

// "6 players, 2 teams of 3". Games from before six players don't say: they were 4 players, in pairs or not.
function teamsText(g) {
  const players = g.players || 4;
  const size = g.team_size || (g.partners ? 2 : 1);
  return `${players} players, ${size > 1 ? `${players / size} teams of ${size}` : "no teams"}`;
}

function outcomeText(g) {
  const won = g.winners.length ? ` - ${g.winners.map(title).join(" & ")} won` : "";
  return `${OUTCOME[g.outcome] || g.outcome}${won}\n${MODE[g.mode] || ""}, ${teamsText(g)}${g.hard ? ", Hard Mode" : ""}` +
    `${g.restored ? ", restored" : ""}`;
}

function renderHistory() {
  const total = historyTotal;
  const want = $("history-filter").value;
  const shown = historyRows.filter((g) => !want || g.outcome === want || g.mode === want);
  const tbody = $("history");
  tbody.innerHTML = "";
  for (const g of shown) {
    const tr = el("tr");
    tr.appendChild(el("td", "", when(g.ended)));
    tr.appendChild(playersCell(Object.fromEntries(Object.keys(g.seats).map((c) => [c, { ...g.seats[c], connected: true }]))));
    tr.appendChild(el("td", "", outcomeText(g))).style.whiteSpace = "pre-line";
    tr.appendChild(el("td", "", String(g.plays)));
    tr.appendChild(el("td", "", duration(g.seconds)));
    tr.onclick = () => openFinished(g.id);
    tbody.appendChild(tr);
  }
  const older = total - historyRows.length;
  $("history-count").textContent = total
    ? `(${shown.length}${shown.length !== historyRows.length ? " shown" : ""}${older > 0 ? `, ${older} older not listed` : ""})` : "";
  const none = $("no-history");
  none.textContent = historyRows.length ? "No games match." : "No finished games yet.";
  none.classList.toggle("hidden", shown.length > 0);
}

$("history-filter").onchange = renderHistory;

function statsTable(head, rows) {
  const table = el("table", "list stats-table");
  const thead = el("thead"), htr = el("tr");
  head.forEach((h, i) => htr.appendChild(el("th", i ? "num" : "", h)));
  thead.appendChild(htr);
  table.appendChild(thead);
  const tbody = el("tbody");
  for (const r of rows) {
    const tr = el("tr");
    r.forEach((v, i) => tr.appendChild(el("td", i ? "num" : "", v === null || v === undefined ? "-" : String(v))));
    tbody.appendChild(tr);
  }
  table.appendChild(tbody);
  return table;
}

function renderStats(st) {
  const box = $("stats");
  box.innerHTML = "";
  const tiles = el("div", "stat-tiles");
  const tile = (n, l) => { const t = el("div", "stat-tile"); t.appendChild(el("div", "n", String(n))); t.appendChild(el("div", "l", l)); tiles.appendChild(t); };
  tile(st.games, "games finished or abandoned");
  tile(st.outcomes.won, "played to the end");
  tile(st.outcomes.abandoned, "abandoned");
  tile(st.in_progress, "being played now");
  box.appendChild(tiles);
  if (!st.games) { box.appendChild(el("p", "hint", "Stats appear once a game has finished.")); return; }

  box.appendChild(statsTable(["Kind of game", "Games", "To the end", "Abandoned", "People won", "Avg plays", "Avg length"],
    Object.entries(MODE).map(([k, name]) => {
      const m = st.by_mode[k];
      return [name, m.games, m.finished, m.abandoned, m.finished ? `${m.humans_won} of ${m.finished}` : null,
        m.avg_plays, m.avg_minutes === null ? null : `${m.avg_minutes} min`];
    })));
  box.appendChild(statsTable(["Partners", "Games"], [["On", st.partners.on], ["Off", st.partners.off]]));
  if (st.levels) {
    box.appendChild(statsTable(["Computer level (games with people)", "Played to the end", "People won"],
      [["Default", "easy"], ["Hard Mode", "hard"]].map(([name, k]) =>
        [name, st.levels[k].finished, st.levels[k].finished ? `${st.levels[k].humans_won} of ${st.levels[k].finished}` : null])));
  }
  box.appendChild(statsTable(["Colour", "Wins"], ALL_COLORS.map((c) => [title(c), st.wins_by_color[c] || 0])));
  if (st.players.length) {
    box.appendChild(statsTable(["Player (by name)", "Games", "To the end", "Wins"],
      st.players.map((p) => [p.name, p.games, p.finished, p.wins])));
  }
  if (st.first) box.appendChild(el("p", "hint", `Since ${when(st.first)}. "People won" counts a win by a person, or a team with a person on it.`));
}

function fillStatusOptions() {
  const filter = $("status-filter"), pick = $("review-status");
  filter.innerHTML = '<option value="">All</option>';
  pick.innerHTML = "";
  for (const s of statuses) {
    filter.appendChild(Object.assign(el("option", "", s), { value: s }));
    pick.appendChild(Object.assign(el("option", "", s), { value: s }));
  }
  // The filter is remembered between visits.
  filter.value = statuses.includes(localStorage.aggReportStatus) ? localStorage.aggReportStatus : "";
  $("hide-closed").checked = localStorage.aggHideClosed !== "0";
}

$("status-filter").onchange = (e) => { localStorage.aggReportStatus = e.target.value; renderReports(); };
$("hide-closed").onchange = (e) => { localStorage.aggHideClosed = e.target.checked ? "1" : "0"; renderReports(); };

async function loadStatuses() {
  try {
    const r = await api("/api/statuses");
    statuses = r.statuses;
    closedStatuses = r.closed;
  } catch { /* keep the built-in list */ }
  fillStatusOptions();
}

// ---------- Turning a game's history into frames ----------

function parsePegs(snapshot, order) {
  // 'b0' / 't37' / 'h2', '*' = blocking; players in order, pegs 1-4.
  return snapshot.map((s, i) => {
    const m = /^([bth])(\d+)(\*?)$/.exec(s) || ["", "b", "0", ""];
    return { color: order[Math.floor(i / 4)], num: i % 4, zone: ZONE[m[1]], index: +m[2], blocking: !!m[3] };
  });
}

function finalPegs(game) {
  return game.players.flatMap((p) => p.pegs.map((g, num) => ({
    color: p.color, num, zone: g.zone, index: g.index, blocking: g.blocking })));
}

function describe(e) {
  switch (e.event) {
    case "deal": return `Deal ${e.deal}, hand ${e.hand}: ${title(e.dealer)} deals`;
    case "play": return e.text;
    case "skipped": return `${e.color} was jacked${e.by ? ` by ${e.by} (${label(e.jack)})` : ""} and laid ${label(e.card)}`;
    case "fold": return `${e.color} can't play and folds (${e.cards.map(label).join(" ") || "no cards"})`;
    case "win": return `${e.winners.join(" & ")} WIN!`;
    default: return e.event;
  }
}

function buildFrames(game) {
  const order = game.players.map((p) => p.color);
  const events = game.history || [];
  const anySnapshot = events.some((e) => e.pegs);
  const fallback = finalPegs(game);
  const frames = [];
  let hands = {}, played = {}, folded = [], pegs = null, dealer = null, deal = 0, hand = 0;
  const copy = (o) => Object.fromEntries(Object.entries(o).map(([k, v]) => [k, [...v]]));
  events.forEach((e, i) => {
    let moved = [];
    if (e.event === "deal") {
      hands = copy(e.hands);
      played = Object.fromEntries(order.map((c) => [c, []]));
      folded = [];
      ({ dealer, deal, hand } = e);
    } else if (e.event === "play" || e.event === "skipped") {
      const h = hands[e.color] || [];
      const at = h.indexOf(e.card);
      if (at >= 0) h.splice(at, 1);
      (played[e.color] ||= []).push(e.card);
      moved = (e.moved || []).map(([c, n]) => key(c, n));
    } else if (e.event === "fold") {
      hands[e.color] = [];
      folded = [...folded, e.color];
    }
    if (e.pegs) pegs = parsePegs(e.pegs, order);
    frames.push({
      i, event: e, text: describe(e), hands: copy(hands), played: copy(played), folded,
      pegs: pegs || fallback, dealer, deal, hand, moved,
      justPlayed: e.event === "play" || e.event === "skipped" ? e.color : null,
    });
  });
  // Whose turn comes next: the player in the next play / fold, or (at the end) the game's current player.
  frames.forEach((f, i) => {
    const n = events[i + 1];
    f.next = n ? (n.color || null) : (game.players[game.current_idx] || {}).color;
  });
  return { frames, anySnapshot };
}

// ---------- The viewer ----------

const view = {
  mode: null,       // "live" or "report"
  code: null,
  frames: [],
  paths: [],        // for each frame, the way its pegs went
  idx: 0,
  seats: null,      // {color: {kind, name, connected}}
  laid: null,       // live: card the current player has laid but not yet played
  ws: null,
  game: null,
  over: false,
};

function closeViewer() {
  stopMove();
  if (view.ws) { const ws = view.ws; view.ws = null; ws.close(); }
  view.mode = null;
}

$("back").onclick = openLists;

function startViewer(mode) {
  closeViewer();
  clearInterval(refreshTimer);
  view.mode = mode;
  view.frames = [];
  view.idx = 0;
  view.laid = null;
  $("events").innerHTML = "";
  $("find-player").value = $("find-card").value = ""; // a new game starts with nothing picked
  $("view-note").classList.add("hidden");
  $("follow-row").classList.toggle("hidden", mode !== "live");
  $("review").classList.add("hidden");
  view.reportId = null;
  $("follow").checked = true;
  showScreen("viewer");
  buildBoard();
}

// ``paths``: for each step of the history, the way its pegs went (replay.py on the server).
function setGame(game, keepPlace, paths = []) {
  view.game = game;
  if (game) {
    useBoard(game.seats || 4); // saved before 6 players: always 4
    buildBoard();
    fillFindPlayers();
  }
  const atEnd = view.idx >= view.frames.length - 1;
  const { frames, anySnapshot } = game ? buildFrames(game) : { frames: [], anySnapshot: true };
  const grew = frames.length !== view.frames.length;
  const had = view.frames.length, was = view.idx;
  view.frames = frames;
  view.paths = paths;
  if (!keepPlace) view.idx = frames.length - 1;
  else if (view.mode === "live" && $("follow").checked && (atEnd || grew)) view.idx = frames.length - 1;
  view.idx = Math.max(0, Math.min(view.idx, frames.length - 1));
  const note = $("view-note");
  if (!game) { note.textContent = "No game had started yet."; note.classList.remove("hidden"); }
  else if (!anySnapshot && frames.length) {
    note.textContent = "This game was saved before board snapshots were kept: the board shows where the pegs ended up.";
    note.classList.remove("hidden");
  }
  if (grew || !keepPlace) buildEventList();
  // Watching live: show the play that just came in moving (a fold or new hand may follow it).
  const fresh = frames.map((f, i) => i).slice(had).filter((i) => paths[i] && paths[i].length);
  if (view.idx !== was) stopMove();
  if (keepPlace && had && view.idx !== was && fresh.length === 1) playMove(fresh[0]);
  renderFrame();
}

// Live: watch a game as it's played (every hand face up), with its history to step back through.
function openLive(code) {
  startViewer("live");
  view.code = code;
  history.replaceState(null, "", `/#live/${code}`);
  $("view-title").textContent = `Game ${code}`;
  $("view-sub").textContent = "Connecting...";
  const proto = location.protocol === "https:" ? "wss" : "ws";
  const ws = new WebSocket(`${proto}://${location.host}/ws/${code}`);
  view.ws = ws;
  let first = true;
  ws.onopen = () => ws.send(JSON.stringify({ type: "auth", key: adminKey }));
  ws.onmessage = (ev) => {
    const msg = JSON.parse(ev.data);
    if (msg.type === "error") { $("view-sub").textContent = msg.message; return; }
    if (msg.type !== "admin_state") return;
    const s = msg.summary;
    view.seats = s.seats;
    view.laid = msg.laid;
    const status = s.phase === "lobby" ? "In the waiting room"
      : s.phase === "over" ? `Game over - ${s.winners.map(title).join(" & ")} won`
      : `Live - deal ${s.deal}, hand ${s.hand}${msg.reviewing ? " (looking over the last hand)" : ""}`;
    $("view-sub").textContent = `${status} · ${s.people} connected · ${teamsText(s)}`;
    setGame(msg.game, !first, msg.paths);
    first = false;
  };
  ws.onclose = () => {
    if (view.ws === ws) { view.ws = null; $("view-sub").textContent += " · disconnected (the game may have ended)"; }
  };
}

// A bug report: what they said, and their game from the first deal to the moment they reported it.
async function openReport(id) {
  startViewer("report");
  history.replaceState(null, "", `/#report/${id}`);
  $("view-title").textContent = "Bug report";
  $("view-sub").textContent = "Loading...";
  let r;
  try { r = await api(`/api/reports/${encodeURIComponent(id)}`); }
  catch (e) { $("view-sub").textContent = `Couldn't load the report: ${e.message}`; return; }
  if (view.mode !== "report") return;
  view.seats = r.room && r.room.seats;
  view.reportId = r.id;
  showReview(r.review);
  const who = r.reporter ? `${r.reporter.name}${r.reporter.seat ? ` (${title(r.reporter.seat)})` : ""}` : "someone";
  $("view-title").textContent = `Bug report - game ${r.code}`;
  const lines = [
    `"${r.description}"`,
    `From ${who} at ${(r.time || "").replace("T", " ").replace("Z", " UTC")} · ${r.id}`,
  ];
  if (r.client && r.client.error) lines.push(`Error on their screen: ${r.client.error}`);
  if (r.client && r.client.selection && r.client.selection.msg) lines.push(`Their prompt: ${r.client.selection.msg}`);
  $("view-sub").textContent = lines.join("\n");
  view.laid = r.room && r.room.laid !== null && r.room.laid !== undefined && r.game
    ? { color: r.game.players[r.game.current_idx].color, card: r.game.players[r.game.current_idx].hand[r.room.laid] }
    : null;
  setGame(r.game, false, r.paths); // starts at the moment they reported it
}

// A finished game, from the first deal to the end.
async function openFinished(id) {
  startViewer("finished");
  history.replaceState(null, "", `/#game/${id}`);
  $("view-title").textContent = "Finished game";
  $("view-sub").textContent = "Loading...";
  let g;
  try { g = await api(`/api/history/${encodeURIComponent(id)}`); }
  catch (e) { $("view-sub").textContent = `Couldn't load the game: ${e.message}`; return; }
  if (view.mode !== "finished") return;
  view.seats = g.seats;
  $("view-title").textContent = `Finished game ${g.code}`;
  $("view-sub").textContent = [
    outcomeText(g).replace("\n", " · "),
    `${when(g.started)} to ${when(g.ended)} (${duration(g.seconds)}) · ${g.plays} plays · ${g.id}`,
  ].join("\n");
  view.laid = null;
  setGame(g.game, false, g.paths);
}

// ---------- Reviewing a report: status and comment ----------

let savedReview = null; // the review as last loaded or saved, to tell if there are unsaved edits

function reviewUnsaved() {
  return view.mode === "report" && savedReview !== null && !$("review").classList.contains("hidden")
    && ($("review-status").value !== savedReview.status || $("review-comment").value !== savedReview.comment);
}

function showReview(review) {
  savedReview = { status: review.status, comment: review.comment || "" };
  $("review").classList.remove("hidden");
  $("review-status").value = review.status;
  $("review-comment").value = review.comment || "";
  $("review-note").textContent = review.time ? `Last saved ${review.time.replace("T", " ").replace("Z", " UTC")}` : "Not reviewed yet";
  const earlier = review.history.slice(0, -1).reverse();
  const list = $("review-history");
  list.innerHTML = "";
  for (const h of earlier) {
    list.appendChild(el("li", "", `${h.time.replace("T", " ").replace("Z", " UTC")}: ${h.status}${h.comment ? ` - ${h.comment}` : ""}`));
  }
  $("review-history-box").classList.toggle("hidden", earlier.length === 0);
}

async function saveReview() {
  if (view.mode !== "report" || !view.reportId) return;
  const id = view.reportId;
  $("review-save").disabled = true;
  $("review-note").textContent = "Saving...";
  try {
    const review = await api(`/api/reports/${encodeURIComponent(id)}/review`, "PUT", {
      status: $("review-status").value,
      comment: $("review-comment").value,
    });
    if (view.reportId === id) { showReview(review); $("review-note").textContent = "Saved"; }
  } catch (e) {
    $("review-note").textContent = `Couldn't save: ${e.message}`;
  } finally {
    $("review-save").disabled = false;
  }
}
$("review-save").onclick = saveReview;
$("review-comment").addEventListener("keydown", (e) => {
  if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) saveReview(); // Ctrl+Enter saves
});

// A line of the list, with each player's colour name in that colour ("RED K♠: ... sent GREEN back").
const COLOR_WORDS = new RegExp(`\\b(${ALL_COLORS.flatMap((c) => [c, title(c)]).join("|")})\\b`);

function coloredText(text) {
  const span = el("span");
  // Splitting on a captured word keeps the words, at the odd places.
  text.split(COLOR_WORDS).forEach((part, i) => {
    if (i % 2) span.appendChild(el("b", "", part)).style.color = lighten(HEX[part.toUpperCase()], 0.5);
    else span.append(part);
  });
  return span;
}

function buildEventList() {
  const list = $("events");
  list.innerHTML = "";
  view.frames.forEach((f, i) => {
    const li = el("li", f.event.event === "deal" ? "deal" : "");
    li.appendChild(el("span", "n", String(i + 1)));
    li.appendChild(coloredText(f.text));
    li.onclick = () => go(i);
    list.appendChild(li);
  });
  showMatches();
}

// ---------- Finding a play: pick a player and a card, and the matching turns light up ----------

const CARD_RANKS = ["A", "2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K", "JOKER"];

function fillFindPlayers() {
  const pick = $("find-player"), was = pick.value;
  const options = [new Option("anyone", ""), ...COLORS.map((c) => {
    const s = view.seats && view.seats[c];
    const name = s ? (s.kind === "computer" ? "Computer" : s.name) : "";
    return new Option(name ? `${title(c)} (${name})` : title(c), c);
  })];
  // A live game calls this on every play: leave an unchanged list alone, as it may be open.
  if (options.map((o) => o.text).join() === [...pick.options].map((o) => o.text).join()) return;
  pick.replaceChildren(...options);
  pick.value = COLORS.includes(was) ? was : "";
}
$("find-card").append(new Option("any card", ""), ...CARD_RANKS.map((r) => new Option(r === "JOKER" ? "Joker" : r, r)));

// Steps where the picked player played (or laid, when jacked) the picked card. A joker counts as
// itself and as the card it was played as.
function matchIndexes() {
  const who = $("find-player").value, rank = $("find-card").value;
  if (!who && !rank) return [];
  return view.frames.flatMap(({ event: e }, i) => {
    if (e.event !== "play" && e.event !== "skipped") return [];
    if (who && e.color !== who) return [];
    return !rank || e.card.slice(0, -1) === rank || e.as === rank ? [i] : [];
  });
}

function showMatches() {
  const found = matchIndexes(), items = $("events").children;
  for (const li of items) li.classList.remove("match");
  for (const i of found) items[i].classList.add("match");
  const at = found.indexOf(view.idx);
  $("find-count").textContent = !$("find-player").value && !$("find-card").value ? ""
    : !found.length ? "No matching turns"
    : at >= 0 ? `${at + 1} of ${found.length}` : `${found.length} found`;
  $("find-prev").disabled = !found.some((i) => i < view.idx);
  $("find-next").disabled = !found.some((i) => i > view.idx);
}

// Picking jumps to the first match, unless a match is already showing.
function pickChanged() {
  const found = matchIndexes();
  if (found.length && !found.includes(view.idx)) go(found[0]);
  else showMatches();
}
$("find-player").onchange = $("find-card").onchange = pickChanged;
$("find-prev").onclick = () => go(matchIndexes().findLast((i) => i < view.idx) ?? view.idx);
$("find-next").onclick = () => go(matchIndexes().find((i) => i > view.idx) ?? view.idx);

// ---------- Showing a turn's move: the board as it was before, then the pegs travel ----------

const MOVE_PAUSE_MS = 350; // how long the board before the move shows, before the pegs set off
let move = null; // {timer, anim}: the move being shown

function stopMove() {
  if (!move) return;
  clearTimeout(move.timer);
  if (move.anim) move.anim.stop();
  move = null;
}

function playMove(i) {
  stopMove();
  const legs = view.paths[i], before = view.frames[i - 1];
  if (!$("animate").checked || !legs || !legs.length || !before) return;
  drawPegs(before.pegs, new Set());
  move = { anim: null, timer: setTimeout(() => {
    move.anim = animateLegs(legs, gAnim, holeXY, () => { move = null; renderFrame(); });
    drawPegs(before.pegs.filter((p) => !move.anim.keys.has(key(p.color, p.num))), new Set());
  }, MOVE_PAUSE_MS) };
}

// On unless this browser asks for less motion; the choice is remembered.
$("animate").checked = localStorage.aggAdminAnimate !== undefined ? localStorage.aggAdminAnimate === "1"
  : !window.matchMedia("(prefers-reduced-motion: reduce)").matches;
$("animate").onchange = (e) => {
  localStorage.aggAdminAnimate = e.target.checked ? "1" : "0";
  if (!e.target.checked && move) { stopMove(); renderFrame(); }
};

// Go to a step and show its move (``animate`` false: just the board after it).
function go(i, animate = true) {
  if (!view.frames.length) return;
  stopMove();
  view.idx = Math.max(0, Math.min(i, view.frames.length - 1));
  if (view.mode === "live") $("follow").checked = view.idx === view.frames.length - 1;
  if (animate) playMove(view.idx);
  renderFrame();
}

function dealIndexes() {
  return view.frames.map((f, i) => (f.event.event === "deal" ? i : -1)).filter((i) => i >= 0);
}

$("first").onclick = () => go(0);
$("last").onclick = () => go(view.frames.length - 1);
$("prev").onclick = () => go(view.idx - 1);
$("next").onclick = () => go(view.idx + 1);
$("prev-deal").onclick = () => go([...dealIndexes()].reverse().find((i) => i < view.idx) ?? 0);
$("next-deal").onclick = () => go(dealIndexes().find((i) => i > view.idx) ?? view.frames.length - 1);
$("scrub").oninput = (e) => go(+e.target.value, false); // sliding past turns: too quick to animate
$("follow").onchange = (e) => { if (e.target.checked) go(view.frames.length - 1); };

document.addEventListener("keydown", (e) => {
  // Typing a comment or picking a status shouldn't step through the game.
  if (!view.mode || ["TEXTAREA", "SELECT"].includes(e.target.tagName)
      || (e.target.tagName === "INPUT" && !["range", "checkbox"].includes(e.target.type))) return;
  const moves = { ArrowLeft: -1, ArrowRight: 1 };
  if (e.key in moves) { go(view.idx + moves[e.key]); e.preventDefault(); }
  else if (e.key === "Home") { go(0); e.preventDefault(); }
  else if (e.key === "End") { go(view.frames.length - 1); e.preventDefault(); }
  else if (e.key === "PageUp") { $("prev-deal").click(); e.preventDefault(); }
  else if (e.key === "PageDown") { $("next-deal").click(); e.preventDefault(); }
  else if (e.key === "Escape") openLists();
});

function cardEl(card, extra = "") {
  return el("span", `card ${isRed(card) ? "red" : ""} ${extra}`, label(card));
}

function renderFrame() {
  const frames = view.frames, f = frames[view.idx];
  const n = frames.length;
  $("scrub").max = Math.max(0, n - 1);
  $("scrub").value = view.idx;
  for (const id of ["first", "prev", "prev-deal"]) $(id).disabled = view.idx <= 0;
  for (const id of ["last", "next", "next-deal"]) $(id).disabled = view.idx >= n - 1;
  const atEnd = view.idx === n - 1;

  if (!f) {
    $("step-info").textContent = "";
    $("step-text").textContent = "";
    $("seats").innerHTML = "";
    drawPegs(view.game ? finalPegs(view.game) : [], new Set());
    return;
  }
  const plays = frames.slice(0, view.idx + 1).filter((x) => x.event.event === "play" || x.event.event === "skipped").length;
  const totalPlays = frames.filter((x) => x.event.event === "play" || x.event.event === "skipped").length;
  $("step-info").textContent =
    `Step ${view.idx + 1} of ${n} · play ${plays} of ${totalPlays} · deal ${f.deal}, hand ${f.hand} · dealer ${title(f.dealer)}` +
    (atEnd ? (view.mode === "live" ? " · latest" : " · when reported") : "");
  $("step-text").textContent = f.text;
  $("step-text").style.color = f.justPlayed ? lighten(HEX[f.justPlayed], 0.35) : "";

  // Seats: every hand face up, what's been played this hand, who's next.
  const seats = $("seats");
  seats.innerHTML = "";
  for (const c of COLORS) {
    const div = el("div", "seat" + (f.next === c ? " next" : ""));
    div.style.setProperty("--seat", HEX[c]);
    div.style.setProperty("--seat-text", lighten(HEX[c]));
    const s = view.seats && view.seats[c];
    const name = s ? (s.kind === "computer" ? "Computer" : s.name || "(empty)") : "";
    div.appendChild(el("div", "name", `${title(c)}${name ? `: ${name}` : ""}`));
    const tags = [];
    if (f.dealer === c) tags.push("dealer");
    if (f.folded.includes(c)) tags.push("folded");
    if (f.next === c) tags.push("plays next");
    if (s && s.kind === "human" && s.connected === false) tags.push("away");
    if (tags.length) div.appendChild(el("div", "tags", tags.join(" · ")));

    const laidHere = atEnd && view.laid && view.laid.color === c ? view.laid.card : null;
    const hand = el("div", "row");
    hand.appendChild(el("span", "lbl", "Hand"));
    const held = [...(f.hands[c] || [])];
    for (const card of held) hand.appendChild(cardEl(card, card === laidHere ? "laid" : ""));
    if (!held.length) hand.appendChild(el("span", "hint", "-"));
    div.appendChild(hand);

    const played = el("div", "row");
    played.appendChild(el("span", "lbl", "Played"));
    const laid = f.played[c] || [];
    laid.forEach((card, k) => played.appendChild(cardEl(card, f.justPlayed === c && k === laid.length - 1 ? "just" : "")));
    if (!laid.length) played.appendChild(el("span", "hint", "-"));
    div.appendChild(played);
    if (laidHere) div.appendChild(el("div", "tags", `Laid ${label(laidHere)} - choosing a move`));
    seats.appendChild(div);
  }

  // Event list: highlight this step, dim what's still to come.
  const items = $("events").children;
  for (let i = 0; i < items.length; i++) {
    items[i].classList.toggle("now", i === view.idx);
    items[i].classList.toggle("after", i > view.idx);
  }
  const cur = items[view.idx];
  if (cur) cur.scrollIntoView({ block: "nearest" });
  showMatches();

  if (!move) drawPegs(f.pegs, new Set(f.moved)); // otherwise the pegs are on their way there
}

// ---------- Board ----------

const board = $("board");
let gPegs = null, gAnim = null;

function buildBoard() {
  if (gPegs) return;
  const [w, h] = layout.viewbox;
  board.setAttribute("viewBox", `0 0 ${w} ${h}`);
  board.innerHTML = "";
  drawBoardArt(board, layout, true); // the Up North look, the game's default
  gPegs = svg("g", {}, board);
  gAnim = svg("g", { "pointer-events": "none" }, board);
}

function holeXY(color, zone, index) {
  if (zone === "track") return layout.track[index];
  return layout.players[color][zone][index];
}

function drawPegs(pegs, moved) {
  gPegs.innerHTML = "";
  // A blocking peg gets a gate across the track on each side: nothing can pass it.
  for (const p of pegs) {
    if (!p.blocking || p.zone !== "track") continue;
    const n = layout.track.length, [cx, cy] = layout.track[p.index];
    for (const side of [-1, 1]) {
      const [nx, ny] = layout.track[(p.index + side + n) % n];
      const mx = (cx + nx) / 2, my = (cy + ny) / 2, len = Math.hypot(nx - cx, ny - cy) || 1;
      const px = -(ny - cy) / len * 17, py = (nx - cx) / len * 17;
      const line = { x1: mx - px, y1: my - py, x2: mx + px, y2: my + py };
      svg("line", { ...line, class: "gate-edge" }, gPegs);
      svg("line", { ...line, class: "gate-bar", stroke: HEX[p.color] }, gPegs);
    }
  }
  for (const p of pegs) {
    const xy = holeXY(p.color, p.zone, p.index);
    if (!xy) continue;
    const [x, y] = xy;
    if (moved.has(key(p.color, p.num))) svg("circle", { cx: x, cy: y, r: RING_R + 5, class: "ring-last", stroke: HEX[p.color] }, gPegs);
    const peg = svg("circle", { cx: x, cy: y, r: PEG_R, fill: HEX[p.color], class: "peg" }, gPegs);
    if (p.blocking) { peg.setAttribute("stroke", "#231f20"); peg.setAttribute("stroke-width", 5); }
    svg("circle", { cx: x - 4, cy: y - 4, r: 3, fill: "#fff" }, gPegs);
    const t = svg("title", {}, peg);
    t.textContent = `${title(p.color)} peg ${p.num + 1}`;
  }
}

// ---------- Start ----------

(async function init() {
  for (const n of [4, 6]) layouts[n] = await (await fetch(`/api/layout?seats=${n}`)).json();
  useBoard(4);
  if (!adminKey) return signOut();
  try { await api("/api/check"); } catch { return; }
  await loadStatuses();
  restoreFilters();
  const m = location.hash.match(/^#(live|report|game)\/(.+)$/);
  if (m && m[1] === "live") return openLive(decodeURIComponent(m[2]));
  if (m && m[1] === "report") return openReport(decodeURIComponent(m[2]));
  if (m && m[1] === "game") return openFinished(decodeURIComponent(m[2]));
  openLists();
})();
