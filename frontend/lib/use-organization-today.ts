"use client";

import { useEffect, useState } from "react";

import { apiFetch, orgPath } from "@/lib/api";
import { getOrganizationId } from "@/lib/auth-storage";

/** Today's calendar date ("YYYY-MM-DD") in an IANA timezone. The backend
 * decides "is this payment date in the future" by the ORGANIZATION's
 * timezone, so the date picker must default and cap to the same day -- the
 * browser's own date can be a day off near midnight. An invalid timezone
 * falls back to the browser's local date. */
export function todayInTimezone(timezone: string | null | undefined, now: Date = new Date()): string {
  if (timezone) {
    try {
      // The en-CA locale formats dates as YYYY-MM-DD.
      return new Intl.DateTimeFormat("en-CA", {
        timeZone: timezone,
        year: "numeric",
        month: "2-digit",
        day: "2-digit",
      }).format(now);
    } catch {
      // fall through to the local date
    }
  }
  const local = new Date(now.getTime() - now.getTimezoneOffset() * 60_000);
  return local.toISOString().slice(0, 10);
}

// One timezone lookup per organization per page load, shared by every dialog.
const timezoneByOrg = new Map<string, Promise<string | null>>();

function loadOrganizationTimezone(orgId: string): Promise<string | null> {
  let pending = timezoneByOrg.get(orgId);
  if (!pending) {
    pending = apiFetch<{ timezone?: string }>(orgPath())
      .then((profile) => profile.timezone ?? null)
      .catch(() => {
        // Do not cache a failure: the next dialog may succeed.
        timezoneByOrg.delete(orgId);
        return null;
      });
    timezoneByOrg.set(orgId, pending);
  }
  return pending;
}

/** Test hook: forget cached timezones. */
export function resetOrganizationTodayCache(): void {
  timezoneByOrg.clear();
}

/** The organization's "today". Starts as the browser's local date and
 * corrects itself once the organization's timezone is known. */
export function useOrganizationToday(): string {
  const [today, setToday] = useState<string>(() => todayInTimezone(null));

  useEffect(() => {
    const orgId = getOrganizationId();
    if (!orgId) return;
    let cancelled = false;
    void loadOrganizationTimezone(orgId).then((timezone) => {
      if (!cancelled && timezone) setToday(todayInTimezone(timezone));
    });
    return () => {
      cancelled = true;
    };
  }, []);

  return today;
}
