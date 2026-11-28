"use client";
import {useState} from "react";
import {Download, FlaskConical, Plus, Send, Sparkles} from "lucide-react";
import {date, format, post, useData, type RecordData, type Row, type User} from "./client";
import {Badge, DataTable, Empty, ErrorText, JsonView, Loading, Modal, Panel, StatGrid, type Column} from "./components";
import {Cases, EvidenceLinks, Explorer} from "./investigation";
import {Analytics, Geography, Laboratory, Quality} from "./research";
import {Sources} from "./sources";

type Field = {key:string; label:string; type?:string; initial?:string|number|boolean; options?:string[]; min?:number; max?:number; optional?:boolean};
type Config = {endpoint:string; title:string; columns:Column[]; fields?:Field[]; editable?:boolean; level?:"admin"|"analyst"; refresh?:number};

const rules: Config = {endpoint:"/rules",title:"Rule library",editable:true,level:"admin",
  columns:[{key:"name",label:"Rule"},{key:"category",label:"Category"},{key:"field",label:"Signal"},{key:"threshold",label:"Threshold"},{key:"severity",label:"Severity",kind:"badge"},{key:"version",label:"Version"},{key:"enabled",label:"Enabled"},{key:"alerts",label:"Alerts"},{key:"false_positives",label:"False positives"}],
  fields:[{key:"name",label:"Rule name"},{key:"category",label:"Event category",options:["network_flow","auth_failure","auth_success","dns","outbound","suricata_alert"]},
    {key:"field",label:"Signal",options:["count","bytes"]},{key:"threshold",label:"Threshold",type:"number",initial:5,min:1,max:2147483647},
    {key:"window",label:"Event-time window (seconds)",type:"number",initial:120,min:1,max:86400},{key:"severity",label:"Severity",initial:"medium",options:["informational","low","medium","high","critical"]},
    {key:"enabled",label:"Rule enabled",type:"checkbox",initial:true}]};
const assets: Config = {endpoint:"/assets",title:"Asset inventory",editable:true,level:"analyst",
  columns:[{key:"name",label:"Asset"},{key:"kind",label:"Type"},{key:"identifier",label:"Identifier",kind:"mono"},{key:"status",label:"Monitoring",kind:"badge"},{key:"risk",label:"Peak risk"},{key:"incidents",label:"Active incidents"},{key:"last_seen",label:"Last observed",kind:"date"}],
  fields:[{key:"name",label:"Asset name"},{key:"kind",label:"Asset type",initial:"Service"},{key:"identifier",label:"Authorized identifier",optional:true},{key:"os",label:"Operating system",initial:"Unknown"},
    {key:"importance",label:"Business importance",type:"number",initial:2,min:1,max:5},{key:"status",label:"Monitoring status",options:["active","paused"]}]};
const intelligence: Config = {endpoint:"/indicators",title:"Trusted indicators",level:"admin",
  columns:[{key:"kind",label:"Kind"},{key:"value",label:"Indicator",kind:"mono"},{key:"attribution",label:"Source"},{key:"confidence",label:"Confidence"},{key:"expires",label:"Expires (UTC)",kind:"date"}],
  fields:[{key:"kind",label:"Indicator kind",options:["ip","domain","hash"]},{key:"value",label:"Indicator value"},{key:"attribution",label:"Feed or source"},
    {key:"confidence",label:"Confidence",type:"number",initial:50,min:0,max:100},{key:"expires",label:"Expiration (local time)",type:"datetime-local"}]};
const audit: Config = {endpoint:"/audit",title:"Workspace activity",refresh:12000,
  columns:[{key:"created",label:"Time (UTC)",kind:"date"},{key:"actor",label:"Actor"},{key:"action",label:"Action"},{key:"target",label:"Record",kind:"mono"}]};
const members: Config = {endpoint:"/members",title:"Workspace members",level:"admin",
  columns:[{key:"email",label:"Email"},{key:"role",label:"Role",kind:"badge"}],
  fields:[{key:"email",label:"Email",type:"email"},{key:"password",label:"Temporary password",type:"password",min:12,max:128},{key:"role",label:"Role",options:["analyst","viewer"]}]};

export function FormFields({fields,record}: {fields:Field[];record?:RecordData}) {
  return <>{fields.map(field=>{
    const initial=record?.[field.key] ?? field.initial;
    if(field.type==="checkbox")return <label className="inline-label" key={field.key}><input name={field.key} type="checkbox" defaultChecked={Boolean(initial)}/>{field.label}</label>;
    return <label key={field.key}>{field.label}{field.options?<select name={field.key} defaultValue={String(initial??field.options[0])}>{field.options.map(option=><option key={option} value={option}>{format(option)}</option>)}</select>:
      <input name={field.key} type={field.type??"text"} defaultValue={String(initial??"")} required={!field.optional} min={field.type==="number"?field.min:undefined} max={field.type==="number"?field.max:undefined} minLength={field.type==="password"?field.min:undefined} maxLength={field.type==="password"?field.max:undefined}/>}</label>;
  })}</>;
}
function serialize(e:HTMLFormElement,fields:Field[]) {
  const form=new FormData(e);
  return Object.fromEntries(fields.map(field=>{const value=form.get(field.key);
    return [field.key,field.type==="checkbox"? value==="on" : field.type==="number"?Number(value):field.type==="datetime-local"?new Date(String(value)).toISOString():value];
  }));
}

function Collection({config,user}: {config:Config;user:User}) {
  const q=useData<Row[]>(config.endpoint,config.refresh);
  const [modal,setModal]=useState<Row | "new" | null>(null);
  const [error,setError]=useState<unknown>(null);
  const [testing,setTesting]=useState<RecordData|null>(null);
  const [busy,setBusy]=useState(false);
  const canEdit=Boolean(config.fields&&(config.level==="admin"?user.role==="admin":user.role!=="viewer"));
  const fields=config.fields??[];
  function open(row:Row|"new"){setError(null);setTesting(null);setModal(row);}
  async function save(event:React.FormEvent<HTMLFormElement>){
    event.preventDefault();setError(null);setBusy(true);
    try{
      const body=serialize(event.currentTarget,fields);
      if(modal==="new")await post(config.endpoint,body);
      else if(modal)await post(config.endpoint+"/"+modal.id,body,"PATCH");
      setModal(null);await q.refetch();
    }catch(error){setError(error);}finally{setBusy(false);}
  }
  return <><Panel title={config.title} action={canEdit&&<button className="button primary" onClick={()=>open("new")}><Plus size={16}/> Add {config.endpoint==="/rules"?"rule":config.endpoint==="/assets"?"asset":config.endpoint==="/members"?"member":"indicator"}</button>}>
    <ErrorText error={q.error}/>{q.isPending?<Loading/>:<DataTable rows={q.data??[]} columns={config.columns} onSelect={config.editable?open:undefined}/>}</Panel>
    {modal&&<Modal title={modal==="new"?"Add record":format(modal.name)} close={()=>setModal(null)} drawer>
      <ErrorText error={error}/>
      {config.editable&&modal!=="new"&&config.endpoint==="/rules"&&<div className="actions"><button className="button" disabled={busy} onClick={()=>{
        setError(null);setBusy(true);void post<RecordData>("/rules/"+modal.id+"/test").then(setTesting).catch(setError).finally(()=>setBusy(false));
      }}><FlaskConical size={16}/> Test against stored events</button></div>}
      {testing&&<div className="answer">{format(testing.scanned)} events scanned · {Array.isArray(testing.matches)?testing.matches.length:0} matches.<EvidenceLinks items={Array.isArray(testing.matches)?testing.matches.slice(0,8).map(id=>({id:String(id),type:"event"})):[]}/></div>}
      {modal!=="new"&&config.endpoint==="/assets"&&<AssetEvents id={modal.id}/>}
      {canEdit?<form className="form" onSubmit={save}><FormFields fields={fields} record={modal==="new"?undefined:modal}/><button disabled={busy} className="button primary">Save changes</button></form>:<JsonView data={modal}/>}
    </Modal>}
  </>;
}

function AssetEvents({id}: {id:string}) {
  const q=useData<{recent_events:Row[]}>("/assets/"+id);
  return <><h3>Recent activity</h3><ErrorText error={q.error}/><EvidenceLinks items={(q.data?.recent_events.slice(0,6)??[]).map(event=>({id:event.id,type:"event"}))}/></>;
}

function Settings({user}: {user:User}) {
  const preference=useData<{theme:string}>("/preferences");
  const [error,setError]=useState<unknown>(null);
  return <>
    <Panel title="Profile"><dl className="details padded"><div><dt>Workspace</dt><dd>{user.name}</dd></div><div><dt>Email</dt><dd>{user.email}</dd></div><div><dt>Role</dt><dd><Badge value={user.role}/></dd></div></dl></Panel>
    <Panel title="Appearance"><div className="padded"><label className="field-inline">Theme <select value={preference.data?.theme??"dark"} onChange={e=>{
      const theme=e.target.value;void post("/preferences",{theme},"PATCH").then(()=>{document.documentElement.dataset.theme=theme;return preference.refetch();}).catch(setError);
    }}><option value="dark">Dark</option><option value="light">Light</option></select></label><ErrorText error={preference.error||error}/></div></Panel>
    {!user.public_demo&&<NotificationSettings/>}
    {user.role==="admin"&&!user.public_demo&&<Collection config={members} user={user}/>}
  </>;
}
type NotificationPreference={in_app:boolean;email:boolean;minimum_severity:string;email_available:boolean};
function NotificationSettings() {
  const q=useData<NotificationPreference>("/notification-preferences");
  const [error,setError]=useState<unknown>(null);
  const [saved,setSaved]=useState(false);
  const [busy,setBusy]=useState(false);
  return <Panel title="Notification preferences" subtitle="Choose how you receive new notifications in this workspace.">
    {q.isPending&&<Loading/>}
    {q.data&&<form className="form padded form-row" onSubmit={async event=>{
      event.preventDefault();
      const form=new FormData(event.currentTarget);
      setBusy(true);setSaved(false);setError(null);
      try {
        await post("/notification-preferences",{in_app:form.has("in_app"),email:form.has("email"),
          minimum_severity:form.get("minimum_severity")},"PUT");
        await q.refetch();
        setSaved(true);
      } catch (failure) {setError(failure);} finally {setBusy(false);}
    }}>
      <label>Minimum severity<select name="minimum_severity" defaultValue={q.data.minimum_severity}>
        {["informational","low","medium","high","critical"].map(level=><option key={level} value={level}>{format(level)}</option>)}
      </select></label>
      <label><input type="checkbox" name="in_app" defaultChecked={q.data.in_app}/> In-app notifications</label>
      <label><input type="checkbox" name="email" defaultChecked={q.data.email&&q.data.email_available} disabled={!q.data.email_available}/> Email notifications</label>
      <button className="button primary" disabled={busy}>Save notification preferences</button>
      {saved&&<span role="status">Preferences saved</span>}
    </form>}
    <ErrorText error={q.error||error}/>
  </Panel>;
}
function Health({connection}: {connection:boolean}) {
  const q=useData<{status:string;database:string;stream:string;updated:string;jobs:Row[]}>("/system/status",5000);
  return <><ErrorText error={q.error}/>{q.isPending&&<Loading/>}{q.data&&<>
    <StatGrid items={[{label:"API",value:q.data.status},{label:"Database",value:q.data.database},{label:"Processing queue",value:q.data.stream},{label:"Event stream",value:connection?"Connected":"Polling"}]}/>
    <Panel title="Recent processing jobs" subtitle={"Last checked "+date(q.data.updated)+" UTC"}><DataTable rows={q.data.jobs} columns={[{key:"created",label:"Started",kind:"date"},{key:"submitted",label:"Submitted"},{key:"accepted",label:"Stored"},{key:"rejected",label:"Rejected"},{key:"duplicates",label:"Duplicate"},{key:"errors",label:"Errors"},{key:"id",label:"Job ID",kind:"mono"}]}/></Panel></>}</>;
}
function ReportSchedules() {
  const q=useData<Row[]>("/report-schedules");
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState<unknown>(null);
  return <Panel title="Scheduled reports" subtitle="Daily or weekly reports appear in the library after generation.">
    <form className="form padded form-row" onSubmit={async event=>{
      event.preventDefault();
      const form=new FormData(event.currentTarget);
      setBusy(true);setError(null);
      try {
        await post("/report-schedules",{kind:form.get("kind"),format:form.get("format"),interval_hours:Number(form.get("interval_hours"))});
        await q.refetch();
      } catch (failure) {setError(failure);} finally {setBusy(false);}
    }}>
      <label>Report type<select name="kind"><option value="security">Security summary</option><option value="quality">Data quality</option><option value="assets">Asset inventory</option><option value="models">Model performance</option></select></label>
      <label>Frequency<select name="interval_hours"><option value="24">Daily</option><option value="168">Weekly</option></select></label>
      <label>Format<select name="format"><option value="pdf">PDF</option><option value="csv">CSV</option><option value="xlsx">Excel</option><option value="json">JSON</option></select></label>
      <button className="button primary" disabled={busy}>Schedule report</button>
    </form>
    <ErrorText error={q.error||error}/>
    {Boolean(q.data?.length)&&<div className="report-list">{q.data?.map(item=><div key={item.id}>
      <span><strong>{format(item.kind)} · {item.interval_hours===24?"daily":"weekly"}</strong><small>Next run {date(item.run_at)} UTC</small></span>
      <button className="button" onClick={()=>void post("/report-schedules/"+item.id,undefined,"DELETE").then(()=>q.refetch()).catch(setError)}>Remove schedule</button>
    </div>)}</div>}
  </Panel>;
}
function Reports({user}: {user:User}) {
  const q=useData<Row[]>("/reports");
  const incidents=useData<Row[]>("/incidents");
  const [kind,setKind]=useState("security");
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState<unknown>(null);
  return <>
    <Panel title="Generate a report" subtitle="Reports capture a snapshot of the workspace at generation time."><form className="form padded form-row" onSubmit={e=>{
      e.preventDefault();const data=new FormData(e.currentTarget);setBusy(true);setError(null);
      void post("/reports",{kind,format:data.get("format"),hours:Number(data.get("hours")),...(kind==="incident"?{incident:data.get("incident")}:{})}).then(()=>q.refetch()).catch(setError).finally(()=>setBusy(false));
    }}><label>Report type<select value={kind} onChange={e=>setKind(e.target.value)}><option value="security">Security summary</option><option value="incident">Incident investigation</option><option value="quality">Data quality</option><option value="models">Model performance</option><option value="assets">Asset inventory</option></select></label>
      {kind==="incident"&&<label>Incident<select name="incident" required><option value="">Choose incident</option>{incidents.data?.map(item=><option key={item.id} value={item.id}>{format(item.title)} · {item.id.slice(0,6)}</option>)}</select></label>}
      <label>Period<select name="hours"><option value="24">Daily</option><option value="168">Weekly</option><option value="720">Monthly</option><option value="0">All activity</option></select></label>
      <label>Format<select name="format"><option value="pdf">PDF</option><option value="csv">CSV</option><option value="xlsx">Excel</option><option value="json">JSON</option></select></label><button className="button primary" disabled={busy}>{busy?"Generating…":"Generate report"}</button></form><ErrorText error={error||q.error}/></Panel>
    <Panel title="Report library">{q.isPending?<Loading/>:q.data?.length?<div className="report-list">{q.data.map(item=><div key={item.id}><span><strong>{format(item.kind)} report</strong><small>{date(item.created)} UTC · {String(item.format).toUpperCase()}</small></span><a className="button" href={"/api/v1/reports/"+item.id+"/download"}><Download size={15}/> Download</a></div>)}</div>:<Empty text="Generate a report to see it here."/>}</Panel>
    {user.role==="admin"&&!user.public_demo&&<ReportSchedules/>}
  </>;
}
const questions=[["summary","Summarize security activity"],["critical","How many critical alerts were detected?"],["assets","Which assets were flagged most often?"],["rules","Which rules generated the most findings?"],["quality","How healthy is our ingestion?"],["incident","Summarize an incident"]];
type Answer = {answer:string;evidence:{type:string;id:string}[];method:string;uncertainty:string;provider_commentary?:{provider:string;text:string}};
function Analyst() {
  const q=useData<(Row&{result:Answer})[]>("/ai/history");
  const incidents=useData<Row[]>("/incidents");
  const [intent,setIntent]=useState("summary");
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState<unknown>(null);
  return <div className="analyst-grid"><Panel title="Ask the security analyst" subtitle="Choose a question to query stored evidence.">
    <form className="form padded" onSubmit={e=>{
      e.preventDefault();const data=new FormData(e.currentTarget);setBusy(true);setError(null);
      void post("/ai/chat",{intent,hours:Number(data.get("hours")),...(intent==="incident"?{incident:data.get("incident")}:{})}).then(()=>q.refetch()).catch(setError).finally(()=>setBusy(false));
    }}><div className="question-list">{questions.map(([key,label])=><button className="button" type="button" key={key} aria-pressed={key===intent} onClick={()=>setIntent(key)}><Sparkles size={15}/>{label}</button>)}</div>
      {intent==="incident"?<label>Incident<select name="incident" required><option value="">Select an investigation</option>{incidents.data?.map(row=><option key={row.id} value={row.id}>{format(row.title)} · {row.id.slice(0,6)}</option>)}</select></label>:<label>Time period<select name="hours"><option value="24">Last 24 hours</option><option value="168">Last 7 days</option><option value="0">All time</option></select></label>}
      <button className="button primary" disabled={busy}><Send size={15}/>{busy?"Reviewing evidence…":"Ask analyst"}</button><ErrorText error={error}/></form>
    </Panel><Panel title="Investigation history" subtitle="Citations point to records in this workspace.">
      <ErrorText error={q.error}/>{q.isPending?<Loading/>:q.data?.length?<div className="notice-list">{q.data.map(item=><article key={item.id}><div><Badge value={item.result.method}/><small>{date(item.created)} UTC</small></div>
        <h3>{questions.find(([key])=>key===item.intent)?.[1]}</h3><p>{item.result.answer}</p>{item.result.provider_commentary&&<div className="answer"><small>{format(item.result.provider_commentary.provider)} · Advisory interpretation</small><p>{item.result.provider_commentary.text}</p></div>}<small>{item.result.uncertainty}</small><EvidenceLinks items={item.result.evidence}/></article>)}</div>:<Empty text="Ask a question to start investigating."/>}
    </Panel></div>;
}

export function Section({id,user,connection}: {id:string;user:User;connection:boolean}) {
  switch(id){
    case "live":case "events":return <Explorer live={id==="live"} connected={connection}/>;
    case "alerts":case "incidents":return <Cases kind={id} user={user}/>;
    case "assets":return <Collection config={assets} user={user}/>;
    case "rules":return <Collection config={rules} user={user}/>;
    case "intelligence":return <Collection config={intelligence} user={user}/>;
    case "audit":return user.role==="admin"?<Collection config={audit} user={user}/>:<Empty text="Administrator access required."/>;
    case "map":return <Geography/>;
    case "analytics":return <Analytics/>;
    case "quality":return <Quality/>;
    case "models":return <Laboratory/>;
    case "reports":return <Reports user={user}/>;
    case "analyst":return <Analyst/>;
    case "sources":return <Sources user={user}/>;
    case "system-health":return <Health connection={connection}/>;
    case "settings":return <Settings user={user}/>;
    default:return null;
  }
}
