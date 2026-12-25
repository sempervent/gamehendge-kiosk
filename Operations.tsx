export type Incident={
 id:string;ruleId:string;resourceId:string;title:string;severity:string;confidence:string;state:string;
 host?:string;queue?:string;category?:string;evidence?:string[];actions?:string[];probableCauses?:string[];alternatives?:string[];
 recovery?:string;runbook?:string;runbookTitle?:string;commands?:{command:string;rendered:string|null;note:string}[];
 firstObserved?:number;lastObserved?:number;occurrenceCount?:number;forecast?:{status:string;reason?:string;kind?:string;hours?:number;dailyChange?:number}
}
export type Operations={
 assessment:string;counts:Record<string,number>;queue:Incident[];incidents:Incident[];
 events:{at:number;incident_id:string;kind:string;detail:string}[];
 engine:{state:string;evaluatedAt?:number;durationMs?:number;error?:string|null};
 limitations?:string[];forecasts?:Record<string,unknown>
}
const age=(s:number)=>!Number.isFinite(s)||s<0?'—':s>=86400?Math.floor(s/86400)+'d':s>=3600?Math.floor(s/3600)+'h':s>=60?Math.floor(s/60)+'m':Math.floor(s)+'s'
const tone=(severity:string)=>severity==='P1'?'bad':severity==='P2'||severity==='P3'?'warn':''
export function Operations({data,now,open}:{data?:Operations;now:number;open:(id:string)=>void}){
 const counts=data?.counts||{}
 const queue=data?.queue||[]
 const top=queue[0]
 const recent=(data?.events||[]).slice(0,2)
 if(!data)return <article><h2>Operations</h2><p>Waiting for intelligence evaluation</p></article>
 return <div className="ops">
  <section className="opstat"><small>Assessment</small><strong className={data.assessment==='Normal observed operation'?'good':data.assessment.includes('failed')?'bad':'warn'}>{data.assessment}</strong><small>Engine {data.engine?.state||'unknown'} · {data.engine?.durationMs??'—'} ms</small></section>
  <section className="opstat"><small>Critical / urgent</small><strong className={counts.critical||counts.urgent?'bad':'good'}>{counts.critical||0} / {counts.urgent||0}</strong><small>P1 / P2</small></section>
  <section className="opstat"><small>Investigate / maintain</small><strong className={counts.investigate?'warn':''}>{counts.investigate||0} / {counts.maintenance||0}</strong><small>P3 / scheduled</small></section>
  <section className="opstat"><small>Coverage gaps</small><strong className={counts.coverage?'warn':'good'}>{counts.coverage||0}</strong><small>Unknown is not healthy</small></section>
  <div className="oplist">{queue.length?queue.slice(0,4).map(row=><button key={row.id} onClick={()=>open(row.id)}><b className={tone(row.severity)}>{row.severity}</b><span>{row.title}</span><small>{row.queue} · {age(now-(row.firstObserved||now))}</small></button>):<article><h2>No actionable incidents</h2><p>Normal observed operation. Coverage limitations remain listed below.</p></article>}</div>
  <article className="opnote"><h2>{top?top.title:'Coverage'}</h2><p>{top?(top.evidence||[])[0]:(data.limitations||[])[0]}</p><small>{recent.length?recent.map(event=>event.kind+' · '+event.detail).join(' · '):(data.limitations||[]).join(' · ')}</small></article>
 </div>
}
export function Actions({data,now,filter,setFilter,open}:{data?:Operations;now:number;filter:string;setFilter:(v:string)=>void;open:(id:string)=>void}){
 const rows=(data?.queue||[]).filter(row=>!filter||row.severity===filter||row.queue===filter||row.state===filter||row.host===filter)
 return <div className="actions">
  <div className="filters">{['','P1','P2','P3','P4','Act now','Investigate today','Schedule maintenance','Improve monitoring coverage'].map(name=><button key={name||'all'} aria-pressed={filter===name} onClick={()=>setFilter(name)}>{name||'All'}</button>)}</div>
  <div className="oplist">{rows.length?rows.map(row=><button key={row.id} onClick={()=>open(row.id)}><b className={tone(row.severity)}>{row.severity}</b><span>{row.host||'console'} · {row.title}</span><small>{(row.evidence||[])[0]||row.state} · {age(now-(row.firstObserved||now))} · {(row.actions||[])[0]||row.queue}</small></button>):<h2>No matching actions</h2>}</div>
 </div>
}
export function IncidentDetail({row,now,back}:{row?:Incident;now:number;back:()=>void}){
 if(!row)return <article><h2>Incident</h2><p>Select an action to inspect evidence and recovery.</p></article>
 return <div className="incident">
  <article>
   <h2>{row.title}</h2>
   <p><b className={tone(row.severity)}>{row.severity}</b><em>{row.state} · {row.confidence}</em></p>
   <p>Resource<em>{row.resourceId}</em></p>
   <p>Age<em>{age(now-(row.firstObserved||now))}</em></p>
   <p>Queue<em>{row.queue}</em></p>
  </article>
  <article>
   <h2>Evidence</h2>
   {(row.evidence||[]).slice(0,5).map(item=><p key={item}>{item}</p>)}
   {row.forecast&&<p>Forecast<em>{row.forecast.status==='ok'?`${row.forecast.kind} over ${row.forecast.hours?.toFixed(1)}h`:`withheld · ${row.forecast.reason}`}</em></p>}
  </article>
  <article>
   <h2>Action and recovery</h2>
   <p>Cause<em>{(row.probableCauses||[])[0]||'Not established'}</em></p>
   <p>Also possible<em>{(row.alternatives||[])[0]||'None recorded'}</em></p>
   <p>Next<em>{(row.actions||[])[0]||row.runbookTitle||'Inspect evidence'}</em></p>
   <p>Recovery<em>{row.recovery||'Fresh measurements return to the recovery condition.'}</em></p>
   {(row.commands||[]).slice(0,2).map(item=><p key={item.command}>{item.rendered||item.note||item.command}</p>)}
   <button onClick={back}>Back to actions</button>
  </article>
 </div>
}
