import {useState} from 'react'
type Target={host:string;job:string;state:string;stamp:number;seconds:number;samples:number}
export type Store={host:string;job:string;kind:string;name:string;extra:string;fields:Record<string,number>;at?:number;source?:string;ambiguous?:boolean}
const bytes=(v:number)=>{
 if(!Number.isFinite(v)||v<0)return ''
 const i=Math.min(5,Math.max(0,Math.floor(Math.log2(v||1)/10)))
 return (v/1024**i).toFixed(i?2:0)+' '+['B','KiB','MiB','GiB','TiB','PiB'][i]
}
const age=(v:number)=>v< -30?'Clock ahead':v<60?Math.max(0,Math.floor(v))+'s':v<3600?Math.floor(v/60)+'m':v<86400?Math.floor(v/3600)+'h':Math.floor(v/86400)+'d'
const labels:Record<string,string>={read:'Read errors',write:'Write errors',checksum:'Checksum errors',pending:'Pending sectors',uncorrectable:'Uncorrectable',hot:'Temperature °C',hours:'Power-on hours',crc:'CRC errors',reallocated:'Reallocated sectors',state:'Reported state',allocated:'Allocated',present:'Member present',online:'Pool online',smart:'SMART passed',collected:'SMART collected',readonly:'Read only',ioError:'Mount error'}
export function inventory(items:Store[],targets:Target[],storage:string,now:number,errors:string[]){
 const rows=[...items]
 for(const t of targets){
   if(t.job!=='qnap'&&!(t.host===storage&&t.job==='node-exporter'))continue
   if(!items.some(r=>r.host===t.host&&r.job===t.job&&r.kind===(t.job==='qnap'?'Volume':'Pool')))
    rows.push({host:t.host,job:t.job,name:t.job==='qnap'?'NAS agent':'ZFS collector',kind:'Source',extra:'',fields:{}})
 }
 return rows.map(r=>{
  const t=targets.find(t=>t.host===r.host&&t.job===r.job)
  const f=r.fields, nas=r.job==='qnap',vendor=nas&&r.extra.startsWith('QNAP '),legacy=vendor&&typeof f.totalText==='string'&&typeof f.freeText==='string'
  const at=r.source?r.at:t?.stamp
  const elapsed=Number.isFinite(at)?now-at!:NaN
  let status='Partial',level=1,note='',show=true
  const source=r.source==='kioskAt'?'ZFS inventory':r.source==='storageAt'?'Storage writer':r.source==='zfsAt'?'ZFS writer':vendor?'QNAP SNMP':nas?'SNMP':'Node exporter'
  const state=String(f.state||'').trim().toUpperCase()
  const size=nas&&!vendor?f.blocks*f.units:f.size
  const free=nas&&!vendor?(f.blocks-f.usedBlocks)*f.units:f.free??f.available
  const valid=size>0&&free>=0&&free<=size&&(!nas||vendor||f.units>0)
  if(errors.includes('storage')||errors.includes('targets')){status='Query failed';level=2;show=false;note='Check Prometheus query errors.'}
  else if(t?.state!=='up'){status=t?.state||'No target';level=2;show=false;note='Check the target in Services.'}
  else if(r.kind==='Source'){status=nas?'Agent up':'No pool report';show=false;note=nas?'SNMP is reachable. No volume table was returned. Run the QNAP storage helper on the exporter host.':'No pool metrics returned. Check the ZFS textfile writer. Mount readings are independent.'}
  else if(r.ambiguous){status='Conflicting data';level=2;show=false;note='More than one value for this identity. Check exporter labels.'}
  else if(!Number.isFinite(elapsed)||elapsed< -30||(r.source&&elapsed>=900)){
    status=!Number.isFinite(elapsed)?'No timestamp':elapsed<0?'Clock skew':'Stale'
    level=2;show=false;note='Check '+(r.source==='kioskAt'?'gamehendge-kiosk-zfs.timer':r.source==='storageAt'?'gamehendge_storage_last_success_seconds':r.source==='zfsAt'?'gamehendge_zfs_collector_last_success_seconds':'the scrape timestamp')
  }
  else if(f.online===0||f.smart===0||f.present===0||f.ioError===1||['FAULTED','FAILED','ERROR','DEGRADED','OFFLINE','UNAVAIL','UNAVAILABLE','REMOVED','SUSPENDED','NOT READY'].includes(state)){status=state&&state!=='ONLINE'?state:'Fault';level=3}
  else if(f.collected===0||f.pending>0||f.uncorrectable>0||f.read>0||f.write>0||f.checksum>0){status='Inspect';level=2}
  else if(valid&&free/size<=.1){status='Low space';level=2}
  else if(vendor&&['READY','NORMAL','GOOD','HEALTHY','ONLINE'].includes(state)){status=state;level=0;note='Reported volume status · RAID health not measured.'}
  else if(state&&state!=='ONLINE'){status=state;level=2}
  else if(f.readonly===1){status='Read only'}
  else if(f.online===1||state==='ONLINE'||f.smart===1){status='Healthy';level=0}
  else if(valid&&r.kind==='Mount'&&f.ioError===0){status='Mounted';level=0}
  else if(valid||legacy||Number.isFinite(f.available)){status='Capacity';note='Capacity only · no array health signal.'}
  else if(f.present===1)status='Present'
  const details: [string,string][]=[]
  if(show){
    if(legacy){details.push(['Total (reported)',String(f.totalText)],['Free (reported)',String(f.freeText)])}
    else if(size>0)details.push(['Total',bytes(size)])
    if(valid||(!nas&&!Number.isFinite(size)&&free>=0))details.push([r.kind==='Mount'||r.kind==='Dataset'?'Available':'Free',bytes(free)])
    for(const [key,label] of Object.entries(labels))if(f[key]!=null)details.push([label,key==='allocated'?bytes(f[key]):['present','smart','online','collected','readonly','ioError'].includes(key)?f[key]===1?'Yes':'No':String(f[key])])
  }
  if(t&&Number.isFinite(t.seconds))details.push(['Scrape',(1000*t.seconds).toFixed(1)+' ms'])
  return {...r,id:JSON.stringify([r.host,r.job,r.kind,r.name,r.extra]),level,status,details,note,sourceName:source,age:Number.isFinite(elapsed)?age(elapsed):'',percent:valid&&show?100*(1-free/size):null}
 }).sort((a,b)=>b.level-a.level||a.host.localeCompare(b.host)||a.name.localeCompare(b.name))
}
type Rows=ReturnType<typeof inventory>
export function overall(rows:Rows){
 return rows.some(r=>r.level===3)?'Fault':rows.some(r=>r.level===2)?'Check':!rows.length?'No reports':rows.some(r=>r.kind==='Source'||r.status==='Partial')?'Limited':rows.some(r=>r.kind==='Volume'&&r.level===1)?'Capacity only':rows.some(r=>r.level===0)?'Healthy':'Limited'
}
export function Storage({rows,primary,nas,uptime}:{rows:Rows;primary:string;nas:string;uptime:string}){
 const [host,select]=useState(''),[id,pick]=useState('')
 const hosts=[...new Set([primary,nas,...rows.map(r=>r.host)])].filter(h=>rows.some(r=>r.host===h))
 const visible=rows.filter(r=>!host||!hosts.includes(host)||r.host===host)
 const focus=visible.find(r=>r.id===id)||visible[0]
 const tone=(n:number)=>['good','','warn','bad'][n]
 return <div className="stores">
  <aside>{['',...hosts].map(h=>{
    const part=h?rows.filter(r=>r.host===h):rows
    return <button key={h} aria-pressed={h===host} onClick={()=>{select(h);pick('')}}>{h||'All storage'}<small>{overall(part)} · {part.length} {part.length===1?'entry':'entries'}</small></button>
  })}</aside>
  <div className="storelist" key={host}>{visible.map(r=><button key={r.id} aria-pressed={focus===r} onClick={()=>pick(r.id)}>
    <span>{r.name}<small>{r.host} · {r.kind} {r.extra}</small></span>
    <span className={tone(r.level)}>{r.status}{r.percent!==null&&<small>{r.percent.toFixed(1)}% used</small>}</span>
  </button>)}</div>
  {focus?<article key={focus.id}><h2>{focus.name}</h2><small>{focus.host} · {focus.kind} {focus.extra}</small>
   <p>{focus.sourceName} {focus.age}<b className={tone(focus.level)}>{focus.status}</b></p>
   {focus.percent!==null&&<progress max={100} value={focus.percent} aria-label="Space used"/>}
   {focus.note&&<div className="note">{focus.note}</div>}
   {focus.host===nas&&uptime!=='—'&&<p>Agent uptime <em>{uptime}</em></p>}
   {focus.details.map(([k,v])=><p key={k}>{k}<em>{v}</em></p>)}
  </article>:<article>No storage reports</article>}
 </div>
}
