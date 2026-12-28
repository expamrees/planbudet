"use server";

import { cookies } from "next/headers";
import { agePreferenceCookie, parseAgePreference } from "../lib/age-preference";

export async function saveAgePreference(form: FormData) {
  const value = form.get("age");
  const preference = typeof value === "string" ? parseAgePreference(value) : undefined;
  if (!preference) return;
  (await cookies()).set(agePreferenceCookie, preference, { path: "/", sameSite: "lax", httpOnly: true });
}
