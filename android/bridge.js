const plugin=location.pathname.split('/').at(-2)
const visible=()=>parent.pluginVisible(plugin)
const interval=plugin==='tide'?30000:45000
let updated=0,context,indicator,hideTimer
window.updateTheme=()=>context?.({isDark:parent.pluginDark()})
window.AstrBotPluginView={
 ready:async()=>{},
 onContext(fn){context=fn;window.updateTheme();return ()=>{context=null}},
 async apiGet(name,args){
  const data=await parent.fishView(name,args,false)
  if(name==='state'||name==='recall/status')updated=Date.now()
  return data
 },
 apiPost:(name,args)=>parent.fishView(name,args,true)
}
window.pluginActive=visible
const threshold=108
let main,caption,start,dragging=false,refreshing=false
function move(distance,text='',state=''){
 main.style.translate=distance?'0 '+distance+'px':''
 indicator.style.height=distance+'px'
 indicator.dataset.state=state
 if(caption.textContent!==text)caption.textContent=text
}
function reset(){
 clearTimeout(hideTimer)
 start=null;dragging=false
 main.classList.remove('pulling')
 move(0)
}
function available(){
 const button=document.getElementById('refresh')
 return visible()&&button?.onclick&&!button.disabled&&!document.querySelector('dialog[open]')
}
async function reload(manual){
 if(!available())return
 const before=updated
 if(manual){
  refreshing=true
  main.classList.remove('pulling')
  move(52,'正在刷新','busy')
 }
 try{await document.getElementById('refresh').onclick()}finally{
  if(manual){
   refreshing=false
   if(!visible())reset()
   else{
    move(44,updated>before?'已刷新':'刷新失败，请稍后重试','done')
    hideTimer=setTimeout(reset,550)
   }
  }
 }
}
window.resumePlugin=switched=>{
 if(switched||Date.now()-updated>=interval)reload(false)
}
document.addEventListener('DOMContentLoaded',()=>{
 document.getElementById('searchView').onclick=null
 main=document.querySelector('body > main')
 indicator=document.createElement('div')
 indicator.id='pullHint';indicator.setAttribute('role','status')
 caption=document.createElement('span')
 indicator.append(caption)
 document.body.append(indicator)
 document.addEventListener('touchstart',e=>{
  if(refreshing)return
  reset()
  if(e.touches.length!==1||scrollY>0||!available()||
     e.target.closest('input,textarea,select,[contenteditable]'))return
  for(let node=e.target;node&&node!==document.body;node=node.parentElement){
   if(node.scrollTop>0)return
  }
  const point=e.touches[0]
  start={x:point.clientX,y:point.clientY}
 },{passive:true})
 document.addEventListener('touchmove',e=>{
  if(!start)return
  const point=e.touches[0],dy=point.clientY-start.y
  if(e.touches.length!==1||scrollY>0||!e.cancelable)return reset()
  if(!dragging){
   if(dy<0||Math.abs(point.clientX-start.x)>Math.max(8,dy))return reset()
   if(dy<5)return
   dragging=true
   main.classList.add('pulling')
  }
  e.preventDefault()
  const distance=96*(1-Math.exp(-Math.max(0,dy)/112))
  const ready=dy>=threshold
  move(distance,ready?'松开刷新':'下拉刷新',ready?'ready':'pull')
 },{passive:false})
 document.addEventListener('touchcancel',()=>{if(start)reset()})
 document.addEventListener('touchend',e=>{
  if(!start)return
  const released=e.changedTouches[0]
  const commit=dragging&&released&&released.clientY-start.y>=threshold&&available()
  start=null;dragging=false
  if(commit)reload(true)
  else reset()
 })
})
