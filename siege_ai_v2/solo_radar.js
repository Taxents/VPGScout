// The anonymous layer shares a clock with the camera. It never writes to the event ledger.
const solo=radarOnly||(fallback&&data.solo?.analysis_eligible===false&&data.solo.match_id===data.match_id&&
 data.solo.start===fallback.start&&data.solo.fps===fallback.fps&&
 data.solo.frames.length===fallback.frames.length&&data.solo.ball.length===fallback.frames.length?data.solo:null)
function discSide(side){return solo?.layout==='discs'?side===0:side===1}
function contrastPlayback(stream,camera=false,peer=false){
 const other=peer&&stream?.peer_paths?.analysis_eligible===false?stream.peer_paths.paths:[]
 const extra=camera&&stream?.camera_paths?.analysis_eligible===false?stream.camera_paths.paths:[]
 if(!stream?.contrast?.length&&!extra.length&&!other.length)return null
 const frames=stream.frames.slice(),next=[new Map(),new Map()],prev=[new Map(),new Map()]
 for(const link of stream.contrast??[]){
  const {side,src,dst,end,start,points}=link
  points.forEach(([x,y],offset)=>{
   const i=end+1+offset
   if(frames[i]===stream.frames[i])frames[i]=frames[i].map(g=>g.slice())
   frames[i][side].push([x,y,src,0,link.method??'contrast'])
  })
  next[side].set(src,{at:start-1,key:dst})
  prev[side].set(dst,{at:start,key:src})
 }
 for(const {key,first,points,dst} of extra){
  points.forEach(([x,y],offset)=>{
   const i=first+offset
   if(frames[i]===stream.frames[i])frames[i]=frames[i].map(g=>g.slice())
   frames[i][0].push([x,y,key,0,'camera'])
  })
  if(dst!==null){
   const at=first+points.length
   next[0].set(key,{at:at-1,key:dst})
   prev[0].set(dst,{at,key})
  }
 }
 for(const [j,{first,side,points}] of other.entries()){
  points.forEach(([x,y],offset)=>{
   const i=first+offset
   if(frames[i]===stream.frames[i])frames[i]=frames[i].map(g=>g.slice())
   frames[i][side].push([x,y,-1-j,0,'peer'])
  })
 }
 return {frames,next,prev}
}
const contrast=contrastPlayback(solo)
const peerRecovery=solo?.peer_paths?.analysis_eligible===false&&solo.peer_paths.paths?.length?contrastPlayback(solo,false,true):null
const cameraRecovery=solo?.camera_paths?.analysis_eligible===false&&solo.camera_paths.paths?.length?contrastPlayback(solo,true):null
const unclassified=new Map()
for(const clip of solo?.unclassified??[]){
 clip.frames.forEach((row,j)=>{
  const t=clip.first+j
  if(solo.frames[t]?.every(g=>!g.length))unclassified.set(t,row)
 })
}
let soloFocus=null
if(solo){
 if(radarOnly){
  el('soloMode').parentElement.hidden=true
  el('ref').textContent='Possible VPG fixture '+data.match_id
  el('context').textContent='Radar review only · Check the source to confirm the fixture. Player names, touches and ratings are withheld.'
 }
 el('opening').parentElement.style.display='none'
 if(!data.lobby){
  el('lineup').textContent='Movement review'
  el('lineup').parentElement.nextElementSibling.textContent='Follow one marker through a continuous stretch of play. Distance shows the furthest observed position from the start on a nominal 105 × 68 m pitch.'
  el('slots').closest('table').hidden=true
  const panel=el('lobbyProof')
  const note=document.createElement('p')
  note.textContent='At least eight markers per side in '+(100*solo.both_eight/solo.live).toFixed(1)+'% of live samples. Median count '+solo.median+' of 22.'
  panel.append(note)
  const candidate=solo.selected
  if(candidate?.analysis_eligible===false&&candidate.sightings.length&&data.vod){
   const header=document.createElement('h3'),description=document.createElement('p')
   header.textContent='Selected player candidate · '+candidate.name+' · '+candidate.role
   description.textContent='The HUD shows #'+candidate.number+' '+candidate.name+' and the lobby links this account to '+candidate.role+'. Gold marks a direct camera and radar match. No name is assigned to actions or ratings. '
   const lobby=document.createElement('a')
   lobby.textContent='Check lobby';lobby.href=href(candidate.times[0]);lobby.target='_blank';lobby.rel='noopener'
   description.append(lobby)
   const select=document.createElement('select')
   select.id='starPick'
   select.add(new Option('Inspect '+candidate.sightings.length+' sightings',''))
   candidate.sightings.forEach((s,j)=>select.add(new Option(fmt(solo.start+s.i/6)+' · '+s.anchors+' teammates · '+s.error.toFixed(1)+' px error',String(j))))
   select.onchange=()=>{
    stop();soloFocus=null
    if(select.value===''){draw();return}
    const s=candidate.sightings[Number(select.value)]
    soloFocus={side:0,key:s.key,sample:s.i}
    el('soloMode').checked=true;move(s.i)
   }
   panel.append(header,description,select)
   selectedPassages(panel,candidate,select)
   selectedContext(panel,candidate,select)
  }
  const table=document.createElement('table')
  table.innerHTML='<thead><tr><th>Marker</th><th>Start</th><th>Duration</th><th>From start</th><th>Detected</th></tr></thead>'
  const paths=new Map()
  solo.frames.forEach((frame,i)=>frame.forEach((group,side)=>group.forEach(([x,y,key,q])=>{
   const id=side+'/'+key
   if(!paths.has(id))paths.set(id,{side,key,first:i,last:i,seen:0})
   const path=paths.get(id)
   path.last=i
   if(q){
    path.seen++
    if(path.x===undefined){path.x=x;path.y=y;path.range=0}
    path.range=Math.max(path.range,Math.hypot((x-path.x)*105/194,(y-path.y)*68/106))
   }
  })))
  const selected=[]
  for(const side of [0,1]){
   const ranked=[...paths.values()].filter(p=>p.side===side&&p.range>=15&&p.last-p.first>=18&&p.seen>=.85*(p.last-p.first+1)).sort((a,b)=>b.seen-a.seen)
   const picks=[]
   for(const p of ranked){
    if(picks.every(q=>Math.abs(p.first-q.first)>60))picks.push(p)
    if(picks.length===4)break
   }
   selected.push(...picks)
  }
  selected.sort((a,b)=>a.first-b.first).forEach(p=>{
   const tr=table.insertRow(),button=document.createElement('button')
   button.textContent=discSide(p.side)?'● Disc':'▲ Triangle'
   button.style.color=p.side?'#ff8b79':'#80dfff'
   button.onclick=()=>{
    stop();soloFocus=p;el('soloMode').checked=true;move(p.first)
    el('play').textContent='Pause';animate(p.last,1)
   }
   tr.insertCell().append(button)
   tr.insertCell().textContent=fmt(solo.start+p.first/solo.fps)
   tr.insertCell().textContent=((p.last-p.first)/solo.fps).toFixed(1)+' s'
   tr.insertCell().textContent='~'+Math.round(p.range)+' m'
   tr.insertCell().textContent=p.seen+' / '+(p.last-p.first+1)
  })
  panel.append(table)
  addOffBall(panel,solo)
 }
 if(!index){
  const first=solo.frames.findIndex(row=>row.every(g=>g.length>=8))
  if(first>0)index=first
 }
 setupCrossings(solo)
 setupFadeReview(solo)
 el('soloOptions').hidden=false
 if(peerRecovery){
  const toggle=document.createElement('input'),label=node('label',''),jump=node('button','Next opposing view')
  toggle.type='checkbox';toggle.id='peerEstimate'
  toggle.onchange=()=>{
   if(toggle.checked){
    soloFocus=null
    el('soloMode').checked=el('soloFill').checked=true
    if(cameraRecovery)el('cameraEstimate').checked=false
   }
   draw()
  }
  label.append(toggle,' Opposing radar')
  jump.id='nextPeer'
  jump.onclick=()=>{
   stop()
   const paths=solo.peer_paths.paths,w=paths.find(v=>v.first>index)??paths[0]
   toggle.checked=true
   toggle.onchange()
   move(w.first)
  }
  el('soloOptions').append(label,jump)
 }
 if(cameraRecovery){
  const toggle=document.createElement('input'),label=node('label',''),jump=node('button','Next camera estimate')
  toggle.type='checkbox';toggle.id='cameraEstimate';toggle.onchange=()=>{
   if(toggle.checked&&peerRecovery)el('peerEstimate').checked=false
   draw()
  }
  label.append(toggle,' Camera estimates with smoothing')
  jump.id='nextEstimate'
  jump.onclick=()=>{
   stop()
   const paths=solo.camera_paths.paths.slice().sort((a,b)=>a.first-b.first),w=paths.find(v=>v.first>index)??paths[0]
   soloFocus=null
   if(peerRecovery)el('peerEstimate').checked=false
   toggle.checked=el('soloFill').checked=el('soloMode').checked=true
   move(w.first)
  }
  el('soloOptions').append(label,jump)
 }
 el('soloMode').onchange=el('soloFill').onchange=()=>draw()
 el('soloNext').onclick=()=>{
  stop()
  const n=solo.frames.length
  for(let k=1;k<=n;k++){
   const j=(index+k)%n
   if(solo.frames[j].every(g=>g.length>=9)&&!solo.frames[(j+n-1)%n].every(g=>g.length>=9)){move(j);return}
  }
 }
}
function selectedContext(panel,candidate,sighting){
 const cuts=new Set([...(solo.cuts||[]),...(fallback?.cuts||[])])
 const spans=new Map()
 for(const w of candidate.contexts||[]){
   if(w.action_eligible!==false||w.first<0||w.last>=solo.frames.length||
      w.last-w.first<4||w.anchor<w.first||w.anchor>w.last||
      Math.max(w.anchor-w.first,w.last-w.anchor)>18||
      w.points.length!==w.last-w.first+1)continue
   const j=candidate.sightings.findIndex(h=>h.i===w.anchor&&h.key===w.key)
   if(j<0||!w.points.every(([x,y],offset)=>{
      const i=w.first+offset
      const hits=solo.frames[i][0].filter(p=>p[2]===w.key)
      return !cuts.has(i)&&hits.length===1&&hits[0][3]>=190&&hits[0][0]===x&&hits[0][1]===y
   }))continue
   spans.set(j,{...w,checks:[w.anchor]})
   sighting.options[j+1].textContent+=' · motion'
 }
 if(!spans.size)return
 const play=node('button','Replay around sighting')
 play.id='contextPlay'
 play.disabled=true
 sighting.addEventListener('change',()=>{play.disabled=!spans.has(sighting.selectedIndex-1)})
 play.onclick=()=>{
   const w=spans.get(sighting.selectedIndex-1)
   if(!w)return
   soloFocus={side:0,key:w.key,passage:w}
   el('soloMode').checked=true
   replaySpan({start:w.first,end:w.last})
 }
 sighting.after(play,node('p','Choose a sighting marked “motion” for up to three seconds on each side. Gold marks the chosen sighting. White follows an anonymous marker and stops at uncertainty.'))
}
function selectedPassages(panel,candidate,sighting){
 const cuts=new Set([...(solo.cuts||[]),...(fallback?.cuts||[])])
 const valid=(candidate.passages||[]).filter(w=>{
   if(w.action_eligible!==false||w.first<0||w.last>=solo.frames.length||w.last-w.first<4||
      w.points.length!==w.last-w.first+1||w.checks[0]!==w.first||w.checks.at(-1)!==w.last)return false
   if(!w.checks.every((t,j)=>candidate.sightings.some(h=>h.i===t&&h.key===w.key)&&
      (!j||t>w.checks[j-1]&&t-w.checks[j-1]<=18)))return false
   return w.points.every(([x,y],j)=>{
     const i=w.first+j
     const hits=solo.frames[i][0].filter(p=>p[2]===w.key)
     return !cuts.has(i)&&hits.length===1&&hits[0][3]>=190&&hits[0][0]===x&&hits[0][1]===y
   })
 })
 if(!valid.length)return
 const pick=node('select',''),play=node('button','Replay path'),note=node('p','')
 pick.id='selectedPath';play.id='selectedPlay';note.id='selectedNote'
 pick.setAttribute('aria-label','Selected player movement')
 pick.add(new Option('Inspect '+valid.length+' candidate paths',''))
 valid.forEach((w,j)=>pick.add(new Option(fmt(solo.start+w.first/solo.fps)+' · '+((w.last-w.first)/solo.fps).toFixed(1)+' s · '+w.displacement_m+' m displacement',String(j))))
 function show(run){
   stop();soloFocus=null;sighting.value=''
   if(el('contextPlay'))el('contextPlay').disabled=true
   if(pick.value===''){
     if(!run){note.textContent='';draw();return}
     pick.value='0'
   }
   const w=valid[Number(pick.value)]
   soloFocus={side:0,key:w.key,passage:w}
   el('soloMode').checked=true
   note.textContent=w.checks.length+' direct camera matches · '+w.points.length+' measured radar positions. White marks the candidate between gold sightings. The link ends at the final sighting.'
   if(run)replaySpan({start:w.first,end:w.last})
   else move(w.first)
 }
 pick.onchange=()=>show(false)
 play.onclick=()=>show(true)
 sighting.addEventListener('change',()=>{pick.value='';note.textContent=''})
 panel.append(pick,play,note)
}
function drawSolo(alpha,paintOnly){
 const canvas=el('pitch')
 if(canvas.width!==840){canvas.width=840;canvas.height=544}
 el('cameraOptions').hidden=true
 const fill=el('soloFill').checked,t=solo.start+index/solo.fps
 const preview=fill&&soloFocus?.crossing
 const recovery=!fill||preview?null:soloFocus?contrast:
  peerRecovery&&el('peerEstimate')?.checked?peerRecovery:
  cameraRecovery&&el('cameraEstimate')?.checked?cameraRecovery:contrast
 const frames=preview?soloFocus.frames:recovery?.frames??solo.frames
 const fr=unclassified.get(index)??frames[index]
 // Leave room for the full marker and focus ring beyond the goal lines.
 const xy=p=>[24+(p[0]-14)*792/194,16+(p[1]-11)*512/106]
 const point=(p,q)=>xy(q&&fill?[p[0]+alpha*(q[0]-p[0]),p[1]+alpha*(q[1]-p[1])]:p)
 ctx.fillStyle='#153e39';ctx.fillRect(0,0,840,544)
 ctx.strokeStyle='#54847a';ctx.lineWidth=2;ctx.strokeRect(24,16,792,512);ctx.strokeRect(420,16,0,512)
 ctx.beginPath();ctx.arc(420,272,69,0,Math.PI*2);ctx.stroke()
 for(const x of [24,692])ctx.strokeRect(x,120,124,304)
 let observed=0,estimates=0
 const markers=[]
 for(const [side,group] of fr.entries()){
  const colour=side?'#ff8b79':'#80dfff'
  for(const p of group){
   if(!p[3]&&!fill)continue
   const link=recovery?.next[side].get(p[2])
   const nextKey=link?.at===index?link.key:p[2]
   const q=(unclassified.get(index+1)??frames[index+1])?.[side].find(r=>r[2]===nextKey)
   const [x,y]=point(p,q)
   ctx.save();ctx.strokeStyle=colour;ctx.globalAlpha=.5;ctx.beginPath();ctx.moveTo(x,y)
   let trailKey=p[2]
   for(let j=index-1;j>=Math.max(0,index-6);j--){
    const back=recovery?.prev[side].get(trailKey)
    if(back?.at===j+1)trailKey=back.key
    const prev=(unclassified.get(j)??frames[j])[side].find(r=>r[2]===trailKey)
    if(!prev||!fill&&!prev[3])break
    ctx.lineTo(...xy(prev))
   }
   ctx.stroke();ctx.restore()
   markers.push({x,y,p,side,colour})
  }
 }
 paintRunners?.(alpha)
 // Draw every trail beneath every marker, including overlapping paths.
 for(const {x,y,p,side,colour} of markers){
   ctx.beginPath()
   if(discSide(side))ctx.arc(x,y,7,0,Math.PI*2)
   else{ctx.moveTo(x,y-8);ctx.lineTo(x-8,y+6);ctx.lineTo(x+8,y+6);ctx.closePath()}
   ctx.fillStyle=colour;ctx.fill();ctx.strokeStyle='#102824';ctx.stroke()
   if(p[3])observed++
   else{
    estimates++
    ctx.save();ctx.strokeStyle='#f6faf8';ctx.lineWidth=1.5;ctx.setLineDash([3,3])
    ctx.beginPath();ctx.arc(x,y,10,0,Math.PI*2);ctx.stroke();ctx.restore()
   }
   if(p[4]==='peer'){
    ctx.save();ctx.strokeStyle='#baf995';ctx.lineWidth=2;ctx.beginPath();ctx.arc(x,y,13,0,Math.PI*2);ctx.stroke();ctx.restore()
   }
   if(preview&&side===0&&index>=preview.first-6&&index<=preview.last+6&&preview.incoming.includes(p[2])){
    ctx.save();ctx.beginPath();ctx.arc(x,y,14,0,Math.PI*2)
    ctx.strokeStyle=p[2]===preview.incoming[0]?'#ffcd55':'#f1a2ed';ctx.stroke();ctx.restore()
   }
   const path=soloFocus?.passage
   if(soloFocus?.key===p[2]&&soloFocus.side===side&&
      (!path||index>=path.first&&(index<path.last||index===path.last&&alpha===0))&&
      (!soloFocus.fade||index>=soloFocus.first-6&&index<=soloFocus.end+6)&&
      (soloFocus.sample===undefined||soloFocus.sample===index&&p[3]&&alpha===0)){
    ctx.beginPath();ctx.arc(x,y,13,0,Math.PI*2);ctx.strokeStyle=soloFocus.sample!==undefined||path?.checks.includes(index)&&alpha===0?'#ffdc59':'#fff';ctx.stroke()
   }
 }
 const ball=solo.ball[index]
 if(ball){
  const [x,y]=xy(ball)
  ctx.strokeStyle='#ffdc59';ctx.lineWidth=4;ctx.beginPath()
  ctx.moveTo(x-7,y);ctx.lineTo(x+7,y);ctx.moveTo(x,y-7);ctx.lineTo(x,y+7);ctx.stroke()
 }
 if(!observed&&!estimates){
  ctx.fillStyle='#d3e6ee';ctx.font='20px Segoe UI';ctx.textAlign='center'
  ctx.fillText('No reliable radar positions here',420,245)
 }
 if(paintOnly)return
 el('time').textContent=fmt(t);el('scrub').value=index
 el('playbackTitle').textContent='Anonymous radar'
 el('viewLegend').textContent=(discSide(0)?'Blue discs and red triangles':'Blue triangles and red discs')+' represent the two sets of radar markers. Dashed rings show estimated positions. The gold cross is a possible ball location. Times refer to the archive.'
 el('source').hidden=!data.vod
 if(data.vod)el('source').href=href(t)
 el('opening').parentElement.hidden=true
 el('detail').textContent='Shapes follow the broadcast radar. Dashed rings mark estimated positions. Trails cover up to one second. No names or touches are assigned.'
 if(recovery){
  const count=fr.flat().length-solo.frames[index].flat().length
  if(count)el('detail').textContent=count+' estimated from faint radar markers tracked between clear detections. Turn off smoothing to compare.'
 }
 if(fr.flat().some(p=>p[4]==='motion'))el('detail').textContent='Short gap · Positions interpolated between compatible movements. Turn off smoothing to see the observations.'
 if(fr.flat().some(p=>p[4]==='peer'))el('detail').textContent='Opposing radar · Green rings show anonymous movement from the other broadcast. No player or touch is assigned.'
 if(fr[0].some(p=>p[4]==='camera'))el('detail').textContent='Camera estimates active · Dashed rings include positions projected from overhead markers. Turn off camera estimates to compare.'
 if(unclassified.has(index)){
  el('playbackTitle').textContent='Radar visible · Play unconfirmed'
  el('detail').textContent='The radar stays visible during a camera change. These detections are excluded from match analysis.'
 }
 if(preview&&index>=preview.first-6&&index<=preview.last+6)el('detail').textContent='Close encounter · Gold and pink rings show possible continuations. Dashed rings mark estimated positions.'
 if(soloFocus?.passage&&index>=soloFocus.passage.first&&index+alpha<=soloFocus.passage.last){
   el('detail').textContent=solo.selected.name+' · '+solo.selected.role+' candidate · '+
     (alpha===0&&soloFocus.passage.checks.includes(index)?'Camera and radar sighting':soloFocus.passage.anchor!==undefined?'Anonymous movement around one sighting · Identity unconfirmed':'Continuous radar observation between sightings')
 }
 if(soloFocus?.sample===index&&alpha===0)el('detail').textContent='Candidate · '+solo.selected.name+' · '+solo.selected.role+' · single observed sample only'
 el('readout').textContent=observed+' detected · '+estimates+' estimated · '+(ball?'Gold ball candidate':'Ball unresolved')
 updateBall?.()
}

function offBallExamples(stream){
 const excluded=new Set(fallback?.cuts||stream.cuts||[])
 const spans=[],distance=(a,b)=>Math.hypot((a[0]-b[0])*105/194,(a[1]-b[1])*68/106)
 const median=v=>{v.sort((a,b)=>a-b);return (v[Math.floor(v.length/2)]+v[Math.floor((v.length-1)/2)])/2}
 for(let first=0;first+12<stream.frames.length;first+=3){
  const last=first+12,ball=stream.ball.slice(first,last+1)
  if(ball.some((p,i)=>excluded.has(first+i)||!p||i&&distance(p,ball[i-1])>7.5))continue
  for(const side of [0,1]){
   const group=stream.frames[first][side]
   const moves=[]
   for(const p of group){
    const path=ball.map((b,i)=>stream.frames[first+i][side].find(q=>q[2]===p[2]))
    if(path.some((q,i)=>!q||q[3]<180||i&&distance(q,path[i-1])>2.65))continue
    const end=path[12],dx=(end[0]-p[0])*105/194,dy=(end[1]-p[1])*68/106
    moves.push({path,dx,dy,key:p[2],range:Math.hypot(dx,dy)})
   }
   if(moves.length<5)continue
   for(const m of moves){
    if(m.range<8)continue
    const near=Math.min(...m.path.map((p,i)=>distance(p,ball[i])))
    if(near<6)continue
    const travel=m.path.slice(1).reduce((s,p,i)=>s+distance(p,m.path[i]),0)
    if(m.range<.8*travel)continue
    const peers=moves.filter(q=>q!==m).map(q=>(q.dx*m.dx+q.dy*m.dy)/m.range)
    const groupShift=median(peers)
    const delta=m.range-groupShift
    if(delta>=5)spans.push({first,last,side,key:m.key,range:m.range,near,groupShift,delta,peers:peers.length})
   }
  }
 }
 const selected=[]
 for(const m of spans.sort((a,b)=>b.delta-a.delta)){
  if(selected.every(s=>Math.abs(s.first-m.first)>24))selected.push(m)
  if(selected.length>=40)break
 }
 return selected.sort((a,b)=>a.first-b.first)
}
function addOffBall(panel,stream){
 const spans=offBallExamples(stream)
 if(!spans.length)return
 const area=document.createElement('div')
 area.style.cssText='border-top:1px solid #293447;margin-top:18px;padding-top:14px'
 area.innerHTML='<nav><b>Off-ball movement candidates</b><small>2-second samples</small></nav><p>Only passages with a visible gold candidate and continuous detections. Check the original before judging intent or possession.</p><nav><select aria-label="Movement example" id="soloPick"></select><button id="soloRun">Replay at ½ speed</button></nav><p id="soloReason"></p>'
 panel.append(area)
 const pick=el('soloPick')
 spans.forEach((s,j)=>pick.add(new Option(fmt(stream.start+s.first/6)+(discSide(s.side)?' · Disc':' · Triangle'),j)))
 function explain(s){
  const shift=Math.abs(s.groupShift).toFixed(1)
  el('soloReason').textContent='The marker moved '+s.range.toFixed(1)+' m. Median movement of '+s.peers+' other markers on the same side was '+shift+' m '+(s.groupShift<0?'in the opposite direction':'along that path')+'. Closest observed ball distance was '+s.near.toFixed(1)+' m. All 13 samples were detected.'
 }
 function show(play){
  const s=spans[+pick.value]
  stop();soloFocus=s;el('soloMode').checked=true;move(s.first);explain(s)
  if(play){el('play').textContent='Pause';animate(s.last,.5)}
 }
 pick.onchange=()=>show(false)
 el('soloRun').onclick=()=>show(true)
 explain(spans[0])
}

function setupFadeReview(stream){
 if(!stream.stats?.[0]?.extended)return
 const bounds=new Map()
 stream.frames.forEach(([group],i)=>group.forEach(([x,y,key,q])=>{
  if(!bounds.has(key))bounds.set(key,{key,first:i,last:i})
  const path=bounds.get(key)
  path.last=i
  if(q){path.lo??=i;path.hi=i}
 }))
 const spans=[]
 for(const {key,first,last,lo,hi} of bounds.values()){
  if(lo===undefined)continue
  if(first<lo)spans.push({key,first,end:lo-1,anchor:lo,before:true})
  if(last>hi)spans.push({key,first:hi+1,end:last,anchor:hi,before:false})
 }
 spans.sort((a,b)=>a.first-b.first||a.key-b.key)
 const count=spans.reduce((sum,s)=>sum+s.end-s.first+1,0)
 if(count!==stream.stats[0].extended)return
 const pick=el('fadePick')
 el('fadeCount').textContent='Recovered movement · '+spans.length+' passages'
 el('fadeTools').hidden=false
 pick.add(new Option('Choose a passage',''))
 spans.forEach((s,j)=>pick.add(new Option(fmt(stream.start+s.first/stream.fps)+' · '+((s.end-s.first+1)/stream.fps).toFixed(2)+' s · '+(s.before?'before':'after')+' detection',String(j))))
 function show(play){
  stop()
  if(pick.value===''){
   if(!play){soloFocus=null;el('fadeNote').textContent='';draw();return}
   pick.value='0'
  }
  const span=spans[Number(pick.value)]
  soloFocus={...span,side:0,fade:true}
  el('soloMode').checked=true
  if(!play)el('soloFill').checked=true
  el('fadeNote').textContent='The white ring follows one anonymous triangle. The second reader estimates '+(span.end-span.first+1)+' samples '+(span.before?'before':'after')+' its measured path. Turn off smoothing to compare the raw positions.'
  move(play?Math.max(0,span.first-6):span.first)
  if(play){el('play').textContent='Pause';animate(span.end+6,.5)}
 }
 pick.onchange=()=>show(false)
 el('fadeRun').onclick=()=>show(true)
}


function setupCrossings(stream){
 if(!stream.crossings?.length)return
 const pick=el('crossingPick')
 el('crossingCount').textContent='Close encounters · '+stream.crossings.length+' candidates'
 el('crossingTools').hidden=false
 pick.add(new Option('Choose a passage',''))
 stream.crossings.forEach((s,j)=>{
  const count=s.links.reduce((n,l)=>n+l.points.length,0)
  pick.add(new Option(fmt(stream.start+s.first/stream.fps)+' · '+count+' estimated samples',String(j)))
 })
 function show(play){
  stop()
  if(pick.value===''){
   if(!play){soloFocus=null;draw();return}
   pick.value='0'
  }
  const crossing=stream.crossings[Number(pick.value)]
  const frames=stream.frames.slice()
  // Alias the whole outgoing fragment in the preview so its trail never resets mid-run.
  const lo=Math.max(0,crossing.first-6),hi=Math.min(frames.length-1,crossing.last+6)
  for(let i=lo;i<frames.length;i++){
   if(i>hi&&!stream.frames[i][0].some(p=>crossing.outgoing.includes(p[2])))break
   const [group,other]=stream.frames[i]
   const visible=group.map(p=>{
    const link=crossing.links.find(l=>p[2]===l.dst)
    return link?[p[0],p[1],link.src,p[3]]:p
   })
   for(const link of crossing.links){
    if(i>link.end&&i<link.start)visible.push([...link.points[i-link.end-1],link.src,0])
   }
   frames[i]=[visible,other]
  }
  soloFocus={crossing,frames}
  el('soloMode').checked=true
  if(!play)el('soloFill').checked=true
  move(play?lo:crossing.first)
  if(play){el('play').textContent='Pause';animate(hi,.5)}
 }
 pick.onchange=()=>show(false)
 el('crossingRun').onclick=()=>show(true)
}

