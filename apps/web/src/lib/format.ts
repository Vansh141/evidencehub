export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  const units = ["KB", "MB", "GB"];
  let value = bytes / 1024;
  let unit = 0;
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024;
    unit += 1;
  }
  return `${value.toFixed(value >= 10 ? 0 : 1)} ${units[unit]}`;
}

const dateFormatter = new Intl.DateTimeFormat(undefined, {
  year: "numeric",
  month: "short",
  day: "numeric",
});
const dateTimeFormatter = new Intl.DateTimeFormat(undefined, {
  month: "short",
  day: "numeric",
  hour: "2-digit",
  minute: "2-digit",
});

export function formatDate(iso: string): string {
  return dateFormatter.format(new Date(iso));
}

export function formatDateTime(iso: string): string {
  return dateTimeFormatter.format(new Date(iso));
}

export function formatPercent(value: number | null | undefined, digits = 0): string {
  return value === null || value === undefined ? "—" : `${(value * 100).toFixed(digits)}%`;
}

export function formatMs(value: number | null | undefined): string {
  if (value === null || value === undefined) return "—";
  return value >= 1000 ? `${(value / 1000).toFixed(2)} s` : `${Math.round(value)} ms`;
}

export function formatScore(value: number | null | undefined, digits = 3): string {
  return value === null || value === undefined ? "—" : value.toFixed(digits);
}

export function initials(name: string): string {
  return name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase())
    .join("");
}

export function sourceLocation(page: number | null, section: string | null): string {
  const parts: string[] = [];
  if (page) parts.push(`p. ${page}`);
  if (section) parts.push(section.split(" > ").slice(-2).join(" › "));
  return parts.join(" · ");
}

/** Cross-encoder logits are unbounded; map them to a coarse label for humans. */
export function relevanceLabel(score: number | null): { label: string; tone: string } {
  if (score === null) return { label: "Unscored", tone: "text-muted-foreground" };
  if (score >= 5) return { label: "High relevance", tone: "text-emerald-600" };
  if (score >= 0) return { label: "Medium relevance", tone: "text-amber-600" };
  return { label: "Low relevance", tone: "text-rose-600" };
}
