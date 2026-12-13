const dateTime = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });

export function formatDateTime(value: string): string {
  return dateTime.format(new Date(value));
}

export function utcBar(value: string, fraction: string): string {
  // The controls use whole seconds. Every bar has the same fractional part because
  // intervals are whole minutes. Avoid rounding microseconds through a JS Date.
  const seconds = value.length === 16 ? `${value}:00` : value;
  return `${seconds}${fraction}Z`;
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  const units = ["KiB", "MiB", "GiB"];
  let value = bytes / 1024;
  let unit = 0;
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024;
    unit += 1;
  }
  return `${value.toFixed(value >= 10 ? 0 : 1)} ${units[unit]}`;
}
