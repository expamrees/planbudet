/** Small per-page cache. Failed/aborted responses never become cached data. */
export function createCatalogLoader<T>(fetcher:typeof fetch=fetch, now:()=>number=Date.now){
 const entries=new Map<string,{at:number;data:T[]}>();
 return async (url:string,signal:AbortSignal):Promise<T[]>=>{
  if(signal.aborted)throw new DOMException("Aborted","AbortError");
  const entry=entries.get(url);
  if(entry&&now()-entry.at<30000){entries.delete(url);entries.set(url,entry);return entry.data;}
  const response=await fetcher(url,{cache:"no-store",signal});
  if(!response.ok)throw new Error("Catalog unavailable");
  const data:unknown=await response.json();
  if(!Array.isArray(data))throw new Error("Invalid catalog response");
  if(signal.aborted)throw new DOMException("Aborted","AbortError");
  entries.delete(url);entries.set(url,{at:now(),data:data as T[]});
  while(entries.size>6)entries.delete(entries.keys().next().value!);
  return data as T[];
 };
}
