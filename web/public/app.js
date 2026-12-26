const state = { predictions: [] };

const $ = (id) => document.getElementById(id);
const escapeHtml = (value) => String(value ?? "").replace(/[&<>'"]/g, (char) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", "'": "&#39;", '"': "&quot;" }[char]));
const initials = (name) => String(name || "?").split(/\s+/).filter(Boolean).slice(0, 2).map((part) => part[0]).join("").toUpperCase();
const formatTime = (iso) => iso ? new Date(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", timeZone: "UTC" }) + " UTC" : "—";

async function getJson(path) {
  const response = await fetch(path);
  if (!response.ok) throw new Error(await response.text());
  return response.json();
}

function renderSlate(matches) {
  $("match-count").textContent = matches.length;
  $("eligible-count").textContent = matches.filter((match) => match.status === "ELIGIBLE").length;
  if (!matches.length) return;
  $("slate-list").innerHTML = matches.map((match) => {
    const eligible = match.status === "ELIGIBLE";
    const statusTag = eligible ? window.ui.badge("ELIGIBLE", "green") : window.ui.badge("REJECTED", "red");
    return `<article class="match-card ${eligible ? "" : "rejected"}">
      <div><div class="match-title"><strong>${escapeHtml(match.title)}</strong><span>·</span><span>${escapeHtml(match.tournament)}</span></div>
        <div class="teams"><div class="team-row"><span class="team-pill">${initials(match.team_a_name)}</span>${escapeHtml(match.team_a_name)}<span class="versus">A</span></div><div class="team-row"><span class="team-pill">${initials(match.team_b_name)}</span>${escapeHtml(match.team_b_name)}<span class="versus">B</span></div></div></div>
      <div class="match-context"><div class="context-line"><span>Start</span><strong>${formatTime(match.scheduled_start)}</strong></div><div class="context-line"><span>Format</span><strong>${escapeHtml(match.match_format || "—")}</strong></div><div class="context-line"><span>Lineup</span><strong>${escapeHtml(match.lineup_status || "UNCONFIRMED")}</strong></div></div>
      <div class="prediction-preview">${eligible ? (match.prediction_id ? `<span class="eyebrow">FROZEN · ${escapeHtml(match.model_version)}</span><div class="probability"><strong>${Math.round(Number(match.p_game) * 100)}%</strong><span>team A · ${escapeHtml(match.latest_decision?.action || match.action || "WATCH")}</span></div><div class="probability-bar"><i style="width:${Math.round(Number(match.p_game) * 100)}%"></i></div><div class="confidence">${Math.round(Number(match.confidence) * 100)}% confidence · ${escapeHtml(match.prediction_timestamp || "—")}${match.latest_decision?.reason ? ` · ${escapeHtml(match.latest_decision.reason)}` : ""}</div>` : '<span class="eyebrow">MODEL PREVIEW</span><div class="probability"><strong>—</strong><span>not frozen</span></div><div class="probability-bar"><i style="width:0"></i></div><div class="confidence">Awaiting pre-match feature snapshot</div>') : `<span class="eyebrow">DATA QUALITY</span><div class="confidence" style="margin-top:10px">${escapeHtml(match.rejection_reason || "Not eligible")}</div>`}</div>
      <div class="card-action">${statusTag}</div>
    </article>`;
  }).join("");
}

function renderHistory(predictions) {
  if (!predictions.length) { $("history-list").innerHTML = '<div class="empty-state"><div class="empty-glyph">↺</div><h4>No frozen predictions yet</h4><p>Every provisional, PASS, and accepted decision will appear here without overwriting its original feature snapshot.</p></div>'; return; }
  $("history-list").innerHTML = predictions.map((prediction) => { const decision = prediction.latest_decision || {}; return `<div class="history-row"><div><strong>${escapeHtml(prediction.team_a_name)} vs ${escapeHtml(prediction.team_b_name)}</strong><small>${escapeHtml(prediction.title)} · ${escapeHtml(prediction.tournament)}</small></div><div><span class="tag tag-slate">${escapeHtml(decision.action || prediction.action || prediction.status)}</span><small>${escapeHtml(decision.reason || prediction.model_version)}</small></div><div><strong>${Math.round(Number(prediction.p_game) * 100)}%</strong><small>p_game · ${decision.expected_value == null ? "EV —" : `EV ${(Number(decision.expected_value) * 100).toFixed(1)}¢`}</small></div><div><button data-replay="${escapeHtml(prediction.prediction_id)}">Replay →</button></div></div>`; }).join("");
  document.querySelectorAll("[data-replay]").forEach((button) => button.addEventListener("click", () => { switchView("replay"); loadReplay(button.dataset.replay); }));
}

function renderReplayIndex(replays) {
  if (!replays.length) { $("replay-list").innerHTML = '<div class="empty-state"><div class="empty-glyph">▷</div><h4>No replayable predictions yet</h4><p>Resolved and unresolved frozen snapshots will appear here with their original timestamps.</p></div>'; return; }
  $("replay-list").innerHTML = replays.map((prediction) => `<div class="history-row"><div><strong>${escapeHtml(prediction.team_a_name)} vs ${escapeHtml(prediction.team_b_name)}</strong><small>${escapeHtml(prediction.title)} · ${escapeHtml(prediction.tournament)} · ${escapeHtml(prediction.scheduled_start)}</small></div><div><span class="tag tag-slate">${escapeHtml(prediction.status)}</span><small>${escapeHtml(prediction.model_version)}</small></div><div><strong>${(Number(prediction.p_game) * 100).toFixed(1)}%</strong><small>frozen ${escapeHtml(prediction.prediction_timestamp)}</small></div><div><button data-replay="${escapeHtml(prediction.prediction_id)}">Inspect →</button></div></div>`).join("");
  document.querySelectorAll("#replay-list [data-replay]").forEach((button) => button.addEventListener("click", () => loadReplay(button.dataset.replay)));
}

async function loadReplayIndex() {
  try { const payload = await getJson("/api/replay"); renderReplayIndex(payload.replays || []); } catch (error) { $("replay-list").textContent = error.message; }
}

function renderPerformance(performance) {
  const ciLabel = (ci) => Array.isArray(ci) ? `${(Number(ci[0]) * 100).toFixed(1)}–${(Number(ci[1]) * 100).toFixed(1)}%` : "—";
  const fields = [["Decisions", performance.decisions ?? 0], ["Accepted", performance.accepted_decisions ?? 0], ["Accepted accuracy", performance.accepted_accuracy == null ? "—" : `${(performance.accepted_accuracy * 100).toFixed(1)}%`], ["Accepted coverage", performance.accepted_coverage == null ? "—" : `${(performance.accepted_coverage * 100).toFixed(1)}%`], ["Accuracy 95% CI", ciLabel(performance.accepted_accuracy_ci)], ["ROI 95% CI", ciLabel(performance.roi_ci)], ["Paper P&L", `$${Number(performance.paper_pnl ?? 0).toFixed(2)}`], ["Paper ROI", performance.paper_roi == null ? "—" : `${(Number(performance.paper_roi) * 100).toFixed(1)}%`], ["ECE", performance.ece == null ? "—" : Number(performance.ece).toFixed(3)], ["Brier", performance.brier == null ? "—" : Number(performance.brier).toFixed(3)], ["Market Brier", performance.market_brier == null ? "—" : Number(performance.market_brier).toFixed(3)], ["Log loss", performance.log_loss == null ? "—" : Number(performance.log_loss).toFixed(3)], ["Turnover", `$${Number(performance.turnover ?? 0).toFixed(2)}`], ["Max drawdown", `$${Number(performance.max_drawdown ?? 0).toFixed(2)}`], ["Fill rate", `${(Number(performance.fill_rate ?? 0) * 100).toFixed(1)}%`], ["Profit concentration", `${(Number(performance.max_profit_concentration ?? 0) * 100).toFixed(1)}%`]];
  $("performance-grid").innerHTML = fields.map(([label, value]) => `<div class="metric-card"><p class="eyebrow">${label}</p><strong>${value}</strong><span>${label === "Accuracy" ? "coverage shown beside it in history" : "append-only monitor"}</span></div>`).join("");
  $("portfolio-pnl").textContent = `$${Number(performance.paper_pnl ?? 0).toFixed(2)}`;
  $("portfolio-metrics").innerHTML = [["Accepted", performance.accepted_decisions ?? 0], ["Coverage", performance.accepted_coverage == null ? "—" : `${(performance.accepted_coverage * 100).toFixed(1)}%`], ["ROI", performance.paper_roi == null ? "—" : `${(Number(performance.paper_roi) * 100).toFixed(1)}%`], ["Drawdown", `$${Number(performance.max_drawdown ?? 0).toFixed(2)}`]].map(([label, value]) => `<div class="metric-card"><p class="eyebrow">${label}</p><strong>${value}</strong><span>paper only</span></div>`).join("");
  if (window.Chart && $("calibration-chart")) {
    if (window._calibrationChart) window._calibrationChart.destroy();
    const curve = Array.isArray(performance.calibration_curve) ? performance.calibration_curve : [];
    const labels = curve.length ? curve.map((point) => point.bucket) : ["0.5", "0.6", "0.7", "0.8", "0.9"];
    const ideal = curve.length ? curve.map((point) => Number(point.mean_probability)) : [0.5, 0.6, 0.7, 0.8, 0.9];
    const observed = curve.length ? curve.map((point) => Number(point.empirical_accuracy)) : [];
    window._calibrationChart = new Chart($("calibration-chart"), { type: "line", data: { labels, datasets: [{ label: "Ideal", data: ideal, borderColor: "#a78bfa", borderDash: [5, 5], pointRadius: 0 }, { label: "Observed", data: observed, borderColor: "#63e6d4", pointRadius: 4 }] }, options: { responsive: true, maintainAspectRatio: false, scales: { y: { min: 0, max: 1, ticks: { color: "#91a0ba" }, grid: { color: "rgba(145,160,186,.12)" } }, x: { ticks: { color: "#91a0ba" }, grid: { color: "rgba(145,160,186,.08)" } } }, plugins: { legend: { labels: { color: "#91a0ba" } } } } });
  }
}

async function loadReplay(id) {
  const detail = $("replay-detail");
  detail.textContent = "Loading frozen snapshot…";
  try { const replay = await getJson(`/api/replay/${encodeURIComponent(id)}`); const latestQuote = (replay.market_snapshots || []).at(-1); const payload = latestQuote?.payload || {}; const decision = payload.decision || replay.latest_decision || {}; detail.className = "detail-card"; detail.innerHTML = `<p class="eyebrow">FROZEN AT ${escapeHtml(replay.prediction_timestamp)}</p><h4>${escapeHtml(replay.team_a_name)} vs ${escapeHtml(replay.team_b_name)}</h4><div class="context-line"><span>Game probability</span><strong>${(Number(replay.p_game) * 100).toFixed(1)}% · ${(Number(replay.p_low) * 100).toFixed(1)}–${(Number(replay.p_high) * 100).toFixed(1)}%</strong></div><div class="context-line"><span>Decision</span><strong>${escapeHtml(decision.action || replay.action)} · ${escapeHtml(decision.reason || replay.status)}</strong></div><div class="context-line"><span>Quote / edge</span><strong>${latestQuote ? escapeHtml(JSON.stringify(payload.quote || payload)) : "not captured"}${decision.expected_value == null ? "" : ` · EV ${(Number(decision.expected_value) * 100).toFixed(1)}¢`}</strong></div><div class="context-line"><span>Influential factors</span><strong>${escapeHtml((replay.influential_factors || []).join(", ") || "not supplied")}</strong></div><div class="context-line"><span>Features</span><strong>${Object.keys(replay.feature_snapshot || {}).length} game-only fields</strong></div><pre>${escapeHtml(JSON.stringify(replay.feature_snapshot || {}, null, 2))}</pre><p class="confidence">${replay.future_information_guard?.post_match_fields_excluded ? "Future result and closing-market fields excluded from this view." : ""}</p>`; } catch (error) { detail.textContent = error.message; }
}

function switchView(view) { document.querySelectorAll(".view").forEach((section) => section.classList.toggle("active-view", section.id === `view-${view}`)); document.querySelectorAll(".nav-item").forEach((item) => item.classList.toggle("active", item.dataset.view === view)); const label = document.querySelector(`[data-view="${view}"]`)?.textContent?.trim() || "Signal Desk"; $("page-title").textContent = label; }

async function refresh() {
  try {
    const date = new Date().toISOString().slice(0, 10);
    const [slate, history, performance, health, replayIndex, quality] = await Promise.all([getJson(`/api/slate?date=${date}`), getJson("/api/predictions"), getJson("/api/performance"), getJson("/api/health"), getJson("/api/replay"), getJson("/api/quality")]);
    renderSlate(slate.matches || []); state.predictions = history.predictions || []; renderHistory(state.predictions); renderReplayIndex(replayIndex.replays || []); renderPerformance(performance); $("source-time").textContent = new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }); $("quality-sources").textContent = (health.sources || []).length; $("quality-failures").textContent = (health.sources || []).filter((source) => source.status !== "ok").length; $("quality-unresolved").textContent = quality.unresolved_mappings ?? 0; $("health-list").innerHTML = (health.sources || []).length ? health.sources.map((source) => `<div class="history-row"><div><strong>${escapeHtml(source.source_id)}</strong><small>${escapeHtml(source.detail || "")}</small></div><div><span class="tag ${source.status === "ok" ? "tag-green" : "tag-red"}">${escapeHtml(source.status)}</span></div><div>${source.latency_ms ? `${source.latency_ms}ms` : "—"}</div><div>${source.last_success_at ? escapeHtml(source.last_success_at) : "—"}</div></div>`).join("") : '<div class="empty-state"><h4>No source health events yet</h4><p>The backend will surface rate limits, stale captures, and connector failures here.</p></div>';
  } catch (error) { $("slate-list").innerHTML = `<div class="empty-state"><div class="empty-glyph">!</div><h4>Monitor unavailable</h4><p>${escapeHtml(error.message)}</p></div>`; }
}

document.querySelectorAll(".nav-item").forEach((item) => item.addEventListener("click", () => switchView(item.dataset.view)));
$("refresh").addEventListener("click", refresh);
refresh();
