"use client";

import { useState } from "react";
import { OrganizerLink } from "./analytics";
import venuePhotos from "../lib/venue-photos.json";
import { allowsVenue, type AgePreference } from "../lib/age-preference";

type VenueOffer = { venue: string; source_url: string };
type VenuePhoto = { image: string; source: string; label?: string; website?: string; is_logo?: boolean };
const photos: Record<string, VenuePhoto> = venuePhotos;
const organizers = new Set(["Ломаные Ритмы", "Ravers Con — Санкт-Петербург"]);

function VenueCard({name,website,excluded,onToggle}: {name:string;website:string;excluded:boolean;onToggle:()=>void}){
 const [photoFailed,setPhotoFailed]=useState(false);
 const photo=photos[name];
 return <article className="g-venue-card">
   <OrganizerLink className="g-venue-main-link" href={website} placement="venues" venue={name} target="_blank" rel="noopener noreferrer" aria-label={name}>
    {photo&&!photoFailed
     ? <img className={`g-venue-photo${photo.is_logo?" g-venue-logo":""}`} src={photo.image} alt="" loading="lazy" onError={()=>setPhotoFailed(true)}/>
     : <div className="g-venue-photo g-venue-placeholder" aria-hidden="true">⌂</div>}
    <span className="g-venue-name">{name} <span aria-hidden="true">↗</span></span>
   </OrganizerLink>
   {photo&&!photoFailed&&<a className="g-photo-credit" href={photo.source} target="_blank" rel="noopener noreferrer" aria-label={`Источник фото: ${name}`} title="Источник фото">!</a>}
   <button className="g-venue-exclude" type="button" aria-pressed={excluded} onClick={onToggle}
    aria-label={`${excluded?"Вернуть в афишу":"Исключить из афиши"}: ${name}`} title={excluded?"Вернуть в афишу":"Исключить из афиши"}>{excluded?"✓":"⊘"}</button>
 </article>;
}

export function VenueDirectory({age,offers,excluded,onToggle}: {
 age?: AgePreference;
 offers: VenueOffer[];
 excluded: string[];
 onToggle: (name:string) => void;
}){
 const [search,setSearch]=useState("");
 const sources=new Map<string,string>();
 for(const [name,photo] of Object.entries(photos)){
  if(photo.website)sources.set(name,photo.website);
 }
 for(const offer of offers){
  if(!sources.has(offer.venue)){
   const website=organizers.has(offer.venue)?offer.source_url:new URL(offer.source_url).origin;
   sources.set(offer.venue,website);
  }
 }
 const entries=[...sources].filter(([name])=>allowsVenue(name,age)&&name.toLocaleLowerCase("ru").includes(search.trim().toLocaleLowerCase("ru"))).sort(([a],[b])=>a.localeCompare(b,"ru"));
 return <section className="g-venue-directory" aria-labelledby="venue-title">
  <div className="g-day-navigation">
   <h2 id="venue-title">Площадки</h2>
   <input className="g-search" type="search" aria-label="Поиск площадки" placeholder="Найти площадку" value={search} onChange={event=>setSearch(event.target.value)}/>
  </div>
  <div className="g-grid g-venue-grid">{entries.map(([name,website])=><VenueCard key={name} name={name} website={website} excluded={excluded.includes(name)} onToggle={()=>onToggle(name)}/>)}</div>
  {!entries.length&&<p role="status">Площадки не найдены.</p>}
 </section>;
}
