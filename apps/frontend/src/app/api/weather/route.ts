import { NextResponse } from "next/server";

const forecastUrl="https://api.met.no/weatherapi/locationforecast/2.0/compact?lat=59.9343&lon=30.3351";
const localDate=new Intl.DateTimeFormat("sv-SE",{timeZone:"Europe/Moscow",year:"numeric",month:"2-digit",day:"2-digit"});
type WeatherPoint={time:string;temperature:number;symbol:string};
let cached:{points:WeatherPoint[];expires:number;modified:string|null}|undefined;
let pending:Promise<WeatherPoint[]>|undefined;

async function refresh():Promise<WeatherPoint[]> {
 const headers:Record<string,string>={"User-Agent":process.env.WEATHER_USER_AGENT||"PlansWillBe/1.0 (Saint Petersburg event calendar)"};
 if(cached?.modified)headers["If-Modified-Since"]=cached.modified;
 const response=await fetch(forecastUrl,{headers,cache:"no-store",signal:AbortSignal.timeout(7000)});
 const expires=Math.max(Date.now()+15*60_000,Date.parse(response.headers.get("expires")??"")||0);
 if(response.status===304&&cached){cached.expires=expires;return cached.points;}
 if(!response.ok)throw new Error("Weather unavailable");
 const data=await response.json();
 const points:WeatherPoint[]=data.properties.timeseries.flatMap((entry:{
  time:string;
  data:{instant:{details:{air_temperature:number}};next_1_hours?:{summary:{symbol_code:string}};next_6_hours?:{summary:{symbol_code:string}}};
 })=>{
  const temperature=entry.data.instant.details.air_temperature;
  const symbol=entry.data.next_1_hours?.summary.symbol_code??entry.data.next_6_hours?.summary.symbol_code;
  return Number.isFinite(temperature)&&Number.isFinite(Date.parse(entry.time))&&symbol?[{time:entry.time,temperature,symbol}]:[];
 });
 if(!points.length)throw new Error("Empty forecast");
 cached={points,expires,modified:response.headers.get("last-modified")};
 return points;
}

function formatPoint(point:WeatherPoint){
 const {symbol,temperature}=point;
 const weather_code=symbol.includes("thunder")?95:symbol.includes("snow")?71:
  symbol.includes("rain")||symbol.includes("sleet")?61:symbol.includes("clearsky")?0:3;
 return {temperature_2m:temperature,weather_code,is_day:symbol.endsWith("_night")?0:1};
}

export async function GET(){
 try{
  const now=Date.now();
  const points=cached&&cached.expires>now?cached.points:
   await (pending??=refresh().finally(()=>{pending=undefined;}));
  const current=points.reduce((best,point)=>Math.abs(Date.parse(point.time)-now)<Math.abs(Date.parse(best.time)-now)?point:best);
  const daily=new Map<string,WeatherPoint>();
  for(const point of points){
   const day=localDate.format(new Date(point.time));
   if(point.temperature>(daily.get(day)?.temperature??-Infinity))daily.set(day,point);
  }
  return NextResponse.json({
   current:Math.abs(Date.parse(current.time)-now)<=90*60_000?formatPoint(current):null,
   days:[...daily].map(([day,point])=>({day,...formatPoint(point)})),
  });
 }catch{return NextResponse.json(null,{status:503});}
}
