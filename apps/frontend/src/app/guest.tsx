"use client";
import { Fragment, useEffect, useState, useMemo, useDeferredValue, useRef } from "react";
import {CityCoverArt} from "../components/city-cover-art";
import { GamingHomeEntry, GamingNavLink } from "../components/gaming-entry";
import {DayWeather,useCityForecast} from "../components/city-weather";
import {VenueDirectory} from "../components/venue-directory";
import {EventCover} from "../components/event-cover";
import {FreeEventFeedback} from "../components/free-event-feedback";
import {AnalyticsOptOut, OrganizerLink} from "../components/analytics";
import {track} from "../lib/analytics-client";
import type {LinkPlacement} from "../lib/utm";
import {allowsVenue, type AgePreference} from "../lib/age-preference";
import {ALL_DAYS_LABEL,FilterBar,type AdmissionFilter,type DayOption} from "../components/event-filters";
import { createCatalogLoader } from "../lib/catalog-loader";
import { categoryLabel, cardSchedule, eventCountLabel } from "../lib/catalog";
import { timeline, calendarTimeline, matchesCategories, moscowToday, calendarAnchor, nextFriday, cycleCategory, usesWeekWindow, matchesCalendarPeriod, homeEventGroups, type TimeOfDay } from "../lib/discovery";

type Admission="paid"|"free"|"unknown";
export type Offer = {id:string;title:string;venue:string;source_url:string;image_url:string|null;categories:string[];admission:Admission;location_key?:string|null;proposal:{sessions:{original_schedule:string|null;starts_on:string|null;starts_at:string|null;ends_on:string|null;ends_at?:string|null;address:string|null;price:{kind:string;minimum:string|null;maximum:string|null}}[]}};
type CatalogResult = {offers:Offer[];status:"ready"|"error"};
const ALL_EVENTS_PATH = "/api/events?when=all";
const EMPTY_OFFERS: Offer[] = [];
const FILTERS_KEY = "guest-filters-v1";
const EXCLUDED_VENUES_KEY = "guest-excluded-venues-v1";
const FILTER_REMINDER_KEY = "guest-filter-reminder-dismissed";
const OTHER_EVENTS_TITLE = "Также в эти дни:";
const nearbyStatus=<span className="g-nearby-status"><svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true"><path d="M19 10c0 5-7 11-7 11S5 15 5 10a7 7 0 1 1 14 0Z"/><circle cx="12" cy="10" r="2.4"/></svg><strong>Рядом</strong><span>В разработке</span></span>;
const strings=(value:unknown):string[]=>Array.isArray(value)?value.filter((item):item is string=>typeof item==="string"):[];
export type EventTarget = {day:string;id:string;at?:string};

export default function Guest({age,eventTarget,initialOffers}: {age?: AgePreference;eventTarget?: EventTarget;initialOffers?: Offer[]}){
 const exclusionDialog=useRef<HTMLDialogElement>(null);
 const [venueToExclude,setVenueToExclude]=useState("");
 const [selectedCategories,setSelectedCategories]=useState<string[]>([]),[query,setQuery]=useState(""),[saved,setSaved]=useState<string[]>([]),[onlySaved,setOnlySaved]=useState(false);
 const [excludedCategories,setExcludedCategories]=useState<string[]>([]);
 const [excludedVenues,setExcludedVenues]=useState<string[]>([]);
 const visibleExcludedVenues=excludedVenues.filter(name=>allowsVenue(name,age));
 const [showVenues,setShowVenues]=useState(false);
 const [mobileMenuOpen,setMobileMenuOpen]=useState(false);
 const mobileMenuButton=useRef<HTMLButtonElement>(null);
 const [filterNotice,setFilterNotice]=useState("");
 const [showSaveHint,setShowSaveHint]=useState(false);
 const [timeOfDay,setTimeOfDay]=useState<TimeOfDay>("all");
 const [admission,setAdmission]=useState<AdmissionFilter>("all");
 const [when,setWhen]=useState(eventTarget?"date":"all"),[selectedDate,setSelectedDate]=useState(eventTarget?.day??""),[showDate,setShowDate]=useState(false);
 const [showAll,setShowAll]=useState(false);
 const [reminderDismissed,setReminderDismissed]=useState(true);
 const [hasChosenPeriod,setHasChosenPeriod]=useState(Boolean(eventTarget));
 const [allCatalog,setAllCatalog]=useState<CatalogResult>();
 const [nearbyCatalog,setNearbyCatalog]=useState<CatalogResult & {count?:number}>();
 const [homeRetry,setHomeRetry]=useState(0);
 const [dayCatalog,setDayCatalog]=useState<(CatalogResult & {path:string})|undefined>(()=>eventTarget&&initialOffers
  ? {offers:initialOffers,status:"ready",path:`/api/events?when=date&on=${eventTarget.day}`} : undefined);
 const [dayRetry,setDayRetry]=useState(0);
 const [loadCatalog]=useState(()=>createCatalogLoader<Offer>());
 const weekView=usesWeekWindow(when,showAll);
 const requestPath=useMemo(()=>{const params=new URLSearchParams({when});if(when==="date")params.set("on",selectedDate);if(weekView)params.set("view","week");return `/api/events?${params}`;},[when,selectedDate,weekView]);
 const catalog=requestPath===ALL_EVENTS_PATH?allCatalog:dayCatalog?.path===requestPath?dayCatalog:undefined;
 const offers=catalog?.offers??EMPTY_OFFERS;
 const loadState=catalog?.status??"loading";
 const showEvents=hasChosenPeriod||selectedCategories.length>0||excludedCategories.length>0||admission!=="all"||showAll;
 const hasFilter=hasChosenPeriod||when!=="all"||timeOfDay!=="all"||admission!=="all"
  ||selectedCategories.length>0||excludedCategories.length>0||query.trim().length>0;
 const [clock,setClock]=useState(()=>new Date());
 const homeDay=moscowToday(clock);
 useEffect(()=>{
  const controller=new AbortController();
  void fetch("/api/events?when=all&view=home",{signal:controller.signal}).then(async response=>{
   if(!response.ok)throw new Error("Catalog unavailable");
   const data=await response.json();
   if(!Array.isArray(data.nearby)||!Number.isSafeInteger(data.count))throw new Error("Invalid home catalog");
   if(!controller.signal.aborted)setNearbyCatalog({offers:data.nearby,count:data.count,status:"ready"});
  }).catch(()=>{
   if(!controller.signal.aborted)setNearbyCatalog({offers:EMPTY_OFFERS,status:"error"});
  });
  return()=>controller.abort();
 },[homeDay,homeRetry]);
 useEffect(()=>{
  if((!showVenues&&(!showEvents||requestPath!==ALL_EVENTS_PATH))||allCatalog)return;
  const controller=new AbortController();
  void loadCatalog(ALL_EVENTS_PATH,controller.signal).then(data=>{
   if(!controller.signal.aborted)setAllCatalog({offers:data,status:"ready"});
  }).catch(()=>{
   if(!controller.signal.aborted)setAllCatalog({offers:EMPTY_OFFERS,status:"error"});
  });
  return()=>controller.abort();
 },[showVenues,showEvents,requestPath,allCatalog,loadCatalog]);
 useEffect(()=>{
  if(requestPath===ALL_EVENTS_PATH||dayCatalog?.path===requestPath)return;
  const controller=new AbortController();
  void loadCatalog(requestPath,controller.signal).then(data=>{
   if(!controller.signal.aborted)setDayCatalog({path:requestPath,offers:data,status:"ready"});
  }).catch(()=>{
   if(!controller.signal.aborted)setDayCatalog({path:requestPath,offers:EMPTY_OFFERS,status:"error"});
  });
  return()=>controller.abort();
 },[requestPath,loadCatalog,dayRetry,dayCatalog?.path]);
 const retryFeed=()=>{
  if(requestPath===ALL_EVENTS_PATH)setAllCatalog(undefined);
  else {setDayCatalog(undefined);setDayRetry(value=>value+1);}
 };
 const requestedFilters=useMemo(()=>({selectedCategories,excludedCategories,query,timeOfDay,admission}),[selectedCategories,excludedCategories,query,timeOfDay,admission]);
 const filters=useDeferredValue(requestedFilters);
 const busy=loadState==="loading"||filters!==requestedFilters;
 useEffect(()=>{const timer=setInterval(()=>setClock(new Date()),30000);return()=>clearInterval(timer);},[]);
 const eventCount=useMemo(()=>allCatalog?.status==="ready"
  ? timeline(allCatalog.offers,clock).length
  : nearbyCatalog?.count,[allCatalog,nearbyCatalog,clock]);
 const [animatedCount,setAnimatedCount]=useState(1);
 const countAnimationFinished=useRef(false);
 useEffect(()=>{
  if(eventCount===undefined)return;
  if(countAnimationFinished.current||eventCount<=1||matchMedia("(prefers-reduced-motion: reduce)").matches){
   countAnimationFinished.current=true;
   setAnimatedCount(eventCount);
   return;
  }
  const start=performance.now();
  const duration=750;
  let frame:number;
  const advance=(now:number)=>{
   const progress=Math.max(0,Math.min((now-start)/duration,1));
   setAnimatedCount(1+Math.floor((eventCount-1)*progress));
   if(progress<1)frame=requestAnimationFrame(advance);
   else countAnimationFinished.current=true;
  };
  frame=requestAnimationFrame(advance);
  return()=>cancelAnimationFrame(frame);
 },[eventCount]);
 const coverHeading=nearbyCatalog?.status==="error"&&eventCount===undefined?"Поводы":eventCountLabel(animatedCount);
 const upcoming=useMemo(()=>{
  const ready=nearbyCatalog?.status==="ready"?nearbyCatalog:allCatalog;
  if(showEvents||ready?.status!=="ready")return {tomorrow:false,items:[],other:[]};
  return homeEventGroups(ready.offers.filter(offer=>!excludedVenues.includes(offer.venue)),clock);
 },[allCatalog,nearbyCatalog,clock,showEvents,excludedVenues]);
 const periodOffers=useMemo(()=>offers.map(o=>({...o,proposal:{...o.proposal,sessions:o.proposal.sessions.filter(s=>matchesCalendarPeriod(s,when,selectedDate,clock))}})),[offers,when,selectedDate,clock]);
 const anchor=calendarAnchor(when,selectedDate,clock);
 const groupDateOnly=["today","tomorrow","weekend","date"].includes(when);
 const matching=useMemo(()=>calendarTimeline(periodOffers,clock,weekView,false,filters.timeOfDay,anchor,groupDateOnly)
  .filter(({offer:o})=>(filters.admission==="all"||o.admission===filters.admission)&&!excludedVenues.includes(o.venue)&&matchesCategories(o.categories,filters.selectedCategories,filters.excludedCategories)&&`${o.title} ${o.venue}`.toLowerCase().includes(filters.query.toLowerCase())),[periodOffers,clock,weekView,filters,excludedVenues,anchor,groupDateOnly]);
 const events=useMemo(()=>matching.map(({offer:o,session,day,ongoing})=>({
  day,id:o.id,title:o.title,place:o.venue,type:o.categories.map(categoryLabel).filter(Boolean).join(" · "),
  date:cardSchedule((o.id===eventTarget?.id&&day===eventTarget.day
   ? o.proposal.sessions.find(item=>item.starts_at&&Date.parse(item.starts_at)===Date.parse(eventTarget.at??""))??session
   : session)?.original_schedule??null),url:o.source_url,image:o.image_url,admission:o.admission,
  ongoing,
 })),[matching,eventTarget]);

 useEffect(()=>{try{const a=JSON.parse(localStorage.getItem("guest-plans")??"[]");if(Array.isArray(a))setSaved(a.filter(x=>typeof x==="string"));}catch{}},[]);
 useEffect(()=>{
  if(eventTarget)return;
  try{setExcludedVenues(strings(JSON.parse(localStorage.getItem(EXCLUDED_VENUES_KEY)??"[]")));}catch{}
  try{
   const choice=JSON.parse(localStorage.getItem(FILTERS_KEY)??"null");
   if(!choice||typeof choice!=="object")return;
   setSelectedCategories(strings(choice.categories).filter(category=>categoryLabel(category)));
   setExcludedCategories(strings(choice.excluded).filter(category=>categoryLabel(category)));
   if(["morning","day","evening"].includes(choice.time))setTimeOfDay(choice.time);
   if(choice.admission==="paid"||choice.admission==="free")setAdmission(choice.admission);
   if(["today","tomorrow","weekend"].includes(choice.when))setWhen(choice.when);
   if(choice.when==="date"&&typeof choice.date==="string"&&/^\d{4}-\d{2}-\d{2}$/.test(choice.date)&&choice.date>=moscowToday(new Date())){
    setSelectedDate(choice.date);setWhen("date");
   }
   setHasChosenPeriod(Boolean(choice.chosen));
  }catch{}
 },[eventTarget]);
 const targetHandled=useRef(false);
 useEffect(()=>{
  if(!age||!eventTarget||busy||loadState!=="ready"||targetHandled.current)return;
  targetHandled.current=true;
  const card=document.getElementById(eventTarget.id);
  const target=card??document.getElementById("afisha");
  target?.scrollIntoView({block:card?"center":"start",
   behavior:matchMedia("(prefers-reduced-motion: reduce)").matches?"instant":"smooth"});
  if(!card)setFilterNotice("Событие сейчас недоступно в этой афише.");
 },[age,eventTarget,busy,loadState]);
 function toggleVenue(name:string){
  track({kind:excludedVenues.includes(name)?"restore_venue":"exclude_venue",venue:name},showVenues?"venues":"catalog");
  const next=excludedVenues.includes(name)?excludedVenues.filter(venue=>venue!==name):[...excludedVenues,name];
  setExcludedVenues(next);
  try{localStorage.setItem(EXCLUDED_VENUES_KEY,JSON.stringify(next));}catch{}
 }
 function confirmVenueExclusion(name:string){
  const dialog=exclusionDialog.current;
  if(!dialog||dialog.open)return;
  setVenueToExclude(name);
  dialog.returnValue="";
  dialog.showModal();
 }
 function saveFilters(){
  try{
   localStorage.setItem(FILTERS_KEY,JSON.stringify({categories:selectedCategories,excluded:excludedCategories,when,date:selectedDate,time:timeOfDay,admission,chosen:hasChosenPeriod}));
   setShowSaveHint(false);
   setFilterNotice("Фильтры сохранены в этом браузере");
   track({kind:"save_filters"},"catalog");
  }catch{setFilterNotice("Не удалось сохранить фильтры");}
 }
 useEffect(()=>{
  try{setReminderDismissed(sessionStorage.getItem(FILTER_REMINDER_KEY)==="1");}
  catch{setReminderDismissed(false);}
 },[]);
 function dismissReminder(){
  setReminderDismissed(true);
  try{sessionStorage.setItem(FILTER_REMINDER_KEY,"1");}catch{}
 }
 function markFiltersChanged(){setShowSaveHint(true);setFilterNotice("");dismissReminder();}
 function toggleCategory(id:string){track({kind:"category",detail:id},"catalog");markFiltersChanged();const next=cycleCategory(selectedCategories,excludedCategories,id);setSelectedCategories(next.selected);setExcludedCategories(next.excluded);}
 function clearCategories(){setSelectedCategories([]);setExcludedCategories([]);}
 function chooseDay(id:DayOption){track({kind:"day",detail:id},"catalog");if(!hasChosenPeriod||when!==id)markFiltersChanged();setHasChosenPeriod(true);setShowDate(false);if(id==="friday"){setSelectedDate(nextFriday(clock));setWhen("date");}else setWhen(id);}
 function chooseDate(value:string){if(value&&value!==selectedDate)track({kind:"day",detail:"date"},"catalog");if(value!==selectedDate||when!=="date")markFiltersChanged();if(value)setHasChosenPeriod(true);setSelectedDate(value);setWhen(value?"date":"all");}
 function chooseTime(value:TimeOfDay){track({kind:"time",detail:value},"catalog");if(!hasChosenPeriod||value!==timeOfDay)markFiltersChanged();setHasChosenPeriod(true);setTimeOfDay(value);}
 function save(id:string){track({kind:saved.includes(id)?"unfavorite":"favorite",offer_id:id},onlySaved?"favorites":showEvents?"catalog":"home");const next=saved.includes(id)?saved.filter(x=>x!==id):[...saved,id];setSaved(next);try{localStorage.setItem("guest-plans",JSON.stringify(next));}catch{}}
 const visible=events.filter(event=>!event.ongoing);
 const dateOnly=events.filter(event=>event.ongoing);
 const dayCounts=visible.reduce<Record<string,number>>((counts,event)=>{counts[event.day]=(counts[event.day]??0)+1;return counts;},{});
 const multipleDays=!["today","tomorrow","date"].includes(when);
 const dayLabel=(day:string)=>day==="unknown"?"Другие анонсы":`${day===moscowToday(clock)?"Сегодня · ":""}${new Intl.DateTimeFormat("ru-RU",{day:"numeric",month:"long",timeZone:"Europe/Moscow"}).format(new Date(day+"T12:00:00+03:00"))}`;
 function reset(){track({kind:"reset_filters"},"catalog");setShowSaveHint(false);setFilterNotice("");setQuery("");setTimeOfDay("all");setAdmission("all");clearCategories();setWhen("all");setSelectedDate("");setShowDate(false);setOnlySaved(false);setShowAll(false);setHasChosenPeriod(false);}
 function openAll(){track({kind:"open_section",detail:"all"},"catalog");setWhen("all");setShowDate(false);setShowAll(true);requestAnimationFrame(()=>document.getElementById("afisha")?.scrollIntoView({behavior:"smooth",block:"start"}));}
 useEffect(()=>{if(!showAll||query.trim().length<2)return;const timer=setTimeout(()=>track({kind:"search"},"catalog"),650);return()=>clearTimeout(timer);},[showAll,query]);
 const filterProps={selected:selectedCategories,excluded:excludedCategories,onToggle:toggleCategory,when,date:selectedDate,clock,onSelect:chooseDay,timeOfDay,onTime:chooseTime,admission,onAdmission:(value:AdmissionFilter)=>{if(value!==admission){track({kind:"admission",detail:value},"catalog");setAdmission(value);markFiltersChanged();}},busy,count:matching.length,showDate,onShowDate:()=>setShowDate(!showDate),onDate:chooseDate,onClear:()=>{if(selectedCategories.length||excludedCategories.length)markFiltersChanged();clearCategories();}};
 const forecast=useCityForecast();
 const today=moscowToday(clock);
 const dayWeather=(day:string)=>day!=="unknown"&&<DayWeather day={day} today={today} forecast={forecast}/>;
 const singleDay=multipleDays?undefined:calendarAnchor(when,selectedDate,clock);
 const navigation=<nav className="g-topbar" aria-label="Навигация по сервису" onKeyDown={event=>{
  if(event.key==="Escape"&&mobileMenuOpen&&mobileMenuButton.current?.offsetWidth){
   setMobileMenuOpen(false);
   mobileMenuButton.current.focus();
  }
 }}>
  <button className="g-project-name" type="button" onClick={()=>{setShowVenues(false);setOnlySaved(false);setMobileMenuOpen(false);}}>
   <span>План будет!</span><span className="g-header-city">Афиша Санкт-Петербурга</span>
  </button>
  <button ref={mobileMenuButton} className="g-mobile-menu-toggle" type="button" aria-expanded={mobileMenuOpen} aria-controls="guest-nav-links" onClick={()=>setMobileMenuOpen(!mobileMenuOpen)}>
   <svg viewBox="0 0 20 20" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" aria-hidden="true"><path d={mobileMenuOpen?"M5 5l10 10M15 5 5 15":"M3 5h14M3 10h14M3 15h14"}/></svg>
   {mobileMenuOpen?"Закрыть":"Меню"}
  </button>
  <div className="g-nav-links" id="guest-nav-links" data-open={mobileMenuOpen}>
  {age === "adult" && <GamingNavLink onNavigate={()=>setMobileMenuOpen(false)} />}
  <button type="button" aria-pressed={onlySaved} onClick={()=>{if(!onlySaved)track({kind:"open_section",detail:"favorites"},"favorites");setShowVenues(false);setOnlySaved(!onlySaved);setMobileMenuOpen(false);}}><NavIcon kind="heart"/>Избранное</button>
  <button type="button" aria-pressed={showVenues} onClick={()=>{if(!showVenues)track({kind:"open_section",detail:"venues"},"venues");setOnlySaved(false);setShowVenues(!showVenues);setMobileMenuOpen(false);}}><NavIcon kind="venues"/>Площадки</button>
  <details className="g-excluded-venues" name="guest-navigation">
   <summary><NavIcon kind="exclude"/>Исключение{visibleExcludedVenues.length>0&&` · ${visibleExcludedVenues.length}`}</summary>
   <div className="g-settings-menu">
     <div className="g-excluded-list">
      {visibleExcludedVenues.length?<ul>{visibleExcludedVenues.map(name=><li key={name}><span>{name}</span><button type="button" onClick={()=>toggleVenue(name)} aria-label={`Вернуть в афишу: ${name}`}>Вернуть</button></li>)}</ul>:<p>Исключённых площадок пока нет.</p>}
     </div>
   </div>
  </details>
  <details name="guest-navigation">
   <summary><NavIcon kind="about"/>О проекте</summary>
   <div className="g-settings-menu g-about-menu">
    <p>«План будет!» — афиша Санкт-Петербурга. Мы собираем события из официальных афиш площадок. Актуальное расписание и условия посещения уточняйте на сайте организатора.</p>
    <p className="mt-2 text-sm">Статистика действий хранится 30 дней.</p>
    <AnalyticsOptOut />
   </div>
  </details>
  <div className="g-save-filter">
   <button type="button" onClick={saveFilters} aria-describedby={showSaveHint?"g-save-filter-hint":undefined}><NavIcon kind="save"/>Сохранить фильтр</button>
   <span className="g-save-hint" id="g-save-filter-hint" role="status">{showSaveHint&&<span><span aria-hidden="true">← </span>Сохраните свой выбор</span>}</span>
  </div>
  </div>
  <span className="g-filter-notice" role="status">{filterNotice}</span>
 </nav>;
 if(onlySaved)return <main className="guest">{navigation}<Favorites ids={saved} clock={clock} onRemove={save}/></main>;
 if(showVenues)return <main className="guest">{navigation}
  {allCatalog?.status==="ready"?<VenueDirectory age={age} offers={allCatalog.offers} excluded={excludedVenues} onToggle={toggleVenue}/>:allCatalog?.status==="error"
   ? <p role="alert">Не удалось загрузить площадки. <button type="button" onClick={()=>setAllCatalog(undefined)}>Повторить</button></p>
   : <p role="status">Загружаем каталог площадок…</p>}
 </main>;
 return <main className="guest">
 {navigation}
 <dialog className="g-exclude-dialog" ref={exclusionDialog} aria-labelledby="g-exclude-title" aria-describedby="g-exclude-description" onClose={event=>{
  if(event.currentTarget.returnValue==="exclude"&&venueToExclude&&!excludedVenues.includes(venueToExclude))toggleVenue(venueToExclude);
 }}>
  <h2 id="g-exclude-title">Скрыть события этой площадки?</h2>
  <p id="g-exclude-description">События площадки «{venueToExclude}» исчезнут из вашей афиши. Вернуть их можно через пункт «Исключение» в меню.</p>
  <form method="dialog">
   <button value="cancel">Отмена</button>
   <button value="exclude">Скрыть события</button>
  </form>
 </dialog>
 <section id="afisha-filters" className="g-hero" aria-label="Подбор событий">
   <FilterBar {...filterProps} coverContent={<>
     <CityCoverArt />
     <div className="g-city-cover-copy">
       <h1 id="city-title" aria-label={`${eventCount===undefined?"Поводы":eventCountLabel(eventCount)} выйти из дома`}><span>{coverHeading}</span><span>выйти из дома</span></h1>
     </div>
   </>} />
 </section>

 {age === "adult" && <GamingHomeEntry />}

 {showEvents&&loadState==="error"&&<p role="alert">Не удалось загрузить афишу. <button type="button" onClick={retryFeed}>Повторить</button></p>}

 {!showEvents ? <>
  {nearbyCatalog?.status==="error"&&allCatalog?.status!=="ready"&&<p role="alert">Не удалось загрузить ближайшие события. <button type="button" onClick={()=>{setNearbyCatalog(undefined);setHomeRetry(value=>value+1);}}>Повторить</button></p>}
  {!nearbyCatalog&&<section aria-busy="true" aria-label="Загрузка ближайших событий">
   <div className="g-day-navigation"><div><h2>Ближайшие события</h2>{nearbyStatus}</div></div>
   <div className="g-grid g-upcoming-grid" aria-hidden="true">{Array.from({length:4},(_,i)=><div className="g-skeleton" key={i}><div/><span/><span/></div>)}</div>
  </section>}
  {[
   {id:"upcoming-events",title:upcoming.tomorrow?"Ближайшие события · завтра":"Ближайшие сегодня",items:upcoming.items},
   {id:"other-events",title:OTHER_EVENTS_TITLE,items:upcoming.other},
  ].filter(({items})=>items.length>0).map(({id,title,items},index)=><section key={id} aria-labelledby={id}>
   <div className="g-day-navigation"><div><h2 id={id}>{title}</h2>
    {id==="upcoming-events"&&<p className="g-day-weather-frame">{dayLabel(items[0].day)}{dayWeather(items[0].day)}</p>}
    {index===0&&nearbyStatus}
   </div></div>
   <div className="g-grid g-upcoming-grid">{items.map(({offer,start,periods})=>{
    const time=start?new Intl.DateTimeFormat("ru-RU",{hour:"2-digit",minute:"2-digit",timeZone:"Europe/Moscow"}).format(start):null;
    return <EventCard key={offer.id} offerId={offer.id} placement="home" title={offer.title} venue={offer.venue} url={offer.source_url}
     image={offer.image_url} admission={offer.admission} time={start&&time?<time dateTime={start.toISOString()}>{time}</time>:undefined}
     schedule={periods.join(" · ")} favorite={saved.includes(offer.id)} onFavorite={()=>save(offer.id)} onExclude={confirmVenueExclusion}/>;
   })}</div>
  </section>)}
  {nearbyCatalog&&!upcoming.items.length&&!upcoming.other.length&&<div className="g-day-navigation"><div><h2>Афиша</h2>{nearbyStatus}</div></div>}
 </> :
 <section id="afisha" aria-label="Афиша"><h2 className="sr-only">События Петербурга</h2>{showAll&&<><div className="g-heading"><div><p className="g-eyebrow">АКТУАЛЬНЫЕ АНОНСЫ ПЛОЩАДОК</p><h2>Все события <small>/ {matching.length}</small></h2></div><input className="g-search" aria-label="Поиск по названию или месту" placeholder="⌕  Название или место" value={query} onChange={e=>setQuery(e.target.value)}/></div>
 </>}
 <div className="g-day-navigation"><div><h2>Афиша</h2><p className={singleDay?"g-day-weather-frame":undefined}>{when==="today"?"Сегодня":when==="tomorrow"?"Завтра":when==="weekend"?"На выходных":when==="date"&&selectedDate===nextFriday(clock)?"В пятницу":when==="date"?"Выбранный день":ALL_DAYS_LABEL}{["today","tomorrow","date"].includes(when)&&` · ${new Intl.DateTimeFormat("ru-RU",{day:"numeric",month:"long",timeZone:"Europe/Moscow"}).format(new Date(calendarAnchor(when,selectedDate,clock)+"T12:00:00+03:00"))}`}{singleDay&&dayWeather(singleDay)}</p>{nearbyStatus}</div>
 <div className="g-feed-actions" role="group" aria-label="Навигация по афише">
  <button className="g-feed-bookmarks" type="button" onClick={reset}>Сбросить фильтры</button>
 </div>
 </div>
 {loadState==="ready"&&!busy&&filters.admission==="free"&&events.length<=5&&<FreeEventFeedback/>}
 <div className="g-results" aria-busy={busy} aria-label="Результаты подбора">{busy&&<div className="g-loading" role="status"><span className="g-loading-spinner" aria-hidden="true"/><span>Подбираем события…</span></div>}<div className={busy?"g-results-content is-updating":"g-results-content"} inert={busy?true:undefined}>{busy&&!offers.length?<div className="g-grid g-skeleton-grid" aria-hidden="true">{Array.from({length:6},(_,i)=><div className="g-skeleton" key={i}><div/><span/><span/></div>)}</div>:<div className="g-grid g-upcoming-grid">{visible.map((e,index)=><Fragment key={e.id}>{(multipleDays&&dayCounts[e.day]>2&&(index===0||visible[index-1].day!==e.day))&&<h3 className="g-day-heading">{dayLabel(e.day)}{dayWeather(e.day)}</h3>}<div className="g-dated-card">{multipleDays&&dayCounts[e.day]<=2&&<h3 className="g-card-day">{dayLabel(e.day)}{(index===0||visible[index-1].day!==e.day)&&dayWeather(e.day)}</h3>}<EventCard id={e.id} highlighted={!!age&&eventTarget?.id===e.id&&selectedDate===eventTarget.day&&when==="date"} offerId={e.id} placement="catalog" title={e.title} venue={e.place} url={e.url} image={e.image} admission={e.admission} schedule={e.date} category={e.type} favorite={saved.includes(e.id)} onFavorite={()=>save(e.id)} onExclude={confirmVenueExclusion}/></div></Fragment>)}</div>}
 {dateOnly.length>0&&<section aria-labelledby="filtered-other-events">
  <div className="g-day-navigation"><h3 id="filtered-other-events">{OTHER_EVENTS_TITLE}</h3></div>
  <div className="g-grid g-upcoming-grid">{dateOnly.map(e=><EventCard key={e.id} id={e.id} highlighted={!!age&&eventTarget?.id===e.id&&selectedDate===eventTarget.day&&when==="date"} offerId={e.id} placement="catalog"
   title={e.title} venue={e.place} url={e.url} image={e.image} admission={e.admission}
   schedule={e.date||dayLabel(e.day)} category={e.type} favorite={saved.includes(e.id)}
   onFavorite={()=>save(e.id)} onExclude={confirmVenueExclusion}/>)}</div>
 </section>}
 {loadState==="ready"&&!busy&&!events.length&&<div className="g-empty"><h3>Пока ничего не нашлось</h3><p>Попробуйте другой день, время или категорию.</p><button onClick={reset}>Сбросить фильтры</button></div>}
 {!showAll&&loadState==="ready"&&<button className="g-show-all" onClick={openAll}>Все события <span aria-hidden="true">↗</span></button>}
 </div></div></section>}
 {age&&!hasFilter&&!reminderDismissed&&<FilterReminder onDismiss={dismissReminder}/>}
 <aside className="g-source-note">Концерты, спектакли, выставки и другие события Санкт-Петербурга на сегодня, завтра и выходные. Анонсы из официальных афиш площадок.</aside><footer className="g-footer"><b>План будет!</b><a href="/afisha">Подборки</a><a href="/ploshchadki">Афиши площадок</a></footer></main>;
}

function FilterReminder({onDismiss}:{onDismiss:()=>void}){
 const [pastCover,setPastCover]=useState(false);
 useEffect(()=>{
  const cover=document.getElementById("afisha-filters");
  if(!cover)return;
  const observer=new IntersectionObserver(([entry])=>{
   setPastCover(!entry.isIntersecting&&entry.boundingClientRect.bottom<=0);
  });
  observer.observe(cover);
  return()=>observer.disconnect();
 },[]);
 if(!pastCover)return null;
 function goToFilters(){
  const cover=document.getElementById("afisha-filters");
  cover?.querySelector<HTMLButtonElement>("[data-filter=category]")?.focus({preventScroll:true});
  cover?.scrollIntoView({block:"start",behavior:matchMedia("(prefers-reduced-motion: reduce)").matches?"instant":"smooth"});
 }
 return <aside className="g-filter-reminder" aria-label="Подсказка по фильтрам">
  <svg width="26" height="26" viewBox="0 0 28 28" fill="none" aria-hidden="true">
   <path d="m3 8 20-4 1 5a3 3 0 0 0 1 6l1 5-20 4-1-5a3 3 0 0 0-1-6L3 8Z" fill="#e58b68"/>
   <path d="m9 12 7-1m-6 5 5-1m4-7 2 10" stroke="#42291f" strokeWidth="1.3" strokeLinecap="round"/>
  </svg>
  <div><strong>Что вам подходит?</strong><p>Выберите день, время или формат.</p>
   <button type="button" className="g-filter-reminder-link" onClick={goToFilters}>Настроить афишу <span aria-hidden="true">↑</span></button>
  </div>
  <button type="button" className="g-filter-reminder-close" onClick={onDismiss} aria-label="Закрыть подсказку">×</button>
 </aside>;
}

function EventCard({id,highlighted,offerId,placement,title,venue,url,image,admission,time,schedule,category,favorite,onFavorite,onExclude}:{
 id?:string;highlighted?:boolean;offerId:string;placement:LinkPlacement;title:string;venue:string;url:string;image:string|null;admission:Admission;
 time?:React.ReactNode;schedule?:string|null;category?:string;favorite:boolean;
 onFavorite:()=>void;onExclude?:(venue:string)=>void;
}){
 return <article className={highlighted?"g-upcoming-item g-shared-event":"g-upcoming-item"} id={id}>
  <OrganizerLink className="g-upcoming-card" href={url} placement={placement} offerId={offerId} target="_blank" rel="noopener noreferrer">
   <div className="g-upcoming-photo"><EventCover image={image} venue={venue}/></div>
   <div className="g-upcoming-copy">
    <div className="g-upcoming-meta">{time}<p title={venue}>{venue}</p><span aria-hidden="true">↗</span></div>
    <h3 title={title}>{title}</h3>
    {schedule&&<p className="g-upcoming-period" title={schedule}>{schedule}</p>}
    {category&&<p title={category}>{category}</p>}
   </div>
  </OrganizerLink>
  <AdmissionBadge value={admission}/>
  {onExclude&&<ExcludeVenueButton venue={venue} onExclude={onExclude}/>}
  <FavoriteButton title={title} active={favorite} onClick={onFavorite}/>
 </article>;
}

function NavIcon({kind}:{kind:"heart"|"venues"|"exclude"|"about"|"save"}){
 const paths={
  heart:<path d="M12 20 4.7 13A4.5 4.5 0 0 1 11 6.5l1 1 1-1a4.5 4.5 0 0 1 6.3 6.5Z"/>,
  venues:<><path d="M20 10c0 5-8 10-8 10S4 15 4 10a8 8 0 1 1 16 0Z"/><circle cx="12" cy="10" r="2.5"/></>,
  exclude:<><circle cx="12" cy="12" r="9"/><path d="m6 18 12-12"/></>,
  about:<><circle cx="12" cy="12" r="9"/><path d="M12 11v5m0-8h.01"/></>,
  save:<path d="M6 4h12v16l-6-4-6 4Z"/>,
 };
 return <svg aria-hidden="true" viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round">{paths[kind]}</svg>;
}

function FavoriteButton({title,active,onClick}:{title:string;active:boolean;onClick:()=>void}){
 return <button className="g-card-save" type="button" onClick={onClick} aria-label={`${active?"Убрать из избранного":"В избранное"}: ${title}`} aria-pressed={active}><span aria-hidden="true">{active?"♥":"♡"}</span></button>;
}

function AdmissionBadge({value}:{value:Admission}){
 const [open,setOpen]=useState(false);
 const label=value==="paid"?"Платно":value==="free"?"Бесплатно":"Цена не указана";
 return <div className="g-admission-badge" data-admission={value} data-open={open}>
  <button type="button" aria-label={label} aria-expanded={open} onClick={()=>setOpen(!open)} onBlur={()=>setOpen(false)} onKeyDown={event=>{
   if(event.key==="Escape")setOpen(false);
  }}>
   <span aria-hidden="true">{value==="paid"?"₽":value==="free"?"0 ₽":"?"}</span>
  </button>
  <span className="g-admission-tooltip" aria-hidden="true">{label}</span>
 </div>;
}

function Favorites({ids,clock,onRemove}:{ids:string[];clock:Date;onRemove:(id:string)=>void}){
 const [result,setResult]=useState<CatalogResult>();
 useEffect(()=>{
  const controller=new AbortController();
  const requests=[];
  const validIds=ids.filter(id=>/^[\da-f]{8}(?:-[\da-f]{4}){3}-[\da-f]{12}$/i.test(id));
  for(let offset=0;offset<validIds.length;offset+=100){
   const params=new URLSearchParams(validIds.slice(offset,offset+100).map(id=>["id",id]));
   requests.push(fetch(`/api/events?${params}`,{signal:controller.signal}).then(response=>{
    if(!response.ok)throw new Error("Favorites unavailable");
    return response.json() as Promise<Offer[]>;
   }));
  }
  Promise.all(requests).then(
   groups=>{if(!controller.signal.aborted)setResult({status:"ready",offers:groups.flat()});},
   ()=>{if(!controller.signal.aborted)setResult({status:"error",offers:[]});},
  );
  return ()=>controller.abort();
 },[ids]);
 const offers=new Map(result?.offers.map(offer=>[offer.id,offer]));
 const today=moscowToday(clock);
 const upcoming:Offer[]=[],past:Offer[]=[],undated:Offer[]=[];
 const unavailable:string[]=[];
 if(result?.status==="ready"){
  for(const id of ids){
   const offer=offers.get(id);
   if(!offer){unavailable.push(id);continue;}
   if(!offer.proposal.sessions.some(session=>session.starts_on)){undated.push(offer);continue;}
   const ended=offer.proposal.sessions.every(session=>session.starts_on&&
    ((session.ends_on??session.starts_on)<today||((session.ends_on??session.starts_on)===today&&session.starts_at&&new Date(session.ends_at??session.starts_at)<=clock)));
   (ended?past:upcoming).push(offer);
  }
 }
 return <section aria-labelledby="favorite-events">
  <div className="g-day-navigation"><h2 id="favorite-events">Избранное</h2></div>
  {!ids.length?<p>Добавляйте события сердечком на карточке. Здесь сохранятся и прошедшие события.</p>:
   !result?<p role="status">Загружаем избранное…</p>:
   result.status==="error"?<p role="alert">Не удалось загрузить избранное. Откройте раздел снова, чтобы повторить.</p>:<>
    {([["Предстоящие",upcoming],["Прошедшие",past],["Без даты",undated]] as const).map(([label,items])=>items.length>0&&<Fragment key={label}>
     <h3 className="g-day-heading">{label}</h3>
     <div className="g-grid g-upcoming-grid">{items.map(offer=><EventCard key={offer.id} offerId={offer.id} placement="favorites" title={offer.title} venue={offer.venue}
      url={offer.source_url} image={offer.image_url} admission={offer.admission}
      schedule={cardSchedule(offer.proposal.sessions[0]?.original_schedule??null)} favorite onFavorite={()=>onRemove(offer.id)}/>)}</div>
    </Fragment>)}
    {unavailable.map((id,index)=><p key={id}>Сохранённое событие недоступно. <button className="g-feed-bookmarks" type="button" aria-label={`Убрать недоступное событие ${index+1}`} onClick={()=>onRemove(id)}>Убрать</button></p>)}
   </>}
 </section>;
}

function ExcludeVenueButton({venue,onExclude}:{venue:string;onExclude:(venue:string)=>void}){
 return <button className="g-card-exclude" type="button" title="Скрыть все события площадки" aria-label={`Исключить площадку: ${venue}`} onClick={()=>onExclude(venue)}><span aria-hidden="true">×</span></button>;
}
