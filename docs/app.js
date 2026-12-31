/* Flight Deal Radar — Dual-mode Frontend (GitHub Pages Static + Local FastAPI Live) */

let DATA = null;
let ENCRYPTED_BLOB = null;
let IS_LOCAL_LIVE = false;
let CURRENT_TYPE = "flight";
let CURRENT_DROP_FILTER = "dropped";
let SELECTED_ROUTE = null;
let SELECTED_DROP_IDX = 0;

let chartLeadBuckets = null;
let chartLeadScatter = null;
let chartDropHistory = null;
let chartRouteTrend = null;

function getTheme() {
  return document.documentElement.getAttribute("data-theme") || "light";
}

function getChartPalette() {
  const isDark = getTheme() === "dark";
  return isDark
    ? {
        axisLabel: "#cbd5e1",
        muted: "#94a3b8",
        axisLine: "#334155",
        splitLine: "rgba(51,65,85,0.45)",
        tooltipBg: "#0f172a",
        tooltipBorder: "#334155",
        tooltipText: "#e2e8f0",
        emerald: "#34d399",
        emeraldArea: "rgba(52,211,153,0.14)",
        sky: "#38bdf8",
        skyArea: "rgba(56,189,248,0.12)",
        skyBar: "rgba(56,189,248,0.4)",
        amber: "#fbbf24",
        purple: "#a78bfa",
      }
    : {
        axisLabel: "#334155",
        muted: "#475569",
        axisLine: "#cbd5e1",
        splitLine: "rgba(148,163,184,0.28)",
        tooltipBg: "#ffffff",
        tooltipBorder: "#cbd5e1",
        tooltipText: "#0f172a",
        emerald: "#059669",
        emeraldArea: "rgba(5,150,105,0.12)",
        sky: "#0284c7",
        skyArea: "rgba(2,132,199,0.10)",
        skyBar: "rgba(2,132,199,0.34)",
        amber: "#d97706",
        purple: "#7c3aed",
      };
}

function applyTheme(theme) {
  const t = theme === "dark" ? "dark" : "light";
  document.documentElement.setAttribute("data-theme", t);
  localStorage.setItem("fdr_theme", t);
  const meta = $("metaThemeColor");
  if (meta) meta.setAttribute("content", t === "dark" ? "#0b1120" : "#ffffff");
  const btn = $("btnToggleTheme");
  if (btn) btn.textContent = t === "dark" ? "☀️ 明亮介面" : "🌙 深色介面";
  const authBtn = $("btnAuthTheme");
  if (authBtn) authBtn.textContent = t === "dark" ? "☀️ 明亮" : "🌙 深色";
  if (DATA) {
    renderLeadBucketChart();
    renderLeadScatterChart();
    const list = getFilteredDrops();
    if (list[SELECTED_DROP_IDX]) renderDropDetail(list[SELECTED_DROP_IDX]);
    const activeRoute = (DATA.route_trends || []).find((r) => r.route === SELECTED_ROUTE);
    if (activeRoute) renderRouteTrendChart(activeRoute);
  }
}

const $ = (id) => document.getElementById(id);
const fmtMoney = (n) => (n == null ? "--" : `$${Number(n).toLocaleString("zh-TW")}`);
const esc = (s) =>
  String(s ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");

function showBanner(msg, type = "info") {
  const el = $("statusBanner");
  el.textContent = msg;
  el.className = `status-banner ${type}`;
  el.style.display = "block";
}
function hideBanner() {
  $("statusBanner").style.display = "none";
}

function b64ToBytes(b64) {
  const bin = atob(b64);
  const bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
  return bytes;
}

async function decryptDashboardBlob(blob, passcode) {
  if (!window.crypto || !window.crypto.subtle) {
    throw new Error("瀏覽器不支援 Web Crypto API（請使用 HTTPS 或現代瀏覽器）");
  }
  const enc = new TextEncoder();
  const keyMaterial = await crypto.subtle.importKey(
    "raw",
    enc.encode(passcode),
    { name: "PBKDF2" },
    false,
    ["deriveKey"]
  );
  const aesKey = await crypto.subtle.deriveKey(
    {
      name: "PBKDF2",
      salt: b64ToBytes(blob.salt),
      iterations: blob.iterations || 120000,
      hash: "SHA-256",
    },
    keyMaterial,
    { name: "AES-GCM", length: 256 },
    false,
    ["decrypt"]
  );
  const decrypted = await crypto.subtle.decrypt(
    { name: "AES-GCM", iv: b64ToBytes(blob.iv) },
    aesKey,
    b64ToBytes(blob.ciphertext)
  );
  const text = new TextDecoder().decode(decrypted);
  return JSON.parse(text);
}

function showAuthGate(errorMsg = "") {
  $("appShell").style.display = "none";
  $("authOverlay").style.display = "flex";
  const errEl = $("authError");
  if (errorMsg) {
    errEl.textContent = errorMsg;
    errEl.style.display = "block";
  } else {
    errEl.style.display = "none";
  }
  setTimeout(() => {
    const inp = $("authInput");
    if (inp) inp.focus();
  }, 50);
}

function unlockAndShowApp(dataObj, showLogout = false) {
  DATA = dataObj;
  $("authOverlay").style.display = "none";
  $("appShell").style.display = "block";
  const logoutBtn = $("btnLogout");
  if (logoutBtn) logoutBtn.style.display = showLogout ? "inline-flex" : "none";
  renderAll();
  setTimeout(() => {
    [chartLeadBuckets, chartLeadScatter, chartDropHistory, chartRouteTrend].forEach((c) => c && c.resize());
  }, 80);
}

async function detectModeAndLoad() {
  try {
    const res = await fetch("/api/status", { cache: "no-store" });
    if (res.ok) {
      const info = await res.json();
      if (info && info.mode === "local_live") {
        IS_LOCAL_LIVE = true;
      }
    }
  } catch (_) {
    IS_LOCAL_LIVE = false;
  }

  const badge = $("modeBadge");
  if (IS_LOCAL_LIVE) {
    badge.textContent = "本機即時控制台";
    badge.classList.add("local");
    $("localActions").style.display = "flex";
  } else {
    badge.textContent = "GitHub Pages 加密報表";
  }

  await loadDashboardData();
}

async function loadDashboardData() {
  try {
    if (IS_LOCAL_LIVE) {
      const res = await fetch("/api/dashboard", { cache: "no-store" });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const obj = await res.json();
      unlockAndShowApp(obj, false);
      return;
    }

    // Cloud mode: load AES-256-GCM encrypted snapshot
    const res = await fetch(`./data/dashboard.enc.json?t=${Date.now()}`, { cache: "no-store" });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    ENCRYPTED_BLOB = await res.json();

    const saved = localStorage.getItem("fdr_passcode") || sessionStorage.getItem("fdr_passcode");
    if (saved) {
      try {
        const obj = await decryptDashboardBlob(ENCRYPTED_BLOB, saved);
        unlockAndShowApp(obj, true);
        return;
      } catch (_) {
        localStorage.removeItem("fdr_passcode");
        sessionStorage.removeItem("fdr_passcode");
        showAuthGate("通行碼已變更或失效，請重新輸入");
        return;
      }
    }
    showAuthGate();
  } catch (err) {
    showAuthGate(`無法載入報表資料：${err.message}`);
  }
}

function renderAll() {
  if (!DATA) return;
  renderHeaderAndKPIs();
  populateFilterOptions();
  renderDealsTable();
  renderDecayTab();
  renderRoutesTab();
  renderSystemTab();
}

function renderHeaderAndKPIs() {
  const ov = DATA.overview || {};
  const ds = DATA.drop_summary || {};

  $("metaDateRange").textContent =
    ov.earliest_post_date && ov.latest_post_date
      ? `${ov.earliest_post_date} ～ ${ov.latest_post_date}`
      : "尚無資料";
  $("metaUpdatedAt").textContent = DATA.generated_at || "--";

  $("kpiFlightCount").textContent = `${(ov.flight_deals_count || 0).toLocaleString()} 筆`;
  $("kpiDealSub").textContent = `涵蓋 ${ov.unique_routes || 0} 條航線｜另有 機+酒 ${ov.package_deals_count || 0} / 跟團 ${ov.tour_deals_count || 0}`;

  if (ov.cheapest_flight) {
    $("kpiCheapest").textContent = fmtMoney(ov.cheapest_flight.price_twd);
    $("kpiCheapestSub").textContent = `${ov.cheapest_flight.route}（${ov.cheapest_flight.airline}・${ov.cheapest_flight.depart_date}）`;
  } else {
    $("kpiCheapest").textContent = "--";
    $("kpiCheapestSub").textContent = "--";
  }

  if (ds.tracked_departures > 0) {
    $("kpiDropRatio").textContent = `${ds.dropped_ratio_pct}%`;
    $("kpiDropCountSub").textContent = `共追蹤 ${ds.tracked_departures} 組同出發日：降價 ${ds.dropped_count} / 持平 ${ds.flat_count} / 漲價 ${ds.rose_count}`;
    $("kpiAvgDrop").textContent = ds.dropped_count > 0 ? `-${ds.avg_drop_pct}%` : "0%";
    $("kpiMaxDropSub").textContent =
      ds.dropped_count > 0
        ? `降價班次平均省 ${fmtMoney(ds.avg_drop_twd)}｜最大降幅 ${fmtMoney(ds.max_drop_twd)} (-${ds.max_drop_pct}%)`
        : "尚未觀察到降價紀錄";
  } else {
    $("kpiDropRatio").textContent = "累積中";
    $("kpiDropCountSub").textContent = "執行安全歷史回抓或累積多日後自動呈現";
    $("kpiAvgDrop").textContent = "--";
    $("kpiMaxDropSub").textContent = "--";
  }
}

function populateSelect(id, values, defaultLabel) {
  const sel = $(id);
  const prev = sel.value;
  sel.innerHTML = `<option value="">${defaultLabel}</option>` +
    values.map((v) => `<option value="${esc(v)}">${esc(v)}</option>`).join("");
  if (values.includes(prev)) sel.value = prev;
}

function populateFilterOptions() {
  const f = DATA.facets || {};
  populateSelect("fOrigin", f.origins || [], "全部出發地");
  populateSelect("fDest", f.destinations || [], "全部目的地");
  populateSelect("fAirline", f.airlines || [], "全部航空");
  populateSelect("fMonth", f.depart_months || [], "全部月份");
  populateSelect("fGroup", f.groups || [], "全部社群");

  // Route selector inside Decay tab
  const decaySel = $("decayRouteSelect");
  const prevDecay = decaySel.value;
  const routes = Object.keys(DATA.route_lead_buckets || {}).sort();
  decaySel.innerHTML =
    `<option value="__ALL__">全航線標準化指數（排除航線價差）</option>` +
    routes.map((r) => `<option value="${esc(r)}">${esc(r)}</option>`).join("");
  if (routes.includes(prevDecay)) decaySel.value = prevDecay;
}

function renderDealsTable() {
  const origin = $("fOrigin").value;
  const dest = $("fDest").value;
  const airline = $("fAirline").value;
  const month = $("fMonth").value;
  const group = $("fGroup").value;
  const maxPrice = parseInt($("fMaxPrice").value, 10);
  const sort = $("fSort").value;
  const q = ($("fQuery").value || "").trim().toLowerCase();

  let list = (DATA.deals || []).filter((d) => {
    if (CURRENT_TYPE !== "all" && d.deal_type !== CURRENT_TYPE) return false;
    if (origin && d.origin !== origin) return false;
    if (dest && d.destination !== dest) return false;
    if (airline && d.airline !== airline) return false;
    if (month && !String(d.depart_date).startsWith(month)) return false;
    if (group && d.group_name !== group) return false;
    if (!Number.isNaN(maxPrice) && maxPrice > 0 && d.price_twd > maxPrice) return false;
    if (q) {
      const hay = `${d.route} ${d.airline} ${d.outbound_flight} ${d.return_flight} ${d.notes} ${d.author} ${d.raw_text}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });

  if (sort === "price_asc") {
    list.sort((a, b) => a.price_twd - b.price_twd || b.post_datetime.localeCompare(a.post_datetime));
  } else if (sort === "depart_asc") {
    list.sort((a, b) => a.depart_date.localeCompare(b.depart_date) || a.price_twd - b.price_twd);
  } else if (sort === "lead_asc") {
    list.sort((a, b) => a.days_before_depart - b.days_before_depart || a.price_twd - b.price_twd);
  } else {
    list.sort((a, b) => b.post_datetime.localeCompare(a.post_datetime) || a.price_twd - b.price_twd);
  }

  $("dealResultCount").textContent = `顯示 ${list.length.toLocaleString()} 筆（最多先渲染前 300 筆）`;

  const tbody = $("dealsTbody");
  if (!list.length) {
    tbody.innerHTML = `<tr><td colspan="9" class="empty-state">找不到符合篩選條件的紀錄</td></tr>`;
    return;
  }

  const typeLabel = { flight: "純機票", package: "機+酒", tour: "團體" };
  const slice = list.slice(0, 300);
  tbody.innerHTML = slice
    .map((d) => {
      const dbd = d.days_before_depart;
      const leadCls = dbd <= 3 ? "pill-urgent" : dbd <= 7 ? "pill-soon" : "pill-normal";
      const leadTxt = dbd >= 0 ? `D-${dbd} 天` : `已過 ${Math.abs(dbd)} 天`;
      const bagParts = [];
      if (d.baggage_checked_kg) bagParts.push(`託運${d.baggage_checked_kg}kg`);
      if (d.baggage_carryon_kg) bagParts.push(`手提${d.baggage_carryon_kg}kg`);
      if (d.meal_included) bagParts.push("含餐");
      const seatTxt = d.seats_left != null ? `<span class="pill pill-soon">剩${d.seats_left}席</span> ` : "";
      const shortGrp = d.group_name.includes("馬上飛") ? "馬上飛" : "台灣日韓";
      const origHtml = d.original_price_twd
        ? `<span class="price-orig">原價 ${fmtMoney(d.original_price_twd)}</span>`
        : "";

      return `
        <tr>
          <td style="white-space:nowrap;">
            <div>${esc(d.post_date)}</div>
            <div style="font-size:11px;color:var(--text-muted);">${esc(d.post_datetime.slice(11))}</div>
          </td>
          <td>
            <div style="font-weight:700;">${esc(d.route)}</div>
            <span class="pill pill-${esc(d.deal_type)}">${typeLabel[d.deal_type] || d.deal_type}</span>
            ${d.notes ? `<span style="font-size:11px;color:var(--text-muted);margin-left:4px;">${esc(d.notes)}</span>` : ""}
          </td>
          <td>
            <div>${esc(d.airline)}</div>
            <div style="font-size:11.5px;color:var(--text-muted);">${d.trip_days ? `${d.trip_days}天` : "--"}</div>
          </td>
          <td style="white-space:nowrap;font-weight:600;">${esc(d.depart_date)}</td>
          <td><span class="pill ${leadCls}">${leadTxt}</span></td>
          <td class="num price-cell">${fmtMoney(d.price_twd)}${origHtml}</td>
          <td style="font-size:12px;">
            ${seatTxt}
            <span style="color:var(--text-muted);">${esc(bagParts.join("・") || "--")}</span>
          </td>
          <td style="font-size:12px;color:var(--text-muted);">${esc(shortGrp)}<br><span style="font-size:11px;">${esc(d.author)}</span></td>
          <td><button class="btn-link" onclick="openDealModal(${d.id})">檢視</button></td>
        </tr>`;
    })
    .join("");
}

window.openDealModal = function (dealId) {
  const d = (DATA.deals || []).find((x) => x.id === dealId);
  if (!d) return;
  $("modalTitle").textContent = `${d.route}｜${d.airline}｜${d.depart_date} (${fmtMoney(d.price_twd)})`;
  const pills = [
    `來源：${d.group_name}`,
    `發文者：${d.author}`,
    `張貼：${d.post_datetime}`,
    `距出發：D-${d.days_before_depart} 天`,
  ];
  if (d.outbound_flight) pills.push(`去程：${d.outbound_flight}`);
  if (d.return_flight) pills.push(`回程：${d.return_flight}`);
  $("modalMeta").innerHTML = pills.map((p) => `<span class="pill pill-normal">${esc(p)}</span>`).join("");
  $("modalRaw").textContent = d.raw_text || "";
  $("postModal").style.display = "flex";
};

// --- TAB 2: Lead-Time Price Decay ---
function renderDecayTab() {
  renderVerdict();
  renderLeadBucketChart();
  renderLeadScatterChart();
  renderDropsTable();
}

function renderVerdict() {
  const ds = DATA.drop_summary || {};
  const buckets = DATA.lead_time_buckets || [];
  const nearBucket = buckets.find((b) => b.order === 1) || buckets.find((b) => b.order === 2);
  const farBucket = buckets.find((b) => b.order === 5) || buckets.find((b) => b.order === 6);

  const lines = [];
  if (ds.tracked_departures > 0) {
    lines.push(
      `📌 目前共追蹤到 <strong>${ds.tracked_departures} 組</strong>「同航線・同出發日」的跨日／多次清艙報價：` +
      `<strong class="text-emerald">${ds.dropped_count} 組降價 (${ds.dropped_ratio_pct}%)</strong>、` +
      `${ds.flat_count} 組持平、${ds.rose_count} 組漲價。`
    );
    if (ds.dropped_count > 0) {
      lines.push(
        `💰 降價班次平均降幅為 <strong class="text-amber">-${ds.avg_drop_pct}%（平均省 ${fmtMoney(ds.avg_drop_twd)}，中位數 -${ds.median_drop_pct}%）</strong>；` +
        `目前單班最大降幅達 <strong class="text-emerald">${fmtMoney(ds.max_drop_twd)} (-${ds.max_drop_pct}%)</strong>` +
        (ds.biggest_drop_example
          ? `（${esc(ds.biggest_drop_example.route)} ${esc(ds.biggest_drop_example.depart_date)}：${fmtMoney(ds.biggest_drop_example.first_price)} → ${fmtMoney(ds.biggest_drop_example.latest_price)}）。`
          : "。")
      );
    }
  } else {
    lines.push("目前尚無跨日重複追蹤到的同出發日班次，請先點選「安全回抓歷史」或等待排程累積數日。");
  }

  if (nearBucket && nearBucket.norm_index_avg && farBucket && farBucket.norm_index_avg) {
    const diffIdx = (nearBucket.norm_index_avg - farBucket.norm_index_avg).toFixed(1);
    const direction = Number(diffIdx) < 0 ? `便宜約 ${Math.abs(Number(diffIdx))}%` : `高出約 ${diffIdx}%`;
    lines.push(
      `📊 橫向「同航線標準化指數」顯示：<strong>${esc(nearBucket.label)}</strong>平均為航線中位價的 <strong class="text-emerald">${nearBucket.norm_index_avg}%</strong>，` +
      `相較於 <strong>${esc(farBucket.label)}</strong>（${farBucket.norm_index_avg}%）平均<strong>${direction}</strong>。`
    );
  }

  $("verdictText").innerHTML = lines.join("<br>");
}

function renderLeadBucketChart() {
  const el = $("chartLeadBuckets");
  if (!chartLeadBuckets) chartLeadBuckets = echarts.init(el);
  const pal = getChartPalette();

  const selected = $("decayRouteSelect").value;
  if (selected === "__ALL__") {
    const buckets = DATA.lead_time_buckets || [];
    const labels = buckets.map((b) => `${b.label}\n(n=${b.count})`);
    const normIdx = buckets.map((b) => b.norm_index_avg);
    const medPrices = buckets.map((b) => b.median_price);

    chartLeadBuckets.setOption({
      backgroundColor: "transparent",
      tooltip: {
        trigger: "axis",
        backgroundColor: pal.tooltipBg,
        borderColor: pal.tooltipBorder,
        textStyle: { color: pal.tooltipText },
      },
      legend: { data: ["同航線標準化指數 (%)", "區間中位票價 (TWD)"], textStyle: { color: pal.muted }, top: 0 },
      grid: { left: 56, right: 64, top: 42, bottom: 52 },
      xAxis: {
        type: "category",
        data: labels,
        axisLabel: { color: pal.axisLabel, fontSize: 11, interval: 0 },
        axisLine: { lineStyle: { color: pal.axisLine } },
      },
      yAxis: [
        {
          type: "value",
          name: "相對中位價 %",
          nameTextStyle: { color: pal.emerald },
          axisLabel: { color: pal.emerald, formatter: "{value}%" },
          splitLine: { lineStyle: { color: pal.splitLine } },
        },
        {
          type: "value",
          name: "中位票價",
          nameTextStyle: { color: pal.sky },
          axisLabel: { color: pal.sky, formatter: "${value}" },
          splitLine: { show: false },
        },
      ],
      series: [
        {
          name: "同航線標準化指數 (%)",
          type: "line",
          yAxisIndex: 0,
          smooth: true,
          symbolSize: 9,
          lineStyle: { width: 3, color: pal.emerald },
          itemStyle: { color: pal.emerald },
          markLine: {
            silent: true,
            symbol: "none",
            lineStyle: { type: "dashed", color: pal.amber },
            data: [{ yAxis: 100, name: "航線中位價" }],
          },
          data: normIdx,
        },
        {
          name: "區間中位票價 (TWD)",
          type: "bar",
          yAxisIndex: 1,
          barMaxWidth: 34,
          itemStyle: { color: pal.skyBar, borderRadius: [6, 6, 0, 0] },
          data: medPrices,
        },
      ],
    }, true);
  } else {
    const buckets = (DATA.route_lead_buckets || {})[selected] || [];
    const labels = buckets.map((b) => `${b.label}\n(n=${b.count})`);
    chartLeadBuckets.setOption({
      backgroundColor: "transparent",
      tooltip: { trigger: "axis", backgroundColor: pal.tooltipBg, borderColor: pal.tooltipBorder, textStyle: { color: pal.tooltipText } },
      legend: { data: ["最低價", "中位價", "平均價"], textStyle: { color: pal.muted }, top: 0 },
      grid: { left: 62, right: 24, top: 42, bottom: 52 },
      xAxis: {
        type: "category",
        data: labels,
        axisLabel: { color: pal.axisLabel, fontSize: 11, interval: 0 },
        axisLine: { lineStyle: { color: pal.axisLine } },
      },
      yAxis: {
        type: "value",
        axisLabel: { color: pal.axisLabel, formatter: "${value}" },
        splitLine: { lineStyle: { color: pal.splitLine } },
      },
      series: [
        { name: "最低價", type: "line", smooth: true, lineStyle: { width: 3, color: pal.emerald }, itemStyle: { color: pal.emerald }, data: buckets.map((b) => b.min_price) },
        { name: "中位價", type: "bar", barMaxWidth: 32, itemStyle: { color: pal.skyBar, borderRadius: [6, 6, 0, 0] }, data: buckets.map((b) => b.median_price) },
        { name: "平均價", type: "line", smooth: true, lineStyle: { type: "dashed", color: pal.amber }, itemStyle: { color: pal.amber }, data: buckets.map((b) => b.avg_price) },
      ],
    }, true);
  }
}

function renderLeadScatterChart() {
  const el = $("chartLeadScatter");
  if (!chartLeadScatter) chartLeadScatter = echarts.init(el);
  const pal = getChartPalette();

  const selected = $("decayRouteSelect").value;
  let pts = DATA.lead_time_scatter || [];
  if (selected !== "__ALL__") {
    pts = pts.filter((p) => p.route === selected);
  }

  const seriesData = pts.map((p) => ({
    value: [p.days_before, p.price_twd],
    meta: p,
  }));

  chartLeadScatter.setOption({
    backgroundColor: "transparent",
    tooltip: {
      trigger: "item",
      backgroundColor: pal.tooltipBg,
      borderColor: pal.tooltipBorder,
      textStyle: { color: pal.tooltipText },
      formatter: (params) => {
        const m = params.data.meta;
        return `<strong>${esc(m.route)}</strong> (${esc(m.airline)})<br>` +
          `出發日：${esc(m.depart_date)}（發文於 ${esc(m.post_date)}）<br>` +
          `距出發：<strong>D-${m.days_before} 天</strong><br>` +
          `清艙價：<strong style="color:${pal.emerald};">${fmtMoney(m.price_twd)}</strong>` +
          (m.norm_index != null ? `<br>相對航線中位：${m.norm_index}%` : "");
      },
    },
    grid: { left: 62, right: 24, top: 24, bottom: 44 },
    xAxis: {
      type: "value",
      name: "距出發天數 (D-N)",
      nameLocation: "middle",
      nameGap: 26,
      nameTextStyle: { color: pal.muted },
      axisLabel: { color: pal.axisLabel },
      axisLine: { lineStyle: { color: pal.axisLine } },
      splitLine: { lineStyle: { color: pal.splitLine } },
    },
    yAxis: {
      type: "value",
      name: "票價 (TWD)",
      nameTextStyle: { color: pal.muted },
      axisLabel: { color: pal.axisLabel, formatter: "${value}" },
      splitLine: { lineStyle: { color: pal.splitLine } },
    },
    series: [
      {
        type: "scatter",
        symbolSize: 8,
        itemStyle: {
          color: (p) => {
            const d = p.data.value[0];
            if (d <= 7) return pal.emerald;
            if (d <= 21) return pal.sky;
            return pal.purple;
          },
          opacity: 0.82,
        },
        data: seriesData,
      },
    ],
  }, true);
}

function getFilteredDrops() {
  const all = DATA.price_drops || [];
  if (CURRENT_DROP_FILTER === "dropped") return all.filter((x) => x.diff_twd < 0);
  if (CURRENT_DROP_FILTER === "rose") return all.filter((x) => x.diff_twd > 0);
  return all;
}

function renderDropsTable() {
  const list = getFilteredDrops();
  const tbody = $("dropsTbody");

  if (!list.length) {
    tbody.innerHTML = `<tr><td colspan="7" class="empty-state">目前此分類尚無同出發日多次報價資料</td></tr>`;
    $("dropDetailTitle").textContent = "尚無可顯示的追蹤軌跡";
    $("dropDetailTimeline").innerHTML = "";
    if (chartDropHistory) chartDropHistory.clear();
    return;
  }

  if (SELECTED_DROP_IDX >= list.length) SELECTED_DROP_IDX = 0;

  tbody.innerHTML = list
    .map((item, idx) => {
      const cls = item.diff_twd < 0 ? "pill-drop" : item.diff_twd > 0 ? "pill-rose" : "pill-flat";
      const sign = item.diff_twd > 0 ? "+" : "";
      return `
        <tr class="clickable ${idx === SELECTED_DROP_IDX ? "selected" : ""}" onclick="selectDropRow(${idx})">
          <td>
            <div style="font-weight:700;">${esc(item.route)}</div>
            <div style="font-size:11px;color:var(--text-muted);">${esc(item.airline)}・${item.observations}次觀測</div>
          </td>
          <td style="white-space:nowrap;font-weight:600;">${esc(item.depart_date)}</td>
          <td style="font-size:12px;color:var(--text-muted);white-space:nowrap;">D-${item.first_days_before} → D-${item.latest_days_before}</td>
          <td class="num">${fmtMoney(item.first_price)}</td>
          <td class="num" style="font-weight:700;">${fmtMoney(item.latest_price)}</td>
          <td class="num"><span class="pill ${cls}">${sign}${item.diff_twd.toLocaleString()}</span></td>
          <td class="num"><span class="pill ${cls}">${sign}${item.diff_pct}%</span></td>
        </tr>`;
    })
    .join("");

  renderDropDetail(list[SELECTED_DROP_IDX]);
}

window.selectDropRow = function (idx) {
  SELECTED_DROP_IDX = idx;
  renderDropsTable();
};

function renderDropDetail(item) {
  if (!item) return;
  $("dropDetailTitle").textContent = `${item.route}（${item.depart_date} 出發）逐次報價軌跡`;
  const el = $("chartDropHistory");
  if (!chartDropHistory) chartDropHistory = echarts.init(el);
  const pal = getChartPalette();

  const hist = item.history || [];
  chartDropHistory.setOption({
    backgroundColor: "transparent",
    tooltip: { trigger: "axis", backgroundColor: pal.tooltipBg, borderColor: pal.tooltipBorder, textStyle: { color: pal.tooltipText } },
    grid: { left: 58, right: 20, top: 20, bottom: 42 },
    xAxis: {
      type: "category",
      data: hist.map((h) => `${h.post_date.slice(5)}\n(D-${h.days_before_depart})`),
      axisLabel: { color: pal.axisLabel, fontSize: 11 },
      axisLine: { lineStyle: { color: pal.axisLine } },
    },
    yAxis: {
      type: "value",
      scale: true,
      axisLabel: { color: pal.axisLabel, formatter: "${value}" },
      splitLine: { lineStyle: { color: pal.splitLine } },
    },
    series: [
      {
        name: "清艙票價",
        type: "line",
        smooth: false,
        symbolSize: 10,
        lineStyle: { width: 3, color: item.diff_twd < 0 ? pal.emerald : pal.sky },
        itemStyle: { color: item.diff_twd < 0 ? pal.emerald : pal.sky },
        areaStyle: { color: item.diff_twd < 0 ? pal.emeraldArea : pal.skyArea },
        data: hist.map((h) => h.price_twd),
      },
    ],
  }, true);

  $("dropDetailTimeline").innerHTML = hist
    .map((h) => {
      const grp = h.group_name.includes("馬上飛") ? "馬上飛" : "台灣日韓";
      const seats = h.seats_left != null ? `・剩${h.seats_left}席` : "";
      return `
        <div class="timeline-item">
          <div>
            <strong>${esc(h.post_datetime)}</strong>
            <span class="pill pill-normal" style="margin-left:6px;">D-${h.days_before_depart}</span>
            <span style="color:var(--text-muted);margin-left:6px;">${esc(grp)}・${esc(h.airline)}${seats}</span>
          </div>
          <strong class="text-emerald">${fmtMoney(h.price_twd)}</strong>
        </div>`;
    })
    .join("");
}

// --- TAB 3: Route Trends ---
function renderRoutesTab() {
  const routes = DATA.route_trends || [];
  const listEl = $("routeList");
  if (!routes.length) {
    listEl.innerHTML = `<div class="empty-state">尚無航線趨勢資料</div>`;
    return;
  }

  if (!SELECTED_ROUTE || !routes.some((r) => r.route === SELECTED_ROUTE)) {
    SELECTED_ROUTE = routes[0].route;
  }

  listEl.innerHTML = routes
    .map(
      (r) => `
      <div class="route-item ${r.route === SELECTED_ROUTE ? "active" : ""}" onclick="selectRoute('${esc(r.route)}')">
        <div>
          <div class="route-name">${esc(r.route)}</div>
          <div class="route-sub">${r.count} 筆紀錄・中位 ${fmtMoney(r.median_price)}</div>
        </div>
        <div>
          <div class="route-min">低 ${fmtMoney(r.min_price)}</div>
          <div class="route-sub" style="text-align:right;">最新 ${fmtMoney(r.latest_price)}</div>
        </div>
      </div>`
    )
    .join("");

  const active = routes.find((r) => r.route === SELECTED_ROUTE);
  if (active) renderRouteTrendChart(active);
}

window.selectRoute = function (routeName) {
  SELECTED_ROUTE = routeName;
  renderRoutesTab();
};

function renderRouteTrendChart(routeObj) {
  $("routeTrendTitle").textContent = `${routeObj.route} — 每日清艙價格走勢`;
  $("routeTrendMeta").textContent = `共 ${routeObj.count} 筆純機票紀錄｜最近張貼日：${routeObj.latest_post_date}`;

  const el = $("chartRouteTrend");
  if (!chartRouteTrend) chartRouteTrend = echarts.init(el);
  const pal = getChartPalette();

  const s = routeObj.series || [];
  chartRouteTrend.setOption({
    backgroundColor: "transparent",
    tooltip: { trigger: "axis", backgroundColor: pal.tooltipBg, borderColor: pal.tooltipBorder, textStyle: { color: pal.tooltipText } },
    legend: { data: ["當日最低價", "當日平均價", "當日最高價"], textStyle: { color: pal.muted }, top: 0 },
    grid: { left: 62, right: 24, top: 42, bottom: 40 },
    xAxis: {
      type: "category",
      data: s.map((x) => x.post_date),
      axisLabel: { color: pal.axisLabel },
      axisLine: { lineStyle: { color: pal.axisLine } },
    },
    yAxis: {
      type: "value",
      scale: true,
      axisLabel: { color: pal.axisLabel, formatter: "${value}" },
      splitLine: { lineStyle: { color: pal.splitLine } },
    },
    series: [
      {
        name: "當日最低價",
        type: "line",
        smooth: true,
        symbolSize: 8,
        lineStyle: { width: 3, color: pal.emerald },
        itemStyle: { color: pal.emerald },
        areaStyle: { color: pal.emeraldArea },
        data: s.map((x) => x.min_price),
      },
      {
        name: "當日平均價",
        type: "line",
        smooth: true,
        lineStyle: { width: 2, color: pal.sky },
        itemStyle: { color: pal.sky },
        data: s.map((x) => x.avg_price),
      },
      {
        name: "當日最高價",
        type: "line",
        smooth: true,
        lineStyle: { type: "dashed", width: 1.5, color: pal.muted },
        itemStyle: { color: pal.muted },
        data: s.map((x) => x.max_price),
      },
    ],
  }, true);

  $("routeKpis").innerHTML = `
    <div class="rk-box"><span>歷史最低價</span><strong class="text-emerald">${fmtMoney(routeObj.min_price)}</strong></div>
    <div class="rk-box"><span>中位價</span><strong class="text-sky">${fmtMoney(routeObj.median_price)}</strong></div>
    <div class="rk-box"><span>平均價</span><strong>${fmtMoney(routeObj.avg_price)}</strong></div>
    <div class="rk-box"><span>最新報價</span><strong class="text-amber">${fmtMoney(routeObj.latest_price)}</strong></div>
  `;
}

// --- TAB 4: System Logs & Review ---
function renderSystemTab() {
  const logs = DATA.crawl_logs || [];
  const tbody = $("logsTbody");
  if (!logs.length) {
    tbody.innerHTML = `<tr><td colspan="6" class="empty-state">尚無抓取紀錄</td></tr>`;
  } else {
    tbody.innerHTML = logs
      .map((l) => {
        const stCls = l.status === "ok" ? "pill-drop" : l.status === "partial" ? "pill-soon" : "pill-rose";
        return `
          <tr>
            <td style="white-space:nowrap;">${esc(l.started_at)}</td>
            <td><span class="pill pill-normal">${esc(l.mode)}</span></td>
            <td><span class="pill ${stCls}">${esc(l.status)}</span></td>
            <td class="num">${l.groups_found}</td>
            <td class="num">+${l.new_posts}</td>
            <td class="num">+${l.new_deals}</td>
          </tr>`;
      })
      .join("");
  }

  const revs = DATA.needs_review || [];
  const revEl = $("reviewList");
  if (!revs.length) {
    revEl.innerHTML = `<div class="empty-state">🎉 目前所有偵測到的清艙貼文皆已成功解析，0 筆待檢視！</div>`;
  } else {
    revEl.innerHTML = revs
      .map(
        (r) => `
        <div class="review-item">
          <div><strong>${esc(r.group_name)}</strong>・${esc(r.author)}・${esc(r.post_datetime)}</div>
          <div style="color:var(--amber);font-size:11.5px;">${esc(r.parse_note)}</div>
          <pre>${esc(r.raw_text)}</pre>
        </div>`
      )
      .join("");
  }
}

// --- Local Live Actions ---
async function triggerAction(url, busyMsg) {
  showBanner(busyMsg, "info");
  const btns = ["btnCrawlLatest", "btnBackfill", "btnSyncGithub"].map($);
  btns.forEach((b) => (b.disabled = true));
  try {
    const res = await fetch(url, { method: "POST" });
    const data = await res.json();
    if (data.status === "busy") {
      showBanner(data.message, "info");
    } else {
      await loadDashboardData();
      const crawl = data.crawl || {};
      const sync = data.github_sync || {};
      let msg = "✅ 作業完成！";
      if (crawl.status) {
        msg += ` 掃描 ${crawl.raw_scanned ?? 0} 則、新增貼文 ${crawl.new_posts ?? 0}、新增票價 ${crawl.new_deals ?? 0}。`;
      }
      if (sync.status === "pushed") msg += " 已自動推送更新至 GitHub Pages！";
      else if (sync.status === "no_changes") msg += "（GitHub 資料無變動）";
      else if (sync.status === "error") msg += `（GitHub 同步失敗：${sync.error}）`;
      showBanner(msg, sync.status === "error" ? "error" : "success");
    }
  } catch (err) {
    showBanner(`執行失敗：${err.message}`, "error");
  } finally {
    btns.forEach((b) => (b.disabled = false));
  }
}

// --- Event Listeners ---
document.querySelectorAll(".tab-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
    document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
    btn.classList.add("active");
    $(`tab-${btn.dataset.tab}`).classList.add("active");
    setTimeout(() => {
      [chartLeadBuckets, chartLeadScatter, chartDropHistory, chartRouteTrend].forEach((c) => c && c.resize());
    }, 60);
  });
});

document.querySelectorAll(".chip[data-type]").forEach((ch) => {
  ch.addEventListener("click", () => {
    document.querySelectorAll(".chip[data-type]").forEach((c) => c.classList.remove("active"));
    ch.classList.add("active");
    CURRENT_TYPE = ch.dataset.type;
    renderDealsTable();
  });
});

document.querySelectorAll(".chip-sm[data-dropfilter]").forEach((ch) => {
  ch.addEventListener("click", () => {
    document.querySelectorAll(".chip-sm[data-dropfilter]").forEach((c) => c.classList.remove("active"));
    ch.classList.add("active");
    CURRENT_DROP_FILTER = ch.dataset.dropfilter;
    SELECTED_DROP_IDX = 0;
    renderDropsTable();
  });
});

["fOrigin", "fDest", "fAirline", "fMonth", "fGroup", "fSort"].forEach((id) => {
  $(id).addEventListener("change", renderDealsTable);
});
["fMaxPrice", "fQuery"].forEach((id) => {
  $(id).addEventListener("input", renderDealsTable);
});

$("btnResetFilters").addEventListener("click", () => {
  ["fOrigin", "fDest", "fAirline", "fMonth", "fGroup", "fMaxPrice", "fQuery"].forEach((id) => ($(id).value = ""));
  $("fSort").value = "post_desc";
  renderDealsTable();
});

$("decayRouteSelect").addEventListener("change", () => {
  renderLeadBucketChart();
  renderLeadScatterChart();
});

$("modalClose").addEventListener("click", () => ($("postModal").style.display = "none"));
$("postModal").addEventListener("click", (e) => {
  if (e.target.id === "postModal") $("postModal").style.display = "none";
});

$("btnCrawlLatest").addEventListener("click", () =>
  triggerAction("/api/crawl/latest?push=false", "⚡ 正在透過 Windows UIA 讀取兩個 LINE 社群最新文章...")
);
$("btnSyncGithub").addEventListener("click", () =>
  triggerAction("/api/sync-github", "☁️ 正在匯出報表並推送至 GitHub Pages...")
);

$("btnBackfill").addEventListener("click", () => ($("backfillModal").style.display = "flex"));
$("bfClose").addEventListener("click", () => ($("backfillModal").style.display = "none"));
$("bfCancel").addEventListener("click", () => ($("backfillModal").style.display = "none"));
$("bfStart").addEventListener("click", () => {
  const days = parseInt($("bfDays").value, 10) || 30;
  const rounds = parseInt($("bfRounds").value, 10) || 16;
  const push = $("bfPush").checked ? "true" : "false";
  $("backfillModal").style.display = "none";
  triggerAction(
    `/api/crawl/backfill?max_rounds=${rounds}&target_days=${days}&push=${push}`,
    `⏪ 正在溫和回抓過去 ${days} 天歷史貼文（最多 ${rounds} 輪），請暫停移動滑鼠...`
  );
});

window.addEventListener("resize", () => {
  [chartLeadBuckets, chartLeadScatter, chartDropHistory, chartRouteTrend].forEach((c) => c && c.resize());
});

// --- PWA Service Worker & Install Prompt ---
let deferredInstallPrompt = null;

if ("serviceWorker" in navigator) {
  window.addEventListener("load", () => {
    navigator.serviceWorker.register("./sw.js", { scope: "./" }).catch(() => {});
  });
}

window.addEventListener("beforeinstallprompt", (e) => {
  e.preventDefault();
  deferredInstallPrompt = e;
  const btn = $("btnInstallPwa");
  if (btn) btn.style.display = "inline-flex";
});

window.addEventListener("appinstalled", () => {
  deferredInstallPrompt = null;
  const btn = $("btnInstallPwa");
  if (btn) btn.style.display = "none";
  showBanner("✅ 已安裝為桌面 App！之後可直接從手機主畫面開啟。", "success");
});

const installBtn = $("btnInstallPwa");
if (installBtn) {
  installBtn.addEventListener("click", async () => {
    if (!deferredInstallPrompt) return;
    deferredInstallPrompt.prompt();
    const { outcome } = await deferredInstallPrompt.userChoice;
    if (outcome === "accepted") {
      deferredInstallPrompt = null;
      installBtn.style.display = "none";
    }
  });
}

const themeBtn = $("btnToggleTheme");
if (themeBtn) {
  applyTheme(getTheme());
  themeBtn.addEventListener("click", () => {
    applyTheme(getTheme() === "dark" ? "light" : "dark");
  });
}

const authThemeBtn = $("btnAuthTheme");
if (authThemeBtn) {
  authThemeBtn.addEventListener("click", () => {
    applyTheme(getTheme() === "dark" ? "light" : "dark");
  });
}

const authForm = $("authForm");
if (authForm) {
  authForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const pass = ($("authInput").value || "").trim();
    if (!pass) return;
    const submitBtn = $("authSubmitBtn");
    submitBtn.disabled = true;
    submitBtn.textContent = "🔓 解密驗證中...";
    try {
      if (!ENCRYPTED_BLOB) {
        const res = await fetch(`./data/dashboard.enc.json?t=${Date.now()}`, { cache: "no-store" });
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        ENCRYPTED_BLOB = await res.json();
      }
      const obj = await decryptDashboardBlob(ENCRYPTED_BLOB, pass);
      if ($("authRemember").checked) {
        localStorage.setItem("fdr_passcode", pass);
        sessionStorage.removeItem("fdr_passcode");
      } else {
        sessionStorage.setItem("fdr_passcode", pass);
        localStorage.removeItem("fdr_passcode");
      }
      $("authInput").value = "";
      unlockAndShowApp(obj, true);
    } catch (_) {
      showAuthGate("❌ 通行碼不正確，請重新輸入");
      $("authInput").select();
    } finally {
      submitBtn.disabled = false;
      submitBtn.textContent = "🔓 解鎖進入報表";
    }
  });
}

const logoutBtn = $("btnLogout");
if (logoutBtn) {
  logoutBtn.addEventListener("click", () => {
    localStorage.removeItem("fdr_passcode");
    sessionStorage.removeItem("fdr_passcode");
    DATA = null;
    showAuthGate("已安全登出，請重新輸入通行碼");
  });
}

detectModeAndLoad();
