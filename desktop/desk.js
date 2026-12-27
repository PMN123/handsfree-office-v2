'use strict';
const $ = id => document.getElementById(id);
const paths = {
  hand:'M6 13V6a1.6 1.6 0 0 1 3.2 0v5-7.5a1.6 1.6 0 0 1 3.2 0V11 4.5a1.6 1.6 0 0 1 3.2 0V12 7.5a1.6 1.6 0 0 1 3.2 0V15a7 7 0 0 1-7 7c-4 0-6-3-9-8a1.6 1.6 0 0 1 2.5-2l3 3',
  phone:'M8 2h8q3 0 3 3v14q0 3-3 3H8q-3 0-3-3V5q0-3 3-3M11 18h2',
  camera:'M4 7h4l2-3h4l2 3h4q2 0 2 2v9q0 2-2 2H4q-2 0-2-2V9q0-2 2-2 M16 13a4 4 0 1 1-8 0 4 4 0 1 1 8 0',
  pause:'M9 6v12M15 6v12', play:'M8 5l11 7-11 7z',right:'M9 5l7 7-7 7',left:'M15 5l-7 7 7 7',
  tabs:'M8 19H4a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h9l3 3h4a2 2 0 0 1 2 2v8q0 2-2 2H8M6 12h12m-3-3 3 3-3 3',
  index:'M12 20V4m-7 7 7-7 7 7',pinky:'M12 4v16m-7-7 7 7 7-7',
  pinch:'M7 12 4 4l16 6-7 2-2 7z M14 16l5 5',
  zoom:'M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0m-2 5 6 6M10 7v6m-3-3h6',
  open:'M3 12h18m-5-5 5 5-5 5M8 7l-5 5 5 5',
  switch:'M2 8h14v12H2z M8 5V3h14v12h-3',
  info:'M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0M12 11v5m0-9v.3',
  lock:'M4 10h16v11H4z M7 10V7a5 5 0 0 1 10 0v3 M12 14v3',
  adjust:'M4 7h5m4 0h7M4 17h9m4 0h3M13 7a2 2 0 1 1-4 0 2 2 0 1 1 4 0M17 17a2 2 0 1 1-4 0 2 2 0 1 1 4 0',
  stop:'M6 6h12v12H6z',close:'M6 6l12 12M6 18 18 6',
};
function icon(key) {
  return '<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="'+ paths[key] +'"/></svg>';
}
document.querySelectorAll('[data-icon]').forEach(el => el.innerHTML=icon(el.dataset.icon));

const lessons = [
  ['tabs','Switch tabs','Raise your index and middle fingers. Pause, then swipe right for the next tab or left for the previous one. A quick two-finger flick also works.', ['next_tab','prev_tab']],
  ['index','Scroll up','Raise only your index finger and hold your hand steady. Lower your finger to stop.', ['scroll_up']],
  ['pinky','Scroll down','Lift only your little finger. Hold to keep scrolling and lower it to stop.', ['scroll_down']],
  ['pinch','Click','Touch your thumb and index fingertips, keeping the other three fingers up. Hold briefly for one click, then separate.', ['click']],
  ['zoom','Zoom','Raise your index, middle and ring fingers. Pause, then move your hand up to zoom in or down to zoom out.', ['zoom_in','zoom_out']],
  ['open','Browser history','Pause with your palm open. Move left to go back or right to go forward. For a wider sweep, finish in the outer third of the view. Relax between swipes.', ['history_back','history_forward']],
  ['switch','Switch apps','Hold an open palm still for two seconds. Move sideways to select an app. Close your fist, including your thumb, to choose it. Move out of frame to cancel.', ['app_switcher_commit']],
];
const readable = {
  prev_tab:'Previous tab',next_tab:'Next tab',history_back:'Back',history_forward:'Forward',
  app_switcher_start:'App switcher open',app_switcher_commit:'App selected',app_switcher_next:'Next app',
  app_switcher_prev:'Previous app',app_switcher_cancel:'Switch canceled',click_ok:'Click',
  inputs_stopped:'Inputs stopped',motion_started:'Motion centered',gestures_on:'Tracking started',
  gestures_off:'Tracking stopped',gestures_unavailable:'Camera unavailable',click_ignored:'Click too soon',
  say_confirm_send:'Say “confirm send” within 12 seconds',playback_finished:'Playback finished',
};
const poseNames = {edge:'Palm edge',none:'Move one hand into view',neutral:'Try forming the pose slowly',index:'Index finger',pinky:'Little finger',tabs:'Two fingers',zoom:'Three fingers',open:'Open palm',fist:'Closed fist',pinch:'Pinch'};
function label(action) {return readable[action] || (action[0].toUpperCase()+action.slice(1)).replaceAll('_',' ');}
let selected=0, view='gestures', socket=null, state=null, wasTracking=false, shown=false;
let frame=0, animationTime=0, lastTick=0, paused=matchMedia('(prefers-reduced-motion: reduce)').matches;
let lastActivity=-1, lastCue=0, targetId=0;
const choices = lessons.map(([kind,name],i)=>{
  const button=document.createElement('button');
  button.className='choice';
  button.innerHTML='<i>'+icon(kind)+'</i>'+name+'<b hidden aria-hidden="true"></b><i data-icon="right">'+icon('right')+'</i>';
  button.onclick=()=>{select(i); if(matchMedia('(max-width:740px)').matches) $('gesture-title').scrollIntoView({block:'start'});};
  $('choices').append(button);
  return button;
});

const options = lessons.map(([key,name])=>{
  const label=document.createElement('label');
  const box=document.createElement('input');
  box.type='checkbox';
  box.value=key;
  box.onchange=summarize;
  label.append(box,name);
  $('allowed').append(label);
  return box;
});
function summarize(){
  const count=options.filter(box=>box.checked).length;
  $('summary').textContent=count?count+' of '+options.length+' enabled':'Tracking only. No actions.';
}
function checkOptions(fn){
  options.forEach((box,i)=>box.checked=fn(box,i));
  summarize();
}
$('customize').onclick=()=>{
  $('require-fist').checked=state.require_fist;
  checkOptions(box=>state.enabled.includes(box.value));
  $('only').textContent='Only “'+lessons[selected][1]+'”';
  $('options').showModal();
};
$('close-options').onclick=()=>$('options').close();
$('all').onclick=()=>checkOptions(()=>true);
$('only').onclick=()=>checkOptions((box,i)=>i===selected);
$('neither').onclick=()=>checkOptions(()=>false);
$('apply').onclick=()=>{
  send(($('require-fist').checked?'guarded:':'allow:')+options.filter(box=>box.checked).map(box=>box.value).join(','));
  $('options').close();
};
function countsFor(index){
  return lessons[index][3].reduce((sum,action)=>sum+(state?.counts?.[action]||0),0);
}
const guardHints={locked:'Hold a still fist to unlock',holding:'Keep your fist still',ready:'Ready for one gesture',scrolling:'Relax your hand to lock',switching:'Close your fist to choose',release:'Open your hand to reset'};
function renderMatches(){
  choices.forEach((button,i)=>{
    const [kind,name]=lessons[i];
    const muted=state&&!state.enabled.includes(kind);
    const count=countsFor(i);
    const badge=button.querySelector('b');
    badge.hidden=!muted&&!count;
    badge.classList.toggle('off',Boolean(muted));
    badge.textContent=muted?'Off':count?'× '+count:'';
    button.setAttribute('aria-label',name+(muted?', disabled for tracking':count?', matched '+count+' times':''));
  });
}
function playbackResult(){
  const summary=lessons.map((item,i)=>countsFor(i) ? item[1]+' × '+countsFor(i):'').filter(Boolean);
  return 'Playback finished. '+(summary.length?summary.join('  ·  '):'No completed actions.');
}

function showView(which) {
  view=which;
  $('gestures').hidden=which!=='gestures';
  $('phone').hidden=which!=='phone';
  document.querySelectorAll('nav button').forEach(btn=>btn.setAttribute('aria-pressed',String(btn.dataset.view===which)));
  if (which!=='phone') shown=false;
  drawState();
}
document.querySelectorAll('nav button').forEach(btn=>btn.onclick=()=>showView(btn.dataset.view));
function select(index){
  selected=(index+lessons.length)%lessons.length;
  const [kind,name,description]=lessons[selected];
  $('gesture-name').textContent=name;
  $('page-number').textContent=(selected+1)+' of '+lessons.length;
  $('instruction').textContent=$('one').checked && ['index','pinky'].includes(kind)
    ? 'Point and hold still to set your center. Move your hand '+(kind==='index'?'up':'down')+' by a third of your palm length and hold. Return to center or relax your hand to stop.'
    : description;
  choices.forEach((choice,i)=>choice.setAttribute('aria-pressed',String(i===selected)));
  animationTime=0;
  targetId=state?.activity[0]?.id || 0;
  lastCue=0;
  drawAnimation();
}
$('previous').onclick=()=>select(selected-1);
$('next').onclick=()=>select(selected+1);
$('choices').onkeydown=e=>{
  const step={ArrowUp:-1,ArrowDown:1,ArrowLeft:-1,ArrowRight:1}[e.key];
  if(step){e.preventDefault(); select(selected+step); choices[selected].focus();}
};
// Wait out brief excursions near the edge during a swipe. These cues only
// describe framing in the studio. The server decides whether to act.
let framingIssue='', issueSince=0;
function framing(frame){
  const points=frame?.points;
  if(points?.length!==21) return '';
  const distance=(i,j)=>Math.hypot((points[i][0]-points[j][0])*frame.aspect,points[i][1]-points[j][1]);
  if(points.some(([x,y])=>Math.min(x,y,1-x,1-y)<.015)) return 'edge';
  if(Math.max(distance(0,9),distance(5,17))<.08) return 'small';
  return '';
}
function framingCue(frame,recording,now){
  const issue=framing(frame);
  if(issue!==framingIssue){framingIssue=issue;issueSince=now;}
  if(now-issueSince<400) return '';
  if(issue==='small') return recording?'Hand is small in this recording':'Move your hand closer';
  if(issue==='edge') return recording?'Hand near the edge of the recording':'Keep your whole hand in view';
  return '';
}
// The enlarged hand drawing recenters and scales to fit the screen. This
// marker shows the unscaled, mirrored palm position used by the recognizer.
function showSweep(f){
  const visible=state?.camera==='on'&&lessons[selected][0]==='open';
  $('sweep').hidden=!visible;
  if(!visible) return;
  const tracked=f?.points?.length===21 && ['open','edge'].includes(f.pose);
  $('palm').toggleAttribute('hidden',!tracked);
  if(!tracked){$('position').textContent='No open palm in view';return;}
  const x=[0,5,9,13,17].reduce((sum,i)=>sum+f.points[i][0],0)/5;
  $('palm').setAttribute('cx',100*Math.min(1,Math.max(0,x))+'%');
  $('position').textContent='Palm in the '+(x<=1/3?'left':x>=2/3?'right':'middle')+' third';
}
function drawAnimation(){
  cancelAnimationFrame(frame);
  if(view!=='gestures'||document.hidden) return;
  showSweep(state?.frame);
  if(state?.camera==='on'){
    const f=state.frame;
    HFHand.landmarks($('skeleton'),f?.points,f?.aspect);
    const now=performance.now();
    const help=framingCue(f,state.clip,now);
    if(now-lastCue>1150||!lastCue){
      const guard=state.require_fist&&(f?.guard||'locked');
      const edgeHint=!state.clip&&!$('sweep').hidden&&f?.pose==='edge';
      const prompt=guard?guardHints[guard]:edgeHint?'Turn your palm toward the camera':poseNames[f?.pose||'none'];
      $('cue').textContent=help&&(!guard||guard==='locked')?help:prompt;
    }
    return;
  }
  const cue=HFHand.demo($('art'),lessons[selected][0],animationTime,$('one').checked);
  if($('cue').textContent!==cue) $('cue').textContent=cue;
  if (!paused) frame=requestAnimationFrame(tick);
}
function tick(t){
  if (t-lastTick<1000/30){ frame=requestAnimationFrame(tick); return; }
  animationTime+=Math.min(70,t-lastTick)/1000;
  lastTick=t; drawAnimation();
}
function renderPlay(){
  $('play').innerHTML=icon(paused?'play':'pause');
  $('play').setAttribute('aria-label',paused?'Play animation':'Pause animation');
  drawAnimation();
}
$('play').onclick=()=>{paused=!paused;renderPlay();};
document.addEventListener('visibilitychange',()=>{if(document.hidden) shown=false;drawState();});

function send(command){
  if(socket?.readyState===WebSocket.OPEN) socket.send(command);
}
function notice(text='', role='alert'){
  $('alert').setAttribute('role',role);
  $('alert').hidden=!text;
  $('alert').textContent=text;
}
$('practice').onclick=()=>{
  if(!state){$('setup').showModal(); return;}
  if(state.paired||state.preview===false) {showView('phone');return;}
  notice();send(state.mine?'stop':'start');
};
$('end').onclick=()=>{shown=false;notice();send('end');};
$('one').onchange=()=>{
  if(state) send($('one').checked?'point':'standard');
  select(selected);
};
$('close').onclick=()=>$('setup').close();
$('show-code').onclick=()=>{shown=!shown;renderCode();};

function renderCode(){
  const visible=shown&&state?.code;
  $('code').textContent=visible?state.code:'••••••';
  $('code').setAttribute('aria-label',visible?state.code.split('').join(' '):'Code hidden');
  $('show-code').textContent=visible?'Hide':'Show';
  $('show-code').setAttribute('aria-pressed',String(Boolean(visible)));
}
function renderPhone(){
  const paired=Boolean(state?.paired), local=state&&!state.lan;
  $('phone-title').textContent=paired?'Phone connected':'Pair your phone';
  $('phone').classList.toggle('paired',paired);
  $('phone-sub').textContent=paired?(state.preview?'Preview shows simulated input. Your desktop stays untouched.':'Live control is active. End the session here to disconnect and change the code.'):'Use the native HandsFree app on iPhone or Android.';
  $('pair-heading').textContent=paired?'Using your phone':local?'Local connection':'Get connected';
  $('credentials').hidden=paired||!state;
  $('offline-instructions').hidden=Boolean(state);
  $('pair-description').textContent=paired?
    (state.clip?'Use Video replay on your phone to play '+state.clip+'. View the hand under Gestures. The webcam is off.':
    'Enable Hand gestures on your phone to use the computer camera. View tracking under Gestures.'):
    !state?'Use a trusted private network to connect your phone.':
    state.mine?'Stop practice before pairing your phone.':
    local?'Use the address for your simulated phone below. For a physical phone, restart the server with --lan on private Wi-Fi.':
    'On the same private Wi-Fi, enter this computer’s address and code. Only one controller can connect at a time.';
  $('sim-addresses').hidden=!local;
  $('lan-address').hidden=Boolean(local);
  $('ip').textContent=state?.hosts.join('\n')||'No private address';
  const fingerprint=state?.fingerprint||'';
  if($('fingerprint').textContent!==fingerprint){
    $('certificate').open=false;
    $('fingerprint').textContent=fingerprint;
    $('computer-id').textContent=fingerprint.slice(0,16).match(/.{4}/g)?.join(' ')||'';
    $('computer-id').setAttribute('aria-label',fingerprint.slice(0,16).split('').join(' '));
  }
  renderCode();
  $('motion-state').textContent=!paired?'Waiting for a phone':state.tilt?'Tracking motion':'Ready for input';
  const [x,y]=state?.pointer||[.5,.5];
  for(const el of [$('pointer'),$('pointer-ring')]){
    el.setAttribute('cx',40+600*x);el.setAttribute('cy',44+308*y);
  }
  $('angles').textContent=state?.tilt?'Roll '+state.tilt[0]+'°   ·   Pitch '+state.tilt[1]+'°':'Tilt preview';
}
function drawState(){
  const active=state?.camera==='on', starting=state?.camera==='starting', mine=state?.mine;
  const clip=Boolean(state?.clip);
  $('status').textContent=state?(state.preview?'Preview':'Live')+(state.paired?' · Paired':''):'Offline guide';
  $('status').className='status '+(state?(state.preview?'preview':'live'):'');
  $('end').hidden=!state||!(state.paired||(!mine&&(active||starting)));
  $('introduction').textContent=active?
    (state.preview?'Practice without sending desktop input.':'Live input is active. Use End session to stop.') :
    'Pick a gesture to see how it works.';
  $('source').textContent=active?(clip?'Video replay':'Your hand'):'Guided demo';
  const fps=state?.frame?.fps;
  const slow=active && fps!=null && fps<20;
  $('fps').hidden=!active||fps==null;
  $('fps').textContent=fps==null?'':fps+' fps';
  $('fps').classList.toggle('slow',Boolean(slow));
  $('play').hidden=active;
  $('art').toggleAttribute('hidden',Boolean(active));
  $('skeleton').toggleAttribute('hidden',!active);
  $('one').disabled=Boolean(state && state.camera!=='off');
  $('page-number').hidden=Boolean(state);
  $('customize').hidden=!state;
  $('customize').disabled=$('one').disabled;
  if($('options').open&&(!state||$('one').disabled)) $('options').close();
  renderMatches();
  $('scroll-tip').textContent=$('one').disabled?'Stop tracking to change this setting.':'Use your index finger for both directions.';
  $('practice').classList.toggle('busy',Boolean(mine));
  $('practice').disabled=Boolean(state?.camera==='stopping'||(!mine&&(active||starting)&&!state?.paired));
  $('practice').querySelector('i').innerHTML=icon(mine?'stop':state?.paired||state?.preview===false?'phone':clip?'play':'camera');
  $('practice').querySelector('span').textContent=mine?'Stop practice':starting?'Starting…':state?.paired?'Phone controls':state?.preview===false?'Pair phone':clip?'Play recording':'Practice with camera';
  const restricted=state && state.enabled.length < lessons.length;
  $('hint').textContent=active?
    (clip?'Playing '+state.clip+' in real time. The webcam is off.':'Your computer processes the camera locally. The studio shows joint positions only.') :
    restricted?(state.enabled.length?state.enabled.length+' of 7 camera gestures enabled. Use Customize to change them.':'Tracking only. Use Customize to enable actions.'):
    state?.preview===false?'Live gestures require a paired phone. Use Preview for safe practice.':
    'Relax your hand between gestures. Use the Phone view for tilt and voice controls.';
  if(active && lessons[selected][0]==='open') $('hint').textContent+=' The gold dot follows your palm. Finish a wide sweep over a solid line.';
  if(state?.require_fist) $('hint').textContent+=' Fist required. Tuck in your thumb and hold still for 0.65 seconds to unlock one gesture.';
  if(slow) $('hint').textContent+=clip?' Low frame rate. Fast swipes can be missed.':' Low frame rate. Improve lighting, try a 30 fps camera or use the phone controls.';
  if(wasTracking!==active) {lastCue=0;framingIssue='';wasTracking=active;}
  const latest=state?.activity[0];
  if(latest&&latest.id!==lastActivity){
    lastActivity=latest.id;
    $('history').replaceChildren(...state.activity.map(entry=>{
      const li=document.createElement('li'),time=document.createElement('time');
      time.textContent=entry.time;li.append(label(entry.action),time);return li;
    }));
    if(active&&latest.id>targetId&&latest.action!=='gestures_on'){
      $('cue').textContent=(lessons[selected][3].includes(latest.action)?'Matched · ':'')+label(latest.action);
      lastCue=performance.now();
    }
    if(latest.action==='gestures_unavailable') notice(clip?'Playback stopped. Check the video and hand model. If the computer is busy, try again when it is idle.':'Tracking stopped. Check the camera permission and model installation, then try again.');
    if(latest.action==='gestures_on') notice();
    if(latest.action==='playback_finished') notice(playbackResult(), 'status');
  }
  renderPhone();
  drawAnimation();
}
function connect(){
  if(location.protocol!=='http:'||location.hostname!=='127.0.0.1') return;
  socket=new WebSocket('ws://'+location.host+'/session');
  socket.onmessage=event=>{
    const data=JSON.parse(event.data);
    if(data.error){
      const errors={controller_busy:'Tracking is already in use. Stop the other session first.',
        unavailable:'Stop tracking before changing your gesture settings.',
        invalid_selection:'Choose gestures from the list and save again.'};
      notice(errors[data.error]||(state?.clip?'Playback unavailable. Check the video and the hand model.':'Tracking unavailable. Check camera access and the hand model, then try again.'));
      return;
    }
    if(!state||state.enabled.join()!==data.enabled.join()) notice();
    if(data.code!==state?.code)shown=false;
    state=data;
    if($('one').checked!==data.point){$('one').checked=data.point;select(selected);}
    drawState();
  };
  socket.onclose=()=>{
    state=null; shown=false;lastActivity=-1;
    $('history').replaceChildren();
    notice('Desktop connection lost. The guide still works. Reconnecting…');
    drawState();setTimeout(connect,2000);
  };
}
select(0); renderPlay(); drawState(); connect();
