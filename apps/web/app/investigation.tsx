"use client";
import {useEffect, useState} from "react";
import {ArrowUpRight, ChevronLeft, ChevronRight, Clipboard, Download, Filter, Maximize2, Pause, Play, Save, Search, Sparkles} from "lucide-react";
import {useQueryClient} from "@tanstack/react-query";
import {date, format, post, useData, type Row, type User} from "./client";
import {Badge, DataTable, ErrorText, JsonView, Loading, Modal, Panel, type Column} from "./components";

const categories = ["network_flow","auth_failure","auth_success","dns","outbound","suricata_alert"];
const severity = ["informational","low","medium","high","critical"];
const advanced = {
  asset:"", src_ip:"", dst_ip:"", dst_port:"", start:"", end:"", min_risk:"", max_risk:"", min_bytes:"",
};
const emptyFilters = {search:"",severity:"",category:"",mode:"",hours:"0",source:"",protocol:"",sort:"latest",...advanced};
const eventColumns: Column[] = [
  {key:"timestamp",label:"Time (UTC)",kind:"date"},{key:"asset",label:"Asset"},{key:"src_ip",label:"Source IP",kind:"mono"},
  {key:"dst_ip",label:"Destination IP",kind:"mono"},{key:"category",label:"Event type"},{key:"severity",label:"Severity",kind:"badge"},
  {key:"risk",label:"Risk"},{key:"mode",label:"Data mode",kind:"badge"},{key:"protocol",label:"Protocol"},{key:"processed",label:"Processed (UTC)",kind:"date"},
];
const actionColumns = {
  alerts: [{key:"title",label:"Finding"},{key:"severity",label:"Severity",kind:"badge"},{key:"status",label:"Status",kind:"badge"},{key:"risk",label:"Risk"},{key:"created",label:"Detected (UTC)",kind:"date"}],
  incidents: [{key:"title",label:"Investigation"},{key:"asset",label:"Asset"},{key:"severity",label:"Severity",kind:"badge"},{key:"status",label:"Status",kind:"badge"},{key:"risk",label:"Risk"}],
} satisfies Record<string,Column[]>;
type Kind = "events"|"alerts"|"incidents";
type Answer = {answer: string; uncertainty: string; method: string; evidence: {type:string; id:string}[]};

function selectOptions(items: string[]) {return items.map(item=><option key={item} value={item}>{format(item)}</option>);}
function detailKey() {return new URLSearchParams(window.location.search).get("record");}
export function Explorer({live, connected}: {live:boolean;connected:boolean}) {
  const [filters, setFilters] = useState(emptyFilters);
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(0);
  const [id, setId] = useState<string | null>(null);
  const [paused, setPaused] = useState(false);
  const [showColumns, setShowColumns] = useState(false);
  const [showAdvanced, setShowAdvanced] = useState(false);
  const [shown, setShown] = useState(eventColumns.slice(0,8).map(c=>c.key));
  const [save, setSave] = useState(false);
  const [error,setError] = useState<unknown>(null);
  const [whole,setWhole] = useState(false);
  const qc = useQueryClient();
  const saved = useData<(Row & {filters: Partial<typeof emptyFilters>})[]>("/saved-searches");
  const sources = useData<Row[]>("/sources");
  const url = new URLSearchParams(Object.entries(filters).filter(([,v])=>v));
  const exportUrl = "/api/v1/events/export?" + url.toString();
  const exportJsonUrl = "/api/v1/events/export.json?" + url.toString();
  url.set("offset",String(page*25));
  const path = "/events?"+url.toString();
  const query = useData<{total:number; items:Row[]}>(path,live && !paused ? 6000 : false);
  useEffect(()=>setId(detailKey()),[]);
  useEffect(()=>{
    if (!live || paused) return;
    const refresh = () => void qc.invalidateQueries({queryKey:[path]});
    window.addEventListener("threatlens-event",refresh);
    return ()=>window.removeEventListener("threatlens-event",refresh);
  },[live,paused,path,qc]);
  function filter(key:keyof typeof emptyFilters, value:string) {setFilters(prev=>({...prev,[key]:value}));setPage(0);}
  const toolbar = <div className="table-tools"><form className="table-search" onSubmit={e=>{e.preventDefault();filter("search",search);}}><Search size={15}/><input aria-label="Search security events" placeholder="Search IP, asset, ID or account" value={search} onChange={e=>setSearch(e.target.value)}/><button className="button subtle">Search</button></form>
    <select aria-label="Severity" value={filters.severity} onChange={e=>filter("severity",e.target.value)}><option value="">All severities</option>{selectOptions(severity)}</select>
    <select aria-label="Category" value={filters.category} onChange={e=>filter("category",e.target.value)}><option value="">All categories</option>{selectOptions(categories)}</select>
    <select aria-label="Source" value={filters.source} onChange={e=>filter("source",e.target.value)}><option value="">All sources</option>{sources.data?.map(s=><option value={s.id} key={s.id}>{format(s.name)}</option>)}</select>
    <select aria-label="Data mode" value={filters.mode} onChange={e=>filter("mode",e.target.value)}><option value="">All modes</option>{selectOptions(["live","replay","synthetic"])}</select>
    <select aria-label="Event time range" value={filters.hours} onChange={e=>filter("hours",e.target.value)}><option value="0">All time</option><option value="24">Last 24 hours</option><option value="168">Last 7 days</option></select>
    <select aria-label="Protocol" value={filters.protocol} onChange={e=>filter("protocol",e.target.value)}><option value="">All protocols</option>{selectOptions(["tcp","udp","icmp","unknown"])}</select>
    <select aria-label="Sort events" value={filters.sort} onChange={e=>filter("sort",e.target.value)}><option value="latest">Newest first</option><option value="oldest">Oldest first</option><option value="risk">Highest risk</option></select>
    <button className="button" onClick={()=>setShowAdvanced(true)}><Filter size={14}/> Advanced filters{Object.keys(advanced).some(key=>filters[key as keyof typeof advanced]) ? " (active)" : ""}</button>
    <button className="button" onClick={()=>setShowColumns(true)}><Filter size={14}/> Columns</button>
    <a className="button" href={exportUrl}><Download size={14}/> CSV</a>
    <a className="button" href={exportJsonUrl}><Download size={14}/> JSON</a>
    {!live && <><button className="button" onClick={()=>setSave(true)}><Save size={14}/> Save search</button>{Boolean(saved.data?.length) && <select aria-label="Load a saved search" value="" onChange={e=>{
      const item=saved.data?.find(row=>row.id===e.target.value);if(!item)return;setFilters(Object.fromEntries(Object.entries(emptyFilters).map(([k,v])=>[k,item.filters[k as keyof typeof emptyFilters] == null ? v : String(item.filters[k as keyof typeof emptyFilters])])) as typeof emptyFilters);setSearch(item.filters.search??"");setPage(0);
    }}><option value="">Saved searches</option>{saved.data?.map(s=><option key={s.id} value={s.id}>{format(s.name)}</option>)}</select>}</>}
  </div>;
  const body = <><ErrorText error={query.error||error}/>{query.isPending ? <Loading/> : <DataTable rows={query.data?.items??[]} columns={eventColumns.filter(c=>shown.includes(c.key))} onSelect={row=>{setWhole(false);setId(row.id);}}/>}<div className="pagination"><span>{format(query.data?.total)} matching events</span><div>
    <button className="button icon-btn" aria-label="Previous page" disabled={page===0} onClick={()=>setPage(page-1)}><ChevronLeft size={16}/></button><span>Page {page+1}</span><button className="button icon-btn" aria-label="Next page" disabled={!query.data||page*25+25>=query.data.total} onClick={()=>setPage(page+1)}><ChevronRight size={16}/></button></div></div></>;
  return <>
    <Panel title={live?"Event stream":"Security events"} subtitle="Search and sort the latest processed records." action={live&&<div className="actions"><span className="live-pill"><i/>{paused?"Paused":connected?"Live stream":"Polling"}</span>
      <button className="button icon-btn" aria-label={paused?"Resume stream":"Pause stream"} onClick={()=>{setPaused(!paused);if(paused)void query.refetch();}}>{paused?<Play size={16}/>:<Pause size={16}/>}</button><button className="button icon-btn" aria-label="Expand event monitor" onClick={()=>setWhole(true)}><Maximize2 size={16}/></button></div>}>{toolbar}{body}</Panel>
    {whole&&<Modal title="Event stream" close={()=>setWhole(false)} drawer>{body}</Modal>}
    {id&&<Detail kind="events" id={id} close={()=>setId(null)}/>}
    {showAdvanced&&<Modal title="Advanced event filters" close={()=>setShowAdvanced(false)}><form className="form" onSubmit={event=>{
      event.preventDefault();
      const values=Object.fromEntries(new FormData(event.currentTarget)) as typeof advanced;
      const midnight=(value:string)=>value ? value+"T00:00:00Z" : "";
      setFilters(prev=>({...prev,...values,start:midnight(values.start),end:midnight(values.end)}));
      setPage(0);
      setShowAdvanced(false);
    }}>
      <label>Exact asset name<input name="asset" defaultValue={filters.asset} maxLength={120}/></label>
      <label>Source IP<input name="src_ip" defaultValue={filters.src_ip} maxLength={45}/></label>
      <label>Destination IP<input name="dst_ip" defaultValue={filters.dst_ip} maxLength={45}/></label>
      <label>Destination port<input type="number" name="dst_port" min={0} max={65535} defaultValue={filters.dst_port}/></label>
      <label>From date (UTC)<input type="date" name="start" defaultValue={filters.start.slice(0,10)}/></label>
      <label>Before date (UTC)<input type="date" name="end" defaultValue={filters.end.slice(0,10)}/></label>
      <label>Minimum risk<input type="number" name="min_risk" min={0} max={100} defaultValue={filters.min_risk}/></label>
      <label>Maximum risk<input type="number" name="max_risk" min={0} max={100} defaultValue={filters.max_risk}/></label>
      <label>Minimum bytes<input type="number" name="min_bytes" min={0} max={2147483647} defaultValue={filters.min_bytes}/></label>
      <div className="actions"><button className="button primary">Apply filters</button><button className="button" type="button" onClick={()=>{setFilters(prev=>({...prev,...advanced}));setPage(0);setShowAdvanced(false);}}>Clear advanced filters</button></div>
    </form></Modal>}
    {showColumns&&<Modal title="Visible event columns" close={()=>setShowColumns(false)}><div className="check-list">{eventColumns.map(c=><label key={c.key}><input type="checkbox" checked={shown.includes(c.key)} onChange={()=>setShown(shown.includes(c.key)?shown.filter(k=>k!==c.key):[...shown,c.key])}/>{c.label}</label>)}</div></Modal>}
    {save&&<Modal title="Save search" close={()=>setSave(false)}><form className="form" onSubmit={e=>{
      e.preventDefault();const name=new FormData(e.currentTarget).get("name");const query={...Object.fromEntries(Object.entries(filters).filter(([,v])=>v)),hours:Number(filters.hours)};
      void post("/saved-searches",{name,filters:query}).then(()=>{setSave(false);void saved.refetch();}).catch(setError);
    }}><label>Search name<input name="name" maxLength={80} required/></label><ErrorText error={error}/><button className="button primary">Save search</button></form></Modal>}
  </>;
}

export function Cases({kind,user}: {kind:"alerts"|"incidents";user:User}) {
  const [id,setId]=useState<string|null>(null);
  const [filter,setFilter]=useState("");
  const [status,setStatus]=useState("");
  const [page,setPage]=useState(0);
  const [creating,setCreating]=useState(false);
  const [error,setError]=useState<unknown>(null);
  const queryString=new URLSearchParams({offset:String(page*50),limit:"50",...(filter?{severity:filter}:{}),...(status?{status}:{})});
  const result=useData<Row[]>("/"+kind+"?"+queryString.toString(),12000);
  useEffect(()=>setId(detailKey()),[]);
  return <><Panel title={kind==="alerts"?"Alert queue":"Investigation queue"} subtitle={kind==="alerts"?"Findings require analyst review.":"Related findings grouped by asset, event category and time."}
    action={kind==="incidents"&&user.role!=="viewer"&&<button className="button primary" onClick={()=>{setError(null);setCreating(true);}}>Create investigation</button>}>
    {kind==="alerts"&&<div className="table-tools"><select aria-label="Alert severity" value={filter} onChange={e=>{setFilter(e.target.value);setPage(0);}}><option value="">All severities</option>{selectOptions(severity)}</select>
      <select aria-label="Alert status" value={status} onChange={e=>{setStatus(e.target.value);setPage(0);}}><option value="">All statuses</option>{selectOptions(["new","acknowledged","investigating","resolved","false_positive"])}</select></div>}
    <ErrorText error={result.error}/>{result.isPending?<Loading/>:<DataTable rows={result.data??[]} columns={actionColumns[kind]} onSelect={row=>setId(row.id)}/>}
    <div className="pagination"><span>Page {page+1}</span><div><button className="button icon-btn" aria-label="Previous page" disabled={page===0} onClick={()=>setPage(page-1)}><ChevronLeft size={16}/></button><button className="button icon-btn" aria-label="Next page" disabled={(result.data?.length??0)<50} onClick={()=>setPage(page+1)}><ChevronRight size={16}/></button></div></div>
  </Panel>{creating&&<Modal title="Create investigation" close={()=>setCreating(false)}>
    <form className="form" onSubmit={e=>{
      e.preventDefault();const data=Object.fromEntries(new FormData(e.currentTarget));setError(null);
      void post("/incidents",data).then(row=>{setCreating(false);setId(row.id);return result.refetch();}).catch(setError);
    }}><label>Title<input name="title" minLength={2} maxLength={180} required/></label>
      <label>Asset<input name="asset" maxLength={120} defaultValue="Unknown asset" required/></label>
      <label>Severity<select name="severity" defaultValue="medium">{selectOptions(severity)}</select></label>
      <ErrorText error={error}/><button className="button primary">Create</button>
    </form>
  </Modal>}{id&&<Detail kind={kind} id={id} user={user} close={()=>setId(null)} onUpdate={()=>void result.refetch()}/>}</>;
}

export function EvidenceLinks({items}: {items:{type:string;id:string}[]}) {
  return <div className="evidence-links">{items.map((r,i)=><a key={r.id+i} href={"/"+r.type+"s?record="+encodeURIComponent(r.id)}>{format(r.type)} <code>{r.id.slice(0,10)}</code><ArrowUpRight size={14}/></a>)}</div>;
}
function CaseLinks({id,alerts,onUpdate}: {id:string;alerts:Row[];onUpdate:()=>void}) {
  const cases=useData<Row[]>("/incidents");
  const [error,setError]=useState<unknown>(null);
  const [updated,setUpdated]=useState<Row|null>(null);
  const [busy,setBusy]=useState(false);
  const eligible=cases.data?.filter(row=>row.id!==id&&row.status!=="resolved")??[];
  async function submit(e:React.FormEvent<HTMLFormElement>,type:"merge"|"split") {
    e.preventDefault();setError(null);setBusy(true);setUpdated(null);
    const form=new FormData(e.currentTarget);
    try {
      const result=await post("/incidents/"+id+"/"+type,type==="merge"?{source:form.get("source")}:{title:form.get("title"),alerts:form.getAll("alerts")});
      setUpdated(result);onUpdate();void cases.refetch();
    } catch (error) {setError(error);} finally {setBusy(false);}
  }
  return <details className="answer"><summary>Review evidence grouping</summary>
    {eligible.length>0&&<form className="form padded" onSubmit={e=>void submit(e,"merge")}>
      <label>Merge alerts from<select name="source" required><option value="">Choose an active investigation</option>{eligible.map(row=><option value={row.id} key={row.id}>{format(row.title)} · {row.id.slice(0,6)}</option>)}</select></label>
      <p className="muted">The source investigation will be resolved. Both cases retain a note about the merge.</p>
      <button className="button" disabled={busy}>Merge alerts</button>
    </form>}
    {alerts.length>1&&<form className="form padded" onSubmit={e=>void submit(e,"split")}>
      <label>New investigation title<input name="title" required minLength={2} maxLength={180}/></label>
      <label>Select which alerts to move<select name="alerts" multiple required>{alerts.map(row=><option value={row.id} key={row.id}>{format(row.title)} · {row.id.slice(0,6)}</option>)}</select></label>
      <button className="button" disabled={busy}>Split alerts</button>
    </form>}
    <ErrorText error={error}/>
    {updated&&<div className="padded" role="status">Grouping updated.<EvidenceLinks items={[{id:updated.id,type:"incident"}]}/></div>}
  </details>;
}
function Detail({kind,id,user,close,onUpdate}: {kind:Kind;id:string;user?:User;close:()=>void;onUpdate?:()=>void}) {
  const query = useData<Row & {timeline?:Row[];alerts?:unknown[];incidents?:string[];notes?:Row[];evidence?:{event_ids?:string[]}}>(`/${kind}/${id}`);
  const [error,setError]=useState<unknown>(null);
  const [answer,setAnswer]=useState<Answer|null>(null);
  const [busy,setBusy]=useState(false);
  const [copied,setCopied]=useState(false);
  const item=query.data;
  const event=kind==="events", alert=kind==="alerts";
  const fields=event?["timestamp","received","processed","asset","mode","category","src_ip","src_port","dst_ip","dst_port","account","protocol","bytes","packets","duration","risk"]:["created","status","severity","risk","assignee","asset","category","version","resolved"];
  async function action(task:()=>Promise<unknown>) {
    setError(null);setBusy(true);
    try{await task();}catch(error){setError(error);}finally{setBusy(false);}
  }
  return <Modal title={item?.title?String(item.title):event?"Event evidence":"Investigation"} close={close} drawer>
    <ErrorText error={query.error||error}/>{query.isPending&&<Loading/>}
    {item&&<>
      <div className="detail-meta"><Badge value={item.severity}/><code>{id}</code></div>
      <dl className="details">{fields.map(key=><div key={key}><dt>{format(key)}</dt><dd>{["timestamp","received","processed","created","resolved"].includes(key)?date(item[key]):format(item[key])}</dd></div>)}</dl>
      {event ? <><h3>Related findings</h3><EvidenceLinks items={[...(item.alerts??[]).map(id=>({id:String(id),type:"alert"})),...(item.incidents??[]).map(id=>({id,type:"incident"}))]}/>
        {item.prediction!=null&&<><h3>Model explanation</h3><JsonView data={item.prediction}/></>}
        <h3>Normalized record</h3><p className="muted">Only allowlisted telemetry fields are kept.</p>
        <button className="button" onClick={()=>void action(async()=>{await navigator.clipboard.writeText(JSON.stringify(item,null,2));setCopied(true);})}><Clipboard size={15}/>{copied?"Copied":"Copy record"}</button><JsonView data={item}/>
      </>:<>
        {alert ? <><h3>Detection evidence</h3><EvidenceLinks items={[...(item.evidence?.event_ids??[]).map(id=>({id,type:"event"})),...(item.incident?[{id:String(item.incident),type:"incident"}]:[])]}/><JsonView data={item.evidence}/></> :
          <><div className="actions"><button className="button primary" disabled={busy} onClick={()=>void action(async()=>setAnswer(await post<Answer>("/ai/incident-summary",{intent:"incident",incident:id})))}><Sparkles size={16}/> Summarize evidence</button>
            <button className="button" disabled={busy} onClick={()=>void action(async()=>{const r=await post("/reports",{kind:"incident",format:"pdf",incident:id});location.assign("/api/v1/reports/"+r.id+"/download");})}><Download size={16}/> Investigation PDF</button></div>
          {answer&&<div className="answer"><p>{answer.answer}</p><small>{answer.uncertainty}</small><EvidenceLinks items={answer.evidence}/></div>}
          <h3>Evidence timeline</h3><DataTable rows={item.timeline??[]} columns={[{key:"timestamp",label:"Time (UTC)",kind:"date"},{key:"category",label:"Event"},{key:"asset",label:"Asset"}]}/>
          <h3>Related alerts</h3><EvidenceLinks items={(item.alerts??[]).map(alert=>({id:(alert as Row).id,type:"alert"}))}/>
          {user?.role!=="viewer"&&item.status!=="resolved"&&<CaseLinks id={id} alerts={(item.alerts??[]) as Row[]} onUpdate={()=>{void query.refetch();onUpdate?.();}}/>}
          <h3>Investigation notes</h3>{item.notes?.length ? <div className="notes">{item.notes.map(n=><p key={n.id}><b>{format(n.author)}</b> <small>{date(n.created)}</small><br/>{format(n.text)}</p>)}</div>:<p className="muted">No notes yet.</p>}</>}
        {user?.role!=="viewer"&&<form key={id+String(item.status)} className="form" onSubmit={e=>{
          e.preventDefault();const data=Object.fromEntries(new FormData(e.currentTarget));void action(async()=>{
          await post("/"+kind+"/"+id,{...data,assignee:data.assignee||null}, "PATCH");await query.refetch();onUpdate?.();});
        }}><h3>Update investigation</h3><label>Status<select name="status" aria-label="Status" defaultValue={String(item.status)}>{selectOptions(alert?["new","acknowledged","investigating","resolved","false_positive"]:["open","investigating","resolved"])}</select></label>
        <label>Assigned analyst<input name="assignee" type="email" defaultValue={String(item.assignee??"")} placeholder="analyst@organization.com"/></label>
        <label>{alert?"Investigation note":"Add note"}<textarea name="note" maxLength={5000} defaultValue={alert?String(item.note??""):""}/></label><button className="button primary" disabled={busy}>Save changes</button></form>}
      </>}
    </>}
  </Modal>;
}
