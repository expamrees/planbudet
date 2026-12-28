import { NextResponse } from "next/server";
import { homeCatalog, weekSelection, moscowToday, timeline, usesWeekWindow } from "../../../lib/discovery";
import { catalogBackend, CatalogResponseError, readCatalog } from "../../../lib/server-catalog";
import { visibleOffers } from "../../../lib/age-preference";
import { readAgePreference } from "../../../lib/age-preference-server";
export const dynamic = "force-dynamic";
export async function GET(request:Request){
 const age=await readAgePreference();
 const params=new URLSearchParams();const incoming=new URL(request.url).searchParams;
 const ids=incoming.getAll("id");
 if(ids.length){
  for(const id of ids)params.append("id",id);
  try{
   const response=await fetch(`${catalogBackend}/events/favorites?${params}`,{cache:"no-store",signal:AbortSignal.any([request.signal,AbortSignal.timeout(15000)])});
   const data=await response.json();
   return NextResponse.json(response.ok ? visibleOffers(data,age) : data,{status:response.status,headers:{"Cache-Control":"no-store"}});
  }catch{return NextResponse.json({detail:"Избранное временно недоступно"},{status:503});}
 }
 for(const key of ["when","on","category"]){const value=incoming.get(key);if(value)params.set(key,value);}
 try{
  const signal=AbortSignal.any([request.signal,AbortSignal.timeout(params.get("when")==="upcoming"?15000:40000)]);
  const fullCatalog=params.size===1&&params.get("when")==="all";
  const data=visibleOffers(await readCatalog(params,signal,fullCatalog?15:undefined),age);
  const week=incoming.get("view")==="week"&&usesWeekWindow(incoming.get("when")??"all");
  const now=new Date();
  if(incoming.get("view")==="home"){
   return NextResponse.json(homeCatalog(data,now),{headers:{"Cache-Control":"no-store"}});
  }
  const specificDay=["today","tomorrow","weekend","date"].includes(incoming.get("when")??"");
  const body=incoming.get("view")==="showcase"&&!week
   ?weekSelection(incoming.get("audience")==="children"?data.filter(item=>item.categories?.includes("children")):data,moscowToday(now))
   :timeline(data,now,week,false,"all",specificDay);
  return NextResponse.json(body,{headers:{"Cache-Control":"no-store"}});
 }
 catch(error){
  if(error instanceof CatalogResponseError)return NextResponse.json(error.body,{status:error.status,headers:{"Cache-Control":"no-store"}});
  return NextResponse.json({detail:"Афиша временно недоступна"},{status:503});
 }
}
