const $ = s => document.querySelector(s)
const icon = name => '<svg aria-hidden="true" class="icon"><use href="#'+name+'"/></svg>'
const icons = {
  image:'<rect x="3" y="3" width="18" height="18" rx="4"/><circle cx="9" cy="9" r="2"/><path d="m4 18 6-5 3 3 4-5 4 4"/>',
  video:'<rect x="2" y="5" width="14" height="14" rx="3"/><path d="m16 10 6-4v12l-6-4"/>'
}
const dialog=$('#result')
$('#help').onclick=()=>$('#about').showModal()
document.querySelectorAll('.close').forEach(btn=>btn.onclick=()=>btn.closest('dialog').close())
for (const kind of ['image','video']){
  const image=kind==='image', title=image?'Image':'Video', size=image?25:50
  const card=document.createElement('article')
  card.className=kind
  card.innerHTML=`<h2><svg class="icon" aria-hidden="true">${icons[kind]}</svg>${title} detector</h2>
    <div class="drop"><img class="art" src="/web/${kind}.svg" alt="">
    <b>${matchMedia('(pointer: coarse)').matches?'Choose from your device':image?'Drop an image here':'Drop a video here'}</b>
    <small>${image?'JPG, PNG, WEBP, BMP':'MP4, WEBM, MOV'} · Up to ${size} MB</small>
    <input type="file" hidden accept="${image?'.jpg,.jpeg,.png,.webp,.bmp':'.mp4,.webm,.mov'}" aria-label="Select ${kind}">
    <button class="primary">${icon('upload')}Upload ${kind}</button></div>
    <div class="or">or paste a link</div>
    <form class="link">${icon('chain')}<input type="url" required placeholder="Paste ${kind} or post link" aria-label="${title} or public post URL">
    <button class="go" aria-label="Check ${kind} link" title="Check ${kind} link">${icon('arrow')}</button></form>
    <p class="error" role="alert"></p><span role="status"></span>`
  $('#tools').append(card)
  const find=s=>card.querySelector(s),drop=find('.drop'),file=find('[type=file]'),btn=find('.primary')
  const idle=btn.innerHTML
  drop.onclick=e=>{if(e.target!==file)file.click()}
  file.onchange=()=>{if(file.files.length)run(file.files[0]); file.value=''}
  drop.ondragover=e=>{e.preventDefault();drop.classList.add('over')}
  drop.ondragleave=()=>drop.classList.remove('over')
  drop.ondrop=e=>{e.preventDefault();drop.classList.remove('over');if(e.dataTransfer.files.length)run(e.dataTransfer.files[0])}
  find('form').onsubmit=e=>{e.preventDefault();run(null)}
  async function run(blob){
    if(document.querySelector('.busy'))return
    const fileSelected=!!blob
    card.querySelector('.tab-option')?.remove()
    card.classList.add('busy')
    find('.error').textContent=''
    btn.setAttribute('aria-live','polite')
    let url,media
    try{
      if(!blob){
        btn.textContent='Reading link…'
        const link=find('[type=url]').value.trim()
        if(!link.startsWith('https://'))throw Error('Paste a public link starting with https://')
        const result=await request('/api/media',{headers:{'Content-Type':'application/json'},body:JSON.stringify({url:link,kind})},true)
        show(result.frames,image)
        return
      }
      if(!blob.size||blob.size>size*1024**2)throw Error('Choose a nonempty file up to '+size+' MB.')
      btn.textContent='Checking '+kind+'…'
      url=URL.createObjectURL(blob)
      media=document.createElement(image?'img':'video')
      media.muted=true
      media.playsInline=true
      media.preload='auto'
      const loaded=wait(media,image?'load':'loadedmetadata')
      media.src=url
      await loaded
      const w=image?media.naturalWidth:media.videoWidth, h=image?media.naturalHeight:media.videoHeight
      if(Math.min(w,h)<32)throw Error('Use media at least 32 pixels wide and tall.')
      if(!image&&(!Number.isFinite(media.duration)||!media.duration))throw Error('Choose a video with a known duration.')
      const n=image?1:Math.min(8,Math.max(1,Math.ceil(media.duration*2)))
      const frames=[]
      for(let i=0;i<n;i++){
        let t=0
        if(!image){
          btn.textContent='Checking frame '+(i+1)+' of '+n
          t=Math.max(.001,media.duration*(i+.5)/n)
          const ready=wait(media,'seeked')
          media.currentTime=t
          await ready
        }
        const c=snapshot(media,w,h)
        const upload=image&&blob.size<3500000&&w*h<=20000000?blob:await new Promise(resolve=>c.toBlob(resolve,'image/png'))
        frames.push(await checkFrame(c,upload,t,image))
      }
      show(frames,image)
    }catch(e){
      find('.error').textContent=e.message||'Unable to read the file.'
      if(!image && !fileSelected && navigator.mediaDevices?.getDisplayMedia)offerTab()
    }
    finally{
      if(url)URL.revokeObjectURL(url)
      if(media){media.removeAttribute('src');if(!image)media.load()}
      card.classList.remove('busy');btn.innerHTML=idle
    }
  }
  function offerTab(){
    const panel=document.createElement('div')
    panel.className='tab-option'
    if(!navigator.mediaDevices?.getDisplayMedia){
      panel.textContent='Tab sharing requires a supported desktop browser. You can also upload a video.'
    }else{
      panel.innerHTML='<p>Play the video in another tab. Choose that tab to send 6 snapshots to Guard over 5 seconds. No audio is shared.</p><button class="primary">Check a playing tab</button>'
      const share=panel.querySelector('button')
      share.onclick=async()=>{
        if(document.querySelector('.busy'))return
        let stream
        const video=document.createElement('video')
        const error=find('.error')
        error.textContent=''
        card.classList.add('busy')
        try{
          stream=await navigator.mediaDevices.getDisplayMedia({video:{displaySurface:'browser'},audio:false,selfBrowserSurface:'exclude',monitorTypeSurfaces:'exclude'})
          const track=stream.getVideoTracks()[0]
          if(track.getSettings().displaySurface!=='browser')throw Error('Select only the tab playing the video.')
          video.muted=true
          video.srcObject=stream
          await video.play()
          const snapshots=[]
          const start=performance.now()
          for(let i=0;i<6;i++){
            if(i)await new Promise(resolve=>setTimeout(resolve,1000))
            if(track.readyState!=='live'||track.muted)throw Error('Sharing stopped. Select a playing video tab to try again.')
            share.textContent='Reading frame '+(i+1)+' of 6'
            snapshots.push({c:snapshot(video,video.videoWidth,video.videoHeight),t:(performance.now()-start)/1000})
          }
          track.stop()
          const frames=[]
          for(const {c,t} of snapshots){
            share.textContent='Checking frame '+(frames.length+1)+' of 6'
            const upload=await new Promise(resolve=>c.toBlob(resolve,'image/png'))
            frames.push(await checkFrame(c,upload,t,false))
          }
          show(frames,false)
        }catch(e){
          error.textContent=e.name==='NotAllowedError'?'Tab sharing was cancelled or unavailable. You can still upload a file.':e.message
        }finally{
          stream?.getTracks().forEach(track=>track.stop())
          video.srcObject=null
          share.textContent='Check a playing tab'
          card.classList.remove('busy')
        }
      }
    }
    card.append(panel)
  }
}
function snapshot(media,w,h){
        const c=document.createElement('canvas')
        const scale=Math.min(1,1600/Math.max(w,h))
        c.width=Math.round(w*scale);c.height=Math.round(h*scale)
        const ctx=c.getContext('2d')
        ctx.drawImage(media,0,0,c.width,c.height)
        return c
}
async function checkFrame(c,upload,t,image){
        const w=c.width,h=c.height
        const data=new FormData()
        data.append('file',upload.size<3700000?upload:await new Promise(resolve=>c.toBlob(resolve,'image/jpeg',.95)),'media')
        const res=await request('/api/v1/predict',{body:data})
        if(!Number.isFinite(res.fake_probability))throw Error('Could not calculate a score.')
        const thumb=document.createElement('canvas')
        const ratio=Math.min(1,(image?750:200)/Math.max(w,h))
        thumb.width=Math.max(1,Math.round(w*ratio));thumb.height=Math.max(1,Math.round(h*ratio))
        thumb.getContext('2d').drawImage(c,0,0,thumb.width,thumb.height)
        return {score:res.fake_probability,t,src:thumb.toDataURL('image/jpeg',.85)}
}
function wait(el,event){
  return new Promise((resolve,reject)=>{
    const done=ok=>{
      clearTimeout(timer);el.removeEventListener(event,success);el.removeEventListener('error',fail)
      if(ok)resolve()
      else reject(Error('Cannot decode this file. Try a JPG, PNG, WebM or H.264 MP4.'))
    }
    const success=()=>done(true),fail=()=>done(false),timer=setTimeout(fail,18000)
    el.addEventListener(event,success);el.addEventListener('error',fail)
  })
}
async function request(path,options,isLink=false){
  let r
  try{r=await fetch(path,{method:'POST',...options,signal:AbortSignal.timeout(55000)})}
  catch{throw Error('Connection interrupted. Refresh the page and try again.')}
  if([401,403,405,413].includes(r.status) && location.hostname.endsWith('.preview.chatgpt.site')){
    return transfer(options.body,isLink)
  }
  if(!r.ok){
    const err=await r.json().catch(()=>({}))
    throw Error(typeof err.detail==='string'?err.detail:'Request failed ('+r.status+'). Try a smaller file or refresh the preview.')
  }
  return r.json()
}
function show(frames,image){
  const score=frames.reduce((v,f)=>v+f.score,0)/frames.length
  const state=score>=.6?'ai':score<=.4?'real':'unsure'
  const title={ai:'Likely AI-generated',real:'Likely real',unsure:'Uncertain'}[state]
  const subject=image?'This image':'The sampled video frames'
  const detail=state==='unsure'?'Guard can’t tell whether this '+(image?'image':'video')+' is real or AI-generated.':
    subject+(state==='ai'?(image?' looks':' look')+' AI-generated or digitally altered.':(image?' looks like a real photo.':' look like real camera footage.'))
  const number=(score*100).toFixed(1)
  $('#report').dataset.state=state
  $('#report').innerHTML=`<h2 id="verdict">${title}</h2><p>${detail}</p>`+
    (image?'<img alt="Checked image" src="'+frames[0].src+'">':
      '<div class="frames">'+frames.map(f=>`<div><img alt="Sampled frame" src="${f.src}">${f.t.toFixed(1)}s · ${Math.round(f.score*100)}</div>`).join('')+'</div>')+
    `<h3>${image?'AI score':'Average frame AI score'} · ${number} / 100</h3>
    <div class="scale"><i style="left:${number}%"></i></div>
    <div class="ends"><span>Looks real</span><span>Uncertain</span><span>Looks AI-generated</span></div>
    <p>${image?'':frames.length+(frames.length===1?' frame checked.':' frames checked.')+' Audio and motion aren’t checked. '}This score isn’t a probability. Guard can misclassify real photos and videos.</p>
    <button class="primary">Check another file</button>`
  $('#report button').onclick=()=>dialog.close()
  dialog.showModal()
}
dialog.onclose=()=>$('#report').replaceChildren()

function transfer(body,isLink){
  return new Promise((resolve,reject)=>{
    const socket=new WebSocket('wss://'+location.host+'/scan')
    const timer=setTimeout(()=>socket.close(),55000)
    socket.onopen=()=>socket.send(isLink?body:body.get('file'))
    socket.onmessage=e=>{
      if(typeof e.data==='string'){
        const msg=JSON.parse(e.data)
        if(msg.error)reject(Error(msg.error))
        else resolve(msg)
      }else resolve(e.data)
      socket.close()
    }
    socket.onclose=()=>{clearTimeout(timer);reject(Error('Upload interrupted. Refresh the preview and try again.'))}
  })
}
