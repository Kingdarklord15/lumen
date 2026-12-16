/** The backend sends times as seconds since 1970; these turn them into something readable. */

export function timeAgo(seconds: number | null | undefined): string {
  if (!seconds) return "never";
  const age = Date.now() / 1000 - seconds;
  if (age < 60) return "just now";
  if (age < 3600) return `${Math.floor(age / 60)} min ago`;
  if (age < 86400) return `${Math.floor(age / 3600)} h ago`;
  if (age < 30 * 86400) return `${Math.floor(age / 86400)} d ago`;
  return new Date(seconds * 1000).toLocaleDateString();
}

export function dateTime(seconds: number | null | undefined): string {
  return seconds ? new Date(seconds * 1000).toLocaleString() : "—";
}
