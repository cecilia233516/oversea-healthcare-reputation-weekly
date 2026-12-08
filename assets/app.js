(() => {
  "use strict";

  const data = JSON.parse(document.getElementById("reputation-data").textContent);
  const themes = ["友好", "服务", "交通便利", "价格", "环境设施", "等候时间", "医患沟通", "治疗体验"];
  const state = { view: "locations", search: "", country: "all", status: "all", sort: "rating-desc" };
  const $ = (id) => document.getElementById(id);
  const groupByEntity = Object.fromEntries((data.entities || []).map((item) => [item.entity, item.group]));
  const statusLabels = { ok: "本周成功", baseline: "历史基线", stale: "旧值保留", error: "待采集", partial: "部分成功", not_applicable: "集团不适用", unconfigured: "本轮未采集" };

  function escapeHtml(value) {
    return String(value ?? "").replace(/[&<>'"]/g, (char) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", "'": "&#39;", '"': "&quot;" }[char]));
  }

  function number(value) {
    return value === null || value === undefined ? "—" : Number(value).toLocaleString("zh-CN");
  }

  function rating(value) {
    return value === null || value === undefined ? "—" : Number(value).toFixed(1);
  }

  function dateTime(value) {
    if (!value) return "尚未成功";
    const parsed = new Date(value);
    if (Number.isNaN(parsed.getTime())) return String(value);
    return new Intl.DateTimeFormat("zh-CN", { timeZone: "Asia/Shanghai", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hour12: false }).format(parsed) + " CST";
  }

  function delta(value, suffix = "") {
    if (value === null || value === undefined) return '<span class="delta na">—</span><span class="cell-note">待对比</span>';
    const numeric = Number(value);
    const className = numeric > 0 ? "up" : numeric < 0 ? "down" : "flat";
    const arrow = numeric > 0 ? "↗" : numeric < 0 ? "↘" : "→";
    const sign = numeric > 0 ? "+" : "";
    return `<span class="delta ${className}"><span aria-hidden="true">${arrow}</span>${sign}${numeric.toLocaleString("zh-CN")}${suffix}</span>`;
  }

  function statusBadge(status) {
    return `<span class="status-badge ${escapeHtml(status)}">${escapeHtml(statusLabels[status] || status || "未知")}</span>`;
  }

  function initializeOverview() {
    const stats = data.stats || {};
    const globalStatus = data.status || "unconfigured";
    $("runStatus").className = `status-badge ${globalStatus}`;
    $("runStatus").textContent = globalStatus === "baseline" ? "历史基线" : globalStatus === "ok" ? "本周已更新" : globalStatus === "partial" ? "部分更新" : globalStatus === "failed" ? "本轮失败" : "等待采集";
    $("ratedBig").textContent = number(stats.ratedLocations);
    $("ratedTotal").textContent = `/ ${number(stats.locations)}`;
    $("dataDate").textContent = data.date || "—";
    $("runSuccess").textContent = `${number(stats.successfulThisRun)} / ${number(stats.attemptedThisRun)}`;
    $("runMode").textContent = data.ratingsOnly ? "仅评分与评论总数" : "评分 + 评论主题";
    $("dataSource").textContent = data.source || "来源待确认";
    $("metricEntities").textContent = number(stats.entities);
    $("metricLocations").textContent = number(stats.locations);
    const keywordsUnavailable = ["ratings_only", "awaiting_reviews", "failed"].includes(data.keywordsStatus);
    $("metricNew").textContent = keywordsUnavailable ? "—" : number(data.newReviewCount);
    $("metricUp").textContent = number(stats.ratingIncreases);
    $("metricDown").textContent = number(stats.ratingDecreases);
    $("metricNewNote").textContent = data.keywordsStatus === "ratings_only" ? "本轮仅评分，未采集评论" : data.keywordsStatus === "awaiting_reviews" ? "等待首次评论采集" : data.keywordsStatus === "failed" ? "评论采集未成功" : "仅统计首次看到的评论";

    const attempted = Number(stats.attemptedThisRun || 0);
    const successful = Number(stats.successfulThisRun || 0);
    let notice = `最近一次开源采集尝试成功 ${successful} / ${attempted} 个院区。`;
    if (globalStatus === "baseline") {
      notice = `当前展示的是原项目真实历史评分基线，不是本周新采集结果。首次开源单院试跑未返回结果，因此没有生成 0 分、虚假周变化或新增评论；等待后续自动任务更新。`;
    } else if (globalStatus === "failed") {
      notice = `最近一次开源采集未成功（${successful} / ${attempted}）。页面继续保留上一份真实数据并标记旧值；本轮没有生成新评分或新评论。`;
    } else if (globalStatus === "partial") {
      notice = `本轮仅部分院区更新成功（${successful} / ${attempted}）。失败院区保留旧真实值并明确标记，其他院区的评分和关键词正常更新。`;
    } else if (globalStatus === "ok") {
      notice = `本轮 ${successful} / ${attempted} 个院区更新成功。周变化只与当前日期之前的最近成功快照比较；没有可比快照时显示“待对比”。`;
      $("baselineNotice").classList.add("ok");
    }
    $("noticeText").textContent = notice;
  }

  function populateCountries() {
    const countries = [...new Set((data.locations || []).map((row) => row.country).filter(Boolean))].sort((a, b) => a.localeCompare(b, "zh-CN"));
    $("countryFilter").insertAdjacentHTML("beforeend", countries.map((country) => `<option value="${escapeHtml(country)}">${escapeHtml(country)}</option>`).join(""));
  }

  function rowsForView() {
    if (state.view === "entities") {
      return (data.entities || []).map((row) => ({ ...row, name: row.entity, isEntity: true }));
    }
    return (data.locations || []).map((row) => ({ ...row, group: groupByEntity[row.entity] || row.entity, isEntity: false }));
  }

  function filteredRows() {
    const query = state.search.trim().toLocaleLowerCase("zh-CN");
    const rows = rowsForView().filter((row) => {
      const haystack = `${row.name || ""} ${row.entity || ""} ${row.group || ""} ${row.country || ""}`.toLocaleLowerCase("zh-CN");
      const statusMatch = state.status === "all" || row.status === state.status || (state.status === "error" && row.status === "partial");
      return (!query || haystack.includes(query)) && (state.country === "all" || row.country === state.country) && statusMatch;
    });
    const nullLast = (value, direction = 1) => value === null || value === undefined ? Number.POSITIVE_INFINITY : direction * Number(value);
    rows.sort((a, b) => {
      if (state.sort === "name") return String(a.name).localeCompare(String(b.name), "zh-CN");
      if (state.sort === "rating-asc") return nullLast(a.rating) - nullLast(b.rating) || String(a.name).localeCompare(String(b.name));
      if (state.sort === "delta-desc") return nullLast(a.ratingDelta, -1) - nullLast(b.ratingDelta, -1) || nullLast(b.rating) - nullLast(a.rating);
      if (state.sort === "count-desc") return nullLast(a.reviewCount, -1) - nullLast(b.reviewCount, -1);
      return nullLast(a.rating, -1) - nullLast(b.rating, -1) || String(a.name).localeCompare(String(b.name));
    });
    return rows;
  }

  function reviewThemesHtml(row) {
    if (row.mode === "group_only") return '<span class="keyword-empty">集团总部不适用</span>';
    if (data.keywordsStatus === "ratings_only") return '<span class="keyword-empty">本轮仅评分，未采集评论</span>';
    if (data.keywordsStatus === "awaiting_reviews") return '<span class="keyword-empty">等待首次评论采集</span>';
    if (data.keywordsStatus === "failed") return '<span class="keyword-empty">评论采集未成功</span>';
    const count = Number(row.newReviewCount || 0);
    if (!count) return '<span class="keyword-empty">本周无新增评论</span>';
    const counts = row.keywords || {};
    const chips = themes.filter((theme) => Number(counts[theme] || 0) > 0)
      .map((theme) => `<span class="keyword-chip">${theme}<strong>${Number(counts[theme])}</strong></span>`).join("");
    return `<div class="review-themes"><span class="review-total">${count} 条新增</span><div class="keyword-chips">${chips || '<span class="keyword-empty">未命中预设主题</span>'}</div></div>`;
  }

  function rowHtml(row) {
    const subtitle = row.isEntity
      ? `${row.country || "—"} · ${row.group || "—"}${row.mode === "locations" ? ` · ${row.locationCount || 0} 个院区` : ""}`
      : `${row.country || "—"} · ${row.group || row.entity}`;
    const ratingValue = row.rating === null || row.rating === undefined
      ? '<span class="rating-number">—</span>'
      : `<span class="rating-number">${rating(row.rating)}</span><span class="rating-max">/ 5</span>`;
    const source = !row.isEntity && row.mapsUrl
      ? `<a class="source-link" href="${escapeHtml(row.mapsUrl)}" target="_blank" rel="noopener noreferrer" aria-label="在 Google Maps 核验 ${escapeHtml(row.name)} 的地点"><span>Google Maps</span><span aria-hidden="true">↗</span></a>`
      : `<span class="no-source">${row.isEntity ? (row.mode === "group_only" ? "无单一评分地点" : "院区加权汇总") : "等待地点匹配"}</span>`;
    const error = row.error ? `<span class="row-error">${escapeHtml(row.error)}</span>` : "";
    const sourceNote = row.source && !row.isEntity ? `<span class="cell-note">${escapeHtml(row.source.replace("Google Maps · ", ""))}</span>` : "";
    const groupNote = row.isEntity && row.note ? `<span class="cell-note">${escapeHtml(row.note)}</span>` : "";
    return `<tr>
      <td data-label="机构 / 地点"><span class="entity-name">${escapeHtml(row.name)}</span><span class="entity-group">${escapeHtml(subtitle)}</span>${groupNote}</td>
      <td data-label="状态">${statusBadge(row.status)}${error}</td>
      <td data-label="当前评分">${ratingValue}</td>
      <td data-label="周评分变化">${delta(row.ratingDelta)}</td>
      <td data-label="评论总数"><span class="count-number">${number(row.reviewCount)}</span></td>
      <td data-label="评论数变化">${delta(row.reviewCountDelta)}</td>
      <td data-label="本周新增评论关键词">${reviewThemesHtml(row)}</td>
      <td data-label="来源 / 操作">${source}${sourceNote}</td>
    </tr>`;
  }

  function renderRows() {
    const rows = filteredRows();
    $("ratingRows").innerHTML = rows.map(rowHtml).join("");
    $("emptyState").hidden = rows.length > 0;
    const total = state.view === "entities" ? (data.entities || []).length : (data.locations || []).length;
    $("resultCount").textContent = `显示 ${rows.length} / ${total} ${state.view === "entities" ? "个实体" : "个院区"}`;
    $("exportCsv").disabled = rows.length === 0;
    $("exportHero").disabled = rows.length === 0;
  }

  function resetFilters() {
    state.search = ""; state.country = "all"; state.status = "all"; state.sort = "rating-desc";
    $("searchInput").value = ""; $("countryFilter").value = "all"; $("statusFilter").value = "all"; $("sortOrder").value = "rating-desc";
    renderRows();
  }

  function csvCell(value) {
    let text = value === null || value === undefined ? "" : String(value);
    if (/^[=+\-@]/.test(text)) text = "'" + text;
    return `"${text.replace(/"/g, '""')}"`;
  }

  function exportCsv() {
    const rows = filteredRows();
    if (!rows.length) return;
    const header = ["视图", "国家或地区", "集团", "机构或院区", "状态", "当前评分", "周评分变化", "评论总数", "评论数变化", "本周新增评论数", "新增评论关键词", "数据日期", "数据来源", "Google Maps 链接", "异常说明"];
    const lines = rows.map((row) => {
      const counts = row.keywords || {};
      const keywordText = themes.filter((theme) => Number(counts[theme] || 0) > 0).map((theme) => `${theme} ${Number(counts[theme])}`).join("；");
      const newReviewValue = ["ratings_only", "awaiting_reviews", "failed"].includes(data.keywordsStatus) ? "" : (row.newReviewCount || 0);
      return [state.view === "entities" ? "集团" : "院区", row.country, row.group, row.name, statusLabels[row.status] || row.status, row.rating, row.ratingDelta, row.reviewCount, row.reviewCountDelta, newReviewValue, keywordText, data.date, row.source || "院区加权汇总", row.mapsUrl || "", row.error || ""].map(csvCell).join(",");
    });
    const blob = new Blob(["\ufeff" + header.map(csvCell).join(",") + "\n" + lines.join("\n")], { type: "text/csv;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url; link.download = `海外医疗患者口碑_${state.view === "entities" ? "集团" : "院区"}_${data.date || "最新"}.csv`;
    document.body.appendChild(link); link.click(); link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  function renderHealth() {
    const stats = data.stats || {};
    const attempted = Number(stats.attemptedThisRun || 0);
    const successful = Number(stats.successfulThisRun || 0);
    $("lastAttempt").textContent = dateTime(data.lastAttemptAt);
    $("lastSuccess").textContent = dateTime(data.lastSuccessfulAt);
    $("successRate").textContent = attempted ? `${Math.round(successful / attempted * 100)}%（${successful} / ${attempted}）` : "尚未尝试";
    $("providerVersion").textContent = data.providerVersion || "";
    const items = [...(data.diagnostics || [])];
    (data.errors || []).forEach((error) => items.push(`${error.location || error.entity}：${error.error}`));
    const waiting = (data.locations || []).filter((row) => row.status === "error").length;
    if (waiting && !(data.errors || []).length) items.push(`${waiting} 个院区尚无真实评分，保持“—”，等待开源采集成功。`);
    if (!items.length) items.push("本轮未记录采集异常。失败重试与旧值保留策略仍然生效。");
    $("diagnosticCount").textContent = `${items.length} 条`;
    $("diagnosticList").innerHTML = items.map((item) => `<li>${escapeHtml(item)}</li>`).join("");
  }

  document.querySelectorAll("[data-view]").forEach((button) => button.addEventListener("click", () => {
    state.view = button.dataset.view;
    document.querySelectorAll("[data-view]").forEach((item) => {
      const active = item === button;
      item.classList.toggle("active", active);
      item.setAttribute("aria-pressed", String(active));
    });
    renderRows();
  }));
  $("searchInput").addEventListener("input", (event) => { state.search = event.target.value; renderRows(); });
  $("countryFilter").addEventListener("change", (event) => { state.country = event.target.value; renderRows(); });
  $("statusFilter").addEventListener("change", (event) => { state.status = event.target.value; renderRows(); });
  $("sortOrder").addEventListener("change", (event) => { state.sort = event.target.value; renderRows(); });
  $("resetFilters").addEventListener("click", resetFilters);
  $("emptyReset").addEventListener("click", resetFilters);
  $("exportCsv").addEventListener("click", exportCsv);
  $("exportHero").addEventListener("click", exportCsv);

  initializeOverview();
  populateCountries();
  renderRows();
  renderHealth();

  if ("serviceWorker" in navigator && /^https?:$/.test(window.location.protocol)) {
    window.addEventListener("load", () => navigator.serviceWorker.register("sw.js").catch(() => {}));
  }
})();
