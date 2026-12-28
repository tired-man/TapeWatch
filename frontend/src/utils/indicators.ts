import type { Time } from "lightweight-charts";
import type { UnifiedKline } from "../types";

export interface LinePoint {
  time: Time;
  value: number;
}

export interface HistPoint {
  time: Time;
  value: number;
  color: string;
}

export function calcSMA(bars: UnifiedKline[], period: number): LinePoint[] {
  const out: LinePoint[] = [];
  let sum = 0;
  for (let i = 0; i < bars.length; i++) {
    sum += bars[i].close;
    if (i >= period) sum -= bars[i - period].close;
    if (i >= period - 1) {
      out.push({ time: bars[i].open_time as Time, value: +(sum / period).toFixed(4) });
    }
  }
  return out;
}

export function calcBOLL(bars: UnifiedKline[], period = 20, mult = 2) {
  const upper: LinePoint[] = [];
  const mid: LinePoint[] = [];
  const lower: LinePoint[] = [];
  for (let i = period - 1; i < bars.length; i++) {
    let sum = 0;
    for (let j = i - period + 1; j <= i; j++) sum += bars[j].close;
    const mean = sum / period;
    let sq = 0;
    for (let j = i - period + 1; j <= i; j++) sq += (bars[j].close - mean) ** 2;
    const std = Math.sqrt(sq / period);
    const t = bars[i].open_time as Time;
    mid.push({ time: t, value: +mean.toFixed(4) });
    upper.push({ time: t, value: +(mean + mult * std).toFixed(4) });
    lower.push({ time: t, value: +(mean - mult * std).toFixed(4) });
  }
  return { upper, mid, lower };
}

export function calcMACD(
  bars: UnifiedKline[],
  upHex: string,
  downHex: string,
  fast = 12,
  slow = 26,
  signal = 9
) {
  const dif: LinePoint[] = [];
  const dea: LinePoint[] = [];
  const hist: HistPoint[] = [];
  if (bars.length === 0) return { dif, dea, hist };

  const kFast = 2 / (fast + 1);
  const kSlow = 2 / (slow + 1);
  const kSig = 2 / (signal + 1);

  let emaFast = bars[0].close;
  let emaSlow = bars[0].close;
  let deaVal = 0;

  for (let i = 0; i < bars.length; i++) {
    const c = bars[i].close;
    emaFast = i === 0 ? c : c * kFast + emaFast * (1 - kFast);
    emaSlow = i === 0 ? c : c * kSlow + emaSlow * (1 - kSlow);
    const difVal = emaFast - emaSlow;
    deaVal = i === 0 ? difVal : difVal * kSig + deaVal * (1 - kSig);
    const macdBar = (difVal - deaVal) * 2;
    const t = bars[i].open_time as Time;
    dif.push({ time: t, value: +difVal.toFixed(4) });
    dea.push({ time: t, value: +deaVal.toFixed(4) });
    hist.push({ time: t, value: +macdBar.toFixed(4), color: macdBar >= 0 ? upHex : downHex });
  }
  return { dif, dea, hist };
}

export function calcRSI(bars: UnifiedKline[], period: number): LinePoint[] {
  const out: LinePoint[] = [];
  if (bars.length <= period) return out;
  let avgGain = 0;
  let avgLoss = 0;
  for (let i = 1; i <= period; i++) {
    const diff = bars[i].close - bars[i - 1].close;
    if (diff >= 0) avgGain += diff;
    else avgLoss -= diff;
  }
  avgGain /= period;
  avgLoss /= period;
  const firstRsi = avgLoss === 0 ? 100 : 100 - 100 / (1 + avgGain / avgLoss);
  out.push({ time: bars[period].open_time as Time, value: +firstRsi.toFixed(2) });

  for (let i = period + 1; i < bars.length; i++) {
    const diff = bars[i].close - bars[i - 1].close;
    const gain = diff > 0 ? diff : 0;
    const loss = diff < 0 ? -diff : 0;
    avgGain = (avgGain * (period - 1) + gain) / period;
    avgLoss = (avgLoss * (period - 1) + loss) / period;
    const rsi = avgLoss === 0 ? 100 : 100 - 100 / (1 + avgGain / avgLoss);
    out.push({ time: bars[i].open_time as Time, value: +rsi.toFixed(2) });
  }
  return out;
}

export function calcKDJ(bars: UnifiedKline[], n = 9) {
  const kLine: LinePoint[] = [];
  const dLine: LinePoint[] = [];
  const jLine: LinePoint[] = [];
  let k = 50;
  let d = 50;

  for (let i = 0; i < bars.length; i++) {
    const start = Math.max(0, i - n + 1);
    let highest = -Infinity;
    let lowest = Infinity;
    for (let j = start; j <= i; j++) {
      if (bars[j].high > highest) highest = bars[j].high;
      if (bars[j].low < lowest) lowest = bars[j].low;
    }
    const rsv = highest === lowest ? 50 : ((bars[i].close - lowest) / (highest - lowest)) * 100;
    k = (2 / 3) * k + (1 / 3) * rsv;
    d = (2 / 3) * d + (1 / 3) * k;
    const jVal = 3 * k - 2 * d;
    const t = bars[i].open_time as Time;
    kLine.push({ time: t, value: +k.toFixed(2) });
    dLine.push({ time: t, value: +d.toFixed(2) });
    jLine.push({ time: t, value: +jVal.toFixed(2) });
  }
  return { kLine, dLine, jLine };
}
