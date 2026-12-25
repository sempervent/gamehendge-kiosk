import {useState,useEffect,useRef,Fragment} from 'react'
import {createRoot} from 'react-dom/client'
import './style.css'

export const pages=['Overview','Compute','Network','Storage','Services','IoT','Containers','AI','Power','Security','Resilience','Recovery','Alerts']
type Target={job:string;host:string;state:string;seconds:number;samples:number;stamp:number;interval:number}
type Snapshot={zfsSource?:string;roles:Record<string,string>;targets:Target[];at:number;stats:Record<string,Record<string,number>>;errors:string[];alerts:string[][];power:[string,number][]}
const num=(v:number,unit='',digits=0)=>Number.isFinite(v)?v.toFixed(digits)+unit:'—'
const age=(s:number)=>!Number.isFinite(s)||s<0?'—':s>=86400?num(Math.floor(s/86400),'d ')+num(Math.floor(s/3600)%24,'h'):s>=3600?num(Math.floor(s/3600),'h ')+num(Math.floor(s/60)%60,'m'):s>=60?num(Math.floor(s/60),'m ')+num(Math.floor(s)%60,'s'):num(s,'s')
const flag=(n:number)=>n===1?'Pass':n===0?'Failed':'Unknown'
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
 const go=(n:number)=>{select(n);shift(Math.max(0,n-1))}
 const stale=data&&(now-data.at>55||now-data.at < -30)
 const d=stale||offline?undefined:data
 const targets=(d?.targets||[]).map(t=>t.state==='up'&&now-t.stamp>2*t.interval+30?{...t,state:'stale'}:t)
 const roles=d?.roles||{}
 const hosts=targets.filter(t=>t.job==='node-exporter').map(t=>t.host)
 const find=(host:string,job='node-exporter')=>targets.find(t=>t.host===host&&t.job===job)
 const state=(h:string,j?:string)=>find(h,j)?.state||'unknown'
 const stats=(h:string)=>d?.stats[h]||{}
 const node=(h:string)=>state(h)==='up'?stats(h):{}
 const nasTarget=find(roles.nas,'qnap'),nas=state(roles.nas,'qnap'),ex=state(roles.monitor,'snmp-exporter')
 const q=nas==='up'?stats('nas'):{}
 const uptime=Math.abs(q.uptimeStamp-(nasTarget?.stamp||0))<5?age(q.uptime):'—'
 const z=state(roles.storage)==='up'?stats('storage'):{}
 const recent=(t:number)=>now-t>=-30&&now-t<900
 const poolAt=storageTime(z,d?.zfsSource)
 const pool=recent(poolAt)?z:{}
 const smart=recent(z.storageAt)?z:{}
 const poolState=pool.online===1?'Online':pool.online===0?'Not online':'Unknown'
 const ha=state(roles.automation,'homeassistant')==='up'
 const home=ha?stats('home'):{}
 const a=stats(roles.ai),ai=state(roles.ai)==='up'?a:{}
 const alerts=d?.alerts||[], broken=targets.filter(t=>t.state!=='up')
 const issues=[...broken.map(t=>[t.host,t.job,t.state]),...alerts,...(d?.errors||[]).map(g=>[g,'PromQL','error'])]
 const security=hosts.map(h=>{
   const m=node(h)
   const auth=now-m.authAt>=-30&&now-m.authAt<=300&&m.fileError!==1
   const failures=auth?m.authFails:NaN, accepted=auth?m.authAccepted:NaN
   const coverage=[m.updates,m.reboot,m.clock,m.fileError,failures].filter(Number.isFinite).length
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
 if(!Number.isFinite(pool.online))issue(roles.storage,'ZFS collector',!Number.isFinite(poolAt)?'no timestamp':recent(poolAt)?'no pool metric':now<poolAt?'clock skew':'stale '+age(now-poolAt))
 if(!Number.isFinite(smart.smart))issue(roles.storage,'SMART collector',!Number.isFinite(z.storageAt)?'no timestamp':recent(z.storageAt)?'no health metric':now<z.storageAt?'clock skew':'stale '+age(now-z.storageAt))
 if(nas==='up'&&uptime==='—')issues.push([roles.nas,'Agent uptime','missing'])
 const summary=offline?'API offline':stale?'Stale':!d?'Connecting':d.errors.includes('targets')?'Prometheus error':d.errors.length?'Partial':broken.length?'Check targets':'Data live'
 const table=(headers:string[],rows:React.ReactNode[][])=><div className="table" style={{gridTemplateColumns:'1.35fr '+ '1fr '.repeat(headers.length-1)}}>{headers.map(x=><small key={x}>{x}</small>)}{rows.map((r,i)=><Fragment key={i}>{r.map((v,j)=><span key={j}>{v}</span>)}</Fragment>)}</div>
 const body=()=>{
 switch(page){
 case 0:return <div className="six">
 <Tile name="Scrape targets" value={d?.errors.includes('targets')?'Unknown':(targets.length-broken.length)+' / '+targets.length} kind={broken.length?'warn':'good'} hint={roles.monitor+" · Prometheus"} click={()=>go(4)}/>
 <Tile name="Compute" value={hosts.filter(h=>state(h)==='up').length+' / '+hosts.length} hint="Linux hosts reporting" click={()=>go(1)}/>
 <Tile name="Attention" value={String(issues.length)} kind={issues.length?'warn':'good'} hint="Alerts and local checks" click={()=>go(12)}/>
 <Tile name={roles.storage+" · ZFS"} value={poolState} hint={num(pool.free/2**40,' TiB free',2)} click={()=>go(3)}/>
 <Tile name={roles.nas+" · SNMP"} value={nas} kind={tone(nas)} hint={'Agent uptime  '+uptime} click={()=>go(3)}/>
 <Tile name="Security coverage" value={covered+' / '+hosts.length*5} hint="Reported host checks · tap for gaps" kind={covered<hosts.length*5?'warn':''} click={()=>go(9)}/>
 </div>
 case 1:return table(['Host','Scrape','CPU · 2m','Memory','Load · 1m','Uptime'],hosts.map(h=>[h,<Tag s={state(h)}/>,<Meter v={node(h).cpu}/>,<Meter v={node(h).ram}/>,num(node(h).load,'',2),age(node(h).boot)]))
 case 2:return table(['Host · filtered interfaces','Receive · Mb/s','Transmit · Mb/s','Scrape age'],hosts.map(h=>[h,num(node(h).rx,'',3),num(node(h).tx,'',3),age(now-(find(h)?.stamp??NaN))]))
 case 3:return <div className="three">
 <article><h2>{roles.storage} <Tag s={state(roles.storage)}/></h2>
 <p>ZFS pools <em>{poolState}</em></p><p>Free / total TiB <em>{num(pool.free/2**40,'',2)} / {num(pool.size/2**40,'',2)}</em></p>
 <p>Read / write / checksum <em>{[pool.read,pool.write,pool.checksum].map(x=>num(x)).join(' / ')}</em></p>
 <p>SMART / collection <em>{flag(smart.smart)} / {flag(smart.collected)}</em></p>
 <p>Pending / hottest <em>{num(smart.pending)} / {num(smart.hot,' °C')}</em></p>
 <small>ZFS {age(now-poolAt)} · SMART {age(now-z.storageAt)} · Dataset {num(pool.available/2**40," TiB",1)}</small></article>
 <article><h2>{roles.nas} <Tag s={nas}/></h2>
 <p>Exporter <Tag s={ex}/></p><p>Agent uptime <em>{uptime}</em></p>
 <p>Scrape <em>{nas==='up'?num((nasTarget?.seconds??NaN)*1000,' ms',2):'—'}</em></p>
 <p>Samples / retries <em>{nas==='up'?num(nasTarget!.samples):'—'} / {num(q.retries)}</em></p>
 <p>Sample age <em>{age(now-(nasTarget?.stamp??NaN))}</em></p><small>RAID and capacity unavailable</small></article>
 <article><h2>{roles.secondary} <b className="warn">Unmonitored</b></h2><p>No target in inventory</p><small>Drive and array state unknown</small></article></div>
 case 4:return <div className="services">{targets.map(t=><section key={t.job+t.host}><strong>{t.host}<Tag s={t.state}/></strong><small>{t.job} · {age(now-t.stamp)}</small></section>)}</div>
 case 5:return <div className="three"><Tile name="Home Assistant" value={state(roles.automation,'homeassistant')} hint={roles.automation+" · scrape status"}/><Tile name="Entity availability" value={num(home.available)+' / '+num(home.entities)} hint="Reported available / total"/><Tile name="Binary sensors" value={num(home.binary)} hint="Reporting series"/></div>
 case 6:return table(['cAdvisor','Scrape','Image series','CPU cores · 2m','Working set'],targets.filter(t=>t.job==='cadvisor').map(t=>t.host).map(h=>{const s=state(h,'cadvisor'),v=s==='up'?stats(h):{};return [h,<Tag s={s}/>,num(v.count),num(v.cores,'',2),num(v.working,' GiB',2)]}))
 case 7:return <div className="three"><Tile name={roles.ai+" · host"} value={state(roles.ai)} hint="Inference service unmonitored"/><Tile name="CPU / memory" value={num(ai.cpu,'%')+' / '+num(ai.ram,'%')} hint={'Load  '+num(ai.load,'',2)}/><Tile name="Peak hwmon sensor" value={num(ai.temp,' °C',1)} hint="Hailo telemetry unavailable"/></div>
 case 8:return ha&&d?.power.length?<div className="power">{d.power.map(([name,v],i)=><section key={i}><small>{name}</small><strong>{num(v,' W',1)}</strong></section>)}</div>:<h2>No current Home Assistant power readings</h2>
 case 9:return <><div className="legend">SSH failures / accepts in 15m · APT includes all updates · dash means unknown</div>{table(['Host','APT','Reboot','Clock','Textfile','SSH − / +'],security.map(({h,m,failures,accepted})=>[h,num(m.updates),mark(m.reboot,1,'No','Due'),mark(m.clock,0,'Synced','Unsynced'),mark(m.fileError,1,'OK','Error'),<>{metric(failures,5)} / {num(accepted)}</>]))}</>
 case 10:return <>{table(['Host','Root free','Root mode','OOM · 1h','Failed units','Conntrack','NIC errs · 1h'],security.map(({h,m})=>[h,<span className={m.freeRoot<10?'bad':''}>{num(m.freeRoot,'%')}</span>,mark(m.readonly,1,'RW','RO'),metric(m.oom,1),metric(m.failed,1),metric(m.ct,85,'%'),metric(m.linkErrors,1)]))}</>
 case 11:return <><div className="legend">Reported evidence only · backup goal 36h · verified restore goal 90 days</div>{table(['Host','Last backup','Last restore test','Evidence'],security.map(({h,m})=>[h,age(now-m.backupAt),age(now-m.restoreAt),!Number.isFinite(m.backupAt)||!Number.isFinite(m.restoreAt)?'Incomplete':now<m.backupAt||now<m.restoreAt?'Clock skew':now-m.backupAt>129600||now-m.restoreAt>7776000?'Overdue':'Within goals']))}</>
 default:return <><div className="legend">Local checks and Prometheus alerts · {hosts.length*5-covered} host checks unknown · {security.filter(r=>!Number.isFinite(r.m.restoreAt)).length} hosts without restore evidence</div>{issues.length?table(['Source','Host or check','State'],issues.map(([x,y,s])=>[x,y,<Tag s={s}/>])):<h2>No active findings in reporting sources</h2>}</>
 }}
 return <><header><h1><svg width="32" height="30" viewBox="0 0 32 30" fill="none" stroke="currentColor" strokeWidth="3"><path d="M2 27V11l7-6 7 6v16M16 11l7-6 7 6v16M2 19h28"/></svg> GAMEHENDGE</h1><h2>{pages[page]}</h2><button className="quick" onClick={()=>go(0)}>Home</button><button className="quick" onClick={()=>go(9)}>Security</button><button className={'quick '+(issues.length?'warn':'')} onClick={()=>go(12)}>Alerts {d?issues.length:'—'}</button><span className={summary==='Data live'?'good':'warn'}>● {summary} {d?age(Math.max(0,now-d.at)):''}</span><time>{new Date(now*1000).toLocaleTimeString('en-US',{hour12:false})}</time></header>
 <main key={page}>{d?body():<article><h2>{summary}</h2><p>Waiting for a fresh snapshot · automatic retry</p></article>}</main>
 <nav onTouchStart={e=>{const t=e.touches[0];start.current=e.touches.length===1?[t.clientX,t.clientY]:null}}
 onTouchMove={e=>{if(e.touches.length!==1)start.current=null}} onTouchCancel={()=>start.current=null}
 onTouchEnd={e=>{if(!start.current)return;const [x,y]=start.current;start.current=null;const t=e.changedTouches[0],dx=t.clientX-x;if(Math.abs(dx)>Math.max(40,Math.abs(t.clientY-y))){e.preventDefault();rotate(dx>0?-1:1)}}}>
 <button aria-label="Previous tabs" onClick={()=>rotate(-1)}>‹</button>{[0,1,2,3].map(i=>{const n=(offset+i)%pages.length;return <button key={n} className={page===n?'active':''} onClick={()=>select(n)}>{pages[n]}</button>})}<button aria-label="Next tabs" onClick={()=>rotate(1)}>›</button></nav></>
}
const root=document.getElementById('root')
if(root)createRoot(root).render(<Console/>)
