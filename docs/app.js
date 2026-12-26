"use strict";
const $ = id => document.getElementById(id);
const COLOURS = ["#0067a5", "#00805a", "#c94a06"], UNITS = ["MREHA1", "MREHA2", "MREHA3"], SHORT = ["A1", "A2", "A3"];
const MUTE = "#5d636b", GRID = "#e6e3dc", INK = "#1b1d20", DAY = 864e5;
const CAUSE = { pump: "Cooling pump failure", weak_cell: "Weak cell", inverter: "Inverter trip", comms: "Lost communications", none: "Nothing, it is healthy" };
const utc = s => Date.parse(s.length > 10 ? s + "Z" : s + "T00:00:00Z");
const dayText = ms => new Date(ms).toLocaleDateString("en-AU", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
const get = async f => { const r = await fetch(f); if (!r.ok) throw Error(f + " " + r.status); return r; };
const redraws = [];

function pen(id) {
  const c = $(id), h = +c.getAttribute("height"), w = c.clientWidth, k = devicePixelRatio || 1;
  c.style.height = h + "px"; c.width = w * k; c.height = h * k;
  const g = c.getContext("2d"); g.scale(k, k); g.font = "12px system-ui,sans-serif"; g.lineJoin = "round";
  return { g, w, h };
}
function axes(g, box, y0, y1, ticks, label = v => v) {
  const Y = v => box.b - (v - y0) / (y1 - y0) * (box.b - box.t);
  g.textAlign = "right"; g.textBaseline = "middle"; g.lineWidth = 1;
  for (const v of ticks) { g.strokeStyle = v === 0 ? "#aaa69c" : GRID; g.beginPath(); g.moveTo(box.l, Y(v)); g.lineTo(box.r, Y(v)); g.stroke(); g.fillStyle = MUTE; g.fillText(label(v), box.l - 6, Y(v)); }
  return Y;
}
function line(g, pts, colour, width = 2, dash = []) {
  g.strokeStyle = colour; g.lineWidth = width; g.setLineDash(dash); g.beginPath(); let on = false;
  for (const [x, y] of pts) { if (y === null) { on = false; continue; } on ? g.lineTo(x, y) : g.moveTo(x, y); on = true; }
  g.stroke(); g.setLineDash([]);
}
function niceTicks(a, b, n = 4) {
  const raw = (b - a) / n, p = 10 ** Math.floor(Math.log10(raw)), s = [1, 2, 5, 10].map(m => m * p).find(m => m >= raw), out = [];
  for (let v = Math.ceil(a / s) * s; v <= b + 1e-9; v += s) out.push(+v.toFixed(6)); return out;
}

/* ---------- 1. Replay ---------- */
function replay(data) {
  const U = UNITS.map(u => data.units[u]), [a, b, c] = U;
  const rest = u => (u.days_to_full - u.pause.days).toFixed(1);
  $("answer").innerHTML = `<b>${c.days_to_full < a.days_to_full ? "Yes" : "No"}, not by the calendar.</b> The third battery took ${c.days_to_full} days from first output to full power, the first took ${a.days_to_full} and the second ${b.days_to_full}. But ${c.pause.days} of the third battery's days were one single pause. Leave out each battery's longest pause and the third took ${rest(c)} days against ${rest(a)} for the first.`;
  let mode = "calendar", pos = 1, timer = 0;
  const start = utc("2025-08-08"), stop = utc("2025-11-24"), first = U.map(u => Math.floor(utc(u.first) / DAY) * DAY);
  const days = U.map(u => u.daily.map(d => [utc(d[0]), d[3]]));
  function draw() {
    const { g, w, h } = pen("c-replay"), box = { l: 40, r: w - 12 }, span = mode === "calendar" ? stop - start : 90 * DAY, now = pos * span;
    const X = t => box.l + t / span * (box.r - box.l), rowH = (h - 28) / 3;
    U.forEach((u, i) => {
      const zero = mode === "calendar" ? start : first[i]; box.t = 24 + i * rowH; box.b = (i + 1) * rowH - 2;
      const Y = axes(g, box, 0, 210, [0, 100, 200]), bw = Math.max(1, DAY / span * (box.r - box.l) - 1);
      g.textAlign = "left"; g.fillStyle = COLOURS[i]; g.font = "bold 13px system-ui"; g.fillText(`Battery ${SHORT[i]}`, box.l, box.t - 12); g.font = "12px system-ui,sans-serif";
      let best = 0; const pts = [];
      for (const [t, held] of days[i]) {
        const x = t - zero; if (x < 0 || x > now || x >= span) continue;
        best = Math.max(best, held); g.globalAlpha = .38; g.fillStyle = COLOURS[i]; g.fillRect(X(x), Y(held), bw, box.b - Y(held)); g.globalAlpha = 1;
        pts.push([X(x), Y(best)], [Math.min(X(x) + bw + 1, box.r), Y(best)]);
      }
      line(g, pts, COLOURS[i], 2.5);
      const f = utc(u.full) - zero;
      if (f <= now) { line(g, [[X(f), box.t], [X(f), box.b]], INK, 1, [3, 3]); g.fillStyle = INK; const right = X(f) > box.r - 150; g.textAlign = right ? "right" : "left"; g.fillText(`Full power, day ${u.days_to_full}`, X(f) + (right ? -5 : 5), box.t - 12); }
    });
    g.fillStyle = MUTE; g.textAlign = "center"; const n = w < 520 ? 3 : 6;
    for (let k = 0; k <= n; k++) { const t = span * k / n; g.textAlign = k === 0 ? "left" : k === n ? "right" : "center"; g.fillText(mode === "calendar" ? new Date(start + t).toLocaleDateString("en-AU", { day: "numeric", month: "short", timeZone: "UTC" }) : "Day " + Math.round(t / DAY), X(t), h - 10); }
    $("when").textContent = mode === "calendar" ? dayText(start + now) : `Day ${Math.round(now / DAY)} after first output`;
    $("scrub").value = pos * 1000; $("play").textContent = timer ? "Pause" : "Play";
  }
  function stopIt() { clearInterval(timer); timer = 0; }
  $("play").onclick = () => { if (timer) stopIt(); else { if (pos >= 1) pos = 0; timer = setInterval(() => { pos = Math.min(1, pos + .004); if (pos >= 1) stopIt(); draw(); }, 45); } draw(); };
  $("scrub").oninput = e => { stopIt(); pos = e.target.value / 1000; draw(); };
  document.querySelectorAll("[data-mode]").forEach(el => el.onclick = () => { mode = el.dataset.mode; document.querySelectorAll("[data-mode]").forEach(x => { x.classList.toggle("on", x === el); x.setAttribute("aria-pressed", x === el); }); draw(); });
  const shade = [.3, .5, .75, 1];
  $("facts").innerHTML = U.map((u, i) => `<div class="card" style="border-top:4px solid ${COLOURS[i]}"><h3>Battery ${SHORT[i]}</h3><div class="big">${u.days_to_full} days</div><span class="small">first output to full power</span>
<div class="stack" aria-hidden="true">${u.stages.map((s, k) => `<i style="flex:${s.days} 0 0;background:${COLOURS[i]};opacity:${shade[k]}"></i>`).join("")}</div>
<dl><dt>First output</dt><dd>${dayText(utc(u.first))}</dd><dt>Full power</dt><dd>${dayText(utc(u.full))}</dd>${u.stages.map(s => `<dt>${s.stage[0].toUpperCase() + s.stage.slice(1)}</dt><dd>${s.days < .1 ? "under an hour" : s.days + " days"}</dd>`).join("")}
<dt>Longest pause</dt><dd>${u.pause.days} days</dd><dt>Biggest step back</dt><dd>${u.step_back.mw} MW, to ${u.step_back.to_mw}</dd><dt>Days with any output</dt><dd>${u.active_days}</dd></dl></div>`).join("");
  $("replay-note").textContent = `The rule matters for A2. It ran at about 183 MW for weeks before going higher. If full power meant 90% instead of 95%, A2 would have taken ${b.full_if["90"]} days, not ${b.days_to_full}. A1 and A3 would not change.`;
  redraws.push(draw); draw();
}

/* ---------- 2. Response ---------- */
function response(data) {
  const F = data.fast, N = 21600, M = 75; let unit = 2, day = F.length - 1, at = 0, buf = null, asked = 0;
  $("r-day").innerHTML = F.map((d, i) => `<option value="${i}">${dayText(utc(d.day))}</option>`).join("");
  const val = (k, i) => { const v = buf[(unit * 2 + k) * N + i]; return v === -32768 ? null : v / 10; };
  const clock = s => { const t = (s + 4 * 3600) % 86400; return [t / 3600, t / 60 % 60, t % 60].map(x => String(Math.floor(x)).padStart(2, "0")).join(":"); };
  function draw() {
    if (!buf) return;
    { const { g, w, h } = pen("c-day"), box = { l: 44, r: w - 10, t: 10, b: h - 22 }, Y = axes(g, box, -210, 210, [-200, 0, 200]), W = box.r - box.l;
      g.fillStyle = COLOURS[unit];
      for (let p = 0; p < W; p++) { let lo = 1e9, hi = -1e9; for (let i = Math.floor(p / W * N); i < (p + 1) / W * N && i < N; i++) { const v = val(0, i); if (v !== null) { lo = Math.min(lo, v); hi = Math.max(hi, v); } } if (hi > -1e9) g.fillRect(box.l + p, Y(hi), 1, Math.max(1.5, Y(lo) - Y(hi))); }
      const x = box.l + at / N * W; g.strokeStyle = INK; g.lineWidth = 2; g.strokeRect(x - 2, box.t, Math.max(4, M / N * W) + 2, box.b - box.t);
      g.fillStyle = MUTE; [4, 10, 16, 22, 28].forEach((t, k) => { g.textAlign = k ? k === 4 ? "right" : "center" : "left"; g.fillText(["4 am", "10 am", "4 pm", "10 pm", "4 am"][k], box.l + (t - 4) / 24 * W, h - 9); }); }
    const { g, w, h } = pen("c-five"), box = { l: 48, r: w - 12, t: 34, b: h - 24 }; let lo = 1e9, hi = -1e9;
    for (let i = at; i <= at + M && i < N; i++) for (const k of [0, 1]) { const v = val(k, i); if (v !== null) { lo = Math.min(lo, v); hi = Math.max(hi, v); } }
    if (hi - lo < 10) { const m = (hi + lo) / 2; lo = m - 5; hi = m + 5; } const pad = (hi - lo) * .08; lo -= pad; hi += pad;
    const Y = axes(g, box, lo, hi, niceTicks(lo, hi)), X = i => box.l + (i - at) / M * (box.r - box.l), pts = k => Array.from({ length: Math.min(M + 1, N - at) }, (_, j) => { const v = val(k, at + j); return [X(at + j), v === null ? null : Y(v)]; });
    line(g, pts(1), INK, 1.5, [5, 4]); line(g, pts(0), COLOURS[unit], 2.5);
    g.textAlign = "left"; g.fillStyle = COLOURS[unit]; g.fillText("Measured, MW", box.l, 14); g.fillStyle = INK; g.fillText("Dispatch path (dashed)", box.l + 100, 14);
    g.fillStyle = MUTE; for (let k = 0; k <= 5; k++) { g.textAlign = k ? k === 5 ? "right" : "center" : "left"; g.fillText(clock((at + 1 + k * 15) * 4).slice(0, 5), X(at + k * 15), h - 9); }
    $("r-when").textContent = `${clock((at + 1) * 4)} to ${clock((at + 1 + M) * 4)}, market time`;
  }
  const go = i => { at = Math.max(0, Math.min(N - M - 1, Math.round(i))); draw(); };
  async function load(keep) {
    const info = F[day].units[UNITS[unit]], mine = ++asked;
    const all = F.flatMap((d, i) => d.units[UNITS[unit]].drops.map(x => ({ ...x, i }))).sort((a, b) => Math.abs(b.from - b.to) - Math.abs(a.from - a.to));
    $("drops").innerHTML = `<p><b>${all.length || "None"}</b> in ${F.length} days for ${SHORT[unit]}${all.length > 1 ? ", largest first" : ""}.</p>` + all.map((d, k) => `<button data-k="${k}">${dayText(utc(F[d.i].day))}, ${clock(d.s + 4)}: ${d.from} to ${d.to} MW</button>`).join("");
    $("drops").querySelectorAll("button").forEach(el => el.onclick = () => { const d = all[el.dataset.k]; day = d.i; $("r-day").value = day; load(d.s / 4 - 25); $("c-day").scrollIntoView({ block: "center", behavior: "smooth" }); });
    $("r-gap").textContent = `Average gap from the path that day: ${info.gap.toFixed(1)} MW`;
    try { const b = new Int16Array(await (await get(`data/fast/${F[day].day}.bin`)).arrayBuffer()); if (mine === asked) { buf = b; go(keep ?? at); } } catch (e) { $("r-gap").textContent = "This day could not be loaded. Try another."; }
  }
  $("r-unit").onchange = e => { unit = +e.target.value; load(); }; $("r-day").onchange = e => { day = +e.target.value; load(); };
  $("r-prev").onclick = () => go(at - M); $("r-next").onclick = () => go(at + M);
  let drag = false; const pick = e => { const r = $("c-day").getBoundingClientRect(); go((e.clientX - r.left - 44) / (r.width - 54) * N - M / 2); };
  $("c-day").onpointerdown = e => { drag = true; pick(e); }; $("c-day").onpointermove = e => drag && pick(e); addEventListener("pointerup", () => drag = false);
  const REG = [87.8, 87.8, 89.7];
  $("eff").innerHTML = `<dl>${UNITS.map((u, i) => `<dt><b style="color:${COLOURS[i]}">${SHORT[i]}</b></dt><dd><b>${data.units[u].round_trip.overall}</b> back (registered: ${REG[i]})</dd>`).join("")}</dl>`;
  $("eff-note").textContent = "All energy out divided by all energy in, from the month after full power to November 2026, estimated from 5-minute readings. The energy the site uses for cooling and standby may be only partly included. Registered figures come from AEMO's unit table.";
  const big = UNITS.flatMap((u, k) => F.flatMap((d, i) => d.units[u].drops.map(x => ({ ...x, i, k })))).sort((a, b) => Math.abs(b.from - b.to) - Math.abs(a.from - a.to))[0];
  if (big) { day = big.i; at = big.s / 4 - 25; unit = big.k; $("r-unit").value = unit; } $("r-day").value = day; redraws.push(draw); load(at);
}

/* ---------- 3. Break it ---------- */
function breakIt(runs) {
  let run = null, at = 1, timer = 0, done = false, mystery = false, last = -1; const seen = {};
  const col = n => run.columns.indexOf(n), T = m => `${String(Math.floor(m / 60)).padStart(2, "0")}:${String(Math.floor(m % 60)).padStart(2, "0")}`;
  function plot(id, series, unit0, marks) {
    const { g, w, h } = pen(id), box = { l: 44, r: w - 10, t: 24, b: h - 20 }; let lo = 1e9, hi = -1e9;
    for (const s of series) for (const v of s.v) { lo = Math.min(lo, v); hi = Math.max(hi, v); } if (unit0) { lo = Math.min(lo, unit0[0]); hi = Math.max(hi, unit0[1]); }
    const Y = axes(g, box, lo, hi, niceTicks(lo, hi, 3)), X = m => box.l + m / 480 * (box.r - box.l); let tx = box.l;
    for (const s of series) line(g, s.v.map((v, i) => [X(i), Y(v)]), s.c, s.w || 2, s.d);
    g.textAlign = "left"; for (const s of series) if (s.name) { g.fillStyle = s.c; g.fillText(s.name, tx, 11); tx += g.measureText(s.name).width + 14; }
    if (done) for (const [m, c] of marks) if (m !== null && m <= at) line(g, [[X(m), box.t], [X(m), box.b]], c, 1.5, [3, 3]);
    g.fillStyle = MUTE; for (const k of [0, 2, 4, 6, 8]) { g.textAlign = k ? k === 8 ? "right" : "center" : "left"; g.fillText(k + " h", X(k * 60), h - 8); }
  }
  function draw() {
    if (!run) return; const R = run.rows.slice(0, at), c = n => { const k = col(n); return R.map(r => r[k]); }, marks = [[run.truth.kind === "none" ? null : run.truth.start_min, INK], [run.alarm && run.alarm.min, "#c94a06"]];
    plot("c-power", [{ name: "Requested", c: INK, d: [5, 4], w: 1.5, v: c("PowerRequest") }, { name: "Delivered", c: "#0067a5", v: c("PowerActual") }], [-1000, 1000], marks);
    const temp = [{ name: "Cells", c: "#c94a06", v: c("CellTempAvg") }, { name: "Coolant", c: "#0067a5", v: c("CoolantTemp") }]; if (done) temp.push({ name: "Cells if healthy", c: INK, d: [5, 4], w: 1.5, v: c("Expected") });
    plot("c-temp", temp, [20, 30], marks);
    const k0 = col("Cell01"), mids = R.map(r => { const s = r.slice(k0, k0 + 12).sort((a, b) => a - b); return (s[5] + s[6]) / 2; });
    plot("c-cells", Array.from({ length: 12 }, (_, i) => { const hot = done && run.truth.kind === "weak_cell" && i === run.truth.cell - 1; return { c: hot ? "#c94a06" : "#8a9099", w: hot ? 2.5 : 1, name: hot ? `Cell ${i + 1}` : "", v: R.map((r, j) => (r[k0 + i] - mids[j]) * 1000) }; }).sort((a, b) => a.w - b.w), [-20, 20], marks);
    plot("c-soc", [{ c: "#00805a", v: c("ChargeLevel") }], [0, 100], marks);
    const r = R[at - 1], all = r[col("QuietAll")], any = r[col("QuietAny")];
    $("lights").innerHTML = `<span class="${any > 30 ? "off" : ""}"><i></i>${any > 30 ? (all > 30 ? "All senders quiet" : "One sender quiet") + ` for ${any < 120 ? any + " s" : Math.floor(any / 60) + " min"}, charts show its last readings` : "All three senders heard"}</span>`;
    $("b-when").textContent = T(at - 1) + " into the run"; $("b-scrub").value = at; $("b-play").textContent = timer ? "Pause" : "Play";
  }
  const halt = () => { clearInterval(timer); timer = 0; };
  function play() { halt(); if (at >= run.rows.length) at = 1; timer = setInterval(() => { at = Math.min(run.rows.length, at + 2); if (at >= run.rows.length) halt(); draw(); }, 60); draw(); }
  function open(r, m) { run = r; mystery = m; done = !m; at = 1; $("stage").hidden = false; $("verdict").innerHTML = ""; $("guess").hidden = !m; $("b-scrub").max = r.rows.length; if (!m) show(null); play(); }
  function show(guess) {
    done = true; const t = run.truth, right = guess === t.kind, k = run.ticket; $("guess").hidden = true; if (guess) { halt(); at = run.rows.length; }
    const truth = t.kind === "none" ? "Nothing was wrong in this run." : `The truth: ${CAUSE[t.kind].toLowerCase()}, starting at ${T(t.start_min)}` + (t.kind === "weak_cell" ? `, in cell ${t.cell}.` : t.kind === "pump" ? `, losing ${Math.round(t.size * 100)}% of the coolant flow.` : t.kind === "comms" ? `, ${t.nodes.length === 3 ? "all senders" : "one sender (" + t.nodes[0] + ")"}.` : ".");
    const tool = !run.alarm ? (t.kind === "none" ? "The tool stayed quiet, which is right." : "The tool missed it.") : `The tool said: ${CAUSE[run.alarm.cause].toLowerCase()}, at ${T(run.alarm.min)}${run.alarm.cause === t.kind ? ", which is right." : ", which is wrong."}`;
    const plain = run.plain ? `A plain ${run.plain.why} alarm went off at ${T(run.plain.min)}.` : "A plain temperature or voltage alarm never went off.";
    $("verdict").innerHTML = `<div class="ticket">${guess ? `<h3>${right ? "You got it." : "Not this time. You said: " + CAUSE[guess].toLowerCase() + "."}</h3>` : ""}<p>${truth} ${tool} ${plain}</p>` + (k ? `<hr><h3>Repair ticket ${k.number}: ${k.cause}</h3><p class="small">${k.asset}. Raised ${k.raised}.</p><p>${k.why}</p>
<b>Evidence for each cause</b> <span class="small">(1.0 raises a ticket)</span><div class="rank">${k.ranking.map(([n, s]) => `<span>${n}</span><i style="width:${Math.min(100, s / Math.max(1, k.ranking[0][1]) * 100)}%"></i><span>${s.toFixed(2)}</span>`).join("")}</div>
<b>Check first</b><ul>${k.checks.map(x => `<li>${x}</li>`).join("")}</ul><p><b>Likely parts:</b> ${k.parts}</p><p><b>Close when:</b> ${k.closed_when}</p><p><b>Safety:</b> ${k.safety}</p>` : "") + "</div>"; draw();
  }
  $("mystery").onclick = () => { let i; do i = Math.floor(Math.random() * runs.length); while (i === last); last = i; open(runs[i], true); };
  for (const kind of ["pump", "weak_cell", "inverter", "comms"]) { const b = document.createElement("button"); b.textContent = CAUSE[kind]; b.onclick = () => { const mine = runs.filter(r => r.truth.kind === kind); seen[kind] = (seen[kind] ?? -1) + 1; open(mine[seen[kind] % mine.length], false); }; $("picks").append(b); }
  for (const kind in CAUSE) { const b = document.createElement("button"); b.textContent = CAUSE[kind]; b.onclick = () => show(kind); $("guesses").append(b); }
  $("b-play").onclick = () => { timer ? halt() : play(); draw(); }; $("b-scrub").oninput = e => { halt(); at = +e.target.value; draw(); };
  redraws.push(draw);
}

/* ---------- 4. Test ---------- */
function test({ summary: s, runs }) {
  $("t-lead").innerHTML = `The tool met 100 faults and 100 healthy runs it had never seen. It named the right cause first in <b>${s.right_first} of ${s.fault_runs}</b> faults, and raised <b>${s.false_alarms}</b> false ${s.false_alarms === 1 ? "alarm" : "alarms"} in ${s.healthy_runs} healthy runs.`;
  const order = Object.entries(s.by_cause), m = v => v === null ? "none" : v < 1 ? Math.round(v * 60) + " s" : v < 10 ? v + " min" : Math.round(v) + " min";
  $("t-table").innerHTML = `<tr><th>Fault</th><th>Runs</th><th>Right cause</th><th>Typical time to warn</th><th>Plain alarm also fired</th><th>Typical head start</th></tr>` + order.map(([k, v]) => `<tr><td>${CAUSE[k]}</td><td>${v.runs}</td><td>${v.right}</td><td>${m(v.median_delay_min)}</td><td>${v.plain_also_fired} of ${v.right}</td><td>${v.median_lead_min === null ? "no comparison" : m(v.median_lead_min)}</td></tr>`).join("");
  const kind = r => r.truth === "none" ? (r.said ? "false" : "fine") : r.early ? "false" : r.said === r.truth ? "right" : r.said ? "wrong" : "missed";
  const K = { right: ["#0067a5", "Right cause"], fine: ["#b9d3c8", "Healthy, stayed quiet"], missed: ["#1b1d20", "Missed"], wrong: ["#c94a06", "Wrong cause"], false: ["#e0a100", "False alarm"] };
  const say = r => `Run ${r.seed}: ${r.truth === "none" ? "healthy" : CAUSE[r.truth].toLowerCase() + " at minute " + r.start_min}. ` + (r.said ? `Tool said ${CAUSE[r.said].toLowerCase()} at minute ${r.alarm_min}.` : "Tool stayed quiet.");
  runs.forEach(r => { const b = document.createElement("button"), k = kind(r); b.style.background = K[k][0]; b.setAttribute("aria-label", K[k][1] + ". " + say(r)); b.onpointerenter = b.onfocus = b.onclick = () => $("g-info").textContent = say(r); $("grid").append(b); });
  $("g-legend").innerHTML = Object.entries(K).map(([k, [c, n]]) => `<span><i style="background:${c}"></i>${n}: ${runs.filter(r => kind(r) === k).length}</span>`).join("");
  const bad = runs.filter(r => !["right", "fine"].includes(kind(r)));
  const size = r => r.truth === "pump" ? ` It lost only ${Math.round(r.size * 100)}% of coolant flow.` : r.truth === "inverter" ? " The battery was almost empty or full, where the tool ignores missing power because healthy batteries limit themselves there." : r.truth === "weak_cell" ? ` Its extra resistance was ${Math.round(r.size * 100)}%.` : "";
  $("misses").innerHTML = `<h3 style="margin-top:24px">Where it failed</h3>` + (bad.length ? `<ul>${bad.map(r => `<li>${say(r)}${size(r)}</li>`).join("")}</ul>` : "<p>No failures in this set.</p>");
  $("t-note").textContent = `With 100 faults, the true rate could sit anywhere from ${s.right_range[0]}% to ${s.right_range[1]}% (95% range). The plain alarm warns above 35 °C or outside 2.90 to 3.55 V. The head start counts only runs where both warned, so it leaves out faults the plain alarm never saw. The limits were set on separate practice runs and frozen first.`;
}

(async () => {
  try {
    const [d, r, t] = await Promise.all(["data/replay.json", "data/runs.json", "data/blindtest.json"].map(async f => (await get(f)).json()));
    replay(d); response(d); breakIt(r); test(t);
    let w = innerWidth; addEventListener("resize", () => { if (innerWidth !== w) { w = innerWidth; redraws.forEach(f => f()); } });
  } catch (e) { $("answer").textContent = "The recordings could not be loaded. Please refresh the page."; console.error(e); }
})();
