"use client";

import { useState } from "react";
import venuePhotos from "../lib/venue-photos.json";
import posterImages from "../lib/event-poster-images.json";

const photos: Record<string, {image:string}> = venuePhotos;
const posters = new Set(posterImages);

export function EventCover({image,venue}: {image:string|null;venue:string}){
 const [portraitSources,setPortraitSources]=useState<string[]>([]);
 const venueImage=photos[venue]?.image;
 const [failedSources,setFailedSources]=useState<string[]>([]);
 const src=[image,venueImage].find(candidate=>candidate&&!failedSources.includes(candidate));
 return src
  ? <img key={src} src={src} alt={src===image?"":`Фото площадки «${venue}»`} loading="lazy" referrerPolicy="no-referrer"
     style={portraitSources.includes(src)||posters.has(src)?{objectFit:"contain",background:"#191919"}:undefined}
     onLoad={event=>{
      const image=event.currentTarget;
      if(image.naturalHeight>image.naturalWidth*1.15&&!portraitSources.includes(src)){
       setPortraitSources(previous=>[...previous,src]);
      }
     }}
     onError={()=>setFailedSources(previous=>[...previous,src])}/>
  : <span className="g-image-missing">{image||venueImage?"Фото не загрузилось":"Фото недоступно"}</span>;
}
