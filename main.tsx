import {useState,useEffect,useRef,Fragment} from 'react'
import {createRoot} from 'react-dom/client'
import './style.css'

export const pages=['Overview','Compute','Network','Storage','Services','IoT','Containers','AI','Power','Alerts']
type Target={job:string;host:string;state:string;seconds:number;samples:number;stamp:number;interval:number}
type Snapshot={roles:Record<string,string>;targets:Target[];at:number;stats:Record<string,Record<string,number>>;errors:string[];alerts:string[][];power:[string,number][]}
const num=(v:number,unit='',digits=0)=>Number.isFinite(v)?v.toFixed(digits)+unit:'—'
const age=(s:number)=>!Number.isFinite(s)||s<0?'—':s>=86400?num(Math.floor(s/86400),'d ')+num(Math.floor(s/3600)%24,'h'):s>=3600?num(Math.floor(s/3600),'h ')+num(Math.floor(s/60)%60,'m'):s>=60?num(Math.floor(s/60),'m ')+num(Math.floor(s)%60,'s'):num(s,'s')
const flag=(n:number)=>n===1?'Pass':n===0?'Failed':'Unknown'
const tone=(s:string)=>s==='up'?'good':s==='down'?'bad':'warn'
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
 const rotate=(d:number)=>shift(n=>(n+d+10)%10)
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
 const pool=recent(z.zfsAt||z.storageAt)?z:{}
 const smart=recent(z.storageAt)?z:{}
 const poolState=pool.online===1?'Online':pool.online===0?'Not online':'Unknown'
 const ha=state(roles.automation,'homeassistant')==='up'
 const home=ha?stats('home'):{}
 const a=stats(roles.ai),ai=state(roles.ai)==='up'?a:{}
 const alerts=d?.alerts||[], broken=targets.filter(t=>t.state!=='up')
 const issues=[...broken.map(t=>[t.host,t.job,t.state]),...alerts,...(d?.errors||[]).map(g=>[g,'PromQL','error'])]
 if(pool.online===0)issues.push([roles.storage,'ZFS','not online'])
 if(smart.smart===0||smart.collected===0||smart.pending>0)issues.push([roles.storage,'SMART','inspect disks'])
 if(pool.checksum>0||pool.read>0||pool.write>0)issues.push([roles.storage,'ZFS counters','inspect'])
 if(!Number.isFinite(pool.online)||!Number.isFinite(smart.smart))issues.push([roles.storage,'Storage collector','missing / stale'])
 if(nas==='up'&&uptime==='—')issues.push([roles.nas,'Agent uptime','missing'])
 const summary=offline?'API offline':stale?'Stale':!d?'Connecting':d.errors.includes('targets')?'Prometheus error':d.errors.length?'Partial':broken.length?'Check targets':'Connected'
 const table=(headers:string[],rows:React.ReactNode[][])=><div className="table" style={{gridTemplateColumns:'1.35fr '+ '1fr '.repeat(headers.length-1)}}>{headers.map(x=><small key={x}>{x}</small>)}{rows.map((r,i)=><Fragment key={i}>{r.map((v,j)=><span key={j}>{v}</span>)}</Fragment>)}</div>
 const body=()=>{
 switch(page){
 case 0:return <div className="six">
 <Tile name="Scrape targets" value={d?.errors.includes('targets')?'Unknown':(targets.length-broken.length)+' / '+targets.length} kind={broken.length?'warn':'good'} hint={roles.monitor+" · Prometheus"} click={()=>go(4)}/>
 <Tile name="Compute" value={hosts.filter(h=>state(h)==='up').length+' / '+hosts.length} hint="Linux hosts reporting" click={()=>go(1)}/>
 <Tile name="Attention" value={String(issues.length)} kind={issues.length?'warn':'good'} hint="Alerts and local checks" click={()=>go(9)}/>
 <Tile name={roles.storage+" · ZFS"} value={poolState} hint={num(pool.free/2**40,' TiB free',2)} click={()=>go(3)}/>
 <Tile name={roles.nas+" · SNMP"} value={nas} kind={tone(nas)} hint={'Agent uptime  '+uptime} click={()=>go(3)}/>
 <Tile name="Home Assistant" value={num(home.available)+' / '+num(home.entities)} hint="Entities available" click={()=>go(5)}/>
 </div>
 case 1:return table(['Host','Scrape','CPU · 2m','Memory','Load · 1m','Uptime'],hosts.map(h=>[h,<Tag s={state(h)}/>,<Meter v={node(h).cpu}/>,<Meter v={node(h).ram}/>,num(node(h).load,'',2),age(node(h).boot)]))
 case 2:return table(['Host · filtered interfaces','Receive · Mb/s','Transmit · Mb/s','Scrape age'],hosts.map(h=>[h,num(node(h).rx,'',3),num(node(h).tx,'',3),age(now-(find(h)?.stamp??NaN))]))
 case 3:return <div className="three">
 <article><h2>{roles.storage} <Tag s={state(roles.storage)}/></h2>
 <p>ZFS pools <em>{poolState}</em></p><p>Free / total TiB <em>{num(pool.free/2**40,'',2)} / {num(pool.size/2**40,'',2)}</em></p>
 <p>Read / write / checksum <em>{[pool.read,pool.write,pool.checksum].map(x=>num(x)).join(' / ')}</em></p>
 <p>SMART / collection <em>{flag(smart.smart)} / {flag(smart.collected)}</em></p>
 <p>Pending / hottest <em>{num(smart.pending)} / {num(smart.hot,' °C')}</em></p>
 <small>Collector age · {age(now-z.storageAt)}</small></article>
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
 default:return issues.length?table(['Source','Host or check','State'],issues.map(([x,y,s])=>[x,y,<Tag s={s}/>])):<h2>No firing or pending alerts or local checks requiring attention</h2>
 }}
 return <><header><h1><svg width="32" height="30" viewBox="0 0 32 30" fill="none" stroke="currentColor" strokeWidth="3"><path d="M2 27V11l7-6 7 6v16M16 11l7-6 7 6v16M2 19h28"/></svg> GAMEHENDGE</h1><h2>{pages[page]}</h2><span className={summary==='Connected'?'good':'warn'}>● {summary}</span><time>{new Date(now*1000).toLocaleTimeString('en-US',{hour12:false})}</time></header>
 <main key={page}>{d?body():<article><h2>{summary}</h2><p>Waiting for a fresh snapshot · automatic retry</p></article>}</main>
 <nav onTouchStart={e=>{const t=e.touches[0];start.current=e.touches.length===1?[t.clientX,t.clientY]:null}}
 onTouchMove={e=>{if(e.touches.length!==1)start.current=null}} onTouchCancel={()=>start.current=null}
 onTouchEnd={e=>{if(!start.current)return;const [x,y]=start.current;start.current=null;const t=e.changedTouches[0],dx=t.clientX-x;if(Math.abs(dx)>Math.max(40,Math.abs(t.clientY-y))){e.preventDefault();rotate(dx>0?-1:1)}}}>
 <button aria-label="Previous tabs" onClick={()=>rotate(-1)}>‹</button>{[0,1,2,3].map(i=>{const n=(offset+i)%10;return <button key={n} className={page===n?'active':''} onClick={()=>select(n)}>{pages[n]}</button>})}<button aria-label="Next tabs" onClick={()=>rotate(1)}>›</button></nav></>
}
const root=document.getElementById('root')
if(root)createRoot(root).render(<Console/>)
