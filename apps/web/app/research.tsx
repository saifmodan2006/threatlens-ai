"use client";
import {useEffect,useMemo,useRef,useState} from "react";
import type {EChartsOption} from "echarts";
import {feature} from "topojson-client";
import type {GeometryCollection,Topology} from "topojson-specification";
import world from "world-atlas/countries-110m.json";
import {format,useData,type RecordData,type Row,type SeriesDatum} from "./client";
import {axisText,bars,Chart,grid,tooltip} from "./charts";
import {DataTable,Empty,ErrorText,JsonView,Loading,Modal,Panel,StatGrid} from "./components";

type Distribution = Record<string,number> & {histogram:SeriesDatum[]};
type Statistics = {sample:number;summary:Record<string,Distribution>;correlations:{x:string;y:string;value:number|null}[];protocols:SeriesDatum[];categories:SeriesDatum[]};
const features=["bytes","packets","duration","risk"];
export function Analytics() {
  const [hours,setHours]=useState("24");
  const [variable,setVariable]=useState("bytes");
  const q=useData<Statistics>("/analytics/distributions?hours="+hours);
  const series=q.data?.summary[variable];
  const histogram=useMemo(()=>bars(series?.histogram??[]),[series]);
  const heatmap=useMemo<EChartsOption>(()=>({grid,tooltip,xAxis:{type:"category",data:features,axisLabel:{color:axisText}},yAxis:{type:"category",data:features,axisLabel:{color:axisText}},
    visualMap:{show:false,min:-1,max:1,inRange:{color:["#a779e4","#18273e","#43c8d5"]}},
    series:[{type:"heatmap",data:(q.data?.correlations??[]).filter(r=>r.value!==null).map(r=>[features.indexOf(r.x),features.indexOf(r.y),Number(r.value?.toFixed(2))]),label:{show:true,color:"#f3f8ff"}}]}),[q.data?.correlations]);
  return <>
    <div className="table-tools"><select aria-label="Analytics period" value={hours} onChange={e=>setHours(e.target.value)}><option value="24">Last 24 hours</option><option value="168">Last 7 days</option><option value="0">All time</option></select>
      <select aria-label="Select feature" value={variable} onChange={e=>setVariable(e.target.value)}>{features.map(f=><option key={f} value={f}>{format(f)}</option>)}</select><span className="muted">{format(q.data?.sample)} sampled records</span></div>
    <ErrorText error={q.error}/>{q.isPending?<Loading/>:!q.data?.sample?<Empty text="Add telemetry to calculate descriptive statistics."/>:<>
      {series&&<StatGrid items={[{label:"Mean",value:series.mean},{label:"Median",value:series.median},{label:"95th percentile",value:series.p95},{label:"IQR outliers",value:series.iqr_outliers}]}/>}
      <div className="overview-visuals foot"><Panel title={format(variable)+" distribution"} subtitle="Twelve equal-width bins"><Chart option={histogram} label={variable+" histogram"}/></Panel>
      <Panel title="Pearson correlation" subtitle="Pairwise complete observations"><Chart option={heatmap} label="Feature correlation heatmap"/></Panel></div>
      <Panel title="Descriptive statistics" subtitle="Most recent 50,000 matching records. Population variance. Outliers are analytical signals.">
        <DataTable rows={Object.entries(q.data.summary).map(([id,item])=>({id,...item}))} columns={[{key:"id",label:"Feature"},{key:"count",label:"N"},{key:"min",label:"Min"},{key:"max",label:"Max"},{key:"std",label:"Std. dev."},{key:"variance",label:"Variance"},{key:"q1",label:"Q1"},{key:"q3",label:"Q3"},{key:"iqr",label:"IQR"},{key:"z_outliers",label:"|Z| > 3"}]}/>
      </Panel>
      <div className="overview-visuals foot"><Panel title="Observed protocols"><Chart option={bars(q.data.protocols)} label="Protocol frequency"/></Panel><Panel title="Event categories"><Chart option={bars(q.data.categories,"#ac8ded")} label="Category frequency"/></Panel></div>
    </>}
  </>;
}

type QualityResult = Record<string,unknown>&{score:number|null;completeness:number|null;validation:Record<string,number>;missing:Record<string,number>};
export function Quality() {
  const [source,setSource]=useState("");
  const sources=useData<Row[]>("/sources");
  const q=useData<QualityResult>("/analytics/data-quality"+(source?"?source="+encodeURIComponent(source):""),8000);
  const d=q.data;
  return <>
    <div className="table-tools"><select aria-label="Quality source" value={source} onChange={e=>setSource(e.target.value)}><option value="">All sources</option>{sources.data?.map(s=><option key={s.id} value={s.id}>{format(s.name)}</option>)}</select></div>
    <ErrorText error={q.error}/>{q.isPending&&<Loading/>}
    {d&&<><StatGrid items={[{label:"Ingestion quality",value:d.score==null?null:format(d.score)+"%",hint:"Accepted and duplicate records ÷ finished submissions"},{label:"Feature completeness",value:d.completeness==null?null:format(d.completeness)+"%",hint:"Populated fields ÷ expected fields"},{label:"Submitted",value:d.submitted},{label:"Latest submission",value:d.latest?new Date(String(d.latest)).toLocaleDateString():null}]}/>
      <StatGrid items={["accepted","rejected","duplicates","errors","pending"].map(key=>({label:key[0].toUpperCase()+key.slice(1),value:d[key]}))}/>
      <div className="overview-visuals foot"><Panel title="Validation issues" subtitle="Check the highlighted fields before submitting corrected rows."><DataTable rows={Object.entries(d.validation).map(([id,count])=>({id,count}))} columns={[{key:"id",label:"Input field"},{key:"count",label:"Issues"}]} empty="No validation issues recorded."/></Panel>
      <Panel title="Missing analytical fields"><DataTable rows={Object.entries(d.missing).map(([id,count])=>({id,count}))} columns={[{key:"id",label:"Stored field"},{key:"count",label:"Missing"}]}/></Panel></div>
    </>}
  </>;
}

type Model = {version:string;dataset:string;created:string;selected:string;test_rows:number;comparison:(Row&{name:string})[];metrics:Record<string,unknown>;importance:SeriesDatum[];pr_curve:number[][];limitations:string};
export function Laboratory() {
  const q=useData<Model[]>("/models");
  const p=useData<Row[]>("/predictions",12000);
  const [selected,setSelected]=useState<Row|null>(null);
  const m=q.data?.[0];
  const curve=useMemo<EChartsOption>(()=>({grid,tooltip,xAxis:{name:"Recall",type:"value",min:0,max:1,axisLabel:{color:axisText}},yAxis:{name:"Precision",type:"value",min:0,max:1,axisLabel:{color:axisText}},
    series:[{type:"line",data:m?.pr_curve??[],showSymbol:false,itemStyle:{color:"#49d5df"}}]}),[m]);
  return <><ErrorText error={q.error||p.error}/>{q.isPending?<Loading/>:m?<>
    <Panel title={m.selected} subtitle={m.dataset+" · "+m.version+" · "+m.test_rows+" held-out flows"}><p className="padded muted">{m.limitations}</p></Panel>
    <StatGrid items={["precision","recall","f1","pr_auc","roc_auc","false_positive_rate","anomaly_pr_auc"].map(key=>({label:format(key).toUpperCase(),value:m.metrics[key]}))}/>
    <div className="overview-visuals foot"><Panel title="Precision–recall curve"><Chart option={curve} label="Precision recall curve"/></Panel><Panel title="Feature importance" subtitle="Held-out average precision change during permutation"><Chart option={bars(m.importance,"#ae94f5")} label="Permutation feature importance"/></Panel></div>
    <Panel title="Validation comparison"><DataTable rows={m.comparison.map(item=>({...item,id:item.name}))} columns={[{key:"name",label:"Model"},{key:"validation_pr_auc",label:"PR-AUC"},{key:"validation_f1",label:"F1"},{key:"batch_ms_per_row",label:"Inference ms / record"}]}/></Panel>
    <Panel title="Held-out class performance"><JsonView data={{confusion_matrix:m.metrics.confusion,classes:m.metrics.class_metrics}}/></Panel>
    <DriftMonitor/>
    <Panel title="Recent prediction samples" subtitle="Experimental scores are uncalibrated and carry no confirmation of compromise."><DataTable rows={(p.data??[]).map(row=>({...row,...(row.result as RecordData)}))} columns={[{key:"event",label:"Event ID",kind:"mono"},{key:"score",label:"Classifier score"},{key:"anomaly_margin",label:"Isolation margin"},{key:"latency_ms",label:"Inference ms"}]} onSelect={setSelected}/></Panel>
    {selected&&<Modal title="Prediction explanation" close={()=>setSelected(null)} drawer><JsonView data={selected.result}/></Modal>}
  </>:<Panel title="Model registry"><Empty text="No trusted model artifact is loaded. Train a model using the project setup instructions."/></Panel>}</>;
}

type DriftSnapshot={status:"reference_unavailable"|"insufficient_sample"|"measured";rows:number;minimum_rows:number;
  diagnostics:{feature:string;population_stability_index:number;review:boolean}[]};
function DriftMonitor() {
  const [mode,setMode]=useState("live");
  const q=useData<DriftSnapshot>("/models/drift?hours=168&mode="+mode,60000);
  return <Panel title="Model input drift" subtitle="Population stability estimates for the latest compatible flows in the last seven days."
    action={<label className="field-inline">Telemetry mode<select value={mode} onChange={event=>setMode(event.target.value)}>
      <option value="live">Live</option><option value="replay">Replay</option><option value="synthetic">Synthetic</option>
    </select></label>}>
    <ErrorText error={q.error}/>
    {q.isPending&&<Loading/>}
    {q.data?.status==="reference_unavailable"&&<Empty text="Train the current model recipe to add a reference distribution."/>}
    {q.data?.status==="insufficient_sample"&&<Empty text={`Found ${q.data.rows} eligible flows. At least ${q.data.minimum_rows} are required.`}/>}
    {q.data?.status==="measured"&&<>
      <p className="padded muted">{q.data.rows.toLocaleString()} flows sampled. A PSI of 0.25 or higher warrants review.</p>
      <DataTable rows={q.data.diagnostics.map(row=>({...row,id:row.feature}))} columns={[
        {key:"feature",label:"Feature"},{key:"population_stability_index",label:"PSI"},{key:"review",label:"Review"},
      ]}/>
    </>}
  </Panel>;
}

type Geo = {countries:{name:string;code:string;value:number}[];excluded:Record<string,number>;configured:boolean};
function WorldMap({countries,choose}: {countries:Geo["countries"];choose:(country:string)=>void}) {
  const ref=useRef<HTMLDivElement>(null);
  const select=useRef(choose);
  select.current=choose;
  useEffect(()=>{
    const node=ref.current;
    if(!node)return;
    let disposed=false, cleanup:(()=>void)|undefined;
    void import("echarts").then(echarts=>{
      if(disposed)return;
      const topology=world as unknown as Topology<{countries:GeometryCollection}>;
      const geometry=feature(topology,topology.objects.countries);
      echarts.registerMap("natural-earth",geometry as unknown as Parameters<typeof echarts.registerMap>[1]);
      const chart=echarts.init(node);
      chart.setOption({tooltip:{...tooltip,show:!!countries.length},series:[{type:"map",map:"natural-earth",roam:true,scaleLimit:{min:1,max:8},
        label:{show:false},emphasis:{label:{show:false},itemStyle:{areaColor:"#327f8f"}},itemStyle:{areaColor:"#203248",borderColor:"#172333"},
        data:countries.map(({name,value})=>({name,value,itemStyle:{areaColor:"#33a7b8"}}))}]});
      chart.on("click",event=>{if(typeof event.name==="string")select.current(event.name);});
      const observer=new ResizeObserver(()=>chart.resize());observer.observe(node);
      cleanup=()=>{observer.disconnect();chart.dispose();};
    });
    return ()=>{disposed=true;cleanup?.();};
  },[countries]);
  return <div ref={ref} className="world-map" role="img" aria-label="World map of approximate eligible source locations"/>;
}
const noCountries:Geo["countries"]=[];
export function Geography(){
  const [hours,setHours]=useState("24");
  const [country,setCountry]=useState("");
  const q=useData<Geo>("/geography?hours="+hours);
  const previous=q.data;
  const countries=previous?.countries??noCountries;
  return <><ErrorText error={q.error}/><div className="overview-visuals">
    <Panel title="Source geography" subtitle="Approximate country-level attribution" action={<select aria-label="Map period" value={hours} onChange={e=>{setCountry("");setHours(e.target.value);}}><option value="24">Last 24 hours</option><option value="168">Last 7 days</option><option value="0">All time</option></select>}>
      <WorldMap countries={countries} choose={setCountry}/>
      <p className="padded muted">{previous?.configured?"Locations are approximate. Synthetic, private and reserved addresses are excluded.":"Configure a licensed GeoIP country database to plot eligible public addresses."}</p>
    </Panel>
    <Panel title={country||"Country totals"} subtitle="Select a country to inspect its count.">
      {q.isPending?<Loading/>:<DataTable rows={countries.filter(x=>!country||x.name===country).map(x=>({...x,id:x.code}))} columns={[{key:"name",label:"Country"},{key:"value",label:"Events"}]} empty="No eligible mapped events."/>}
      {country&&<button className="button padded-button" onClick={()=>setCountry("")}>Show all countries</button>}
      {previous&&<dl className="details padded">{Object.entries(previous.excluded).map(([key,value])=><div key={key}><dt>{format(key)}</dt><dd>{format(value)}</dd></div>)}</dl>}
    </Panel>
  </div></>;
}
