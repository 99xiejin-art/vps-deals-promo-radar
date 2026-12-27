import { McpServer } from "@modelcontextprotocol/sdk/server/mcp.js";
import { WebStandardStreamableHTTPServerTransport } from "@modelcontextprotocol/sdk/server/webStandardStreamableHttp.js";
import { z } from "zod";

const json = (v, status=200, type="application/json") => new Response(JSON.stringify(v), {
  status, headers: {"Content-Type": type, "Access-Control-Allow-Origin":"*", "Cache-Control":"no-store"}
});
const asset = (env, origin, path) => env.ASSETS.fetch(new Request(origin + path));
async function plans(env, origin) {
  const r = await asset(env, origin, "/agent-data/plans.json");
  if (!r.ok) throw new Error("Plan index unavailable");
  return r.json();
}
function search(rows, query, limit=10) {
  const words = String(query || "").toLowerCase().trim().split(/\s+/).filter(Boolean);
  return rows.filter(r => words.every(w => [r.title,r.provider,r.model,r.currency].join(" ").toLowerCase().includes(w)))
    .sort((a,b) => (a.currency==="USD" && b.currency==="USD") ? a.price-b.price : 0)
    .slice(0, Math.max(1,Math.min(50,Number(limit)||10)));
}
function metadata(path, origin, digest) {
  const domain = new URL(origin).hostname;
  const card = {"$schema":"https://static.modelcontextprotocol.io/schemas/v1/server-card.schema.json",
    name:"dev.pages.vps-price-radar/lookup",version:"1.0.0",title:"VPS Deals",
    description:"Read public VPS plan prices and source dates.",remotes:[{type:"streamable-http",url:origin+"/mcp"}]};
  const queries=["Find Cloudzy VPS plans","Read the price and source of a VPS plan"];
  if(path==="/.well-known/mcp/server-card.json" || path==="/mcp/server-card") return [card,"application/mcp-server-card+json"];
  if(path==="/.well-known/ai-catalog.json") return [{specVersion:"0.9",host:{displayName:"VPS Deals",identifier:"did:web:"+domain},
    entries:[{identifier:"urn:air:"+domain+":vps/lookup:mcp",displayName:"VPS plan lookup",type:"application/mcp-server-card+json",
    url:origin+"/.well-known/mcp/server-card.json",representativeQueries:queries}]},"application/ai-catalog+json"];
  if(path==="/.well-known/api-catalog") return [{linkset:[{anchor:origin+"/api/search",
    "service-desc":[{href:origin+"/openapi.json",type:"application/json"}],
    "service-doc":[{href:origin+"/ai/",type:"text/markdown"}]}]},"application/linkset+json"];
  if(path==="/.well-known/agent-skills/index.json") return [{"$schema":"https://schemas.agentskills.io/discovery/0.2.0/schema.json",
    skills:[{name:"site-lookup",type:"skill-md",description:"Search public VPS plans and read price provenance.",
    url:origin+"/ai/skills/site-lookup/SKILL.md",digest:"sha256:"+digest}]},"application/json"];
  if(path==="/.well-known/oauth-authorization-server" || path==="/.well-known/oauth-protected-resource") {
    const common={status:"under_construction",available:false,capabilities_status:"planned_contract_only",
      message:"Coming soon. Authentication is unavailable.",launch_date:null};
    if(path.endsWith("protected-resource")) return [{...common,resource:origin,authorization_servers:[origin],
      planned_resource_endpoint:origin+"/agent-auth/resource",scopes_supported:["site:read"],bearer_methods_supported:["header"]},"application/json"];
    return [{...common,issuer:origin,authorization_endpoint:origin+"/agent-auth/authorize",token_endpoint:origin+"/agent-auth/token",
      jwks_uri:origin+"/.well-known/jwks.json",response_types_supported:["code"],
      grant_types_supported:["authorization_code","urn:ietf:params:oauth:grant-type:jwt-bearer"],
      code_challenge_methods_supported:["S256"],scopes_supported:["site:read"],
      agent_auth:{status:"under_construction",available:false,capabilities_status:"planned_contract_only",
      skill:origin+"/auth.md",identity_endpoint:origin+"/agent-auth/register",register_uri:origin+"/agent-auth/register",
      claim_endpoint:origin+"/agent-auth/claim",identity_types_supported:["anonymous"]}},"application/json"];
  }
  if(path==="/.well-known/jwks.json") return [{keys:[],available:false,status:"under_construction"},"application/json"];
  if(path==="/openapi.json") return [{openapi:"3.1.0",info:{title:"VPS Deals public lookup",version:"1.0.0"},
    servers:[{url:origin}],paths:{"/api/search":{get:{operationId:"searchPlans",summary:"Search current public VPS plans",
      parameters:[{name:"q",in:"query",schema:{type:"string"}},{name:"limit",in:"query",schema:{type:"integer",minimum:1,maximum:50}}],
      responses:{"200":{description:"Matching plans",content:{"application/json":{schema:{type:"object",properties:{results:{type:"array",items:{type:"object"}}}}}}}}}},
    "/api/plans/{id}":{get:{operationId:"readPlan",summary:"Read a public plan",
      parameters:[{name:"id",in:"path",required:true,schema:{type:"string"}}],
      responses:{"200":{description:"Plan record"},"404":{description:"Plan not found"}}}}}},"application/json"];
  return null;
}
async function mcp(request, env, origin) {
  const supplied = request.headers.get("Origin");
  if(supplied && supplied!==origin) return json({error:"Origin not allowed"},403);
  if(request.method!=="POST") return new Response(null,{status:405,headers:{Allow:"POST"}});
  if(Number(request.headers.get("Content-Length")||0)>65536) return json({error:"Request too large"},413);
  const rows=await plans(env,origin);
  const server=new McpServer({name:"vps-deals-lookup",version:"1.0.0"});
  server.registerTool("search_plans",{description:"Search public VPS plans by provider or plan name.",
    inputSchema:{query:z.string().max(200),limit:z.number().int().min(1).max(50).optional()}},
    async ({query,limit})=>({content:[{type:"text",text:JSON.stringify({results:search(rows,query,limit)})}]}));
  server.registerTool("read_plan",{description:"Read a public plan by its returned ID, including source and date.",
    inputSchema:{id:z.string().max(64)}},async ({id})=>{
      const row=rows.find(r=>r.id===id);
      return {isError:!row,content:[{type:"text",text:JSON.stringify(row||{error:"Plan not found"})}]};
    });
  const transport=new WebStandardStreamableHTTPServerTransport({sessionIdGenerator:undefined,enableJsonResponse:true});
  await server.connect(transport);
  return transport.handleRequest(request);
}
export default {
  async fetch(request,env) {
    const url=new URL(request.url), origin=url.origin, path=url.pathname;
    if(path==="/ai/" || path==="/ai") {
      const r=await asset(env,origin,"/ai/index.md");
      return new Response(r.body,{status:r.status,headers:{"Content-Type":"text/markdown; charset=utf-8","Access-Control-Allow-Origin":"*"}});
    }
    if(path==="/auth.md" || path==="/ai/skills/site-lookup/SKILL.md") {
      const r=await asset(env,origin,path);
      return new Response(r.body,{status:r.status,headers:{"Content-Type":"text/markdown; charset=utf-8","Access-Control-Allow-Origin":"*","X-Robots-Tag":"noindex"}});
    }
    if(path==="/mcp") return mcp(request,env,origin);
    if(path.startsWith("/agent-auth/")) return json({status:"under_construction",available:false,
      error:"temporarily_unavailable",error_description:"Coming soon. No registration or token issuance is available. Use the public lookup service."},503);
    if(request.method==="OPTIONS" && (path.startsWith("/api/") || path.startsWith("/.well-known/")))
      return new Response(null,{status:204,headers:{"Access-Control-Allow-Origin":"*","Access-Control-Allow-Methods":"GET, OPTIONS","Access-Control-Allow-Headers":"Accept, Content-Type"}});
    if(path.startsWith("/api/") || path==="/.well-known/search") {
      if(request.method!=="GET") return json({error:"Method not allowed"},405);
      const rows=await plans(env,origin);
      if(path==="/api/search" || path==="/.well-known/search") {
        const query=(url.searchParams.get("q")||"").slice(0,200);
        const results=search(rows,query,url.searchParams.get("limit"));
        if(path==="/api/search") return json({query,results});
        const body="# Search results\n\n"+(results.map(r=>`- [${r.title}](${r.url}) — ${r.price} ${r.currency}/${r.price_unit}; checked ${r.fetched_at}; ID ${r.id}`).join("\n")||"No matching plans.");
        return new Response(body,{headers:{"Content-Type":"text/markdown; charset=utf-8","Accept-Query":"q","Access-Control-Allow-Origin":"*"}});
      }
      const match=path.match(/^\/api\/plans\/([a-f0-9]{20})$/);
      const row=match && rows.find(r=>r.id===match[1]);
      return row ? json(row) : json({error:"Plan not found"},404);
    }
    if(path.startsWith("/.well-known/") || path==="/openapi.json" || path==="/mcp/server-card") {
      let digest="";
      if(path==="/.well-known/agent-skills/index.json") digest=await (await asset(env,origin,"/agent-data/skill-digest.txt")).text();
      const m=metadata(path,origin,digest.trim());
      if(m) return json(m[0],200,m[1]);
    }
    const accept=request.headers.get("Accept")||"";
    const r=await env.ASSETS.fetch(request);
    if(r.status===200 && (r.headers.get("Content-Type")||"").includes("text/html")) {
      const links='</.well-known/api-catalog>; rel="api-catalog", </.well-known/ai-catalog.json>; rel="ai-catalog", </ai/>; rel="service-doc"';
      if(accept.includes("text/markdown")) {
        const file=path==="/" ? "index.html" : path.replace(/^\//,"").replace(/\.html$/,"")+".html";
        const md=await asset(env,origin,"/agent-data/md/"+file+".md");
        if(md.ok && (md.headers.get("Content-Type")||"").includes("text/")) {
          const front=`---\nagent:\n  endpoint: "${origin}/.well-known/search?q={query}"\n  method: GET\n  instructions: "Search public VPS plans by name."\n  documentation: "${origin}/ai/"\n---\n\n`;
          return new Response(front+await md.text(),{headers:{"Content-Type":"text/markdown; charset=utf-8","Vary":"Accept","Link":links,"Cache-Control":"no-cache"}});
        }
      }
      const headers=new Headers(r.headers);
      headers.set("Vary",[headers.get("Vary"),"Accept"].filter(Boolean).join(", "));
      headers.set("Link",[headers.get("Link"),links].filter(Boolean).join(", "));
      const meta=`<meta name="agent:endpoint" content="${origin}/.well-known/search?q={query}"><meta name="agent:method" content="GET"><meta name="agent:instructions" content="Search public VPS plans by name."><meta name="agent:documentation" content="${origin}/ai/"><link rel="ai-catalog" href="/.well-known/ai-catalog.json"><script defer src="/assets/webmcp.js"></script>`;
      const body=(await r.text()).replace("</head>",meta+"</head>");
      headers.delete("Content-Length"); headers.delete("ETag");
      return new Response(body,{status:r.status,headers});
    }
    return r;
  }
};
