import {useMemo, useState} from 'react'
import {formatEastern} from './timefmt'
type Target={host:string;job:string;state:string;stamp:number;seconds:number;samples:number}
export type Store={host:string;job:string;kind:string;name:string;extra:string;fields:Record<string,number|string>;at?:number;source?:string;ambiguous?:boolean;pool?:string;live?:boolean}
const bytes=(v:number)=>{
 if(!Number.isFinite(v)||v<0)return ''
 const i=Math.min(5,Math.max(0,Math.floor(Math.log2(v||1)/10)))
 return (v/1024**i).toFixed(i?2:0)+' '+['B','KiB','MiB','GiB','TiB','PiB'][i]
}
const age=(v:number)=>v< -30?'Clock ahead':v<60?Math.max(0,Math.floor(v))+'s':v<3600?Math.floor(v/60)+'m':v<86400?Math.floor(v/3600)+'h':Math.floor(v/86400)+'d'
const num=(v:unknown)=>typeof v==='number'&&Number.isFinite(v)?v:NaN
const labels:Record<string,string>={read:'Read errors',write:'Write errors',checksum:'Checksum errors',checksumRise:'Checksum increase · 1h',pending:'Pending sectors',uncorrectable:'Uncorrectable',hot:'Temperature °C',hours:'Power-on hours',crc:'CRC errors',reallocated:'Reallocated sectors',state:'Reported state',allocated:'Allocated',used:'Used',present:'Member present',online:'Pool online',smart:'SMART passed',collected:'SMART collected',readonly:'Read only',ioError:'Mount error',members:'Member disks',topology:'RAID topology',level:'RAID level',smartText:'SMART',tempText:'Temperature',model:'Model',firmware:'Firmware',hostname:'Hostname'}
const failedStates=['FAULTED','FAILED','ERROR','DEGRADED','OFFLINE','UNAVAIL','UNAVAILABLE','REMOVED','SUSPENDED','NOT READY','ABNORMAL','RW ERROR','NO DISK','INVALID']
const failed=(state:string)=>failedStates.includes(state)||/DEGRAD|REBUILD|FAIL|ERROR/.test(state)
export function inventory(items:Store[],targets:Target[],storage:string,now:number,errors:string[]){
 const rows=[...items]
 for(const t of targets){
   if(t.job!=='qnap'&&!(t.host===storage&&t.job==='node-exporter'))continue
   if(t.job==='qnap'&&!items.some(r=>r.host===t.host&&r.kind==='Appliance'))
    rows.push({host:t.host,job:t.job,name:t.host,kind:'Appliance',extra:'SNMP',fields:{}})
   if(!items.some(r=>r.host===t.host&&r.job===t.job&&(t.job==='qnap'?['Volume','Pool','RAID','Disk','Filesystem']:['Pool']).includes(r.kind)))
    rows.push({host:t.host,job:t.job,name:t.job==='qnap'?'NAS agent':'ZFS collector',kind:'Source',extra:'',fields:{}})
 }
 return rows.map(r=>{
  const t=targets.find(t=>t.host===r.host&&t.job===r.job)
  const f=r.fields, nas=r.job==='qnap',vendor=nas&&(r.extra.startsWith('QNAP')||r.kind==='Appliance'||r.kind==='RAID'||(r.kind==='Pool'&&nas)||(r.kind==='Disk'&&nas)),legacy=vendor&&typeof f.totalText==='string'&&typeof f.freeText==='string'
  const at=r.source?r.at:t?.stamp
  const elapsed=Number.isFinite(at)?now-at!:NaN
  let status='Partial',level=1,note='',show=true
  const source=r.source==='kioskAt'?'ZFS inventory':r.source==='kioskSmartAt'?'SMART inventory':r.source==='storageAt'?'Storage writer':r.source==='zfsAt'?'ZFS writer':vendor?'QNAP SNMP':nas?'SNMP':'Node exporter'
  const state=String(f.state||f.smartText||'').trim().replace(/\.+$/,'').toUpperCase()
  const hr=nas&&!vendor&&(r.kind==='Volume'||r.kind==='Filesystem')
  const size=hr?num(f.blocks)*num(f.units):num(f.size)
  const free=hr?(num(f.blocks)-num(f.usedBlocks))*num(f.units):Number.isFinite(num(f.free))?num(f.free):num(f.available)
  const zero=hr&&num(f.blocks)===0&&num(f.usedBlocks)===0&&num(f.units)>0
  const valid=zero|| (size>0&&free>=0&&free<=size&&(!nas||vendor||num(f.units)>0))
  const stale=r.source&&(!Number.isFinite(elapsed)||elapsed< -30||elapsed>=900)
  const historical=(num(f.checksum)>0&&!(num(f.checksumRise)>0))||num(f.crc)>0||num(f.reallocated)>0
  if(errors.includes('storage')||errors.includes('targets')){status='Query failed';level=2;show=false;note='Check Prometheus query errors.'}
  else if(t?.state!=='up'){status=t?.state||'No target';level=2;show=false;note='Check the target in Services.'}
  else if(r.kind==='Appliance'){status='Reachable';level=0;note='SNMP reachability is not storage health. RAID and disk coverage stay unknown until those tables report.';show=true}
  else if(r.kind==='Source'){status=nas?'Agent up':'No pool report';show=false;note=nas?'SNMP is reachable. No storage inventory table was returned. Run the QNAP storage helper on the exporter host.':'No pool metrics returned. Check the ZFS textfile writer. Mount readings are independent.'}
  else if(r.ambiguous){status='Conflicting data';level=2;show=false;note='More than one value for this identity. Check exporter labels.'}
  else if(!Number.isFinite(elapsed)||elapsed< -30||stale){
    status=!Number.isFinite(elapsed)?'No timestamp':elapsed<0?'Clock skew':'Stale'
    level=2;note='Last known values are shown. Check '+(r.source==='kioskAt'?'gamehendge-kiosk-zfs.timer':r.source==='kioskSmartAt'?'gamehendge-kiosk-smart.timer':r.source==='storageAt'?'gamehendge_storage_last_success_seconds':r.source==='zfsAt'?'gamehendge_zfs_collector_last_success_seconds':'the scrape timestamp')
  }
  else if(f.online===0||f.smart===0||f.present===0||f.ioError===1||failed(state)){status=state&&state!=='ONLINE'?state:'Fault';level=3}
  else if(valid&&!zero&&free/size<=.1){status='Low space';level=2}
  else if(f.collected===0||num(f.pending)>0||num(f.uncorrectable)>0||num(f.read)>0||num(f.write)>0||num(f.checksumRise)>0||state==='WARNING'){status=state==='WARNING'?'WARNING':'Inspect';level=2}
  else if(vendor&&['READY','NORMAL','GOOD','HEALTHY','ONLINE'].includes(state)){status=state;level=0;note=r.kind==='Volume'?'Reported volume status. RAID health is reported separately when the RAID table is present.':'Reported storage status.'}
  else if(state&&state!=='ONLINE'){status=state;level=2}
  else if(f.readonly===1){status='Read only'}
  else if(historical){status='History';level=1;note='Historical error counters are present. Current pool or disk state is reported separately. ONLINE is not complete health.'}
  else if(state==='ONLINE'||f.online===1){status='ONLINE';level=0;note='ONLINE is the operating state. It is not complete health, and it is not proof of current corruption or failure.'}
  else if(f.smart===1){status='SMART passed';level=0;note='SMART passed is a current health check. Historical counters remain separate evidence.'}
  else if(valid&&r.kind==='Mount'&&f.ioError===0){status='Mounted';level=0}
  else if(zero){status='Capacity';level=0;note='Zero-sized measurement preserved from HOST-RESOURCES.'}
  else if(valid||legacy||Number.isFinite(num(f.available))||Number.isFinite(num(f.size))){status='Capacity';note=r.kind==='Dataset'?'Capacity only · dataset available space is shared and is not additive.':r.kind==='Filesystem'?'System filesystem capacity. This is not a user data volume.':'Capacity only · no array health signal.'}
  else if(f.present===1)status='Present'
  if(r.kind==='Dataset'&&!note)note='Dataset available space is shared with the pool and is not additive.'
  if(r.kind==='Filesystem'&&!note)note='System filesystem. Capacity is independent of user volumes and is not added to pool totals.'
  if((r.kind==='Volume'||r.kind==='Pool'||r.kind==='RAID')&&nas&&!f.state&&!note)note='Capacity reported without a health signal.'
  const details: [string,string][]=[]
  if(show){
    if(legacy){details.push(['Total (reported)',String(f.totalText)],['Free (reported)',String(f.freeText)])}
    else if(size>0||zero)details.push(['Total',bytes(zero?0:size)])
    if(valid||(!nas&&!Number.isFinite(size)&&free>=0))details.push([r.kind==='Mount'||r.kind==='Dataset'?'Available':'Free',bytes(zero?0:free)])
    if(Number.isFinite(num(f.allocated)))details.push(['Allocated',bytes(num(f.allocated))])
    if(valid&&!zero)details.push(['Used',bytes(Math.max(0,size-free))],['Allocation',(100*(1-free/size)).toFixed(1)+'%'])
    if(r.at)details.push(['Last success',formatEastern(r.at)])
    if(Number.isFinite(elapsed))details.push(['Collection age',age(elapsed)])
    for(const [key,label] of Object.entries(labels))if(f[key]!=null&&key!=='allocated'&&!(key==='used'&&details.some(([k])=>k==='Used')))details.push([label,['present','smart','online','collected','readonly','ioError'].includes(key)?f[key]===1?'Yes':'No':key==='used'&&Number.isFinite(num(f[key]))?bytes(num(f[key])):String(f[key])])
  }
  if(t&&Number.isFinite(t.seconds))details.push(['Scrape',(1000*t.seconds).toFixed(1)+' ms'])
  const health=failed(state)||f.online===0||f.smart===0||f.present===0?'Failed':state==='WARNING'||state==='WARN'?'Warning':state==='ONLINE'||state==='READY'||state==='GOOD'||f.online===1||f.smart===1?'Online':r.kind==='Appliance'?'Reachable':'Unknown'
  const capacity=valid?(zero||free/size>.1?'OK':'Low space'):'Unknown'
  const freshness=!Number.isFinite(elapsed)?'Unknown':elapsed< -30?'Clock skew':elapsed>=900?'Stale':'Fresh'
  const coverage=r.kind==='Source'||!Object.keys(f).length&&r.kind!=='Appliance'?'Missing':r.ambiguous?'Conflict':'Reporting'
  const history=historical||num(f.checksumRise)>0?'Present':'None reported'
  return {...r,id:JSON.stringify([r.host,r.job,r.kind,r.name,r.extra]),level,status,details,note,sourceName:source,age:Number.isFinite(elapsed)?age(elapsed):'',percent:valid&&show&&!zero?100*(1-free/size):zero?0:null,health,capacity,freshness,coverage,history}
 }).map((row, _, all)=>{
  if(row.kind!=='Pool'||row.status!=='ONLINE')return row
  const memberNames=new Set(all.filter(item=>item.host===row.host&&item.kind==='Member'&&(item.pool===row.name||item.extra===row.name)).map(item=>item.name))
  const related=all.filter(item=>item.host===row.host&&(item.pool===row.name||item.extra===row.name||memberNames.has(item.name))&&(item.status==='History'||item.history==='Present'))
  if(!related.length)return row
  return {...row,level:Math.max(row.level,1),note:'Pool is ONLINE with historical device-error evidence. ONLINE is not complete health, and historical counters are not current corruption or failure.'}
 }).sort((a,b)=>b.level-a.level||a.host.localeCompare(b.host)||a.name.localeCompare(b.name))
}
type Rows=ReturnType<typeof inventory>
export function overall(rows:Rows){
 const primary=rows.filter(r=>r.kind!=='Filesystem'&&r.kind!=='Appliance')
 const scope=primary.length?primary:rows
 return scope.some(r=>r.level===3)?'Fault':scope.some(r=>r.level===2)?'Check':!scope.length?'No reports':scope.some(r=>r.kind==='Source'||r.status==='Partial')?'Limited':scope.some(r=>r.kind==='Volume'&&r.level===1)?'Capacity only':scope.some(r=>r.status==='History'||r.history==='Present'||r.level===1)?'Check':scope.some(r=>r.level===0)?'Online':'Limited'
}
const rank=(kind:string)=>['Appliance','Pool','RAID','Disk','Volume','Dataset','Member','Mount','Filesystem','Source'].indexOf(kind)
const notableMount=(name:string)=>['/','/mnt/tela','/mnt/icculus','/srv/containers','/icculus','/srv/nfs/icculus','/games'].includes(name)
export function overviewStores(rows:Rows){
 return rows.filter(r=>{
  if(r.kind==='Filesystem'&&r.percent===null)return false
  if(r.kind==='Mount')return notableMount(r.name)
  return ['Appliance','Pool','RAID','Volume','Dataset','Source'].includes(r.kind)
 }).sort((a,b)=>b.level-a.level||(b.percent||0)-(a.percent||0)||a.host.localeCompare(b.host)||rank(a.kind)-rank(b.kind)||a.name.localeCompare(b.name))
}
const capacityKind=(kind:string)=>kind==='Dataset'||kind==='Mount'||kind==='Filesystem'?'logical':kind==='Pool'||kind==='Volume'||kind==='RAID'?'reported':'n/a'
export function Storage({rows,primary,nas,uptime,secondary}:{rows:Rows;primary:string;nas:string;uptime:string;secondary?:string}){
 const [host,select]=useState(''),[pool,setPool]=useState(''),[id,pick]=useState(''),[system,showSystem]=useState(false),[detail,showDetail]=useState(false)
 const hosts=[...new Set([primary,nas,secondary,...rows.map(r=>r.host)].filter(Boolean) as string[])].filter(h=>rows.some(r=>r.host===h)||h===secondary)
 const hostRows=rows.filter(r=>!host||!hosts.includes(host)||r.host===host)
 const pools=[...new Set(hostRows.filter(r=>r.kind==='Pool').map(r=>r.name))]
 const filesystems=hostRows.filter(r=>r.kind==='Filesystem')
 const visible=useMemo(()=>hostRows.filter(r=>{
   if(r.kind==='Filesystem'&&!system)return false
   if(!pool)return true
   return r.kind==='Mount'||r.kind==='Volume'||r.kind==='Filesystem'||r.kind==='Source'||r.kind==='Appliance'||r.kind==='RAID'||r.kind==='Disk'||r.name===pool||r.pool===pool||r.extra===pool
 }).sort((a,b)=>rank(a.kind)-rank(b.kind)||a.name.localeCompare(b.name)),[hostRows,pool,system])
 const overview=useMemo(()=>overviewStores(host?hostRows:rows),[host,hostRows,rows])
 const focus=visible.find(r=>r.id===id)||overview.find(r=>r.id===id)||visible.find(r=>r.kind==='Pool')||visible.find(r=>r.kind==='Volume')||visible[0]
 const tone=(n:number)=>['good','','warn','bad'][n]
 const chooseHost=(h:string)=>{select(h);setPool('');pick('');showSystem(false);showDetail(Boolean(h))}
 const chooseRow=(r:Rows[number])=>{pick(r.id);showDetail(true);if(r.kind==='Pool')setPool(r.name);else if(r.pool)setPool(r.pool)}
 const indent=(kind:string)=>['RAID','Disk','Volume','Dataset','Member'].includes(kind)
 const field=(r:Rows[number],key:string)=>r.details.find(([k])=>k===key)?.[1]||'—'
 if(!detail)return <div className="storeover">
  <div className="storehosts">{['',...hosts].map(h=>{
    const part=h?rows.filter(r=>r.host===h):rows
    const missing=h===secondary&&!rows.some(r=>r.host===h)
    return <button key={h||'all'} aria-pressed={h===host} onClick={()=>chooseHost(h)}>{h||'All stores'}<small>{missing?'No collector coverage':`${overall(part)} · ${overviewStores(part).length} stores`}</small></button>
  })}</div>
  <div className="storetable">{[
    <small key="h">Host</small>,<small key="i">Store</small>,<small key="t">Type</small>,<small key="c">Capacity</small>,<small key="u">Used</small>,<small key="f">Free</small>,<small key="p">Util</small>,<small key="s">Health</small>,<small key="r">Redundancy</small>,<small key="a">Age</small>,<small key="v">Coverage</small>,<small key="b">Backup</small>,<small key="n">Action</small>,
    ...overview.flatMap(r=>[
      <span key={r.id+'h'}>{r.host}</span>,
      <button key={r.id+'i'} onClick={()=>chooseRow(r)}>{r.name}</button>,
      <span key={r.id+'t'}>{r.kind} · {capacityKind(r.kind)}</span>,
      <span key={r.id+'c'}>{field(r,'Total')}</span>,
      <span key={r.id+'u'}>{field(r,'Used')}</span>,
      <span key={r.id+'f'}>{field(r,'Free')!=='—'?field(r,'Free'):field(r,'Available')}</span>,
      <span key={r.id+'p'} className={tone(r.level)}>{r.percent!==null?r.percent.toFixed(1)+'%':'—'}</span>,
      <span key={r.id+'s'} className={tone(r.level)}>{r.health}</span>,
      <span key={r.id+'r'}>{String(r.fields.topology||r.fields.level|| (r.host===nas?'unknown':'—'))}</span>,
      <span key={r.id+'a'}>{r.age||'—'}</span>,
      <span key={r.id+'v'}>{r.coverage}</span>,
      <span key={r.id+'b'}>unavailable</span>,
      <span key={r.id+'n'}>{r.level>=2?'Inspect':r.history==='Present'?'Review history':'Observe'}</span>
    ])
  ]}</div>
  <p className="note">Physical pool or volume capacity is not added to dataset, share or bind-mount views of the same data. Missing collectors stay unknown. Backup evidence is listed separately and is not inferred from free space.</p>
 </div>
 return <div className="stores">
  <aside>{['',...hosts].map(h=>{
    const part=h?rows.filter(r=>r.host===h):rows
    return <button key={h} aria-pressed={h===host} onClick={()=>chooseHost(h)}>{h||'All storage'}<small>{overall(part)} · {part.filter(r=>r.kind!=='Filesystem').length} {part.filter(r=>r.kind!=='Filesystem').length===1?'entry':'entries'}</small></button>
  })}<button onClick={()=>showDetail(false)}>Overview<small>Fit known stores on one screen</small></button></aside>
  <div className="storelist" key={host+pool+String(system)}>
    {pools.length>1&&<button aria-pressed={!pool} onClick={()=>{setPool('');pick('')}}>All pools<small>{pools.length} pools</small></button>}
    {filesystems.length>0&&<button aria-pressed={system} onClick={()=>showSystem(v=>!v)}>System filesystems<small>{filesystems.length} internal mounts</small></button>}
    {visible.map(r=><button key={r.id} aria-pressed={focus===r} onClick={()=>chooseRow(r)}>
    <span>{indent(r.kind)?'· '+r.name:r.name}<small>{r.host} · {r.kind} {r.extra}{r.fields.topology?' · '+r.fields.topology:''}{r.fields.level?' · '+r.fields.level:''}</small></span>
    <span className={tone(r.level)}>{r.status}{r.percent!==null&&<small>{r.percent.toFixed(1)}% used</small>}</span>
  </button>)}</div>
  {focus?<article key={focus.id}><h2>{focus.name}</h2><small>{focus.host} · {focus.kind} {focus.extra} · {capacityKind(focus.kind)} capacity</small>
   <p>{focus.sourceName} {focus.age}<b className={tone(focus.level)}>{focus.status}</b></p>
   {focus.percent!==null&&<progress max={100} value={focus.percent} aria-label="Space used"/>}
   {focus.note&&<div className="note">{focus.note}</div>}
   {focus.host===nas&&uptime!=='—'&&<p>Agent uptime <em>{uptime}</em></p>}
   <p>Operational health<em>{focus.health}</em></p>
   <p>Capacity pressure<em>{focus.capacity}</em></p>
   <p>Telemetry freshness<em>{focus.freshness}</em></p>
   <p>Monitoring coverage<em>{focus.coverage}</em></p>
   <p>Historical errors<em>{focus.history}</em></p>
   <p>Backup evidence<em>unavailable</em></p>
   {focus.details.map(([k,v])=><p key={k}>{k}<em>{v}</em></p>)}
  </article>:<article>No storage reports</article>}
 </div>
}
