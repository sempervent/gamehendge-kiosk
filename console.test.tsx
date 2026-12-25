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
 expect(div.textContent).toContain('2h 0m')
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

it('keeps collector ownership explicit and stale SSH samples unknown',async()=>{
 const {storageTime}=await import('./main')
 expect(storageTime({zfsAt:1,storageAt:2},'combined')).toBe(2)
 expect(storageTime({zfsAt:1,storageAt:2},'dedicated')).toBe(1)
 expect(storageTime({storageAt:2},'dedicated')).toBeUndefined()
 const stamp=Date.now()/1000
 const targets=['fresh','old'].map(host=>({host,job:'node-exporter',state:'up',stamp,interval:15}))
 vi.stubGlobal('fetch',async()=>({ok:true,json:async()=>({targets,at:stamp,roles:{},stats:{
 fresh:{authAt:stamp,authFails:8,authAccepted:2,reboot:1,clock:1,fileError:0,updates:5},
 old:{authAt:stamp-600,authFails:73,authAccepted:4}},alerts:[],errors:[],power:[]})}))
 const div=document.createElement('div'),root=createRoot(div)
 await act(async()=>root.render(<Console/>))
 expect(div.textContent).toContain('5 / 10')
 await act(async()=>div.querySelectorAll('header button')[1].click())
 expect(div.textContent).toContain('8 / 2')
 expect(div.textContent).not.toContain('73 / 4')
 await act(async()=>root.unmount())
})

it.each([
 {stats:{},errors:[],shown:'No recovery reports',hidden:'Incomplete'},
 {stats:{backupAt:1},errors:[],shown:'Overdue',hidden:'Restore test age'},
 {stats:{},errors:['security'],shown:'query failed',hidden:'No recovery reports'}
])('distinguishes absent, overdue and failed recovery data: $shown',async({stats,errors,shown,hidden})=>{
 Object.assign(globalThis,{IS_REACT_ACT_ENVIRONMENT:true})
 const stamp=Date.now()/1000
 const targets=['alpha','beta'].map(host=>({host,job:'node-exporter',state:'up',stamp,interval:15}))
 vi.stubGlobal('fetch',async()=>({ok:true,json:async()=>({targets,at:stamp,roles:{storage:'alpha'},
   stats:{alpha:{...stats,updates:0,oom:0},storage:{storageAt:stamp-1800,online:1,smart:1}},errors,alerts:[],power:[]})}))
 const div=document.createElement('div'),root=createRoot(div)
 await act(async()=>root.render(<Console/>))
 const main=()=>div.querySelector('main')!
 const nav=async(name:string)=>act(async()=>[...div.querySelectorAll('nav button')].find(b=>b.textContent===name)!.click())
 await act(async()=>div.querySelectorAll('header button')[1].click())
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
 await act(async()=>div.querySelectorAll('header button')[2].click())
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
it('opens all views and keeps host readings separate',async()=>{
 const stamp=Date.now()/1000
 const targets=['alpha','beta'].map(host=>({host,job:'node-exporter',state:'up',stamp,interval:15}))
 vi.stubGlobal('fetch',async()=>({ok:true,json:async()=>({targets,at:stamp,roles:{},
   stats:{alpha:{cpu:14},beta:{cpu:76}},errors:[],alerts:[],power:[]})}))
 const div=document.createElement('div'),root=createRoot(div)
 await act(async()=>root.render(<Console/>))
 const click=async(selector:string)=>act(async()=>div.querySelector<HTMLButtonElement>(selector)!.click())
 expect(div.querySelector('.cpu')?.textContent).toContain('45%')
 await click('.menu')
 expect(div.querySelectorAll('.views button')).toHaveLength(pages.length)
 await click('.views button:nth-child(15)')
 expect(div.querySelector('article')?.textContent).toContain('14%')
 await click('.picker button:nth-child(2)')
 expect(div.querySelector('article')?.textContent).toContain('76%')
 await act(async()=>root.unmount())
})
