import { cookies } from "next/headers";
import { agePreferenceCookie, parseAgePreference } from "./age-preference";

export async function readAgePreference() {
  return parseAgePreference((await cookies()).get(agePreferenceCookie)?.value);
}
