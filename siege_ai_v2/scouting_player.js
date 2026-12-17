// These helpers run inside the self-contained directory. Use text nodes for
// all external names and labels. Snapshot links always carry the report key.
function playerHeading(root,s,v,role){
 const record=v.record
 if(!record)return
 const grade=record.metrics.grade
 const header=el(root,'div','','scoutHeader')
 function cell(title,value,note){
  const block=el(header,'div')
  el(block,'small',title);el(block,'strong',value);el(block,'small',note)
 }
 const graded=grade?.n||0
 cell('VPG grade',grade?(grade.total/graded).toLocaleString('en-GB',{minimumFractionDigits:2,maximumFractionDigits:2}):'–',single(graded,'graded match'))
 const actionCount=v.reports.reduce((n,r)=>n+(r.clip?.sample?.observed||0),0)
 const feeds=v.reports.filter(r=>r.clip?.sample?.observed).length
 cell('Action reports',v.n+' / '+v.rows.length,single(graded-v.n,'grade-only match')+
    (graded<v.rows.length?' · '+(v.rows.length-graded)+' ungraded':''))
 cell('Video examples',actionCount||'–',feeds?single(feeds,'match')+' · provisional':'No linked actions')
 const rivals=new Set(v.rows.map(r=>r.f.clubs[1-r.i]))
 cell('Opponents',rivals.size,Object.entries(record.positions).map(([k,n])=>n+' '+k).join(' · '))
}
function roleExplorer(root,s,v,role){
 const metrics=v.record?.metrics
 if(!metrics||!Object.keys(metrics).length)return
 const panel=el(root,'div','','rolePanel')
 const head=el(panel,'div','','bar')
 el(head,'h3','Form & involvement')
 const pick=el(head,'select')
 pick.setAttribute('aria-label','Reported metric for '+s.title)
 const label=k=>k==='grade'?'VPG grade':k[0].toUpperCase()+k.slice(1)
 for(const key of Object.keys(metrics))pick.add(new Option(label(key),key))
 const preferred=role==='GK'?'saves':['ST','FW','W'].includes(role)?'shots':'passes'
 if(metrics[preferred])pick.value=preferred
 const index=metrics.grade?.index
 if(index){
  const ident=el(panel,'details','','roleIndex')
  el(ident,'summary',role+' index '+index.value.toFixed(1)+' · VPG grades')
  el(ident,'p',single(metrics.grade.n,'grade')+' against a mean of '+number(index.baseline)+' in '+number(index.reports)+
   ' other '+role+' appearances. The index moves from 60 as the sample grows. It contains no video grades.','sub')
 }
 const tendencies=Object.entries(metrics).filter(([k,m])=>k!=='grade'&&m.rank?.stable)
 let shortcuts
 if(tendencies.length){
  shortcuts=el(panel,'div','','activityTags')
  for(const [key,m] of tendencies){
   const high=m.rank.stable==='upper'
   const button=action(shortcuts,(high?'More ':'Fewer ')+key+' per report',()=>{
    pick.value=key;drawMetric()
   })
   button.dataset.metric=key
   button.title=single(m.n,'report')+' · P'+m.rank.withoutOne.join('–P')+' after removing one game'
  }
  el(shortcuts,'small','Still in the same outer quarter after removing any one report. Select a metric for the evidence.')
 }
 const content=el(panel,'div')
 function drawMetric(){
  content.replaceChildren()
  const key=pick.value,m=metrics[key],j=labels.indexOf(key)
  for(const b of shortcuts?.querySelectorAll('button')||[])b.setAttribute('aria-pressed',String(b.dataset.metric===key))
  const value=r=>key==='grade'?r.grade:r.stats?.[j]
  const all=v.rows.filter(r=>Number.isFinite(value(r)))
  if(!m||m.n!==all.length){
   el(content,'p','The fixture list changed. Refresh this profile before comparing.','warning');return
  }
  const compact=el(content,'div','','metricStrip')
  for(const [name,n] of [['Mean',m.total/m.n],['Median',m.median],['Range',number(m.low)+'–'+number(m.high)],['Reports',m.n]]){
   const block=el(compact,'div')
   el(block,'small',name);el(block,'strong',number(n))
  }
  const last=all.slice(0,12).reverse()
  const chart=el(content,'div','','formChart')
  chart.setAttribute('role','group');chart.setAttribute('aria-label','Recent '+label(key)+', oldest first')
  const callout=el(content,'p','','formFocus')
  const top=key==='grade'?10:Math.max(...last.map(value),1)
  const inspect=(r,b)=>{
   for(const node of chart.children)node.setAttribute('aria-pressed',String(node===b))
   const f=r.f,opponent=f.names[1-r.i]
   callout.replaceChildren()
   el(callout,'b',number(value(r))+' '+(key==='grade'?'VPG':key)+' · ')
   el(callout,'span',f.date.slice(0,10)+' vs '+opponent+' · '+(r.listed||role))
   if(f.report)link(callout,' Match ↗',reportUrl(f,r.fragment))
  }
  for(const r of last){
   const n=value(r)
   const btn=action(chart,'',()=>inspect(r,btn))
   btn.title=r.f.date.slice(0,10)+' vs '+r.f.names[1-r.i]+' · '+n+' '+label(key)
   btn.setAttribute('aria-label',btn.title)
   btn.onfocus=()=>inspect(r,btn)
   el(btn,'span',number(n))
   const bar=el(btn,'i')
   bar.style.height=(n/top*48+2)+'px'
   if(r===last.at(-1))inspect(r,btn)
  }
  el(content,'small',single(last.length,'latest report')+' · Oldest to newest. Select a bar for the fixture.','formGuide')
  if(m.recent!=null){
   const text=el(content,'p','','trendLine')
   el(text,'span','Latest five ')
   el(text,'strong',number(m.recent))
   el(text,'span',' · Previous five '+number(m.previous))
  }
  if(m.rank){
   const p=m.rank.percentile
   const line=el(content,'div','','peerBand')
   el(line,'strong','P'+p+' · '+role+' '+(key==='grade'?'grades':key))
   const scale=el(line,'div')
   el(scale,'i').style.left=p+'%'
   el(line,'small','Compared with '+m.rank.peers+' other '+role+' players with 5+ reports each. Ties split evenly.')
  }else{
   el(content,'p','Percentiles require five valid reports and ten other players in this role with enough reports and varying averages.','sub')
  }
  if(m.share){
   const a=m.share,unit=key==='passes'?'all 11 players':'the 10 outfield players'
   el(content,'p',a.player+' of '+a.unit+' '+key+' ('+number(a.player*100/a.unit)+'%) across '+single(a.n,'match')+' with figures for '+unit+'.','involvement')
  }else if(['passes','tackles','shots'].includes(key)){
   el(content,'p','No match with a complete, non-zero team total for this field.','sub')
  }
  if(m.withoutOne){
   const range=m.rank?.withoutOne
   const lo=(m.total-m.high)/(m.n-1),hi=(m.total-m.low)/(m.n-1)
   el(content,'p','Remove one game · '+(lo===hi?'mean stays at '+number(lo):'mean from '+number(lo)+' to '+number(hi))+
    (range?' · '+(range[0]===range[1]?'P'+range[0]:'P'+range[0]+'–P'+range[1]):'')+'.','sub')
  }
  const meaning={grade:'Reported VPG grades can reflect the result and the role.',
   passes:'Reported pass volume. Attempts and completion rate are unavailable.',
   tackles:'Tackles omit screening, cover and many interceptions.',
   shots:'Shot volume depends on service and playing time.',
   goals:'Reported goals give little information about chance quality.',
   assists:'A final pass can depend on the finishing of a teammate.',
   saves:'Save volume depends on how often the keeper faces shots.'}
  el(content,'p',meaning[key],'sub')
  const splits=el(content,'details','','roleSplits')
  el(splits,'summary','Break down by team, shape or opponent')
  const mode=el(splits,'select')
  mode.setAttribute('aria-label','Split '+label(key)+' by')
  for(const item of ['Team','Formation','Opponent','Listed position','League'])mode.add(new Option(item,item))
  const container=el(splits,'div')
  function populate(){
   container.replaceChildren()
   const groups=new Map()
   for(const r of all){
    const f=r.f,k=({'Team':f.names[r.i],Formation:f.forms[r.i],Opponent:f.names[1-r.i],
      'Listed position':r.listed,League:f.league})[mode.value]||'Not listed'
    if(!groups.has(k))groups.set(k,[])
    groups.get(k).push(value(r))
   }
   const table=el(container,'table'),head=table.insertRow()
   for(const title of [mode.value,'Mean','Range','N'])el(head,'th',title)
   for(const [name,vals] of [...groups].sort((a,b)=>b[1].length-a[1].length)){
    const row=table.insertRow()
    el(row,'td',name);el(row,'td',number(vals.reduce((a,b)=>a+b)/vals.length),'mean')
    el(row,'td',number(Math.min(...vals))+'–'+number(Math.max(...vals)));el(row,'td',vals.length)
   }
  }
  mode.onchange=populate;splits.ontoggle=()=>{if(splits.open&&!container.children.length)populate()}
 }
 pick.onchange=drawMetric;drawMetric()
}
function midpoint(rows,get){
 const a=rows.map(get).filter(Number.isFinite).sort((a,b)=>a-b),n=a.length
 return n?(a[(n-1)>>1]+a[n>>1])/2:null
}
function cueLabel(cue){
 return ({nickname:'Short name',nickname_marker:'Marker learned from a short name',calibrated:'Marker colour',controller:'Controller marker',handle:'Overhead name',
  joint:'Name and marker',text:'Screen text',shirt:'Shirt name',broadcast:'Broadcast caption'})[cue]||'Visual cue'
}
function observedTime(a,feed){
 return formatClock({clock:a.clock,start:a.at},feed)
}
function videoExamples(v){
 const clips=v.reports.filter(r=>r.clip?.detail?.version===1&&r.clip.detail.state==='candidate')
 const actions=clips.flatMap(r=>r.clip.detail.actions.map(a=>({...a,r})))
 const positions=clips.flatMap(r=>r.clip.detail.positions.map(a=>({...a,r})))
 return {clips,actions,positions}
}
function playerVideo(root,s,v){
 const {clips,actions,positions}=videoExamples(v)
 if(!actions.length&&!positions.length)return
 const div=el(root,'div','','playerVideo')
 const proof=el(div,'p','','caption')
 const byGame=el(div,'select')
 byGame.setAttribute('aria-label','Video fixture for '+s.title)
 byGame.add(new Option('All footage in this role',''))
 for(const {f,i} of clips)byGame.add(new Option(f.date.slice(0,10)+' vs '+f.names[1-i],String(f.id)))
 byGame.hidden=clips.length===1
 const byScore=el(div,'select')
 byScore.setAttribute('aria-label','Score state for '+s.title)
 const state=a=>!a.score?'Unknown score':a.score[0]===a.score[1]?'Level':a.score[0]>a.score[1]?'Leading':'Behind'
 byScore.add(new Option('All score states',''))
 for(const name of ['Level','Leading','Behind','Unknown score']){
  if([...positions,...actions].some(a=>state(a)===name))byScore.add(new Option(name,name))
 }
 byScore.hidden=byScore.length<3
 const tabs=el(div,'div','','observationTabs')
 const panel=el(div,'div','','observationPanel')
 const goal=selectedQuestion()
 let active=goal&&questionsFor(v).has(goal)?'role':actions.length?'actions':'positions'
 const show=()=>{
  const included=a=>(!byGame.value||a.r.f.id===+byGame.value)&&(!byScore.value||state(a)===byScore.value)
  const recent=actions.filter(included),views=positions.filter(included)
  const exact=recent.filter(a=>a.proof.offset===0).length
  const text=recent.filter(a=>a.proof.textAt).length
  proof.textContent=recent.length?exact+' cues at the action · '+(recent.length-exact)+' nearby on a continuous track. Direct text at '+text+' of '+recent.length+' actions.':''
  proof.hidden=!recent.length
  for(const btn of tabs.children)btn.setAttribute('aria-pressed',String(btn.dataset.group===active))
  for(const btn of tabs.children){
   if(btn.dataset.group==='actions')btn.textContent='Actions · '+recent.length
   if(btn.dataset.group==='positions')btn.textContent='Off-ball · '+views.length
  }
  panel.replaceChildren()
  if(active==='actions')actionExplorer(panel,recent)
  if(active==='positions')positionExplorer(panel,views)
  if(active==='role'){
   roleQuestions(panel,v.rows[0].role,recent,views,goal)
   if(!panel.children.length)el(panel,'p','No measurable situations for this role and score state.','sub')
  }
 }
 for(const [key,name,rows] of [['actions','Actions',actions],['positions','Off-ball positions',positions]]){
  if(!rows.length)continue
  const btn=action(tabs,name+' · '+rows.length,()=>{active=key;show()})
  btn.dataset.group=key
 }
 const role=action(tabs,v.rows[0].role+' situations',()=>{active='role';show()})
 role.dataset.group='role'
 byGame.onchange=byScore.onchange=show;show()
}

// A range from unknown outcomes is a logical bound, not a population interval.
function sampleOutcomes(root,controls){
 if(!controls.length)return
 const n=controls.length,own=controls.filter(a=>a.outcome==='teammate').length
 const other=controls.filter(a=>a.outcome==='opponent').length,open=n-own-other
 const row=el(root,'div','','outcomePanel')
 el(row,'strong','Next control')
 const scale=el(row,'div','','outcomeBar');scale.setAttribute('aria-hidden','true')
 for(const [key,value] of [['own',own],['other',other],['open',open]]){
  if(value)el(scale,'i','',key).style.width=value/n*100+'%'
 }
 el(row,'small',own+' teammate · '+other+' opponent · '+open+' unclear')
 const lo=Math.floor(100*own/n),hi=Math.ceil(100*(own+open)/n)
 el(row,'p',open?'Teammate share could be '+lo+'–'+hi+'% if the unclear cases went either way.':
  number(100*own/n)+'% led to a teammate in these examples.')
 el(row,'small','Selected controls only. This cannot measure pass completion.')
}
function playLine(root,a,showGame){
 const r=a.r,feed=video[r.f.id],linkTo=reportUrl(r.f,r.fragment+'/m'+a.id)
 const line=link(root,'',linkTo,'playLine')
 const label=el(line,'div')
 el(label,'time',observedTime(a,feed))
 el(label,'strong',a.title+' ↗')
 if(showGame)el(line,'small',r.f.date.slice(0,10)+' vs '+r.f.names[1-r.i])
 const info=[]
 if(a.score)info.push('Score '+a.score.join('–'))
 if(a.group==='control'){
  if(a.receipt||a.release)info.push('Opponent gap'+(a.receipt?' at receipt '+a.receipt.metres+' m':'')+(a.release?' at release '+a.release.metres+' m':''))
  if(a.outcome==='teammate'){
   info.push('Next teammate'+(a.next?' · '+a.next.metres+' m to nearest opponent':''))
   if(a.gain!=null)info.push(Math.abs(a.gain)+' m '+(a.gain<0?'back':'forward'))
   if(a.passed!=null)info.push(a.passed+' opponents went from ahead to behind')
  }else if(a.outcome==='opponent')info.push('Next opponent')
  else if(a.possibleTurn)info.push('Possible touch by '+(a.possibleTurn.side==='opponent'?'an opponent':'a teammate')+' · no direct credit')
  else info.push('Unclear · '+(a.reason||'unresolved'))
 }else if(a.movement)info.push(a.movement.outcome+' · '+a.movement.progress+' m forward')
 else if(a.defending){
  const d=a.defending
  if(d.before!=null)info.push('Carrier gap '+d.before+' → '+d.after+' m')
  if(d.behind!=null)info.push(d.behind?'Stayed goal-side':'Level with or beyond carrier')
  if(d.switched)info.push('Nearest defender changed')
 }
 if(info.length)el(line,'small',info.join(' · '))
 if(a.routes)el(line,'small',a.routes.clear+' of '+a.routes.tested+' tested lanes stayed clear'+(a.routes.selected?' · Used lane '+a.routes.selected:''))
 const dt=a.proof.offset
 const cue=cueLabel(a.proof.cue)+' · '+(dt===0?'at action':number(Math.abs(dt)/feed.fps)+' s '+(dt<0?'before':'after'))+' · '+a.proof.readings+' readings'
 el(line,'small',cue,'caption')
 if(a.partner){
  const name=feed.players[a.partner]?.name
  if(name)el(line,'small','Possible receiver · '+name+' · '+cueLabel(a.partnerCue),'caption')
 }
 for(const [field,title] of [['afterFlight','After a flight'],['beforeFlight','Flight after control']]){
  const air=a[field]
  if(!air)continue
  const path=link(root,'',reportUrl(r.f,'match/m'+air.id),'flightLink')
  el(path,'b',title+' ↗')
  el(path,'small',number(air.travel)+' m across the pitch · estimated high point '+number(air.apex)+' m'+
    (air.peaks>1?' · possible intervening touch':'')+(air.partial?' · partial view':''))
 }
 return line
}
function actionExplorer(root,all){
 if(!all.length){el(root,'p','No grouped actions in this fixture.','muted');return}
 const tight=a=>['at receipt','at release','arrived later'].includes(a.pressure)
 const choice=el(root,'select');choice.setAttribute('aria-label','Focus on a type of action')
 const only=el(root,'label','','atCue')
 const check=el(only,'input');check.type='checkbox'
 el(only,'span','Require a cue at the action')
 const body=el(root,'div')
 const groups=[
  ['All actions',a=>true],['Direct text at action',a=>a.proof.textAt],['Under pressure',tight],
  ['Next teammate',a=>a.outcome==='teammate'],['Next opponent',a=>a.outcome==='opponent'],
  ['Outcome unclear',a=>a.outcome==='unclear'],['Forward 6 m or more',a=>a.gain>=6],
  ['First touch under pressure',a=>a.receipt?.state==='tight'],
  ['Receiver in space',a=>a.outcome==='teammate'&&a.next?.state==='space'],
  ['Release options tested',a=>!!a.routes],['Possible partnerships',a=>!!a.partner],
  ['Support',a=>a.group==='support'],['Defending',a=>a.group==='defence'],
  ['Before a flight',a=>!!a.beforeFlight],['First control after a flight',a=>!!a.afterFlight]
 ]
 const selected=selectedPlay()
 if(selected)groups.push([selected,a=>a.title===selected||a.tags?.includes(selected)])
 groups.forEach(([label,test],i)=>{
  const n=all.filter(test).length
  if(n)choice.add(new Option(label+' · '+n,String(i)))
 })
 function buildList(){
  body.replaceChildren()
  const rows=all.filter(groups[+choice.value][1]).filter(a=>!check.checked||a.proof.offset===0)
  const games=new Set(rows.map(a=>a.r.f.id)).size
  if(!rows.length){el(body,'p','No example meets both filters.','sub');return}
  const controls=rows.filter(a=>a.group==='control')
  el(body,'p',single(rows.length,'action')+' in '+single(games,'match'),'legendText')
  if(rows.some(a=>a.beforeFlight||a.afterFlight))el(body,'p','Aerial links show the adjacent control. A header, clearance or intended receiver cannot be inferred from the flight alone.','sub')
  sampleOutcomes(body,controls)
  const available=controls.filter(a=>a.routes),received=controls.filter(a=>a.outcome==='teammate'&&a.next)
  if(available.length)el(body,'p',available.filter(a=>a.routes.forward).length+' of '+available.length+' tested releases had a clear forward ground option.','sub')
  if(received.length)el(body,'p',received.filter(a=>a.next.state==='space').length+' of '+received.length+' measured teammates had 6 m or more of space.','sub')
  const list=el(body,'div','','playList')
  let limit=5
  const render=()=>{
   list.replaceChildren()
   for(const a of rows.slice(0,limit))playLine(list,a,games>1)
   if(limit<rows.length)action(list,'Show '+Math.min(rows.length-limit,10)+' more',()=>{limit+=10;render()},'quiet')
  }
  render()
 }
 choice.onchange=check.onchange=buildList;buildList()
}
function drawSampleMap(parent,rows){
 const ns='http://www.w3.org/2000/svg'
 function vector(tag,attrs,where){
  const node=document.createElementNS(ns,tag)
  Object.entries(attrs).forEach(([k,v])=>node.setAttribute(k,String(v)))
  where.append(node);return node
 }
 const svg=vector('svg',{viewBox:'-2 -2 109 72',role:'img','aria-label':'Player positions when another player first controlled the ball. Attacking to the right.'},parent)
 const lines=vector('g',{stroke:'#6f9c91','stroke-width':.28,fill:'none'},svg)
 for(let i=0;i<10;i+=2)vector('rect',{x:i*10.5,y:0,width:10.5,height:68,fill:'#265243',stroke:'none',opacity:.38},lines)
 vector('rect',{width:105,height:68},lines)
 vector('path',{d:'M52.5 0V68 M0 13.84H16.5V54.16H0 M105 13.84H88.5V54.16H105 M0 24.84H5.5V43.16H0 M105 24.84H99.5V43.16H105 M0 30H-1.6V38H0 M105 30H106.6V38H105'},lines)
 vector('circle',{cx:52.5,cy:34,r:9.15},lines)
 const positions=vector('g',{fill:'#82ead0',opacity:.75},svg)
 for(const a of rows)vector('circle',{cx:a.point[0],cy:a.point[1],r:1.04},positions)
 const guide=vector('g',{},svg)
 return a=>{
  guide.replaceChildren()
  const [x,y]=a.point,[bx,by]=a.carrier
  vector('line',{x1:x,y1:y,x2:bx,y2:by,stroke:'#e9f4f3','stroke-width':.37,'stroke-dasharray':'1 1'},guide)
  if(a.path){
   const points=[a.point,...a.path].map(p=>p.join(',')).join(' ')
   vector('polyline',{points,stroke:'#0b2625','stroke-width':1.4,fill:'none'},guide)
   vector('polyline',{points,stroke:'#fff','stroke-width':.65,fill:'none'},guide)
   const [ex,ey]=a.path.at(-1)
   vector('circle',{cx:ex,cy:ey,r:1.04,fill:'#fff',stroke:'#16312e','stroke-width':.38},guide)
  }
  vector('circle',{cx:bx,cy:by,r:1.67,fill:'#ffcf80',stroke:'#342610','stroke-width':.48},guide)
  vector('circle',{cx:x,cy:y,r:2.1,fill:'#7cf2d5',stroke:'#f4fffe','stroke-width':.6},guide)
 }
}
function positionExplorer(root,all){
 if(!all.length){el(root,'p','No corroborated off-ball readings in this fixture.','muted');return}
 const pick=el(root,'select')
 pick.setAttribute('aria-label','Off-ball game phase')
 for(const [k,name] of [['support','Teammate on ball'],['defence','Opponent on ball']]){
  const n=all.filter(a=>a.phase===k).length
  if(n)pick.add(new Option(name+' · '+n,k))
 }
 const body=el(root,'div')
 function draw(){
  body.replaceChildren()
  const rows=all.filter(a=>a.phase===pick.value)
  const n=rows.length,central=rows.filter(a=>Math.abs(a.point[1]-34)<=12).length
  const deep=rows.filter(a=>a.point[0]<a.carrier[0]-1).length
  const teams=rows.filter(a=>a.deeper!=null)
  const box=el(body,'div','','positionMap')
  const highlight=drawSampleMap(box,rows)
  el(box,'small','Mint · player candidate　 Gold · carrier　 Attack →')
  const paths=rows.filter(a=>a.path).length
  if(paths)el(box,'small','White trail · next 1.5 s on the same observed track in '+paths+' of '+n+' samples.')
  const controls=el(body,'div','','positionControls')
  const prev=action(controls,'‹',()=>select(index-1)),slider=el(controls,'input'),next=action(controls,'›',()=>select(index+1))
  prev.setAttribute('aria-label','Previous position');next.setAttribute('aria-label','Next position')
  slider.type='range';slider.min=0;slider.max=n-1;slider.setAttribute('aria-label','Position sample')
  const focus=el(body,'p','','posFocus')
  let index=0
  function select(i){
   index=Math.min(n-1,Math.max(0,i));slider.value=index
   prev.disabled=index===0;next.disabled=index===n-1
   const a=rows[index],f=a.r.f,opponent=f.names[1-a.r.i]
   highlight(a)
   focus.replaceChildren()
   el(focus,'span',(index+1)+'/'+n+' · '+opponent+' · ')
   const time=observedTime(a,video[f.id])
   if(a.id!=null)link(focus,time+' ↗',reportUrl(f,'match/m'+a.id+(a.slot!=null?'/p'+a.r.fragment.slice(1):'')))
   else el(focus,'span',time)
   el(focus,'small',a.separation+' m from carrier · '+cueLabel(a.cue)+(a.score?' · '+a.score.join('–'):''),'caption')
   const detail=[]
   if(a.trigger)detail.push(a.trigger+' · '+a.response)
   if(a.lane)detail.push('Ground lane '+a.lane)
   if(a.room!=null)detail.push('Nearest opponent '+a.room+' m')
   if(a.advance!=null)detail.push(Math.abs(a.advance)+' m '+(a.advance<0?'back':'forward')+' in 1.5 s')
   if(a.approach!=null)detail.push(Math.abs(a.approach)+' m '+(a.approach<0?'farther from':'closer to')+' the original reception point')
   if(detail.length)el(focus,'small',detail.join(' · '))
  }
  slider.oninput=()=>select(Number(slider.value));select(0)
  el(body,'p',deep+'/'+n+' more than 1 m goal-side of the carrier · '+central+'/'+n+' in the central 24 m of the pitch.','positionText')
  el(body,'p','Median distance from own goal line '+number(midpoint(rows,a=>a.point[0]))+' m.'+
    (teams.length?' Median teammates deeper by over 1 m · '+number(midpoint(teams,a=>a.deeper))+' in '+teams.length+' complete team views.':''),'sub')
  el(body,'p','One sample when another player gains control, with a cue on that frame and a second reading nearby. Coverage follows the camera and labels. These samples cannot establish time spent in a zone.','sub')
 }
 pick.onchange=draw;draw()
}

// Context is specific to the listed role. Criteria are set before checking
// the response. A movement filter never removes the unobservable responses.
function roleSituations(role,actions,positions){
 const controls=actions.filter(a=>a.group==='control')
 const attack=positions.filter(p=>p.phase==='support')
 const defend=positions.filter(p=>p.phase==='defence')
 const scenarios=[]
 function metric(label,eligible,observed,event,unit,explain){
  if(!eligible.length)return
  const known=eligible.filter(observed)
  scenarios.push({label,rows:eligible,known,n:known.filter(event).length,unit,explain,observed,event})
 }
 const movement=(name,trigger,responded,what,why)=>metric(name,positions.filter(x=>x.trigger===trigger),
  x=>!!x.response&&x.response!=='unobserved',responded,what,why)
 const setup=()=>metric('First phase distribution',controls.filter(a=>a.zone?.[0]==='build'),
  a=>a.outcome!=='unclear',a=>a.outcome==='teammate','next controlled by a teammate',
  'Controls starting in the build-up zone. A direct passing attempt cannot always be established.')
 const forward=()=>metric('Forward release',controls,a=>Number.isFinite(a.gain),a=>a.gain>=6,
  'advanced at least 6 m','Only linked teammate controls with a measured direction have a gain. Other outcomes stay outside this denominator.')
 const under=()=>metric('Playing out of pressure',controls.filter(a=>['at receipt','at release','arrived later'].includes(a.pressure)),
  a=>a.outcome!=='unclear',a=>a.outcome==='teammate','next controlled by a teammate',
  'An opponent was within 3 m at the first or final touch. A turnover here alone cannot identify the cause.')
 const target=()=>metric('Space on receipt',controls,a=>!!a.receipt,a=>a.receipt.state==='space',
  'received with 6 m of room','Requires a reliable nearest-opponent distance at the first supported touch.')
 const offered=()=>metric('Support for a pressed teammate',attack.filter(p=>p.carrierPressure==='tight'),
  p=>!!p.lane,p=>p.lane==='clear','robust ground lanes',
  'At the teammate’s first touch the nearest opponent was within 3 m. The lane test requires visible defenders and a 5–38 m target. A sensitive lane depends on the speed assumptions.')
 const narrowing=()=>movement('Central support','central outlet',p=>p.response==='shortened','closed the gap by 3 m',
  'With the carrier under pressure and a central outlet available, compare separation from the carrier 1.5 s later. Both players can change that distance.')
 const approach=()=>metric('Approach to a pressed teammate',attack.filter(p=>p.trigger==='central outlet'),
  p=>p.approached!=null,p=>p.approached,'moved at least 3 m closer to the reception point',
  'Measure this player’s own movement over 1.5 s from an available central position. The original spot stays fixed even if the teammate moves or passes.')
 const wide=()=>metric('Forward runs from wide positions',attack.filter(p=>p.trigger==='wide run'),
  p=>p.advanced!=null,p=>p.advanced,'advanced at least 4 m',
  'Wide and within 2–15 m of the second-deepest opponent, with space to run. Follow this player for 1.5 s, including runs without a reception.')
 const beyond=()=>movement('Getting beyond the line','wide run',p=>p.response==='beyond','advanced at least 4 m and crossed the line',
  'The runner finished at least 1 m beyond the second-deepest opponent after 1.5 s. All opponents must be visible at the end. This is separate from the timing of any pass.')
 const rest=()=>metric('Protection behind the ball',attack.filter(p=>p.carrier[0]>=52.5),p=>true,
  p=>p.point[0]<p.carrier[0]-1,'goal-side of the carrier','First controls in the attacking half. This describes depth while a teammate has the ball.')
 const screen=()=>metric('Central protection',defend.filter(p=>p.carrier[0]<=62&&Math.abs(p.carrier[1]-34)<18),p=>true,
  p=>p.point[0]<p.carrier[0]-1&&Math.abs(p.point[1]-34)<=12,'central and goal-side',
  'Opponent received centrally in the first 62 m from own goal. Central means the middle 24 m. This position alone cannot establish marking responsibility.')
 const close=()=>movement('Nearest defender','close',p=>p.response==='closed','reduced the gap by 1 m',
  'The closest defender was within 8 m and had identifiable cover at the trigger. Distance to the original carrier was rechecked after 1.5 s.')
 const cover=()=>movement('Cover behind the first defender','cover',p=>p.response==='goal-side','remained goal-side',
  'When a teammate was closest, track the supporting defender for 1.5 s. A player providing emergency cover may be responding to an earlier error.')
 const recover=()=>metric('Movement after a loss',defend.filter(p=>p.transition),
  p=>p.dropped!=null,p=>p.dropped,'dropped at least 3 m','At the first opposition control after a change of side, measure the next 1.5 s on the same observed track. Pressing can also be appropriate.')
 const lastLine=()=>metric('Position near the last line',attack,p=>p.toLine!=null,
  p=>p.toLine>=0&&p.toLine<=6,'within 6 m of the line','Uses the second-deepest opponent at a teammate’s first control. It cannot determine offside or timing of a future pass.')
 const wideStart=()=>metric('Starting width',attack,p=>true,p=>Math.abs(p.point[1]-34)>16,
  'in an outside lane','More than 16 m from the centre of the pitch laterally, with a teammate taking control.')
 const inBox=()=>metric('Box presence',attack.filter(p=>p.carrier[0]>=70),p=>true,
  p=>p.point[0]>=88.5&&Math.abs(p.point[1]-34)<=20.16,'inside the box',
  'Position at a teammate’s first control in the final third. No cross or shot is assumed.')
 const keeper=()=>metric('Keeper depth',defend.filter(p=>p.carrier[0]<35),p=>p.deeper!=null,
  p=>p.point[0]>5.5,'more than 5.5 m from goal','Listed keeper when an opponent receives in the defensive third. Requires a full picture of the keeper’s team. This cannot prove a save or a missed claim.')
 const exit=()=>metric('Outlet after release',controls.filter(a=>a.outcome==='teammate'),a=>!!a.next,
  a=>a.next.state==='space','receivers with at least 6 m of room','Distance to the nearest opponent at the next control. No judgement of the receiver’s body orientation or the pass intention.')
 const groups={GK:[keeper,setup,exit,under],CB:[cover,close,rest,setup,under,recover],FB:[wideStart,cover,wide,recover,under],WB:[wide,wideStart,recover,cover,exit],
  CDM:[screen,rest,cover,narrowing,under,forward,recover],CM:[narrowing,offered,under,forward,recover],
  CAM:[target,offered,forward,inBox,under],WM:[wide,wideStart,recover,exit],W:[wide,wideStart,lastLine,inBox,exit],
  ST:[lastLine,inBox,target,under,exit],FW:[lastLine,target,under,inBox,exit]}
 for(const build of (groups[role]||[under,forward]))build()
 if(['CM','CDM','CAM'].includes(role))approach()
 if(['WM','W','WB','FB'].includes(role))beyond()
 metric('Control after a flight',controls.filter(a=>a.afterFlight),a=>a.outcome!=='unclear',a=>a.outcome==='teammate',
  'followed by teammate control','First measured control within one second of a modelled flight ending. It could be a loose ball. No header or duel win is assumed.')
 metric('Control before a flight',controls.filter(a=>a.beforeFlight),a=>a.outcome!=='unclear',a=>a.outcome==='teammate',
  'followed by teammate control','The airborne path began within half a second. A defensive clearance can be useful even when an opponent receives it.')
 return scenarios
}
function roleQuestions(root,role,actions,positions,goal){
 const scenarios=roleSituations(role,actions,positions)
 if(!scenarios.length)return
 const box=el(root,'div','','questions')
 // Keep role order within each group. Lead with a question that has measurable evidence.
 scenarios.sort((a,b)=>Number(!!b.known.length)-Number(!!a.known.length))
 const select=el(box,'select')
 select.setAttribute('aria-label',role+' tactical question')
 const body=el(box,'div')
 for(const [i,m] of scenarios.entries())select.add(new Option(m.label+' · '+m.rows.length,String(i)))
 const wanted=scenarios.findIndex(m=>m.label===goal)
 if(wanted>=0)select.value=String(wanted)
 const draw=()=>{
  const q=scenarios[+select.value]
  body.replaceChildren()
  const n=q.known.length,unresolved=q.rows.length-n
  const fixtures=new Set(q.rows.map(a=>a.r.f.id)),seen=new Set(q.known.map(a=>a.r.f.id))
  const repeats=new Set(q.known.filter(q.event).map(a=>a.r.f.id))
  el(body,'strong',n?q.n+' of '+n+' '+q.unit:'No reliable response visible')
  el(body,'small',single(q.rows.length,'opportunity')+' · '+unresolved+' unmeasured · '+single(fixtures.size,'match'))
  el(body,'small','Text at '+q.rows.filter(textAtMoment).length+' of '+q.rows.length+' moments. Names remain provisional.','caption')
  if(seen.size>1)el(body,'p','Observed in '+repeats.size+' of '+single(seen.size,'match')+' with a measured response.','repeat')
  if(seen.size===1)el(body,'p','Measured in one match. A recurring pattern is unconfirmed.','sub')
  el(body,'p',q.explain,'sub')
  for(const fixture of fixtures){
   const rows=q.rows.filter(a=>a.r.f.id===fixture),measured=rows.filter(q.observed)
   const {f,i}=rows[0].r
   const perGame=el(body,'div','','situationGame')
   if(fixtures.size>1){
    el(perGame,'b',f.date.slice(0,10)+' vs '+f.names[1-i])
    el(perGame,'small',(measured.length?measured.filter(q.event).length+' of '+measured.length+' measured':'No measured response')+
       ' · '+(rows.length-measured.length)+' unmeasured')
   }
   evidencePicks(perGame,rows,q)
  }
 }
 select.onchange=draw;draw()
}

// Compare identical triggers on each side. The two samples never share a
// denominator. A repeated action in one match counts once for recurrence.
function compareSituations(root,people,views){
 const sets=views.map(v=>questionsFor(v))
 const shared=[...sets[0].keys()].filter(k=>sets[1].has(k))
 if(!shared.length)return
 const selected=selectedQuestion()
 const fold=el(root,'details','','tacticalPair')
 fold.open=shared.includes(selected)
 el(fold,'summary','Compare video evidence · '+single(shared.length,'shared situation'))
 const row=el(fold,'div','','row')
 const what=el(row,'select'),where=el(row,'select')
 what.setAttribute('aria-label','Compare tactical question')
 where.setAttribute('aria-label','Video comparison sample')
 for(const label of shared)what.add(new Option(label,label))
 if(fold.open)what.value=selected
 for(const [text,value] of [['All opportunities','all'],['Same opponents','opponent'],['Same fixtures','fixture'],['Text at the moment','text']]){
  where.add(new Option(text,value))
 }
 const body=el(fold,'div')
 function draw(){
  body.replaceChildren()
  const qs=sets.map(s=>s.get(what.value))
  const key=a=>where.value==='fixture'?a.r.f.id:a.r.f.clubs[1-a.r.i]
  const covered=qs.map(q=>new Set(q.rows.map(key).filter(Boolean)))
  const keep=a=>where.value==='all'||(where.value==='text'?textAtMoment(a):covered.every(s=>s.has(key(a))))
  const filtered=qs.map(q=>q.rows.filter(keep))
  el(body,'p',qs[0].explain,'sub')
  if(filtered.some(rows=>!rows.length)){
   el(body,'p','One or both players lack recorded opportunities in this selection. No comparison is available.','warning')
   return
  }
  const split=el(body,'div','','pairedRates')
  for(const [i,q] of qs.entries()){
   const rows=filtered[i],measured=rows.filter(q.observed),n=measured.length
   const positive=measured.filter(q.event)
   const distinct=items=>new Set(items.map(a=>a.r.f.id)).size
   const card=el(split,'div')
   el(card,'strong',people[i].title)
   el(card,'div',n?positive.length+' of '+n+' '+q.unit:'No measured responses')
   el(card,'small',(rows.length-n)+' unmeasured · '+rows.length+' of '+q.rows.length+' opportunities included')
   el(card,'small','Text at '+rows.filter(textAtMoment).length+' of '+rows.length+' moments')
   el(card,'small',n?'Observed in '+distinct(positive)+' of '+single(distinct(measured),'measured match'):'No measured match')
   const games=el(card,'details')
   el(games,'summary',single(distinct(rows),'contributing match'))
   for(const fixture of new Set(rows.map(a=>a.r.f.id))){
    const items=rows.filter(a=>a.r.f.id===fixture),known=items.filter(q.observed)
    const {f,i:side}=items[0].r
    const game=el(games,'div','','situationGame')
    el(game,'b',f.date.slice(0,10)+' vs '+f.names[1-side])
    el(game,'small',(known.length?known.filter(q.event).length+' of '+known.length+' measured':'No measured response')+
       ' · '+(items.length-known.length)+' unmeasured')
    evidencePicks(game,items,q)
   }
  }
  el(body,'small','Provisional links. Totals count opportunities, so a single match can contribute several examples. Opponent and fixture filters require opportunities for each player.','sub')
 }
 what.onchange=where.onchange=draw;draw()
}
function textAtMoment(a){
 return a.proof?!!a.proof.textAt:['handle','shirt','text','nickname'].includes(a.cue)
}
function evidencePicks(root,rows,q){
 const group=el(root,'div','','evidencePicks')
 for(const [label,test] of [['Example',a=>q.observed(a)&&q.event(a)],['Different outcome',a=>q.observed(a)&&!q.event(a)],['Unmeasured',a=>!q.observed(a)]]){
  const a=rows.find(r=>r.id!=null&&test(r))
  if(!a)continue
  const {f,i}=a.r
  const fragment=a.proof?a.r.fragment+'/m'+a.id:'match/m'+a.id+'/p'+a.r.fragment.slice(1)
  const node=link(group,label+' · '+observedTime(a,video[f.id])+' ↗',reportUrl(f,fragment))
  node.title=f.date.slice(0,10)+' vs '+f.names[1-i]+' · '+cueLabel(a.proof?.cue||a.cue)
 }
 if(!group.children.length)el(group,'small','No linked replay for these samples.')
}

// For comparisons, calculate each person's rate within each shared context
// before averaging contexts. Never borrow another role or an unreported zero.
function compareContext(left,right){
 const pair=$('sharedVideo')
 pair.replaceChildren()
 pair.hidden=true
 const box=$('commonContext')
 box.replaceChildren()
 box.hidden=true
 if(!right||!left.role||left.role!==right.role||left.key===right.key)return
 const people=[left,right].map(k=>subjects.get(k.key))
 const views=people.map(p=>p.roles.get(left.role))
 compareSituations(pair,people,views)
 pair.hidden=!pair.children.length
 const fields=['grade',...labels].filter(k=>views.every(v=>v.record?.metrics?.[k]))
 if(!fields.length)return
 box.hidden=false
 const tools=el(box,'div','','bar')
 el(tools,'strong','Shared context · '+left.role)
 const menus=el(tools,'div','','row')
 const scope=el(menus,'select')
 scope.setAttribute('aria-label','Match context')
 for(const [name,value] of [['Same opponents','opponent'],['Same formation','shape'],['Same fixtures','fixture'],['Same league','league']]){
  scope.add(new Option(name,value))
 }
 const pick=el(menus,'select')
 pick.setAttribute('aria-label','Compare reported metric')
 for(const k of fields)pick.add(new Option(k==='grade'?'VPG grade':k[0].toUpperCase()+k.slice(1),k))
 const preferred=left.role==='GK'?'saves':['ST','FW','W'].includes(left.role)?'shots':'passes'
 if(fields.includes(preferred))pick.value=preferred
 const content=el(box,'div')
 function draw(){
  content.replaceChildren()
  const key=pick.value
  const get=r=>key==='grade'?r.grade:r.stats?.[labels.indexOf(key)]
  const maps=views.map(view=>{
   const items=new Map()
   for(const r of view.rows){
    if(!Number.isFinite(get(r)))continue
    const f=r.f
    const k=({opponent:f.clubs[1-r.i],shape:f.forms[r.i],fixture:f.id,league:f.league})[scope.value]
    if(!k||['unknown','unreported','-','n/a'].includes(String(k).trim().toLowerCase()))continue
    if(!items.has(k))items.set(k,[])
    items.get(k).push(r)
   }
   return items
  })
  const common=[...maps[0].keys()].filter(k=>maps[1].has(k))
  if(!common.length){
   el(content,'p','No shared sample for this selection. The two profiles below show their own records.','sub')
   return
  }
  const mean=rows=>rows.reduce((n,r)=>n+get(r),0)/rows.length
  const label=({opponent:'opponent',shape:'formation',fixture:'fixture',league:'league'})[scope.value]
  const totals=el(content,'div','','pairedRates')
  for(const [i,map] of maps.entries()){
   const value=common.reduce((n,k)=>n+mean(map.get(k)),0)/common.length
   const group=el(totals,'div')
   const n=common.reduce((n,k)=>n+map.get(k).length,0)
   el(group,'strong',people[i].title+' · '+number(value))
   el(group,'small',n+' of '+views[i].record.metrics[key].n+' valid reports included')
  }
  const details=el(content,'details')
  el(details,'summary',single(common.length,'shared '+label)+' · each '+label+' has equal weight')
  el(details,'p','Each player’s mean is calculated within each group. Dates, minutes, teammates and responsibilities may differ.','sub')
  const table=el(details,'table'),head=table.insertRow()
  for(const title of [label,...people.map(p=>p.title)])el(head,'th',title)
  for(const k of common){
   const line=table.insertRow(),f=maps[0].get(k)[0].f
   const name=scope.value==='opponent'?f.names[f.clubs.indexOf(k)]:
     scope.value==='fixture'?f.date.slice(0,10)+' · '+f.names.join(' v '):String(k)
   el(line,'td',name)
   for(const map of maps){
    const rows=map.get(k),cell=el(line,'td')
    const sample=el(cell,'details')
    el(sample,'summary',number(mean(rows))+' ('+rows.length+')')
    for(const r of rows){
     const text=r.f.date.slice(0,10)+' · '+number(get(r))+' · #'+r.f.id
     if(r.f.report)link(sample,text+' ↗',reportUrl(r.f,r.fragment))
     else el(sample,'small',text)
    }
   }
  }
 }
 pick.onchange=scope.onchange=draw;draw()
}
