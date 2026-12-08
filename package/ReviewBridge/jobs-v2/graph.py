"""Offline visual graph plus bounded navigation evidence for review."""
import json
from pathlib import Path
import subprocess
from backends import HERE, FLAGS

DOTNET=Path(r"C:\Program Files\dotnet\dotnet.exe")
DLL=HERE/"bin/Release/net11.0/SourceGraph.dll"

def build(dest,sources,env):
    cs=[p for p in sources if p.lower().endswith(".cs")][:220]
    graph={"nodes":[],"edges":[],"unresolved":0,"kind":"symbol navigation"}
    if cs and DLL.is_file():
        proc=subprocess.run([str(DOTNET),str(DLL)],cwd=dest,env=env,
                            input=json.dumps(cs).encode(),capture_output=True, timeout=45,creationflags=FLAGS)
        if proc.returncode==0:
            graph=json.loads(proc.stdout)
            graph["kind"]="Roslyn static C# calls, source + framework references"
        else:
            graph["kind"]="C# graph unavailable; file/symbol navigation only"
    represented={n["path"] for n in graph["nodes"]}
    non_cs=[p for p in sources if p not in represented]
    remaining=max(0,2200-len(graph["nodes"]))
    mapped=set()
    exe=HERE.parent/"tools"/"ctags"/"ctags.exe"
    if non_cs and remaining and exe.is_file():
        # Fixed flags only. Nothing in the repository can supply ctags options.
        batch=subprocess.run([str(exe),"--options=NONE","--output-format=json","--fields=+n",
                              "--sort=no","-f","-","-L","-"],cwd=dest,env=env,
                              input=("\n".join(non_cs)+"\n").encode("utf-8"),capture_output=True,
                              timeout=25,creationflags=FLAGS)
        if batch.returncode==0:
            for line in batch.stdout.splitlines():
                if not remaining: break
                try:
                    t=json.loads(line)
                    name,p,ln=t["name"],t["path"],t["line"]
                except (ValueError,KeyError,TypeError): continue
                if (p not in sources or not isinstance(name,str) or not isinstance(ln,int)
                    or not 1<=ln<=len(sources[p].splitlines())): continue
                mapped.add(p)
                graph["nodes"].append(dict(id=len(graph["nodes"]),name=name[:180],path=p,line=ln))
                remaining-=1
    for p in non_cs:
        if not remaining: break
        if p in mapped: continue
        graph["nodes"].append(dict(id=len(graph["nodes"]),name=Path(p).name,path=p,line=1))
        remaining-=1
    return graph

def neighbourhood(graph, changed, query):
    nodes={n["id"]:n for n in graph["nodes"]}
    terms=set(x.casefold() for x in query.split() if len(x)>=4)
    def score(n):
        what=(n["path"]+" "+n["name"]).casefold()
        return 4*(n["path"] in changed)+sum(p in what for p in terms)
    hot=sorted(nodes,key=lambda i:score(nodes[i]),reverse=True)[:30]
    choice=[]
    rank={}
    for e in graph["edges"]:
        x,y=nodes[e["from"]],nodes[e["to"]]
        if e["from"] not in hot and e["to"] not in hot: continue
        choice.append((score(x)+score(y),f'{x["path"]}:{e["line"]} {x["name"]} -> {y["path"]}:{y["line"]} {y["name"]}'))
        rank[y["path"]]=rank.get(y["path"],0)+score(x)
        rank[x["path"]]=rank.get(x["path"],0)+score(y)
    return [v for _,v in sorted(set(choice),reverse=True)[:12]], rank

PAGE="""<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'">
<title>Local code graph</title><style>
*{box-sizing:border-box}body{margin:0;background:#101720;color:#e9f1fc;font:16px system-ui}
header{background:#192637;padding:24px}h1{margin:0}main{display:grid;grid-template-columns:minmax(260px,1fr) 2fr;gap:14px;padding:16px}
section{background:#192637;border:1px solid #2c4762;border-radius:12px;padding:12px}.list{max-height:65vh;overflow:auto}
input,button{display:block;width:100%;padding:9px;margin:4px 0;background:#203247;color:#fff;border:1px solid #5074a1;border-radius:5px;text-align:left}
button:hover,button:focus-visible{background:#284f78;cursor:pointer}.detail{color:#9de2ff;overflow-wrap:anywhere}
svg{width:100%;max-height:60vh;}@media(max-width:760px){main{grid-template-columns:1fr}}
</style></head><body><header><h1>Local code graph</h1><p id="meta"></p></header><main>
<section><label for="find">Find file or symbol</label><input id="find" placeholder="Search the snapshot"><div id="list" class="list"></div></section>
<section><h2 id="title">Select a symbol</h2><p class="detail" id="where"></p><svg id="svg" viewBox="0 0 680 400" aria-label="Selected symbol and connections"></svg><div id="links"></div></section>
</main><script>
const graph=__DATA__;
const $=id=>document.getElementById(id);
const by=new Map(graph.nodes.map(n=>[n.id,n]));
$('meta').textContent=graph.kind+' · '+graph.nodes.length+' nodes · '+graph.edges.length+' recorded call sites · '+graph.unresolved+' unresolved calls · snapshot '+graph.snapshot;
const short=(s,n)=>s.length>n?s.slice(0,n-1)+'…':s;
function button(txt,go){const b=document.createElement('button');b.textContent=txt;b.onclick=go;return b}
function list(){const q=$('find').value.toLowerCase();$('list').replaceChildren(...graph.nodes.filter(n=>(n.name+' '+n.path).toLowerCase().includes(q)).slice(0,150).map(n=>button(n.name+' · '+n.path+':'+n.line,()=>pick(n.id))))}
function tag(name,props,text){const t=document.createElementNS('http://www.w3.org/2000/svg',name);for(const [k,v] of Object.entries(props))t.setAttribute(k,v);if(text)t.textContent=text;return t}
function pick(id){const n=by.get(id);$('title').textContent=n.name;$('where').textContent=n.path+':'+n.line;
const all=graph.edges.filter(e=>e.from===id||e.to===id);const svg=$('svg');svg.replaceChildren();
const seen=new Set(), neighbours=[];for(const e of all){const i=e.from===id?e.to:e.from;if(i!==id&&!seen.has(i)){seen.add(i);neighbours.push([i,e.from===id])}}
const show=neighbours.slice(0,12);
for(const [idx,[i,out]] of show.entries()){const a=idx/Math.max(1,show.length)*2*Math.PI;const x=340+230*Math.cos(a),y=195+155*Math.sin(a);
svg.append(tag('line',{x1:340,y1:195,x2:x,y2:y,stroke:out?'#4bcaff':'#edb27a','stroke-width':2}),
tag('circle',{cx:x,cy:y,r:9,fill:out?'#4bcaff':'#edb27a'}),tag('text',{x,y:y+26,fill:'#fff','font-size':12,'text-anchor':'middle'},short(by.get(i).name,24)))}
svg.append(tag('circle',{cx:340,cy:195,r:16,fill:'#bef3e1'}));
$('links').replaceChildren(...neighbours.slice(0,60).map(([i,out])=>button((out?'Calls ':'Called by ')+by.get(i).name+' · '+by.get(i).path+':'+by.get(i).line,()=>pick(i))));
if(!neighbours.length)$('links').textContent='No resolved connections in this snapshot. Dynamic calls and runtime behaviour are not verified by this graph.'}
$('find').addEventListener('input',list);list();if(graph.nodes.length)pick(graph.nodes[0].id);
</script></body></html>"""

def save(path,graph,fingerprint):
    blob=json.dumps({**graph,"snapshot":fingerprint[:12]},ensure_ascii=True).replace("<",r"\u003c").replace(">",r"\u003e").replace("&",r"\u0026")
    path.write_text(PAGE.replace("__DATA__",blob),encoding="utf-8")
