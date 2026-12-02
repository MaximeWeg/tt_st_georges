// Statistics page: load data/index.json, then the selected report.
const getElement = id => document.getElementById(id);
const PERIOD_IDS = ["midseason", "second-half", "total"];
const STATS_PASSWORD = "ttsg";

let index = null;
let report = null;
let chart = null;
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

function chooseDefaultPeriod(season) {
  const available = index.seasons[season] || {};
  const finalized = ["total", "second-half", "midseason"].filter(
    period => available[period] && !available[period].provisional,
  );

  return finalized[0] ||
    PERIOD_IDS.find(period => available[period]) ||
    null;
}

async function displayReport(season, period) {
  const available = index.seasons[season] || {};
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

function renderReport() {
  const meta = report.meta;
  getElement("content").hidden = false;
  const periodLabel =
    I18n.get("period_labels")[readHash().period] ||
    meta.label;
  getElement("status").textContent =
    `${periodLabel} ${meta.season}: ${I18n.get("matches_from")} ${formatDate(meta.from)} ` +
    `${I18n.get("matches_to")} ${formatDate(meta.to)}, ${meta.player_count} ` +
    `${I18n.get("players_with_match")}.`;

  getElement("banner").replaceChildren(
    createElement(
      "p",
      { class: "banner" },
      meta.provisional
        ? `${I18n.get("provisional_report")}: ${I18n.get("data_stopped")} ${formatDate(meta.generated)}. ` +
          `${I18n.get("will_publish_on")} ${formatDate(meta.publication)}.`
        : `${I18n.get("final_report")}, ${I18n.get("published_on")} ${formatDate(meta.publication)}.`,
    ),
  );

  renderAwards();
  renderChart();
  renderTable();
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
    value: player => player.win_ratio * 100,
    labelKey: "win_loss_ratio",
  },
  points_taken: {
    value: player => player.points_taken,
    labelKey: "points_taken",
  },
  progression_percent: {
    value: player => player.progression_percent,
    labelKey: "progression",
  },
  matches: {
    value: player => player.matches,
    labelKey: "matches_played",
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
    titleKey: "ranking",
    text: true,
    value: player => player.ranking,
    render: player =>
      createElement("span", { class: "ranking" }, player.ranking),
  },
  { key: "matches", titleKey: "matches", value: player => player.matches },
  { key: "wins", titleKey: "wins", value: player => player.wins },
  { key: "losses", titleKey: "losses", value: player => player.losses },
  {
    key: "win_ratio",
    titleKey: "ratio",
    value: player => player.win_ratio,
    render: player => `${formatNumber(player.win_ratio * 100, 0)}%`,
  },
  {
    key: "points_taken",
    titleKey: "points_taken",
    value: player => player.points_taken,
    signed: true,
    render: player => formatSignedNumber(player.points_taken),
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

function renderTable() {
  const column =
    TABLE_COLUMNS.find(item => item.key === sortState.key) ||
    TABLE_COLUMNS[0];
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
  for (const tableColumn of TABLE_COLUMNS) {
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
    for (const tableColumn of TABLE_COLUMNS) {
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
    renderReport();
  }
});
initializeAccess();
