/** Date arithmetic for the statement's period presets, on plain "YYYY-MM-DD"
 * strings in UTC so a daylight-saving change can never shift a day. "Today" is
 * always passed in (the organization's own today), never read from the clock. */

export function addDays(isoDate: string, days: number): string {
  const d = new Date(`${isoDate}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + days);
  return d.toISOString().slice(0, 10);
}

export type StatementPreset = "last30" | "last90" | "thisYear";

export function presetRange(preset: StatementPreset, today: string): { from: string; to: string } {
  if (preset === "last30") return { from: addDays(today, -29), to: today };
  if (preset === "last90") return { from: addDays(today, -89), to: today };
  return { from: `${today.slice(0, 4)}-01-01`, to: today };
}

/** The period is valid when it does not start after it ends and does not end
 * in the future (the backend refuses both, with the same rule). */
export function isValidPeriod(from: string, to: string, today: string): boolean {
  return Boolean(from) && Boolean(to) && from <= to && to <= today;
}
