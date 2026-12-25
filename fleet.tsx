import type {ReactNode} from 'react'

type Stats=Record<string,number>
export function fleet(nodes:Stats[]){
 const reduce=(key:string,mean=false)=>{
   const samples=nodes.map(n=>n[key]).filter(Number.isFinite)
   return samples.length?samples.reduce((a,b)=>a+b,0)/(mean?samples.length:1):NaN
 }
 return {cpu:reduce('cpu',true),ram:reduce('ram',true),rx:reduce('rx'),tx:reduce('tx')}
}
export type Sample=ReturnType<typeof fleet>&{at:number}
export const signals=['cpu','ram','rx','tx'] as const
type Key=typeof signals[number]
const titles={cpu:'Mean CPU',ram:'Mean memory',rx:'Receive',tx:'Transmit'}
export function append(history:Sample[],sample:Sample){
 const last=history.at(-1)
 if(last?.at===sample.at)return history
 return [...history.filter(s=>s.at<sample.at&&sample.at-s.at<=600),sample].slice(-32)
}
export function Signal({name,current,history,large=false}:{name:Key,current:number,history:Sample[],large?:boolean}){
 const percent=name==='cpu'||name==='ram'
 const values=history.map(s=>s[name]).filter(Number.isFinite)
 const max=percent?100:Math.max(.001,...values)
 const end=history.at(-1)?.at??0
 const width=Math.max(60,end-(history[0]?.at??end))
 const format=(v:number)=>Number.isFinite(v)?v.toFixed(percent?0:v<1?3:2):'—'
 const points=history.map(s=>({x:300-298*(end-s.at)/width,y:53-49*Math.max(0,Math.min(1,s[name]/max))}))
 const path=points.map(({x,y},i)=>!Number.isFinite(y)?'':(i&&Number.isFinite(points[i-1].y)&&history[i].at-history[i-1].at<=55?'L':'M')+x+' '+y).join(' ')
 return <div className={'signal '+name}>
  <small>{titles[name]}</small>
  <strong>{format(current)}<small>{percent?'%':'Mb/s'}</small></strong>
  {!large&&percent&&<span className={'signal-gauge'+(Number.isFinite(current)?'':' missing')} aria-hidden="true"><u style={{width:(Number.isFinite(current)?Math.max(0,Math.min(100,current)):0)+'%'}}/></span>}
  {large&&<><svg viewBox="0 0 302 56" preserveAspectRatio="none" aria-hidden="true">
   <path d="M0 4H302 M0 28H302 M0 53H302" stroke="currentColor" opacity=".16"/>
   <path d={path} fill="none" stroke="currentColor" strokeWidth="2.5" vectorEffect="non-scaling-stroke"/>
   {points.map(({x,y},i)=>Number.isFinite(y)&&<circle key={i} cx={x} cy={y} r="2" fill="currentColor"/>)}
  </svg><small>{values.length>1?'Peak '+format(Math.max(...values))+' · '+values.length+' samples':values.length?'Collecting history':'No samples'}</small></>}
 </div>
}
export function Panel({title,children,open,style=''}:{title:string,children:ReactNode,open:()=>void,style?:string}){
 return <button className={'panel '+style} onClick={open}><span className="eyebrow">{title}<span aria-hidden="true">↗</span></span>{children}</button>
}
