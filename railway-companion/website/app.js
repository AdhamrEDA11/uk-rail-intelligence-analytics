/* Railway Companion — reads the pre-computed DATA object (data.js) and renders the page.
   No server: every recommendation was computed in 02_recommender.ipynb. */
(function () {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const pct = (x, d = 0) => (x * 100).toFixed(d) + "%";
  const fmtNum = (n) => n.toLocaleString("en-GB");
  const pad = (n) => String(n).padStart(2, "0");
  const fmtHour = (h) => {
    const hh = Math.floor(h) % 24, mm = Math.round((h - Math.floor(h)) * 60);
    return `${pad(hh)}:${pad(mm)}`;
  };
  const fmtDur = (min) => {
    const h = Math.floor(min / 60), m = Math.round(min % 60);
    return h ? `${h}h ${pad(m)}m` : `${m} min`;
  };

  const stationsByName = Object.fromEntries(DATA.stations.map((s) => [s.name, s]));
  const stationsById = Object.fromEntries(DATA.stations.map((s) => [s.id, s]));
  const places = DATA.places.map((p, i) => ({ ...p, idx: i }));
  const PAGE = 10;
  const BUFFER = 15;

  const state = { from: "London Kings Cross", to: "York", group: "All", maxDist: 99, sort: "score", shown: PAGE, view: "station",
    arriveTouched: false, flexible: false, layShown: 8 };
  try {
    const saved = JSON.parse(localStorage.getItem("rc-journey") || "null");
    if (saved && stationsByName[saved.from] && stationsByName[saved.to] && saved.from !== saved.to) Object.assign(state, { from: saved.from, to: saved.to });
    if (saved && saved.flexible) state.flexible = true;
  } catch (e) { /* storage unavailable */ }

  /* ---------- Masthead: forecast answers (01_forecasting.ipynb) ---------- */
  const FC = DATA.meta.forecast;
  const money = (n) => "£" + fmtNum(Math.round(n));
  if (FC) {
    const [std, fst] = FC.classes;
    $("forecast").innerHTML = `
      <span class="eyebrow">Network forecast · ${esc(FC.month)}</span>
      <div class="fc-grid">
        <div class="fc-item" title="90% range: ${fmtNum(FC.rides.low)}–${fmtNum(FC.rides.high)}">
          <b>${fmtNum(FC.rides.total)}</b><span>rides · ${fmtNum(FC.rides.per_day)} a day</span></div>
        <div class="fc-item" title="90% range: ${money(FC.revenue.low)}–${money(FC.revenue.high)}">
          <b>${money(FC.revenue.total)}</b><span>revenue · ${money(FC.revenue.per_day)} a day</span></div>
        <div class="fc-item fc-class">
          <div class="fc-split" role="img" aria-label="${esc(std.cls)} ${std.share}%, ${esc(fst.cls)} ${fst.share}%">
            <i style="width:${std.share}%"></i><i style="width:${fst.share}%"></i></div>
          <span class="cls"><span>${esc(std.cls)} <b class="num">${fmtNum(std.tickets)}</b> · ${Math.round(std.share)}%</span>
            <span>${esc(fst.cls)} <b class="num">${fmtNum(fst.tickets)}</b> · ${Math.round(fst.share)}%</span></span>
          <span>tickets by class</span></div>
      </div>`;
  }
  const save = () => { try { localStorage.setItem("rc-journey", JSON.stringify({ from: state.from, to: state.to, flexible: state.flexible })); } catch (e) { /* ignore */ } };
  $("tripCount").textContent = fmtNum(DATA.meta.trips);
  $("period").textContent = DATA.meta.period;

  /* ---------- Journey form ---------- */
  const fromSel = $("from"), toSel = $("to");
  const allNames = DATA.stations.map((s) => s.name).sort((a, b) => a.localeCompare(b));
  const opts = (names) => names.map((n) => `<option>${esc(n)}</option>`).join("");
  fromSel.innerHTML = opts(allNames);

  function fillTo() {
    const dests = allNames.filter((n) => n !== state.from);
    if (state.to === state.from || !stationsByName[state.to]) state.to = stationsByName[state.from].to[0] || dests[0];
    toSel.innerHTML = opts(dests);
    fromSel.value = state.from;
    toSel.value = state.to;
  }

  function suggestArrival(route) {
    if (state.arriveTouched || !route) return;
    const first = route.common_times[0] || "08:00";
    const [h, m] = first.split(":").map(Number);
    const t = (h * 60 + m + route.duration) % 1440;
    $("arrive").value = `${pad(Math.floor(t / 60))}:${pad(t % 60)}`;
  }

  fromSel.addEventListener("change", () => { state.from = fromSel.value; state.arriveTouched = false; fillTo(); onJourneyChange(); });
  toSel.addEventListener("change", () => { state.to = toSel.value; state.arriveTouched = false; onJourneyChange(); });
  $("arrive").addEventListener("input", () => { state.arriveTouched = true; renderLayover(); });
  $("spare").addEventListener("change", renderLayover);
  $("journey").addEventListener("submit", (e) => e.preventDefault());

  /* ---------- Trip advice (departure board) ---------- */
  /* ---------- Route estimator (Linear Regression from the notebook) ---------- */
  const EST = DATA.meta.estimator;
  function haversineKm(a, b) {
    const rad = (d) => (d * Math.PI) / 180;
    const dLat = rad(b.lat - a.lat), dLon = rad(b.lon - a.lon);
    const h = Math.sin(dLat / 2) ** 2 + Math.cos(rad(a.lat)) * Math.cos(rad(b.lat)) * Math.sin(dLon / 2) ** 2;
    return 6371 * 2 * Math.asin(Math.sqrt(h));
  }
  // Network averages, weighted by number of trips: used where a route has no real data
  const NET = (() => {
    let n = 0, on = 0, del = 0, can = 0, ref = 0, delayN = 0, delaySum = 0;
    Object.values(DATA.routes).forEach((r) => {
      n += r.trips; on += r.on_time * r.trips; del += r.delayed * r.trips; can += r.cancelled * r.trips; ref += r.refund_rate * r.trips;
      if (r.avg_delay != null) { delayN += r.delayed * r.trips; delaySum += r.avg_delay * r.delayed * r.trips; }
    });
    return { on_time: on / n, delayed: del / n, cancelled: can / n, refund_rate: ref / n, avg_delay: delaySum / delayN };
  })();

  function estimateRoute(a, b) {
    const km = haversineKm(a, b);
    const duration = Math.max(10, Math.round((EST.duration.a + EST.duration.b * km) / 5) * 5);
    const advance = Math.max(1, EST.advance.a + EST.advance.b * km);
    return {
      km, trips: 0, limited: false, duration,
      on_time: NET.on_time, delayed: NET.delayed, cancelled: NET.cancelled,
      avg_delay: NET.avg_delay, refund_rate: NET.refund_rate, top_reason: null,
      prices: EST.ratios.map((r) => ({ type: r.type, cls: r.cls, median: Math.max(1, Math.round(advance * r.ratio)), n: null })),
      booking: null, top_times: [], days: [], best_day: null, common_times: [], railcard_saving: null,
    };
  }

  function renderAdvice(route, mode) {
    const reversed = mode === "reverse", estimated = mode === "estimated";
    const net = DATA.meta.overall_on_time;
    const diff = (route.on_time - net) * 100;
    const diffTxt = Math.abs(diff) < 0.5 ? "same as network average" : `${diff > 0 ? "+" : "−"}${Math.abs(diff).toFixed(1)} pts vs network ${pct(net)}`;
    const cheapest = route.prices[0];

    const stats = estimated ? [
      ["Journey time", `~${fmtDur(route.duration)}`, `estimated · ±${Math.round(EST.mae.duration)} min typical error`],
      ["On time", pct(route.on_time, 1), "network average"],
      ["When late", `${Math.round(route.avg_delay)} min`, `network average · ${pct(route.cancelled, 1)} cancelled`],
      ["Distance", `${Math.round(route.km)} km`, "straight line between stations"],
    ] : [
      ["Journey time", fmtDur(route.duration), "scheduled, median"],
      ["On time", pct(route.on_time, 1), diffTxt, diff >= 0.5 ? "up" : diff <= -0.5 ? "down" : ""],
      ["When late", route.avg_delay != null ? `${Math.round(route.avg_delay)} min` : "—", `${pct(route.delayed, 1)} delayed · ${pct(route.cancelled, 1)} cancelled`],
      ["Main cause", route.top_reason || "None recorded", `${pct(route.refund_rate, 1)} asked for a refund`],
    ];

    const fares = route.prices.length
      ? `<table class="fares"><tbody>${route.prices.map((p, i) => `
          <tr class="${i === 0 ? "best" : ""}"><td>${esc(p.type)} · ${esc(p.cls)}</td><td class="n">${p.n == null ? "estimate" : fmtNum(p.n) + " sold"}</td><td>£${p.median.toFixed(0)}</td></tr>`).join("")}
        </tbody></table>`
      : `<p class="rc-note">Not enough tickets on this route to show fares.</p>`;
    const rc = route.railcard_saving != null && route.railcard_saving > 0
      ? `<p class="rc-note">Railcard holders paid <b>${pct(route.railcard_saving)}</b> less on average on this route.</p>` : "";

    /* Best time to book: route data, else network */
    const WINDOWS = ["Same day", "1–2 days", "3–7 days", "8–14 days", "15+ days"];
    const ownBooking = route.booking && route.booking.saving != null;
    const bk = ownBooking ? route.booking : DATA.meta.booking;
    const byWin = Object.fromEntries(bk.windows.map((w) => [w.window, w]));
    const maxP = Math.max(...bk.windows.map((w) => w.price));
    const sameP = (bk.windows.find((w) => w.window === "Same day") || {}).price;
    const label = (v) => ownBooking || !sameP ? `£${v.price.toFixed(0)}` : `${Math.round((v.price / sameP) * 100)}%`;
    const bookBars = WINDOWS.map((w) => {
      const v = byWin[w];
      if (!v) return `<div class="bbar none" title="Fewer than 5 tickets"><em>—</em><i></i><span>${w}</span></div>`;
      return `<div class="bbar ${w === bk.best ? "best" : ""}" title="${w}: median £${v.price} across ${v.n} Standard tickets">
        <em>${label(v)}</em><i style="height:${Math.max(4, (v.price / maxP) * 100)}%"></i><span>${w}</span></div>`;
    }).join("");
    const same = byWin["Same day"], bestW = byWin[bk.best];
    const laterSame = bestW && bk.windows.filter((w) => w.window !== "Same day" && w.window !== bk.best).every((w) => w.price >= bestW.price);
    const bookLine = same && bestW && !ownBooking
      ? `<p class="best-line">Across the whole network, booking <b>at least 1 day ahead</b> cost <b>${pct(bk.saving)} less</b> than buying on the day (bars show price as % of same-day). This route has too few tickets to compare on its own.</p>`
      : same && bestW
      ? `<p class="best-line">Book <b>${bk.best === "1–2 days" ? "at least 1 day ahead" : bk.best + " ahead"}</b>: about <b>£${bestW.price.toFixed(0)}</b> instead of £${same.price.toFixed(0)} on the day, <b>${pct(bk.saving)} less</b>${laterSame ? ". Booking earlier than that didn't lower the price further." : "."}</p>`
      : `<p class="best-line">Not enough tickets to compare booking windows.</p>`;

    /* Top 3 departure times */
    const tt = route.top_times || [];
    const timesHtml = estimated
      ? `<p class="best-line">Departure times need real trips on this route, so none are ranked for estimates.</p>`
      : tt.length ? `<ol class="toptimes">${tt.map((t, i) => `
          <li><span class="r">${i + 1}</span><span class="t">${t.time}</span>
            <span class="d">${pct(t.on_time)} on time · ${fmtNum(t.n)} trips</span><span class="p">£${t.price.toFixed(0)}</span></li>`).join("")}</ol>
          <p class="best-line">Ranked by on-time rate and median Standard fare.${tt.length < 3 ? ` Only ${tt.length} departure time${tt.length === 1 ? " has" : "s have"} 5+ trips.` : ""}${reversed ? " Times are for the opposite direction." : ""}</p>`
      : `<p class="best-line">No departure time has 5+ trips yet, so none is ranked.</p>`;

    /* Best day: only when the day is flexible */
    const days = route.days || [];
    const DAY_ORDER = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
    let dayHtml;
    if (!state.flexible) {
      dayHtml = `<button type="button" class="flex-btn" id="flexBtn">My travel day is flexible → show the best day to go</button>`;
    } else if (estimated || !route.best_day) {
      dayHtml = `<p class="best-line">${estimated ? "Weekday patterns need real trips on this route." : "Not enough trips per weekday on this route to rank days."}</p>
        <button type="button" class="linkbtn small" id="flexOff">Hide</button>`;
    } else {
      const byDay = Object.fromEntries(days.map((d) => [d.day, d]));
      const b = byDay[route.best_day];
      dayHtml = `<div class="days">${DAY_ORDER.map((d) => {
          const v = byDay[d];
          return v ? `<div class="day ${d === route.best_day ? "best" : ""}" title="${d}: ${pct(v.on_time, 1)} on time, £${v.price} median, ${v.n} trips">
              <b>${d.slice(0, 3)}</b><span>${pct(v.on_time)}</span><span>£${v.price.toFixed(0)}</span></div>`
            : `<div class="day none" title="${d}: fewer than 10 trips"><b>${d.slice(0, 3)}</b><span>—</span><span>—</span></div>`;
        }).join("")}</div>
        <p class="best-line">Best day: <b>${route.best_day}</b>, ${pct(b.on_time, 1)} on time with a £${b.price.toFixed(0)} median fare.${reversed ? " Opposite direction data." : ""}</p>
        <button type="button" class="linkbtn small" id="flexOff">Hide</button>`;
    }

    $("board").innerHTML = `
      <div class="board-top">
        <div class="board-route">${esc(state.from)}<span class="arrow">→</span>${esc(state.to)}</div>
        ${estimated ? `<span class="tag limited">Estimated</span>`
          : `${reversed ? `<span class="tag limited">Opposite direction data</span>` : ""}
             ${route.limited ? `<span class="tag limited">Limited data · ${route.trips} trips</span>` : `<span class="tag ok">${fmtNum(route.trips)} trips</span>`}`}
      </div>
      ${reversed ? `<p class="best-line" style="margin:0 0 18px">No tickets from ${esc(state.from)} to ${esc(state.to)} in the data. These figures are from the <b>${esc(state.to)} → ${esc(state.from)}</b> direction and may differ.</p>` : ""}
      ${estimated ? `<p class="best-line" style="margin:0 0 18px">No trips between these stations in the data. Journey time and fares are <b>estimated by a regression model</b> trained on the 64 real routes, using the ${Math.round(route.km)} km between stations. Punctuality is the network average.</p>` : ""}
      <div class="board-grid">
        ${stats.map(([k, v, s, cls]) => `<div class="stat"><span class="k">${k}</span><span class="v">${esc(v)}</span><span class="s ${cls || ""}">${esc(s)}</span></div>`).join("")}
      </div>
      <div class="board-split">
        <div>
          <h3>Best time to book</h3>
          <div class="book-chart">${bookBars}</div>
          ${bookLine}
        </div>
        <div>
          <h3>Top 3 departure times</h3>
          ${timesHtml}
        </div>
      </div>
      <div class="board-split">
        <div>
          <h3>${estimated ? `Fares · estimated (±£${Math.round(EST.mae.price)} on Advance)` : "Fares · median paid"}</h3>
          ${fares}${rc}
        </div>
        <div>
          <h3>Best day of the week</h3>
          ${dayHtml}
        </div>
      </div>`;
    $("adviceSub").textContent = cheapest
      ? `Cheapest common fare: ${cheapest.type} ${cheapest.cls}, around £${cheapest.median.toFixed(0)}${reversed ? " (opposite direction)" : estimated ? " (estimated)" : ""}.`
      : "Based on recorded journeys on this route.";
  }

  /* ---------- Things to do ---------- */
  function hoursText(p) {
    if (p.open_24h) return "Open 24 hours";
    if (p.open_h != null) return p.close_h != null ? `${fmtHour(p.open_h)}–${fmtHour(p.close_h)}` : `Opens ${fmtHour(p.open_h)}`;
    return "Hours not listed";
  }
  function destPlaces() {
    const st = stationsByName[state.to];
    return places.filter((p) => p.location_id === st.id);
  }
  function filteredPlaces() {
    let list = destPlaces().filter((p) => (state.group === "All" || p.group === state.group) && p.distance_km <= state.maxDist);
    const sorters = {
      score: (a, b) => b.score - a.score,
      rating: (a, b) => b.rating - a.rating || b.reviews_count - a.reviews_count,
      distance: (a, b) => a.distance_km - b.distance_km,
    };
    return list.sort(sorters[state.sort]);
  }

  function renderGroups() {
    const list = destPlaces();
    const counts = {};
    list.forEach((p) => { counts[p.group] = (counts[p.group] || 0) + 1; });
    const groups = DATA.meta.groups.filter((g) => counts[g]);
    if (state.group !== "All" && !counts[state.group]) state.group = "All";
    $("groups").innerHTML = [["All", list.length], ...groups.map((g) => [g, counts[g]])]
      .map(([g, c]) => `<button type="button" class="chip" data-group="${esc(g)}" aria-pressed="${state.group === g}">${esc(g)}<span class="c">${c}</span></button>`).join("");
  }
  $("groups").addEventListener("click", (e) => {
    const b = e.target.closest("[data-group]");
    if (!b) return;
    state.group = b.dataset.group; state.shown = PAGE;
    renderGroups(); renderPlaces();
  });
  $("maxDist").addEventListener("change", (e) => { state.maxDist = +e.target.value; state.shown = PAGE; renderPlaces(); });
  $("sort").addEventListener("change", (e) => { state.sort = e.target.value; renderPlaces(); });
  $("more").addEventListener("click", () => { state.shown += PAGE; renderPlaces(); });

  function renderPlaces() {
    const list = filteredPlaces();
    const shown = list.slice(0, state.shown);
    $("exploreTitle").textContent = `Things to do near ${state.to}`;
    $("count").textContent = `${list.length} place${list.length === 1 ? "" : "s"}`;
    $("places").innerHTML = shown.length ? shown.map((p, i) => `
      <li class="place" data-idx="${p.idx}">
        <span class="rank">${i + 1}</span>
        <div style="min-width:0">
          <h3>${esc(p.place_name)}</h3>
          <div class="meta">
            <span class="pill">${esc(p.group)}</span>
            <span><span class="star">★ ${p.rating.toFixed(1)}</span> <span class="num">(${fmtNum(p.reviews_count)})</span></span>
            <span class="num">${p.distance_km.toFixed(2)} km · ${Math.round(p.walk_min)} min walk</span>
            <span>${hoursText(p)}</span>
          </div>
          ${p.summary ? `<p class="summary">${esc(p.summary)}</p>` : ""}
        </div>
        <div class="place-foot">
          <span class="match" title="Compared with the best place near this station (= 100)">Match <span class="track"><i style="width:${p.match}%"></i></span><span class="num">${p.match}</span></span>
          ${p.similar.length ? `<button type="button" class="linkbtn" data-similar="${p.idx}">Similar places elsewhere</button>` : ""}
          <a class="linkbtn" href="${esc(p.directions_url)}" target="_blank" rel="noopener">Directions from station ↗</a>
        </div>
      </li>`).join("")
      : `<li class="empty">Nothing matches these filters. Try a wider distance or another type.</li>`;
    const left = list.length - shown.length;
    $("more").hidden = left <= 0;
    $("more").textContent = `Show ${Math.min(PAGE, left)} more of ${left}`;
    drawPlaceMarkers(shown);
  }

  $("layMore").addEventListener("click", () => { state.layShown += 8; renderLayover(); });

  /* ---------- Layover planner ---------- */
  function planVisit(p, arriveH, spare) {
    const walk = Math.round(p.walk_min);
    let wait = 0, note = null, ok = true;
    const atDoor = arriveH + walk / 60;
    if (!p.open_24h && p.open_h != null && p.open_h > atDoor) {
      wait = Math.round((p.open_h - atDoor) * 60);
      note = { cls: "warn", text: `Opens ${fmtHour(p.open_h)}, ${wait} min wait` };
    }
    const total = walk * 2 + wait + p.visit_min + BUFFER;
    if (!p.open_24h && p.close_h != null) {
      const close = p.close_h < 5 ? p.close_h + 24 : p.close_h;
      const leave = atDoor + (wait + p.visit_min) / 60;
      if (leave > close) ok = false;
    }
    if (!note) note = p.open_24h ? { cls: "good", text: "Open 24 hours" }
      : p.open_h != null ? { cls: "good", text: `Open from ${fmtHour(p.open_h)}` }
      : { cls: "warn", text: "Hours not listed, check first" };
    return { p, walk, wait, total, ok: ok && total <= spare, note };
  }

  function renderLayover() {
    const spare = +$("spare").value;
    const [hh, mm] = ($("arrive").value || "10:00").split(":").map(Number);
    const arriveH = hh + mm / 60;
    const all = destPlaces().map((p) => planVisit(p, arriveH, spare));
    const fit = all.filter((v) => v.ok).sort((a, b) => b.p.score - a.p.score);
    $("laySub").textContent = `Arriving at ${state.to} around ${fmtHour(arriveH)} with ${fmtDur(spare)} before your next train.`;
    $("laySummary").innerHTML = `<b class="num">${fit.length} of ${all.length}</b><span>places fit in your time, best matches first</span>`;
    const left = fit.length - state.layShown;
    $("layMore").hidden = left <= 0;
    $("layMore").textContent = `Show ${Math.min(8, left)} more of ${left}`;
    $("layList").innerHTML = fit.length ? fit.slice(0, state.layShown).map((v) => {
      const seg = (m, cls) => m > 0 ? `<i class="${cls}" style="width:${(m / spare) * 100}%"></i>` : "";
      return `<li class="lay">
        <div class="lay-top"><h3>${esc(v.p.place_name)}</h3><span class="tot">${fmtDur(v.total)}</span></div>
        <div class="timeline" aria-label="Walk ${v.walk} min, wait ${v.wait} min, visit ${v.p.visit_min} min, walk back ${v.walk} min, buffer ${BUFFER} min">
          ${seg(v.walk, "t-walk")}${seg(v.wait, "t-wait")}${seg(v.p.visit_min, "t-visit")}${seg(v.walk, "t-walk")}${seg(BUFFER, "t-buf")}
        </div>
        <div class="lay-meta">
          <span class="num">${v.walk} min each way</span><span>~${v.p.visit_min} min visit</span>
          <span>★ ${v.p.rating.toFixed(1)}</span><span class="flag ${v.note.cls}">${esc(v.note.text)}</span>
          <a class="linkbtn" href="${esc(v.p.directions_url)}" target="_blank" rel="noopener">Directions ↗</a>
        </div>
      </li>`;
    }).join("") : `<li class="empty" style="grid-column:1/-1">Nothing fits in ${fmtDur(spare)}. Pick more time to spare.</li>`;
  }

  /* ---------- Similar places drawer ---------- */
  function openSimilar(idx) {
    const p = places[idx];
    $("drawer").innerHTML = `
      <div class="drawer-head">
        <div><span class="eyebrow">Similar to</span><h2 id="drawerTitle">${esc(p.place_name)}</h2></div>
        <button type="button" class="close" id="closeDrawer" aria-label="Close">×</button>
      </div>
      <p>Places at other stations with the closest name, type and description (TF-IDF + cosine similarity).</p>
      ${p.similar.map((j) => {
        const q = places[j], st = stationsById[q.location_id];
        const canGo = st.name !== state.from;
        return `<div class="sim">
          <span class="eyebrow">${esc(st.name)}</span>
          <h3>${esc(q.place_name)}</h3>
          <div class="meta"><span class="pill">${esc(q.group)}</span><span>★ ${q.rating.toFixed(1)}</span><span class="num">${q.distance_km.toFixed(2)} km from station</span></div>
          ${canGo ? `<button type="button" class="linkbtn go" data-go="${esc(st.name)}">Plan ${esc(state.from)} → ${esc(st.name)}</button>`
                  : `<span class="nogo">This is your departure station.</span>`}
        </div>`;
      }).join("")}`;
    $("drawer").hidden = false; $("drawerBg").hidden = false;
    $("closeDrawer").focus();
  }
  function closeDrawer() { $("drawer").hidden = true; $("drawerBg").hidden = true; }
  $("places").addEventListener("click", (e) => {
    const b = e.target.closest("[data-similar]");
    if (b) openSimilar(+b.dataset.similar);
  });
  $("drawerBg").addEventListener("click", closeDrawer);
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeDrawer(); });
  $("drawer").addEventListener("click", (e) => {
    if (e.target.id === "closeDrawer") return closeDrawer();
    const go = e.target.closest("[data-go]");
    if (go) {
      state.to = go.dataset.go; state.arriveTouched = false; closeDrawer(); fillTo(); onJourneyChange();
      $("advice").scrollIntoView({ behavior: "smooth" });
    }
  });

  /* ---------- Map (Leaflet) ---------- */
  const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  let map = null, outlineLayer, networkLayer, focusLayer, placeLayer;
  const hasCoords = places.some((p) => p.lat != null);

  function initMap() {
    if (typeof L === "undefined") {
      $("map").innerHTML = `<div class="empty" style="margin:16px">The map library didn't load. Check your connection.</div>`;
      return;
    }
    map = L.map("map", { zoomControl: true, scrollWheelZoom: false, attributionControl: true });
    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 18, attribution: "© OpenStreetMap contributors", opacity: 0.9,
    }).addTo(map);
    map.createPane("outline"); map.getPane("outline").style.zIndex = 150;
    outlineLayer = L.layerGroup().addTo(map);
    networkLayer = L.layerGroup().addTo(map);
    focusLayer = L.layerGroup().addTo(map);
    placeLayer = L.layerGroup().addTo(map);
    drawOutline();
  }
  function drawOutline() {
    if (!map || typeof UK_OUTLINE === "undefined") return;
    outlineLayer.clearLayers();
    L.geoJSON(UK_OUTLINE, { pane: "outline", interactive: false, style: { color: css("--line"), weight: 1, fillColor: css("--map-land"), fillOpacity: 1 } }).addTo(outlineLayer);
  }

  function drawJourney() {
    if (!map) return;
    networkLayer.clearLayers(); focusLayer.clearLayers();
    const a = stationsByName[state.from], b = stationsByName[state.to];
    DATA.stations.forEach((s) => {
      if (s === a || s === b) return;
      L.circleMarker([s.lat, s.lon], { radius: 3, color: css("--muted"), weight: 1, fillColor: css("--surface"), fillOpacity: 1 })
        .bindTooltip(s.name).addTo(networkLayer);
    });
    L.polyline([[a.lat, a.lon], [b.lat, b.lon]], { color: css("--accent"), weight: 3, dashArray: "6 6" }).addTo(focusLayer);
    [500, 1000, 2000].forEach((r) => {
      L.circle([b.lat, b.lon], { radius: r, color: css("--accent"), weight: 1, opacity: 0.6, fillOpacity: r === 500 ? 0.08 : 0.03, fillColor: css("--accent"), interactive: false }).addTo(focusLayer);
      const lat = b.lat + r / 111320;
      L.tooltip({ permanent: true, direction: "center", className: "ring-label" }).setLatLng([lat, b.lon]).setContent(r < 1000 ? `${r} m` : `${r / 1000} km`).addTo(focusLayer);
    });
    [[a, false], [b, true]].forEach(([s, isDest]) => {
      L.circleMarker([s.lat, s.lon], { radius: isDest ? 8 : 6, color: css("--surface"), weight: 2, fillColor: isDest ? css("--accent") : css("--ink"), fillOpacity: 1 })
        .bindTooltip(s.name, { permanent: true, direction: "right", offset: [8, 0], className: "st-label" }).addTo(focusLayer);
    });
    $("legend").innerHTML = `<span><i style="background:${css("--ink")}"></i>From</span><span><i style="background:${css("--accent")}"></i>To</span>` +
      (hasCoords ? `<span><i style="background:${css("--warn")}"></i>Places</span>` : `<span>Rings: 500 m · 1 km · 2 km</span>`);
    setView(state.view);
  }

  function drawPlaceMarkers(list) {
    if (!map) return;
    placeLayer.clearLayers();
    list.forEach((p, i) => {
      if (p.lat == null) return;
      L.circleMarker([p.lat, p.lon], { radius: 6, color: css("--surface"), weight: 1.5, fillColor: css("--warn"), fillOpacity: 0.95 })
        .bindTooltip(`${i + 1}. ${p.place_name}`).addTo(placeLayer);
    });
  }

  function setView(view) {
    state.view = view;
    $("viewStation").setAttribute("aria-pressed", view === "station");
    $("viewRoute").setAttribute("aria-pressed", view === "route");
    if (!map) return;
    const a = stationsByName[state.from], b = stationsByName[state.to];
    if (view === "route") map.fitBounds(L.latLngBounds([[a.lat, a.lon], [b.lat, b.lon]]), { padding: [50, 50], maxZoom: 9 });
    else map.setView([b.lat, b.lon], 13);
  }
  $("viewStation").addEventListener("click", () => setView("station"));
  $("viewRoute").addEventListener("click", () => setView("route"));

  // Re-colour the map when the theme changes
  const mq = window.matchMedia("(prefers-color-scheme: dark)");
  const recolour = () => { drawOutline(); drawJourney(); renderPlaces(); };
  if (mq.addEventListener) mq.addEventListener("change", recolour);
  new MutationObserver(recolour).observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });

  /* ---------- Wire up ---------- */
  let currentRoute = null, currentMode = null;
  $("board").addEventListener("click", (e) => {
    if (e.target.id === "flexBtn") state.flexible = true;
    else if (e.target.id === "flexOff") state.flexible = false;
    else return;
    save(); renderAdvice(currentRoute, currentMode);
  });
  function onJourneyChange() {
    const direct = DATA.routes[`${state.from}|${state.to}`];
    const reverse = DATA.routes[`${state.to}|${state.from}`];
    const mode = direct ? "real" : reverse ? "reverse" : "estimated";
    const route = direct || reverse || estimateRoute(stationsByName[state.from], stationsByName[state.to]);
    currentRoute = route; currentMode = mode;
    save();
    state.shown = PAGE; state.layShown = 8;
    suggestArrival(route);
    renderAdvice(route, mode);
    renderGroups();
    drawJourney();
    renderPlaces();
    renderLayover();
  }

  fillTo();
  initMap();
  onJourneyChange();
})();
