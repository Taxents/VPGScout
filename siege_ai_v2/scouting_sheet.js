// Share the match index with the sequence browser. No HTML from a handle,
// club, capture or caption is inserted as markup.
const sheetClass=(tag,classes,text)=>{
 const el=make(tag,text)
 if(classes)el.className=classes
 return el
}
const sheetButton=(text,action,style='')=>{
 const b=sheetClass('button',style,text)
 b.type='button';b.onclick=action;return b
}
const metricLine=(label,value,detail)=>{
 const row=sheetClass('div','metricLine')
 row.append(make('strong',value),make('span',label))
 if(detail)row.append(make('small',detail))
 return row
}
function picker(choices,active,select,label){
 const group=sheetClass('div','sheetSwitch')
 group.setAttribute('role','group');group.setAttribute('aria-label',label)
 for(const [key,text] of choices){
  const button=sheetButton(text,()=>select(key))
  button.dataset.key=key
  button.setAttribute('aria-pressed',String(key===active))
  group.append(button)
 }
 return group
}
function clipLine(e,title,desc){
 const el=sheetButton('',()=>openClip(e),'clipLine')
 el.dataset.moment=e.id
 const time=make('time',e.clock==null?'VOD '+clock(e):'~'+clock(e))
 time.title='VOD '+stamp(e.at??e.start)
 const body=make('span')
 body.append(make('strong',title||e.title),make('small',desc||e.detail))
 el.append(time,body,make('span','›'))
 return el
}
function sheetEmpty(box,title,note,call,action){
 const el=sheetClass('section','sheetEmpty')
 el.append(make('h2',title),make('p',note))
 if(call)el.append(sheetButton(call,action))
 box.append(el)
}
function pitchView(label){
 const el=sheetClass('div','sampleMap')
 const NS='http://www.w3.org/2000/svg'
 function svg(tag,attrs,parent){
  const node=document.createElementNS(NS,tag)
  for(const [k,v] of Object.entries(attrs))node.setAttribute(k,v)
  if(parent)parent.append(node)
  return node
 }
 const root=svg('svg',{viewBox:'-2 -2 109 72',role:'img','aria-label':label})
 const shape=(tag,attrs,parent=root)=>svg(tag,attrs,parent)
 const lines=shape('g',{stroke:'#6f9c91','stroke-width':.28,fill:'none'})
 for(let i=0;i<10;i+=2)shape('rect',{x:i*10.5,y:0,width:10.5,height:68,fill:'#276251',opacity:'.25'},lines)
 shape('rect',{x:0,y:0,width:105,height:68},lines)
 shape('path',{d:'M52.5 0V68 M0 13.84H16.5V54.16H0 M105 13.84H88.5V54.16H105 M0 24.84H5.5V43.16H0 M105 24.84H99.5V43.16H105 M0 30.34H-1.6V37.66H0 M105 30.34H106.6V37.66H105 M16.5 26.69A9.15 9.15 0 0 1 16.5 41.31 M88.5 26.69A9.15 9.15 0 0 0 88.5 41.31'},lines)
 shape('circle',{cx:52.5,cy:34,r:9.15},lines)
 for(const x of [11,52.5,94])shape('circle',{cx:x,cy:34,r:.31,fill:'#aac9c0'},lines)
 el.append(root)
 return {el,shape,root}
}
function observationMap(list){
 const {el,shape,root}=pitchView('Player action locations with the team attacking to the right')
 const arrows=shape('g',{}),buttons=sheetClass('div','pinLayer')
 const desc=sheetClass('div','pinHint')
 const shown=list.filter(p=>p.point)
 const idle=()=>{desc.textContent=shown.length+' mapped · Select a marker to open the play.'}
 idle()
 let active=null
 for(const p of shown){
  const e=moments[p.id]
  const [x,y]=p.point
  const cls=p.group!=='control'?p.group:p.outcome
  const color={teammate:'#78efd2',opponent:'#ff9d91',unclear:'#e3ecf2',support:'#91bfff',defence:'#ffd88e'}[cls]
  let path
  if(p.dest){
   const [u,v]=p.dest,[a,b]=p.releasePoint||p.point,L=Math.hypot(u-a,v-b)
   if(p.releasePoint)shape('path',{d:'M'+x+' '+y+'L'+a+' '+b,stroke:color,fill:'none','stroke-dasharray':'1 1','stroke-width':.35},arrows)
   if(L>2){
    const dx=(u-a)/L,dy=(v-b)/L
    path=shape('path',{d:'M'+a+' '+b+'L'+u+' '+v+'l'+(-1.6*dx+.85*dy)+' '+(-1.6*dy-.85*dx)+'M'+u+' '+v+'l'+(-1.6*dx-.85*dy)+' '+(-1.6*dy+.85*dx),stroke:color,fill:'none','stroke-width':.42,opacity:.88},arrows)
   }
  }
  const b=sheetButton('',()=>openClip(e),'mapPin '+cls)
  const text=(e.clock!=null?'~':'VOD ')+clock(e)+' · '+e.title
  b.setAttribute('aria-label',text)
  b.title=text;b.dataset.moment=e.id
  b.style.left=(x+2)/109*100+'%';b.style.top=(y+2)/72*100+'%'
  b.style.setProperty('--pin',color)
  function light(on){
   if(on){
    active=b;desc.textContent=text
    if(path){arrows.append(path);path.setAttribute('stroke-width','.9')}
   }else{
    if(active===b){active=null;idle()}
    if(path)path.setAttribute('stroke-width','.42')
   }
   b.classList.toggle('highlight',on)
  }
  b.onmouseenter=b.onfocus=()=>light(true)
  b.onmouseleave=b.onblur=()=>light(false)
  buttons.append(b)
 }
 el.append(buttons)
 const holder=sheetClass('div','mapStack')
 holder.append(el,desc)
 if(!shown.length)desc.textContent='Locations require a measured position and a clear attacking direction.'
 return holder
}
function chooseClips(list,limit=4){
 const chosen=[]
 const candidates=[...list].sort((a,b)=>b.priority-a.priority||a.start-b.start)
 for(const e of candidates){
  if(chosen.some(x=>x.kind===e.kind||Math.abs(x.at-e.at)<14))continue
  chosen.push(e)
  if(chosen.length===limit)break
 }
 return chosen
}
function playerSheet(box,p,mode='all'){
 if(!p){
  sheetEmpty(box,'No matching player','Check the player name, club or VPG number against this fixture.','Show the full lineup',()=>start('player'))
  return
 }
 const profile=tactics.profiles?.[p.uid]
 const side=teams.indexOf(p.club)
 const team=()=>start(side===0?'home':'away')
 if(!profile?.points?.length){
  sheetEmpty(box,'No individual sequences linked','This player appears in the lineup. The visual evidence was too limited to connect them to a continuous passage of play.','Explore '+p.club,team)
  const history=data.histories?.[p.uid]
  if(history)box.append(historyPanel(p,history))
  return
 }
 const n=profile.counts
 const markers=profile.points.filter(p=>mode==='all'||(mode==='control'?p.group==='control':p.group!=='control'))
 const left=sheetClass('section','sheetMap'),right=sheetClass('section','sheetNotes')
 const top=sheetClass('div','sheetTitle')
 const options=[['all','All '+n.observed]]
 if(n.controls)options.push(['control','On ball '+n.controls])
 if(n.support+n.defence)options.push(['off','Off ball '+(n.support+n.defence)])
 top.append(make('h2','Action map'),picker(options,mode,value=>{
  box.replaceChildren();playerSheet(box,p,value)
  box.querySelector('.sheetSwitch [aria-pressed=true]').focus({preventScroll:true})
 },'Actions on the map'))
 const legend=sheetClass('div','mapLegend')
 const kinds=[['teammate','To teammate'],['opponent','To opponent'],['unclear','Next touch unclear'],['support','Support'],['defence','Defending']]
 for(const [key,text] of kinds){
  if(markers.some(v=>(v.group==='control'?v.outcome:v.group)===key))legend.append(sheetClass('span',key,text))
 }
 legend.append(sheetClass('span','arrow','Attack →'))
 left.append(top,legend,observationMap(markers))
 const cues=Object.keys(profile.cues).map(k=>source[k]||'visual cue')
 const evidence=tactics.details?.[p.uid]?.actions?.filter(a=>markers.some(q=>q.id===a.id))
 const timing=evidence?.length?evidence.filter(a=>a.proof.offset===0).length+' of '+evidence.length+' cues at the action. ':''
 left.append(sheetClass('small','sampleNote','Linked by '+cues.join(' and ')+'. '+timing+'Each dot is one candidate action. Dashed paths lead to release. Arrows join controls.'))
 right.append(make('h2','What the footage shows'))
 const insights=sheetClass('div','sampleMetrics')
 if(mode!=='off'&&n.controls){
  insights.append(metricLine('Controls',n.controls,n.teammate+' to teammates · '+n.opponent+' to opponents · '+n.unclear+' unclear'))
  if(n.measured)insights.append(metricLine('Opponent within 3 m',n.tight+' / '+n.measured,
   n.tight?n.kept+' to teammates · '+n.under_change+' to opponents · '+n.under_unclear+' unclear':'No measured opponent within 3 m in this sample'))
  if(n.directed)insights.append(metricLine('Forward by 6 m or more',n.advanced+' / '+n.directed,'Among exchanges with a teammate and a clear direction'))
 }
 if(mode!=='control'&&n.support+n.defence)insights.append(metricLine('Off the ball',n.support+n.defence,n.support+' in support · '+n.defence+' defending or recovering'))
 right.append(insights)
 if(mode!=='off'){
  const history=data.histories?.[p.uid],past=history?.metrics?.passes_made
  if(p.reported&&p.passes!=null&&past?.n>=3)right.append(sheetClass('p','sourceContext','VPG recorded '+p.passes+' passes. The median was '+past.median+' over '+past.n+' earlier '+history.role+' appearances.'))
 }
 const clips=chooseClips(markers.map(p=>moments[p.id]),mode==='off'?4:3)
 const heading=sheetClass('div','sheetTitle sampleHead')
 heading.append(make('h3','Examples'),sheetButton('Team context →',team,'flatLink'))
 right.append(heading)
 for(const e of clips)right.append(clipLine(e))
 box.append(left,right)
}
function historyPanel(p,history){
 const right=sheetClass('section','sheetNotes')
 right.append(make('h2','Earlier '+(history.role||p.position)+' reports'))
 const metrics=sheetClass('div','sampleMetrics')
 for(const [key,entry] of Object.entries(history.metrics||{})){
  if(entry.n<1)continue
  const label=key.replace('_made','').replaceAll('_',' ')
  metrics.append(metricLine(label[0].toUpperCase()+label.slice(1),entry.median,'Median across '+entry.n+' earlier reports'))
 }
 right.append(metrics.children.length?metrics:make('p','Comparable earlier reports are unavailable.'))
 return right
}

function structureMap(q,phase,link){
 const {el,shape}=pitchView('Ten typical outfield positions and the deepest player. Own goal on the left.')
 if(!q?.points){
  const blank=sheetClass('div','mapBlank','Too few observations for a typical shape')
  el.append(blank);return el
 }
 // Median absolute position of the deepest player, kept outside the 10-way fit.
 const [x,y]=q.deepest
 shape('circle',{cx:x,cy:y,r:1.55,stroke:'#ffd688','stroke-width':.55,fill:'#14382f'})
 for(let i=0;i<q.points.length;i++){
  const [u,v]=q.points[i],spread=Math.max(2,q.spread[i])
  shape('circle',{cx:u,cy:v,r:spread,fill:'#68daba',opacity:.1})
 }
 for(const [u,v] of q.points){
  shape('circle',{cx:u,cy:v,r:1.75,stroke:'#0b2725','stroke-width':.52,fill:'#7ae8c9'})
  shape('circle',{cx:u,cy:v,r:.6,fill:'#23584e'})
 }
 if(link)el.append(sheetButton('View example  ›',()=>openClip(link),'mapJump'))
 return el
}
const metricValue=(obj,key)=>obj?.[key]==null?'—':obj[key]+' m'
function structurePanel(q){
 const table=sheetClass('table','shapeTable')
 const head=make('thead'),titles=make('tr'),body=make('tbody')
 for(const v of ['Carrier location','Views','Width','Length','Depth']){
  const th=make('th',v);th.scope='col';titles.append(th)
 }
 head.append(titles)
 for(const [zone,row] of [['Either half',q],['Own half',q?.zones?.own],['Their half',q?.zones?.opponent]]){
  if(!row)continue
  const tr=make('tr'),th=make('th',zone);th.scope='row'
  tr.append(th,make('td',row.n))
  for(const k of ['width','length','depth'])tr.append(make('td',metricValue(row,k)))
  body.append(tr)
 }
 table.append(head,body)
 return table
}
function teamSheet(box,side,phase='attack'){
 const team=mapped?tactics.teams.find(v=>v.side===(side^tactics.orientation)):null
 if(!team){
  sheetEmpty(box,'Team colours unresolved','There is too little evidence to assign both groups of players to the registered clubs.','Open match report',()=>start('match'))
  return
 }
 const left=sheetClass('section','sheetMap'),right=sheetClass('section','sheetNotes')
 const top=sheetClass('div','sheetTitle')
 const q=team.structure?.[phase],offence=phase==='attack'
 const example=rows.find(e=>e.kind==='shape'&&e.phase_key===phase)
 top.append(make('h2','Team shape'),picker([['attack','In possession'],['defend','Defending']],phase,key=>{
  box.replaceChildren();teamSheet(box,side,key)
  box.querySelector('.sheetSwitch [aria-pressed=true]').focus({preventScroll:true})
 },'Phase of play'))
 const legend=sheetClass('div','mapLegend')
 legend.append(sheetClass('span','teammate','Outfield positions'),sheetClass('span','anchorDot','Deepest player'),sheetClass('span','arrow','Attack →'))
 left.append(top,legend,structureMap(q,phase,example))
 if(q?.points){
  left.append(sheetClass('small','sampleNote','Typical spacing across '+q.n+' of '+q.eligible+' sampled controls. Shading shows how far positions typically vary. No names or fixed roles inferred.'))
  left.append(structurePanel(q),sheetClass('small','sampleNote','Medians in metres. Depth runs from the team’s own goal to the deepest outfielder.'))
 }
 right.append(make('h2',offence?'Moving the ball':'Out of possession'))
 const metrics=sheetClass('div','sampleMetrics')
 const exits=team.exits
 if(offence){
  const pass=team.routes_used,forward=(pass.forward||0)+(pass['final third']||0)+(pass['box entry']||0)
  const under=Object.values(exits).reduce((a,b)=>a+b,0)
  const room=exits.space||0,uncertain=(exits.unresolved||0)+(exits.end||0)
  metrics.append(metricLine('Observed exchanges',team.transfer_count,forward+' forward or into a new attacking zone · '+(pass.switch||0)+' switched flanks'))
  if(under)metrics.append(metricLine('Opponent within 3 m',under,room+' found a receiver in space · '+uncertain+' unclear outcomes'))
  metrics.append(metricLine('Combinations',team.chains,team.one_twos+' returns to the original player · '+team.carries+' forward carries of at least 5 m'))
 }else{
  const c=team.defence
  metrics.append(metricLine('Pressure and cover',c.observed+' / '+c.eligible,'Paired defenders followed for 1.5 s · '+c.switches+' changes of nearest defender'))
  const closing=rows.filter(e=>e.kind==='recover').length
  metrics.append(metricLine('Recovery runs',closing,'Players moving at least 6 m toward their goal within 2 s of an observed change of side'))
  const alignment=rows.filter(e=>e.kind==='alignment').length
  metrics.append(metricLine('Between carrier and outlet',alignment,'Repeated positions in a central passing lane. Intent is unknown.'))
 }
 right.append(metrics)
 let pool=rows.filter(e=>e.kind!=='shape'&&e.kind!=='finish'&&
  (offence?['On the ball','Link-up','Off the ball'].includes(e.phase):['Defending','Transition'].includes(e.phase)))
 const key=chooseClips(pool,3)
 const heading=sheetClass('div','sheetTitle sampleHead')
 heading.append(make('h3',offence?'Examples in possession':'Defending and transitions'),
   sheetButton('All sequences →',()=>$('playsTab').click(),'flatLink'))
 right.append(heading)
 for(const e of key)right.append(clipLine(e))
 if(!key.length)right.append(make('p','No supported examples in this phase.'))
 const goals=rows.filter(e=>e.kind==='finish')
 if(goals.length){
  const score=sheetClass('div','scoreKeys')
  score.append(make('small','Goals'))
  for(const e of goals){
   const b=sheetButton(e.title.replace('Goal · ',''),()=>openClip(e),e.scoring===side?'goalFor':'goalAgainst')
   b.title=teams[e.scoring]+' · '+clock(e);score.append(b)
  }
  right.append(score)
 }
 box.append(left,right)
}
function matchSheet(box){
 const left=sheetClass('section','matchTable'),right=sheetClass('section','sheetNotes scoreList')
 const goals=rows.filter(e=>e.kind==='finish')
 left.append(make('h2','Comparing the teams'))
 if(mapped){
  const values=[0,1].map(side=>tactics.teams.find(q=>q.side===(side^tactics.orientation)))
  const table=sheetClass('table','matchComparison'),head=make('thead'),tr=make('tr')
  tr.append(make('th','Observed play'))
  for(const [side,name] of teams.entries()){
   const cell=make('th')
   cell.append(sheetButton(name+' →',()=>start(side?'away':'home'),'flatLink'))
   tr.append(cell)
  }
  head.append(tr)
  const body=make('tbody')
  for(const [title,read] of [
   ['Supported controls',v=>v.supported],['Teammate exchanges',v=>v.transfer_count],
   ['Sequences of 2+ passes',v=>v.chains],['Forward carries ≥ 5 m',v=>v.carries],
   ['Changes of side',v=>v.loss.lost],['Same player retained',v=>v.supported-v.transfer_count-v.loss.lost-v.loss.unknown],['Unresolved plays',v=>v.loss.unknown],
   ['Width with ball',v=>metricValue(v.structure?.attack,'width')],
   ['Width without ball',v=>metricValue(v.structure?.defend,'width')]]){
   const row=make('tr'),th=make('th',title);th.scope='row'
   row.append(th,...values.map(v=>make('td',read(v))))
   body.append(row)
  }
  table.append(head,body);left.append(table)
 }else left.append(make('p','Team colours could not be tied to the fixture. The match timeline is still available.'))
 const phases=sheetClass('div','phaseKeys')
 for(const [name,title] of [['Aerial ball','Flights'],['Restarts','Restarts'],['Transition','Transitions'],['Link-up','Link-up']]){
  const list=rows.filter(e=>e.phase===name)
  if(list.length)phases.append(sheetButton(title+' · '+list.length,()=>{
   $('phase').value=name;$('findMoment').value=''
   changeView(false,null,true);$('phase').focus()
  }))
 }
 left.append(phases,sheetClass('small','sampleNote','Figures cover the measured excerpts of this broadcast. Select a team to explore its shape or search the lineup above.'))
 right.append(make('h2',goals.length?'How the goals developed':'Sequences to explore'))
 if(goals.length){
  for(const e of goals){
   const title=e.title.replace('Goal · ','').replace('-',' – ')+'　'+teams[e.scoring]
   const detail=e.related!=null?e.detail.split('. ')[0]+'.':e.detail
   const el=clipLine(e,title,detail)
   el.classList.add('goalRow');right.append(el)
  }
  right.append(sheetClass('small','sampleNote','Approximate game times. Score changes are verified against the fixture. Individual credit requires separate evidence.'))
 }else{
  for(const e of chooseClips(rows,5))right.append(clipLine(e))
  if(!rows.length)right.append(make('p','No indexed sequences in this report. Use the timeline for further review.'))
 }
 box.append(left,right)
}
function renderSheet(){
 const box=$('scoutingSheet')
 box.replaceChildren()
 if(scope==='player')playerSheet(box,selectedPlayer())
 else if(scope==='match')matchSheet(box)
 else teamSheet(box,scope==='home'?0:1)
}
