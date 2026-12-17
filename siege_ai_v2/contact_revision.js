let openChange,refreshContacts=()=>{},reviewedContacts=new Map()
function contactHistory(report,decisions,checked,listControl){
 const source=data.player_log?.revision_source??data.contact_source
 if(!source||(data.player_log&&(data.player_log.control_key!==report.control_key||data.player_log.track_key!==data.track_key)))return
 const key='siege.contact.v1.'+source.key
 const panel=el('revisionPanel'),status=el('revisionStatus'),reason=el('revisionReason')
 panel.hidden=el('revisionFields').hidden=false
 let history=[],stored=null,available=false,busy=false,undo=[],redo=[]
 const roles=['collector','challenger','previous']
 const documentFor=items=>({schema:1,key:source.key,history:items})
 const describe=item=>{
   if(!item||item.decision==='restore')return 'Original model evidence'
   const names=roles.filter(k=>item[k]!=null).map(k=>k+' · '+team.find(p=>p.uid===item[k]).name)
   return [item.decision,...names].join(' · ')
 }
 const convert=(r,n,why)=>({revision:n,event:r.event,decision:r.outcome||'restore',
    collector:r.collector??null,challenger:r.challenger??null,previous:r.lastPlayer??null,reason:why})
 function read(doc){
   if(doc?.schema!==1||doc.key!==source.key||!Array.isArray(doc.history)||doc.history.length>2000)
      throw Error('Review belongs to another lineup or tracking revision.')
   const next=new Map()
   for(const [i,r] of doc.history.entries()){
     const e=report.events[r?.event]
     if(!e||!Number.isSafeInteger(r.event)||r.revision!==i+1||typeof r.reason!=='string'||
        !r.reason.trim()||r.reason.length>500||Object.keys(r).sort().join()!=='challenger,collector,decision,event,previous,reason,revision'||
        roles.some(k=>r[k]!==null&&!Number.isSafeInteger(r[k])))throw Error('Invalid review history.')
     if(r.decision==='restore'){
       if(roles.some(k=>r[k]!==null))throw Error('Restored proposal cannot assign players.')
       next.delete(r.event)
     }else next.set(r.event,checked({event:r.event,vod_s:e.vod_s,outcome:r.decision,
          collector:r.collector,lastPlayer:r.previous,challenger:r.challenger}))
   }
   return next
 }
 function paint(){
   el('undoContact').disabled=!undo.length||busy
   el('redoContact').disabled=!redo.length||busy
   el('keepDecision').disabled=busy
   el('revisionList').replaceChildren()
   for(const r of history.slice().reverse()){
     const line=node('p','Revision '+r.revision+' · #'+(r.event+1)+' · '+describe(r)+' · '+r.reason)
     const restore=node('button','Reapply #'+r.revision)
     restore.onclick=()=>{
       const copy={event:r.event,outcome:r.decision==='restore'?'':r.decision,collector:r.collector,lastPlayer:r.previous,challenger:r.challenger}
       apply(copy,'Reapply revision '+r.revision).catch(err=>status.textContent=err.message)
     }
     line.append(' ',restore)
     el('revisionList').append(line)
   }
 }
 function update(items,next){
   decisions.clear()
   for(const [k,v] of next)decisions.set(k,v)
   history=items
   el('verifyControl').hidden=true
   listControl();refreshContacts()
 }
 async function commit(items,after){
   if(busy)return
   const doc=documentFor(items),next=read(doc),payload=JSON.stringify(doc)
   busy=true
   el('keepDecision').disabled=el('undoContact').disabled=el('redoContact').disabled=true
   try{
     if(available)await navigator.locks.request(key,()=>{
       if(localStorage.getItem(key)!==stored)throw Error('Another tab changed this review. Reload before editing.')
       localStorage.setItem(key,payload)
       stored=payload
     })
     after()
     update(items,next)
     status.textContent='Revision '+history.length+(available?' · Saved in this browser':' · Export before closing')
     el('controlNote').textContent=(data.player_log?'Updated player log and lineup.':'Updated lineup.')+' Published statistics are unchanged.'
   }catch(err){status.textContent='No change saved. '+err.message}
   finally{busy=false;paint()}
 }
 function active(id){return history.slice().reverse().find(r=>r.event===id)}
 function apply(row,why){
   const before=active(row.event)||convert({event:row.event},0,'Original model evidence')
   const current=convert(row,history.length+1,why.trim())
   if(!current.reason)throw Error('Enter what you saw in the footage before applying.')
   return commit([...history,current],()=>{undo.push([before,current]);redo=[]})
 }
 function reverse(from,to,i){
   if(!from.length||busy)return
   const pair=from.at(-1),r=pair[i]
   const item={...r,revision:history.length+1,reason:(i?'Reapply':'Undo')+' revision '+pair[1].revision}
   commit([...history,item],()=>{to.push(from.pop())}).catch(e=>status.textContent=e.message)
 }
 el('undoContact').onclick=()=>reverse(undo,redo,0)
 el('redoContact').onclick=()=>reverse(redo,undo,1)
 try{
   stored=localStorage.getItem(key)
   available=!!navigator.locks
   if(stored){
     const doc=JSON.parse(stored),next=read(doc)
     history=doc.history
     for(const [k,v] of next)decisions.set(k,v)
   }
   status.textContent=available?'Revision '+history.length+' · Browser autosave':'Export before closing'
 }catch(err){available=false;status.textContent='Local review unavailable. Export to keep changes.'}
 paint()
 return {apply,active,describe,convert,document:()=>documentFor(history),importDoc(doc,rows){
   const items=doc.revisions?.history??rows.map((r,i)=>convert(r,i+1,'Imported earlier review'))
   const next=read(doc.revisions??documentFor(items))
   if(next.size!==rows.length||rows.some(r=>JSON.stringify(next.get(r.event))!==JSON.stringify(r)))
     throw Error('Review history and decisions differ.')
   if(history.length&&JSON.stringify(items.slice(0,history.length))!==JSON.stringify(history))
     throw Error('Conflicting review history. Export this version before switching.')
   if(items.length===history.length)return
   return commit(items,()=>{undo=[];redo=[]})
 }}
}
