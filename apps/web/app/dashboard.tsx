"use client";
import Link from "next/link";
import {useMemo, useState} from "react";
import {Activity, ArrowUpRight, ChartNoAxesCombined, ChevronDown, Clock3, Database, Download, Gauge, Maximize2, Pause, Play, Radio, ShieldAlert, Siren} from "lucide-react";
import type {EChartsOption} from "echarts";
import {date, format, useData, type Row, type SeriesDatum} from "./client";
import {Badge, DataTable, Empty, ErrorText, Loading, Modal, Panel, StatGrid} from "./components";
import {axisText, bars, Chart, grid, severityColors, tooltip} from "./charts";

type Timeline = {slot: string; events: number; threats: number; auth_failures: number; bytes: number; anomalies: number};
type Overview = {metrics: Record<string, number | null>; timeline: Timeline[]; severity: SeriesDatum[];
  categories: SeriesDatum[]; origins: SeriesDatum[]; affected: SeriesDatum[]; rules: SeriesDatum[]; resolution: SeriesDatum[]; recent_alerts: Row[]; updated: string};
const formatSlot = (slot: string) => slot.length === 10 ? slot.slice(5) : slot.length === 13 ? slot.slice(11) + ":00" : slot.slice(11, 16);
const channels = [["events", "Events"], ["threats", "Flagged activity"], ["bytes", "Traffic volume"], ["auth_failures", "Authentication failures"], ["anomalies", "Anomalies"]] as const;
const periodLabel: Record<string,string> = {"1": "last hour", "24": "last 24 hours", "168": "last 7 days", "720": "last 30 days", "0": "all time"};

function change(current: number | null, previous: number | null, hours: string) {
  if (!previous) return "No prior activity";
  const percent = ((Number(current) - previous) / previous * 100).toFixed(1);
  return (Number(percent) > 0 ? "+" : "") + percent + "% vs previous period";
}

export function Dashboard({connection}: {connection: boolean}) {
  const [hours, setHours] = useState("24");
  const [source, setSource] = useState("");
  const [severity, setSeverity] = useState("");
  const [paused, setPaused] = useState(false);
  const [frequency, setFrequency] = useState("5000");
  const [channel, setChannel] = useState<(typeof channels)[number][0]>("events");
  const [expanded, setExpanded] = useState(false);
  const sources = useData<Row[]>("/sources", 12000);
  const query = new URLSearchParams({hours, ...(source ? {source} : {}), ...(severity ? {severity} : {})});
  const result = useData<Overview>("/analytics/overview?" + query.toString(), paused || frequency === "0" ? false : Number(frequency));
  const data = result.data;
  const line = useMemo<EChartsOption>(() => {
    const timeline = data?.timeline ?? [];
    const primary = channel === "events" ? "#51dce6" : "#ac92fa";
    return {grid:{...grid, top:16, right:22, bottom:40}, tooltip:{...tooltip, trigger:"axis"},
      xAxis:{type:"category", boundaryGap:false, data:timeline.map(item => formatSlot(item.slot)), axisLabel:{color:axisText, hideOverlap:true, margin:12},
        axisLine:{lineStyle:{color:"#2a3b53"}}, axisTick:{show:false}},
      yAxis:{type:"value", axisLabel:{color:axisText}, splitLine:{lineStyle:{color:"rgba(115,141,173,.20)",type:"dashed"}}},
      dataZoom:expanded ? [{type:"inside"},{type:"slider",bottom:4,height:15}] : [],
      series:[{name:channels.find(([id])=>id===channel)?.[1],type:"line",data:timeline.map(item => item[channel]),smooth:.25,showSymbol:false,
        itemStyle:{color:primary},lineStyle:{width:2.5}, areaStyle:{color:{type:"linear",x:0,y:0,x2:0,y2:1,colorStops:[{offset:0,color:primary+"50"},{offset:1,color:primary+"03"}]}},
        emphasis:{focus:"series"}}, ...(channel === "events" ? [{name:"Flagged events", type:"line" as const,
        data:timeline.map(item=>item.threats), smooth:.3, showSymbol:false,itemStyle:{color:"#a990f0"},lineStyle:{width:1.6},areaStyle:{opacity:.08}}] : [])]};
  }, [data?.timeline, channel, expanded]);
  const donut = useMemo<EChartsOption>(() => ({tooltip:{...tooltip, trigger:"item"}, series:[{type:"pie",radius:["67%","83%"],center:["50%","50%"],
    startAngle:105,padAngle:3,label:{show:false},itemStyle:{borderRadius:4},data:(data?.severity??[]).map(d=>({name:d.name,value:d.value,itemStyle:{color:severityColors[d.name]}}))}]}), [data?.severity]);
  const severityTotal = (data?.severity ?? []).reduce((a,b) => a+b.value,0);
  const m = data?.metrics;
  const exportOverview = () => {
    if (!data) return;
    const url = URL.createObjectURL(new Blob([JSON.stringify({filters: Object.fromEntries(query), ...data}, null, 2)], {type:"application/json"}));
    const anchor = document.createElement("a");
    anchor.href = url; anchor.download = "threatlens-overview.json"; anchor.click(); setTimeout(() => URL.revokeObjectURL(url), 2000);
  };
  return <>
    <div className="hero"><div><div className="eyebrow"><i/> SECURITY OPERATIONS</div><h1>Security overview</h1><p>Monitor activity, prioritize findings and investigate with evidence.</p></div>
      <div className="hero-actions"><label className="compact"><Clock3 size={15}/><select aria-label="Date range" value={hours} onChange={e=>setHours(e.target.value)}><option value="1">Last hour</option><option value="24">Last 24 hours</option><option value="168">Last 7 days</option><option value="720">Last 30 days</option><option value="0">All activity</option></select></label>
      <button className="button primary" disabled={!data} onClick={exportOverview}><Download size={15}/> Export</button></div></div>
    <div className="overview-toolbar"><div className="filters"><select aria-label="Data source" value={source} onChange={e=>setSource(e.target.value)}><option value="">All sources</option>{sources.data?.map(s=><option key={s.id} value={s.id}>{format(s.name)}</option>)}</select>
      <select aria-label="Severity filter" value={severity} onChange={e=>setSeverity(e.target.value)}><option value="">All severities</option>{Object.keys(severityColors).map(s=><option key={s} value={s}>{format(s)}</option>)}</select></div>
      <div className="toolbar-end"><span className={"live-pill " + (paused ? "paused" : "")}><i/>{paused ? "Paused" : connection ? "Live stream" : "Polling"}</span>
        <span className="last-updated">Updated {date(data?.updated, true)} UTC</span><select aria-label="Auto refresh" value={frequency} onChange={e=>setFrequency(e.target.value)}><option value="5000">5 sec</option><option value="15000">15 sec</option><option value="0">Manual</option></select>
        <button className="button icon-btn" aria-label={paused ? "Resume updates" : "Pause updates"} onClick={()=>{setPaused(!paused); if(paused) void result.refetch();}}>{paused ? <Play size={15}/> : <Pause size={15}/>}</button></div></div>
    <ErrorText error={result.error}/>{result.isPending && <Loading/>}
    {m && <StatGrid items={[
      {label:"Security events",value:m.events,icon:<Activity size={18}/>,hint: hours==="0" ? "All stored activity" : change(m.events,m.previous_events,hours),tone:"cyan"},
      {label:"Flagged events",value:m.threats,icon:<ShieldAlert size={18}/>,hint:hours==="0" ? "All stored findings" : change(m.threats,m.previous_threats,hours),tone:"violet"},
      {label:"Critical alerts",value:m.critical_alerts,icon:<Siren size={18}/>,hint:"Linked to visible events",tone:"red"},
      {label:"Active incidents",value:m.active_incidents,icon:<Radio size={18}/>,hint:format(m.resolved_incidents)+" resolved in scope",tone:"amber"},
    ]}/>}
    {data && <><div className="overview-visuals">
      <Panel title="Security activity" subtitle={"Stored event volume · "+periodLabel[hours]+" · UTC"} action={<button className="quiet icon-btn" onClick={()=>setExpanded(true)} aria-label="Expand activity chart"><Maximize2 size={15}/></button>}>
        <div className="chart-controls"><div className="segmented">{channels.map(([id,label])=><button type="button" key={id} aria-pressed={id===channel} onClick={()=>setChannel(id)}>{label}</button>)}</div></div>
        {data.timeline.length ? <Chart option={line} label="Security activity over time" height={239}/> : <Empty text="No events in this period. Change the time range or add a data source."/>}
      </Panel>
      <Panel title="Alert severity" subtitle="Distribution of linked alerts" action={<Link className="quiet icon-btn" href="/alerts" aria-label="Open alerts"><ArrowUpRight size={17}/></Link>}>
        {severityTotal ? <><div className="severity-chart"><Chart option={donut} label="Alert severity distribution" height={165} onSelect={setSeverity}/><div className="ring-center"><strong>{format(severityTotal)}</strong><span>Total alerts</span></div></div>
          <div className="severity-list">{data.severity.map(item=><button key={item.name} className="severity-row" onClick={()=>setSeverity(severity===item.name?"":item.name)}><span><i style={{background:severityColors[item.name]}}/>{format(item.name)}</span><b>{format(item.value)}</b></button>)}</div></> : <Empty text="No linked alerts for these filters."/>}
      </Panel>
    </div>
    <Panel title="Recent alerts" subtitle="Latest findings with stored evidence" action={<Link href="/alerts" className="button subtle">All alerts <ArrowUpRight size={14}/></Link>}>
      <DataTable rows={data.recent_alerts} onSelect={row=>window.location.assign("/alerts?record="+encodeURIComponent(row.id))} columns={[{key:"title",label:"Finding"},{key:"severity",label:"Severity",kind:"badge"},{key:"status",label:"Status",kind:"badge"},{key:"risk",label:"Risk"},{key:"created",label:"Detected (UTC)",kind:"date"}]}/>
    </Panel>
    <div className="overview-visuals foot">
      <Panel title="Most affected assets">{data.affected.length ? <Chart label="Flagged events by asset" option={bars(data.affected)} height={225}/> : <Empty/>}</Panel>
      <Panel title="Detection rules">{data.rules.length ? <Chart label="Alerts by detection rule" option={bars(data.rules,"#ab92f2")} height={225}/> : <Empty/>}</Panel>
    </div>
    <div className="overview-visuals foot">
      <Panel title="Flagged source addresses">{data.origins.length ? <Chart label="Flagged source addresses" option={bars(data.origins)} height={225}/> : <Empty/>}</Panel>
      <Panel title="Threat categories">{data.categories.length ? <Chart label="Threat categories" option={bars(data.categories,"#ab92f2")} height={225}/> : <Empty/>}</Panel>
      <Panel title="Incident resolutions">{data.resolution.length ? <Chart label="Incident resolutions by UTC date" option={bars(data.resolution)} height={225}/> : <Empty text="No resolved incidents linked to this scope."/>}</Panel>
    </div>
    <StatGrid items={[
      {label:"Events per second",value:m?.events_per_second,icon:<Gauge size={16}/>,hint:"Events ÷ window length"},
      {label:"Observed sources",value:m?.sources,icon:<Database size={16}/>,hint:"With events in scope"},
      {label:"Monitored assets",value:m?.assets,icon:<ChartNoAxesCombined size={16}/>,hint:"Registered workspace assets"},
      {label:"Data quality",value:m?.quality == null ? null : format(m.quality)+"%",icon:<ShieldAlert size={16}/>,hint:"Validated share of finished records"},
      {label:"Detection latency",value:m?.latency_seconds,icon:<Clock3 size={16}/>,hint:"Average seconds from receipt to processing"},
      {label:"Time to acknowledge",value:m?.ack_seconds,icon:<Clock3 size={16}/>,hint:"Mean seconds for acknowledged alerts"},
      {label:"Time to resolve",value:m?.resolve_seconds,icon:<Clock3 size={16}/>,hint:"Mean seconds for resolved incidents"},
      {label:"Resolved incidents",value:m?.resolved_incidents,icon:<Badge value="resolved"/>,hint:"Linked to visible evidence"},
    ]}/>
    {expanded && <Modal title="Security activity" close={()=>setExpanded(false)}><Chart option={line} label="Expanded security activity" height={460}/></Modal>}</>}
  </>;
}
