import {Storage,inventory,overall,type Store} from './Storage'
import {Actions,IncidentDetail,Operations,type Operations as Ops} from './Operations'
import {useState,useEffect,useRef,Fragment} from 'react'
import {createRoot} from 'react-dom/client'
import {append,fleet,Panel,Signal,signals,type Sample} from './fleet'
import {ComputeView,FleetGauge,type Compute} from './Compute'
import {formatEasternClock} from './timefmt'
import './style.css'

export const pages=['Operations','Actions','Overview','Compute','Network','Storage','Services','IoT','Containers','AI','Power','Security','Resilience','Recovery','Alerts','Trends','Hosts','Scrapes']
type Target={job:string;host:string;state:string;seconds:number;samples:number;stamp:number;interval:number;lastKnownState?:string}
type Snapshot={stores?:Store[];zfsSource?:string;roles:Record<string,string>;targets:Target[];at:number;stats:Record<string,Record<string,number>>;errors:string[];alerts:string[][];power:[string,number][];operations?:Ops;compute?:Compute;degraded?:boolean;sourceFailure?:string|null;lastSuccessfulAt?:number;observationAge?:number;synthetic?:boolean;fixtureLabel?:string;sensors?:{host:string;label?:string;value:number;class?:string}[]}
const num=(v:number,unit='',digits=0)=>Number.isFinite(v)?v.toFixed(digits)+unit:'—'
const age=(s:number)=>!Number.isFinite(s)||s<0?'—':s>=86400?num(Math.floor(s/86400),'d ')+num(Math.floor(s/3600)%24,'h'):s>=3600?num(Math.floor(s/3600),'h ')+num(Math.floor(s/60)%60,'m'):s>=60?num(Math.floor(s/60),'m ')+num(Math.floor(s)%60,'s'):num(s,'s')
const tone=(s:string)=>s==='up'?'good':['down','firing','failed','read only','not online'].includes(s)?'bad':'warn'
const mark=(x:number,problem:number,normal:string,bad:string)=>x===problem?<b className="bad">{bad}</b>:x===1-problem?normal:'—'
const metric=(x:number,limit:number,unit='')=><span className={x>=limit?'warn':''}>{num(x,unit)}</span>
function Tag({s}:{s:string}){return <b className={tone(s)}>{s}</b>}
function Meter({v}:{v:number}){return <span className={'meter'+(v>=90?' bad':v>=75?' warn':'')}>{num(v,'%')}<i className={Number.isFinite(v)?'':'missing'}><u style={{width:Math.min(100,Math.max(0,v||0))+'%'}}/></i></span>}
function Tile({name,value,hint,click,kind=''}:{name:string;value:string;hint:string;click?:()=>void;kind?:string}){
 return <button className="tile" disabled={!click} onClick={click}><small>{name}{click?' ↗':''}</small><strong className={kind}>{value}</strong><small>{hint}</small></button>
}
export function Console(){
 const [page,select]=useState(0),[offset,shift]=useState(0),[now,tick]=useState(Date.now()/1000)
 const [data,update]=useState<Snapshot>(),[offline,fail]=useState(false)
 const [menu,toggle]=useState(false),[selected,choose]=useState(''),[incident,inspect]=useState(''),[filter,setFilter]=useState('')
 const [history,record]=useState<Sample[]>([])
 const [computeDetail,setComputeDetail]=useState(false)
 const start=useRef<number[]|null>(null)
 useEffect(()=>{
  let alive=true,timer:number
  const clock=setInterval(()=>tick(Date.now()/1000),1000)
  async function poll(){
    try{
      const r=await fetch('/api/status',{cache:'no-store',signal:AbortSignal.timeout(18000)})
      if(!r.ok)throw Error()
      const snapshot=await r.json()
      if(!snapshot.targets?.length && !snapshot.degraded)throw Error()
      if(alive){update(snapshot);fail(false)}
    }catch{if(alive)fail(true)}
    finally{if(alive)timer=window.setTimeout(poll,20000)}
  }
  poll();return ()=>{alive=false;clearInterval(clock);clearTimeout(timer)}
 },[])
 const rotate=(d:number)=>shift(n=>(n+d+pages.length)%pages.length)
 const go=(n:number)=>{toggle(false);select(n);shift(Math.max(0,n-1))}
 const stale=!!(data&&(now-data.at>55||now-data.at < -30)&&!data.degraded)
 const d=data
 const sourceDown=!!(d?.degraded||d?.sourceFailure||d?.errors?.includes('targets'))
 const targets=(d?.targets||[]).map(t=>t.state==='up'&&now-t.stamp>2*t.interval+30?{...t,state:'stale'}:t)
 const roles=d?.roles||{}
 const hosts=targets.filter(t=>t.job==='node-exporter').map(t=>t.host)
 const find=(host:string,job='node-exporter')=>targets.find(t=>t.host===host&&t.job===job)
 const state=(h:string,j?:string)=>find(h,j)?.state||'Not configured'
 const stats=(h:string)=>d?.stats[h]||{}
 const node=(h:string)=>state(h)==='up'?stats(h):{}
 const current=fleet(hosts.map(node))
 useEffect(()=>{
   if(d?.roles&&Number.isFinite(d.at))record(old=>append(old,{at:d.at,...current}))
 },[d?.at])
 const focus=hosts.includes(selected)?selected:(hosts.includes(roles.monitor)?roles.monitor:hosts[0])
 const nasTarget=find(roles.nas,'qnap'),nas=state(roles.nas,'qnap')
 const q=nas==='up'?stats('nas'):{}
 const uptime=Math.abs(q.uptimeStamp-(nasTarget?.stamp||0))<5?age(q.uptime):'—'
 const stores=inventory(d?.stores||[],targets,roles.storage,now,d?.errors||[])
 const summaryFor=(host:string)=>overall(stores.filter(r=>r.host===host))
 const ha=state(roles.automation,'homeassistant')==='up'
 const home=ha?stats('home'):{}
 const a=stats(roles.ai),ai=state(roles.ai)==='up'?a:{}
 const alerts=d?.alerts||[], broken=targets.filter(t=>t.state!=='up')
 const issues=[...broken.map(t=>[t.host,t.job,t.state]),...alerts,...(d?.errors||[]).map(g=>[g,'PromQL','error'])]
 const security=hosts.map(h=>{
   const m=node(h)
   const auth=now-m.authAt>=-30&&now-m.authAt<=300&&m.fileError!==1
   const failures=auth?m.authFails:NaN, accepted=auth?m.authAccepted:NaN
   const coverage=[m.updates,m.reboot,m.clock,m.fileError,Number.isFinite(failures)?failures:accepted].filter(Number.isFinite).length
   return {h,m,failures,accepted,coverage}
 })
 const covered=security.reduce((n,r)=>n+r.coverage,0)
 const issue=(h:string,name:string,detail:string)=>issues.push([h,name,detail])
 for(const {h,m,failures} of security){
   if(m.reboot===1)issue(h,'Reboot required','plan restart')
   if(m.clock===0)issue(h,'Clock unsynchronized','check NTP')
   if(m.fileError===1)issue(h,'Textfile read error','inspect exporter')
   if(failures>=5)issue(h,'SSH failures · 15m',num(failures))
   if(Number.isFinite(m.authAt)&&now-m.authAt>300)issue(h,'SSH collector','stale')
   if(m.readonly===1)issue(h,'Root filesystem','read only')
   if(m.freeRoot<10)issue(h,'Root space',num(m.freeRoot,'% free'))
   if(m.failed>0)issue(h,'Failed services',num(m.failed))
   if(m.oom>0)issue(h,'OOM kills · 1h',num(m.oom))
   if(m.ct>=85)issue(h,'Connection tracking',num(m.ct,'% used'))
   if(now-m.backupAt>36*3600)issue(h,'Backup overdue',age(now-m.backupAt))
   if(now-m.restoreAt>90*86400)issue(h,'Restore test overdue',age(now-m.restoreAt))
 }
 const seen=new Set<string>()
 for(const r of stores){
   if(r.level<2||state(r.host,r.job)!=='up'||d?.errors.includes('storage'))continue
   const name=['Stale','No timestamp','Clock skew'].includes(r.status)?r.sourceName:r.name
   const key=JSON.stringify([r.host,name,r.status])
   if(!seen.has(key))issue(r.host,name,r.status.toLowerCase())
   seen.add(key)
 }
 const summary=offline?(d?'API offline · last snapshot':'API offline'):sourceDown?'Prometheus unavailable':stale?'Stale':!d?'Connecting':d.errors.length?'Partial':broken.length?'Check targets':'Data live'
 const table=(headers:string[],rows:React.ReactNode[][])=><div className="table" style={{gridTemplateColumns:page===17?"1.45fr 1fr 1fr .85fr 1.35fr":'1.35fr '+ '1fr '.repeat(headers.length-1)}}>{headers.map(x=><small key={x}>{x}</small>)}{rows.map((r,i)=><Fragment key={i}>{r.map((v,j)=><span key={j}>{v}</span>)}</Fragment>)}</div>
 const checks=(group:string,label:string,columns:[string,(r:typeof security[number])=>React.ReactNode][])=>{
   if(d?.errors.includes('targets')||d?.errors.includes(group))
     return <h2 className="warn">{d?.errors.includes('targets')?'Targets':group} query failed · see Alerts</h2>
   if(!hosts.some(h=>state(h)==='up'))return <h2>No host exporters reporting · see Services</h2>
   const rows=security.map(r=>({host:r.h,cells:columns.map(([,render])=>render(r))}))
     .filter(r=>r.cells.some(v=>v!=null))
   const active=columns.map((_,i)=>i).filter(i=>rows.some(r=>r.cells[i]!=null))
   if(!rows.length)return <article><h2>No {label} reports</h2><p>{hosts.filter(h=>state(h)==='up').length} hosts online · No current measurements for this view</p></article>
   return <><div className="legend">{rows.length} / {hosts.length} hosts reporting · {active.length} / {columns.length} signals · — means no sample</div>
     {table(['Host',...active.map(i=>columns[i][0])],rows.map(r=>[r.host,...active.map(i=>r.cells[i]??'—')]))}</>
 }
 const evidence=(at:number,goal:number)=>!Number.isFinite(at)?null:now<at?<b className="warn">Clock skew</b>:now-at>goal?<b className="warn">Overdue · {age(now-at)}</b>:age(now-at)
 const ops=d?.operations
 const compute=ops?.compute||d?.compute
 const queueTotal=ops?.queueTotal??ops?.queue.length??issues.length
 const openIncident=(id:string)=>{inspect(id);toggle(false);select(1)}
 const openQueue=()=>{inspect('');toggle(false);select(1)}
 const related=(categories:string[])=>(ops?.queue||[]).filter(row=>categories.includes(row.category||'')).slice(0,2)
 const context=(categories:string[])=>{
  const rows=related(categories)
  if(!rows.length)return null
  return <button className="finding" onClick={()=>openIncident(rows[0].id)}><b className={rows[0].severity==='P1'||rows[0].severity==='P2'?'bad':'warn'}>{rows.length} operational {rows.length===1?'finding':'findings'}</b><span>{rows[0].severity} · {rows[0].title}</span><span>Actions ↗</span></button>
 }
 const body=()=>{
 switch(page){
 case 0:return <Operations data={ops} now={now} open={openIncident} openQueue={openQueue} compact={Boolean(d?.fixtureLabel||sourceDown||offline)}/>
 case 1:return incident?<IncidentDetail row={(ops?.incidents||ops?.queue||[]).find(row=>row.id===incident)} now={now} back={()=>inspect('')}/>:<Actions data={ops} now={now} filter={filter} setFilter={setFilter} open={openIncident}/>
 case 2:return <div className="overview overview-summa">
 <FleetGauge kind="cpu" compute={compute} open={()=>go(3)}/>
 <FleetGauge kind="memory" compute={compute} open={()=>go(3)}/>
 <Panel title="Fleet operating state" style="hero compact-hero" open={()=>go(16)}>
   <strong className={sourceDown||broken.length?'warn':'good'}>{sourceDown?'Unknown':(ops?.fleet?.counts?.observedOnline??hosts.filter(h=>state(h)==='up').length)}<span>/ {(ops?.fleet?.hosts||hosts).length}</span></strong>
   <span className="segments">{(ops?.fleet?.hosts||[]).map(h=><i key={h.host} className={h.observedAvailability==='online'&&h.monitoringState==='available'?'good':h.desiredState==='intentionally-offline'?'':'warn'} title={h.host+' · '+h.displayState}/>)}</span>
   <small>{sourceDown?`Monitoring unavailable · last ${age(now-(d?.lastSuccessfulAt||d?.at||now))} ago`:`Online ${ops?.fleet?.counts?.observedOnline??'—'} · Collector missing ${ops?.fleet?.counts?.collectorMissing??0} · Maint ${ops?.fleet?.counts?.plannedMaintenance??0}`}</small>
 </Panel>
 <Panel title={'Storage · '+overall(stores)} open={()=>go(5)}>
   {[roles.storage,roles.nas].map(h=><span className="line" key={h}>{h}<b className={{Healthy:'good',Online:'good',Fault:'bad',Check:'warn',Limited:'','Capacity only':'','No reports':''}[summaryFor(h)]}>{summaryFor(h)}</b></span>)}
   <small>Agent uptime · {uptime}</small>
 </Panel>
 <Panel title="Coverage · thermal" open={()=>go(3)}>
  <strong>{compute?.cpu?.hostCoverage||'—'} CPU · {compute?.memory?.hostCoverage||'—'} RAM</strong>
  <small>{compute?.cpu?.state||'UNKNOWN'} observed Linux · inventory {compute?.cpu?.inventoryHostCoverage||'0/0'} · {num((ops?.thermal?.hosts||[]).find(row=>row.host===roles.monitor)?.currentC??NaN,' °C',0)} · thr {num((ops?.thermal?.hosts||[]).find(row=>row.host===roles.monitor)?.throttleEvents1h??NaN,'',0)}</small>
 </Panel>
 {(ops?.queue||[]).length?<button className="finding" onClick={()=>openIncident(ops!.queue[0].id)}><b className={ops!.queue[0].severity==='P1'||ops!.queue[0].severity==='P2'?'bad':'warn'}>{(ops!.queueTotal??ops!.queue.length)} operational {(ops!.queueTotal??ops!.queue.length)===1?'finding':'findings'}</b><span>{ops!.queue[0].severity} · {ops!.queue[0].title}</span><span>Actions ↗</span></button>:<button className="finding" onClick={()=>go(14)}><b className={issues.length?'warn':''}>{issues.length} {issues.length===1?'finding':'findings'}</b><span>{issues.length?issues[0].join('  ·  '):'No active findings in reporting sources'}</span><span>Alerts ↗</span></button>}
 </div>
 case 3:return <ComputeView compute={compute} detail={computeDetail} setDetail={setComputeDetail}/>
 case 4:return <>{context(['reliability'])}{table(['Host · filtered interfaces','Receive · Mb/s','Transmit · Mb/s','Scrape age'],hosts.map(h=>[h,num(node(h).rx,'',3),num(node(h).tx,'',3),age(now-(find(h)?.stamp??NaN))]))}</>
 case 5:return <Storage rows={stores} primary={roles.storage} nas={roles.nas} uptime={uptime} secondary={roles.secondary}/>
 case 6:return <div className="services">{targets.map(t=><section key={t.job+t.host}><strong>{t.host}<Tag s={t.state}/></strong><small>{t.job} · {age(now-t.stamp)}</small></section>)}</div>
 case 7:return <div className="three"><Tile name="Home Assistant" value={state(roles.automation,'homeassistant')} hint={roles.automation+" · scrape status"}/><Tile name="Entity availability" value={num(home.available)+' / '+num(home.entities)} hint="Reported available / total"/><Tile name="Binary sensors" value={num(home.binary)} hint="Reporting series"/></div>
 case 8:return table(['cAdvisor','Scrape','Image series','CPU cores · 2m','Working set'],targets.filter(t=>t.job==='cadvisor').map(t=>t.host).map(h=>{const s=state(h,'cadvisor'),v=s==='up'?stats(h):{};return [h,<Tag s={s}/>,num(v.count),num(v.cores,'',2),num(v.working,' GiB',2)]}))
 case 9:return <div className="three"><Tile name={roles.ai+" · host"} value={state(roles.ai)} hint="Inference service unmonitored"/><Tile name="CPU / memory" value={num(ai.cpu,'%')+' / '+num(ai.ram,'%')} hint={'Load  '+num(ai.load,'',2)}/><Tile name="Peak hwmon sensor" value={num(ai.temp,' °C',1)} hint="Hailo telemetry unavailable"/></div>
 case 10:return ha&&d?.power.length?<div className="power">{d.power.map(([name,v],i)=><section key={i}><small>{name}</small><strong>{num(v,' W',1)}</strong></section>)}</div>:<h2>No current Home Assistant power readings</h2>
 case 11:return <>{context(['security','coverage'])}{checks('security','security',[
   ['APT updates',({m})=>Number.isFinite(m.updates)?num(m.updates):null],
   ['Reboot',({m})=>Number.isFinite(m.reboot)?mark(m.reboot,1,'No','Due'):null],
   ['Clock',({m})=>Number.isFinite(m.clock)?mark(m.clock,0,'Synced','Unsynced'):null],
   ['Textfile',({m})=>Number.isFinite(m.fileError)?mark(m.fileError,1,'OK','Error'):null],
   ['SSH − / + · 15m',({failures,accepted})=>[failures,accepted].some(Number.isFinite)?<>{metric(failures,5)} / {num(accepted)}</>:null]
 ])}</>
 case 12:return <>{context(['maintenance','environmental'])}<div className="legend">{(ops?.maintenance||[]).length?`Maintenance ${(ops?.maintenance||[]).map(row=>`${row.target} ${row.state}${row.synthetic?' · SYNTHETIC':''}`).join(' · ')}`:'No operator maintenance records · failed scrapes are not planned maintenance'} · Bertha {(ops?.thermal?.hosts||[]).find(row=>row.host===roles.monitor)?.freshness||'unknown'} · peak {num((ops?.thermal?.hosts||[]).find(row=>row.host===roles.monitor)?.peakC??NaN,' C',1)}</div>{checks('resilience','resilience',[
   ['Root free',({m})=>Number.isFinite(m.freeRoot)?<span className={m.freeRoot<10?'bad':''}>{num(m.freeRoot,'%')}</span>:null],
   ['Root mode',({m})=>Number.isFinite(m.readonly)?mark(m.readonly,1,'RW','RO'):null],
   ['OOM · 1h',({m})=>Number.isFinite(m.oom)?metric(m.oom,1):null],
   ['Failed units',({m})=>Number.isFinite(m.failed)?metric(m.failed,1):null],
   ['Conntrack',({m})=>Number.isFinite(m.ct)?metric(m.ct,85,'%'):null],
   ['NIC errs · 1h',({m})=>Number.isFinite(m.linkErrors)?metric(m.linkErrors,1):null]
 ])}</>
 case 13:return <>{context(['protection'])}<div className="legend">Backup evidence {ops?.backup?.backupEvidence||'unknown'} · Restore {ops?.backup?.restoreVerification||'unknown'} · HA {ops?.backup?.homeAssistant?.homeAssistant||'unknown'} · {ops?.backup?.homeAssistant?.note||'Checksums do not prove recoverability'}</div>{checks('security','recovery',[
   ['Backup evidence',({h,m})=>{
     const row=(ops?.backup?.hosts||[]).find(item=>item.host===h)
     if(row)return <span className={row.state==='restore-tested'||row.state==='completed'?'good':'warn'}>{row.state}{row.observedAt?` · ${age(now-row.observedAt)}`:''}</span>
     return evidence(m.backupAt,36*3600) || <b className="warn">Evidence unavailable</b>
   }],
   ['Restore evidence',({h,m})=>{
     const row=(ops?.backup?.hosts||[]).find(item=>item.host===h)
     if(row?.state==='restore-tested')return evidence(m.restoreAt,90*86400)
     if(Number.isFinite(m.restoreAt))return evidence(m.restoreAt,90*86400)
     return <b className="warn">Restore unverified</b>
   }]
 ])}</>
 case 14:return <><div className="legend">Prometheus alerts and local findings · {covered} / {hosts.length*5} security checks reporting</div>{issues.length?table(['Source','Host or check','State'],issues.map(([x,y,s])=>[x,y,<Tag s={s}/>])):<h2>No active findings in reporting sources</h2>}</>
 case 15:return <>
 <div className="legend">This session · last {age((history.at(-1)?.at??0)-(history[0]?.at??0))} of 10m · reporting hosts only · network totals scale independently</div>
 <div className="charts">{signals.map(k=><Signal key={k} name={k} current={current[k]} history={history} large/>)}</div></>
 case 16:{
   if(!focus)return <h2>No Linux hosts configured</h2>
   const m=sourceDown?(stats(focus)||{}):node(focus)
   const fleet=(ops?.fleet?.hosts||[]).find(row=>row.host===focus)
   const thermal=(ops?.thermal?.hosts||[]).find(row=>row.host===focus)
   const last=fleet?.lastSuccessfulObservation
   return <div className="hosts">
    <div className="picker">{(ops?.fleet?.hosts||hosts.map(h=>({host:h,displayState:state(h)}))).map(h=><button key={h.host} aria-pressed={h.host===focus} onClick={()=>choose(h.host)}>{h.host}<Tag s={h.displayState||state(h.host)}/></button>)}</div>
    {fleet?.observedAvailability!=='online'&&!sourceDown&&state(focus)!=='up'?<article><h2>{focus}<Tag s={fleet?.displayState||state(focus)}/></h2><p>Desired {fleet?.desiredState||'unknown'} · observed {fleet?.observedAvailability||'unknown'}</p><p>Monitoring {fleet?.monitoringState||'unknown'}</p><p>Last success {last?.at?age(now-last.at)+' ago':'unknown'}</p><p>Provenance {(fleet?.provenance||[]).join(', ')||'unknown'}</p></article>:<>
    <article><h2>{focus}</h2><p>Desired <em>{fleet?.desiredState||'in-service'}</em></p><p>Observed <em>{fleet?.observedAvailability||state(focus)}</em></p>
    <p>CPU <Meter v={m.cpu}/></p><p>Memory <Meter v={m.ram}/></p>
    <p>CPU package <em>{thermal?.currentC!=null?num(thermal.currentC,' °C',1):sourceDown?`stale ${num(last?.temp??NaN,' °C',1)}`:'unknown'}</em></p>
    <p>6h peak / ≥policy <em>{num(thermal?.peakC??NaN,' °C',1)} · {num(thermal?.minutesAbove??NaN,' min')}</em></p>
    <p>Throttle events 1h <em>{thermal?.throttleEvents1h==null?'unknown':num(thermal.throttleEvents1h)}</em></p>
    <p>Throttle duration <em>{thermal?.durationAvailable?num(thermal.throttleSeconds1h??NaN,' s',1):'not collected'}</em></p>
    <p>Fan RPM <em>{thermal?.fanAvailable && Number(m.fan)>0?num(m.fan):'not reported'}</em></p></article>
    <article><h2>Disk, time, provenance</h2><p>Root free <em>{num(m.freeRoot,'%')}</em></p><p>Root mode <em>{mark(m.readonly,1,'Read/write','Read only')}</em></p>
    <p>Clock sync <em>{m.clock===1?'Synced':m.clock===0?'Unsynced':'unknown'}</em></p>
    <p>Clock offset <em>{Number.isFinite(m.clockOffset)?num(m.clockOffset,' s',3):'unknown'}</em></p>
    <p>Measurements <em>{fleet?.currentMeasurements|| (sourceDown?'stale':'unknown')}</em></p>
    <p>Provenance <em>{(fleet?.provenance||[]).join(', ')||'snapshot'}</em></p>
    <p>CPU sensor <em>{thermal?.sensor||'unknown'}{thermal?.packageConflict?` · conflict ${(thermal.alternatePackage||[]).map(row=>`${row.sensor||'package'} ${num(row.value??NaN,' °C',1)}`).join(', ')}`:''}</em></p>
    {(ops?.maintenance||[]).filter(row=>row.target===focus).map(row=><p key={row.id}>Maintenance <em>{row.state}{row.synthetic?' · SYNTHETIC':''}</em></p>)}
    </article></>}
   </div>
 }
 case 17:{
   const ordered=[...targets].sort((a,b)=>Number(a.state==='up')-Number(b.state==='up')||(b.seconds||0)-(a.seconds||0))
   const split=Math.ceil(ordered.length/2)
   return <div className="scrapes">{[ordered.slice(0,split),ordered.slice(split)].map((group,i)=>
    <div key={i}>{table(['Target / job','State','Time','Samples','Age / cycle'],group.map(t=>[
     <span className="identity">{t.host}<small>{t.job}</small></span>,<Tag s={t.state}/>,
     num(t.seconds*1000,' ms',1),num(t.samples),age(now-t.stamp)+' / '+age(t.interval)
    ]))}</div>)}</div>
 }
 default:return <><div className="legend">Prometheus alerts and local findings · {covered} / {hosts.length*5} security checks reporting</div>{issues.length?table(['Source','Host or check','State'],issues.map(([x,y,s])=>[x,y,<Tag s={s}/>])):<h2>No active findings in reporting sources</h2>}</>
 }}
 return <><header><h1><svg width="32" height="30" viewBox="0 0 32 30" fill="none" stroke="currentColor" strokeWidth="3"><path d="M2 27V11l7-6 7 6v16M16 11l7-6 7 6v16M2 19h28"/></svg> GAMEHENDGE</h1><h2>{pages[page]}</h2><button className="quick" onClick={()=>go(0)}>Ops</button><button className="quick" onClick={()=>{inspect('');go(1)}}>Actions</button><button className="quick" onClick={()=>go(5)}>Storage</button><button className="quick" onClick={()=>go(16)}>Hosts</button><button className={'quick '+(queueTotal?'warn':'')} onClick={()=>{inspect('');go(1)}}>Queue {d?queueTotal:'—'}</button><button className="quick menu" aria-expanded={menu} onClick={()=>toggle(!menu)}>{menu?"Close":"All views"}</button><span className={summary==='Data live'?'good':'warn'}>● {summary} {d?age(Math.max(0,now-(d.lastSuccessfulAt||d.at))):''}</span><time>{formatEasternClock(now)}</time></header>
 <main key={menu?'menu':page} className={d&&(d.fixtureLabel||sourceDown||offline)?'bannered':''}>{menu?<div className="views">{pages.map((name,i)=><button key={name} className={i===page?'active':''} onClick={()=>go(i)}>{name}</button>)}</div>:d&&!d.roles?<article><h2>Console update required</h2><p>The running API lacks host roles. Upgrade the service and refresh this page.</p></article>:d?<>{(d.fixtureLabel||sourceDown||offline)?<div className="legend warn">{[d.fixtureLabel, sourceDown?'Prometheus unavailable · last-known observations are stale · fleet is not confirmed down':null, offline?'Console API offline · showing last snapshot':null].filter(Boolean).join(' · ')}</div>:null}{body()}</>:<article><h2>{summary}</h2><p>Waiting for a fresh snapshot · automatic retry</p></article>}</main>
 <nav onTouchStart={e=>{const t=e.touches[0];start.current=e.touches.length===1?[t.clientX,t.clientY]:null}}
 onTouchMove={e=>{if(e.touches.length!==1)start.current=null}} onTouchCancel={()=>start.current=null}
 onTouchEnd={e=>{if(!start.current)return;const [x,y]=start.current;start.current=null;const t=e.changedTouches[0],dx=t.clientX-x;if(Math.abs(dx)>Math.max(40,Math.abs(t.clientY-y))){e.preventDefault();rotate(dx>0?-1:1)}}}>
 <button aria-label="Previous tabs" onClick={()=>rotate(-1)}>‹</button>{[0,1,2,3].map(i=>{const n=(offset+i)%pages.length;return <button key={n} className={page===n?'active':''} onClick={()=>{toggle(false);select(n)}}>{pages[n]}</button>})}<button aria-label="Next tabs" onClick={()=>rotate(1)}>›</button></nav></>
}
const root=document.getElementById('root')
if(root)createRoot(root).render(<Console/>)
