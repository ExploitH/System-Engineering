const charts = new Map();
const state = { layer: "depth_m", data: {}, selectedZone: null, loading: false };
const palette = ["#55ead4", "#4fc3ff", "#ffcb6b", "#ff6b86", "#a78bfa", "#6ee7a8"];

const endpoints = {
  summary: "/api/summary",
  zones: "/api/risk-zones",
  facilities: "/api/facilities",
  depots: "/api/depots",
  allocations: "/api/allocations",
  unmet: "/api/unmet-demand",
  shelters: "/api/shelters",
  orders: "/api/dispatch-orders",
  routes: "/api/dispatch-routes",
  timeline: "/api/dispatch-timeline",
  matrix: "/api/decision-matrix",
  actions: "/api/priority-actions",
  triggers: "/api/decision-triggers",
};

const fmt = new Intl.NumberFormat("zh-CN", { maximumFractionDigits: 1 });
const intFmt = new Intl.NumberFormat("zh-CN", { maximumFractionDigits: 0 });
const scenarioLabels = { moderate: "中等降雨", heavy: "强降雨", extreme: "极端暴雨", typhoon: "台风暴雨" };
const resourceLabels = { rescue_team: "救援队", relief_pack: "救济包", pump: "排涝泵" };
const statusLabels = { normal: "正常", watch: "关注", limited: "受限", offline: "离线", available: "可用", reduced: "受限", flooded: "受淹", scheduled: "已排程", needs_manual_routing: "需人工改线", routed: "已规划", blocked: "受阻", recommended: "建议执行" };
const riskLabels = { urgent: "紧急", elevated: "较高", watch: "关注", normal: "常规", none: "无风险", low: "低风险", medium: "中风险", high: "高风险", severe: "严重" };
const strategyLabels = { balanced_response: "均衡响应", life_safety_first: "生命安全优先", drainage_stabilization: "排涝稳定优先", external_support: "外援升级", external_aid_escalation: "外援升级" };
const actionTypeLabels = { activate_response: "启动响应", zone_intervention: "重点区域处置", request_support: "请求外部支援", open_shelter: "开放避难所", protect_facility: "保护关键设施", dispatch_order: "调度任务", shelter_activation: "避难所启用" };
const triggerLabels = { "Life safety escalation": "生命安全升级", "Drainage shortage": "排涝资源短缺", "Logistics blockage": "物流通行受阻", "Critical infrastructure impact": "关键基础设施影响" };
const triggerConditionLabels = {
  "Affected people > 500 or max depth > 2.0 m": "受影响人口超过 500 人或最大水深超过 2.0 m",
  "Unmet pump demand > 0": "排涝泵存在未满足需求",
  "Manual routing orders > 0": "存在需要人工改线的调度任务",
  "Offline or limited facilities > 0": "存在离线或受限关键设施",
};
const recommendationLabels = {
  "Prioritize rescue teams and shelter activation.": "优先投入救援队并启动避难安置。",
  "Request additional mobile pumps and protect pump stations.": "申请移动排涝泵并保护泵站。",
  "Assign traffic police and engineering team to verify detours.": "安排交警和工程队核验绕行路线。",
  "Deploy backup capacity and communicate service limitations.": "部署备份能力并通报服务限制。",
  "Send road reconnaissance and update route costs.": "派出道路侦察并更新路线通行成本。",
  "Inspect hospitals, pump stations, power supply, and backup access.": "巡检医院、泵站、电力供应和备用通道。",
};
const facilityTypeLabels = { hospital: "医院", pump_station: "泵站" };

function chart(id) {
  if (!charts.has(id)) {
    charts.set(id, echarts.init(document.getElementById(id), "dark", { renderer: "canvas" }));
  }
  return charts.get(id);
}

async function getJson(url, options) {
  const response = await fetch(url, options);
  const payload = await response.json();
  if (!response.ok || payload.ok === false) throw new Error(payload.error || response.statusText);
  return payload;
}

async function loadAll() {
  setStatus("正在加载态势数据…");
  const [summary, zones, facilities, depots, allocations, unmet, shelters, orders, routes, timeline, matrix, actions, triggers] = await Promise.all([
    getJson(endpoints.summary), getJson(endpoints.zones), getJson(endpoints.facilities), getJson(endpoints.depots),
    getJson(endpoints.allocations), getJson(endpoints.unmet), getJson(endpoints.shelters), getJson(endpoints.orders), getJson(endpoints.routes),
    getJson(endpoints.timeline), getJson(endpoints.matrix), getJson(endpoints.actions), getJson(endpoints.triggers),
  ]);
  state.data = { summary, zones, facilities, depots, allocations, unmet, shelters, orders, routes, timeline, matrix, actions, triggers };
  state.selectedZone = zones[0]?.zone_id ?? null;
  syncScenarioForm(summary);
  renderAll();
  setStatus(`已加载 ${translateScenario(summary.rainfall?.scenario ?? "demo")} 情景 · ${new Date().toLocaleTimeString()}`);
}

async function loadGrid() {
  const grid = await getJson(`/api/grid?layer=${state.layer}&sample=1`);
  state.data.grid = grid;
  renderGrid();
}

function renderAll() {
  renderKpis();
  renderRisk();
  renderResources();
  renderDispatch();
  renderFacilities();
  renderStrategy();
  renderActions();
  renderRoutes();
  renderShelters();
  renderDepots();
  renderTriggers();
  refreshDiagnosticImage();
  loadGrid().catch(showError);
}

function renderKpis() {
  const { summary } = state.data;
  const kpis = [
    ["平均降雨", `${fmt.format(summary.rainfall.mean_mm)} mm`, `峰值 ${fmt.format(summary.rainfall.max_mm)} mm`],
    ["最大水深", `${fmt.format(summary.flood.max_depth_m)} m`, `${intFmt.format(summary.flood.severe_cells)} 个重灾格`],
    ["受灾面积", `${fmt.format(summary.impact.flooded_area_km2)} km²`, `总淹没栅格 ${intFmt.format(summary.flood.flooded_cells)}`],
    ["影响人口", `${intFmt.format(summary.impact.affected_people)} 人`, `重点分区 ${summary.impact.top_priority_zones?.length ?? 0} 个`],
    ["估算损失", `$${fmt.format(summary.impact.estimated_loss_kusd / 1000)}M`, "千美元口径"],
    ["响应等级", translateResponseLevel(summary.decision.response_level), translateStrategy(summary.decision.recommended_strategy, summary.decision.recommended_strategy_label)],
  ];
  document.getElementById("kpiGrid").innerHTML = kpis.map(([label, value, hint], index) => `
    <article class="kpi" style="animation-delay:${index * 50}ms">
      <span>${label}</span><strong>${value}</strong><em>${hint}</em>
    </article>`).join("");
}

function renderGrid() {
  const grid = state.data.grid;
  const layerNames = { depth_m: "水深(m)", hazard_index: "风险指数", rainfall_mm: "降雨(mm)", affected_people: "影响人口" };
  const chartInstance = chart("gridChart");
  chartInstance.setOption({
    backgroundColor: "transparent",
    animationDuration: 850,
    tooltip: {
      formatter: ({ data }) => `列 ${data[0]} / 行 ${data[1]}<br>${layerNames[grid.layer]}：${fmt.format(data[2])}<br>土地：${data[3] ?? "-"}<br>等级：${translateRisk(data[4])}<br>影响人口：${fmt.format(data[5])}<br>损失：${fmt.format(data[6])} 千美元`,
    },
    grid: { left: 18, right: 38, top: 20, bottom: 78, containLabel: true },
    xAxis: { type: "value", min: 0, max: grid.cols, axisLine: { lineStyle: { color: "#42627d" } }, splitLine: { show: false } },
    yAxis: { type: "value", min: 0, max: grid.rows, inverse: true, axisLine: { lineStyle: { color: "#42627d" } }, splitLine: { show: false } },
    visualMap: { min: 0, max: grid.max || 1, calculable: true, orient: "horizontal", left: 90, right: 90, bottom: 18, itemHeight: 260, textStyle: { color: "#b9c9d7" }, inRange: { color: layerColor(grid.layer) } },
    series: [{
      type: "heatmap",
      data: grid.values,
      progressive: 3000,
      emphasis: { itemStyle: { borderColor: "#fff", borderWidth: 1 } },
    }],
  }, true);
}

function renderRisk() {
  const zones = state.data.zones.slice(0, 10);
  chart("riskChart").setOption({
    backgroundColor: "transparent",
    tooltip: { trigger: "axis", axisPointer: { type: "shadow" } },
    grid: { left: 70, right: 18, top: 10, bottom: 28 },
    xAxis: { type: "value", max: 1, splitLine: { lineStyle: { color: "rgba(255,255,255,.08)" } } },
    yAxis: { type: "category", inverse: true, data: zones.map((z) => z.zone_id), axisLabel: { color: "#c6d6e5" } },
    series: [{ type: "bar", data: zones.map((z) => z.priority_score), itemStyle: { borderRadius: 8, color: gradient("#ff6b86", "#ffcb6b") }, label: { show: true, position: "right", formatter: ({ value }) => fmt.format(value) } }],
  }, true);
  chart("riskChart").off("click");
  chart("riskChart").on("click", ({ name }) => selectZone(name));
  document.getElementById("zoneList").innerHTML = zones.slice(0, 5).map((zone) => `
    <button class="zone-item ${zone.zone_id === state.selectedZone ? "active" : ""}" data-zone="${zone.zone_id}">
      <b>${zone.zone_id} · ${translateRisk(zone.risk_level)}</b>
      <span>影响 ${intFmt.format(zone.affected_people)} 人 / 损失 ${fmt.format(zone.estimated_loss_kusd)} 千美元 / 均深 ${fmt.format(zone.mean_depth_m)} m</span>
    </button>`).join("");
  document.querySelectorAll(".zone-item").forEach((item) => item.addEventListener("click", () => selectZone(item.dataset.zone)));
}

function renderResources() {
  const summary = state.data.summary.allocation.resources;
  const names = Object.keys(summary);
  chart("resourceChart").setOption({
    backgroundColor: "transparent",
    tooltip: { trigger: "axis" }, legend: { top: 0, textStyle: { color: "#c6d6e5" } },
    grid: { left: 48, right: 18, top: 42, bottom: 34 },
    xAxis: { type: "category", data: names.map(translateResource), axisLabel: { color: "#c6d6e5" } },
    yAxis: { type: "value", splitLine: { lineStyle: { color: "rgba(255,255,255,.08)" } } },
    series: [
      { name: "需求", type: "bar", data: names.map((n) => summary[n].total_demand), itemStyle: { color: "#4fc3ff", borderRadius: [7,7,0,0] } },
      { name: "已分配", type: "bar", data: names.map((n) => summary[n].total_allocated), itemStyle: { color: "#55ead4", borderRadius: [7,7,0,0] } },
      { name: "缺口", type: "bar", data: names.map((n) => summary[n].total_unmet), itemStyle: { color: "#ff6b86", borderRadius: [7,7,0,0] } },
    ],
  }, true);
}

function renderDispatch() {
  const orders = state.data.orders.filter((order) => order.eta_min !== null).slice(0, 24);
  chart("dispatchChart").setOption({
    backgroundColor: "transparent",
    tooltip: { formatter: ({ data }) => `${translateResource(data[3])}<br>${data[4]} → ${data[5]}<br>出发 ${fmt.format(data[1])} 分钟 / 到达 ${fmt.format(data[2])} 分钟` },
    grid: { left: 58, right: 18, top: 12, bottom: 36 },
    xAxis: { type: "value", name: "分钟", splitLine: { lineStyle: { color: "rgba(255,255,255,.08)" } } },
    yAxis: { type: "category", inverse: true, data: orders.map((o) => o.order_id), axisLabel: { color: "#c6d6e5" } },
    series: [{ type: "custom", renderItem: renderTimelineItem, encode: { x: [1, 2], y: 0 }, data: orders.map((o, index) => [index, o.departure_min, o.eta_min, o.resource, o.depot_id, o.zone_id, o.status]) }],
  }, true);
}

function renderTimelineItem(params, api) {
  const categoryIndex = api.value(0);
  const start = api.coord([api.value(1), categoryIndex]);
  const end = api.coord([api.value(2), categoryIndex]);
  const height = Math.max(8, api.size([0, 1])[1] * 0.58);
  return { type: "rect", shape: echarts.graphic.clipRectByRect({ x: start[0], y: start[1] - height / 2, width: Math.max(3, end[0] - start[0]), height }, { x: params.coordSys.x, y: params.coordSys.y, width: params.coordSys.width, height: params.coordSys.height }), style: api.style({ fill: palette[categoryIndex % palette.length] }) };
}

function renderFacilities() {
  const facilities = state.data.facilities;
  const byStatus = groupCount(facilities, "status");
  chart("facilityChart").setOption({
    backgroundColor: "transparent",
    tooltip: { trigger: "item" },
    series: [{ type: "pie", radius: ["48%", "76%"], center: ["50%", "54%"], roseType: "radius", data: Object.entries(byStatus).map(([name, value], index) => ({ name: translateStatus(name), value, itemStyle: { color: palette[index % palette.length] } })), label: { color: "#d8e8f7" } }],
  }, true);
}

function renderStrategy() {
  const matrix = state.data.matrix;
  chart("strategyChart").setOption({
    backgroundColor: "transparent",
    tooltip: { trigger: "axis" },
    radar: { indicator: ["生命安全", "排涝控制", "物流可行", "经济保护", "响应速度"].map((name) => ({ name, max: 100 })), axisName: { color: "#c6d6e5" }, splitLine: { lineStyle: { color: "rgba(255,255,255,.12)" } }, splitArea: { areaStyle: { color: ["rgba(85,234,212,.02)", "rgba(79,195,255,.04)"] } } },
    series: [{ type: "radar", data: matrix.slice(0, 4).map((row, index) => ({ name: translateStrategy(row.strategy, row.label), value: [row.life_safety, row.flood_control, row.logistics_feasibility, row.economic_protection, row.speed], areaStyle: { opacity: 0.08 }, lineStyle: { width: 2 }, itemStyle: { color: palette[index % palette.length] } })) }],
    legend: { bottom: 0, textStyle: { color: "#c6d6e5" } },
  }, true);
}

function renderActions() {
  document.getElementById("actionBoard").innerHTML = state.data.actions.slice(0, 9).map((action) => `
    <article class="action-card">
      <small class="badge">${action.phase} · ${translateOwner(action.owner)}</small>
      <b>${translateTarget(action.target)} · ${translateActionType(action.action_type)}</b>
      <span>${translateRationale(action.rationale)}</span>
    </article>`).join("");
}

function renderRoutes() {
  const { routes, depots, facilities, zones, summary } = state.data;
  const routeGroups = groupBy(routes, "order_id");
  const routeSeries = Object.entries(routeGroups).slice(0, 12).map(([orderId, points], index) => ({
    name: orderId,
    type: "line",
    coordinateSystem: "cartesian2d",
    showSymbol: false,
    smooth: false,
    lineStyle: { width: 1.8, opacity: 0.62, color: palette[index % palette.length] },
    emphasis: { lineStyle: { width: 4, opacity: 1 } },
    data: points.sort((a, b) => a.seq - b.seq).map((point) => [point.x_m / 1000, point.y_m / 1000, point.depth_m, point.hazard_index]),
  }));
  const colsKm = (summary.region.cols * summary.region.cell_size_m) / 1000;
  const rowsKm = (summary.region.rows * summary.region.cell_size_m) / 1000;
  chart("routeChart").setOption({
    backgroundColor: "transparent",
    animationDuration: 900,
    tooltip: { trigger: "item", formatter: routeTooltip },
    grid: { left: 44, right: 24, top: 18, bottom: 42 },
    xAxis: { type: "value", min: 0, max: colsKm, name: "公里", splitLine: { lineStyle: { color: "rgba(255,255,255,.08)" } } },
    yAxis: { type: "value", min: 0, max: rowsKm, inverse: true, name: "公里", splitLine: { lineStyle: { color: "rgba(255,255,255,.08)" } } },
    series: [
      ...routeSeries,
      { name: "风险分区", type: "scatter", symbolSize: (value) => 12 + value[2] * 24, data: zones.slice(0, 10).map((z) => [z.x_m / 1000, z.y_m / 1000, z.priority_score, z.zone_id, translateRisk(z.risk_level)]), itemStyle: { color: "#ff6b86" } },
      { name: "仓库", type: "scatter", symbol: "rect", symbolSize: 13, data: depots.map((d) => [d.x_m / 1000, d.y_m / 1000, d.depot_id, translateStatus(d.status)]), itemStyle: { color: "#55ead4" } },
      { name: "关键设施", type: "scatter", symbol: "triangle", symbolSize: 14, data: facilities.map((f) => [f.x_m / 1000, f.y_m / 1000, f.facility_id, translateStatus(f.status), translateFacilityType(f.type)]), itemStyle: { color: "#ffcb6b" } },
    ],
  }, true);
}

function routeTooltip(params) {
  if (params.seriesType === "line") return `${params.seriesName}<br>水深 ${fmt.format(params.data[2])} m<br>危险度 ${fmt.format(params.data[3])}`;
  if (params.seriesName === "风险分区") return `${params.data[3]} · ${params.data[4]}<br>优先级 ${fmt.format(params.data[2])}`;
  if (params.seriesName === "仓库") return `${params.data[2]} · ${params.data[3]}`;
  return `${params.data[2]} · ${params.data[4]}<br>状态 ${params.data[3]}`;
}

function renderShelters() {
  const rows = state.data.shelters.slice(0, 8);
  document.getElementById("shelterBoard").innerHTML = rows.length ? rows.map((row) => `
    <article class="mini-card">
      <b>${row.zone_id} → ${row.shelter_id}</b>
      <span>转移 ${intFmt.format(row.evacuation_people)} 人 · 距离 ${fmt.format(row.distance_km)} km</span>
      <em>容量 ${intFmt.format(row.available_capacity_people)} · ${translateStatus(row.shelter_status)}</em>
    </article>`).join("") : `<article class="empty-card">暂无避难所转移建议</article>`;
}

function renderDepots() {
  document.getElementById("depotBoard").innerHTML = state.data.depots.map((depot) => `
    <article class="mini-card">
      <b>${depot.depot_id} · ${translateStatus(depot.status)}</b>
      <span>救援队 ${fmt.format(depot.available_rescue_team)} / 救济包 ${fmt.format(depot.available_relief_pack)} / 泵 ${fmt.format(depot.available_pump)}</span>
      <em>水深 ${fmt.format(depot.depth_m)} m</em>
    </article>`).join("");
}

function renderTriggers() {
  document.getElementById("triggerBoard").innerHTML = state.data.triggers.map((trigger) => `
    <article class="trigger-card ${trigger.active ? "active" : ""}">
      <b>${translateTrigger(trigger.trigger)}</b>
      <span>${translateTriggerCondition(trigger.condition)}</span>
      <em>${translateCurrentValue(trigger.current_value)} · ${translateRecommendation(trigger.recommendation)}</em>
    </article>`).join("");
}

function refreshDiagnosticImage() {
  document.getElementById("diagnosticImage").src = `/api/scenario-map?t=${Date.now()}`;
}

function selectZone(zoneId) {
  state.selectedZone = zoneId;
  const zone = state.data.zones.find((item) => item.zone_id === zoneId);
  renderRisk();
  if (zone) toast(`${zone.zone_id}：${translateRisk(zone.risk_level)}，优先分 ${fmt.format(zone.priority_score)}，影响 ${intFmt.format(zone.affected_people)} 人`);
}

async function runScenario() {
  if (state.loading) return;
  state.loading = true;
  setStatus("模型运行中，正在重算洪水与调度方案…");
  document.getElementById("runBtn").disabled = true;
  try {
    await getJson("/api/run-scenario", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(readScenarioForm()) });
    toast("新情景已生成，正在刷新驾驶舱");
    await loadAll();
  } catch (error) {
    showError(error);
  } finally {
    state.loading = false;
    document.getElementById("runBtn").disabled = false;
  }
}

function readScenarioForm() {
  return {
    scenario: document.getElementById("scenarioSelect").value,
    rows: Number(document.getElementById("rowsInput").value),
    cols: Number(document.getElementById("colsInput").value),
    seed: Number(document.getElementById("seedInput").value),
    rainfall_seed: Number(document.getElementById("rainSeedInput").value),
    duration_h: Number(document.getElementById("durationInput").value),
  };
}

function syncScenarioForm(summary) {
  document.getElementById("scenarioSelect").value = summary.rainfall.scenario ?? "extreme";
  document.getElementById("rowsInput").value = summary.region.rows ?? 90;
  document.getElementById("colsInput").value = summary.region.cols ?? 90;
  document.getElementById("durationInput").value = summary.rainfall.duration_h ?? 6;
  updateDurationLabel();
}

async function showBrief() {
  const text = await fetch("/api/decision-brief").then((response) => response.text());
  document.getElementById("briefContent").textContent = text;
  document.getElementById("briefDialog").showModal();
}

function groupCount(rows, key) {
  return rows.reduce((acc, row) => ({ ...acc, [row[key]]: (acc[row[key]] || 0) + 1 }), {});
}
function groupBy(rows, key) {
  return rows.reduce((acc, row) => {
    const groupKey = row[key];
    acc[groupKey] = acc[groupKey] || [];
    acc[groupKey].push(row);
    return acc;
  }, {});
}
function translateScenario(value) { return scenarioLabels[value] ?? (value === "demo" ? "示例" : value); }
function translateResource(value) { return resourceLabels[value] ?? value; }
function translateStatus(value) { return statusLabels[value] ?? value; }
function translateRisk(value) { return riskLabels[value] ?? value; }
function translateStrategy(value, fallback) { return strategyLabels[value] ?? strategyLabels[fallback] ?? fallback ?? value; }
function translateFacilityType(value) { return facilityTypeLabels[value] ?? value; }
function translateActionType(value) { return actionTypeLabels[value] ?? value; }
function translateTrigger(value) { return triggerLabels[value] ?? value; }
function translateTriggerCondition(value) { return triggerConditionLabels[value] ?? value; }
function translateRecommendation(value) { return recommendationLabels[value] ?? value; }
function translateCurrentValue(value) {
  if (!value) return value;
  return String(value)
    .replace("people", "人")
    .replace("orders", "个任务")
    .replace("facilities", "个设施")
    .replace("Balanced response", "均衡响应")
    .replace("Life safety first", "生命安全优先")
    .replace("Drainage stabilization", "排涝稳定优先")
    .replace("External support", "外援升级");
}
function translateOwner(value) {
  return { "Emergency command": "应急指挥部", "Field operations": "现场处置组", "Logistics group": "后勤保障组", Logistics: "后勤保障组", "Evacuation group": "疏散安置组", Shelter: "避难安置组", Infrastructure: "基础设施组" }[value] ?? value;
}
function translateTarget(value) {
  if (value === "Incident command post") return "现场指挥部";
  if (value === "External mobile pump support") return "外部移动排涝支援";
  if (value === "Traffic engineering detour team") return "交通工程绕行小组";
  if (value === "Backup service capacity") return "备用服务能力";
  if (value === "Assigned shelters") return "已分配避难所";
  return value;
}
function translateResponseLevel(value) {
  if (!value) return value;
  return value
    .replace("Level I - catastrophic emergency response", "Ⅰ级：特别重大应急响应")
    .replace("Level II - major emergency response", "Ⅱ级：重大应急响应")
    .replace("Level III - enhanced monitoring", "Ⅲ级：强化监测响应")
    .replace("Level IV - routine monitoring", "Ⅳ级：常规监测响应");
}
function translateRationale(value) {
  if (!value) return value;
  return value
    .replace("Recommended strategy is Balanced response with response level driven by hazard and logistics indicators.", "系统建议采用均衡响应策略，响应等级由灾害强度与物流保障指标共同驱动。")
    .replace(/Priority score ([0-9.]+), affected people ([0-9]+), max depth ([0-9.]+) m\./, "优先级 $1，受影响人口 $2 人，最大水深 $3 m。")
    .replace(/Send ([0-9.]+) ([a-z_]+) from (D\d+) to zone ([0-9-]+); ETA ([0-9.]+) min if routed\./, (_, quantity, resource, depot, zone, eta) => `从 ${depot} 向 ${zone} 分区派出 ${quantity} 个${translateResource(resource)}；如路线可通，预计 ${eta} 分钟到达。`)
    .replace(/Open assigned shelters for approximately ([0-9]+) evacuees and monitor remaining capacity\./, "开放已分配避难所，接纳约 $1 名转移人员，并持续监测剩余容量。")
    .replace("Unmet pump demand exists; external drainage resources should be requested.", "存在排涝泵缺口，应请求外部排涝资源。")
    .replace("Manual routing orders exist; traffic and engineering team should verify detours.", "存在需人工改线任务，交通与工程队应核验绕行方案。")
    .replace("Offline or limited critical facilities require service continuity action.", "离线或受限关键设施需要采取服务连续性保障措施。");
}
function gradient(a, b) { return new echarts.graphic.LinearGradient(0, 0, 1, 0, [{ offset: 0, color: a }, { offset: 1, color: b }]); }
function layerColor(layer) {
  return {
    depth_m: ["#08182c", "#1d6fb8", "#55ead4", "#ffe082"],
    hazard_index: ["#101827", "#4530a0", "#d64f9b", "#ffcb6b"],
    rainfall_mm: ["#071a2f", "#2369c9", "#57d6ff", "#f2fbff"],
    affected_people: ["#101827", "#195e50", "#6ee7a8", "#ffcb6b"],
  }[layer];
}
function setStatus(text) { document.getElementById("statusText").textContent = text; }
function toast(text) { const el = document.getElementById("toast"); el.textContent = text; el.classList.add("show"); setTimeout(() => el.classList.remove("show"), 2800); }
function showError(error) { console.error(error); setStatus(`错误：${error.message}`); toast(error.message); }
function updateDurationLabel() { document.getElementById("durationValue").textContent = `${Number(document.getElementById("durationInput").value).toFixed(1)} h`; }

window.addEventListener("resize", () => charts.forEach((instance) => instance.resize()));
document.getElementById("refreshBtn").addEventListener("click", () => loadAll().catch(showError));
document.getElementById("runBtn").addEventListener("click", runScenario);
document.getElementById("briefBtn").addEventListener("click", () => showBrief().catch(showError));
document.getElementById("closeBrief").addEventListener("click", () => document.getElementById("briefDialog").close());
document.getElementById("durationInput").addEventListener("input", updateDurationLabel);
document.querySelectorAll("#layerTabs button").forEach((button) => button.addEventListener("click", () => {
  document.querySelectorAll("#layerTabs button").forEach((item) => item.classList.toggle("active", item === button));
  state.layer = button.dataset.layer;
  loadGrid().catch(showError);
}));

loadAll().catch(showError);
