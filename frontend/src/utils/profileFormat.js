export function formatProfileNumber(value, unavailable = "Not available") {
  if (value === null || value === undefined || value === "") return unavailable;
  const parsed = typeof value === "number" ? value : Number(value);
  return Number.isFinite(parsed) ? parsed.toLocaleString() : unavailable;
}

export function formatProfileScore(value) {
  if (value === null || value === undefined || value === "") return "Not available";
  const parsed = typeof value === "number" ? value : Number(value);
  return Number.isFinite(parsed) && parsed >= 0 && parsed <= 100 ? `${parsed}/100` : "Not available";
}

export function profileScoreWidth(value) {
  if (value === null || value === undefined || value === "") return "0%";
  const parsed = typeof value === "number" ? value : Number(value);
  return Number.isFinite(parsed) ? `${Math.max(0, Math.min(100, parsed))}%` : "0%";
}
