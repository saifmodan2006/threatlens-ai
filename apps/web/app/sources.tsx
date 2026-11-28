"use client";
import {useState} from "react";
import {FileUp, Play, Radio, Square, Pause} from "lucide-react";
import {format,post,useData,type Row,type User} from "./client";
import {Badge,DataTable,Empty,ErrorText,Loading,Panel} from "./components";

export function Sources({user}: {user:User}) {
  const q=useData<(Row&{quality:{submitted:number;rejected:number;score:number;pending:number}})[]>("/sources",6000);
  const sessions=useData<Row[]>("/replay",3000);
  const [error,setError]=useState<unknown>(null);
  const [notice,setNotice]=useState("");
  const [busy,setBusy]=useState(false);
  async function action(task:()=>Promise<string>) {
    setError(null);setNotice("");setBusy(true);
    try{setNotice(await task());await Promise.all([q.refetch(),sessions.refetch()]);}catch(error){setError(error);}finally{setBusy(false);}
  }
  return <>
    <ErrorText error={error||q.error||sessions.error}/>{notice&&<p role="status" className="confirmation">{notice}</p>}
    {user.role!=="viewer"&&<div className="overview-visuals foot">
      <Panel title="Upload telemetry" subtitle="CSV, JSON or JSON Lines, up to 1,000 records or 5 MiB.">
        <form className="form padded" onSubmit={e=>{
          e.preventDefault();const form=new FormData(e.currentTarget);const body=new FormData();
          body.append("file",form.get("file") as File);const params=new URLSearchParams({name:String(form.get("name")),mode:String(form.get("mode"))});
          void action(async()=>{const result=await post<Row>("/sources/upload?"+params,body);return format(result.submitted)+" submitted · "+format(result.rejected)+" rejected during validation.";});
        }}><label>Source name<input name="name" defaultValue="Authorized upload" required maxLength={100}/></label>
          <label>Data mode<select name="mode"><option value="live">Authorized telemetry</option><option value="replay">Historical data</option><option value="synthetic">Synthetic</option></select></label>
          <label>Telemetry file<input name="file" type="file" accept=".csv,.json,.jsonl,.ndjson" required/></label>
          <button className="button primary" disabled={busy}><FileUp size={16}/> Upload records</button>
        </form>
      </Panel>
      <Panel title="Start replay" subtitle="Stream synthetic records or an authorized JSON dataset at a controlled rate.">
        <form className="form padded" onSubmit={e=>{
          e.preventDefault();const form=new FormData(e.currentTarget);const file=form.get("file") as File;
          void action(async()=>{
            if(!file.size&&!user.demo_enabled&&!user.email.startsWith("demo-"))throw new Error("Select an authorized JSON dataset.");
            if(file.size>5*1024*1024)throw new Error("Replay files are limited to 5 MiB.");
            const records=file.size?JSON.parse(await file.text()):undefined;
            const row=await post<Row>("/replay/start",{source:form.get("source"),speed:Number(form.get("speed")),records});
            return "Replay queued · "+format(row.size)+" records.";
          });
        }}><label>Replay source<input name="source" defaultValue={user.demo_enabled||user.email.startsWith("demo-")?"Synthetic replay":"Historical replay"} required maxLength={100}/></label>
          <label>Records per second<input name="speed" type="number" min={1} max={150} defaultValue={30} required/></label>
          <label>Historical JSON file<input name="file" type="file" accept=".json"/></label>
          <button className="button primary" disabled={busy}><Play size={16}/> Start replay</button>
        </form>
      </Panel></div>}
    <Panel title="Configured sources">{q.isPending?<Loading/>:<DataTable rows={(q.data??[]).map(row=>({...row,...row.quality}))} columns={[{key:"name",label:"Source"},{key:"mode",label:"Data mode",kind:"badge"},{key:"submitted",label:"Submitted"},{key:"accepted",label:"Stored"},{key:"rejected",label:"Rejected"},{key:"pending",label:"Pending"},{key:"score",label:"Quality %"}]}/>}</Panel>
    <Panel title="Replay sessions" subtitle="Progress measures queued records. Stored counts are shown above." action={<Radio size={17}/>}>
      {sessions.isPending?<Loading/>:sessions.data?.length?<div className="report-list">{sessions.data.map(item=><div key={item.id}>
        <span><strong>{format(item.source)} <Badge value={item.state}/></strong><small>{format(item.cursor)} / {format(item.size)} queued</small></span>
        <div className="actions">{user.role!=="viewer"&&["running","paused"].includes(String(item.state))&&
          <>{(item.state==="running"?["pause","stop"]:["resume","stop"]).map(a=><button className="button" key={a} disabled={busy} onClick={()=>void action(async()=>{
            await post("/replay/"+a,{id:item.id});return "Replay "+(a==="stop"?"stopped":a==="pause"?"paused":"resumed")+".";
          })}>{a==="stop"?<Square size={14}/>:a==="pause"?<Pause size={14}/>:<Play size={14}/>} {format(a[0].toUpperCase()+a.slice(1))}</button>)}</>}</div>
      </div>)}</div>:<Empty text="Start a replay to see its progress here."/>}
    </Panel>
  </>;
}
