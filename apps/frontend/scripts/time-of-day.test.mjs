import test from "node:test";
import assert from "node:assert/strict";
import {calendarAnchor,calendarTimeline,matchesTimeOfDay,timeline,interpretWish,usesWeekWindow,matchesCalendarPeriod,matchesCategories} from "../src/lib/discovery.ts";

test("day filters group continuing events on the chosen day after timed sessions",()=>{
 const now=new Date("2026-11-13T12:00:00+03:00");
 const session=(starts_on,starts_at=null,ends_on=null)=>({starts_on,starts_at,ends_on});
 const event=(id,...sessions)=>({id,title:id,proposal:{sessions}});
 const rows=[
  event("range",session("2026-11-10",null,"2026-11-20")),
  event("unknown-time",session("2026-11-14")),
  event("night",session("2026-11-14","2026-11-14T19:00:00+03:00")),
  event("early",session("2026-11-14","2026-11-14T09:00:00+03:00")),
  event("mixed",session("2026-11-14"),session("2026-11-14","2026-11-14T15:00:00+03:00")),
  event("sunday",session("2026-11-15","2026-11-15T10:00:00+03:00")),
 ];
 for(const period of ["tomorrow","date","weekend"]){
  const chosen="2026-11-14";
  const scoped=rows.map(offer=>({...offer,proposal:{sessions:offer.proposal.sessions.filter(s=>matchesCalendarPeriod(s,period,chosen,now))}}));
  const anchor=calendarAnchor(period,chosen,now);
  const result=calendarTimeline(scoped,now,false,false,"all",anchor);
  assert.deepEqual(result.map(row=>row.offer.id),["early","mixed","night","range","unknown-time",...(period==="weekend"?["sunday"]:[])]);
  assert.equal(result[1].session.starts_at,"2026-11-14T15:00:00+03:00");
  assert.equal(result[3].day,chosen);
  assert.deepEqual(calendarTimeline(scoped,now,false,false,"evening",anchor).map(row=>row.offer.id),["night"]);
 }
});

test("Moscow daypart boundaries use start time without overlaps",()=>{
 for(const [hour,minute,expected] of [[5,59,null],[6,0,'morning'],[11,59,'morning'],[12,0,'day'],[17,59,'day'],[18,0,'evening'],[23,59,'evening']]){
  const start=`2026-11-06T${String(hour).padStart(2,'0')}:${String(minute).padStart(2,'0')}:00+03:00`;
  assert.equal(matchesTimeOfDay(start,'all'),true);
  for(const period of ['morning','day','evening'])assert.equal(matchesTimeOfDay(start,period),period===expected);
 }
});
test("time selection uses Europe/Moscow rather than browser timezone",()=>{
 assert.equal(matchesTimeOfDay('2026-11-06T09:00:00Z','day'),true);
 assert.equal(matchesTimeOfDay('2026-11-06T09:00:00Z','morning'),false);
 assert.equal(matchesTimeOfDay('2026-11-05T21:30:00Z','evening'),false);
});
test("unknown or offsetless time stays unknown and can appear only with any time",()=>{
 for(const value of [null,undefined,'','not a date','2026-11-06','2026-11-06T10:00:00']){
  assert.equal(matchesTimeOfDay(value,'all'),true);
  for(const period of ['morning','day','evening'])assert.equal(matchesTimeOfDay(value,period),false);
 }
});
function event(id,start){return {id,title:id,venue:'TEST ONLY',image_url:null,categories:['music'],proposal:{sessions:[{starts_on:'2026-11-06',starts_at:start}]}};}
test("daypart filters only future sessions; date-only events are not assigned hours",()=>{
 const now=new Date('2026-11-05T12:00:00+03:00');
 const rows=[event('unknown',null),event('morning','2026-11-06T10:00:00+03:00'),event('evening','2026-11-06T20:00:00+03:00')];
 assert.deepEqual(timeline(rows,now,false,false,'evening').map(o=>o.id),['evening']);
 assert.equal(timeline(rows,now).length,3);
 assert.deepEqual(timeline(rows,new Date('2026-11-06T21:00:00+03:00'),false,false,'evening'),[]);
});
test("multiple sessions retain an event only when one eligible session matches",()=>{
 const mixed=event('mixed','2026-11-06T10:00:00+03:00');mixed.proposal.sessions.push({starts_on:'2026-11-06',starts_at:'2026-11-06T20:00:00+03:00'});
 assert.equal(timeline([mixed],new Date('2026-11-05T12:00:00+03:00'),false,false,'evening').length,1);
});
test("wish can now apply confirmed morning/day/evening filters",()=>{
 assert.equal(interpretWish('музыка завтра вечером').timeOfDay,'evening');
 assert.equal(interpretWish('утром').recognized,true);
 assert.equal(interpretWish('днём').timeOfDay,'day');
 assert.equal(interpretWish('концерт вечером').unsupported,false);
 assert.equal(interpretWish('бесплатно рядом вечером').unsupported,true);
});

test("explicit dates and any day never inherit the home week horizon",()=>{
 for(const period of ['date','all'])for(const full of [false,true])assert.equal(usesWeekWindow(period,full),false);
 for(const period of ['today','tomorrow','weekend']){
  assert.equal(usesWeekWindow(period),true);
  assert.equal(usesWeekWindow(period,true),false);
  assert.equal(usesWeekWindow(period,false,true),false);
 }
});

test("far future date plus evening and excluded categories retains eligible events",()=>{
 const now=new Date('2026-11-05T12:00:00+03:00');
 for(const day of ['2026-11-14','2026-12-25','2027-05-10']){
  const rows=[event('evening',`${day}T20:00:00+03:00`),event('morning',`${day}T10:00:00+03:00`),event('excluded',`${day}T19:00:00+03:00`)];
  rows.forEach(o=>o.proposal.sessions[0].starts_on=day);rows[2].categories=['children'];
  const dated=rows.map(o=>({...o,proposal:{sessions:o.proposal.sessions.filter(s=>matchesCalendarPeriod(s,'date',day,now))}}));
  const result=timeline(dated,now,usesWeekWindow('date'),false,'evening').filter(o=>matchesCategories(o.categories,[],['children','exhibition','tour']));
  assert.deepEqual(result.map(o=>o.id),['evening']);
 }
});

test("a different session cannot satisfy the selected day's time filter",()=>{
 const now=new Date('2026-11-05T12:00:00+03:00');
 const offer=event('multi','2026-11-06T20:00:00+03:00');
 offer.proposal.sessions.push({starts_on:'2026-11-14',starts_at:'2026-11-14T10:00:00+03:00'});
 offer.proposal.sessions=offer.proposal.sessions.filter(s=>matchesCalendarPeriod(s,'date','2026-11-14',now));
 assert.equal(timeline([offer],now,false,false,'evening').length,0);
 assert.equal(timeline([offer],now,false,false,'morning').length,1);
 assert.equal(offer.proposal.sessions[0].starts_on,'2026-11-14');
});

test("calendar period preserves ongoing ranges, future dates and weekend boundaries",()=>{
 const now=new Date('2026-11-05T12:00:00+03:00');
 assert.equal(matchesCalendarPeriod({starts_on:'2026-11-01',ends_on:'2026-11-30'},'date','2026-11-14',now),true);
 assert.equal(matchesCalendarPeriod({starts_on:'2026-11-13'},'date','2026-11-14',now),false);
 for(const day of ['2026-11-07','2026-11-08'])assert.equal(matchesCalendarPeriod({starts_on:day},'weekend','',now),true);
 assert.equal(matchesCalendarPeriod({starts_on:'2026-11-09'},'weekend','',now),false);
 assert.equal(matchesCalendarPeriod({starts_on:'2027-05-10'},'all','',now),true);
 assert.equal(matchesCalendarPeriod({starts_on:null},'date','2026-11-14',now),false);
 const sunday=new Date('2026-11-08T12:00:00+03:00');
 assert.equal(matchesCalendarPeriod({starts_on:'2026-11-08'},'weekend','',sunday),true);
 assert.equal(matchesCalendarPeriod({starts_on:'2026-11-09'},'weekend','',sunday),false);
});
