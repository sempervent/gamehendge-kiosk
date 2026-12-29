// @vitest-environment jsdom
import React,{act} from 'react'
import {createRoot} from 'react-dom/client'
import {it,expect,vi} from 'vitest'
import {Console,pages} from './main'
it('renders inventory, storage and circular navigation',async()=>{
 Object.assign(globalThis,{IS_REACT_ACT_ENVIRONMENT:true})
 const stamp=Date.now()/1000
 const targets=[{host:'nas-example',job:'qnap',state:'up',stamp,interval:120}]
 vi.stubGlobal('fetch',async()=>({ok:true,json:async()=>({targets,at:stamp,errors:[],roles:{nas:'nas-example',storage:'storage-example',monitor:'monitor-example',automation:'automation-example',ai:'ai-example',secondary:'secondary-example'},stats:{nas:{uptime:7200,uptimeStamp:stamp}},alerts:[],power:[]})}))
 const div=document.createElement('div'),root=createRoot(div)
 await act(async()=>root.render(<Console/>))
 const click=async(text:string)=>act(async()=>[...div.querySelectorAll('nav button')].find(b=>b.textContent===text)!.click())
 expect(div.textContent).toContain('Operations')
 expect(div.textContent).toMatch(/Waiting for intelligence evaluation|Normal observed operation|Intelligence evaluation failed|Action required|Observed operation|Unique unresolved|Monitoring unavailable/)
 await click('‹')
 expect(div.querySelector('nav')!.textContent).toContain(pages.at(-1))
 await click('›')
 for(const name of pages){
   await click(name)
   expect(div.querySelector('header h2')!.textContent).toBe(name)
   await click('›')
 }
 await act(async()=>root.unmount())
})

it('excludes stale SSH samples',async()=>{
 const stamp=Date.now()/1000
 const targets=['fresh','old'].map(host=>({host,job:'node-exporter',state:'up',stamp,interval:15}))
 vi.stubGlobal('fetch',async()=>({ok:true,json:async()=>({targets,at:stamp,roles:{},stats:{
 fresh:{authAt:stamp,authFails:8,authAccepted:2,reboot:1,clock:1,fileError:0,updates:5},
 old:{authAt:stamp-600,authFails:73,authAccepted:4}},alerts:[],errors:[],power:[]})}))
 const div=document.createElement('div'),root=createRoot(div)
 await act(async()=>root.render(<Console/>))
 await act(async()=>div.querySelector('.menu')!.dispatchEvent(new MouseEvent('click',{bubbles:true})))
 await act(async()=>[...div.querySelectorAll('.views button')].find(b=>b.textContent==='Security')!.click())
 expect(div.textContent).toContain('1 / 2 hosts reporting')
 await act(async()=>div.querySelector('.menu')!.dispatchEvent(new MouseEvent('click',{bubbles:true})))
 await act(async()=>[...div.querySelectorAll('.views button')].find(b=>b.textContent==='Security')!.click())
 expect(div.textContent).toContain('8 / 2')
 expect(div.textContent).not.toContain('73 / 4')
 await act(async()=>root.unmount())
})

it.each([
 {stats:{},errors:[],shown:'Evidence unavailable',hidden:'Incomplete'},
 {stats:{backupAt:1},errors:[],shown:'Overdue',hidden:'Restore test age'},
 {stats:{},errors:['security'],shown:'query failed',hidden:'No recovery reports'}
])('distinguishes absent, overdue and failed recovery data: $shown',async({stats,errors,shown,hidden})=>{
 Object.assign(globalThis,{IS_REACT_ACT_ENVIRONMENT:true})
 const stamp=Date.now()/1000
 const targets=['alpha','beta'].map(host=>({host,job:'node-exporter',state:'up',stamp,interval:15}))
 vi.stubGlobal('fetch',async()=>({ok:true,json:async()=>({targets,at:stamp,roles:{storage:'alpha'},
   stores:[{host:'alpha',job:'node-exporter',kind:'Pool',name:'tank',extra:'',fields:{online:1},source:'storageAt',at:stamp-1800}],stats:{alpha:{...stats,updates:0,oom:0}},errors,alerts:[],power:[]})}))
 const div=document.createElement('div'),root=createRoot(div)
 await act(async()=>root.render(<Console/>))
 const main=()=>div.querySelector('main')!
 const nav=async(name:string)=>act(async()=>[...div.querySelectorAll('nav button')].find(b=>b.textContent===name)!.click())
 await act(async()=>div.querySelector('.menu')!.dispatchEvent(new MouseEvent('click',{bubbles:true})))
 await act(async()=>[...div.querySelectorAll('.views button')].find(b=>b.textContent==='Security')!.click())
 if(!errors.length){
   expect(main().textContent).toContain('1 / 2 hosts reporting')
   expect(main().textContent).not.toContain('Reboot')
   expect(main().querySelector('.table')?.textContent).toContain('alpha0')
 }
 await nav('Resilience')
 expect(main().textContent).toContain('OOM')
 expect(main().textContent).not.toContain('Failed units')
 await nav('Recovery')
 expect(main().textContent).toContain(shown)
 expect(main().textContent).not.toContain(hidden)
 await act(async()=>div.querySelector('.menu')!.dispatchEvent(new MouseEvent('click',{bubbles:true})))
 await act(async()=>[...div.querySelectorAll('.views button')].find(b=>b.textContent==='Alerts')!.click())
 expect(main().textContent).toContain('stale')
 if(errors.length)expect(main().textContent).toContain('PromQL')
 await act(async()=>root.unmount())
})

it('averages available hosts, sums rates and bounds session history',async()=>{
 const {append,fleet}=await import('./fleet')
 const m=fleet([{cpu:0,rx:1},{cpu:80,rx:2,ram:60},{}])
 expect(m).toEqual({cpu:40,ram:60,rx:3,tx:NaN})
 let samples=[{...m,at:0}]
 expect(append(samples,samples[0])).toBe(samples)
 for(let at=20;at<=900;at+=20)samples=append(samples,{...m,at})
 expect(samples).toHaveLength(31)
 expect(samples[0].at).toBe(300)
})
it('keeps last snapshot visible when the console API goes offline',async()=>{
 const stamp=Date.now()/1000
 const targets=[{host:'alpha',job:'node-exporter',state:'up',stamp,interval:15}]
 let fail=false
 vi.stubGlobal('fetch',async()=>{
  if(fail)throw Error('offline')
  return {ok:true,json:async()=>({targets,at:stamp,roles:{monitor:'alpha'},stats:{alpha:{cpu:14}},errors:[],alerts:[],power:[],operations:{assessment:'Action required',counts:{total:1,actNow:1,investigate:0,maintenance:0,coverage:0,active:1,recovering:0,unknown:0,critical:0,urgent:1},queue:[],incidents:[],events:[],engine:{state:'ok'}}})}
 })
 const div=document.createElement('div'),root=createRoot(div)
 await act(async()=>root.render(<Console/>))
 expect(div.textContent).toContain('Unique unresolved')
 fail=true
 await act(async()=>{await new Promise(resolve=>setTimeout(resolve,0))})
 expect(div.textContent).toContain('GAMEHENDGE')
 await act(async()=>root.unmount())
})

it('opens all views and keeps host readings separate',async()=>{
 const stamp=Date.now()/1000
 const targets=['alpha','beta'].map(host=>({host,job:'node-exporter',state:'up',stamp,interval:15}))
 vi.stubGlobal('fetch',async()=>({ok:true,json:async()=>({targets,at:stamp,roles:{},
   stats:{alpha:{cpu:14},beta:{cpu:76}},errors:[],alerts:[],power:[]})}))
 const div=document.createElement('div'),root=createRoot(div)
 await act(async()=>root.render(<Console/>))
 const click=async(selector:string)=>act(async()=>div.querySelector<HTMLButtonElement>(selector)!.click())
 await click('.menu')
 await act(async()=>[...div.querySelectorAll('.views button')].find(b=>b.textContent==='Overview')!.click())
 expect(div.querySelector('.fleet-gauge.cpu')?.textContent).toContain('UNKNOWN')
 expect(div.querySelector('.fleet-gauge.ram')?.textContent).toContain('UNKNOWN')
 expect(div.textContent).not.toContain('45%')
 await click('.menu')
 expect(div.querySelectorAll('.views button')).toHaveLength(pages.length)
 await act(async()=>[...div.querySelectorAll('.views button')].find(b=>b.textContent==='Hosts')!.click())
 expect(div.querySelector('article')?.textContent).toContain('14%')
 await click('.picker button:nth-child(2)')
 expect(div.querySelector('article')?.textContent).toContain('76%')
 await act(async()=>root.unmount())
})

it('separates volume capacity, pool failures and stale disk health',async()=>{
 const {inventory,overall}=await import('./Storage')
 const t={host:'archive',job:'qnap',stamp:2000,state:'up',seconds:.02,samples:15}
 const node={...t,host:'node',job:'node-exporter'}
 const volume={host:t.host,job:t.job,name:'Data',extra:'1',kind:'Volume',fields:{units:4096,blocks:1024,usedBlocks:256}}
 const pool={host:'node',job:node.job,name:'tank',extra:'',kind:'Pool',source:'zfsAt',at:1999,fields:{online:0}}
 const rows=inventory([volume,pool],[t,node],'node',2000,[])
 expect(overall(rows)).toBe('Fault')
 expect(rows[1].percent).toBe(25)
 expect(rows[1].details).toContainEqual(['Free','3.00 MiB'])
 const old=inventory([{...pool,at:500}],[node],'node',2000,[])
 expect(old[0].status).toBe('Stale')
 expect(old[0].freshness).toBe('Stale')
 expect(old[0].details).toContainEqual(['Pool online','No'])
 expect(overall(old)).toBe('Check')
 expect(inventory([],[t],'node',2000,[])[0].status).toBe('Agent up')
})

it('reports QNAP vendor volume health and capacity without claiming RAID health',async()=>{
 const {inventory,overall}=await import('./Storage')
 const target={host:'archive',job:'qnap',stamp:2000,state:'up',seconds:.02,samples:15}
 const pool={host:'archive',job:'qnap',name:'Data',extra:'QNAP 3',kind:'Volume',fields:{size:4096,free:1024,state:'Ready'} as any}
 const row=inventory([pool],[target],'node',2000,[]).find(r=>r.kind==='Volume')!
 expect(row.status).toBe('READY')
 expect(row.percent).toBe(75)
 expect(row.note).toContain('RAID health')
 expect(overall([row])).toBe('Online')
 const legacy=inventory([{...pool,fields:{totalText:'7.20 TB',freeText:'2.80 TB',state:'Ready'} as any}],[target],'node',2000,[]).find(r=>r.kind==='Volume')!
 expect(legacy.percent).toBeNull()
 expect(legacy.details).toContainEqual(['Total (reported)','7.20 TB'])
})

it('keeps historical checksum evidence from classifying an online pool as failed',async()=>{
 const {inventory,overall}=await import('./Storage')
 const node={host:'node',job:'node-exporter',stamp:2000,state:'up',seconds:.02,samples:15}
 const pool={host:'node',job:node.job,name:'tank',extra:'',kind:'Pool',source:'kioskAt',at:1999,fields:{state:'ONLINE',size:1000,free:400,allocated:600}}
 const member={host:'node',job:node.job,name:'wwn-aaa',extra:'tank',kind:'Member',pool:'tank',source:'kioskAt',at:1999,fields:{state:'ONLINE',present:1,read:0,write:0,checksum:8,checksumRise:0}}
 const rows=inventory([pool,member],[node],'node',2000,[])
 expect(rows.find(r=>r.kind==='Pool')!.status).toBe('ONLINE')
 expect(rows.find(r=>r.kind==='Pool')!.note).toContain('not complete health')
 expect(rows.find(r=>r.kind==='Member')!.status).toBe('History')
 expect(overall(rows)).toBe('Check')
 expect(overall(rows)).not.toBe('Healthy')
 expect(overall(rows)).not.toBe('Fault')
 const rising=inventory([pool,{...member,fields:{...member.fields,checksumRise:2}}],[node],'node',2000,[])
 expect(rising.find(r=>r.kind==='Member')!.status).toBe('Inspect')
})

it('does not treat a stale collector as proof that storage is healthy',async()=>{
 const {inventory,overall}=await import('./Storage')
 const node={host:'node',job:'node-exporter',stamp:2000,state:'up',seconds:.02,samples:15}
 const pool={host:'node',job:node.job,name:'tank',extra:'',kind:'Pool',source:'kioskAt',at:100,fields:{state:'ONLINE',size:1000,free:400}}
 const disk={host:'node',job:node.job,name:'wwn-aaa',extra:'',kind:'Disk',source:'storageAt',at:100,fields:{smart:1,collected:1,pending:0}}
 const rows=inventory([pool,disk],[node],'node',2000,[])
 expect(rows.every(r=>r.status==='Stale')).toBe(true)
 expect(overall(rows)).toBe('Check')
})

it('reports query failure and missing disk measurements without inventing zeroes',async()=>{
 const {inventory}=await import('./Storage')
 const node={host:'node',job:'node-exporter',stamp:2000,state:'up',seconds:.02,samples:15}
 const disk={host:'node',job:node.job,name:'wwn-aaa',extra:'',kind:'Disk',source:'kioskSmartAt',at:1999,fields:{smart:1}}
 const row=inventory([disk],[node],'node',2000,[]).find(r=>r.kind==='Disk')!
 expect(row.details.find(([k])=>k==='Pending sectors')).toBeUndefined()
 expect(row.details).toContainEqual(['SMART passed','Yes'])
 const failed=inventory([disk],[node],'node',2000,['storage'])
 expect(failed[0].status).toBe('Query failed')
 expect(failed[0].details.find(([k])=>k==='SMART passed')).toBeUndefined()
})

it('drills from host storage into a pool dataset and member disk',async()=>{
 Object.assign(globalThis,{IS_REACT_ACT_ENVIRONMENT:true})
 const stamp=Date.now()/1000
 const targets=[{host:'node',job:'node-exporter',state:'up',stamp,interval:15}]
 vi.stubGlobal('fetch',async()=>({ok:true,json:async()=>({
  targets,at:stamp,errors:[],roles:{storage:'node',nas:'nas-example'},
  stores:[
   {host:'node',job:'node-exporter',kind:'Pool',name:'tank',extra:'',pool:'tank',fields:{state:'ONLINE',size:1000,free:400,allocated:600,topology:'raidz1-0',members:2},source:'kioskAt',at:stamp},
   {host:'node',job:'node-exporter',kind:'Dataset',name:'tank/data',extra:'tank',pool:'tank',fields:{available:400,used:200},source:'kioskAt',at:stamp},
   {host:'node',job:'node-exporter',kind:'Member',name:'wwn-aaa',extra:'tank',pool:'tank',fields:{state:'ONLINE',present:1,read:0,write:0,checksum:0},source:'kioskAt',at:stamp}
  ],
  stats:{},alerts:[],power:[]
 })}))
 const div=document.createElement('div'),root=createRoot(div)
 await act(async()=>root.render(<Console/>))
 await act(async()=>div.querySelector('.menu')!.dispatchEvent(new MouseEvent('click',{bubbles:true})))
 await act(async()=>[...div.querySelectorAll('.views button')].find(b=>b.textContent==='Storage')!.click())
 expect(div.textContent).toContain('tank')
 expect(div.textContent).toContain('Physical pool or volume capacity is not added')
 await act(async()=>[...div.querySelectorAll('.storetable button')].find(b=>b.textContent==='tank')!.click())
 await act(async()=>[...div.querySelectorAll('.storelist button')].find(b=>b.textContent?.includes('tank/data'))!.click())
 expect(div.querySelector('article')?.textContent).toContain('tank/data')
 expect(div.querySelector('article')?.textContent).toContain('shared')
 await act(async()=>[...div.querySelectorAll('.storelist button')].find(b=>b.textContent?.includes('wwn-aaa'))!.click())
 expect(div.querySelector('article')?.textContent).toContain('Checksum errors')
 await act(async()=>root.unmount())
})

it('keeps QNAP system filesystems accessible without treating them as user volumes',async()=>{
 const {inventory,overall}=await import('./Storage')
 const target={host:'archive',job:'qnap',stamp:2000,state:'up',seconds:.02,samples:15}
 const volume={host:'archive',job:'qnap',name:'/share/CACHEDEV1_DATA',extra:'52',kind:'Volume',fields:{units:65536,blocks:1000,usedBlocks:400}}
 const system={host:'archive',job:'qnap',name:'/mnt/ext',extra:'45',kind:'Filesystem',fields:{units:4096,blocks:100,usedBlocks:97}}
 const zero={host:'archive',job:'qnap',name:'/proc',extra:'32',kind:'Filesystem',fields:{units:4096,blocks:0,usedBlocks:0}}
 const rows=inventory([volume,system,zero],[target],'node',2000,[])
 expect(rows.find(r=>r.name==='/share/CACHEDEV1_DATA')!.kind).toBe('Volume')
 expect(rows.find(r=>r.name==='/proc')!.percent).toBe(0)
 expect(rows.find(r=>r.kind==='Appliance')!.status).toBe('Reachable')
 expect(overall(rows.filter(r=>r.kind!=='Filesystem'))).toBe('Capacity only')
})

it('reports degraded RAID separately from a healthy volume',async()=>{
 const {inventory,overall}=await import('./Storage')
 const target={host:'archive',job:'qnap',stamp:2000,state:'up',seconds:.02,samples:15}
 const volume={host:'archive',job:'qnap',name:'Data',extra:'QNAP 1',kind:'Volume',fields:{size:4096,free:2048,state:'Ready'} as any}
 const raid={host:'archive',job:'qnap',name:'RAID 1',extra:'QNAP raid 1',kind:'RAID',fields:{size:8000,free:1000,state:'Degraded'} as any}
 const rows=inventory([volume,raid],[target],'node',2000,[])
 expect(rows.find(r=>r.kind==='Volume')!.status).toBe('READY')
 expect(rows.find(r=>r.kind==='RAID')!.status).toBe('DEGRADED')
 expect(overall(rows)).toBe('Fault')
})

it('reports a failed QNAP disk as a storage fault',async()=>{
 const {inventory,overall}=await import('./Storage')
 const target={host:'archive',job:'qnap',stamp:2000,state:'up',seconds:.02,samples:15}
 const volume={host:'archive',job:'qnap',name:'Data',extra:'QNAP 1',kind:'Volume',fields:{size:4096,free:2048,state:'Ready'} as any}
 const disk={host:'archive',job:'qnap',name:'HDD1',extra:'QNAP disk 1',kind:'Disk',fields:{size:500,state:'FAILED',smartText:'ERROR'} as any}
 const rows=inventory([volume,disk],[target],'node',2000,[])
 expect(rows.find(r=>r.kind==='Volume')!.status).toBe('READY')
 expect(rows.find(r=>r.kind==='Disk')!.status).toBe('FAILED')
 expect(overall(rows)).toBe('Fault')
})

it('answers the operational questions on an incident detail view',async()=>{
 Object.assign(globalThis,{IS_REACT_ACT_ENVIRONMENT:true})
 const stamp=Date.now()/1000
 const incident={id:'GH.CAP.VOLUME:volume:tela:tela',ruleId:'GH.CAP.VOLUME',resourceId:'volume:tela:tela',title:'tela capacity pressure',severity:'P2',confidence:'Confirmed',state:'Active',host:'tela',queue:'Act now',classification:'CAPACITY RISK',what:'tela capacity pressure',where:'tela',whyMatters:'The volume can exhaust free space.',howKnown:'Used 91.3%',whatToDo:'Inspect consumers',howToVerify:'Utilization falls',authorizationRequired:true,diagnosticCommands:['Review Tela volume utilization'],evidence:['Used 91.3%'],actions:['Inspect consumers'],firstObserved:stamp-3600,lastObserved:stamp}
 vi.stubGlobal('fetch',async()=>({ok:true,json:async()=>({targets:[{host:'tela',job:'qnap',state:'up',stamp,interval:120}],at:stamp,errors:[],roles:{nas:'tela'},stats:{},alerts:[],power:[],operations:{assessment:'Action required',counts:{total:1,actNow:1},queue:[incident],incidents:[incident],events:[],engine:{state:'ok'}}})}))
 const div=document.createElement('div'),root=createRoot(div)
 await act(async()=>root.render(<Console/>))
 await act(async()=>div.querySelector('.menu')!.dispatchEvent(new MouseEvent('click',{bubbles:true})))
 await act(async()=>[...div.querySelectorAll('.views button')].find(b=>b.textContent==='Actions')!.click())
 await act(async()=>div.querySelector('.oplist button')!.dispatchEvent(new MouseEvent('click',{bubbles:true})))
 expect(div.textContent).toContain('What happened')
 expect(div.textContent).toContain('Where')
 expect(div.textContent).toContain('Why it matters')
 expect(div.textContent).toContain('How we know')
 expect(div.textContent).toContain('What to do')
 expect(div.textContent).toContain('How to verify')
 expect(div.textContent).toContain('CAPACITY RISK')
 expect(div.textContent).toContain('does not execute')
 await act(async()=>root.unmount())
})

it('keeps QNAP low-space capacity visible while reporting Warning health',async()=>{
 const {inventory,overall}=await import('./Storage')
 const target={host:'archive',job:'qnap',stamp:2000,state:'up',seconds:.02,samples:15}
 const size=122259836176*1024
 const free=10667119704*1024
 const volume={host:'archive',job:'qnap',name:'tela',extra:'QNAP 1',kind:'Volume',fields:{size,free,state:'Warning...'} as any}
 const row=inventory([volume],[target],'node',2000,[]).find(r=>r.kind==='Volume')!
 expect(row.status).toBe('Low space')
 expect(row.health).toBe('Warning')
 expect(row.capacity).toBe('Low space')
 expect(row.freshness).toBe('Fresh')
 expect(row.percent).toBeCloseTo(91.3,1)
 expect(row.details).toContainEqual(['Total','113.86 TiB'])
 expect(row.details).toContainEqual(['Free','9.93 TiB'])
 expect(row.details).toContainEqual(['Used','103.93 TiB'])
 expect(overall([row])).toBe('Check')
})

it('does not treat a stale SNMP target as healthy storage',async()=>{
 const {inventory,overall}=await import('./Storage')
 const target={host:'archive',job:'qnap',stamp:100,state:'stale',seconds:.02,samples:15}
 const volume={host:'archive',job:'qnap',name:'Data',extra:'QNAP 1',kind:'Volume',fields:{size:4096,free:2048,state:'Ready'} as any}
 const rows=inventory([volume],[target],'node',2000,[])
 expect(rows.find(r=>r.kind==='Volume')!.status).toBe('stale')
 expect(overall(rows)).toBe('Check')
})

it('drills into a QNAP appliance volume and keeps system filesystems behind a control',async()=>{
 Object.assign(globalThis,{IS_REACT_ACT_ENVIRONMENT:true})
 const stamp=Date.now()/1000
 const targets=[{host:'nas-example',job:'qnap',state:'up',stamp,interval:120}]
 vi.stubGlobal('fetch',async()=>({ok:true,json:async()=>({
  targets,at:stamp,errors:[],roles:{storage:'node',nas:'nas-example'},
  stores:[
   {host:'nas-example',job:'qnap',kind:'Volume',name:'DataVol',extra:'QNAP 1',fields:{size:4096,free:1024,state:'Ready'}},
   {host:'nas-example',job:'qnap',kind:'Filesystem',name:'/mnt/ext',extra:'45',fields:{units:4096,blocks:100,usedBlocks:10}}
  ],
  stats:{nas:{uptime:7200,uptimeStamp:stamp}},alerts:[],power:[]
 })}))
 const div=document.createElement('div'),root=createRoot(div)
 await act(async()=>root.render(<Console/>))
 await act(async()=>div.querySelector('.menu')!.dispatchEvent(new MouseEvent('click',{bubbles:true})))
 await act(async()=>[...div.querySelectorAll('.views button')].find(b=>b.textContent==='Storage')!.click())
 expect(div.textContent).toContain('DataVol')
 expect(div.textContent).not.toContain('/mnt/ext')
 await act(async()=>[...div.querySelectorAll('.storetable button')].find(b=>b.textContent==='DataVol')!.click())
 expect(div.textContent).toContain('System filesystems')
 await act(async()=>[...div.querySelectorAll('.storelist button')].find(b=>b.textContent?.includes('System filesystems'))!.click())
 expect(div.textContent).toContain('/mnt/ext')
 await act(async()=>[...div.querySelectorAll('.storelist button')].find(b=>b.textContent?.includes('DataVol'))!.click())
 expect(div.querySelector('article')?.textContent).toContain('DataVol')
 await act(async()=>root.unmount())
})

it('shows operations queue, evidence and unknown coverage',async()=>{
 const stamp=Date.now()/1000
 const incident={id:'GH.CAP.VOLUME:volume:nas-example:data',ruleId:'GH.CAP.VOLUME',resourceId:'volume:nas-example:data',title:'data capacity pressure',severity:'P2',confidence:'Confirmed',state:'Active',host:'nas-example',queue:'Act now',evidence:['Used 91.3%','Available 10923130576896 bytes'],actions:['Inspect the largest consumers and retention policy.'],probableCauses:['Sustained data growth'],alternatives:['Temporary ingest'],recovery:'Utilization falls below 72%.',firstObserved:stamp-120,forecast:{status:'insufficient',reason:'Observation window is shorter than the configured minimum'}}
 vi.stubGlobal('fetch',async()=>({ok:true,json:async()=>({
  targets:[{host:'nas-example',job:'qnap',state:'up',stamp,interval:120}],
  at:stamp,errors:[],roles:{nas:'nas-example',storage:'storage-example',monitor:'monitor-example',automation:'automation-example',ai:'ai-example',secondary:'secondary-example'},
  stats:{},alerts:[],power:[],
  operations:{assessment:'Action required',counts:{critical:0,urgent:1,investigate:0,maintenance:0,coverage:1},queue:[incident,{...incident,id:'GH.QNAP.COVERAGE:appliance:nas-example',title:'nas-example RAID and disk telemetry unavailable',severity:'P4',queue:'Improve monitoring coverage',evidence:['Successful SNMP collection does not establish healthy RAID.']}],incidents:[incident],events:[],engine:{state:'ok',durationMs:4},limitations:['RAID health is unknown unless vendor RAID tables report.'],reconciliation:{newlyDetected:[incident.id],investigating:[],recovering:[],recentlyResolved:[],maintenance:[],coverage:['GH.QNAP.COVERAGE:appliance:nas-example']}}
 })}))
 const div=document.createElement('div'),root=createRoot(div)
 await act(async()=>root.render(<Console/>))
 expect(div.textContent).toContain('Action required')
 expect(div.querySelector('header')!.textContent).toContain('Queue 2')
 expect(div.querySelector('header')!.textContent).not.toContain('Urgent 2')
 expect(div.textContent).toContain('data capacity pressure')
 expect(div.textContent).toContain('Unique unresolved')
 expect(div.textContent).toContain('Severity is not added to the unique total')
 expect(div.textContent).toContain('New 1')
 expect(div.textContent).toContain('Resolved 0')
 await act(async()=>[...div.querySelectorAll('.oplist button')].find(b=>b.textContent?.includes('data capacity pressure'))!.click())
 expect(div.textContent).toContain('Used 91.3%')
 expect(div.textContent).toContain('Inspect the largest consumers')
 expect(div.textContent).toContain('unavailable')
 expect(div.textContent).toContain('Utilization falls below 72%')
 await act(async()=>root.unmount())
})

it('renders Eastern timestamps independently of the browser timezone',async()=>{
 const {formatEastern,formatEasternClock,DISPLAY_TIMEZONE}=await import('./timefmt')
 expect(DISPLAY_TIMEZONE).toBe('America/New_York')
 const previous=process.env.TZ
 process.env.TZ='Pacific/Honolulu'
 expect(formatEastern(1768496400)).toBe('2026-01-15 12:00:00 UTC-05:00')
 expect(formatEastern(1784131200)).toBe('2026-07-15 12:00:00 UTC-04:00')
 expect(formatEastern(1772953200)).toBe('2026-03-08 03:00:00 UTC-04:00')
 expect(formatEastern(1793511000)).toBe('2026-11-01 01:30:00 UTC-04:00')
 expect(formatEastern(1793514600)).toBe('2026-11-01 01:30:00 UTC-05:00')
 expect(formatEasternClock(1768496400)).toBe('12:00:00 UTC-05:00')
 process.env.TZ='UTC'
 expect(formatEastern(1768496400)).toBe('2026-01-15 12:00:00 UTC-05:00')
 expect(formatEastern(1768496400)).toBe(formatEastern(1768496400,'America/New_York'))
 process.env.TZ=previous
})
