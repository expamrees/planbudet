import test from "node:test";
import assert from "node:assert/strict";
import {createCatalogLoader} from "../src/lib/catalog-loader.ts";
const signal=()=>new AbortController().signal;
test("repeat period is reused for 30 seconds and expired data is refreshed",async()=>{
 let at=0,calls=0;const load=createCatalogLoader(async()=>{calls++;return Response.json([{id:calls}]);},()=>at);
 assert.deepEqual(await load("/today",signal()),[{id:1}]);
 at=29000;assert.deepEqual(await load("/today",signal()),[{id:1}]);assert.equal(calls,1);
 at=30000;assert.deepEqual(await load("/today",signal()),[{id:2}]);
});
test("error and malformed responses are not cached",async()=>{
 let calls=0;const load=createCatalogLoader(async()=>{calls++;return calls===1?new Response("",{status:503}):calls===2?Response.json({wrong:true}):Response.json([]);});
 await assert.rejects(load("/all",signal()));await assert.rejects(load("/all",signal()));
 assert.deepEqual(await load("/all",signal()),[]);assert.equal(calls,3);
});
test("aborted request cannot fill the cache",async()=>{
 const controller=new AbortController();let calls=0;
 const load=createCatalogLoader(async()=>{calls++;if(calls===1)controller.abort();return Response.json([]);});
 await assert.rejects(load("/all",controller.signal),{name:"AbortError"});
 await load("/all",signal());assert.equal(calls,2);
});
test("cache keeps at most six recent periods",async()=>{
 let calls=0;const load=createCatalogLoader(async()=>{calls++;return Response.json([]);});
 for(let i=0;i<7;i++)await load(`/day${i}`,signal());
 await load("/day6",signal());assert.equal(calls,7);
 await load("/day0",signal());assert.equal(calls,8);
});
