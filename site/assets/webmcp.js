(() => {
  const manager = window.toolManager || document.modelContext || navigator.modelContext;
  if (!manager?.registerTool) return;
  const controller = new AbortController();
  const inputSchema = {type:"object",properties:{query:{type:"string",maxLength:200}},required:["query"]};
  const outputSchema = {type:"object"};
  const execute = async ({query}) => {
    const response = await fetch("/api/search?q="+encodeURIComponent(query));
    if (!response.ok) throw new Error("Lookup unavailable");
    return response.json();
  };
  const description = "Search public VPS plans by provider or plan name.";
  const tool = window.toolManager
    ? {name:"search_plans",naturalLanguageProperties:{title:"Search VPS plans",description,inputSchema,outputSchema},execute}
    : {name:"search_plans",title:"Search VPS plans",description,inputSchema,execute};
  Promise.resolve(manager.registerTool(tool,{signal:controller.signal})).catch(()=>{});
  window.addEventListener("pagehide",()=>controller.abort(),{once:true});
})();
