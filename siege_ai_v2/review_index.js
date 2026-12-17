function mountPlayerLog(){
 const log=data.player_log
 if(!tr||!log||log.track_key!==data.track_key||log.control_key!==data.control?.control_key)return ()=>{}
 const pick=el('logPlayer'),strip=el('logCoverage'),events=el('logActions')
 const phase={'unavailable':'#394458','unlinked':'#626f86','team control':'#70e1b5','opponent control':'#ecaa68','unknown control':'#8faafd'}
 const labels={POSSESSION_WON:'Possible recovery',POSSESSION_LOST:'Last control before loss',OFF_BALL_RUN:'Off-ball run',PASS:'Pass',CARRY:'Carry'}
 const players=log.players
 el('playerLog').hidden=false
 const source=log.revision_source
 const display=new Map()
 function project(){
   for(const [i,p] of players.entries()){
     const model=p.events.filter(([,action,id])=>!source||!reviewedContacts.has(source.links[id]))
     const manual=[]
     if(source&&p.uid)for(const d of reviewedContacts.values()){
       if(d.outcome!=='gain')continue
       const ev=data.control.events[d.event]
       for(const [field,label] of [['lastPlayer','Previous controller'],['collector','Collector'],['challenger','Challenger']])
         if(d[field]===p.uid)manual.push([field==='lastPlayer'?ev.first:ev.last,label,d.event,true])
     }
     display.set(p,{model,manual})
     const title=[p.team,p.lobby_role||p.lineup_role,p.name,model.length+' to review',manual.length?manual.length+' reviewed roles':''].filter(Boolean).join(' · ')
     if(pick.options[i])pick.options[i].text=title
     else pick.add(new Option(title,i))
   }
 }
 project()
 pick.selectedIndex=Math.max(0,players.findIndex(p=>p.events.length))
 const current=()=>players[pick.selectedIndex]
 const kind=el('logKind'),clip=el('logClip'),play=el('logPlay')
 const intervals=()=>current().position_review?.basis==='lobby and radar'
   ?current().position_review.intervals:current().intervals.filter(r=>r[2]!==null)
 function context(){
   const w=current().position_review?.clips[+clip.value]
   const nearby=el('logNearby');nearby.replaceChildren()
   if(!w||!clip.options.length){el('logContext').textContent='No complete movement window.';return}
   const details=[w.kind,w.control?w.control+' control':'Control unknown',w.depth+' m from own goal line']
   if(w.pair){
     const q=w.pair
     details.push(q.kind+' · same opponent '+q.start_m+' m to '+q.end_m+' m')
     if(q.nearest_end_m<q.end_m)details.push('Another opponent finished closer at '+q.nearest_end_m+' m')
     details.push('Gold line shows the pair. Intent and marking responsibility are unknown.')
   }
   if(w.advance)details.push(Math.abs(w.advance)+' m '+(w.advance>0?'forward':'back'))
   if(w.lateral)details.push(Math.abs(w.lateral)+' m '+(w.lateral>0?'right':'left'))
   if(w.ball_range!=null)details.push('Closest to ball '+w.ball_range+' m')
   if(w.nearest_visible_rival!=null)details.push('Nearest visible rival '+w.nearest_visible_rival+' m')
   if(!w.control&&w.control_samples){
     const [us,them]=w.control_samples
     details.push('Observed control in '+(us+them)+'/'+(w.last-w.first+1)+' samples ('+us+' team, '+them+' opponent)')
   }
   for(const [label,ref] of [['Before',w.prior],['After',w.next]]){
     if(!ref)continue
     const [frame,team]=ref,b=document.createElement('button')
     b.textContent=label+' · '+team+' '+fmt(tr.start+frame/tr.fps)
     b.onclick=()=>{stop();focus=0;move(frame)}
     nearby.append(b)
   }
   for(const e of w.changes||[]){
     const b=document.createElement('button')
     b.textContent=(e.status==='unresolved'?'Unresolved change':'Possible '+e.gaining.toLowerCase()+' gain')+' · '+fmt(tr.start+e.last/tr.fps)
     b.onclick=()=>{focus=0;replaySpan({start:Math.min(w.first,e.first),end:Math.max(w.last,e.last)})}
     nearby.append(b)
   }
   el('logContext').textContent='Selected window · '+details.join(' · ')
 }
 function filter(){
   clip.replaceChildren()
   for(const [i,w] of current().position_review.clips.entries()){
     if(!kind.value||w.kind===kind.value||w.pair?.kind===kind.value||(kind.value==='changes'&&w.changes?.length))clip.add(new Option(fmt(tr.start+w.first/tr.fps)+' · '+w.kind,i))
   }
   clip.disabled=play.disabled=!clip.options.length
   context()
 }
 kind.onchange=filter
 clip.onchange=()=>{stop();focus=0;context();move(current().position_review.clips[+clip.value].first)}
 play.onclick=()=>{
   const w=current().position_review.clips[+clip.value]
   focus=0
   replaySpan({start:w.first,end:w.last})
 }
 const bridgePick=el('bridgePick')
 function bridgeDetails(){
   const w=current().position_review?.bridges?.[bridgePick.selectedIndex]
   if(!w)return
   el('bridgeInfo').textContent=w.points.length+' camera-assisted sample'+(w.points.length===1?'':'s')+
     ' between radar frames '+w.first+' and '+w.last+' · Camera track '+w.camera+
     ' · Camera and radar estimate. No action credit. Turn smoothing off to compare.'
 }
 bridgePick.onchange=()=>{
   const w=current().position_review.bridges[bridgePick.selectedIndex]
   stop();focus=0;bridgeDetails();move(w.first+1)
 }
 el('bridgePlay').onclick=()=>{
   const w=current().position_review.bridges[bridgePick.selectedIndex]
   focus=0
   const linked=intervals()
   let start=w.first,end=w.last
   const sameView=i=>linked.some(([a,b,tid])=>a<=i&&i<b&&tid===linked.find(([a,b])=>a<=w.first&&w.first<b)?.[2])
   while(start>w.first-tr.fps&&sameView(start-1)&&!breaks.has(start))start--
   while(end<w.last+tr.fps&&sameView(end+1)&&!breaks.has(end+1))end++
   replaySpan({start,end})
 }
 let trace=null
 const states=['Outside live play','Radar observation','Replay estimate','Missing position','Disputed identity']
 const colours=['#394458','#55c7e9','#ffcb67','#7b879e','#e68aaf']
 const seekRole=i=>{
   if(!trace)return
   stop()
   focus=trace.k
   el('smooth').checked=true
   move(i)
 }
 const roleStrip=el('roleStrip')
 roleStrip.onclick=e=>seekRole(Math.floor(e.offsetX/roleStrip.clientWidth*tr.frames.length))
 function drawRole(p){
   trace=null
   el('roleTrace').hidden=true
   const uid=p.uid,k=p.position_review?.symbol
   if(!uid||!k||!roleCoverageAudit||!p.lobby_role||!data.lobby||
      p.team!==['HOME','AWAY'][tr.side]||data.lobby.side!==tr.side)return
   const match=s=>s.uid===uid&&s.role===p.lobby_role&&s.exact_reads>=2
   if(data.lobby.slots.filter(s=>s.uid===uid).length!==1||tr.slots.filter(s=>s.uid===uid).length!==1||
      data.lobby.slots.filter(match).length!==1||tr.slots.filter(s=>match(s)&&s.symbol===k).length!==1)return
   const row=roleCoverageAudit.summary.find(s=>s.k===k)
   if(!row)return
   const samples=row.samples.slice()
   for(const g of data.disputed_tracks||[])if(g.symbol===k){
     for(let i=g.first;i<=g.last&&i<samples.length;i++)if(samples[i])samples[i]=4
   }
   trace={k,samples}
   const starts=[[],[],[],[],[]],counts=[0,0,0,0,0]
   const ctx=roleStrip.getContext('2d')
   const x=i=>i*roleStrip.width/samples.length
   for(let i=0;i<samples.length;){
     const a=i,v=samples[i]
     while(i<samples.length&&samples[i]===v&&(i===a||!breaks.has(i)))i++
     starts[v].push(a)
     counts[v]+=i-a
     ctx.fillStyle=colours[v]
     ctx.fillRect(x(a),0,Math.ceil(x(i)-x(a)),roleStrip.height)
   }
   el('roleTraceLabel').textContent=p.lobby_role+' movement · role only'
   el('roleTraceLegend').replaceChildren()
   for(const v of [1,2,3,4,0]){
     if(!counts[v])continue
     const item=node('span',states[v]+' '+(counts[v]/tr.fps).toFixed(1)+' s')
     item.style.color=v===3||v===0?'#aab5c9':colours[v]
     if(el('roleTraceLegend').childNodes.length)el('roleTraceLegend').append(' · ')
     el('roleTraceLegend').append(item)
   }
   for(const [id,v] of [['roleEstimate',2],['roleLoss',3]]){
     el(id).disabled=!starts[v].length
     el(id).onclick=()=>seekRole(starts[v].find(i=>i>index)??starts[v][0])
   }
   el('roleTrace').hidden=false
 }
 function state(){
   if(trace){
     const v=trace.samples[index]
     el('roleCursor').style.left=(100*index/trace.samples.length)+'%'
     el('roleTraceState').textContent=states[v]+(v===2&&!el('smooth').checked?' hidden in raw view':'')+
       (hudLossAt.has(index)?' · '+hudLossAt.get(index):'')+'. Role positions alone give no action credit.'
   }
   const p=current(),r=p.intervals.find(([a,b])=>index>=a&&index<b)
   el('logState').textContent=r?(r[2]===null?'':'Candidate · ')+r[3]:''
   const pos=p.position_review
   const window=clip.options.length&&pos?.clips[+clip.value]
   logOpponent=window?.pair&&index>=window.first&&index<=window.last?window.pair.opponent:null
   logSymbol=pos?.intervals.some(([a,b])=>index>=a&&index<b)?pos.symbol:0
   if(logSymbol&&pos.basis==='lobby and radar')el('logState').textContent='Position only'
   if(pos&&el('smooth').checked&&cameraBridges.get(index)?.some(q=>q[0]===pos.symbol)){
     logSymbol=pos.symbol
     el('logState').textContent='Camera estimate only'
   }
   el('logCursor').style.left=(100*index/tr.frames.length)+'%'
 }
 function refresh(){
   const p=current(),c=strip.getContext('2d')
   const x=i=>i*strip.width/tr.frames.length
   for(const [a,b,,s] of p.intervals){
     c.fillStyle=phase[s];c.fillRect(x(a),0,Math.ceil(x(b)-x(a)),strip.height)
   }
   drawRole(p)
   showPlayerRoutes?.(p)
   showPlayerRuns?.(p)
   const {model,manual}=display.get(p)
   el('logSummary').textContent=(p.observed_samples/tr.fps).toFixed(1)+' of '+(tr.frames.length/tr.fps).toFixed(1)+' s linked to a candidate. '+(model.length?'Review before assigning credit.':'No pending model actions.')+(manual.length?' Reviewed contacts · '+[...new Set(manual.map(m=>m[1]))].map(k=>k+' '+manual.filter(m=>m[1]===k).length).join(' · '):'')
   const pos=p.position_review
   el('logRoles').textContent=[p.lobby_role?'Lobby '+p.lobby_role:null,p.lineup_role?'VPG '+p.lineup_role:null].filter(Boolean).join(' · ')
   bridgePick.replaceChildren()
   el('cameraBridges').hidden=!pos?.bridges?.length
   for(const [i,w] of (pos?.bridges||[]).entries()){
     bridgePick.add(new Option(fmt(tr.start+w.first/tr.fps)+' · Camera continuation '+(i+1)+' of '+pos.bridges.length,i))
   }
   bridgeDetails()
   el('logMotion').hidden=!pos
   el('logNext').disabled=!intervals().length
   if(pos){
     const only=pos.basis==='lobby and radar'
     if(only){
       c.fillStyle='#c69cfe'
       for(const [a,b] of pos.intervals)c.fillRect(x(a),0,Math.ceil(x(b)-x(a)),strip.height)
       el('logSummary').textContent='Purple marks goalkeeper positions supported by the lobby and radar. No action credit from these positions.'
     }
     el('logBasis').textContent=pos.basis
     el('logPosition').textContent=(pos.samples/tr.fps).toFixed(1)+' of '+(tr.frames.length/tr.fps).toFixed(1)+' s in continuous observations · Median depth '+pos.median_depth+' m'
     kind.replaceChildren(new Option('All movements ('+pos.clips.length+')',''))
     const count=pos.clips.filter(w=>w.changes?.length).length
     if(count)kind.add(new Option('Near a change ('+count+')','changes'))
     for(const label of new Set(pos.clips.filter(w=>w.pair).map(w=>w.pair.kind))){
       kind.add(new Option(label+' ('+pos.clips.filter(w=>w.pair?.kind===label).length+')',label))
     }
     for(const label of new Set(pos.clips.map(w=>w.kind)))kind.add(new Option(label,label))
     filter()
   }
   events.replaceChildren()
   for(const [frame,action,id,reviewed] of [...model,...manual].sort((a,b)=>a[0]-b[0])){
     if(reviewed){
       const b=node('button',fmt(tr.start+frame/tr.fps)+' · Reviewed · '+action)
       b.dataset.frame=frame
       b.dataset.change=id
       b.onclick=()=>{stop();focus=0;move(frame)}
       events.append(b)
       continue
     }
     const b=document.createElement('button')
     b.textContent=fmt(tr.start+frame/tr.fps)+' · '+(labels[action]||action)
     b.dataset.frame=frame
     b.title='Event '+id+' · Jump to evidence'
     b.onclick=()=>{stop();focus=0;move(frame)}
     events.append(b)
   }
   state()
 }
 pick.onchange=()=>{stop();focus=0;refresh();draw()}
 strip.onclick=e=>{stop();focus=0;move(e.offsetX/strip.clientWidth*tr.frames.length)}
 el('logNext').onclick=()=>{
   const spans=intervals()
   const r=spans.find(r=>r[0]>index)||spans[0]
   if(r){stop();focus=0;move(r[0])}
 }
 refreshContacts=()=>{project();refresh()}
 refresh()
 return state
}
