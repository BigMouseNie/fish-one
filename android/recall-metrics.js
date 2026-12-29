// Runs in the packaged recall module. Only the latest 20 searches have rows.
let metricFilter=null
const metricTests=[
 row=>row.steps>=2,
 row=>row.quotes>0,
 row=>row.corrections>0,
 row=>row.blocked>0
]
const resetMetric=node('button','', 'metricReset')
resetMetric.type='button'
resetMetric.hidden=true
$('recent').querySelector('.title').after(resetMetric)
resetMetric.onclick=()=>{
 metricFilter=null
 expanded=false
 drawRows()
}
function filteredRecent(){
 resetMetric.hidden=!metricFilter
 if(!metricFilter)return recent
 const rows=recent.filter(metricFilter.test)
 resetMetric.textContent=metricFilter.label+' · 最近 '+recent.length+' 次中匹配 '+rows.length+' 次　×'
 resetMetric.setAttribute('aria-label','清除筛选，显示全部最近检索')
 return rows
}
function linkMetric(tile,label,open){
 const button=node('button','', 'metricLink')
 button.type='button'
 button.setAttribute('aria-label',label)
 button.onclick=open
 tile.classList.add('linkedMetric')
 tile.querySelector('dt').append(button)
}
function setupMetrics(){
 if(target!=='local')return
 $('recent').hidden=!recent.length
 if(metricFilter&&!recent.some(metricFilter.test))metricFilter=null
 metricTests.forEach((test,index)=>{
  if(!recent.some(test))return
  const tile=$('narrative').children[index]
  const label=tile.querySelector('dt').textContent
  linkMetric(tile,'筛选最近检索中的'+label,()=>{
   metricFilter={label,test}
   channel='all'
   expanded=false
   drawRows()
   $('recent').scrollIntoView({block:'start'})
  })
 })
}
