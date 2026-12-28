"use client";

import {useEffect,useState} from "react";

type Weather={temperature_2m:number;weather_code:number;is_day:number};
type Forecast={current:Weather|null;days:(Weather&{day:string})[]};

function WeatherIcon({code,isDay}:{code:number;isDay:boolean}){
 const cloud=<path d="M6 17h12a3.5 3.5 0 0 0 .2-7 5.5 5.5 0 0 0-10.4-1.2A4.1 4.1 0 0 0 6 17Z"/>;
 const sky=code===0?(isDay?<><circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5"/></>:<path d="M20 15a8 8 0 0 1-11-11 8.5 8.5 0 1 0 11 11Z"/>):cloud;
 return <svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">
  {sky}
  {code>=51&&<path d={code>=71&&code<=77||code===85||code===86?"M8 21h.01m4 0h.01m4 0h.01":"m9 19-1 2m5-2-1 2m5-2-1 2"}/>}
 </svg>;
}

export function useCityForecast(){
 const [forecast,setForecast]=useState<Forecast>();
 useEffect(()=>{
  const controller=new AbortController();
  const refresh=()=>void fetch("/api/weather",{signal:controller.signal})
   .then(response=>response.ok?response.json():undefined)
   .then(data=>{if(!controller.signal.aborted)setForecast(data);})
   .catch(()=>{if(!controller.signal.aborted)setForecast(undefined);});
  refresh();
  const timer=setInterval(refresh,15*60*1000);
  return ()=>{controller.abort();clearInterval(timer);};
 },[]);
 return forecast;
}

export function DayWeather({day,today,forecast}:{day:string;today:string;forecast?:Forecast}){
 const current=day===today;
 const weather=current?forecast?.current:day>today?forecast?.days.find(entry=>entry.day===day):undefined;
 const temperature=weather&&Number.isFinite(weather.temperature_2m)?Math.round(weather.temperature_2m)||0:undefined;
 if(!weather||temperature===undefined)return null;
 return <a className="g-city-weather" href="https://www.met.no/en" target="_blank" rel="noopener noreferrer"
   title={current?"Температура сейчас · MET Norway":"Прогноз на день · MET Norway"}>
   <WeatherIcon code={weather.weather_code} isDay={weather.is_day===1}/>
   <span>{temperature>0?"+":""}{temperature} °C</span>
  </a>;
}
