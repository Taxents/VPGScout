function mountBallTimeline(){
 const m=data.ball_timeline,tr=timeline
 if(!m||!tr||m.schema!==1||m.action_eligible!==false||m.match_id!==data.match_id||
    m.control_key!==data.control?.control_key||(m.track_key??null)!==(data.track_key??null)||m.samples!==tr.frames.length||
    m.fps!==tr.fps||m.start!==tr.start)return
 const strip=el('ballStrip'),c=strip.getContext('2d'),filter=el('ballFilter')
 const club=team=>data.clubs[team==='HOME'?0:1]
 const colors={HOME:'#70e1b5',AWAY:'#ecaa68',motion_HOME:'#c69cfe',motion_AWAY:'#c69cfe',
    crowded:'#ee849a',brief:'#bb92a1',travel:'#8faafd',visible:'#596d84',unseen:'#354053',stationary:'#887750',excluded:'#1b2638'}
 const labels={HOME:club('HOME')+' control',AWAY:club('AWAY')+' control',
   motion_HOME:club('HOME')+' motion candidate',motion_AWAY:club('AWAY')+' motion candidate',
   crowded:'Both teams close',brief:'Unsettled contact',travel:'Ball travel on screen',
   visible:'Ball visible · control unknown',unseen:'Ball unseen',stationary:'Stationary ball',excluded:'Outside live play'}
 const rows=m.intervals,at=new Int32Array(m.samples)
 for(const [id,[a,b,s]] of rows.entries()){
   at.fill(id,a,b)
   c.fillStyle=colors[s]
   c.fillRect(a*strip.width/m.samples,0,Math.ceil((b-a)*strip.width/m.samples),strip.height)
 }
 const legend=el('ballLegend')
 for(const [key,label] of [['HOME',club('HOME')],['AWAY',club('AWAY')],['motion_HOME','Motion only'],['travel','Travel'],['crowded','Crowded']]){
   if(!m.counts[key]&&!(key==='motion_HOME'&&m.counts.motion_AWAY))continue
   const item=document.createElement('span')
   item.style.color=colors[key];item.textContent=label
   if(legend.childNodes.length)legend.append(' · ')
   legend.append(item)
 }
 const flights=new Map(m.travel.map(t=>[t.first+1,t]))
 let targets=[]
 for(const k of Object.keys(labels)){
   if(m.counts[k])filter.add(new Option(labels[k]+' · '+(m.counts[k]/tr.fps).toFixed(1)+' s',k))
 }
 function select(){
   targets=rows.filter(r=>r[2]===filter.value).map(r=>r[0])
   el('ballForward').disabled=el('ballBack').disabled=!targets.length
 }
 filter.onchange=select
 select()
 function go(i){stop();focus=0;move(i)}
 el('ballForward').onclick=()=>go(targets.find(t=>t>index)??targets[0])
 el('ballBack').onclick=()=>go(targets.findLast(t=>t<rows[at[index]][0])??targets.at(-1))
 strip.onclick=e=>go(e.offsetX/strip.clientWidth*m.samples)
 const breaks=new Set([...(data.motion?.boundaries||tr.cuts||[]),...rows.filter(r=>r[2]==='excluded'||r[2]==='stationary').flatMap(r=>[r[0],r[1]])])
 el('ballReplay').onclick=()=>{
   let a=index,b=index
   while(a>0&&index-a<2*tr.fps&&!breaks.has(a))a--
   while(b<m.samples-1&&b-index<2*tr.fps&&!breaks.has(b+1))b++
   focus=0;replaySpan({start:a,end:b})
 }
 el('ballReview').hidden=false
 let prev=-1
 return ()=>{
   el('ballCursor').style.left=(100*index/m.samples)+'%'
   if(at[index]===prev)return
   prev=at[index]
   const [a,b,s]=rows[prev],link=flights.get(a)
   el('ballState').textContent=labels[s]
   el('ballState').style.color=colors[s]==='#354053'||['visible','excluded','stationary'].includes(s)?'#c2cede':colors[s]
   const range=pair=>pair.map(i=>(tr.start+i/tr.fps).toFixed(2)).join('–')+' s'
   el('ballNote').textContent=(b-a)+' samples · '+(
     link?'Review release · '+club(link.release)+' '+range(link.release_window)+' · Arrival · '+club(link.arrival)+' '+range(link.arrival_window)+'. Exact touches unconfirmed.':
     s.startsWith('motion_')?'The ball moved with a nearby body. No control or player credit.':
     s==='HOME'||s==='AWAY'?'Repeated contact evidence. Individual responsibility is assessed separately.':
     s==='crowded'?'Opposing players were both close to the ball. No duel winner assigned.':
     'No team control assigned.')
   el('ballReplay').disabled=s==='excluded'||s==='stationary'
 }
}

function cameraBlend(a,b,fraction,fps,cut){
 if(!fraction||cut||!a||!b||Math.hypot(a[0]-b[0],a[1]-b[1])>8+420/fps)return a
 return [a[0]+fraction*(b[0]-a[0]),a[1]+fraction*(b[1]-a[1])]
}
function drawCameraTimeline(alpha=0,paintOnly=false){
 const smooth=el('cameraSmooth')
 el('cameraOptions').hidden=false
 smooth.onchange=()=>drawCameraTimeline()
 const estimate=i=>smooth.checked&&fallback.estimates?.[i]
 const raw=fallback.frames[index],f=estimate(index)||raw,t=fallback.start+index/fallback.fps
 const next=estimate(index+1)||fallback.frames[index+1]
 const head=cameraBlend(f,next,smooth.checked?alpha:0,fallback.fps,fallback.cuts.includes(index+1))
 if(!paintOnly){
 el('playbackTitle').textContent='Broadcast coordinates'
 el('time').textContent=fmt(t);el('scrub').value=index
 el('source').hidden=!data.vod
 if(data.vod)el('source').href=href(t)
 el('opening').parentElement.hidden=true
 el('detail').textContent='Positions follow the camera, so panning changes the path. Contact outlines show an observed body near the ball.'
 }
 const canvas=el('pitch')
 if(canvas.width!==960){canvas.width=960;canvas.height=540}
 ctx.fillStyle='#0c1524';ctx.fillRect(0,0,960,540)
 ctx.strokeStyle='#263650';ctx.lineWidth=1
 for(let x=0;x<=960;x+=120)ctx.strokeRect(x,0,120,540)
 for(let y=0;y<=540;y+=90)ctx.strokeRect(0,y,960,90)
 if(f){
   for(let j=index;j>=Math.max(0,index-fallback.fps);j--){
     const p=j===index?head:estimate(j)||fallback.frames[j]
     if(!p)break
     ctx.globalAlpha=1-(index-j)/(fallback.fps+1)
     if(estimate(j)||j===index&&head!==f&&(estimate(j+1)||estimate(j)) ){
       ctx.save();ctx.strokeStyle='#ffe191';ctx.lineWidth=2;ctx.setLineDash([4,3])
       ctx.beginPath();ctx.arc(p[0],p[1],j===index?10:6,0,Math.PI*2);ctx.stroke();ctx.restore()
     }else{
     ctx.fillStyle='#ffe191';ctx.beginPath();ctx.arc(p[0],p[1],j===index?8:4,0,Math.PI*2);ctx.fill()}
     if(fallback.cuts.includes(j))break
   }
   ctx.globalAlpha=1
   if(f[3]){
     const [x,y,h]=f[3]
     ctx.lineWidth=3;ctx.strokeStyle=f[2]==='HOME'?'#70e1b5':'#ecaa68'
     ctx.strokeRect(x-.28*h,y-h,.56*h,h)
   }
 }else{
   ctx.fillStyle='#a7b6cb';ctx.font='22px Segoe UI';ctx.textAlign='center'
   ctx.fillText('No ball observation',480,270)
 }
 if(paintOnly)return
 el('readout').textContent=estimate(index)?'Estimated '+f.join(', ')+' px · Raw '+raw.slice(0,2).join(', ')+' px · Replay only':f?'Camera ball · '+f[0]+', '+f[1]+' px · Previous second shown only while visible':'No inferred location'
 updateBall?.()
}
