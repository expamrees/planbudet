import test from "node:test";
import assert from "node:assert/strict";
import { distanceKm, nearbyMatch, noNearbyFilter, verifiedPlaces } from "../src/lib/nearby.ts";

test("nearby mode combines radius and district and preserves unlocated events in normal mode", () => {
  const origin = verifiedPlaces[0];
  const url = "https://www.newhollandsp.ru/events/example";
  assert.equal(distanceKm(origin, origin), 0);
  assert.deepEqual(nearbyMatch(url, { ...noNearbyFilter, origin, radius: 1 }), { distance: 0 });
  assert.equal(nearbyMatch("https://sevcableport.ru/afisha", { ...noNearbyFilter, origin, radius: 1 }), null);
  assert.equal(nearbyMatch(url, { ...noNearbyFilter, origin, districts: ["Петроградский"] }), null);
  assert.equal(nearbyMatch(url, { ...noNearbyFilter, origin }, "Невский проспект, 28"), null);
  assert.equal(nearbyMatch("https://unknown.example", { ...noNearbyFilter, origin }), null);
  assert.deepEqual(nearbyMatch("https://unknown.example", noNearbyFilter), { distance: null });
});

test("clubs on a shared domain resolve to distinct venue addresses", () => {
  const clubs = verifiedPlaces.filter(place => place.host === "standupspb.ru");
  const [belinskogo, griboedova] = clubs;
  const filter = { ...noNearbyFilter, origin: belinskogo, radius: 1 };
  const url = "https://standupspb.ru/concert-example";
  assert.deepEqual(nearbyMatch(url, filter, null, belinskogo.venue), { distance: 0 });
  assert.equal(nearbyMatch(url, filter, null, griboedova.venue), null);
  assert.equal(nearbyMatch(url, filter), null);
  assert.equal(nearbyMatch(url, filter, griboedova.address, belinskogo.venue), null);
});

test("known session address variants resolve without matching a different building", () => {
  const stage = verifiedPlaces.find(place => place.host === "stagestandup.ru");
  const filter = { ...noNearbyFilter, origin: stage, radius: 1 };
  for (const address of stage.addressAliases) {
    assert.deepEqual(nearbyMatch("https://stagestandup.ru/", filter, address), { distance: 0 });
  }
  assert.equal(nearbyMatch("https://stagestandup.ru/", filter, "ул. Восстания, 24/27В"), null);
});

test("theatre districts follow the scene rather than the organizer domain", () => {
  const url = "https://teatrvo.ru/affiche/example";
  const filter = { ...noNearbyFilter, districts: ["Кировский"] };
  assert.deepEqual(nearbyMatch(url, filter, null, "Театр на Васильевском", "vasilievsky-stachka"), { distance: null });
  assert.deepEqual(nearbyMatch(url, filter, "площадь Стачек, 4"), { distance: null });
  assert.equal(nearbyMatch(url, filter, null, "Театр на Васильевском", "vasilievsky-main"), null);
  assert.equal(nearbyMatch(url, filter), null);
  assert.equal(nearbyMatch(url, filter, "площадь Стачек, 4", "Театр на Васильевском", "vasilievsky-main"), null);
});

test("touring organizers match only an individually confirmed event page", () => {
  const filter = { ...noNearbyFilter, districts: ["Адмиралтейский"] };
  assert.deepEqual(nearbyMatch("https://www.spdm.ru/141126k/?utm_source=example", filter), { distance: null });
  assert.equal(nearbyMatch("https://www.spdm.ru/131126k", filter), null);
  assert.equal(nearbyMatch("https://www.spdm.ru/141126k-other", filter), null);
  assert.equal(nearbyMatch("https://www.spdm.ru/141126k", filter, "Михайловская ул., 2"), null);
});

test("a reused event page resolves only for the verified session date", () => {
  const url = "https://b2b-community.ru/konfa";
  const filter = { ...noNearbyFilter, districts: ["Петроградский"] };
  assert.deepEqual(nearbyMatch(url, filter, null, undefined, null, "2026-11-26"), { distance: null });
  assert.equal(nearbyMatch(url, filter, null, undefined, null, "2026-11-27"), null);
  assert.equal(nearbyMatch(url, filter), null);
});
