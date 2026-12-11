export const pct = (v: number, d = 1) => `${(100 * v).toFixed(d)}%`;
export const num = (v: number, d = 2) => v.toLocaleString("en-CH", { minimumFractionDigits: d, maximumFractionDigits: d });
export const int = (v: number) => Math.round(v).toLocaleString("en-CH");
export const chf = (v: number) => `CHF ${num(v, 2)}`;
export const family = (s: string) => s.replace(/_/g, " ");
