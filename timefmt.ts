export const DISPLAY_TIMEZONE='America/New_York'

const zonedParts=(unix:number,timeZone:string)=>{
 const date=new Date(unix*1000)
 const fmt=new Intl.DateTimeFormat('en-US',{
  timeZone,
  year:'numeric',month:'2-digit',day:'2-digit',
  hour:'2-digit',minute:'2-digit',second:'2-digit',
  hourCycle:'h23'
 })
 return Object.fromEntries(fmt.formatToParts(date).map(part=>[part.type,part.value]))
}

export function easternOffsetMinutes(unix:number,timeZone=DISPLAY_TIMEZONE){
 const local=zonedParts(unix,timeZone)
 const utc=zonedParts(unix,'UTC')
 const localMs=Date.UTC(+local.year,+local.month-1,+local.day,+local.hour,+local.minute,+local.second)
 const utcMs=Date.UTC(+utc.year,+utc.month-1,+utc.day,+utc.hour,+utc.minute,+utc.second)
 return Math.round((localMs-utcMs)/60000)
}

const offsetLabel=(unix:number,timeZone=DISPLAY_TIMEZONE)=>{
 const minutes=easternOffsetMinutes(unix,timeZone)
 const sign=minutes<=0?'-':'+'
 const abs=Math.abs(minutes)
 const hh=String(Math.floor(abs/60)).padStart(2,'0')
 const mm=String(abs%60).padStart(2,'0')
 return `UTC${sign}${hh}:${mm}`
}

export function formatEastern(unix:number,timeZone=DISPLAY_TIMEZONE){
 if(!Number.isFinite(unix))return '—'
 const p=zonedParts(unix,timeZone)
 return `${p.year}-${p.month}-${p.day} ${p.hour}:${p.minute}:${p.second} ${offsetLabel(unix,timeZone)}`
}

export function formatEasternClock(unix:number,timeZone=DISPLAY_TIMEZONE){
 if(!Number.isFinite(unix))return '—'
 const p=zonedParts(unix,timeZone)
 return `${p.hour}:${p.minute}:${p.second} ${offsetLabel(unix,timeZone)}`
}
