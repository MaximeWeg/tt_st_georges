// Statistics page: load data/index.json, then the selected report.
const getElement = id => document.getElementById(id);
const PERIOD_IDS = ["first-half", "second-half", "total"];
const STATS_PASSWORD = "ttsg";

let index = null;
let report = null;
let chart = null;
let selectedTableColumns = null;
let sortState = { key: "win_ratio", direction: -1 };

const formatNumber = (value, decimalPlaces = 1) =>
  value == null
    ? "\u2014"
    : value.toLocaleString(I18n.getLocale(), {
        minimumFractionDigits: decimalPlaces,
        maximumFractionDigits: decimalPlaces,
      });

const formatSignedNumber = (value, decimalPlaces = 1) =>
  value == null
    ? "\u2014"
    : (value > 0 ? "+" : "") + formatNumber(value, decimalPlaces);

const formatDate = isoDate =>
  new Date(`${isoDate}T12:00:00`).toLocaleDateString(I18n.getLocale(), {
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
  });

const formatMonth = month =>
  new Date(`${month}-01T12:00:00`).toLocaleDateString(I18n.getLocale(), {
    month: "long",
    year: "numeric",
  });

function createElement(tagName, attributes = {}, ...children) {
  const element = document.createElement(tagName);

  for (const [name, value] of Object.entries(attributes)) {
    if (name === "class") {
      element.className = value;
    } else {
      element.setAttribute(name, value);
    }
  }

  for (const child of children) {
    if (child != null) {
      element.append(child);
    }
  }

  return element;
}

function readHash() {
  const [season, period] = location.hash.slice(1).split("/");
  return { season, period };
}

function renderMonthlySelector(season, period) {
  const available = index.seasons[season] || {};
  const monthlyReports = Object.keys(available)
    .filter(periodId => periodId.startsWith("monthly-"))
    .sort();
  const monthlySelect = getElement("monthly-report");
  monthlySelect.replaceChildren(
    createElement("option", { value: "" }, I18n.get("select_monthly_report")),
    ...monthlyReports.map(periodId =>
      createElement(
        "option",
        { value: periodId },
        formatMonth(periodId.slice("monthly-".length)),
      ),
    ),
  );
  getElement("monthly-controls").hidden = monthlyReports.length === 0;
  monthlySelect.value =
    period && period.startsWith("monthly-") ? period : "";
}

function chooseDefaultPeriod(season) {
  const available = index.seasons[season] || {};
  const finalized = ["total", "second-half", "first-half"].filter(
    period => available[period] && !available[period].provisional,
  );

  return finalized[0] ||
    PERIOD_IDS.find(period => available[period]) ||
    null;
}

async function displayReport(season, period) {
  const available = index.seasons[season] || {};
  renderMonthlySelector(season, period);
  getElement("season").value = season;

  for (const tab of document.querySelectorAll(".tabs button")) {
    const periodId = tab.dataset.period;
    tab.disabled = !available[periodId];
    tab.setAttribute("aria-selected", String(periodId === period));
  }

  if (!period || !available[period]) {
    showEmptyState();
    return;
  }

  history.replaceState(null, "", `#${season}/${period}`);

  try {
    const response = await fetch(
      `${available[period].file}?v=${available[period].generated}`,
    );
    if (!response.ok) {
      throw new Error(String(response.status));
    }
    report = await response.json();
  } catch {
    showEmptyState(I18n.get("report_load_error"));
    return;
  }

  renderReport();
}

function showEmptyState(message) {
  getElement("content").hidden = true;
  getElement("banner").replaceChildren();
  getElement("status").textContent = "";
  getElement("banner").append(
    createElement(
      "p",
      { class: "error" },
      message ||
        I18n.get("no_report"),
    ),
  );
}

function buildReportNotes(meta) {
  const notes = [];
  if (meta.matches_through) {
    notes.push(
      I18n.get("matches_cutoff_note").replace(
        "{date}",
        formatDate(meta.matches_through),
      ),
    );
  }
  if (meta.points_updated_on) {
    notes.push(
      I18n.get("points_update_note").replace(
        "{date}",
        formatDate(meta.points_updated_on),
      ),
    );
  } else if (meta.points_update_range) {
    notes.push(
      I18n.get("points_update_range_note")
        .replace("{from}", formatDate(meta.points_update_range[0]))
        .replace("{to}", formatDate(meta.points_update_range[1])),
    );
  }
  if (meta.ranking_observed_on) {
    notes.push(
      I18n.get("ranking_observation_note").replace(
        "{date}",
        formatDate(meta.ranking_observed_on),
      ),
    );
  } else if (meta.ranking_history_available === false) {
    notes.push(I18n.get("historical_ranking_unavailable"));
  }
  if (
    meta.points_delta_sources?.includes("match_delta_backtracking") ||
    meta.snapshot_source?.includes("match-delta backtracking")
  ) {
    notes.push(I18n.get("match_backtracking_note"));
  }
  if (meta.manual_point_correction_count) {
    notes.push(I18n.get("manual_point_correction_note"));
  }
  return notes;
}

function renderReport(preserveExportSelection = false) {
  const meta = report.meta;
  getElement("content").hidden = false;
  const selectedPeriod = readHash().period;
  const periodLabel =
    (selectedPeriod && selectedPeriod.startsWith("monthly-")
      ? formatMonth(selectedPeriod.slice("monthly-".length))
      : I18n.get("period_labels")[selectedPeriod]) ||
    meta.label;
  getElement("status").textContent =
    `${periodLabel} ${meta.season}: ${I18n.get("matches_from")} ${formatDate(meta.from)} ` +
    `${I18n.get("matches_to")} ${formatDate(meta.to)}, ${meta.player_count} ` +
    `${I18n.get("players_with_match")}.`;

  const reportNotes = buildReportNotes(meta);

  getElement("banner").replaceChildren(
    createElement(
      "p",
      { class: "banner" },
      meta.provisional
        ? `${I18n.get("provisional_report")}: ${I18n.get("data_stopped")} ${formatDate(meta.generated)}. ` +
          `${I18n.get("will_publish_on")} ${formatDate(meta.publication)}.`
        : `${I18n.get("final_report")}, ${I18n.get("published_on")} ${formatDate(meta.publication)}.`,
    ),
    meta.period.startsWith("monthly-")
      ? createElement("p", { class: "report-note" }, I18n.get("promotion_note"))
      : null,
    reportNotes.length
      ? createElement("p", { class: "report-note" }, reportNotes.join(" "))
      : null,
  );

  renderAwards();
  renderChart();
  renderTable();
  renderExportControls(preserveExportSelection);
}

function renderAwards() {
  const awardsContainer = getElement("awards");
  awardsContainer.replaceChildren();

  for (const [awardId, award] of Object.entries(report.awards)) {
    const winner = award.top[0];
    const awardTitle = I18n.get("award_titles")[awardId] || award.title;
    const article = createElement("article", {}, createElement("h3", {}, awardTitle));

    if (!winner) {
      article.append(
        createElement(
          "p",
          { class: "detail" },
          I18n.get("not_enough_matches"),
        ),
      );
    } else {
      const winnerDisplay =
        awardId === "winning_streak"
          ? `${winner.value} ${I18n.get("wins_word")}`
          : winner.display;
      article.append(
        createElement("p", { class: "winner" }, winner.name),
        createElement("p", { class: "value" }, winnerDisplay),
      );

      const list = createElement("ol", {});
      for (const player of award.top) {
        const playerDisplay =
          awardId === "winning_streak"
            ? `${player.value} ${I18n.get("wins_word")}`
            : player.display;
        list.append(
          createElement(
            "li",
            {},
            createElement("span", {}, player.name),
            createElement("b", {}, playerDisplay),
          ),
        );
      }

      article.append(
        createElement(
          "details",
          {},
          createElement("summary", {}, I18n.get("view_top_five")),
          list,
        ),
      );
    }

    const awardRules = I18n.get("award_rules");
    article.append(
      createElement("p", { class: "rule" }, awardRules[awardId] || award.rule),
    );
    awardsContainer.append(article);
  }
}

const METRICS = {
  win_ratio: {
    value: player => player.win_ratio == null ? null : player.win_ratio * 100,
    labelKey: "win_loss_ratio",
  },
  points_taken: {
    value: player => player.points_taken,
    labelKey: "points_taken",
  },
  match_points_delta: {
    value: player => player.match_points_delta,
    labelKey: "match_point_delta",
  },
  progression_percent: {
    value: player => player.progression_percent,
    labelKey: "progression",
  },
  matches: {
    value: player => player.matches,
    labelKey: "matches_played",
  },
  snapshot_points_delta: {
    value: player => player.snapshot_points_delta,
    labelKey: "monthly_points_change",
  },
  points_reconciliation_delta: {
    value: player => player.points_reconciliation_delta,
    labelKey: "points_reconciliation",
  },
};

function renderChart() {
  const metric = METRICS[getElement("metric").value];
  const metricLabel = I18n.get(metric.labelKey);
  const lines = report.players
    .map(player => ({ name: player.name, value: metric.value(player) }))
    .filter(line => line.value != null)
    .sort((left, right) => right.value - left.value);

  getElement("chart-zone").style.height =
    `${Math.max(300, lines.length * 26 + 60)}px`;

  const styles = getComputedStyle(document.documentElement);
  const tableColor = styles.getPropertyValue("--table").trim();
  const ballColor = styles.getPropertyValue("--ball").trim();
  const textColor = styles.getPropertyValue("--ink").trim();
  const gridColor = styles.getPropertyValue("--line").trim();

  if (chart) {
    chart.destroy();
  }

  chart = new Chart(getElement("chart"), {
    type: "bar",
    data: {
      labels: lines.map(line => line.name),
      datasets: [{
        label: metricLabel,
        data: lines.map(line => line.value),
        backgroundColor: lines.map((line, index) =>
          index === 0 ? ballColor : tableColor),
      }],
    },
    options: {
      indexAxis: "y",
      maintainAspectRatio: false,
      plugins: { legend: { display: false } },
      scales: {
        x: { ticks: { color: textColor }, grid: { color: gridColor } },
        y: {
          ticks: { color: textColor, autoSkip: false },
          grid: { display: false },
        },
      },
    },
  });
}

const TABLE_COLUMNS = [
  { key: "name", titleKey: "player", text: true, value: player => player.name },
  {
    key: "ranking",
    titleKey: "class_observed",
    text: true,
    value: player => player.ranking,
    render: player =>
      player.ranking
        ? createElement("span", { class: "ranking" }, player.ranking)
        : "\u2014",
  },
  {
    key: "base_points",
    titleKey: "starting_points",
    value: player => player.base_points,
    render: player =>
      formatNumber(
        player.base_points,
        player.points_delta_source === "manual_point_correction" ? 2 : 1,
      ),
  },
  {
    key: "current_points",
    titleKey: "current_points",
    value: player => player.current_points,
    render: player =>
      formatNumber(
        player.current_points,
        player.points_delta_source === "manual_point_correction" ? 2 : 1,
      ),
  },
  {
    key: "points_reconciliation_delta",
    titleKey: "points_reconciliation",
    value: player => player.points_reconciliation_delta,
    signed: true,
    render: player => formatSignedNumber(player.points_reconciliation_delta),
  },
  {
    key: "points_delta_source",
    titleKey: "points_source",
    text: true,
    value: player => player.points_delta_source,
    render: player =>
      player.points_delta_source
        ? I18n.get(`points_source_${player.points_delta_source}`)
        : "\u2014",
  },
  {
    key: "ranking_previous",
    titleKey: "previous_ranking",
    text: true,
    value: player => player.ranking_previous,
    render: player =>
      player.ranking_previous
        ? createElement("span", { class: "ranking" }, player.ranking_previous)
        : "\u2014",
  },
  {
    key: "ranking_trend",
    titleKey: "rank_trend",
    value: player => player.ranking_trend,
    render: player =>
      player.ranking_trend
        ? I18n.get(`rank_trend_${player.ranking_trend}`)
        : "\u2014",
  },
  {
    key: "promotion_estimate",
    titleKey: "promotion_estimate",
    value: player => player.promotion_estimate,
    render: player =>
      player.promotion_estimate
        ? I18n.get(`promotion_${player.promotion_estimate}`)
        : "\u2014",
  },
  { key: "matches", titleKey: "matches", value: player => player.matches },
  { key: "wins", titleKey: "wins", value: player => player.wins },
  { key: "losses", titleKey: "losses", value: player => player.losses },
  {
    key: "win_ratio",
    titleKey: "ratio",
    value: player => player.win_ratio,
    render: player =>
      player.win_ratio == null
        ? "\u2014"
        : `${formatNumber(player.win_ratio * 100, 0)}%`,
  },
  {
    key: "points_taken",
    titleKey: "points_taken",
    value: player => player.points_taken,
    signed: true,
    render: player =>
      formatSignedNumber(
        player.points_taken,
        player.points_delta_source === "manual_point_correction" ? 2 : 1,
      ),
  },
  {
    key: "match_points_delta",
    titleKey: "match_point_delta",
    value: player => player.match_points_delta,
    signed: true,
    render: player => formatSignedNumber(player.match_points_delta),
  },
  {
    key: "progression_percent",
    titleKey: "prog_percent",
    value: player => player.progression_percent,
    signed: true,
    render: player =>
      player.progression_percent == null
        ? "\u2014"
        : `${formatSignedNumber(player.progression_percent)}%`,
  },
  {
    key: "points_since_start",
    titleKey: "points_since_start",
    value: player => player.points_since_start,
    signed: true,
    render: player =>
      formatSignedNumber(
        player.points_since_start,
        player.points_delta_source === "manual_point_correction" ? 2 : 1,
      ),
  },
  {
    key: "match_events",
    titleKey: "event_points",
    text: true,
    value: player => (player.match_events || [])
      .map(event => `${event.date} ${event.location} ${event.points_gained}`)
      .join(" "),
    render: player =>
      (player.match_events || [])
        .map(event =>
          `${formatDate(event.date)} \u2014 ${event.location}: ` +
          `${formatSignedNumber(event.points_gained)} (${event.matches})`,
        )
        .join("; ") || "\u2014",
  },
  {
    key: "performance",
    titleKey: "best_performance",
    value: player =>
      player.best_performance ? player.best_performance.points_gained : null,
    render: player =>
      player.best_performance
        ? `+${formatNumber(player.best_performance.points_gained, 0)}`
        : "\u2014",
  },
  {
    key: "opponent",
    titleKey: "opponent_beaten",
    value: player =>
      player.best_opponent_beaten
        ? player.best_opponent_beaten.opponent_points
        : null,
    render: player =>
      player.best_opponent_beaten
        ? formatNumber(player.best_opponent_beaten.opponent_points, 0)
        : "\u2014",
  },
];

function compareTableValues(left, right) {
  if (left == null) return 1;
  if (right == null) return -1;

  if (typeof left === "string") {
    return left.localeCompare(right, I18n.getLocale());
  }
  return left - right;
}

const DEFAULT_TABLE_COLUMNS = [
  "name",
  "ranking",
  "points_taken",
  "match_points_delta",
  "matches",
  "win_ratio",
];
const TABLE_COLUMNS_STORAGE_KEY = "ttsg-statistics-table-columns";

function readTableColumns() {
  try {
    const stored = JSON.parse(localStorage.getItem(TABLE_COLUMNS_STORAGE_KEY));
    const validKeys = new Set(TABLE_COLUMNS.map(column => column.key));
    const selected = Array.isArray(stored)
      ? stored.filter(key => validKeys.has(key))
      : [];
    return new Set(selected.length ? selected : DEFAULT_TABLE_COLUMNS);
  } catch (error) {
    console.warn("Could not read saved table columns.", error);
    return new Set(DEFAULT_TABLE_COLUMNS);
  }
}

function saveTableColumns() {
  try {
    localStorage.setItem(
      TABLE_COLUMNS_STORAGE_KEY,
      JSON.stringify([...selectedTableColumns]),
    );
  } catch (error) {
    console.warn("Could not save table columns.", error);
  }
}

function renderTableColumnSelector() {
  if (!selectedTableColumns) {
    selectedTableColumns = readTableColumns();
  }
  const options = getElement("table-columns");
  options.replaceChildren();
  for (const column of TABLE_COLUMNS) {
    const checkbox = createElement("input", {
      type: "checkbox",
      name: "table-column",
      value: column.key,
    });
    checkbox.checked = selectedTableColumns.has(column.key);
    checkbox.addEventListener("change", () => {
      if (!checkbox.checked && selectedTableColumns.size === 1) {
        checkbox.checked = true;
        return;
      }
      if (checkbox.checked) {
        selectedTableColumns.add(column.key);
      } else {
        selectedTableColumns.delete(column.key);
      }
      saveTableColumns();
      renderTable();
    });
    options.append(
      createElement(
        "label",
        { class: "selection-option" },
        checkbox,
        createElement("span", {}, I18n.get(column.titleKey)),
      ),
    );
  }
}

function renderTable() {
  renderTableColumnSelector();
  const visibleColumns = TABLE_COLUMNS.filter(column =>
    selectedTableColumns.has(column.key),
  );
  const column =
    visibleColumns.find(item => item.key === sortState.key) ||
    visibleColumns[0];
  sortState.key = column.key;
  const query = getElement("player-filter").value.trim().toLowerCase();
  const players = report.players
    .filter(player => player.name.toLowerCase().includes(query))
    .sort((left, right) => {
      const leftValue = column.value(left);
      const rightValue = column.value(right);
      return compareTableValues(leftValue, rightValue) * sortState.direction;
    });

  const table = getElement("table");
  table.replaceChildren();

  const headerRow = createElement("tr", {});
  for (const tableColumn of visibleColumns) {
    const isSorted = tableColumn.key === sortState.key;
    const header = createElement("th", {
      scope: "col",
      class: tableColumn.text ? "text" : "",
      "aria-sort": isSorted
        ? (sortState.direction > 0 ? "ascending" : "descending")
        : "none",
    });
    const button = createElement(
      "button",
      { type: "button" },
      I18n.get(tableColumn.titleKey),
    );
    button.addEventListener("click", () => {
      sortState = {
        key: tableColumn.key,
        direction: sortState.key === tableColumn.key
          ? -sortState.direction
          : (tableColumn.text ? 1 : -1),
      };
      renderTable();
    });
    header.append(button);
    headerRow.append(header);
  }
  table.append(createElement("thead", {}, headerRow));

  const tableBody = createElement("tbody", {});
  for (const player of players) {
    const row = createElement("tr", {});
    for (const tableColumn of visibleColumns) {
      const renderedValue = tableColumn.render
        ? tableColumn.render(player)
        : tableColumn.value(player);
      const isPositive = tableColumn.signed && player[tableColumn.key] > 0;
      const isNegative = tableColumn.signed && player[tableColumn.key] < 0;
      const classes = [
        tableColumn.text ? "text" : "",
        isPositive ? "positive" : "",
        isNegative ? "negative" : "",
      ].filter(Boolean).join(" ");

      row.append(
        createElement(
          "td",
          classes ? { class: classes } : {},
          typeof renderedValue === "number"
            ? String(renderedValue)
            : renderedValue,
        ),
      );
    }
    tableBody.append(row);
  }
  table.append(tableBody);
}

function renderExportControls(preserveSelection = false) {
  const selectedLicenses = new Set(
    [...document.querySelectorAll('input[name="export-player"]:checked')]
      .map(input => input.value),
  );
  const selectedStatistics = new Set(
    [...document.querySelectorAll('input[name="export-statistic"]:checked')]
      .map(input => input.value),
  );
  const playerList = getElement("export-players");
  playerList.replaceChildren();
  for (const player of report.players) {
    const checkbox = createElement("input", {
      type: "checkbox",
      name: "export-player",
      value: player.license,
    });
    checkbox.checked =
      !preserveSelection || selectedLicenses.has(player.license);
    playerList.append(
      createElement(
        "label",
        { class: "selection-option" },
        checkbox,
        createElement("span", {}, player.name),
      ),
    );
  }

  const statisticsList = getElement("export-statistics");
  statisticsList.replaceChildren();
  for (const column of TABLE_COLUMNS) {
    const checkbox = createElement("input", {
      type: "checkbox",
      name: "export-statistic",
      value: column.key,
    });
    checkbox.checked =
      !preserveSelection || selectedStatistics.has(column.key);
    statisticsList.append(
      createElement(
        "label",
        { class: "selection-option" },
        checkbox,
        createElement("span", {}, I18n.get(column.titleKey)),
      ),
    );
  }
  getElement("export-feedback").textContent = "";
}

function exportSelectedReport() {
  const selectedLicenses = new Set(
    [...document.querySelectorAll('input[name="export-player"]:checked')]
      .map(input => input.value),
  );
  const selectedColumns = new Set(
    [...document.querySelectorAll('input[name="export-statistic"]:checked')]
      .map(input => input.value),
  );
  const feedback = getElement("export-feedback");

  if (!selectedLicenses.size) {
    feedback.textContent = I18n.get("no_export_players");
    return;
  }
  if (!selectedColumns.size) {
    feedback.textContent = I18n.get("no_export_statistics");
    return;
  }

  const columns = TABLE_COLUMNS.filter(column =>
    selectedColumns.has(column.key),
  );
  const players = report.players.filter(player =>
    selectedLicenses.has(player.license),
  );
  const reportLabel = report.meta.period.startsWith("monthly-")
    ? formatMonth(report.meta.period.slice("monthly-".length))
    : report.meta.label;
  const title = `${report.meta.club_name} - ${reportLabel} ${report.meta.season}`;
  getElement("print-title").textContent = title;
  getElement("print-provenance").textContent =
    buildReportNotes(report.meta).join(" ");

  const table = getElement("print-table");
  table.replaceChildren();
  const header = createElement(
    "tr",
    {},
    ...columns.map(column =>
      createElement("th", {}, I18n.get(column.titleKey)),
    ),
  );
  table.append(createElement("thead", {}, header));
  const body = createElement("tbody", {});
  for (const player of players) {
    body.append(
      createElement(
        "tr",
        {},
        ...columns.map(column =>
          createElement(
            "td",
            {},
            column.render
              ? column.render(player)
              : column.value(player) ?? "\u2014",
          ),
        ),
      ),
    );
  }
  table.append(body);

  const printReport = getElement("print-report");
  printReport.hidden = false;
  window.print();
  printReport.hidden = true;
  feedback.textContent = "";
}

async function initialize() {
  try {
    index = await (
      await fetch(`data/index.json?${Date.now()}`)
    ).json();
  } catch {
    showEmptyState(I18n.get("data_load_error"));
    return;
  }

  const seasons = Object.keys(index.seasons).sort().reverse();
  if (!seasons.length) {
    showEmptyState();
    return;
  }

  for (const season of seasons) {
    getElement("season").append(
      createElement("option", { value: season }, season),
    );
  }

  const hash = readHash();
  const season = seasons.includes(hash.season) ? hash.season : seasons[0];
  const period =
    hash.period && (index.seasons[season] || {})[hash.period]
      ? hash.period
      : chooseDefaultPeriod(season);

  getElement("season").addEventListener("change", event =>
    displayReport(
      event.target.value,
      chooseDefaultPeriod(event.target.value),
    ),
  );

  for (const tab of document.querySelectorAll(".tabs button")) {
    tab.addEventListener("click", () =>
      displayReport(getElement("season").value, tab.dataset.period),
    );
  }

  getElement("metric").addEventListener("change", renderChart);
  getElement("player-filter").addEventListener("input", renderTable);
  getElement("reset-table-columns").addEventListener("click", () => {
    selectedTableColumns = new Set(DEFAULT_TABLE_COLUMNS);
    saveTableColumns();
    renderTable();
  });
  getElement("monthly-report").addEventListener("change", event => {
    if (event.target.value) {
      displayReport(getElement("season").value, event.target.value);
    }
  });
  getElement("select-all-players").addEventListener("click", () => {
    document.querySelectorAll('input[name="export-player"]')
      .forEach(input => { input.checked = true; });
  });
  getElement("clear-players").addEventListener("click", () => {
    document.querySelectorAll('input[name="export-player"]')
      .forEach(input => { input.checked = false; });
  });
  getElement("export-pdf").addEventListener("click", exportSelectedReport);
  window.addEventListener("hashchange", () => {
    const hashState = readHash();
    if (
      index.seasons[hashState.season] &&
      index.seasons[hashState.season][hashState.period]
    ) {
      displayReport(hashState.season, hashState.period);
    }
  });

  displayReport(season, period);
}

function initializeAccess() {
  const form = getElement("stats-access-form");
  const passwordInput = getElement("password");
  const accessError = getElement("access-error");

  passwordInput.addEventListener("input", () => {
    accessError.hidden = true;
    passwordInput.removeAttribute("aria-invalid");
  });

  form.addEventListener("submit", event => {
    event.preventDefault();
    if (passwordInput.value !== STATS_PASSWORD) {
      accessError.hidden = false;
      passwordInput.setAttribute("aria-invalid", "true");
      passwordInput.focus();
      return;
    }

    getElement("stats-lock").hidden = true;
    getElement("protected-stats").hidden = false;
    initialize();
  });
}

I18n.initialize();
document.addEventListener("languagechange", () => {
  if (report) {
    const hash = readHash();
    renderMonthlySelector(hash.season, hash.period);
    renderReport(true);
  }
});
initializeAccess();
