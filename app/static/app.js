/* Unified Texas Hold'em Vision & Probability Studio Frontend */

const state = {
  allCards: [],
  cardMap: {},
  holeSlots: [null, null],
  boardSlots: [null, null, null, null, null],
  targetSlot: { zone: "hole", index: 0 },
  numOpponents: 1,
  strengthMode: "equity_ehs", // 'equity_ehs' | 'sklansky_chubukov' | 'chen'
  retroSprites: false,
  probScope: "at_least", // 'at_least' or 'exact'
  probFormat: "percent", // 'percent' | 'decimal' | 'fraction' | 'odds'
  probDecimals: 2,
  hideProbs: false,
  lastAnalysis: null,
  lastVisionSource: "manual",
  // Vision state
  visionImage: null,
  lastVisionPayload: null,
  splitY: 0.56,
  webcamStream: null,
  webcamTimer: null,
  webcamBusy: false,
};

const SUIT_ORDER = ["s", "h", "d", "c"];
const RANK_ORDER = ["2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K", "A"];

function showToast(msg) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.hidden = false;
  clearTimeout(showToast._t);
  showToast._t = setTimeout(() => {
    el.hidden = true;
  }, 2600);
}

async function apiPost(url, body = {}) {
  const res = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
  return data;
}

function isRedSuit(suit) {
  return suit === "h" || suit === "d";
}

function activeHoleCodes() {
  return state.holeSlots.filter(Boolean);
}

function activeBoardCodes() {
  return state.boardSlots.filter(Boolean);
}

function advanceTargetToNextEmpty() {
  for (let i = 0; i < 2; i++) {
    if (!state.holeSlots[i]) {
      state.targetSlot = { zone: "hole", index: i };
      return;
    }
  }
  for (let i = 0; i < 5; i++) {
    if (!state.boardSlots[i]) {
      state.targetSlot = { zone: "board", index: i };
      return;
    }
  }
}

function slotDisplayName(slot) {
  if (slot.zone === "hole") return `Hole ${slot.index + 1}`;
  const names = ["Flop 1", "Flop 2", "Flop 3", "Turn", "River"];
  return names[slot.index] || "Board";
}

/* Render Poker Table Slots & 52-Card Deck */
function renderCardHTML(card) {
  if (state.retroSprites) {
    return `<img class="playing-card-retro" src="/assets/cards/${card.image}" alt="${card.pretty}" title="${card.name} (click to remove)" />`;
  }
  const colorCls = isRedSuit(card.suit) ? "suit-red" : "suit-black";
  return `
    <div class="playing-card ${colorCls}" title="${card.name} (click to remove)">
      <div class="card-corner">
        <span class="card-rank">${card.rank}</span>
        <span class="card-suit-sm">${card.suit_symbol}</span>
      </div>
      <div class="card-center-suit">${card.suit_symbol}</div>
      <div class="card-corner bottom">
        <span class="card-rank">${card.rank}</span>
        <span class="card-suit-sm">${card.suit_symbol}</span>
      </div>
    </div>
  `;
}

function renderTableAndDeck() {
  const defaultTags = {
    hole: ["HOLE 1", "HOLE 2"],
    board: ["FLOP 1", "FLOP 2", "FLOP 3", "TURN", "RIVER"],
  };

  document.querySelectorAll(".card-slot").forEach((el) => {
    const zone = el.dataset.zone;
    const idx = Number(el.dataset.index);
    const code = zone === "hole" ? state.holeSlots[idx] : state.boardSlots[idx];
    const isTarget = state.targetSlot.zone === zone && state.targetSlot.index === idx;
    el.classList.toggle("active-target", isTarget);

    if (code && state.cardMap[code]) {
      el.innerHTML = renderCardHTML(state.cardMap[code]);
    } else {
      el.innerHTML = `<span class="slot-tag">${defaultTags[zone][idx]}</span>`;
    }
  });

  document.getElementById("targetSlotHint").textContent = `Target: ${slotDisplayName(state.targetSlot)}`;

  const holeSet = new Set(activeHoleCodes());
  const boardSet = new Set(activeBoardCodes());
  document.querySelectorAll(".deck-btn").forEach((btn) => {
    const code = btn.dataset.code;
    btn.classList.toggle("used-hole", holeSet.has(code));
    btn.classList.toggle("used-board", boardSet.has(code));
  });
}

function buildDeckGrid() {
  const grid = document.getElementById("deckGrid");
  grid.innerHTML = "";
  for (const suit of SUIT_ORDER) {
    for (const rank of RANK_ORDER) {
      const code = `${rank}${suit}`;
      const card = state.cardMap[code];
      if (!card) continue;
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = `deck-btn ${isRedSuit(suit) ? "red" : "black"}`;
      btn.dataset.code = code;
      btn.textContent = card.pretty;
      btn.title = card.name;
      btn.addEventListener("click", () => toggleCardInTable(code));
      grid.appendChild(btn);
    }
  }
}

function toggleCardInTable(code) {
  // If already on table, remove it and focus that freed slot
  const hIdx = state.holeSlots.indexOf(code);
  if (hIdx !== -1) {
    state.holeSlots[hIdx] = null;
    state.targetSlot = { zone: "hole", index: hIdx };
    state.lastVisionSource = "manual";
    refreshAnalysis();
    return;
  }
  const bIdx = state.boardSlots.indexOf(code);
  if (bIdx !== -1) {
    state.boardSlots[bIdx] = null;
    state.targetSlot = { zone: "board", index: bIdx };
    state.lastVisionSource = "manual";
    refreshAnalysis();
    return;
  }

  // Place into targeted slot
  if (state.targetSlot.zone === "hole") {
    state.holeSlots[state.targetSlot.index] = code;
  } else {
    state.boardSlots[state.targetSlot.index] = code;
  }
  state.lastVisionSource = "manual";
  advanceTargetToNextEmpty();
  refreshAnalysis();
}

function setCardsOnTable(holeCodes, boardCodes, source = "manual") {
  state.holeSlots = [holeCodes[0] || null, holeCodes[1] || null];
  state.boardSlots = [
    boardCodes[0] || null,
    boardCodes[1] || null,
    boardCodes[2] || null,
    boardCodes[3] || null,
    boardCodes[4] || null,
  ];
  state.lastVisionSource = source;
  advanceTargetToNextEmpty();
  refreshAnalysis();
}

/* Probability Formatting (Upgraded from ProbabilityDisplay.java) */
function formatProbability(prob) {
  if (prob >= 0.999999) return { text: "Guaranteed", cls: "guaranteed" };
  if (prob <= 0.000001) return { text: "Impossible", cls: "impossible" };

  const dp = state.probDecimals;
  if (state.probFormat === "decimal") {
    return { text: prob.toFixed(dp), cls: "" };
  }
  if (state.probFormat === "fraction") {
    const denom = 1.0 / prob;
    return { text: `1 / ${denom.toFixed(dp)}`, cls: "" };
  }
  if (state.probFormat === "odds") {
    const against = (1.0 - prob) / prob;
    return { text: `${against.toFixed(dp)} : 1`, cls: "" };
  }
  return { text: `${(prob * 100).toFixed(dp)}%`, cls: "" };
}

function renderProbabilities() {
  const list = document.getElementById("probList");
  const analysis = state.lastAnalysis;
  if (!analysis || analysis.num_known_cards < 2) {
    document.getElementById("probMethodSub").textContent = "Deal or detect at least 2 cards to compute odds";
    list.innerHTML = `<p class="empty-hint">Select your 2 pocket cards (or click <strong>Deal Next Street</strong>) to calculate live probabilities.</p>`;
    return;
  }

  document.getElementById("probMethodSub").textContent = `Engine: ${analysis.probability_method}`;
  list.innerHTML = analysis.probabilities
    .map((item) => {
      const p = state.probScope === "at_least" ? item.at_least_prob : item.exact_prob;
      const fmt = formatProbability(p);
      const quizCls = state.hideProbs ? "hidden-quiz" : "";
      const pctWidth = Math.max(0, Math.min(100, p * 100)).toFixed(1);
      return `
        <div class="prob-row">
          <div class="prob-row-top">
            <span class="prob-name">${item.hand}</span>
            <span class="prob-val ${fmt.cls} ${quizCls}">${fmt.text}</span>
          </div>
          <div class="prob-track">
            <div class="prob-fill ${fmt.cls}" style="width: ${state.hideProbs ? 0 : pctWidth}%"></div>
          </div>
        </div>
      `;
    })
    .join("");
}

function renderMiniCardBadge(code) {
  const c = state.cardMap[code];
  if (!c) return `<span class="mini-card">${code}</span>`;
  return `<span class="mini-card ${isRedSuit(c.suit) ? "red" : "black"}">${c.pretty}</span>`;
}

function renderHandStrengthHUD(analysis) {
  const pctEl = document.getElementById("preflopPct");
  const tierEl = document.getElementById("preflopTier");
  const eyebrowEl = document.getElementById("strengthModeEyebrow");
  const stripEl = document.getElementById("strengthBreakdownBar");

  if (!analysis || analysis.hole_cards.length < 2) {
    eyebrowEl.textContent = "HAND STRENGTH";
    pctEl.textContent = "—";
    tierEl.textContent = "Need 2 Hole Cards";
    stripEl.hidden = true;
    stripEl.innerHTML = "";
    return;
  }

  const pf = analysis.preflop_strength;
  const ehs = analysis.alberta_ehs;
  const sc = pf.sklansky_chubukov;
  const scText = sc?.is_infinite ? "∞ BB" : `${sc?.max_bb?.toFixed(1)} BB`;
  const oppN = analysis.equity?.num_opponents || state.numOpponents;

  // Header main score & badge according to selected dropdown mode
  if (state.strengthMode === "sklansky_chubukov") {
    eyebrowEl.textContent = "NASH PUSH THRESHOLD";
    pctEl.textContent = scText;
    tierEl.textContent = `${pf.canonical} · S-C #${sc.rank}/169 (Top ${sc.top_pct}%)`;
  } else if (state.strengthMode === "chen") {
    eyebrowEl.textContent = "CHEN PRE-FLOP SCORE";
    pctEl.textContent = `${pf.strength_pct}%`;
    tierEl.textContent = `${pf.tier} (Chen ${pf.chen_score})`;
  } else {
    // Default Option 1 + Option 2: Pre-Flop Exact N-Opponent Equity -> Post-Flop Alberta EHS
    if (ehs) {
      eyebrowEl.textContent = oppN === 1 ? "ALBERTA EHS (1v1)" : `EFFECTIVE STRENGTH (vs ${oppN})`;
      const activeEhs = oppN === 1 ? ehs.ehs : ehs.ehs_active;
      pctEl.textContent = `${(activeEhs * 100).toFixed(1)}%`;
      tierEl.textContent = `${ehs.archetype} · 1v1 EHS ${(ehs.ehs * 100).toFixed(1)}%`;
    } else {
      eyebrowEl.textContent = `PRE-FLOP EQUITY (vs ${oppN})`;
      pctEl.textContent = `${(pf.active_equity * 100).toFixed(1)}%`;
      tierEl.textContent = `${pf.canonical} · #${pf.rank_169}/169 (Top ${pf.top_pct}%)`;
    }
  }

  // Render 4-chip mathematical decomposition strip
  stripEl.hidden = false;
  if (ehs) {
    // Post-Flop: University of Alberta HS / PPot / NPot / EHS (plus S-C reference in chip 4 if S-C selected)
    const fourthChip =
      state.strengthMode === "sklansky_chubukov"
        ? `
        <div class="metric-chip" title="Pre-flop Sklansky–Chubukov unexploitable SB shove stack">
          <span class="metric-chip-label">Pre-Flop S–C Push</span>
          <span class="metric-chip-val txt-gold">${scText}</span>
          <span class="metric-chip-sub">${pf.canonical} · S-C #${sc.rank}/169</span>
        </div>`
        : `
        <div class="metric-chip" title="EHS = HS × (1 − NPot) + (1 − HS) × PPot">
          <span class="metric-chip-label">Alberta EHS (1v1)</span>
          <span class="metric-chip-val txt-gold">${(ehs.ehs * 100).toFixed(1)}%</span>
          <span class="metric-chip-sub">Aggro EHS: ${(ehs.ehs_optimistic * 100).toFixed(1)}%</span>
        </div>`;

    stripEl.innerHTML = `
      <div class="metric-chip" title="Immediate Hand Strength: exact % of unseen 2-card hands you beat right now">
        <span class="metric-chip-label">Current HS (Now)</span>
        <span class="metric-chip-val">${(ehs.hs * 100).toFixed(1)}%</span>
        <span class="metric-chip-sub">${ehs.ahead_combos}W / ${ehs.tied_combos}T / ${ehs.behind_combos}L${oppN > 1 ? ` · HS^${oppN}: ${(ehs.hs_multi * 100).toFixed(1)}%` : ""}</span>
      </div>
      <div class="metric-chip" title="Positive Potential (PPot): chance future board cards improve you from behind to win">
        <span class="metric-chip-label">Draw Upside (PPot)</span>
        <span class="metric-chip-val txt-green">+${(ehs.ppot * 100).toFixed(1)}%</span>
        <span class="metric-chip-sub">${analysis.is_complete ? "Board complete" : "Outdraw chance if behind"}</span>
      </div>
      <div class="metric-chip" title="Negative Potential (NPot): vulnerability to being outdrawn when currently ahead">
        <span class="metric-chip-label">Outdraw Risk (NPot)</span>
        <span class="metric-chip-val txt-red">-${(ehs.npot * 100).toFixed(1)}%</span>
        <span class="metric-chip-sub">${analysis.is_complete ? "No cards to come" : "Vulnerability if ahead"}</span>
      </div>
      ${fourthChip}
    `;
  } else {
    // Pre-Flop: Option 1 Exact Multi-Opponent Equity & Percentile Rank + Option 3 Sklansky-Chubukov
    const eq1 = ((pf.equity_by_opponents[0] || 0) * 100).toFixed(1);
    const eq5 = ((pf.equity_by_opponents[5] || 0) * 100).toFixed(1);
    stripEl.innerHTML = `
      <div class="metric-chip" title="Canonical starting hand out of 169 equivalence classes (1,326 total combos)">
        <span class="metric-chip-label">Starting Hand</span>
        <span class="metric-chip-val txt-gold">${pf.canonical}</span>
        <span class="metric-chip-sub">${pf.combos} / 1,326 deck combos</span>
      </div>
      <div class="metric-chip" title="Dynamic rank among all 169 starting hands for ${oppN} opponent(s)">
        <span class="metric-chip-label">Rank (vs ${oppN} Opp)</span>
        <span class="metric-chip-val">#${pf.rank_169} / 169</span>
        <span class="metric-chip-sub">Top ${pf.top_pct}% of all hands</span>
      </div>
      <div class="metric-chip" title="Precomputed pre-flop equity shifts from heads-up (1v1) to 7-handed (vs 6 opponents)">
        <span class="metric-chip-label">Multi-Way Scaling</span>
        <span class="metric-chip-val">${eq1}% &rarr; ${eq5}%</span>
        <span class="metric-chip-sub">1v1 Equity &rarr; vs 6 Opponents</span>
      </div>
      <div class="metric-chip" title="Sklansky–Chubukov max stack (in Big Blinds) for unexploitable face-up SB shove">
        <span class="metric-chip-label">Sklansky–Chubukov</span>
        <span class="metric-chip-val">${scText}</span>
        <span class="metric-chip-sub">S-C Rank #${sc.rank}/169 (Top ${sc.top_pct}%)</span>
      </div>
    `;
  }
}

function renderAnalysisUI(analysis) {
  state.lastAnalysis = analysis;
  renderTableAndDeck();

  document.getElementById("streetBadge").textContent = analysis.street;
  const ch = analysis.current_hand;
  document.getElementById("currentHandTitle").textContent = ch
    ? ch.description
    : "Select or Detect Cards to Begin";

  renderHandStrengthHUD(analysis);

  // Equity Bar
  const eq = analysis.equity;
  if (analysis.hole_cards.length === 2) {
    document.getElementById("equityTotalVal").textContent = `${(eq.equity * 100).toFixed(1)}%`;
    document.getElementById("equityWinVal").textContent = `${(eq.win_prob * 100).toFixed(1)}%`;
    document.getElementById("equityTieVal").textContent = `${(eq.tie_prob * 100).toFixed(1)}%`;
    document.getElementById("equityLossVal").textContent = `${(eq.loss_prob * 100).toFixed(1)}%`;
    document.getElementById("equityMethodTag").textContent = eq.method;
    document.getElementById("barWin").style.width = `${(eq.win_prob * 100).toFixed(1)}%`;
    document.getElementById("barTie").style.width = `${(eq.tie_prob * 100).toFixed(1)}%`;
    document.getElementById("barLoss").style.width = `${(eq.loss_prob * 100).toFixed(1)}%`;
  } else {
    ["equityTotalVal", "equityWinVal", "equityTieVal", "equityLossVal"].forEach(
      (id) => (document.getElementById(id).textContent = "—")
    );
    document.getElementById("equityMethodTag").textContent = "";
    ["barWin", "barTie", "barLoss"].forEach((id) => (document.getElementById(id).style.width = "0%"));
  }

  renderProbabilities();
  renderInsights(analysis);
}

function renderInsights(analysis) {
  const body = document.getElementById("insightsBody");
  const outs = analysis.outs;
  const threats = analysis.equity && analysis.equity.river_1v1_threats;

  if (threats) {
    document.getElementById("insightsTitle").textContent = "River 1v1 Opponent Threat Radar";
    document.getElementById("insightsSub").textContent = `Exact enumeration across all ${threats.total_opponent_hands} unseen 2-card opponent holdings`;

    const breakdownHTML = threats.beating_breakdown.length
      ? threats.beating_breakdown
          .map(
            (b) => `
          <div class="insight-group">
            <div class="insight-head">
              <span>Opponent ${b.category}</span>
              <span class="txt-red">${b.combos} combos (${(b.prob * 100).toFixed(1)}%)</span>
            </div>
          </div>`
          )
          .join("")
      : `<div class="insight-group"><strong class="txt-green">Unbeatable Nuts! 0 opponent hands beat you.</strong></div>`;

    body.innerHTML = `
      <div class="insight-group">
        <div class="insight-head">
          <span>Hands You Beat: <strong class="txt-green">${threats.hands_you_beat}</strong></span>
          <span>Tie: <strong>${threats.hands_that_tie}</strong></span>
          <span>Beat You: <strong class="txt-red">${threats.hands_that_beat_you}</strong></span>
        </div>
      </div>
      ${breakdownHTML}
    `;
    return;
  }

  document.getElementById("insightsTitle").textContent = "Exact Next-Street Outs";
  document.getElementById("insightsSub").textContent = "Unseen cards that immediately upgrade your hand category";

  if (analysis.num_known_cards === 5 || analysis.num_known_cards === 6) {
    if (outs.total_outs === 0) {
      body.innerHTML = `<p class="empty-hint">No single next card upgrades your current <strong>${analysis.current_hand?.category || "hand"}</strong> category (or you already hold a monster!).</p>`;
      return;
    }
    const groupsHTML = outs.by_target
      .map(
        (g) => `
        <div class="insight-group">
          <div class="insight-head">
            <span>To ${g.category}</span>
            <span class="txt-gold">${g.count} outs (${(g.next_card_prob * 100).toFixed(1)}%)</span>
          </div>
          <div class="mini-cards">${g.cards.map(renderMiniCardBadge).join("")}</div>
        </div>`
      )
      .join("");

    body.innerHTML = `
      <div class="insight-group">
        <div class="insight-head">
          <span>Total Improving Outs</span>
          <span class="txt-green">${outs.total_outs} / ${outs.remaining_deck} cards (${(outs.next_street_hit_prob * 100).toFixed(1)}%)</span>
        </div>
      </div>
      ${groupsHTML}
    `;
    return;
  }

  body.innerHTML = `<p class="empty-hint">Deal to the <strong>Flop</strong> (5 cards) or <strong>Turn</strong> (6 cards) to inspect exact improving outs, or deal to the <strong>River</strong> (7 cards) for exact opponent threat combos.</p>`;
}

async function refreshAnalysis() {
  renderTableAndDeck();
  try {
    const data = await apiPost("/api/poker/analyze", {
      hole_cards: activeHoleCodes(),
      board_cards: activeBoardCodes(),
      num_opponents: state.numOpponents,
    });
    renderAnalysisUI(data);
  } catch (err) {
    showToast(err.message);
  }
}

/* Vision Canvas Rendering & Detection Pipeline */
function updateDetectorBadge(det) {
  const badge = document.getElementById("detectorBadge");
  if (det.yolo_active) {
    badge.textContent = `Vision: YOLO (${det.model_name})`;
    badge.classList.add("yolo-on");
  } else {
    badge.textContent = "Vision: Built-in CV + Demo";
    badge.classList.remove("yolo-on");
  }

  const select = document.getElementById("visionModelSelect");
  if (select) {
    const models = det.available_models || [];
    select.innerHTML =
      `<option value="classical_cv">Built-in Classical CV</option>` +
      models.map((m) => `<option value="${m.name}">YOLO: ${m.name}</option>`).join("");
    select.value = det.yolo_active && det.model_name ? det.model_name : "classical_cv";
  }
}

function drawVisionOverlay() {
  const canvas = document.getElementById("visionCanvas");
  const ctx = canvas.getContext("2d");
  const W = canvas.width;
  const H = canvas.height;

  ctx.fillStyle = "#091015";
  ctx.fillRect(0, 0, W, H);

  if (state.visionImage) {
    ctx.drawImage(state.visionImage, 0, 0, W, H);
  } else {
    ctx.fillStyle = "#64748b";
    ctx.font = "600 16px sans-serif";
    ctx.textAlign = "center";
    ctx.fillText("Vision Viewport — Generate a Demo Scene, Upload a Card Photo, or Start Webcam", W / 2, H / 2);
  }

  // Horizontal Spatial Zone Split Line
  const splitPx = Math.round(state.splitY * H);
  ctx.save();
  ctx.strokeStyle = "rgba(250, 204, 21, 0.85)";
  ctx.lineWidth = 2;
  ctx.setLineDash([8, 6]);
  ctx.beginPath();
  ctx.moveTo(0, splitPx);
  ctx.lineTo(W, splitPx);
  ctx.stroke();
  ctx.setLineDash([]);

  ctx.font = "700 11px sans-serif";
  ctx.textAlign = "left";
  ctx.fillStyle = "rgba(34, 197, 94, 0.92)";
  ctx.fillText("↑ COMMUNITY BOARD ZONE", 12, Math.max(16, splitPx - 8));
  ctx.fillStyle = "rgba(250, 204, 21, 0.95)";
  ctx.fillText("↓ YOUR POCKET ZONE", 12, Math.min(H - 8, splitPx + 16));
  ctx.restore();

  const payload = state.lastVisionPayload;
  if (!payload || !payload.detections) return;

  payload.detections.forEach((det) => {
    const isHole = det.zone === "hole";
    const mainColor = isHole ? "#facc15" : "#4ade80";

    // Draw individual detected corner boxes (matching playing-card-detection YOLO annotation style!)
    (det.corner_boxes || []).forEach((cb) => {
      const x1 = cb[0] * W;
      const y1 = cb[1] * H;
      const bw = (cb[2] - cb[0]) * W;
      const bh = (cb[3] - cb[1]) * H;
      ctx.strokeStyle = mainColor;
      ctx.lineWidth = 2.2;
      ctx.strokeRect(x1, y1, bw, bh);

      // Corner vertex dots like ex_generated_image.png
      ctx.fillStyle = "#22c55e";
      [
        [x1, y1],
        [x1 + bw, y1],
        [x1, y1 + bh],
        [x1 + bw, y1 + bh],
      ].forEach(([px, py]) => {
        ctx.beginPath();
        ctx.arc(px, py, 3, 0, Math.PI * 2);
        ctx.fill();
      });
    });

    // Draw dashed union box if 2 corners were clustered together
    if ((det.corner_boxes || []).length >= 2) {
      const ux1 = det.bbox[0] * W;
      const uy1 = det.bbox[1] * H;
      const uw = (det.bbox[2] - det.bbox[0]) * W;
      const uh = (det.bbox[3] - det.bbox[1]) * H;
      ctx.save();
      ctx.setLineDash([4, 4]);
      ctx.strokeStyle = "rgba(255,255,255,0.45)";
      ctx.strokeRect(ux1, uy1, uw, uh);
      ctx.restore();
    }

    // Draw card label pill at physical center (cx, cy)
    const cx = det.cx * W;
    const cy = det.cy * H;
    const tag = `${det.pretty} (${Math.round(det.confidence * 100)}%) · ${isHole ? "HOLE" : "BOARD"}`;
    ctx.font = "700 13px sans-serif";
    const tw = ctx.measureText(tag).width + 14;
    ctx.fillStyle = "rgba(11, 17, 22, 0.88)";
    ctx.fillRect(cx - tw / 2, cy - 13, tw, 24);
    ctx.strokeStyle = mainColor;
    ctx.lineWidth = 1.5;
    ctx.strokeRect(cx - tw / 2, cy - 13, tw, 24);
    ctx.fillStyle = mainColor;
    ctx.textAlign = "center";
    ctx.fillText(tag, cx, cy + 4);
  });
}

function remapLocalVisionZones() {
  const payload = state.lastVisionPayload;
  if (!payload || !payload.detections) {
    drawVisionOverlay();
    return;
  }
  const lower = payload.detections.filter((d) => d.cy >= state.splitY);
  const upper = payload.detections.filter((d) => d.cy < state.splitY);
  if (lower.length > 2) {
    lower.sort((a, b) => b.cy - a.cy);
    upper.push(...lower.splice(2));
  }
  lower.sort((a, b) => a.cx - b.cx);
  upper.sort((a, b) => a.cx - b.cx);
  lower.forEach((d) => (d.zone = "hole"));
  upper.forEach((d, idx) => (d.zone = idx < 5 ? "board" : "extra"));

  payload.hole_cards = lower.map((d) => d.code);
  payload.board_cards = upper.slice(0, 5).map((d) => d.code);
  drawVisionOverlay();
  updateVisionSummary(payload);

  if (document.getElementById("autoSyncToggle").checked && (payload.hole_cards.length || payload.board_cards.length)) {
    setCardsOnTable(payload.hole_cards, payload.board_cards, "vision");
  }
}

function updateVisionSummary(payload) {
  const hasCards = (payload.detections || []).length > 0;
  document.getElementById("applyZonesBtn").disabled = !hasCards;
  document.getElementById("appendCardBtn").disabled = !hasCards;

  const summary = document.getElementById("visionSummaryBar");
  if (!hasCards) {
    summary.innerHTML = `Backend <code>${payload.backend}</code> found 0 cards in frame. Adjust lighting/contrast or test a synthetic scene.`;
    return;
  }
  const holeBadges = (payload.hole_cards || []).map(renderMiniCardBadge).join(" ") || "<em>none</em>";
  const boardBadges = (payload.board_cards || []).map(renderMiniCardBadge).join(" ") || "<em>none</em>";
  summary.innerHTML = `
    Detected <strong>${payload.detections.length} unique card(s)</strong> from <strong>${payload.raw_corner_count} corner box(es)</strong>
    via <code>${payload.backend}</code> &nbsp;|&nbsp;
    Pocket: ${holeBadges} &nbsp;|&nbsp; Board: ${boardBadges}
  `;
}

function loadImageIntoVisionCanvas(dataUrl, payload) {
  const img = new Image();
  img.onload = () => {
    const canvas = document.getElementById("visionCanvas");
    canvas.width = img.naturalWidth || 900;
    canvas.height = img.naturalHeight || 520;
    state.visionImage = img;
    state.lastVisionPayload = payload;
    drawVisionOverlay();
    updateVisionSummary(payload);

    if (document.getElementById("autoSyncToggle").checked && (payload.hole_cards?.length || payload.board_cards?.length)) {
      setCardsOnTable(payload.hole_cards, payload.board_cards, "vision");
    }
  };
  img.src = dataUrl;
}

function appendDetectedCardsToTable() {
  const payload = state.lastVisionPayload;
  if (!payload || !payload.detections) return;
  const existing = new Set([...activeHoleCodes(), ...activeBoardCodes()]);
  let added = 0;

  for (const det of payload.detections) {
    if (existing.has(det.code)) continue;
    let placed = false;
    for (let i = 0; i < 2; i++) {
      if (!state.holeSlots[i]) {
        state.holeSlots[i] = det.code;
        placed = true;
        break;
      }
    }
    if (!placed) {
      for (let i = 0; i < 5; i++) {
        if (!state.boardSlots[i]) {
          state.boardSlots[i] = det.code;
          placed = true;
          break;
        }
      }
    }
    if (placed) {
      existing.add(det.code);
      added++;
    }
  }

  if (added > 0) {
    state.lastVisionSource = "vision";
    advanceTargetToNextEmpty();
    refreshAnalysis();
    showToast(`Appended ${added} detected card(s) to table`);
  } else {
    showToast("Detected card(s) are already on the table or table is full");
  }
}

/* Webcam Streaming */
async function startWebcam() {
  try {
    const stream = await navigator.mediaDevices.getUserMedia({
      video: { width: { ideal: 960 }, height: { ideal: 540 } },
      audio: false,
    });
    const video = document.getElementById("webcamVideo");
    video.srcObject = stream;
    await video.play();

    state.webcamStream = stream;
    document.getElementById("startWebcamBtn").disabled = true;
    document.getElementById("stopWebcamBtn").disabled = false;
    document.getElementById("webcamStatusText").textContent = "Streaming live (~3 FPS)...";
    await apiPost("/api/vision/reset-stabilizer");

    const offscreen = document.createElement("canvas");
    state.webcamTimer = setInterval(async () => {
      if (state.webcamBusy || video.readyState < 2) return;
      state.webcamBusy = true;
      try {
        offscreen.width = video.videoWidth || 640;
        offscreen.height = video.videoHeight || 480;
        offscreen.getContext("2d").drawImage(video, 0, 0);
        const frameUrl = offscreen.toDataURL("image/jpeg", 0.82);

        const res = await apiPost("/api/vision/detect", {
          image_base64: frameUrl,
          split_y: state.splitY,
          stabilize: document.getElementById("stabilizeToggle").checked,
          include_analysis: false,
        });

        const canvas = document.getElementById("visionCanvas");
        canvas.width = offscreen.width;
        canvas.height = offscreen.height;
        state.visionImage = offscreen;
        state.lastVisionPayload = res;
        drawVisionOverlay();
        updateVisionSummary(res);

        if (document.getElementById("autoSyncToggle").checked && (res.hole_cards.length || res.board_cards.length)) {
          setCardsOnTable(res.hole_cards, res.board_cards, "webcam");
        }
      } catch (e) {
        console.error(e);
      } finally {
        state.webcamBusy = false;
      }
    }, 340);
  } catch (err) {
    showToast(`Camera access unavailable: ${err.message}`);
  }
}

function stopWebcam() {
  if (state.webcamTimer) {
    clearInterval(state.webcamTimer);
    state.webcamTimer = null;
  }
  if (state.webcamStream) {
    state.webcamStream.getTracks().forEach((t) => t.stop());
    state.webcamStream = null;
  }
  document.getElementById("startWebcamBtn").disabled = false;
  document.getElementById("stopWebcamBtn").disabled = true;
  document.getElementById("webcamStatusText").textContent = "Camera stopped";
}

/* Hand History Management */
async function loadHistory() {
  const res = await fetch("/api/history?limit=30");
  const data = await res.json();
  const list = document.getElementById("historyList");
  if (!data.entries || data.entries.length === 0) {
    list.innerHTML = `<p class="empty-hint">No hands logged yet. Click <strong>Log Hand</strong> in the top bar to record hands.</p>`;
    return;
  }

  list.innerHTML = data.entries
    .map(
      (e) => `
      <div class="history-item">
        <div>
          <div class="history-meta">#${e.id} · ${e.street} · ${e.source} · vs ${e.num_opponents} opp</div>
          <div class="history-cards">
            ${e.hole_cards.map(renderMiniCardBadge).join("")}
            <span class="history-meta">|</span>
            ${e.board_cards.length ? e.board_cards.map(renderMiniCardBadge).join("") : '<span class="history-meta">(pre-flop)</span>'}
          </div>
          <div><strong>${e.hand_summary}</strong> · <span class="txt-gold">Eq ${(e.win_equity * 100).toFixed(1)}%</span></div>
        </div>
        <div class="history-item-btns">
          <button class="btn btn-xs btn-secondary" data-load-id="${e.id}">Load</button>
          <button class="btn btn-xs btn-ghost" data-del-id="${e.id}">✕</button>
        </div>
      </div>`
    )
    .join("");

  list.querySelectorAll("[data-load-id]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const entry = data.entries.find((x) => x.id === Number(btn.dataset.loadId));
      if (entry) {
        state.numOpponents = entry.num_opponents;
        document.getElementById("opponentsSlider").value = String(entry.num_opponents);
        document.getElementById("opponentsCountLabel").textContent = String(entry.num_opponents);
        setCardsOnTable(entry.hole_cards, entry.board_cards, entry.source);
        showToast(`Loaded Hand #${entry.id}`);
      }
    });
  });

  list.querySelectorAll("[data-del-id]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      await fetch(`/api/history/${btn.dataset.delId}`, { method: "DELETE" });
      loadHistory();
    });
  });
}

/* Wire Up DOM Events */
async function init() {
  const statusRes = await fetch("/api/status");
  const status = await statusRes.json();
  state.allCards = status.cards;
  status.cards.forEach((c) => {
    state.cardMap[c.code] = c;
  });

  updateDetectorBadge(status.detector);
  buildDeckGrid();
  renderTableAndDeck();
  renderProbabilities();
  drawVisionOverlay();
  loadHistory();

  // Table card slots click (remove card if occupied, or focus slot if empty)
  document.querySelectorAll(".card-slot").forEach((el) => {
    el.addEventListener("click", () => {
      const zone = el.dataset.zone;
      const idx = Number(el.dataset.index);
      const current = zone === "hole" ? state.holeSlots[idx] : state.boardSlots[idx];
      if (current) {
        if (zone === "hole") state.holeSlots[idx] = null;
        else state.boardSlots[idx] = null;
      }
      state.targetSlot = { zone, index: idx };
      refreshAnalysis();
    });
  });

  // Topbar actions
  document.getElementById("dealCardBtn").addEventListener("click", async () => {
    const res = await apiPost("/api/poker/deal-random", {
      hole_cards: activeHoleCodes(),
      board_cards: activeBoardCodes(),
      mode: "card",
      num_opponents: state.numOpponents,
    });
    setCardsOnTable(
      res.hole_cards.map((c) => c.code),
      res.board_cards.map((c) => c.code),
      "random"
    );
  });

  document.getElementById("dealStreetBtn").addEventListener("click", async () => {
    const res = await apiPost("/api/poker/deal-random", {
      hole_cards: activeHoleCodes(),
      board_cards: activeBoardCodes(),
      mode: "street",
      num_opponents: state.numOpponents,
    });
    setCardsOnTable(
      res.hole_cards.map((c) => c.code),
      res.board_cards.map((c) => c.code),
      "random"
    );
  });

  document.getElementById("resetTableBtn").addEventListener("click", () => {
    state.holeSlots = [null, null];
    state.boardSlots = [null, null, null, null, null];
    state.targetSlot = { zone: "hole", index: 0 };
    refreshAnalysis();
  });

  document.getElementById("logHandBtn").addEventListener("click", async () => {
    try {
      const res = await apiPost("/api/history", {
        hole_cards: activeHoleCodes(),
        board_cards: activeBoardCodes(),
        num_opponents: state.numOpponents,
        source: state.lastVisionSource,
      });
      showToast(`Saved Hand #${res.entry.id} to History`);
      loadHistory();
    } catch (err) {
      showToast(err.message);
    }
  });

  document.getElementById("clearHistoryBtn").addEventListener("click", async () => {
    await apiPost("/api/history/clear");
    loadHistory();
    showToast("Cleared hand history");
  });

  // Opponents & card art controls
  document.getElementById("opponentsSlider").addEventListener("input", (e) => {
    state.numOpponents = Number(e.target.value);
    document.getElementById("opponentsCountLabel").textContent = String(state.numOpponents);
  });
  document.getElementById("opponentsSlider").addEventListener("change", () => refreshAnalysis());

  document.getElementById("retroSpritesToggle").addEventListener("change", (e) => {
    state.retroSprites = e.target.checked;
    renderTableAndDeck();
  });

  document.getElementById("strengthModeSelect").addEventListener("change", (e) => {
    state.strengthMode = e.target.value;
    if (state.lastAnalysis) {
      renderHandStrengthHUD(state.lastAnalysis);
    }
  });

  // Probability display options
  document.querySelectorAll("#probScopeGroup .seg-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("#probScopeGroup .seg-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      state.probScope = btn.dataset.scope;
      renderProbabilities();
    });
  });

  document.getElementById("probFormatSelect").addEventListener("change", (e) => {
    state.probFormat = e.target.value;
    renderProbabilities();
  });
  document.getElementById("probDecimalsSelect").addEventListener("change", (e) => {
    state.probDecimals = Number(e.target.value);
    renderProbabilities();
  });
  document.getElementById("hideProbsToggle").addEventListener("change", (e) => {
    state.hideProbs = e.target.checked;
    renderProbabilities();
  });

  // Vision Tabs
  document.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
      document.querySelectorAll(".vtab-pane").forEach((p) => p.classList.remove("active"));
      btn.classList.add("active");
      document.getElementById(`vtab-${btn.dataset.vtab}`).classList.add("active");
      if (btn.dataset.vtab !== "webcam") stopWebcam();
    });
  });

  // Demo synthetic scenes & Repo sample scene_2c.png
  document.querySelectorAll(".demo-scene-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        const res = await apiPost("/api/vision/demo-scene", {
          street: btn.dataset.street,
          split_y: state.splitY,
          num_opponents: state.numOpponents,
        });
        loadImageIntoVisionCanvas(res.image_data_url, res);
      } catch (err) {
        showToast(err.message);
      }
    });
  });

  async function runRepoSample(sampleName, label) {
    try {
      const res = await apiPost("/api/vision/sample", {
        name: sampleName,
        split_y: state.splitY,
      });
      const prevAuto = document.getElementById("autoSyncToggle").checked;
      document.getElementById("autoSyncToggle").checked = false;
      loadImageIntoVisionCanvas(res.image_data_url, res);
      setTimeout(() => {
        document.getElementById("autoSyncToggle").checked = prevAuto;
      }, 80);
      showToast(`Ran ${res.model_name || res.backend} on ${label}! Click 'Append Card(s)' to add to table.`);
    } catch (err) {
      showToast(err.message);
    }
  }

  document.getElementById("sample2cBtn").addEventListener("click", () => {
    runRepoSample("scene_2c.png", "scene_2c.png");
  });

  document.getElementById("sampleOverlapBtn").addEventListener("click", () => {
    runRepoSample("yolo_corners_sample.png", "yolo_corners_sample.png");
  });

  document.getElementById("reloadModelBtn").addEventListener("click", async () => {
    const res = await apiPost("/api/vision/reload-model");
    updateDetectorBadge(res.detector);
    showToast(`Active detector: ${res.detector.model_name || res.detector.backend}`);
  });

  document.getElementById("visionModelSelect").addEventListener("change", async (e) => {
    try {
      const chosen = e.target.value;
      const res = await apiPost("/api/vision/reload-model", { model_path: chosen });
      updateDetectorBadge(res.detector);
      if (res.detector.last_error) {
        showToast(`Warning: ${res.detector.last_error}`);
      } else {
        showToast(`Switched detector to ${res.detector.model_name || "Built-in Classical CV"}`);
      }
    } catch (err) {
      showToast(err.message);
    }
  });

  // Upload photo dropzone
  const dropzone = document.getElementById("uploadDropzone");
  const fileInput = document.getElementById("imageFileInput");
  dropzone.addEventListener("click", () => fileInput.click());
  dropzone.addEventListener("dragover", (e) => {
    e.preventDefault();
    dropzone.classList.add("dragover");
  });
  dropzone.addEventListener("dragleave", () => dropzone.classList.remove("dragover"));
  dropzone.addEventListener("drop", (e) => {
    e.preventDefault();
    dropzone.classList.remove("dragover");
    if (e.dataTransfer.files[0]) handleUploadedImageFile(e.dataTransfer.files[0]);
  });
  fileInput.addEventListener("change", () => {
    if (fileInput.files[0]) handleUploadedImageFile(fileInput.files[0]);
  });

  async function handleUploadedImageFile(file) {
    const reader = new FileReader();
    reader.onload = async () => {
      try {
        const dataUrl = reader.result;
        const res = await apiPost("/api/vision/detect", {
          image_base64: dataUrl,
          split_y: state.splitY,
          stabilize: false,
          num_opponents: state.numOpponents,
        });
        loadImageIntoVisionCanvas(dataUrl, res);
      } catch (err) {
        showToast(err.message);
      }
    };
    reader.readAsDataURL(file);
  }

  // Split line slider & sync buttons
  document.getElementById("splitYSlider").addEventListener("input", (e) => {
    state.splitY = Number(e.target.value) / 100;
    document.getElementById("splitYLabel").textContent = `${e.target.value}%`;
    remapLocalVisionZones();
  });

  document.getElementById("applyZonesBtn").addEventListener("click", () => {
    const p = state.lastVisionPayload;
    if (p) {
      setCardsOnTable(p.hole_cards || [], p.board_cards || [], "vision");
      showToast("Synced detected zones to poker table");
    }
  });

  document.getElementById("appendCardBtn").addEventListener("click", appendDetectedCardsToTable);
  document.getElementById("startWebcamBtn").addEventListener("click", startWebcam);
  document.getElementById("stopWebcamBtn").addEventListener("click", stopWebcam);
}

window.addEventListener("DOMContentLoaded", init);
