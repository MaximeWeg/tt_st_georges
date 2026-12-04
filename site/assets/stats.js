// Statistics are fetched from Supabase only after the signed-in user's role is verified.
const getElement = id => document.getElementById(id);
const PERIOD_IDS = ["midseason", "second-half", "total"];

let index = null;
let report = null;
let chart = null;
let supabase = null;
let statisticsControlsInitialized = false;
let currentUser = null;
let mfaFactorId = null;
let passwordRecoveryMode = false;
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
    const [reportResult, playersResult] = await Promise.all([
      supabase
        .from("season_reports")
        .select("meta, awards")
        .eq("season", season)
        .eq("period", period)
        .maybeSingle(),
      supabase
        .from("player_statistics")
        .select("statistics")
        .eq("season", season)
        .eq("period", period),
    ]);

    if (reportResult.error) throw reportResult.error;
    if (playersResult.error) throw playersResult.error;
    if (!reportResult.data) {
      showEmptyState();
      return;
    }

    report = {
      meta: reportResult.data.meta,
      awards: reportResult.data.awards,
      players: playersResult.data.map(row => row.statistics),
    };
  } catch (error) {
    console.error("Could not load the selected season report.", error);
    showEmptyState(`${I18n.get("report_load_error")} ${error.message}`);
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

async function initializeStatistics() {
  const { data: reports, error } = await supabase
    .from("season_reports")
    .select("season, period, meta")
    .order("season", { ascending: false });
  if (error) throw error;

  index = { seasons: {} };
  for (const row of reports) {
    index.seasons[row.season] ??= {};
    index.seasons[row.season][row.period] = {
      label: row.meta.label,
      provisional: row.meta.provisional,
      generated: row.meta.generated,
    };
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

  if (!statisticsControlsInitialized) {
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
      if (!index) return;
      const hashState = readHash();
      if (
        index.seasons[hashState.season] &&
        index.seasons[hashState.season][hashState.period]
      ) {
        displayReport(hashState.season, hashState.period);
      }
    });
    statisticsControlsInitialized = true;
  }

  displayReport(season, period);
}

function showAuthMessage(message, isError = false) {
  const messageElement = getElement("auth-message");
  messageElement.textContent = message;
  messageElement.classList.toggle("error", isError);
  messageElement.hidden = !message;
}

function showMfaMessage(message, isError = false) {
  const messageElement = getElement("mfa-message");
  messageElement.textContent = message;
  messageElement.classList.toggle("error", isError);
  messageElement.hidden = !message;
}

function showPortalMessage(message) {
  const messageElement = getElement("portal-message");
  messageElement.textContent = message;
  messageElement.classList.toggle("error", Boolean(message));
  messageElement.hidden = !message;
}

async function prepareCommitteeMfa() {
  const { data: assurance, error: assuranceError } =
    await supabase.auth.mfa.getAuthenticatorAssuranceLevel();
  if (assuranceError) throw assuranceError;
  if (assurance.currentLevel === "aal2") {
    getElement("committee-mfa").hidden = true;
    return true;
  }

  const { data: factors, error: factorsError } =
    await supabase.auth.mfa.listFactors();
  if (factorsError) throw factorsError;

  const verifiedFactor = factors.totp.find(factor => factor.status === "verified");
  const instructions = getElement("committee-mfa").querySelector(
    "[data-i18n='committee_mfa_setup']",
  );
  if (verifiedFactor) {
    mfaFactorId = verifiedFactor.id;
    getElement("mfa-qr-code").hidden = true;
    getElement("mfa-secret").textContent = "";
    instructions.dataset.i18n = "committee_mfa_verify_prompt";
    instructions.textContent = I18n.get("committee_mfa_verify_prompt");
  } else {
    const { data: enrollment, error: enrollmentError } =
      await supabase.auth.mfa.enroll({
        factorType: "totp",
        friendlyName: "Club committee",
      });
    if (enrollmentError) throw enrollmentError;

    mfaFactorId = enrollment.id;
    getElement("mfa-qr-code").src = enrollment.totp.qr_code;
    getElement("mfa-qr-code").hidden = false;
    getElement("mfa-secret").textContent = enrollment.totp.secret;
    instructions.dataset.i18n = "committee_mfa_setup";
    instructions.textContent = I18n.get("committee_mfa_setup");
  }

  getElement("committee-mfa").hidden = false;
  showMfaMessage("");
  return false;
}

function showPasswordRecovery() {
  passwordRecoveryMode = true;
  clearPrivateData();
  getElement("stats-lock").hidden = false;
  getElement("protected-stats").hidden = true;
  getElement("sign-in-form").hidden = true;
  getElement("reset-request-form").hidden = true;
  getElement("password-reset-form").hidden = false;
  showAuthMessage(I18n.get("choose_new_password"));
}

function clearPrivateData() {
  index = null;
  report = null;
  if (chart) {
    chart.destroy();
    chart = null;
  }
  getElement("season").replaceChildren();
  getElement("awards").replaceChildren();
  getElement("table").replaceChildren();
  getElement("banner").replaceChildren();
  getElement("status").textContent = "";
  getElement("content").hidden = true;
  getElement("committee-contacts").hidden = true;
  getElement("committee-mfa").hidden = true;
  getElement("contacts-table").replaceChildren();
  getElement("contacts-error").hidden = true;
  showPortalMessage("");
  getElement("mfa-qr-code").removeAttribute("src");
  getElement("mfa-secret").textContent = "";
  getElement("mfa-code").value = "";
  mfaFactorId = null;
}

async function loadCommitteeContacts() {
  const contactsSection = getElement("committee-contacts");
  contactsSection.hidden = true;
  const { data: contacts, error: contactError } = await supabase
    .from("player_contacts")
    .select("license, email, phone")
    .order("license");
  if (contactError) throw contactError;

  if (!contacts.length) {
    contactsSection.hidden = false;
    getElement("contacts-table").replaceChildren(
      createElement("caption", {}, I18n.get("no_contacts")),
    );
    return;
  }

  const licenses = contacts.map(contact => contact.license);
  const { data: players, error: playerError } = await supabase
    .from("players")
    .select("license, name")
    .in("license", licenses);
  if (playerError) throw playerError;

  const playerNames = new Map(players.map(player => [player.license, player.name]));
  const table = getElement("contacts-table");
  const body = createElement("tbody", {});
  for (const contact of contacts) {
    body.append(
      createElement(
        "tr",
        {},
        createElement("td", { class: "text" }, playerNames.get(contact.license) || contact.license),
        createElement("td", {}, contact.email || "\u2014"),
        createElement("td", {}, contact.phone || "\u2014"),
      ),
    );
  }
  table.replaceChildren(
    createElement(
      "thead",
      {},
      createElement(
        "tr",
        {},
        createElement("th", { class: "text", scope: "col" }, I18n.get("player")),
        createElement("th", { scope: "col" }, I18n.get("email")),
        createElement("th", { scope: "col" }, I18n.get("phone")),
      ),
    ),
    body,
  );
  contactsSection.hidden = false;
}

async function showPortal(user) {
  clearPrivateData();
  currentUser = user;
  const { data: role, error: roleError } = await supabase
    .from("club_roles")
    .select("role")
    .eq("user_id", user.id)
    .maybeSingle();
  if (roleError) throw roleError;

  getElement("sign-out").hidden = false;
  getElement("stats-lock").hidden = false;
  if (!role) {
    getElement("sign-in-form").hidden = true;
    getElement("reset-request-form").hidden = true;
    showAuthMessage(I18n.get("no_club_role"), true);
    return;
  }

  getElement("stats-lock").hidden = true;
  getElement("protected-stats").hidden = false;
  if (role.role === "committee" || role.role === "admin") {
    try {
      if (await prepareCommitteeMfa()) {
        try {
          await loadCommitteeContacts();
        } catch (error) {
          console.error("Could not load committee contacts.", error);
          getElement("contacts-error").textContent =
            `${I18n.get("contact_load_error")} ${error.message}`;
          getElement("contacts-error").hidden = false;
          getElement("committee-contacts").hidden = false;
        }
      }
    } catch (error) {
      console.error("Could not prepare committee MFA.", error);
      getElement("committee-mfa").hidden = false;
      showMfaMessage(
        `${I18n.get("committee_security_error")} ${error.message}`,
        true,
      );
    }
  }

  try {
    await initializeStatistics();
  } catch (error) {
    console.error("Could not load season reports.", error);
    showEmptyState(`${I18n.get("data_load_error")} ${error.message}`);
  }
}

function showSignIn() {
  clearPrivateData();
  currentUser = null;
  passwordRecoveryMode = false;
  getElement("stats-lock").hidden = false;
  getElement("protected-stats").hidden = true;
  getElement("sign-in-form").hidden = false;
  getElement("reset-request-form").hidden = false;
  getElement("password-reset-form").hidden = true;
  getElement("sign-out").hidden = true;
  showAuthMessage("");
}

async function initializeAccess() {
  const config = window.SUPABASE_CONFIG;
  const signInForm = getElement("sign-in-form");
  const resetRequestForm = getElement("reset-request-form");
  const passwordResetForm = getElement("password-reset-form");
  const committeeMfaForm = getElement("committee-mfa-form");

  if (
    !config ||
    !config.url ||
    !config.anonKey ||
    config.url.includes("YOUR_") ||
    config.anonKey.includes("YOUR_")
  ) {
    signInForm.hidden = true;
    resetRequestForm.hidden = true;
    showAuthMessage(I18n.get("database_not_configured"), true);
    return;
  }

  let createClient;
  try {
    ({ createClient } = await import(
      "https://esm.sh/@supabase/supabase-js@2.120.0"
    ));
    supabase = createClient(config.url, config.anonKey, {
      global: {
        fetch: (url, options = {}) =>
          fetch(url, { ...options, cache: "no-store" }),
      },
    });
  } catch (error) {
    console.error("Could not initialize Supabase.", error);
    showAuthMessage(error.message, true);
    return;
  }
  supabase.auth.onAuthStateChange(event => {
    if (event === "PASSWORD_RECOVERY") showPasswordRecovery();
    if (event === "SIGNED_OUT") showSignIn();
  });

  signInForm.addEventListener("submit", async event => {
    event.preventDefault();
    const submitButton = signInForm.querySelector("button[type=submit]");
    submitButton.disabled = true;
    try {
      const { error } = await supabase.auth.signInWithPassword({
        email: getElement("email").value.trim(),
        password: getElement("password").value,
      });
      if (error) {
        showAuthMessage(error.message, true);
        return;
      }
      const { data, error: sessionError } = await supabase.auth.getSession();
      if (sessionError) throw sessionError;
      await showPortal(data.session.user);
    } catch (portalError) {
      console.error("Could not sign in or verify club access.", portalError);
      showAuthMessage(portalError.message, true);
    } finally {
      submitButton.disabled = false;
    }
  });

  resetRequestForm.addEventListener("submit", async event => {
    event.preventDefault();
    try {
      const email = getElement("reset-email").value.trim();
      const { error } = await supabase.auth.resetPasswordForEmail(email, {
        redirectTo: window.location.href.split("#")[0],
      });
      showAuthMessage(
        error ? error.message : I18n.get("reset_email_sent"),
        Boolean(error),
      );
    } catch (error) {
      showAuthMessage(error.message, true);
    }
  });

  passwordResetForm.addEventListener("submit", async event => {
    event.preventDefault();
    try {
      const { error } = await supabase.auth.updateUser({
        password: getElement("new-password").value,
      });
      if (error) {
        showAuthMessage(error.message, true);
        return;
      }
      await supabase.auth.signOut();
      showAuthMessage(I18n.get("password_updated"));
    } catch (error) {
      showAuthMessage(error.message, true);
    }
  });

  committeeMfaForm.addEventListener("submit", async event => {
    event.preventDefault();
    if (!mfaFactorId) {
      showMfaMessage(I18n.get("mfa_setup_error"), true);
      return;
    }

    try {
      const { error } = await supabase.auth.mfa.challengeAndVerify({
        factorId: mfaFactorId,
        code: getElement("mfa-code").value.trim(),
      });
      if (error) {
        showMfaMessage(error.message, true);
        return;
      }
      showMfaMessage(I18n.get("mfa_verified"));
      await showPortal(currentUser);
    } catch (error) {
      showMfaMessage(error.message, true);
    }
  });

  const signOut = async () => {
    try {
      const { error } = await supabase.auth.signOut();
      if (error) {
        if (getElement("protected-stats").hidden) {
          showAuthMessage(error.message, true);
        } else {
          showPortalMessage(error.message);
        }
      }
    } catch (error) {
      if (getElement("protected-stats").hidden) {
        showAuthMessage(error.message, true);
      } else {
        showPortalMessage(error.message);
      }
    }
  };
  getElement("sign-out").addEventListener("click", signOut);
  getElement("portal-sign-out").addEventListener("click", signOut);

  supabase.auth.getSession()
    .then(({ data, error }) => {
      if (error) {
        showAuthMessage(error.message, true);
      } else if (data.session && !passwordRecoveryMode) {
        showPortal(data.session.user).catch(portalError => {
          console.error("Could not open the members portal.", portalError);
          showAuthMessage(portalError.message, true);
        });
      }
    })
    .catch(error => showAuthMessage(error.message, true));
}

I18n.initialize();
document.addEventListener("languagechange", () => {
  if (report) {
    renderReport();
  }
});
initializeAccess();
