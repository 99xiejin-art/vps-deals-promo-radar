import assert from "node:assert/strict";
import {readFile} from "node:fs/promises";
import {createHash} from "node:crypto";
import path from "node:path";
import {fileURLToPath} from "node:url";
const root=fileURLToPath(new URL("../site/",import.meta.url));
const bundled=await readFile(path.join(root,"_worker.js"));
const {default:worker}=await import("data:text/javascript;base64,"+bundled.toString("base64"));
const env={ASSETS:{async fetch(req){
  const u=new URL(req.url);
  let f=path.join(root,decodeURIComponent(u.pathname));
  if(!path.extname(f)) f=path.join(f, u.pathname.endsWith("/") ? "index.html" : "")+(u.pathname.endsWith("/")?"":".html");
  try {
    const b=await readFile(f);
    const type=f.endsWith(".html")?"text/html":f.endsWith(".md")?"text/markdown":f.endsWith(".json")?"application/json":"text/plain";
    return new Response(b,{headers:{"Content-Type":type}});
  } catch {return new Response("Not found",{status:404});}
}}};
const origin="https://vps-price-radar.pages.dev";
const get=(p,headers={})=>worker.fetch(new Request(origin+p,{headers}),env);
const html=await get("/");
assert.match(html.headers.get("Content-Type"),/text\/html/);
assert.match(html.headers.get("Link"),/api-catalog/);
const md=await get("/",{Accept:"text/markdown"});
assert.match(md.headers.get("Content-Type"),/text\/markdown/);
assert.match(await md.text(),/Compare VPS prices from official host pages/);
assert.match((await get("/")).headers.get("Content-Type"),/text\/html/);
const result=await (await get("/api/search?q=cloudzy")).json();
assert.ok(result.results.length);
const row=result.results[0];
assert.equal((await (await get("/api/plans/"+row.id)).json()).id,row.id);
assert.equal((await get("/api/plans/00000000000000000000")).status,404);
assert.match(await (await get("/.well-known/search?q=cloudzy")).text(),/^# Search results/);
const skills=await (await get("/.well-known/agent-skills/index.json")).json();
const skill=await (await get("/ai/skills/site-lookup/SKILL.md")).text();
assert.equal(skills.skills[0].digest,"sha256:"+createHash("sha256").update(skill).digest("hex"));
assert.equal((await (await get("/.well-known/oauth-protected-resource")).json()).available,false);
assert.equal((await worker.fetch(new Request(origin+"/agent-auth/token",{method:"POST"}),env)).status,503);
async function rpc(method,params,id=1) {
  const r=await worker.fetch(new Request(origin+"/mcp",{method:"POST",headers:{"Content-Type":"application/json",Accept:"application/json, text/event-stream"},
    body:JSON.stringify({jsonrpc:"2.0",id,method,params})}),env);
  assert.equal(r.status,200);
  return r.json();
}
assert.ok((await rpc("initialize",{protocolVersion:"2025-03-26",capabilities:{},clientInfo:{name:"test",version:"1"}})).result.serverInfo);
assert.ok((await rpc("tools/list",{})).result.tools.some(t=>t.name==="search_plans"));
assert.match((await rpc("tools/call",{name:"search_plans",arguments:{query:"cloudzy",limit:1}})).result.content[0].text,/Cloudzy/i);
assert.equal((await rpc("tools/call",{name:"read_plan",arguments:{id:"00000000000000000000"}})).result.isError,true);
console.log("Agent lookup, negotiation, discovery, digest, construction and MCP tests passed.");
