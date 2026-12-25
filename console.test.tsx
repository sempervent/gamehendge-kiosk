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
 expect(div.querySelector('nav')!.textContent).toContain('Alerts')
 await click('›')
 for(const name of pages){
   await click(name)
   expect(div.querySelector('header h2')!.textContent).toBe(name)
   await click('›')
 }
 await act(async()=>root.unmount())
})
