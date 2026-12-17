var showPlayerRoutes,clearLane
function mountLanes(){
 const lanes=data.player_log?.lanes
 if(!tr||!lanes?.routes.length||lanes.action_eligible!==false||lanes.match_id!==data.match_id||
    lanes.track_key!==data.track_key||lanes.control_key!==data.control.control_key)return
 const rows=lanes.routes,pick=el('lanePick'),kind=el('laneKind')
 const playerName=uid=>uid&&data.players.find(p=>p.uid===uid)?.name
 const club=s=>data.clubs[s==='HOME'?0:1]
 let active=null,subset=rows
 clearLane=()=>{active=null}
 el('lanePanel').hidden=false
 el('laneCount').textContent=rows.length+' windows · '+lanes.eligible_samples+' of '+lanes.control_samples+' control samples usable'
 kind.add(new Option('All routes',''))
 for(const [name,n] of Object.entries(lanes.counts))kind.add(new Option(name+' ('+n+')',name))
 function show(jump){
   const r=subset[pick.selectedIndex]
   if(!r)return
   const info=[r.kind, r.length_m+' m route',r.gain_m+' m forward',r.receiver_room_m+' m to nearest opponent at target']
   if(r.receiver_uid)info.push('Target candidate · '+playerName(r.receiver_uid)+' ?')
   if(r.screen_uid)info.push('Screen candidate · '+playerName(r.screen_uid)+' ?')
   if(r.clearance_m!=null)info.push('Nearest defender '+r.clearance_m+' m from line')
   if(r.next_clearance_m!=null)info.push('Next defender '+r.next_clearance_m+' m from line')
   el('laneEvidence').textContent=info.join(' · ')
   el('laneNote').textContent='Gold ring · Ball origin from camera contact in '+r.camera_samples+'/'+r.geometry.length+' samples, radar and camera together otherwise. Median distances · At least '+r.defenders_min+' of 11 defenders visible · '+r.other_routes+' other routes with visible space throughout (dashed). Geometry only. Pass choice and interception unconfirmed.'
   if(jump){stop();focus=0;clearRunner?.();active=r;move(r.last)}
 }
 function populate(group,jump){
   subset=group
   pick.replaceChildren()
   for(const [i,r] of group.entries())pick.add(new Option(fmt(tr.start+r.last/tr.fps)+' · '+club(r.team)+' · '+r.kind,i))
   show(jump)
 }
 kind.onchange=()=>populate(rows.filter(r=>!kind.value||kind.value===r.kind),true)
 pick.onchange=el('laneShow').onclick=()=>show(true)
 el('lanePlay').onclick=()=>{show(true);replaySpan({start:active.first,end:active.last})}
 el('laneClear').onclick=()=>{active=null;draw()}
 showPlayerRoutes=p=>{
   const routes=rows.filter(r=>p.uid&&(r.screen_uid===p.uid||r.receiver_uid===p.uid))
   const b=el('logRoutes')
   b.hidden=!routes.length
   b.textContent='Review '+routes.length+' passing lane windows'
   b.onclick=()=>{
     if(kind.lastElementChild?.value==='person')kind.lastElementChild.remove()
     kind.add(new Option(p.name+' · Candidate','person'))
     kind.value='person'
     populate(routes,true)
     el('pitch').scrollIntoView({block:'center'})
   }
 }
 const all=kind.onchange
 kind.onchange=()=>{if(kind.value!=='person'){if(kind.lastElementChild.value==='person')kind.lastElementChild.remove();all()}}
 populate(rows,false)
 return alpha=>{
   if(!active||index<active.first||index>active.last)return
   const points=active.geometry[index-active.first]
   const next=active.geometry[index-active.first+1]
   const [ball,target,screen,...others]=points.map((p,j)=>{
     if(!p)return null
     const f=el('smooth').checked&&next?alpha:0
     return p.map((v,k)=>(v+f*((next?.[j]?.[k]??v)-v))*8)
   })
   ctx.save()
   const line=(end,color,dash)=>{
     ctx.strokeStyle=color;ctx.lineWidth=4;ctx.setLineDash(dash);ctx.beginPath()
     ctx.moveTo(...ball);ctx.lineTo(...end);ctx.stroke()
   }
   for(const other of others)line(other,'#8bdad0',[7,7])
   line(target,screen?'#ffbf6a':'#aeef87',[])
   for(const [p,c] of [[target,'#eee'],[screen,'#ffbf6a'],[ball,'#ffe191']]){
     if(!p)continue
     ctx.strokeStyle=c;ctx.lineWidth=3;ctx.beginPath();ctx.arc(...p,18,0,Math.PI*2);ctx.stroke()
   }
   ctx.beginPath();ctx.fillStyle='#ffe191';ctx.arc(...ball,5,0,Math.PI*2);ctx.fill()
   ctx.restore()
 }
}
