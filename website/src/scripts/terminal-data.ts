// The private publisher sends copper prices and Unix seconds. A zero price means no quote, not free stock.
export type Quote = [
  ask: number,
  market: number,
  quantity: number,
  listings: number,
  soldPerDay: number,
  salePrice: number,
  dayAgo: number,
];
export type Point = [at: number, market: number, ask: number, quantity: number, listings: number, sold: number | null];
export type MarketPoint = [
  at: number,
  index: number,
  volumeGold: number,
  sold: number,
  listings: number,
  listedGold: number,
];
export type House = {
  id: number;
  name: string;
  at: number;
  cut: number;
  history: MarketPoint[];
  quotes: Record<number, Quote>;
};
export type Catalog = {
  version: 1;
  shards: number;
  items: Record<number, [name: string, quality: string | null, vendor: number]>;
  houses: House[];
};
export type Series = { hourly: Point[]; daily: Point[] };
export type HistoryShard = { series: Record<number, Record<number, Series>> };
export type Material = { item_id: number; profession: string; skill: number; zones: string[] };
export type Access = {
  name: string;
  member_id: number;
  detected_house: number | null;
  report_house: number | null;
  gathering: Material[];
};
export type Stock = {
  id: number;
  name: string;
  quality: string;
  vendor: number;
  quote: Quote;
  change: number | null;
  turnover: number;
  target: number;
  profit: number;
};
export type Farm = { material: Material; stock: Stock };
export type Book = {
  stocks: Map<number, Stock>;
  active: number;
  steady: number;
  gainers: Stock[];
  losers: Stock[];
  flips: Stock[];
  farms: Map<string, Farm[]>;
  traded: Stock[];
};

const noQuote: Quote = [0, 0, 0, 0, 0, 0, 0];
export function change(current: number, previous: number): number | null {
  return current > 0 && previous > 0 ? (current / previous - 1) * 100 : null;
}

export function proceeds(price: number, cut: number): number {
  // The house charges a whole percentage. Round fractional copper against the trader.
  return price - Math.ceil((price * Math.round(cut * 100)) / 100);
}

// Use the market report's 5s floor and 10 sales/day, plus the flip list's minimum listing depth.
// Check both ends: a copper listing yesterday can manufacture a huge gain at a normal price today.
function dailyMove(quote: Quote): number | null {
  const [ask, market, , listings, sold, sale, dayAgo] = quote;
  if (!ask || listings < 3 || sold < 10 || !sale) return null;
  const floor = Math.max(500, sale / 2);
  const ceiling = sale * 2;
  if (market < floor || market > ceiling || dayAgo < floor || dayAgo > ceiling) return null;
  return change(market, dayAgo);
}

export function scan(items: Catalog["items"], house: House, gathering: Material[]): Book {
  const stocks = new Map<number, Stock>();
  const gainers: Stock[] = [],
    losers: Stock[] = [],
    flips: Stock[] = [];
  let active = 0,
    steady = 0;
  for (const key of Object.keys(items)) {
    const id = Number(key);
    const [name, quality, vendor] = items[id]!;
    const quote = house.quotes[id] ?? noQuote;
    const [ask, market, , listings, sold, sale] = quote;
    const move = dailyMove(quote);
    const target = Math.min(sale, market);
    const profit = target && ask ? proceeds(target, house.cut) - ask : 0;
    const stock = {
      id,
      name: name || `Item #${id}`,
      quality: quality ?? "",
      vendor,
      quote,
      change: move,
      turnover: sold * sale,
      target,
      profit,
    };
    stocks.set(id, stock);
    if (ask > 0) active++;
    if (move !== null) {
      if (move > 0) gainers.push(stock);
      else if (move < 0) losers.push(stock);
      else steady++;
    }
    // One cheap listing isn't evidence of a market. Require observed demand and competing listings.
    if (profit > 0 && sold >= 1 && listings >= 3) flips.push(stock);
  }
  gainers.sort((a, b) => b.change! - a.change!);
  losers.sort((a, b) => a.change! - b.change!);
  flips.sort((a, b) => b.profit - a.profit);
  const farms = new Map<string, Farm[]>();
  for (const material of gathering) {
    const stock = stocks.get(material.item_id);
    let list = farms.get(material.profession);
    if (!list) {
      list = [];
      farms.set(material.profession, list);
    }
    if (stock && stock.turnover > 0) list.push({ material, stock });
  }
  for (const list of farms.values()) list.sort((a, b) => b.stock.turnover - a.stock.turnover);
  const traded = Array.from(stocks.values());
  traded.sort((a, b) => b.turnover - a.turnover || b.quote[2] - a.quote[2] || a.name.localeCompare(b.name));
  return { stocks, active, steady, gainers, losers, flips, farms, traded };
}

export function search(stocks: Stock[], query: string): Stock[] {
  const term = query.trim().toLowerCase();
  if (!term) return stocks;
  if (/^#?\d+$/.test(term)) return stocks.filter((stock) => stock.id === Number(term.replace("#", "")));
  const words = term.split(/\s+/);
  return stocks.filter((stock) => {
    const name = stock.name.toLowerCase();
    return words.every((word) => name.includes(word));
  });
}

export function summarize(values: number[]) {
  if (!values.length) return null;
  const sorted = values.toSorted((a, b) => a - b);
  const mid = Math.floor(sorted.length / 2);
  const mean = values.reduce((sum, x) => sum + x, 0) / values.length;
  const deviation = Math.sqrt(values.reduce((sum, x) => sum + (x - mean) ** 2, 0) / values.length);
  return {
    low: sorted[0]!,
    high: sorted.at(-1)!,
    median: (sorted[mid]! + sorted[Math.floor((sorted.length - 1) / 2)]!) / 2,
    mean,
    deviation,
    move: change(values.at(-1)!, values[0]!),
  };
}

export const DAY = 86400;

// The addon's Market price uses daily values, not the most recent auction snapshot.
// Anchor to the published UTC day so opening an old chart tomorrow doesn't change its price.
export function weightedMarket(daily: Point[], at: number): number | null {
  const today = Math.floor(at / DAY);
  let total = 0,
    weights = 0;
  for (const [stamp, price] of daily) {
    const age = today - Math.floor(stamp / DAY);
    if (!price || age < 0 || age >= 14) continue;
    const weight = 0.5 ** (age / 2);
    total += price * weight;
    weights += weight;
  }
  if (!weights) return null;
  const value = total / weights;
  // The publisher rounds half-copper ties to even.
  const floor = Math.floor(value);
  return value - floor === 0.5 ? floor + (floor % 2) : Math.round(value);
}

export function inRange<T extends [number, ...unknown[]]>(rows: T[], at: number, days: number, daily = false): T[] {
  const start = daily ? (Math.floor(at / DAY) - days + 1) * DAY : at - days * DAY;
  return rows.filter((row) => row[0] >= start && row[0] <= at);
}
