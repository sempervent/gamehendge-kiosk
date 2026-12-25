import {useState,useEffect,useRef,Fragment} from 'react'
import {createRoot} from 'react-dom/client'
import {append,fleet,Panel,Signal,signals,type Sample} from './fleet'
import './style.css'

export const pages=['Overview','Compute','Network','Storage','Services','IoT','Containers','AI','Power','Security','Resilience','Recovery','Alerts','Trends','Hosts','Scrapes']
type Target={job:string;host:string;state:string;seconds:number;samples:number;stamp:number;interval:number}
type Snapshot={zfsSource?:string;roles:Record<string,string>;targets:Target[];at:number;stats:Record<string,Record<string,number>>;errors:string[];alerts:string[][];power:[string,number][]}
const num=(v:number,unit='',digits=0)=>Number.isFinite(v)?v.toFixed(digits)+unit:'—'
const age=(s:number)=>!Number.isFinite(s)||s<0?'—':s>=86400?num(Math.floor(s/86400),'d ')+num(Math.floor(s/3600)%24,'h'):s>=3600?num(Math.floor(s/3600),'h ')+num(Math.floor(s/60)%60,'m'):s>=60?num(Math.floor(s/60),'m ')+num(Math.floor(s)%60,'s'):num(s,'s')
const flag=(n:number)=>n===1?'Pass':n===0?'Failed':'—'
const tone=(s:string)=>s==='up'?'good':['down','firing','failed','read only','not online'].includes(s)?'bad':'warn'
export function storageTime(z:Record<string,number>,source='auto'){
 return source==='combined'?z.storageAt:source==='dedicated'?z.zfsAt:(z.zfsAt??z.storageAt)
}
const mark=(x:number,problem:number,normal:string,bad:string)=>x===problem?<b className="bad">{bad}</b>:x===1-problem?normal:'—'
const metric=(x:number,limit:number,unit='')=><span className={x>=limit?'warn':''}>{num(x,unit)}</span>
function Tag({s}:{s:string}){return <b className={tone(s)}>{s}</b>}
function Meter({v}:{v:number}){return <span className="meter">{num(v,'%')}<i><u style={{width:Math.min(100,Math.max(0,v||0))+'%'}}/></i></span>}
function Tile({name,value,hint,click,kind=''}:{name:string;value:string;hint:string;click?:()=>void;kind?:string}){
 return <button className="tile" disabled={!click} onClick={click}><small>{name}{click?' ↗':''}</small><strong className={kind}>{value}</strong><small>{hint}</small></button>
}
export function Console(){
 const [page,select]=useState(0),[offset,shift]=useState(0),[now,tick]=useState(Date.now()/1000)
 const [data,update]=useState<Snapshot>(),[offline,fail]=useState(false)
 const [menu,toggle]=useState(false),[selected,choose]=useState('')
 const [history,record]=useState<Sample[]>([])
 const start=useRef<number[]|null>(null)
 useEffect(()=>{
  let alive=true,timer:number
  const clock=setInterval(()=>tick(Date.now()/1000),1000)
  async function poll(){
    try{
      const r=await fetch('/api/status',{cache:'no-store',signal:AbortSignal.timeout(18000)})
      if(!r.ok)throw Error()
      const snapshot=await r.json()
      if(!snapshot.targets?.length)throw Error()
      if(alive){update(snapshot);fail(false)}
    }catch{if(alive)fail(true)}
    finally{if(alive)timer=window.setTimeout(poll,20000)}
  }
  poll();return ()=>{alive=false;clearInterval(clock);clearTimeout(timer)}
 },[])
 const rotate=(d:number)=>shift(n=>(n+d+pages.length)%pages.length)
 const go=(n:number)=>{toggle(false);select(n);shift(Math.max(0,n-1))}
 const stale=data&&(now-data.at>55||now-data.at < -30)
 const d=stale||offline?undefined:data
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
 const focus=hosts.includes(selected)?selected:hosts[0]
 const nasTarget=find(roles.nas,'qnap'),nas=state(roles.nas,'qnap'),ex=state(roles.monitor,'snmp-exporter')
 const q=nas==='up'?stats('nas'):{}
 const uptime=Math.abs(q.uptimeStamp-(nasTarget?.stamp||0))<5?age(q.uptime):'—'
 const z=state(roles.storage)==='up'?stats('storage'):{}
 const recent=(t:number)=>now-t>=-30&&now-t<900
 const poolAt=storageTime(z,d?.zfsSource)
 const pool=recent(poolAt)?z:{}
 const smart=recent(z.storageAt)?z:{}
 const poolState=pool.online===1?'Online':pool.online===0?'Not online':d?.errors.includes('storage')?'Query failed':state(roles.storage)!=='up'?'Host unavailable':!Number.isFinite(poolAt)?'No report':recent(poolAt)?'No pool data':now<poolAt?'Clock skew':'Stale'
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
 if(pool.online===0)issues.push([roles.storage,'ZFS','not online'])
 if(smart.smart===0||smart.collected===0||smart.pending>0)issues.push([roles.storage,'SMART','inspect disks'])
 if(pool.checksum>0||pool.read>0||pool.write>0)issues.push([roles.storage,'ZFS counters','inspect'])
 const storageUp=state(roles.storage)==='up'&&!d?.errors.includes('storage')
 if(storageUp&&!Number.isFinite(pool.online))issue(roles.storage,'ZFS collector',!Number.isFinite(poolAt)?'no timestamp':recent(poolAt)?'no pool metric':now<poolAt?'clock skew':'stale '+age(now-poolAt))
 if(storageUp&&!Number.isFinite(smart.smart))issue(roles.storage,'SMART collector',!Number.isFinite(z.storageAt)?'no timestamp':recent(z.storageAt)?'no health metric':now<z.storageAt?'clock skew':'stale '+age(now-z.storageAt))
 if(nas==='up'&&!d?.errors.includes('nas')&&uptime==='—')issues.push([roles.nas,'Agent uptime','missing'])
 const summary=offline?'API offline':stale?'Stale':!d?'Connecting':d.errors.includes('targets')?'Prometheus error':d.errors.length?'Partial':broken.length?'Check targets':'Data live'
 const table=(headers:string[],rows:React.ReactNode[][])=><div className="table" style={{gridTemplateColumns:page===15?"1.45fr 1fr 1fr .85fr 1.35fr":'1.35fr '+ '1fr '.repeat(headers.length-1)}}>{headers.map(x=><small key={x}>{x}</small>)}{rows.map((r,i)=><Fragment key={i}>{r.map((v,j)=><span key={j}>{v}</span>)}</Fragment>)}</div>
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
 const body=()=>{
 switch(page){
 case 0:return <div className="overview">
 <Panel title="Scrape targets" style="hero" open={()=>go(4)}>
   <strong className={broken.length||d?.errors.includes('targets')?'warn':'good'}>{d?.errors.includes('targets')?'Error':targets.length-broken.length}<span>/ {targets.length}</span></strong>
   <span className="segments">{targets.map(t=><i key={t.job+t.host} className={tone(t.state)} title={t.host+' · '+t.job+' · '+t.state}/>)}</span>
   <small>{hosts.filter(h=>state(h)==='up').length} / {hosts.length} Linux hosts · {roles.monitor}</small>
 </Panel>
 <Panel title="Host averages" open={()=>go(1)}><span className="pair">{signals.slice(0,2).map(k=><Signal key={k} name={k} current={current[k]} history={history}/>)}</span></Panel>
 <Panel title="Storage" open={()=>go(3)}>
   <span className="line">{roles.storage} · ZFS <b className={pool.online===0?'bad':pool.online===1?'good':'warn'}>{poolState}</b></span>
   <span className="line">{roles.nas} · SNMP <Tag s={nas}/></span>
   <small>Agent uptime · {uptime}</small>
 </Panel>
 <Panel title="Network · host totals" open={()=>go(13)}><span className="pair">{signals.slice(2).map(k=><Signal key={k} name={k} current={current[k]} history={history}/>)}</span></Panel>
 <Panel title="Security coverage" open={()=>go(9)}>
  <strong>{d?.errors.includes('security')?'Query failed':covered?covered+' / '+hosts.length*5:'No reports'}</strong>
  <small>Host checks reporting</small>
 </Panel>
 <button className="finding" onClick={()=>go(12)}><b className={issues.length?'warn':''}>{issues.length} {issues.length===1?'finding':'findings'}</b><span>{issues.length?issues[0].join('  ·  '):'No active findings in reporting sources'}</span><span>Alerts ↗</span></button>
 </div>
 case 1:return table(['Host','Scrape','CPU · 2m','Memory','Load · 1m','Uptime'],hosts.map(h=>[h,<Tag s={state(h)}/>,<Meter v={node(h).cpu}/>,<Meter v={node(h).ram}/>,num(node(h).load,'',2),age(node(h).boot)]))
 case 2:return table(['Host · filtered interfaces','Receive · Mb/s','Transmit · Mb/s','Scrape age'],hosts.map(h=>[h,num(node(h).rx,'',3),num(node(h).tx,'',3),age(now-(find(h)?.stamp??NaN))]))
 case 3:return <div className="three">
 <article><h2>{roles.storage} <Tag s={state(roles.storage)}/></h2>
 <p>ZFS pools <em>{poolState}</em></p>{recent(poolAt)&&<><p>Free / total TiB <em>{num(pool.free/2**40,'',2)} / {num(pool.size/2**40,'',2)}</em></p>
 <p>Read / write / checksum <em>{[pool.read,pool.write,pool.checksum].map(x=>num(x)).join(' / ')}</em></p>
 <p>Dataset available <em>{num(pool.available/2**40," TiB",1)}</em></p>
 <small>Pool report · {age(now-poolAt)}</small></>}</article>
 <article><h2>{roles.nas} <Tag s={nas}/></h2>
 <p>Exporter <Tag s={ex}/></p><p>Agent uptime <em>{uptime}</em></p>
 <p>Scrape <em>{nas==='up'?num((nasTarget?.seconds??NaN)*1000,' ms',2):'—'}</em></p>
 <p>Samples / retries <em>{nas==='up'?num(nasTarget!.samples):'—'} / {num(q.retries)}</em></p>
 <p>Sample age <em>{age(now-(nasTarget?.stamp??NaN))}</em></p><small>SNMP agent · uptime and scrape health</small></article>
 <article><h2>Disk health · {roles.storage}</h2>
 {recent(z.storageAt)?<>
 <p>SMART <em>{flag(smart.smart)}</em></p><p>Collection <em>{flag(smart.collected)}</em></p>
 <p>Pending sectors <em>{num(smart.pending)}</em></p><p>Hottest disk <em>{num(smart.hot,' °C')}</em></p>
 <small>Disk report · {age(now-z.storageAt)}</small></>:<p>{!storageUp?'Storage source unavailable':!Number.isFinite(z.storageAt)?'No SMART report':now<z.storageAt?'Clock skew':'Stale report · '+age(now-z.storageAt)}</p>}</article></div>
 case 4:return <div className="services">{targets.map(t=><section key={t.job+t.host}><strong>{t.host}<Tag s={t.state}/></strong><small>{t.job} · {age(now-t.stamp)}</small></section>)}</div>
 case 5:return <div className="three"><Tile name="Home Assistant" value={state(roles.automation,'homeassistant')} hint={roles.automation+" · scrape status"}/><Tile name="Entity availability" value={num(home.available)+' / '+num(home.entities)} hint="Reported available / total"/><Tile name="Binary sensors" value={num(home.binary)} hint="Reporting series"/></div>
 case 6:return table(['cAdvisor','Scrape','Image series','CPU cores · 2m','Working set'],targets.filter(t=>t.job==='cadvisor').map(t=>t.host).map(h=>{const s=state(h,'cadvisor'),v=s==='up'?stats(h):{};return [h,<Tag s={s}/>,num(v.count),num(v.cores,'',2),num(v.working,' GiB',2)]}))
 case 7:return <div className="three"><Tile name={roles.ai+" · host"} value={state(roles.ai)} hint="Inference service unmonitored"/><Tile name="CPU / memory" value={num(ai.cpu,'%')+' / '+num(ai.ram,'%')} hint={'Load  '+num(ai.load,'',2)}/><Tile name="Peak hwmon sensor" value={num(ai.temp,' °C',1)} hint="Hailo telemetry unavailable"/></div>
 case 8:return ha&&d?.power.length?<div className="power">{d.power.map(([name,v],i)=><section key={i}><small>{name}</small><strong>{num(v,' W',1)}</strong></section>)}</div>:<h2>No current Home Assistant power readings</h2>
 case 9:return checks('security','security',[
   ['APT updates',({m})=>Number.isFinite(m.updates)?num(m.updates):null],
   ['Reboot',({m})=>Number.isFinite(m.reboot)?mark(m.reboot,1,'No','Due'):null],
   ['Clock',({m})=>Number.isFinite(m.clock)?mark(m.clock,0,'Synced','Unsynced'):null],
   ['Textfile',({m})=>Number.isFinite(m.fileError)?mark(m.fileError,1,'OK','Error'):null],
   ['SSH − / + · 15m',({failures,accepted})=>[failures,accepted].some(Number.isFinite)?<>{metric(failures,5)} / {num(accepted)}</>:null]
 ])
 case 10:return checks('resilience','resilience',[
   ['Root free',({m})=>Number.isFinite(m.freeRoot)?<span className={m.freeRoot<10?'bad':''}>{num(m.freeRoot,'%')}</span>:null],
   ['Root mode',({m})=>Number.isFinite(m.readonly)?mark(m.readonly,1,'RW','RO'):null],
   ['OOM · 1h',({m})=>Number.isFinite(m.oom)?metric(m.oom,1):null],
   ['Failed units',({m})=>Number.isFinite(m.failed)?metric(m.failed,1):null],
   ['Conntrack',({m})=>Number.isFinite(m.ct)?metric(m.ct,85,'%'):null],
   ['NIC errs · 1h',({m})=>Number.isFinite(m.linkErrors)?metric(m.linkErrors,1):null]
 ])
 case 11:return checks('security','recovery',[
   ['Backup age · goal 36h',({m})=>evidence(m.backupAt,36*3600)],
   ['Restore test age · goal 90d',({m})=>evidence(m.restoreAt,90*86400)]
 ])
 case 13:return <>
 <div className="legend">This session · last {age((history.at(-1)?.at??0)-(history[0]?.at??0))} of 10m · reporting hosts only · network totals scale independently</div>
 <div className="charts">{signals.map(k=><Signal key={k} name={k} current={current[k]} history={history} large/>)}</div></>
 case 14:{
   if(!focus)return <h2>No Linux hosts configured</h2>
   const m=node(focus)
   return <div className="hosts">
    <div className="picker">{hosts.map(h=><button key={h} aria-pressed={h===focus} onClick={()=>choose(h)}>{h}<Tag s={state(h)}/></button>)}</div>
    {state(focus)!=='up'?<article><h2>{focus}<Tag s={state(focus)}/></h2><p>No current host readings</p></article>:<>
    <article><h2>{focus}</h2><p>CPU <Meter v={m.cpu}/></p><p>Memory <Meter v={m.ram}/></p>
    <p>Load · 1m <em>{num(m.load,'',2)}</em></p><p>Uptime <em>{age(m.boot)}</em></p><p>Peak sensor <em>{num(m.temp,' °C',1)}</em></p></article>
    <article><h2>Disk &amp; network</h2><p>Root free <em>{num(m.freeRoot,'%')}</em></p><p>Root mode <em>{mark(m.readonly,1,'Read/write','Read only')}</em></p>
    <p>Receive <em>{num(m.rx,' Mb/s',3)}</em></p><p>Transmit <em>{num(m.tx,' Mb/s',3)}</em></p><p>NIC errors · 1h <em>{num(m.linkErrors)}</em></p></article></>}
   </div>
 }
 case 15:{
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
 return <><header><h1><svg width="32" height="30" viewBox="0 0 32 30" fill="none" stroke="currentColor" strokeWidth="3"><path d="M2 27V11l7-6 7 6v16M16 11l7-6 7 6v16M2 19h28"/></svg> GAMEHENDGE</h1><h2>{pages[page]}</h2><button className="quick" onClick={()=>go(0)}>Home</button><button className="quick" onClick={()=>go(9)}>Security</button><button className={'quick '+(issues.length?'warn':'')} onClick={()=>go(12)}>Alerts {d?issues.length:'—'}</button><button className="quick menu" aria-expanded={menu} onClick={()=>toggle(!menu)}>{menu?"Close":"All views"}</button><span className={summary==='Data live'?'good':'warn'}>● {summary} {d?age(Math.max(0,now-d.at)):''}</span><time>{new Date(now*1000).toLocaleTimeString('en-US',{hour12:false})}</time></header>
 <main key={menu?'menu':page}>{menu?<div className="views">{pages.map((name,i)=><button key={name} className={i===page?'active':''} onClick={()=>go(i)}>{name}</button>)}</div>:d&&!d.roles?<article><h2>Console update required</h2><p>The running API lacks host roles. Upgrade the service and refresh this page.</p></article>:d?body():<article><h2>{summary}</h2><p>Waiting for a fresh snapshot · automatic retry</p></article>}</main>
 <nav onTouchStart={e=>{const t=e.touches[0];start.current=e.touches.length===1?[t.clientX,t.clientY]:null}}
 onTouchMove={e=>{if(e.touches.length!==1)start.current=null}} onTouchCancel={()=>start.current=null}
 onTouchEnd={e=>{if(!start.current)return;const [x,y]=start.current;start.current=null;const t=e.changedTouches[0],dx=t.clientX-x;if(Math.abs(dx)>Math.max(40,Math.abs(t.clientY-y))){e.preventDefault();rotate(dx>0?-1:1)}}}>
 <button aria-label="Previous tabs" onClick={()=>rotate(-1)}>‹</button>{[0,1,2,3].map(i=>{const n=(offset+i)%pages.length;return <button key={n} className={page===n?'active':''} onClick={()=>{toggle(false);select(n)}}>{pages[n]}</button>})}<button aria-label="Next tabs" onClick={()=>rotate(1)}>›</button></nav></>
}
const root=document.getElementById('root')
if(root)createRoot(root).render(<Console/>)
