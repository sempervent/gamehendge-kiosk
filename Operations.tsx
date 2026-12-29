import {formatEastern} from './timefmt'
export type Incident={
 id:string;ruleId:string;resourceId:string;title:string;severity:string;confidence:string;state:string;
 host?:string;hosts?:string[];queue?:string;category?:string;evidence?:string[];actions?:string[];probableCauses?:string[];alternatives?:string[];
 recovery?:string;completion?:string;runbook?:string;runbookTitle?:string;commands?:{command:string;rendered:string|null;note:string}[];
 firstObserved?:number;lastObserved?:number;lastEvaluated?:number;occurrenceCount?:number;why?:string;limitations?:string[];
 classification?:string;what?:string;where?:string;whyMatters?:string;howKnown?:string;whatToDo?:string;howToVerify?:string;
 authorizationRequired?:boolean;diagnosticCommands?:string[];remediationNote?:string;trend?:string;
 forecast?:{status:string;reason?:string;kind?:string;hours?:number;dailyChange?:number;samples?:number;windowChange?:number;unit?:string};
 affected?:string[];scope?:string;freshness?:string;outcome?:string;related?:string[];unknownReason?:string;measuredAt?:number;evaluatedAt?:number;
 originalObservation?:string[];latestObservation?:string[];resolutionEvidence?:string[];recoveryCriteria?:string;recoveryTimestamp?:number;resolvedAt?:number;
 operatorRecord?:{status?:string;note?:string;at?:number}
}
export type Reconciliation={
 newlyDetected?:string[];investigating?:string[];recovering?:string[];recentlyResolved?:{id:string;title?:string;resolvedAt?:number}[];
 maintenance?:string[];coverage?:string[]
}
export type FleetHost={host:string;desiredState:string;observedAvailability:string;monitoringState:string;displayState:string;currentMeasurements?:string;provenance?:string[];lastSuccessfulObservation?:{at?:number;ageSeconds?:number;cpu?:number;temp?:number}}
export type Maintenance={id?:string;target?:string;reason?:string;state?:string;expectedStart?:number;actualStart?:number;expectedCompletion?:number;actualCompletion?:number;dependencies?:string[];recoveryStatus?:string;synthetic?:boolean;note?:string;preObservations?:Record<string,unknown>;postObservations?:Record<string,unknown>}
export type ThermalHost={host:string;currentC?:number|null;sensor?:string|null;packageConflict?:boolean;alternatePackage?:{sensor?:string;value?:number}[];peakC?:number;minutesAbove?:number;cpu?:number|null;throttleEvents1h?:number|null;throttleSeconds1h?:number|null;durationAvailable?:boolean;fanAvailable?:boolean;freshness?:string;preMaintenance?:Record<string,unknown>;postMaintenance?:Record<string,unknown>}
export type BackupHost={host:string;state:string;source?:string[];observedAt?:number|null;ageSeconds?:number|null;nextAction?:string}
export type Operations={
 assessment:string;counts:Record<string,number>;queue:Incident[];incidents:Incident[];
 events:{at:number;incident_id:string;kind:string;detail:string}[];
 engine:{state:string;evaluatedAt?:number;durationMs?:number;error?:string|null};
 limitations?:string[];forecasts?:Record<string,unknown>;queueTotal?:number;reconciliation?:Reconciliation;
 queueSemantics?:{note?:string;uniqueUnresolved?:number};
 fleet?:{hosts?:FleetHost[];counts?:Record<string,number>;sourceFailure?:string|null;independentMonitoring?:{commissioned?:boolean;note?:string;fixture?:boolean}};
 maintenance?:Maintenance[];backup?:{hosts?:BackupHost[];homeAssistant?:{homeAssistant?:string;backupEvidence?:string;note?:string};backupEvidence?:string;restoreVerification?:string};
 thermal?:{hosts?:ThermalHost[]};gatus?:{commissioned?:boolean;note?:string;fixture?:boolean;interpretation?:{state?:string;note?:string;applicationHealth?:string;applicationNote?:string}};
 migration?:{state?:string;pilot?:string;complete?:boolean;note?:string};
 backupInventory?:{covered?:number;required?:number;note?:string};
 inventory?:{fixture?:boolean;note?:string;conflicts?:{resourceId?:string;note?:string}[];receipts?:{hostId?:string;verificationStatus?:string;observedAvailability?:string}[];staleReceipts?:{hostId?:string;freshness?:string}[]};
 independent?:{synthetic?:boolean;prometheus?:{state?:string;ageSeconds?:number};gatus?:{state?:string;freshness?:string;ageSeconds?:number};butter?:{freshness?:string;currentReceipts?:number;staleReceipts?:number;verifiedHostIds?:string[];ageSeconds?:number};reachability?:{bertha?:string;prometheusReady?:string;homeAssistantHttp?:string;piholeDns?:string};applicationReadiness?:{console?:string};applicationCorrectness?:string;conflictCount?:number;remainingSources?:string[];unverified?:string[];note?:string};
 compute?:import('./Compute').Compute;
 degraded?:boolean;sourceFailure?:string|null;lastSuccessfulAt?:number;synthetic?:boolean;fixtureLabel?:string;scenario?:string
}
const age=(s:number)=>!Number.isFinite(s)||s<0?'—':s>=86400?Math.floor(s/86400)+'d':s>=3600?Math.floor(s/3600)+'h':s>=60?Math.floor(s/60)+'m':Math.floor(s)+'s'
const tone=(severity:string)=>severity==='P1'?'bad':severity==='P2'||severity==='P3'?'warn':''
const whyText=(row:Incident)=>row.why&&row.why!=='This condition needs operator review.'?row.why:'This condition can hide a real fault or leave recovery unverified.'
const humanBytes=(text:string)=>text.replace(/\b\d{10,}\b(?:\s*bytes)?/g, value=>{const n=Number(value.replace(/\s*bytes$/,'')); if(!Number.isFinite(n))return value; const i=Math.min(5,Math.max(0,Math.floor(Math.log2(n||1)/10))); return (n/1024**i).toFixed(i?2:0)+' '+['B','KiB','MiB','GiB','TiB','PiB'][i]})
const windowChange=(value?:number,unit?:string)=>value==null||!Number.isFinite(value)?'':unit==='kib'?` · window change ${(value*1024/1024**3).toFixed(1)} GiB`:unit==='bytes'?` · window change ${(value/1024**3).toFixed(1)} GiB`:` · window change ${Math.round(value)} ${unit||''}`
export function Operations({data,now,open,openQueue,compact}:{data?:Operations;now:number;open:(id:string)=>void;openQueue?:()=>void;compact?:boolean}){
 const counts=data?.counts||{}
 const queue=data?.queue||[]
 const total=data?.queueTotal??counts.total??queue.length
 const shown=queue.slice(0,compact?3:4)
 const top=queue[0]
 const recon=data?.reconciliation||{}
 if(!data)return <article><h2>Operations</h2><p>Waiting for intelligence evaluation</p></article>
 return <div className="ops">
  <section className="opstat"><small>Assessment</small><strong className={data.assessment==='Normal observed operation'?'good':data.assessment.includes('failed')||data.assessment.includes('unavailable')?'bad':'warn'}>{data.assessment}</strong><small>{`Engine ${data.engine?.state||'unknown'} · ${data.engine?.durationMs??'—'} ms`}</small></section>
  <section className="opstat"><small>Unique unresolved</small><strong className={total?'bad':'good'}>{total||0}</strong><small>State Active {counts.active||0} · Recovering {counts.recovering||0} · Unknown {counts.unknown||0}</small></section>
  <section className="opstat"><small>Action partition</small><strong className={counts.actNow||counts.investigate?'warn':''}>{counts.actNow||0} act · {counts.investigate||0} investigate</strong><small>Maintain {counts.maintenance||0} · Coverage {counts.coverage||0} · sums to unique</small></section>
  <section className="opstat"><small>Severity overlay</small><strong className={counts.critical||counts.urgent?'warn':'good'}>P1 {counts.critical||0} · P2 {counts.urgent||0}</strong><small>Severity is not added to the unique total</small></section>
  <div className="recon">
   <span>New {(recon.newlyDetected||[]).length}</span>
   <span>Investigating {(recon.investigating||[]).length}</span>
   <span>Recovering {(recon.recovering||[]).length}</span>
   <span>Resolved {(recon.recentlyResolved||[]).length}</span>
   <span>Maint records {(data.maintenance||[]).length}</span>
   <span>{data.degraded?'Prometheus stale':'Source live'}</span>
   <span>{data.gatus?.interpretation?.state||(data.gatus?.commissioned?'Gatus live':'Gatus absent')}</span>
   <span>{data.gatus?.interpretation?.applicationHealth==='unverified'?'App unverified':'App unknown'}</span>
   <span>Migration {data.migration?.state||'unknown'}</span>
   <span>Backup restore {data.backupInventory?.covered??0}/{data.backupInventory?.required??0}</span>
   {(data.inventory?.conflicts||[]).length?<span>Conflicts {(data.inventory?.conflicts||[]).length}</span>:null}
  </div>
  <div className="observe">
   <span>{data.synthetic||data.independent?.synthetic?'SYNTHETIC':(data.degraded?'Prometheus unavailable':'Prometheus live')}</span>
   <span>Reach {data.independent?.reachability?.bertha||'unverified'}</span>
   <span>Ready {data.independent?.reachability?.prometheusReady||'unverified'}</span>
   <span>Correct {data.independent?.applicationCorrectness||'unverified'}</span>
   <span>Gatus {data.independent?.gatus?.freshness||'absent'}{data.independent?.gatus?.ageSeconds!=null?` ${age(data.independent.gatus.ageSeconds)}`:''}</span>
   <span>BUTTER {data.independent?.butter?.freshness||'absent'}{(data.independent?.butter?.staleReceipts||0)+(data.independent?.butter?.currentReceipts||0)?` ${(data.independent?.butter?.currentReceipts||0)+(data.independent?.butter?.staleReceipts||0)}`:''}</span>
   <span>Identity {(data.independent?.butter?.verifiedHostIds||[])[0]||'unverified'}</span>
   <span>Remain {(data.independent?.remainingSources||[]).join('+')||'none'}</span>
   {(data.independent?.conflictCount||0)>0?<span>Conflict {data.independent?.conflictCount}</span>:<span>Unverified</span>}
  </div>
  <div className="oplist">{shown.length?shown.map(row=><button key={row.id} onClick={()=>open(row.id)}><b className={tone(row.severity)}>{row.severity}</b><span>{row.title}</span><small>{row.queue} · {(row.actions||[])[0]||row.state} · {age(now-(row.firstObserved||now))}</small></button>):<article><h2>No actionable incidents</h2><p>Normal observed operation. Coverage limitations remain listed below.</p></article>}</div>
  <article className="opnote"><div><h2>{top?top.title:'Coverage'}</h2><small>{total>shown.length?`Showing ${shown.length} of ${total} unresolved findings. `:''}{top?(top.actions||[])[0]||(top.evidence||[])[0]:(data.limitations||[])[0]}</small></div>{openQueue&&total>0?<button className="queueopen" onClick={openQueue}>Open complete queue</button>:null}</article>
 </div>
}
export function Actions({data,now,filter,setFilter,open}:{data?:Operations;now:number;filter:string;setFilter:(v:string)=>void;open:(id:string)=>void}){
 const resolved=(data?.incidents||[]).filter(row=>row.state==='Resolved')
 const source=filter==='Resolved'?resolved:(data?.queue||[])
 const rows=source.filter(row=>!filter||filter==='Resolved'||row.severity===filter||row.queue===filter||row.state===filter||row.host===filter||(row.hosts||[]).includes(filter))
 return <div className="actions">
  <div className="filters">{['','P1','P2','P3','P4','Act now','Investigate','Schedule maintenance','Improve monitoring','Recovering','Unknown','Resolved'].map(name=><button key={name||'all'} aria-pressed={filter===name} onClick={()=>setFilter(name)}>{name||'All'}</button>)}</div>
  <div className="oplist">{rows.length?rows.map(row=><button key={row.id} onClick={()=>open(row.id)}><b className={tone(row.severity)}>{row.severity}</b><span>{(row.hosts&&row.hosts.length>1?row.hosts.length+' hosts':row.host)||'console'} · {row.title}</span><small>{(row.actions||[])[0]||(row.evidence||[])[0]||row.state} · {age(now-(row.firstObserved||now))} · {row.queue||row.state}</small></button>):<h2>No matching actions</h2>}</div>
 </div>
}
export function IncidentDetail({row,now,back}:{row?:Incident;now:number;back:()=>void}){
 if(!row)return <article><h2>Incident</h2><p>Select an action to inspect evidence and recovery.</p></article>
 const hosts=row.hosts&&row.hosts.length?row.hosts:(row.affected||[])
 return <div className="incident">
  <article>
   <h2>{row.title}</h2>
   <p><b className={tone(row.severity)}>{row.severity}</b><em>{row.state} · {row.confidence}</em></p>
   <p>What happened<em>{row.what||row.title}</em></p>
   <p>Where<em>{row.where||row.scope||'resource'}{hosts.length?` · ${hosts.join(', ')}`:row.host?` · ${row.host}`:''}</em></p>
   <p>Class<em>{row.classification||row.category||'unclassified'}</em></p>
   <p>Resource<em>{row.resourceId}</em></p>
   <p>Age<em>{age(now-(row.firstObserved||now))} · first {row.firstObserved?formatEastern(row.firstObserved):'unknown'}</em></p>
   <p>Last observed<em>{row.lastObserved?formatEastern(row.lastObserved):'unknown'}</em></p>
   <p>Evidence<em>{row.freshness||'unknown'}{(row.evaluatedAt||row.lastEvaluated)?` · evaluated ${age(now-(row.evaluatedAt||row.lastEvaluated||now))} ago`:''}</em></p>
   <p>Queue<em>{row.queue}</em></p>
   <p>Trend<em>{row.trend||row.state}</em></p>
   {row.state==='Unknown'&&row.unknownReason?<p>Uncertainty<em>{row.unknownReason}</em></p>:null}
   {row.state==='Resolved'?<p>Resolved<em>{row.resolvedAt?`${formatEastern(row.resolvedAt)} · ${age(now-row.resolvedAt)} ago`:'recorded'}</em></p>:null}
  </article>
  <article>
   <h2>Evidence</h2>
   <p>Why it matters<em>{row.whyMatters||whyText(row)}</em></p>
   <p>How we know<em>{humanBytes(row.howKnown||(row.evidence||[])[0]||'No current observation is attached.')}</em></p>
   {(row.evidence||[]).slice(0,8).map(item=><p key={item}>{humanBytes(item)}</p>)}
   {row.forecast&&<p>Forecast<em>{row.forecast.status==='ok'?`${row.forecast.kind} over ${row.forecast.hours?.toFixed(1)}h · ${row.forecast.samples||'?'} samples${windowChange(row.forecast.windowChange,row.forecast.unit)}`:`unavailable · ${row.forecast.reason}`}</em></p>}
   {(row.limitations||[]).map(item=><p key={item}>Limitation<em>{item}</em></p>)}
   {(row.related||[]).length?<p>Related<em>{(row.related||[]).join(', ')}</em></p>:null}
   {row.originalObservation?.length?<p>Original<em>{row.originalObservation[0]}</em></p>:null}
   {(row.latestObservation||row.resolutionEvidence||[]).length?<p>Latest<em>{(row.latestObservation||row.resolutionEvidence||[])[0]}</em></p>:null}
  </article>
  <article>
   <h2>Action and recovery</h2>
   <p>What to do<em>{row.whatToDo||(row.actions||[])[0]||row.runbookTitle||'Inspect evidence'}</em></p>
   <p>Cause<em>{(row.probableCauses||[])[0]||'Not established'}</em></p>
   <p>Also possible<em>{(row.alternatives||[])[0]||'None recorded'}</em></p>
   <p>How to verify<em>{row.howToVerify||row.recovery||row.completion||'Fresh measurements return to the recovery condition.'}</em></p>
   <p>Authorization<em>{row.authorizationRequired?'Operator authorization required before remediation':'Read-only investigation is sufficient for the next step'}</em></p>
   <p>Remediation<em>{row.remediationNote||'Remediation commands are recommendations. The kiosk does not execute them.'}</em></p>
   {(row.diagnosticCommands||[]).slice(0,3).map(item=><p key={item}>Diagnose<em>{item}</em></p>)}
   {row.recoveryCriteria?<p>Recovery criteria<em>{row.recoveryCriteria}</em></p>:null}
   {row.recoveryTimestamp?<p>Recovery time<em>{formatEastern(row.recoveryTimestamp)} · {age(now-row.recoveryTimestamp)} ago</em></p>:null}
   {row.operatorRecord?.status?<p>Operator record<em>{row.operatorRecord.status}{row.operatorRecord.note?` · ${row.operatorRecord.note}`:''}</em></p>:null}
   {row.completion&&row.completion!==row.recovery?<p>Maintenance complete<em>{row.completion}</em></p>:null}
   {(row.commands||[]).slice(0,3).map(item=><p key={item.command}>{item.rendered||item.note||item.command}</p>)}
   {(row.affected||[]).length>1?<p>Uncovered<em>{(row.affected||[]).join(', ')}</em></p>:null}
   <button onClick={back}>Back to actions</button>
  </article>
 </div>
}
