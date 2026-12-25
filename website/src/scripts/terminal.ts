import {
  ApiError,
  apiFetch,
  copperToGoldCompact,
  escapeHtml as esc,
  onFreshData,
  parseGoldInput,
  qualityClass,
  requireElement as el,
  type Item,
  type ItemSearch,
} from "./api";
import { formatCount, formatMarketMoney } from "./market";
import { chartValue, mountChart, timestamp, type Chart } from "./terminal-chart";
import {
  inRange,
  proceeds,
  scan,
  search,
  summarize,
  weightedMarket,
  type Access,
  type Book,
  type Catalog,
  type HistoryShard,
  type House,
  type Point,
  type Series,
  type Stock,
} from "./terminal-data";

const money = (price: number) => (price ? copperToGoldCompact(Math.round(price)) : "—");
const count = new Intl.NumberFormat("en-US", { maximumFractionDigits: 1 });
const marketMetrics = ["Market index", "Est. turnover", "Est. sold", "Listings", "Listed value"];
const itemMetrics = ["Recent price", "Lowest ask", "Supply", "Listings", "Est. sold"];
const PAGE = 40;

function delta(n: number | null) {
  return n === null
    ? '<span class="tm-muted">—</span>'
    : `<span class="${n > 0 ? "tm-up" : n < 0 ? "tm-down" : ""}">${n > 0 ? "+" : ""}${count.format(n)}%</span>`;
}
function fact(label: string, value: string) {
  return `<div><span>${label}</span><strong>${value}</strong></div>`;
}
function itemName(stock: Stock) {
  return `<span class="tm-item q-${esc(qualityClass(stock.quality))}">${esc(stock.name)}</span>`;
}
function houseName(house: House) {
  return `${esc(house.name.replace(/ Auction House$/i, ""))} #${house.id}`;
}
function moverList(label: string, stocks: Stock[], key: string) {
  return `<section><div class="tm-bar"><h3>${label}</h3><button data-sort="${key}">View all</button></div>
    ${
      stocks
        .slice(0, 8)
        .map(
          (stock) =>
            `<button class="tm-row" data-stock="${stock.id}">${itemName(stock)}<span>${formatMarketMoney(stock.quote[1])}</span>${delta(stock.change)}</button>`,
        )
        .join("") || "<p>No qualifying 24-hour moves.</p>"
    }</section>`;
}

function flipRow(stock: Stock) {
  const [ask, , , , sold] = stock.quote;
  return `<button class="tm-row" data-stock="${stock.id}"><span>${itemName(stock)}<small>Buy ${money(ask)} · ${formatCount(sold)} sold/day</small></span><span class="tm-up">+${money(stock.profit)} net<small>${delta((stock.profit / ask) * 100)} ROI</small></span></button>`;
}

function marketOverview(book: Book, house: House, profession: string) {
  const { gainers, losers, steady, active, flips, farms } = book;
  const total = gainers.length + losers.length + steady;
  const latest = house.history.findLast((p) => p[4] > 0);
  const lastDay = inRange(house.history, house.at, 1).filter((p) => p[0] > house.at - 86400);
  const turnover = lastDay.reduce((sum, p) => sum + p[2], 0);
  const sold = lastDay.reduce((sum, p) => sum + p[3], 0);
  el("tm-title").innerHTML =
    `<h2 id="tm-heading">Market overview</h2><span>${count.format(active)} items listed</span>`;
  el("tm-facts").innerHTML =
    fact("Listings", latest ? count.format(latest[4]) : "—") +
    fact("Listed value", latest ? `${count.format(latest[5])}g` : "—") +
    fact("Est. sold · 24h", lastDay.length ? count.format(sold) : "—") +
    fact("Est. turnover · 24h", lastDay.length ? `${count.format(turnover)}g` : "—");
  el("tm-lower").innerHTML =
    `<div class="tm-breadth"><h3>Market breadth · 24h</h3><div><span class="tm-up">${count.format(gainers.length)} up</span><span>${count.format(steady)} flat</span><span class="tm-down">${count.format(losers.length)} down</span></div></div>
  ${total ? `<div class="tm-ratio"><i style="width:${(gainers.length / total) * 100}%"></i><i style="width:${(losers.length / total) * 100}%"></i></div>` : ""}
  <details><summary>Which items count?</summary><p>We count items with at least 3 listings and 10 estimated sales per day. Both the latest snapshot price and the price 24 hours ago must be at least 5s and between half and twice the estimated sale price over the last 15 days. You can still search for other items and see their price history.</p></details>
  <div class="tm-movers">${moverList("Top gainers", gainers, "gainers")}${moverList("Top losers", losers, "losers")}</div>`;
  const picks = profession ? (farms.get(profession) ?? []) : [...farms.values()].flatMap((rows) => rows.slice(0, 1));
  el("tm-side").innerHTML =
    `<section><div class="tm-bar"><h3>Top flips</h3><button data-sort="flips">View all</button></div>
    <div class="tm-columns"><span>Item / buy</span><span>Net per unit</span></div>
    ${flips.slice(0, 5).map(flipRow).join("") || "<p>No positive spreads with enough demand.</p>"}
    <details><summary>How flips are estimated</summary><p>Buy at the lowest ask. Relist at the lower of the recent price and estimated sale price. Net includes the ${count.format(house.cut * 100)}% fee, not lost deposits. At least three listings and one estimated sale a day. A sale isn’t guaranteed.</p></details></section>
    <section><div class="tm-bar"><h3>What to farm</h3><select id="tm-profession" aria-label="Gathering profession"><option value="">All professions</option>${[...farms.keys()].map((name) => `<option ${name === profession ? "selected" : ""}>${esc(name)}</option>`).join("")}</select></div>
    <div class="tm-columns"><span>Material / best zone</span><span>Sale / sold daily</span></div>
    ${picks.map(({ material, stock }) => `<button class="tm-row" data-stock="${stock.id}"><span>${itemName(stock)}<small>${esc(material.profession)} ${material.skill || ""} · ${esc(material.zones[0] ?? "")}</small></span><span>${money(stock.quote[5])}<small>${formatCount(stock.quote[4])} / day</small></span></button>`).join("") || "<p>No measured sales for these materials.</p>"}
    <p>Ranked by estimated daily sales value, not gold per hour.</p></section>`;
}

function itemDetails(stock: Stock, catalog: Catalog, house: House, saved: boolean, access: Access) {
  const [ask, recent, qty, listings, sold, sale] = stock.quote;
  const source = access.gathering.find((m) => m.item_id === stock.id);
  el("tm-title").innerHTML =
    `<h2 id="tm-heading">${itemName(stock)}</h2><span>${delta(stock.change)} · 24h</span><button id="tm-save" aria-pressed="${saved}">${saved ? "Watching" : "Watch"}</button><a href="/items/detail/?id=${stock.id}&amp;house=${house.id}">Item details</a>`;
  el("tm-facts").innerHTML =
    `<div><span>Market · 14d</span><strong id="tm-market">—</strong></div>` +
    fact(ask ? "Recent price" : "Last price", money(recent)) +
    fact("Lowest ask", money(ask)) +
    fact("Supply", count.format(qty)) +
    fact("Listings", count.format(listings)) +
    fact("Est. sold / day", formatCount(sold));
  el("tm-side").innerHTML =
    `<section><div class="tm-bar"><h3>House quotes</h3></div><div class="tm-columns"><span>House / supply</span><span>Lowest ask</span></div>
    ${catalog.houses
      .toSorted((a, b) => (a.quotes[stock.id]?.[0] || Infinity) - (b.quotes[stock.id]?.[0] || Infinity))
      .map((other) => {
        const q = other.quotes[stock.id];
        return `<button class="tm-row" data-house="${other.id}" aria-pressed="${house.id === other.id}"><span>${houseName(other)}${other.id === access.detected_house ? " · Your AH" : ""}<small>${count.format(q?.[2] ?? 0)} units · ${timestamp(other.at)}</small></span><span>${money(q?.[0] ?? 0)}</span></button>`;
      })
      .join("")}</section>
    <section><div class="tm-bar"><h3>Flip calculator</h3><span>${count.format(house.cut * 100)}% fee</span></div>
      <div class="tm-calc"><label>Buy each<input id="tm-buy" placeholder="1g 20s" value="${ask ? money(ask) : ""}"></label><label>Sell each<input id="tm-sell" placeholder="2g" value="${stock.target ? money(stock.target) : ""}"></label><label>Units<input id="tm-qty" type="number" value="1" min="1" max="1000000"></label></div>
      <output id="tm-profit"></output><p>Excludes lost deposits. Estimated sale: ${money(sale)}. Vendor: ${money(stock.vendor)}.</p>
    </section>${source ? `<section><h3>${esc(source.profession)} ${source.skill || ""}</h3><p>${esc(source.zones.join(" · "))}</p></section>` : ""}`;
  calculate(house.cut);
}

function calculate(cut: number) {
  const buy = parseGoldInput(el<HTMLInputElement>("tm-buy").value),
    sell = parseGoldInput(el<HTMLInputElement>("tm-sell").value);
  const qty = el<HTMLInputElement>("tm-qty");
  const n = qty.valueAsNumber;
  const output = el("tm-profit");
  if (!buy || !sell || !qty.validity.valid || !Number.isSafeInteger(n * sell) || !Number.isSafeInteger(n * buy)) {
    output.textContent = "Enter prices in g, s or c and a whole quantity.";
    return;
  }
  const net = (proceeds(sell, cut) - buy) * n;
  output.innerHTML = fact("Net profit", copperToGoldCompact(net)) + fact("ROI", delta((net / (buy * n)) * 100));
}

function historyTable(rows: Point[], daily: boolean) {
  return `<section><div class="tm-bar"><h3>${daily ? "Daily history" : "Snapshot history"}</h3><span>${rows.length} observations</span></div>
  <div class="tm-scroll"><table><thead><tr><th>Time (UTC)</th><th>${daily ? "Daily price" : "Recent price"}</th><th>Lowest ask</th><th>Supply</th><th>Listings</th><th>Est. sold</th></tr></thead><tbody>${rows
    .toReversed()
    .map(
      (p) =>
        `<tr><td>${timestamp(p[0], daily).replace(" UTC", "")}</td><td>${money(p[1])}</td><td>${money(p[2])}</td><td>${count.format(p[3])}</td><td>${count.format(p[4])}</td><td>${p[5] === null ? "—" : count.format(p[5])}</td></tr>`,
    )
    .join(
      "",
    )}</tbody></table></div>${rows.length ? "" : "<p>No history for this item in the selected period.</p>"}</section>`;
}

export function setupTerminal(signal: AbortSignal) {
  const workspace = el("tm-workspace"),
    gate = el("tm-gate"),
    actions = el("tm-actions");
  const input = el<HTMLInputElement>("tm-search"),
    sort = el<HTMLSelectElement>("tm-sort"),
    houseSelect = el<HTMLSelectElement>("tm-house"),
    metric = el<HTMLSelectElement>("tm-metric");
  const graph = mountChart(el("tm-graph"), signal);
  const params = new URLSearchParams(location.search);
  const homeButton = el<HTMLButtonElement>("tm-my-house");
  let detected: House | undefined;
  let houseId = Number(params.get("house")),
    itemId = Number(params.get("item"));
  let access: Access, catalog: Catalog, house: House, book: Book;
  let watch = new Set<number>(),
    onlyWatch = false,
    page = 0,
    days = (itemId ? [1, 7, 30, 90] : [1, 7]).includes(Number(params.get("days")))
      ? Number(params.get("days"))
      : params.get("view") === "pulse" && !itemId
        ? 1
        : 7,
    average = params.get("ma7") === "1",
    profession = "";
  let series: Series | undefined;
  let initialMetric = Number(params.get("metric"));
  const post = el<HTMLButtonElement>("tm-post");
  const postStatus = el("tm-post-status");
  let posting = false;
  let canPost = false;
  let chartVersion = 0;
  post.addEventListener("click", async () => {
    if (posting || !canPost) return;
    posting = post.disabled = true;
    const version = chartVersion;
    postStatus.classList.remove("tm-down");
    postStatus.textContent = "Posting chart…";
    try {
      const result = await apiFetch<{ url: string }>("/api/terminal/share", {
        method: "POST",
        signal,
        body: JSON.stringify({
          house: house.id,
          item: itemId || null,
          at: house.at,
          days,
          metric: metric.selectedIndex + 1,
          average,
        }),
      });
      if (signal.aborted || version !== chartVersion) return;
      const link = document.createElement("a");
      link.href = result.url;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      link.textContent = "View post";
      postStatus.replaceChildren("Posted to Discord. ", link);
    } catch (error) {
      if (signal.aborted || version !== chartVersion || denied(error)) return;
      postStatus.classList.add("tm-down");
      postStatus.textContent =
        error instanceof ApiError && error.status
          ? error.detail
          : "No confirmation. Check Discord before posting again.";
    } finally {
      posting = false;
      post.disabled = !canPost;
    }
  });
  if (params.get("view") === "flips" && !itemId) {
    sort.value = "flips";
    workspace.classList.add("tm-open");
  }
  const catalogPanel = el("tm-catalog");
  let lookup: AbortController | undefined;
  function resetLookup() {
    lookup?.abort();
    const query = input.value.trim();
    catalogPanel.hidden = query.length < 3 && !/^#?\d+$/.test(query);
    catalogPanel.innerHTML = '<button data-catalog="1">Search full game catalog</button>';
  }
  async function searchCatalog(number: number) {
    lookup?.abort();
    const request = new AbortController();
    lookup = request;
    const options = { signal: AbortSignal.any([signal, request.signal]) };
    const query = input.value.trim();
    catalogPanel.textContent = "Searching Battle.net…";
    try {
      const id = /^#?\d+$/.test(query) ? Number(query.replace("#", "")) : 0;
      const { results, page_count }: ItemSearch = id
        ? { results: [await apiFetch<Item>(`/api/items/${id}`, options)], page: 1, page_count: 1 }
        : await apiFetch<ItemSearch>(`/api/items?q=${encodeURIComponent(query)}&page=${number}`, options);
      if (options.signal.aborted) return;
      const rows = results.map((hit) => {
        const stock = book.stocks.get(hit.item_id);
        const name = `<span class="tm-item q-${esc(qualityClass(hit.quality))}">${esc(hit.name)}</span>`;
        if (!stock)
          return `<a class="tm-row" href="/items/detail/?id=${hit.item_id}">${name}<small>No market history</small></a>`;
        // Newly listed IDs can appear before the publisher has fetched their static names.
        stock.name = hit.name;
        stock.quality = hit.quality;
        catalog.items[hit.item_id] = [hit.name, hit.quality, stock.vendor];
        return `<button class="tm-row" data-stock="${hit.item_id}">${name}<span>${money(stock.quote[0])}</span></button>`;
      });
      catalogPanel.innerHTML = `<div>${rows.join("") || "No game items match."}</div>
        ${number > 1 ? `<button data-catalog="${number - 1}">Previous catalog page</button>` : ""}
        ${number < page_count ? `<button data-catalog="${number + 1}">Next catalog page</button>` : ""}`;
    } catch (error) {
      if (options.signal.aborted) return;
      catalogPanel.innerHTML =
        error instanceof ApiError && error.status === 404
          ? "Unknown item ID."
          : '<button data-catalog="1">Catalog unavailable. Retry</button>';
    }
  }
  let pending: AbortController | undefined;
  let snapshot: AbortController | undefined;
  let exportRows: (Point | House["history"][number])[] = [];
  const cache = new Map<number, HistoryShard>();
  const expand = el("tm-expand");
  expand.hidden = !document.fullscreenEnabled;
  expand.addEventListener("click", () => {
    void (document.fullscreenElement ? document.exitFullscreen() : el("top").requestFullscreen());
  });
  function closeBrowser() {
    workspace.classList.remove("tm-open");
    input.blur();
  }
  function displayList() {
    let source = book.traded;
    if (sort.value === "gainers") source = book.gainers;
    if (sort.value === "losers") source = book.losers;
    if (sort.value === "flips") source = book.flips;
    const matches = search(onlyWatch ? source.filter((row) => watch.has(row.id)) : source, input.value);
    const rows = sort.value === "name" ? matches.toSorted((a, b) => a.name.localeCompare(b.name)) : matches;
    const pages = Math.max(1, Math.ceil(rows.length / PAGE));
    page = Math.min(page, pages - 1);
    el("tm-count").textContent = `${count.format(rows.length)} ${onlyWatch ? "watched" : "items"}`;
    el("tm-watch").setAttribute("aria-pressed", String(onlyWatch));
    el("tm-page").textContent = `${page + 1} / ${pages}`;
    el<HTMLButtonElement>("tm-prev").disabled = !page;
    el<HTMLButtonElement>("tm-next").disabled = page + 1 >= pages;
    const results = el("tm-results");
    results.innerHTML =
      rows
        .slice(page * PAGE, (page + 1) * PAGE)
        .map((stock) =>
          sort.value === "flips"
            ? flipRow(stock)
            : `<button class="tm-row" data-stock="${stock.id}" aria-pressed="${stock.id === itemId}"><span>${itemName(stock)}<small>${stock.quote[0] ? `${count.format(stock.quote[2])} available` : "Not listed"} · #${stock.id}</small></span><span>${money(stock.quote[0])}<small>${delta(stock.change)}</small></span></button>`,
        )
        .join("") ||
      `<p>${onlyWatch && !watch.size ? "Choose Watch on an item to save it on this device." : "No matches. Try another name, ID or filter."}</p>`;
    results.scrollTop = 0;
  }
  function renderChart() {
    const daily = days > 7;
    const field = metric.selectedIndex + 1;
    const isItem = Boolean(itemId);
    const labels = isItem ? itemMetrics : marketMetrics;
    if (isItem) metric.options[0]!.text = daily ? "Daily price" : itemMetrics[0]!;
    const points = inRange(daily ? (series?.daily ?? []) : (series?.hourly ?? []), house.at, days, daily);
    const rows = isItem ? points : inRange(house.history, house.at, days);
    const unit = isItem ? (field <= 2 ? "price" : "number") : field === 2 || field === 5 ? "gold" : "number";
    const volumeField = isItem
      ? field === 3
        ? 4
        : points.some((p) => p[5] !== null) && field !== 5
          ? 5
          : 3
      : field === 3
        ? 4
        : 3;
    const chart: Chart = {
      asOf: house.at,
      unit,
      daily,
      average,
      label: metric.value,
      volumeLabel: labels[volumeField - 1]!,
      samples: rows.map((row) => {
        const v = row[field] ?? null;
        const missing = isItem ? field <= 2 && !v : !row[4] || (field === 1 && !v);
        return { at: row[0], value: missing ? null : v, volume: row[volumeField] ?? null };
      }),
    };
    const stats = summarize(chart.samples.flatMap((p) => (p.value === null ? [] : [p.value])));
    el("tm-range").innerHTML = (isItem ? [1, 7, 30, 90] : [1, 7])
      .map((n) => `<button data-days="${n}" aria-pressed="${days === n}">${n === 1 ? "24H" : n + "D"}</button>`)
      .join("");
    el("tm-average").setAttribute("aria-pressed", String(average));
    el("tm-stats").innerHTML = stats
      ? fact("Change", delta(stats.move)) +
        fact("Low", chartValue(stats.low, unit)) +
        fact("High", chartValue(stats.high, unit)) +
        fact("Median", chartValue(stats.median, unit)) +
        fact("Mean", chartValue(stats.mean, unit)) +
        fact("Std. dev.", chartValue(stats.deviation, unit))
      : "";
    el("tm-graph").classList.toggle("tm-negative", (stats?.move ?? 0) < 0);
    graph(chart);
    chartVersion++;
    canPost = Boolean(stats);
    post.disabled = posting || !canPost;
    postStatus.classList.remove("tm-down");
    postStatus.textContent = canPost ? "" : "No chart to post for this selection.";
    el<HTMLButtonElement>("tm-export").disabled = !rows.length;
    exportRows = rows;
    if (isItem) el("tm-lower").innerHTML = historyTable(points, daily);
  }
  function gateMessage(message: string) {
    workspace.hidden = actions.hidden = true;
    gate.hidden = false;
    gate.innerHTML = message;
    resetLookup();
    el("tm-name").textContent = "Auction terminal";
    pending?.abort();
    cache.clear();
    for (const id of ["tm-results", "tm-title", "tm-facts", "tm-side", "tm-lower", "tm-stats", "tm-house", "tm-time"])
      el(id).replaceChildren();
    graph({ samples: [], asOf: 0, unit: "number", daily: false, average: false, label: "", volumeLabel: "" });
    exportRows = [];
    document.title = "Auction terminal · SideQuest";
  }
  function denied(error: unknown) {
    if (!(error instanceof ApiError)) return false;
    if (error.status === 401) {
      gateMessage(
        `<a href="/auth/discord/login?next=${encodeURIComponent(location.pathname + location.search)}">Sign in with Discord</a> to check access.`,
      );
      return true;
    }
    if (error.status === 403 || error.status === 404) {
      gateMessage('This terminal requires a guild role. <a href="/account/">Check your account</a>');
      return true;
    }
    return false;
  }
  function snapshotIsStale() {
    return Date.now() / 1000 - house.at > 2 * 3600;
  }
  function updateSnapshotTime(unchanged = false) {
    const stale = snapshotIsStale();
    const time = el("tm-time");
    const note = stale && unchanged ? "Stale · No newer snapshot" : stale ? "Stale" : "Snapshot";
    time.textContent = `${note} · ${timestamp(house.at)}`;
    time.classList.toggle("tm-down", stale);
  }
  async function show() {
    pending?.abort();
    const request = new AbortController();
    pending = request;
    const stock = book.stocks.get(itemId);
    if (!stock) {
      itemId = 0;
      days = Math.min(days, 7);
    }
    const view =
      sort.value === "flips" && workspace.classList.contains("tm-open") ? "flips" : days === 1 ? "pulse" : "";
    history.replaceState(
      history.state,
      "",
      `?house=${house.id}${itemId ? `&item=${itemId}` : view ? `&view=${view}` : ""}`,
    );
    houseSelect.value = String(house.id);
    el("tm-home").setAttribute("aria-pressed", String(!itemId));
    metric.innerHTML = (stock ? itemMetrics : marketMetrics).map((label) => `<option>${label}</option>`).join("");
    homeButton.hidden = !detected || detected.id === house.id;
    if (Number.isInteger(initialMetric) && initialMetric >= 1 && initialMetric <= metric.length)
      metric.selectedIndex = initialMetric - 1;
    initialMetric = 0;
    el("tm-loading").hidden = true;
    el("tm-chart").hidden = false;
    el("tm-lower").replaceChildren();
    el("tm-side").scrollTop = 0;
    displayList();
    series = undefined;
    if (stock) {
      itemDetails(stock, catalog, house, watch.has(itemId), access);
      const part = itemId % catalog.shards;
      let shard = cache.get(part);
      if (!shard) {
        el("tm-chart").hidden = true;
        const loading = el("tm-loading");
        loading.hidden = false;
        loading.textContent = "Loading price history…";
        try {
          shard = await apiFetch<HistoryShard>(`/api/terminal/terminal-${part}.json.gz`, {
            signal: AbortSignal.any([signal, request.signal]),
            cache: "no-store",
          });
          if (signal.aborted || request.signal.aborted) return;
          if (!shard?.series) throw new Error("Invalid history");
          if (cache.size >= 3) cache.delete(cache.keys().next().value!);
          cache.set(part, shard);
        } catch (error) {
          if (signal.aborted || request.signal.aborted) return;
          if (error instanceof ApiError && error.status === 404) {
            void checkAccess();
          } else if (denied(error)) return;
          loading.innerHTML = "History unavailable. <button data-retry>Try again</button>";
          return;
        }
        loading.hidden = true;
        el("tm-chart").hidden = false;
      }
      series = shard.series[itemId]?.[house.id];
      const market = weightedMarket(series?.daily ?? [], house.at);
      const value = el("tm-market");
      if (market !== null) value.textContent = money(market);
      else if (stock.quote[1]) {
        value.textContent = money(stock.quote[1]);
        value.previousElementSibling!.textContent = "Market · last price";
      }
    } else marketOverview(book, house, profession);
    renderChart();
  }
  function changeHouse(previous?: House) {
    resetLookup();
    const requested = catalog.houses.find((row) => row.id === houseId);
    if (houseId && !requested) {
      gateMessage('This auction house is not tracked. <a href="/terminal/">Open market overview</a>');
      return;
    }
    // Shared links pin their house. A cheaper listing elsewhere isn't a price at the player's AH.
    let preferred = requested ?? detected;
    if (!preferred) {
      let saved: number | undefined;
      try {
        saved = Number(localStorage.getItem(`sq-terminal-house-${access.member_id}`));
      } catch {
        // Storage may be disabled.
      }
      preferred =
        catalog.houses.find((h) => h.id === saved) ?? catalog.houses.find((h) => h.id === access.report_house);
    }
    house = preferred ?? catalog.houses[0]!;
    if (!preferred && itemId) {
      for (const other of catalog.houses) {
        const ask = other.quotes[itemId]?.[0];
        if (ask && ask < (house.quotes[itemId]?.[0] || Infinity)) house = other;
      }
    }
    houseId = house.id;
    updateSnapshotTime(previous?.id === house.id && previous.at === house.at);
    book = scan(catalog.items, house, access.gathering);
    page = 0;
    void show();
  }
  async function load(refresh = false) {
    const previous = refresh ? house : undefined;
    snapshot?.abort();
    pending?.abort();
    const controller = new AbortController();
    snapshot = controller;
    const options = { signal: AbortSignal.any([signal, controller.signal]), cache: "no-store" } as const;
    gateMessage("Checking your Discord access…");
    let entitled = false;
    try {
      const next = await apiFetch<Access>("/api/terminal", options);
      if (options.signal.aborted) return;
      entitled = true;
      gate.textContent = "Loading auction houses…";
      const index = await apiFetch<Catalog>("/api/terminal/terminal.json.gz", options);
      if (options.signal.aborted) return;
      if (index?.version !== 1 || !index.shards) throw new Error("Invalid catalog");
      if (!index.houses.length) {
        gateMessage("Waiting for the first auction snapshot. <button data-retry>Refresh</button>");
        return;
      }
      if (Number.isSafeInteger(itemId) && itemId > 0 && !Object.hasOwn(index.items, itemId)) {
        gateMessage(
          `No auction history for item #${itemId}. <a href="/items/detail/?id=${itemId}">View item</a> · <a href="/terminal/">Open market overview</a>`,
        );
        return;
      }
      access = next;
      catalog = index;
      try {
        watch = new Set(JSON.parse(localStorage.getItem(`sq-terminal-${access.member_id}`) ?? "[]"));
      } catch {
        watch = new Set();
      }
      el("tm-name").textContent = access.name;
      document.title = `${access.name} · SideQuest`;
      detected = catalog.houses.find((h) => h.id === access.detected_house);
      homeButton.textContent = detected ? `Your AH #${detected.id}` : "";
      homeButton.dataset.house = detected ? String(detected.id) : "";
      houseSelect.innerHTML = catalog.houses
        .map(
          (h) =>
            `<option value="${h.id}">${houseName(h)}${h === detected ? " · Your AH" : h.id === access.report_house ? " · Guild" : ""}</option>`,
        )
        .join("");
      workspace.hidden = actions.hidden = false;
      gate.hidden = true;
      changeHouse(previous);
    } catch (error) {
      if (options.signal.aborted) return;
      if (entitled && error instanceof ApiError && error.status === 404)
        gateMessage("No snapshot available. <button data-retry>Refresh</button>");
      else if (!denied(error))
        gateMessage("Could not load the auction terminal. <button data-retry>Try again</button>");
    }
  }
  async function checkAccess() {
    if (signal.aborted || workspace.hidden || document.hidden) return;
    if (!el("tm-time").classList.contains("tm-down") && snapshotIsStale()) updateSnapshotTime();
    try {
      const current = await apiFetch<Access>("/api/terminal", { signal, cache: "no-store" });
      if (!signal.aborted && (current.member_id !== access.member_id || current.name !== access.name)) void load();
    } catch (error) {
      if (!signal.aborted && !denied(error))
        gateMessage("Could not verify access. <button data-retry>Reconnect</button>");
    }
  }
  const timer = window.setInterval(checkAccess, 60000);
  signal.addEventListener("abort", () => window.clearInterval(timer));
  document.addEventListener("visibilitychange", checkAccess, { signal });
  window.addEventListener(
    "pageshow",
    (event) => {
      if (event.persisted) void load();
    },
    { signal },
  );
  onFreshData("/api/terminal", checkAccess);
  input.addEventListener("focus", () => workspace.classList.add("tm-open"));
  input.addEventListener("input", () => {
    page = 0;
    sort.value = "traded";
    onlyWatch = false;
    resetLookup();
    displayList();
  });
  input.addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      const top = el("tm-results").querySelector("button");
      if (top) top.click();
      else if (!catalogPanel.hidden) void searchCatalog(1);
    }
  });
  document.addEventListener(
    "keydown",
    (event) => {
      if (workspace.hidden) return;
      if (event.key === "Escape") closeBrowser();
      if (event.key === "/" && !event.metaKey && !event.ctrlKey && !(event.target instanceof HTMLInputElement)) {
        event.preventDefault();
        input.focus();
        input.select();
      }
    },
    { signal },
  );
  sort.addEventListener("change", () => {
    page = 0;
    displayList();
  });
  houseSelect.addEventListener("change", () => {
    houseId = Number(houseSelect.value);
    if (!detected) {
      try {
        localStorage.setItem(`sq-terminal-house-${access.member_id}`, houseSelect.value);
      } catch {
        // Keep the choice for this visit even without storage.
      }
    }
    changeHouse();
  });
  metric.addEventListener("change", renderChart);
  el("tm-side").addEventListener("input", (event) => {
    if (event.target instanceof HTMLInputElement) calculate(house.cut);
  });
  el("tm-side").addEventListener("change", (event) => {
    if (event.target instanceof HTMLSelectElement) {
      profession = event.target.value;
      marketOverview(book, house, profession);
      el("tm-profession").focus({ preventScroll: true });
    }
  });
  el("top").addEventListener("click", (event) => {
    const button = (event.target as Element).closest("button");
    if (!button) return;
    const data = button.dataset;
    if (button.id === "tm-refresh" || "retry" in data) {
      void load(button.id === "tm-refresh");
      return;
    }
    if (data.catalog) {
      void searchCatalog(Number(data.catalog));
    } else if (button.id === "tm-home" || data.stock) {
      itemId = Number(data.stock ?? 0);
      closeBrowser();
      void show();
      el("tm-workspace").querySelector(".tm-center")!.scrollTop = 0;
      window.scrollTo(0, 0);
    } else if (data.house) {
      houseId = Number(data.house);
      changeHouse();
    } else if (data.days) {
      days = Number(data.days);
      renderChart();
      el("tm-range").querySelector<HTMLButtonElement>("[aria-pressed=true]")?.focus({ preventScroll: true });
    } else if (data.sort || button.id === "tm-watch") {
      onlyWatch = data.sort ? false : !onlyWatch;
      sort.value = data.sort ?? "traded";
      input.value = "";
      resetLookup();
      page = 0;
      displayList();
      workspace.classList.add("tm-open");
      if (data.sort) sort.focus();
    } else if (button.id === "tm-close") closeBrowser();
    else if (button.id === "tm-prev" || button.id === "tm-next") {
      page += button.id === "tm-prev" ? -1 : 1;
      displayList();
    } else if (button.id === "tm-average") {
      average = !average;
      renderChart();
    } else if (button.id === "tm-save") {
      if (watch.has(itemId)) watch.delete(itemId);
      else watch.add(itemId);
      button.textContent = watch.has(itemId) ? "Watching" : "Watch";
      button.setAttribute("aria-pressed", String(watch.has(itemId)));
      try {
        localStorage.setItem(`sq-terminal-${access.member_id}`, JSON.stringify([...watch]));
      } catch {
        button.title = "Storage unavailable. Changes apply to this visit only.";
      }
      displayList();
    } else if (button.id === "tm-export") {
      const csv = [
        itemId
          ? "utc,market_copper,ask_copper,supply,listings,estimated_sold"
          : "utc,index,estimated_volume_gold,estimated_sold,listings,listed_gold",
        ...exportRows.map(([at, ...values]) => [new Date(at * 1000).toISOString(), ...values].join(",")),
      ].join("\r\n");
      const link = document.createElement("a");
      link.href = URL.createObjectURL(new Blob([csv], { type: "text/csv" }));
      link.download = `house-${house.id}-${itemId || "market"}-${days}d.csv`;
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 1000);
    }
  });
  void load();
}
