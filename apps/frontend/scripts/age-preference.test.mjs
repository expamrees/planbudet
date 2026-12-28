import test from "node:test";
import assert from "node:assert/strict";
import { allowsVenue, parseAgePreference, visibleOffers } from "../src/lib/age-preference.ts";

test("age selection hides restricted venues before confirmation and in the under-18 catalog", () => {
  assert.equal(parseAgePreference("invalid"), undefined);
  assert.equal(allowsVenue("Wine & Dine"), false);
  assert.equal(allowsVenue("Stage StandUp Club", "under18"), false);
  assert.equal(allowsVenue("Stage StandUp Club", "adult"), true);
  assert.equal(allowsVenue("Noisy River", "under18"), true);
});

test("mixed venues retain events without an adult or alcohol program", () => {
  const events = [
    { venue: "Палкинъ", title: "Дегустация мороженого" },
    { venue: "Чайная студия", title: "Дегустация выдержанных пуэров" },
    { venue: "Театр", title: "Винни-Пух" },
    { venue: "Ресторан", title: "Ужин с дегустацией вин" },
    { venue: "Театр", title: "Спектакль 18+" },
    { venue: "Ресторан", title: "Вечер у камина", adult_only: true },
    { venue: "Ласточка", title: "Концерт" },
  ];
  assert.deepEqual(visibleOffers(events, "under18"), events.slice(0, 3));
  assert.deepEqual(visibleOffers(events), events.slice(0, 3));
  assert.deepEqual(visibleOffers(events, "adult"), events);
});
