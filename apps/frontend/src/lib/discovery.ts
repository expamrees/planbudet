export type TimeOfDay="all"|"morning"|"day"|"evening";
export const timeOptions=[
 ["all","В любое время","Без ограничения по часам"],
 ["morning","Утром","06:00–11:59"],
 ["day","Днём","12:00–17:59"],
 ["evening","Вечером","18:00–23:59"],
] as const;
const moscowHour=new Intl.DateTimeFormat("en-GB",{timeZone:"Europe/Moscow",hour:"2-digit",hourCycle:"h23"});
export function matchesTimeOfDay(startsAt:string|null|undefined,period:TimeOfDay){
 if(period==="all")return true;
 // A date alone or a timestamp without an offset is not a confirmed start time.
 if(!startsAt||!/(?:Z|[+-]\d{2}:\d{2})$/i.test(startsAt))return false;
 const instant=new Date(startsAt);if(!Number.isFinite(instant.getTime()))return false;
 const hour=Number(moscowHour.format(instant));
 return period==="morning"?hour>=6&&hour<12:period==="day"?hour>=12&&hour<18:hour>=18&&hour<24;
}
export type DiscoveryOffer = {id:string;title?:string;venue:string;categories:string[];image_url:string|null;proposal:{sessions:{starts_on:string|null;ends_on?:string|null;starts_at?:string|null;ends_at?:string|null}[]}};
type DiscoverySession = DiscoveryOffer["proposal"]["sessions"][number];
function spansCalendarDay(session:DiscoverySession,day:string,now:Date){
 const {starts_on:start,ends_on:end,ends_at:endTime}=session;
 return Boolean(start&&end&&start<end&&start<=day&&day<=end&&(!endTime||Date.parse(endTime)>now.getTime()));
}
export function interpretWish(value:string){
 const text=value.toLocaleLowerCase("ru").replace(/ё/g,"е");
 const when=/выходн/.test(text)?"weekend":/завтра/.test(text)?"tomorrow":/сегодня|сегодн/.test(text)?"today":"all";
 const children=/с ребен|с детьми|для детей|ребенк|детск/.test(text);
 const rules:[string,RegExp][]=[["workshop",/мастер[ -]?класс|воркшоп/],["quiz",/квиз|викторин/],["lecture",/лекци|лектор/],["exhibition",/выстав|искусств|музе/],["cinema",/кино|фильм/],["music",/музык|концерт|джаз/],["theatre",/спектак|театр/],["tour",/экскурс/],["sport",/спорт|настол|шахмат/],["festival",/фестив/],["meeting",/встреч|разговорн/]];
 const timeOfDay:TimeOfDay=/утром/.test(text)?"morning":/дн[её]м/.test(text)?"day":/вечером/.test(text)?"evening":"all";
 const formats=rules.filter(([,rule])=>rule.test(text)).map(([id])=>id);
 return {when,timeOfDay,category:formats[0]??"all",children,recognized:when!=="all"||timeOfDay!=="all"||children||formats.length>0,unsupported:/бесплат|недорог|рядом|поблизости|до \d+|после \d+/.test(text),multiple:formats.length>1};
}
export function discoverySelection<T extends DiscoveryOffer>(offers:T[],today:string):T[]{
 const pool=[...offers],result:T[]=[],venues=new Map<string,Set<string>>(),formats=new Set<string>();
 const format=(o:T)=>o.categories.find(c=>c!=="children"&&c!=="other")??"other";
 while(pool.length){
  let best=-1,bestScore=-Infinity;
  pool.forEach((o,index)=>{
   const main=format(o),seen=venues.get(o.venue);
   // Never invent a second format: single-format venues get one representative.
   if(seen && (seen.size>=2 || main==="other" || seen.has(main)))return;
   const dated=o.proposal.sessions.some(s=>s.starts_on!==null&&(s.ends_on??s.starts_on)>=today);
   const upcoming=o.proposal.sessions.some(s=>s.starts_on!==null&&s.starts_on>=today);
   const score=(o.categories.includes("children")&&!formats.has("children")?25:0)+(!formats.has(main)&&main!=="other"?100:0)+(!seen?40:0)+(upcoming?4:0)+(dated?3:0)+(o.image_url?1:0)-(result.length===0&&main==="exhibition"?2:0)-index/Math.max(pool.length,1);
   if(score>bestScore){best=index;bestScore=score;}
  });
  if(best<0)break;
  const [next]=pool.splice(best,1);result.push(next);
  const seen=venues.get(next.venue)??new Set<string>();seen.add(format(next));venues.set(next.venue,seen);formats.add(format(next));if(next.categories.includes("children"))formats.add("children");
 }
 return result;
}
export function moscowToday(now:Date=new Date()){return new Intl.DateTimeFormat("sv-SE",{timeZone:"Europe/Moscow",year:"numeric",month:"2-digit",day:"2-digit"}).format(now);}

export function weekSelection<T extends DiscoveryOffer>(offers:T[],today:string):T[]{
 const end=new Date(today+"T00:00:00Z");end.setUTCDate(end.getUTCDate()+6);
 const last=end.toISOString().slice(0,10);
 const eligible=offers.filter(o=>o.proposal.sessions.some(s=>s.starts_on!==null&&s.starts_on<=last&&(s.ends_on??s.starts_on)>=today));
 const diverse=discoverySelection(eligible,today).slice(0,12);
 const ids=new Set(diverse.map(o=>o.id));
 const nextDate=(o:T)=>o.proposal.sessions.map(s=>s.starts_on).filter((d):d is string=>d!==null&&d>=today).sort()[0]??"9999";
 const remaining=eligible.filter(o=>!ids.has(o.id)).sort((a,b)=>nextDate(a).localeCompare(nextDate(b)));
 return [...diverse,...remaining].slice(0,12);
}

export function timeline<T extends DiscoveryOffer>(offers:T[],now:Date,weekOnly=false,includeUndated=false,timeOfDay:TimeOfDay="all",includeTodayDateOnly=false):T[]{
 return calendarTimeline(offers,now,weekOnly,includeUndated,timeOfDay,moscowToday(now),includeTodayDateOnly).map(({offer})=>offer);
}

export function calendarTimeline<T extends DiscoveryOffer>(offers:T[],now:Date,weekOnly=false,includeUndated=false,timeOfDay:TimeOfDay="all",anchor=moscowToday(now),includeTodayDateOnly=false){
 const today=moscowToday(now);
 const instant=now.getTime();
 const end=new Date(today+"T00:00:00Z");end.setUTCDate(end.getUTCDate()+6);const last=end.toISOString().slice(0,10);
 const compare=(a:{day:string;time:number},b:{day:string;time:number})=>a.day.localeCompare(b.day)||(a.time===b.time?0:a.time-b.time);
 function next(offer:T){
  const sessions=offer.proposal.sessions as T["proposal"]["sessions"][number][];
  return sessions.flatMap(session=>{
   const start=session.starts_on;
   const startTime=session.starts_at?Date.parse(session.starts_at):Infinity;
   if(!start||(session.ends_on??start)<today||(weekOnly&&start>last)||!matchesTimeOfDay(session.starts_at,timeOfDay))return [];
   const day=start<anchor?anchor:start;
   const ongoing=includeTodayDateOnly&&spansCalendarDay(session,day,now)&&(day>start||startTime<=instant);
   if(ongoing&&timeOfDay!=="all")return [];
   if(!ongoing&&(session.starts_at?!(startTime>instant):!includeTodayDateOnly&&start===today&&(session.ends_on??today)===today))return [];
   return [{day,time:ongoing?Infinity:startTime,session,ongoing}];
  }).sort(compare)[0];
 }
 return offers.map(offer=>({offer,session:next(offer)}))
  .filter(({offer,session})=>session||(!weekOnly&&includeUndated&&timeOfDay==="all"&&offer.proposal.sessions.every(s=>!s.starts_on)))
  .sort((a,b)=>compare(a.session??{day:"9999",time:Infinity},b.session??{day:"9999",time:Infinity})||a.offer.title?.localeCompare(b.offer.title??"")||a.offer.id.localeCompare(b.offer.id))
  .map(({offer,session})=>({offer,day:session?.day??"unknown",session:session?.session,ongoing:session?.ongoing??false,hasTime:Number.isFinite(session?.time)}));
}

export function homeCatalog<T extends DiscoveryOffer>(offers:T[],now:Date){
 const today=moscowToday(now),tomorrow=calendarAnchor("tomorrow","",now);
 const active=timeline(offers,now);
 const activeIds=new Set(active.map(offer=>offer.id));
 const nearby=offers.filter(offer=>offer.proposal.sessions.some(session=>
  spansCalendarDay(session,today,now)||spansCalendarDay(session,tomorrow,now)||
  session.starts_on&&(session.starts_at
   ?activeIds.has(offer.id)&&(session.starts_on===today||session.starts_on===tomorrow)
   :session.starts_on<=tomorrow&&(session.ends_on??session.starts_on)>=today)));
 return {count:active.length,nearby};
}
export function matchesCategories(categories:string[],selected:string[],excluded:string[]=[]){return !excluded.some(c=>categories.includes(c))&&(!selected.length||selected.some(c=>categories.includes(c)));}
export function cycleCategory(selected:string[],excluded:string[],id:string){
 if(selected.includes(id))return {selected:selected.filter(c=>c!==id),excluded:[...excluded,id]};
 if(excluded.includes(id))return {selected,excluded:excluded.filter(c=>c!==id)};
 return {selected:[...selected,id],excluded};
}
export function readCategoryChoice(value:string|null,allowed:string[]){
 try{const x=JSON.parse(value??"null");if(x?.version!==1||!Array.isArray(x.selected)||!Array.isArray(x.excluded))return null;
 const excluded=[...new Set<string>(x.excluded.filter((c:unknown)=>typeof c==='string'&&allowed.includes(c)))];
 const selected=[...new Set<string>(x.selected.filter((c:unknown)=>typeof c==='string'&&allowed.includes(c)&&!excluded.includes(c)))];return {selected,excluded};}catch{return null;}
}

export function calendarAnchor(period:string,on:string,now:Date){
 const today=new Intl.DateTimeFormat("sv-SE",{timeZone:"Europe/Moscow"}).format(now);
 const day=new Date(today+"T00:00:00Z");
 if(period==='date'&&on)return on<today?today:on;
 if(period==='tomorrow')day.setUTCDate(day.getUTCDate()+1);
 if(period==='weekend'){const weekday=(day.getUTCDay()+6)%7;day.setUTCDate(day.getUTCDate()+(weekday<5?5-weekday:0));}
 return day.toISOString().slice(0,10);
}

export function upcomingEvents<T extends DiscoveryOffer>(offers:T[],now:Date){
 const forDay=(day:string,allowDateOnly:boolean)=>offers.flatMap(offer=>{
  let start:Date|undefined;
  let dateOnly=false;
  for(const session of offer.proposal.sessions){
   if(session.starts_on!==day)continue;
   if(!session.starts_at){dateOnly=true;continue;}
   const candidate=new Date(session.starts_at);
   if(candidate>now&&(!start||candidate<start))start=candidate;
  }
  return start||(allowDateOnly&&dateOnly)?[{offer,start,day}]:[];
 }).sort((a,b)=>(a.start?.getTime()??Infinity)-(b.start?.getTime()??Infinity));
 const today=forDay(moscowToday(now),false);
 return today.length?{tomorrow:false,items:today}:{tomorrow:true,items:forDay(calendarAnchor("tomorrow","",now),true)};
}

export function homeEventGroups<T extends DiscoveryOffer>(offers:T[],now:Date){
 const upcoming=upcomingEvents(offers,now);
 const items=upcoming.items.map(item=>({...item,periods:item.start?[]:[shortCalendarDate(item.day)]}));
 const day=calendarAnchor(upcoming.tomorrow?"tomorrow":"today","",now);
 const listedIds=new Set(items.map(item=>item.offer.id));
 const spanning=(date:string)=>offers.flatMap(offer=>{
  if(listedIds.has(offer.id))return [];
  const periods=offer.proposal.sessions.flatMap(session=>{
   const {starts_on:start,ends_on:end}=session;
   if(!start||!end||!spansCalendarDay(session,date,now))return [];
   return [`${shortCalendarDate(start)} — ${shortCalendarDate(end)}`];
  });
  return periods.length?[{offer,day:date,start:undefined,periods:[...new Set(periods)]}]:[];
 });
 const other=spanning(day);
 return {...upcoming,items,other:other.length||items.length?other:spanning(moscowToday(now))};
}

const calendarDateFormat=new Intl.DateTimeFormat("ru-RU",{day:"numeric",month:"long",timeZone:"UTC"});
function shortCalendarDate(date:string){
 return calendarDateFormat.format(new Date(`${date}T00:00:00Z`));
}

export function nextFriday(now:Date){
 const today=new Intl.DateTimeFormat("sv-SE",{timeZone:"Europe/Moscow"}).format(now);
 const day=new Date(today+"T00:00:00Z");day.setUTCDate(day.getUTCDate()+(5-day.getUTCDay()+7)%7);
 return day.toISOString().slice(0,10);
}

// Explicit dates and the full calendar must never inherit the home week's horizon.
export function usesWeekWindow(period:string,fullCalendar=false,savedOnly=false){
 return !fullCalendar&&!savedOnly&&['today','tomorrow','weekend'].includes(period);
}
export function matchesCalendarPeriod(session:DiscoveryOffer['proposal']['sessions'][number],period:string,on:string,now:Date){
 if(period==='all')return true;
 if(!session.starts_on)return false;
 const first=calendarAnchor(period,on,now);
 const last=new Date(first+'T00:00:00Z');
 if(period==='weekend'){
  // On Sunday calendarAnchor is today, so the weekend has just one day left.
  if(last.getUTCDay()===6)last.setUTCDate(last.getUTCDate()+1);
 }
 return session.starts_on<=last.toISOString().slice(0,10)&&(session.ends_on??session.starts_on)>=first;
}
