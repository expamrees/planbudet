import test from "node:test";
import assert from "node:assert/strict";
import {cardSchedule,eventCountLabel} from "../src/lib/catalog.ts";
import {taggedOrganizerUrl} from "../src/lib/utm.ts";

test("organizer links add stable UTM tags and retain ticket parameters and fragment",()=>{
 const url=new URL(taggedOrganizerUrl("https://example.org/tickets?session=12&utm_source=old#buy","catalog","event-id"));
 assert.equal(url.searchParams.get("session"),"12");
 assert.equal(url.searchParams.get("utm_source"),"planbudet");
 assert.equal(url.searchParams.get("utm_medium"),"referral");
 assert.equal(url.searchParams.get("utm_campaign"),"spb_afisha");
 assert.equal(url.searchParams.get("utm_content"),"catalog_event-id");
 assert.equal(url.hash,"#buy");
});

test("catalog counts use the Russian plural including teens and compound numbers",()=>{
 for(const count of [1,21,101]) assert.equal(eventCountLabel(count),`${count} повод`);
 for(const count of [2,4,22,104]) assert.equal(eventCountLabel(count),`${count} повода`);
 for(const count of [0,5,11,12,13,14,25,111,114]) assert.equal(eventCountLabel(count),`${count} поводов`);
});
test("numeric ranges display months without years",()=>assert.equal(cardSchedule("28.11.2026 - 29.11.2026"),"28 ноября - 29 ноября"));
test("Russian range across years keeps both dates",()=>assert.equal(cardSchedule("13 ноября — 31 января 2027"),"13 ноября — 31 января"));
test("time is preserved",()=>assert.equal(cardSchedule("05.11.2026, 20:30"),"5 ноября, 20:30"));
test("missing schedule displays no warning",()=>assert.equal(cardSchedule(null),""));

test("end-only date keeps its meaning without technical labels",()=>assert.equal(cardSchedule("до 05.12.2026 Публичная программа"),"до 5 декабря"));

test("overnight event displays both times without FAQ prose or year",()=>assert.equal(cardSchedule("В ночь с 4 на 5 декабря 2026 года, с 21:00 до 06:00 — девять часов рейва. Санкт-Петербург, клуб SOUND."),"4 декабря, 21:00 — 5 декабря, 06:00"));
test("promoter badges display date and start without venue and floor metadata",()=>assert.equal(cardSchedule("11 ДЕКАБРЯ / 2026 СПБ • FACTORY • 23:00 2 ТАНЦПОЛА • 18+"),"11 декабря, 23:00"));
test("botanical date prefix displays range without article prose",()=>assert.equal(cardSchedule("С 7 по 22 ноября 2026 года в Ботаническом саду пройдет выставка."),"7–22 ноября"));

test("K30 slash separates date and time",()=>assert.equal(cardSchedule("6 ноября / 22:00"),"6 ноября, 22:00"));
test("club hall stays outside the short date",()=>assert.equal(cardSchedule("20 ноября 2026 — 19 :00, большой зал"),"20 ноября, 19:00"));
test("explicit future year stays hidden in club card date",()=>assert.equal(cardSchedule("22 января 2027 — 19:00, малый зал"),"22 января, 19:00"));
