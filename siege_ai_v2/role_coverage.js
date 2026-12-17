function mountRoleCoverage(){
 if(!tr||!motion?.live_samples?.length)return
 const roles=slots.filter(s=>s.symbol>0)
 if(!roles.length||new Set(roles.map(s=>s.symbol)).size!==roles.length)return
 const live=motion.live_samples
 const table=el('coverageRows'),select=el('missingPassage')
 const summary=roles.map(s=>({k:s.symbol,role:s.role,raw:0,estimated:0,missing:0,gaps:[],samples:new Uint8Array(tr.frames.length)}))
 const resets=data.camera?.radar_resets||[]
 const resetFor=g=>resets.find(r=>r.first<=g.end&&r.return_frame>g.start)
 const smooth=el('smooth')
 const original=smooth.checked
 smooth.checked=true
 let complete=0,blank=0
 try{
   for(const i of live){
     const visible=new Set(interpolated(i,0).team.map(p=>p[0]))
     const raw=new Set(tr.frames[i].team.map(p=>p[0]))
     const patched=new Set((motion.replacements?.[i]||[]).map(p=>p[0]))
     if(summary.every(s=>visible.has(s.k)))complete++
     if(!visible.size)blank++
     for(const s of summary){
       if(visible.has(s.k)){
         if(raw.has(s.k)&&!patched.has(s.k)){s.raw++;s.samples[i]=1}
         else {s.estimated++;s.samples[i]=2}
         continue
       }
       s.missing++;s.samples[i]=3
       const last=s.gaps.at(-1)
       if(!last||last.end+1!==i||breaks.has(i))s.gaps.push({start:i,end:i})
       else last.end=i
     }
   }
 }finally{smooth.checked=original}
 const seconds=n=>(n/tr.fps).toFixed(1)+' s'
 const percent=n=>(100*n/live.length).toFixed(1)+'%'
 const title=el('coverageTitle')
 title.textContent='Smoothed coverage · All '+roles.length+' roles visible '+percent(complete)+' of live play · '+seconds(blank)+' without team markers'+
   (resets.length?' · '+resets.length+' team resets':'')
 const active=new Set(live)
 function category(g){
   if(resetFor(g))return 'Team reset'
   if(!active.has(g.start-1)||!active.has(g.end+1)||breaks.has(g.start)||breaks.has(g.end+1))return 'Play boundary'
   return g.end-g.start+1<=tr.fps?'Brief loss':'Long loss'
 }
 function choose(s,jump){
   const counts=new Map()
   for(const g of s.gaps)counts.set(g.category,(counts.get(g.category)||0)+1)
   el('gapSummary').textContent=s.role+' · '+s.gaps.length+' gaps · '+Array.from(counts,([k,n])=>k+' '+n).join(' · ')
   const overlap=g=>(motion.hud_losses||[]).find(p=>p.first<=g.end&&p.last>=g.start)
   select.replaceChildren()
   for(const g of s.gaps){
     select.add(new Option(s.role+' · '+fmt(tr.start+g.start/tr.fps)+' · '+seconds(g.end-g.start+1)+' · '+g.category+(overlap(g)?' · '+hudLossAt.get(overlap(g).first):''),String(g.start)))
   }
   function show(seek){
     const gap=s.gaps[select.selectedIndex]
     if(!gap)return
     if(seek){
       stop()
       focus=s.k
       smooth.checked=true
       move(Math.floor((gap.start+gap.end)/2))
     }
     el('missingSource').hidden=!data.vod
     if(data.vod)el('missingSource').href=href(tr.start+Math.max(0,gap.start-tr.fps)/tr.fps)
     const inside=motion.unresolved?.find(g=>g.symbol===s.k&&g.left===gap.start-1&&g.right===gap.end+1)
     const reset=resetFor(gap)
     el('missingNote').textContent=s.role+' · '+(gap.end-gap.start+1)+' missing samples. '+
       (reset?'Radar faded and '+reset.jumps.length+' teammates reappeared too far away to have run there. Tracking restarts at '+fmt(tr.start+reset.return_frame/tr.fps)+'.':
        gap.category==='Play boundary'?'No continuous observations on both sides within this play.':
        inside?.reason==='multiple'?'Several paths fit the observations. Assigning one could switch players.':
        inside?'Internal gap. Inspect Tracking checks for the marker evidence.':'No continuous path verified across this passage.')
     const loss=overlap(gap)
     if(loss){
       const length=Math.min(loss.last,gap.end)-Math.max(loss.first,gap.start)+1
       el('missingNote').textContent+=' '+hudLossAt.get(loss.first)+'. Neither team had tracked radar markers for '+seconds(length)+' of this gap.'
     }
   }
   select.onchange=()=>show(true)
   show(jump)
 }
 for(const s of summary){
   for(const gap of s.gaps)gap.category=category(gap)
   s.gaps.sort((a,b)=>(b.end-b.start)-(a.end-a.start)||a.start-b.start)
   const row=table.insertRow()
   const button=document.createElement('button')
   button.textContent=s.role
   button.disabled=!s.gaps.length
   button.onclick=()=>choose(s,true)
   row.insertCell().append(button)
   for(const value of [s.raw,s.estimated,s.missing]){
     const cell=row.insertCell()
     cell.textContent=percent(value)
     cell.title=value+' samples · '+seconds(value)
   }
   row.insertCell().textContent=s.gaps.length?seconds(s.gaps[0].end-s.gaps[0].start+1):'—'
 }
 const first=summary.find(s=>s.gaps.length)
 if(first)choose(first,false)
 else select.hidden=el('missingSource').hidden=true
 el('roleCoverage').hidden=false
 return {summary,complete,blank}
}
const roleCoverageAudit=mountRoleCoverage()
