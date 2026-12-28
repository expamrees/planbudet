"use client";
import {Fragment,useEffect,useId,useRef,useState,type ReactNode} from "react";
import {categories,categoryLabel} from "../lib/catalog";
import {moscowToday,nextFriday,timeOptions,type TimeOfDay} from "../lib/discovery";

export const ALL_DAYS_LABEL = "Все события по порядку";
export const dayOptions=[["today","Сегодня"],["tomorrow","Завтра"],["friday","В пятницу"],["weekend","На выходных"],["all",ALL_DAYS_LABEL]] as const;
export type DayOption=typeof dayOptions[number][0];
export const admissionOptions=[["all","Бесплатные и платные"],["paid","Только платные"],["free","Только бесплатные"]] as const;
export type AdmissionFilter=typeof admissionOptions[number][0];
type CategoryProps={selected:string[];excluded:string[];onToggle:(id:string)=>void;label?:string};
export function CategoryButtons({selected,excluded,onToggle,label="Категории мероприятий"}:CategoryProps){
 return <div className="g-category-options" role="group" aria-label={label}>{categories.filter(([id])=>id!=="all").map(([id,name])=><button type="button" key={id} data-category={id} aria-pressed={selected.includes(id)||excluded.includes(id)} aria-label={`${name}: ${excluded.includes(id)?"исключено":selected.includes(id)?"выбрано":"не выбрано"}`} className={excluded.includes(id)?"excluded":selected.includes(id)?"active":""} onClick={()=>onToggle(id)}>{name}<span aria-hidden="true">{excluded.includes(id)?"−":selected.includes(id)?"✓":"+"}</span></button>)}</div>;
}
type DaysProps={when:string;date:string;clock:Date;onSelect:(id:DayOption)=>void;label?:string};
export function DayButtons({when,date,clock,onSelect,label="День посещения"}:DaysProps){
 return <div role="group" aria-label={label}>{dayOptions.map(([id,name])=><button type="button" key={id} data-day={id} className={(id==="friday"?when==="date"&&date===nextFriday(clock):when===id)?"active":""} aria-pressed={id==="friday"?when==="date"&&date===nextFriday(clock):when===id} onClick={()=>onSelect(id)}>{name}</button>)}</div>;
}
export type FilterProps=CategoryProps&DaysProps&{
 timeOfDay:TimeOfDay;onTime:(time:TimeOfDay)=>void;busy:boolean;count:number;
 admission:AdmissionFilter;onAdmission:(value:AdmissionFilter)=>void;
 showDate:boolean;onShowDate:()=>void;onDate:(date:string)=>void;onClear:()=>void;
};
type Panel="category"|"day"|"time"|"admission";
const tileMotifs: Record<Panel,string> = {
 category:"M4 4h10v10H4zm16 0h10v10H20zM4 20h10v10H4zm16 5 5-5 5 5-5 5z",
 day:"M5 8h24v22H5zM5 15h24M11 4v8m12-8v8m-12 9h2m5 0h2m5 0h2m-16 5h2m5 0h2",
 time:"M30 17a13 13 0 1 1-26 0 13 13 0 1 1 26 0ZM17 9v8l5 3",
 admission:"M4 9h26v5a3 3 0 0 0 0 6v5H4v-5a3 3 0 0 0 0-6zm17 2v3m0 2v2m0 2v3M9 14h7m-7 5h5",
};
export function FilterBar(props:FilterProps&{coverContent?:ReactNode}){
 const [open,setOpen]=useState<Panel|null>(null);const root=useRef<HTMLDivElement>(null);
 const panelRef=useRef<HTMLElement>(null);
 const inCover=props.coverContent!==undefined;
 const triggers=useRef<Partial<Record<Panel,HTMLButtonElement|null>>>({});const id=useId();
 useEffect(()=>{
  if(!open)return;
  const outside=(event:PointerEvent)=>{if(!root.current?.contains(event.target as Node))setOpen(null);};
  const scroll=()=>{if(root.current&&root.current.getBoundingClientRect().bottom<=0)setOpen(null);};
  document.addEventListener('pointerdown',outside);window.addEventListener('scroll',scroll,{passive:true});
  return()=>{document.removeEventListener('pointerdown',outside);window.removeEventListener('scroll',scroll);};
 },[open]);
 useEffect(()=>{
  const panel=panelRef.current;
  if(!inCover||!open||!panel)return;
  panel.parentElement?.scrollTo(0,0);
  panel.focus({preventScroll:true});
  if(window.matchMedia("(max-width: 650px)").matches)panel.scrollIntoView({block:"nearest"});
 },[inCover,open]);
 function apply(action:()=>void,collapse=false){action();if(collapse)close();}
 function close(){if(open)triggers.current[open]?.focus({preventScroll:true});setOpen(null);}
 const day=props.when==='date'&&props.date?(props.date===nextFriday(props.clock)?'В пятницу':new Intl.DateTimeFormat('ru-RU',{day:'numeric',month:'long',timeZone:'Europe/Moscow'}).format(new Date(props.date+'T12:00:00+03:00'))):dayOptions.find(([key])=>key===props.when)?.[1]??ALL_DAYS_LABEL;
 const category=props.selected.length===1?categoryLabel(props.selected[0]):props.selected.length?`Выбрано: ${props.selected.length}`:props.excluded.length?`Исключено: ${props.excluded.length}`:'Все форматы';
 const time=timeOptions.find(([key])=>key===props.timeOfDay)?.[1]??'В любое время';
 const admission=props.admission==="all"?"Любая стоимость":admissionOptions.find(([key])=>key===props.admission)?.[1];
 const values={category,day,time,admission};
 const sections = [
   {key:"category", label:"Категории", question:"Куда пойдём?"},
   {key:"day", label:"День", question:"Когда?"},
   {key:"time", label:"Время", question:"Во сколько?"},
   {key:"admission", label:"Стоимость", question:"Платно или бесплатно?"},
 ] as const;
 const panelTitle={category:"Выберите категории",day:"Когда пойдём?",time:"В какое время?",admission:"Платно или бесплатно?"};
 const options = open&&<section ref={panelRef} tabIndex={inCover?-1:undefined} id={id} className={inCover ? "g-filter-inline" : "g-filter-popover"} data-panel={open} aria-label={panelTitle[open]}><header><b>{panelTitle[open]}</b>
   <button type="button" aria-label="Закрыть варианты" onClick={close}>×</button></header>
   {open==='category'&&<><div className="g-filter-category-meta"><span aria-live="polite">Выбрано: {props.selected.length} · Исключено: {props.excluded.length}</span>{(props.selected.length>0||props.excluded.length>0)&&<button type="button" onClick={()=>apply(props.onClear)}>Сбросить</button>}</div><CategoryButtons selected={props.selected} excluded={props.excluded} onToggle={key=>apply(()=>props.onToggle(key))}/><p className="g-filter-hint">Нажмите, чтобы выбрать. Ещё раз — исключить. Третье нажатие снимет отметку.</p></>}
   {open==='day'&&<><DayButtons when={props.when} date={props.date} clock={props.clock} onSelect={key=>apply(()=>props.onSelect(key),true)}/><button type="button" className={props.showDate?'g-filter-date active':'g-filter-date'} aria-expanded={props.showDate} onClick={props.onShowDate}>Выбрать дату <span aria-hidden="true">↗</span></button>{props.showDate&&<label className="g-filter-date-input">Дата посещения<input type="date" aria-label="Дата посещения" min={moscowToday(props.clock)} value={props.date} onInput={event=>{const value=event.currentTarget.value;apply(()=>props.onDate(value));}} onChange={event=>apply(()=>props.onDate(event.target.value))}/></label>}</>}
   {open==='time'&&<><div className="g-time-options" role="group" aria-label="Время начала">{timeOptions.map(([key,label,range])=><button type="button" key={key} data-time={key} className={props.timeOfDay===key?'active':''} aria-pressed={props.timeOfDay===key} onClick={()=>apply(()=>props.onTime(key),true)}><span>{label}</span><small>{range}</small></button>)}</div><p className="g-filter-hint">По московскому времени. Утром, днём и вечером — только события с указанным временем начала.</p></>}
   {open==='admission'&&<div className="g-time-options" role="group" aria-label="Стоимость">{admissionOptions.map(([key,label])=><button type="button" key={key} className={props.admission===key?'active':''} aria-pressed={props.admission===key} onClick={()=>apply(()=>props.onAdmission(key),true)}>{label}</button>)}</div>}
  </section>;
 const blockClass = inCover ? "g-city-cover g-filter-block is-accordion" : "g-filter-block";
 return (
   <div ref={root} className={blockClass} onKeyDown={event=>{
     if(event.key==="Escape" && open){event.preventDefault();close();}
   }}>
     {inCover&&<div className="g-city-cover-left">{props.coverContent}</div>}
     <div className={inCover?"g-filter-row g-city-cover-filters":"g-filter-row"}>
       {sections.map(({key,label,question})=>{
         const title=inCover ? question : label;
         const summary=values[key];
         const expanded=open===key;
         const trigger=(
           <button ref={node=>{triggers.current[key]=node;}} type="button" data-filter={key}
             className={expanded ? "g-filter-trigger open" : "g-filter-trigger"}
             aria-expanded={expanded} aria-controls={expanded ? id : undefined}
             aria-label={`${title} ${summary}`}
             onClick={()=>setOpen(expanded ? null : key)}>
             <span className="g-filter-copy"><b>{title}</b></span>
             {inCover&&<svg className="g-filter-motif" viewBox="0 0 180 104" preserveAspectRatio="xMidYMid slice" fill="none" stroke="currentColor" strokeWidth="1.3" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">
               <path d={tileMotifs[key]} transform="translate(13 6) rotate(-13 17 17)" />
               <path d={tileMotifs[key]} transform="translate(130 61) rotate(14 17 17) scale(1.17)" />
               <path d="M143 17h8m-4-4v8M27 82h8m-4-4v8" />
             </svg>}
           </button>
         );
         return inCover
           ? <div key={key} className="g-filter-stage">{trigger}</div>
           : <Fragment key={key}>{trigger}</Fragment>;
       })}
     </div>
     {inCover&&open&&<div className="g-city-cover-selection">{options}</div>}
     {!inCover&&options}
   </div>
 );
}
