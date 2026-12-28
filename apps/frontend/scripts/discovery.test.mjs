import test from "node:test";
import assert from "node:assert/strict";
import {interpretWish,discoverySelection,weekSelection,timeline,homeCatalog,homeEventGroups,matchesCategories,calendarAnchor,nextFriday,cycleCategory,readCategoryChoice,upcomingEvents} from "../src/lib/discovery.ts";
import {calendarTimeline,matchesCalendarPeriod} from "../src/lib/discovery.ts";

test("selected weekend keeps separate times and ongoing ranges within the chosen days",()=>{
 const now=new Date("2026-11-07T14:00:00+03:00");
 const offer=(id,starts_on,starts_at,ends_on)=>({id,proposal:{sessions:[{starts_on,starts_at,ends_on}]}});
 const offers=[
  offer("past","2026-11-07","2026-11-07T11:00:00+03:00"),
  offer("tonight","2026-11-07","2026-11-07T18:00:00+03:00"),
  offer("date-only","2026-11-07",null),
  offer("range","2026-11-06","2026-11-06T12:00:00+03:00","2026-11-09"),
  offer("sunday","2026-11-08","2026-11-08T19:00:00+03:00"),
  offer("outside","2026-11-09",null),
 ].filter(event=>matchesCalendarPeriod(event.proposal.sessions[0],"weekend","",now));
 assert.deepEqual(calendarTimeline(offers,now,false,false,"all",undefined,true).map(({offer,hasTime})=>[offer.id,hasTime]),
  [["tonight",true],["date-only",false],["range",false],["sunday",true]]);
 assert.deepEqual(calendarTimeline(offers,now,false,false,"all",undefined,true)
  .filter(row=>row.ongoing).map(({offer})=>offer.id),["range"]);
 assert.deepEqual(calendarTimeline(offers,now,false,false,"evening",undefined,true).map(({offer})=>offer.id),["tonight","sunday"]);
});

test("home counts distant events and retains tomorrow after venue exclusions",()=>{
 const now=new Date("2026-11-07T20:00:00+03:00");
 const event=(id,day,time)=>({id,venue:id,proposal:{sessions:[{starts_on:day,starts_at:time}]}});
 const offers=[
  event("past","2026-11-07","2026-11-07T12:00:00+03:00"),
  event("today","2026-11-07","2026-11-07T21:00:00+03:00"),
  event("tomorrow","2026-11-08",null),
  event("distant","2027-02-01",null),
 ];
 const home=homeCatalog(offers,now);
 assert.equal(home.count,3);
 assert.deepEqual(home.nearby.map(event=>event.id),["today","tomorrow"]);
 const withoutExcluded=home.nearby.filter(event=>event.venue!=="today");
 assert.deepEqual(upcomingEvents(withoutExcluded,now).items.map(({offer})=>offer.id),["tomorrow"]);
});

test("after the last timed event in Moscow, undated hours do not prevent the tomorrow fallback",()=>{
 const offer=(id,day,start)=>({id,proposal:{sessions:[{starts_on:day,starts_at:start}]}});
 const offers=[
  offer("past","2026-11-07","2026-11-07T21:00:00+03:00"),
  offer("today-without-time","2026-11-07",null),
  offer("tomorrow-without-time","2026-11-08",null),
  offer("tomorrow-timed","2026-11-08","2026-11-08T13:00:00+03:00"),
 ];
 const evening=upcomingEvents(offers,new Date("2026-11-07T23:40:00+03:00"));
 assert.equal(evening.tomorrow,true);
 assert.deepEqual(evening.items.map(({offer})=>offer.id),["tomorrow-timed","tomorrow-without-time"]);
 const afternoon=upcomingEvents(offers,new Date("2026-11-07T17:00:00+03:00"));
 assert.equal(afternoon.tomorrow,false);
 assert.deepEqual(afternoon.items.map(({offer})=>offer.id),["past"]);
});
test("home separates timed sessions from overlapping date ranges without duplicate cards",()=>{
 const now=new Date("2026-11-09T12:00:00+03:00");
 const range={starts_on:"2026-11-07",ends_on:"2026-11-20"};
 const offers=[
  {id:"timed",proposal:{sessions:[range,{starts_on:"2026-11-09",starts_at:"2026-11-09T19:00:00+03:00"}]}},
  {id:"exhibition",proposal:{sessions:[range]}},
 ];
 const {nearby}=homeCatalog(offers,now);
 const groups=homeEventGroups(nearby,now);
 assert.deepEqual(groups.items.map(({offer})=>offer.id),["timed"]);
 assert.deepEqual(groups.other.map(({offer,day})=>[offer.id,day]),[["exhibition","2026-11-09"]]);
 assert.deepEqual(groups.other[0].periods,["7 ноября — 20 ноября"]);
});
test("home retains tomorrow's date-only session when the evening is over",()=>{
 const now=new Date("2026-11-09T23:40:00+03:00");
 const offer={id:"tomorrow",proposal:{sessions:[{starts_on:"2026-11-10"}]}};
 const groups=homeEventGroups(homeCatalog([offer],now).nearby,now);
 assert.equal(groups.tomorrow,true);
 assert.deepEqual(groups.items.map(({offer,periods})=>[offer.id,periods]),[["tomorrow",["10 ноября"]]]);
 assert.deepEqual(groups.other,[]);
});
test("home secondary section requires a verified range across calendar days",()=>{
 const now=new Date("2026-11-09T12:00:00+03:00");
 const today="2026-11-09", tomorrow="2026-11-10";
 const event=(id,...sessions)=>({id,proposal:{sessions}});
 const offers=[
  event("timed",{starts_on:today,starts_at:"2026-11-09T19:00:00+03:00"}),
  event("single",{starts_on:today}),
  event("same-day-end",{starts_on:today,ends_on:today}),
  event("separate-sessions",{starts_on:today},{starts_on:tomorrow}),
  event("spanning",{starts_on:"2026-11-08",ends_on:tomorrow,starts_at:"2026-11-08T10:00:00+03:00"}),
  event("finished",{starts_on:"2026-11-08",ends_on:today,ends_at:"2026-11-09T10:00:00+03:00"}),
 ];
 const groups=homeEventGroups(homeCatalog(offers,now).nearby,now);
 assert.deepEqual(groups.items.map(({offer})=>offer.id),["timed"]);
 assert.deepEqual(groups.other.map(({offer})=>offer.id),["spanning"]);
});
test("wish combines weekend, children and an actual format",()=>{
 const r=interpretWish("Хочу на выходных с ребёнком на мастер-класс");
 assert.equal(r.when,"weekend");assert.equal(r.category,"workshop");assert.equal(r.children,true);
});
test("unsupported price and location are disclosed, unknown wishes use text search",()=>{
 assert.equal(interpretWish("Бесплатный концерт рядом вечером").unsupported,true);
 assert.equal(interpretWish("Севкабель").recognized,false);
 assert.equal(interpretWish("музыка завтра").when,"tomorrow");
});
test("multiple formats are disclosed instead of silently claiming a combined search",()=>assert.equal(interpretWish("Лекция и концерт").multiple,true));
function offer(id,venue,category,date=null){return {id,venue,categories:[category],image_url:null,proposal:{sessions:[{starts_on:date}]}};}
test("discovery represents available venues and formats without duplicating items",()=>{
 const pool=[...Array.from({length:20},(_,i)=>offer('e'+i,'Музей','exhibition','2026-04-01')),offer('m','Клуб','music','2026-11-06'),offer('t','Театр','theatre'),offer('l','Библиотека','lecture')];
 const r=discoverySelection(pool,'2026-11-04');
 assert.equal(new Set(r.map(x=>x.venue)).size,4);assert.equal(new Set(r.flatMap(x=>x.categories)).size,4);
 assert.equal(new Set(r.map(x=>x.id)).size,r.length);assert.ok(r.length<pool.length);
 assert.notEqual(r[0].categories[0],'exhibition');
 assert.deepEqual(discoverySelection(pool,'2026-11-04'),r);
});
test("small and empty catalogs stay truthful",()=>{
 assert.deepEqual(discoverySelection([],'2026-11-04'),[]);
 const x=[offer('a','Музей','other')];assert.deepEqual(discoverySelection(x,'2026-11-04'),x);
});

test("showcase caps each venue at two genuinely different formats",()=>{
 const pool=[offer('a','А','music'),offer('b','А','music'),offer('c','А','cinema'),offer('d','А','quiz'),offer('e','Б','exhibition'),offer('f','Б','exhibition')];
 const r=discoverySelection(pool,'2026-11-04');
 assert.equal(r.filter(o=>o.venue==='А').length,2);
 assert.equal(new Set(r.filter(o=>o.venue==='А').flatMap(o=>o.categories)).size,2);
 assert.equal(r.filter(o=>o.venue==='Б').length,1);
});

test("seven Moscow calendar days include ongoing events and exclude unknown years",()=>{
 const ongoing=offer('ongoing','Музей','exhibition','2026-10-01');ongoing.proposal.sessions[0].ends_on='2026-11-20';
 const last=offer('last','Клуб','music','2026-11-10');
 const unknown=offer('unknown','Неизвестный год','lecture');
 const late=offer('late','Поздно','quiz','2026-11-11');
 const past=offer('past','Вчера','cinema','2026-11-03');
 assert.deepEqual(new Set(weekSelection([ongoing,last,unknown,late,past],'2026-11-04').map(x=>x.id)),new Set(['ongoing','last']));
});
test("week selection is capped at twelve and handles the year boundary",()=>{
 const pool=Array.from({length:30},(_,i)=>offer(String(i),'Площадка '+i,i%2?'music':'lecture','2027-01-02'));
 assert.equal(weekSelection(pool,'2026-12-29').length,12);
 assert.equal(weekSelection(pool,'2026-12-26').length,0);
});

test("weekly page fills twelve real events when there are fewer diverse pairs",()=>{
 const pool=Array.from({length:15},(_,i)=>offer(String(i),'Музей','exhibition','2026-11-05'));
 const r=weekSelection(pool,'2026-11-04');assert.equal(r.length,12);assert.equal(new Set(r.map(o=>o.id)).size,12);
});

test("category selection is OR, deselection works, empty means all",()=>{
 assert.equal(matchesCategories(['music'],['music','lecture']),true);
 assert.equal(matchesCategories(['lecture'],['music','lecture']),true);
 assert.equal(matchesCategories(['music'],['lecture']),false);
 assert.equal(matchesCategories(['music'],[]),true);
});
test("timeline hides a noon session at 20:00 Moscow even when it ends later",()=>{
 const past=offer('past','Клуб','music','2026-11-04');past.proposal.sessions[0].starts_at='2026-11-04T12:00:00+03:00';past.proposal.sessions[0].ends_at='2026-11-04T23:00:00+03:00';
 const future=offer('future','Клуб','music','2026-11-04');future.proposal.sessions[0].starts_at='2026-11-04T21:00:00+03:00';
 const tomorrow=offer('tomorrow','Клуб','music','2026-11-05');
 const yesterday=offer('yesterday','Клуб','music','2026-11-03');
 assert.deepEqual(timeline([tomorrow,past,yesterday,future],new Date('2026-11-04T20:00:00+03:00')).map(x=>x.id),['future','tomorrow']);
});
test("ongoing exhibitions sort as today and unknown dates are explicit opt-in",()=>{
 const exhibition=offer('e','Музей','exhibition','2026-10-01');exhibition.proposal.sessions[0].ends_on='2026-11-20';
 const tomorrow=offer('t','Театр','theatre','2026-11-05'),unknown=offer('u','Площадка','lecture');
 const now=new Date('2026-11-04T20:00:00+03:00');
 assert.deepEqual(timeline([unknown,tomorrow,exhibition],now).map(x=>x.id),['e','t']);
 assert.deepEqual(timeline([unknown,tomorrow,exhibition],now,false,true).map(x=>x.id),['e','t','u']);
});

test("ongoing events use the selected calendar day as their group label",()=>{
 const now=new Date('2026-11-04T20:00:00+03:00');
 assert.equal(calendarAnchor('tomorrow','',now),'2026-11-05');
 assert.equal(calendarAnchor('date','2026-11-10',now),'2026-11-10');
 assert.equal(calendarAnchor('weekend','',now),'2026-11-07');
 assert.equal(calendarAnchor('date','2026-11-01',now),'2026-11-04');
});

test("today's one-off event needs a confirmed future start, future dates and ongoing ranges remain",()=>{
 const today=offer('today','Клуб','music','2026-11-04');
 const tomorrow=offer('tomorrow','Клуб','music','2026-11-05');
 const ongoing=offer('range','Музей','exhibition','2026-11-01');ongoing.proposal.sessions[0].ends_on='2026-11-04';
 assert.deepEqual(timeline([today,tomorrow,ongoing],new Date('2026-11-04T20:00:00+03:00')).map(o=>o.id),['range','tomorrow']);
});

test("Friday navigation uses the nearest non-past Friday in Moscow",()=>{
 assert.equal(nextFriday(new Date('2026-11-04T20:00:00+03:00')),'2026-11-06');
 assert.equal(nextFriday(new Date('2026-11-06T20:00:00+03:00')),'2026-11-06');
 assert.equal(nextFriday(new Date('2026-11-07T10:00:00+03:00')),'2026-11-13');
 assert.equal(nextFriday(new Date('2026-12-31T10:00:00+03:00')),'2027-01-01');
});

test("category cycles neutral, selected, excluded, neutral",()=>{
 let choice={selected:[],excluded:[]};choice=cycleCategory(choice.selected,choice.excluded,'music');assert.deepEqual(choice,{selected:['music'],excluded:[]});
 choice=cycleCategory(choice.selected,choice.excluded,'music');assert.deepEqual(choice,{selected:[],excluded:['music']});
 assert.equal(matchesCategories(['music'],[],choice.excluded),false);
 choice=cycleCategory(choice.selected,choice.excluded,'music');assert.deepEqual(choice,{selected:[],excluded:[]});
 assert.equal(matchesCategories(['music','lecture'],['music'],['lecture']),false);
});
test("remembered categories validate storage and exclusion takes precedence",()=>{
 assert.deepEqual(readCategoryChoice(JSON.stringify({version:1,selected:['music','music','bad','lecture'],excluded:['lecture']}),['music','lecture']),{selected:['music'],excluded:['lecture']});
 assert.equal(readCategoryChoice('broken',['music']),null);
});
