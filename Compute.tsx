export type ComputeCpu={
 state?:string;utilizationPct?:number|null;displayPct?:number|null;busyEquivalents?:number|null;
 idleEquivalents?:number|null;activeEquivalents?:number|null;iowaitEquivalents?:number|null;stealEquivalents?:number|null;
 observedLogicalCpus?:number|null;headroomEquivalents?:number|null;eligibleHosts?:number;expectedHosts?:number;
 knownInventoryLogicalCpus?:number|null;missingLogicalCpus?:number|null;capacityCoveragePct?:number|null;hostCoverage?:string;
 inventoryHostCoverage?:string;unknownCapacityHosts?:string[];coverageScope?:string;coverageNote?:string
}
export type ComputeMemory={
 state?:string;utilizationPct?:number|null;displayPct?:number|null;usedBytes?:number|null;availableBytes?:number|null;
 observedTotalBytes?:number|null;headroomBytes?:number|null;eligibleHosts?:number;expectedHosts?:number;hostCoverage?:string;
 knownInventoryBytes?:number|null;missingBytes?:number|null;capacityCoveragePct?:number|null;
 inventoryHostCoverage?:string;unknownCapacityHosts?:string[];coverageScope?:string;coverageNote?:string;
 swapUsedBytes?:number|null;swapTotalBytes?:number|null
}
export type ComputeHost={
 host:string;cpuUtilizationPct?:number|null;busyEquivalents?:number|null;logicalCpus?:number|null;cpuContributionPct?:number|null;
 cpuHeadroom?:number|null;memoryUtilizationPct?:number|null;usedBytes?:number|null;totalBytes?:number|null;availableBytes?:number|null;
 memoryContributionPct?:number|null;exclusionReason?:string|null;thermalC?:number|null;throttleEvents1h?:number|null;
 metricAgeSeconds?:number|null;metricFreshness?:string|null;participating?:boolean;monitored?:boolean
}
export type ComputeConstraint={host:string;items:{kind:string;detail:string}[]}
export type Compute={
 schema?:string;calculatedAt?:number;observationWindow?:string;source?:string;cpu?:ComputeCpu;memory?:ComputeMemory;
 distribution?:ComputeHost[];excluded?:{host:string;reason:string;note?:string}[];findings?:{id:string;severity:string;title:string;detail?:string}[];
 constraints?:ComputeConstraint[];
 recommendations?:{id:string;action:string;note?:string;execute?:boolean}[];participatingHosts?:string[];
 expectedHosts?:string[];coverageScope?:string;coverageNote?:string;
 capacityLayers?:{installedInventoryHosts?:string[];installedInventoryLogicalCpus?:number|null;installedInventoryBytes?:number|null;
  commissionedHosts?:string[];monitoredLinuxHosts?:string[];observedLinuxHosts?:string[];observedLogicalCpus?:number|null;
  observedUsableBytes?:number|null;unmonitoredHosts?:string[];unsupportedHosts?:string[];note?:string};
 topConsumers?:{cpu?:{host:string;busyEquivalents?:number;utilizationPct?:number}[];memory?:{host:string;usedBytes?:number;utilizationPct?:number}[]};
 inventoryConflicts?:unknown[];unsupported?:{host?:string;reason?:string}[];history?:{available?:boolean;note?:string};
 accelerators?:{note?:string;piAiHailo?:string};partial?:boolean;unknown?:boolean;cpuDefinition?:string;memoryDefinition?:string
}

const gib=(bytes?:number|null)=>Number.isFinite(bytes as number)?((bytes as number)/1024**3):NaN
const num=(v:number,digits=1)=>Number.isFinite(v)?v.toFixed(digits):'—'
const pctLabel=(state?:string,display?:number|null)=>state==='UNKNOWN'||display==null||!Number.isFinite(display)?'UNKNOWN':`${state==='PARTIAL'?Math.round(display):display}%`
const inventoryLabel=(cpu?:ComputeCpu,memory?:ComputeMemory)=>{
 const cpuInv=cpu?.inventoryHostCoverage||'0/0'
 const ramInv=memory?.inventoryHostCoverage||'0/0'
 if(cpu?.capacityCoveragePct==null||memory?.capacityCoveragePct==null)return `Inventory receipts ${cpuInv} CPU · ${ramInv} RAM`
 return `Inventory ${num(cpu?.observedLogicalCpus??NaN,0)}/${num(cpu?.knownInventoryLogicalCpus??NaN,0)} CPUs`
}

function GaugeArc({value,state}:{value:number|null|undefined;state?:string}){
 const known=state!=='UNKNOWN'&&Number.isFinite(value as number)
 const pct=known?Math.max(0,Math.min(100,value as number)):0
 const r=46,cx=60,cy=58
 const start=Math.PI, end=Math.PI+(Math.PI*pct/100)
 const x1=cx+r*Math.cos(start), y1=cy+r*Math.sin(start)
 const x2=cx+r*Math.cos(end), y2=cy+r*Math.sin(end)
 const large=pct>50?1:0
 const tone=!known?'unknown':pct>=90?'bad':pct>=75?'warn':'good'
 return <svg className={'fleet-arc '+tone} viewBox="0 0 120 78" aria-hidden="true">
  <path d="M14 58 A46 46 0 0 1 106 58" fill="none" stroke="#243638" strokeWidth="8"/>
  {known&&<path d={`M${x1} ${y1} A46 46 0 ${large} 1 ${x2} ${y2}`} fill="none" stroke="currentColor" strokeWidth="8"/>}
  {[0,25,50,75,100].map(mark=>{
    const a=Math.PI+Math.PI*mark/100
    return <line key={mark} x1={cx+38*Math.cos(a)} y1={cy+38*Math.sin(a)} x2={cx+50*Math.cos(a)} y2={cy+50*Math.sin(a)} stroke="#6b8986" strokeWidth="1"/>
  })}
 </svg>
}

export function FleetGauge({kind,compute,open}:{kind:'cpu'|'memory';compute?:Compute;open:()=>void}){
 const cpu=kind==='cpu'
 const block=cpu?compute?.cpu:compute?.memory
 const state=block?.state||'UNKNOWN'
 const display=block?.displayPct
 const title=cpu?'FLEET CPU':'FLEET MEMORY'
 const value=pctLabel(state,display??null)
 const numer=cpu
  ? `${num(compute?.cpu?.busyEquivalents??NaN,1)} / ${num(compute?.cpu?.observedLogicalCpus??NaN,0)} logical CPUs`
  : `${num(gib(compute?.memory?.usedBytes),1)} / ${num(gib(compute?.memory?.observedTotalBytes),1)} GiB`
 const head=cpu
  ? `Headroom ${num(compute?.cpu?.headroomEquivalents??NaN,1)}`
  : `Available ${num(gib(compute?.memory?.availableBytes),1)} GiB`
 const coverage=`Fresh ${block?.hostCoverage||'0/0'} observed Linux${state==='PARTIAL'?' · PARTIAL':state==='UNKNOWN'?' · UNKNOWN':state==='COMPLETE'?' · COMPLETE cohort':''}`
 const scope=compute?.source==='prometheus-unavailable'
  ? 'Prometheus unavailable · missing demand is not 0%'
  : `${inventoryLabel(compute?.cpu,compute?.memory)} · not full inventory`
 return <button className={'fleet-gauge '+(cpu?'cpu':'ram')+' '+state.toLowerCase()} onClick={open}>
  <span className="eyebrow">{title}<span aria-hidden="true">↗</span></span>
  <span className="gauge-body">
   <GaugeArc value={block?.utilizationPct} state={state}/>
   <strong>{value}{state==='PARTIAL'?<small>PARTIAL</small>:state==='UNKNOWN'?<small>NO LIVE DATA</small>:null}</strong>
  </span>
  <small>{state==='UNKNOWN'?'UNKNOWN · missing demand is not 0%':numer+' · '+head}</small>
  <small>{coverage}</small>
  <small>{scope} · {compute?.observationWindow||'2m'} window</small>
 </button>
}

export function ComputeView({compute,detail,setDetail}:{compute?:Compute;detail:boolean;setDetail:(v:boolean)=>void}){
 if(!compute)return <article><h2>Compute aggregation unavailable</h2><p>The operations engine did not publish fleet capacity.</p></article>
 const cpu=compute.cpu||{}
 const mem=compute.memory||{}
 const rows=compute.distribution||[]
 const constraints=compute.constraints||[]
 const topCpu=(compute.topConsumers?.cpu||[]).map(row=>row.host+' '+num(row.busyEquivalents??NaN,2)).join(' · ')||'—'
 const topRam=(compute.topConsumers?.memory||[]).map(row=>row.host+' '+num(gib(row.usedBytes),1)+' GiB').join(' · ')||'—'
 if(detail){
  return <div className="compute-detail">
   <div className="legend">{compute.cpuDefinition}</div>
   <div className="legend">{compute.memoryDefinition}</div>
   <div className="legend">{compute.coverageNote}</div>
   <div className="table" style={{gridTemplateColumns:'1.1fr .7fr .8fr .8fr .8fr 1fr .7fr'}}>
    {['Host','CPU','Busy CPUs','RAM','Used GiB','Headroom','Freshness'].map(h=><small key={h}>{h}</small>)}
    {rows.map(row=><span key={row.host} className="compute-row">
      <b>{row.host}</b>
      <span>{row.exclusionReason|| (row.cpuUtilizationPct==null?'UNKNOWN':num(row.cpuUtilizationPct,0)+'%')}</span>
      <span>{row.busyEquivalents==null?'—':num(row.busyEquivalents,2)}</span>
      <span>{row.memoryUtilizationPct==null?'UNKNOWN':num(row.memoryUtilizationPct,0)+'%'}</span>
      <span>{row.usedBytes==null?'—':num(gib(row.usedBytes),1)}</span>
      <span>{row.cpuHeadroom==null?'—':num(row.cpuHeadroom,1)+' CPU · '+(row.availableBytes==null?'—':num(gib(row.availableBytes),1)+' GiB')}</span>
      <span>{row.metricFreshness||'—'}{row.metricAgeSeconds==null?'':' · '+num(row.metricAgeSeconds,0)+'s'}</span>
    </span>)}
   </div>
   <div className="legend">{(compute.findings||[]).map(f=>f.title).join(' · ')}</div>
   <div className="legend">{constraints.map(row=>row.host+': '+(row.items||[]).map(item=>item.kind).join('/')).join(' · ')||'No per-host constraints reported'}</div>
   <div className="legend">{(compute.recommendations||[]).map(r=>r.action).join(' ')}</div>
   <div className="legend">Excluded {(compute.excluded||[]).map(r=>r.host+':'+r.reason).join(', ')||'none'} · Conflicts {(compute.inventoryConflicts||[]).length} · {compute.accelerators?.note}</div>
   <div className="legend">{compute.history?.available?'History available':'History not invented · '+(compute.history?.note||'range series absent')}</div>
   <button className="quick" onClick={()=>setDetail(false)}>Compute overview</button>
  </div>
 }
 return <div className="compute-view">
  <section>
   <small>FLEET CAPACITY</small>
   <strong className={cpu.state==='UNKNOWN'?'warn':''}>{pctLabel(cpu.state,cpu.displayPct??null)}</strong>
   <small>CPU {num(cpu.busyEquivalents??NaN,1)} / {num(cpu.observedLogicalCpus??NaN,0)} · headroom {num(cpu.headroomEquivalents??NaN,1)}</small>
   <small>RAM {num(gib(mem.usedBytes),1)} / {num(gib(mem.observedTotalBytes),1)} GiB · avail {num(gib(mem.availableBytes),1)}</small>
   <small>Fresh CPU {cpu.hostCoverage||'—'} · RAM {mem.hostCoverage||'—'} · {cpu.state}/{mem.state} observed Linux cohort</small>
   <small>{inventoryLabel(cpu,mem)} · unmonitored {(compute.capacityLayers?.unmonitoredHosts||[]).join(', ')||'none'}</small>
  </section>
  <section>
   <small>RESOURCE DISTRIBUTION</small>
   {rows.map(row=><span className="line" key={row.host}>{row.host}<b>{row.exclusionReason?row.exclusionReason:(row.cpuUtilizationPct==null?'CPU UNKNOWN':num(row.cpuUtilizationPct,0)+'% CPU · '+(row.memoryUtilizationPct==null?'RAM UNKNOWN':num(row.memoryUtilizationPct,0)+'% RAM'))}</b></span>)}
   <small>Top CPU {topCpu}</small>
   <small>Top RAM {topRam}</small>
  </section>
  <section>
   <small>PRESSURE AND TRUST</small>
   <small>I/O wait {cpu.iowaitEquivalents==null?'unavailable':num(cpu.iowaitEquivalents,2)+' CPU'} · steal {cpu.stealEquivalents==null?'unavailable':num(cpu.stealEquivalents,2)}</small>
   <small>Swap {mem.swapUsedBytes==null?'unavailable':num(gib(mem.swapUsedBytes),1)+' / '+num(gib(mem.swapTotalBytes),1)+' GiB'}</small>
   <small>{(compute.findings||[]).filter(f=>f.severity==='warn')[0]?.title||(compute.findings||[])[0]?.title||'No compute findings'}</small>
   <small>{constraints.map(row=>row.host+' '+(row.items||[]).map(item=>item.kind).join('/')).join(' · ')||'No per-host constraints reported'}</small>
   <small>Excluded {(compute.excluded||[]).length} · conflicts {(compute.inventoryConflicts||[]).length} · Hailo separate</small>
   <button className="quick" onClick={()=>setDetail(true)}>Detail</button>
  </section>
 </div>
}

export function computeUnknown():Compute{
 return {cpu:{state:'UNKNOWN'},memory:{state:'UNKNOWN'},observationWindow:'2m',source:'unavailable'}
}
