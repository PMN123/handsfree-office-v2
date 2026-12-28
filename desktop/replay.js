'use strict';
const byId = id => document.getElementById(id);
const clip = new URLSearchParams(location.search).get('clip');
const isSwipe = clip === 'swipes', guarded = clip === 'guard';
const {frames, events, fps} = isSwipe ? window.handSwipes : guarded ? window.handGuard : window.handReplay;
const video = byId('video');
const context = byId('tracking').getContext('2d');
const scrub = byId('scrub');
scrub.max=frames.length-1;
byId('duration').textContent=(frames.length/fps).toFixed(2)+' s';
byId(isSwipe?'swipes':guarded?'guard':'holds').setAttribute('aria-current','page');
if(isSwipe){
  byId('picture').classList.add('mirrored');
  byId('hold-source').hidden=true;
  byId('swipe-source').hidden=false;
  byId('jump').textContent='Jump to a swipe';
  byId('about').textContent='Mirrored like the webcam. The gold trail follows the moving fingers.';
  video.setAttribute('aria-label','Four preview actions. An open palm swipes left and right, then two fingers flick left and right.');
}
if(guarded){
  byId('jump').textContent='Follow the lock';
  byId('about').textContent='One continuous recording. A still fist unlocks one action, then input locks again.';
  video.setAttribute('aria-label','A raised finger, a fist, a pinch, then a raised finger. Only the pinch triggers an action.');
}
video.src=isSwipe?'swipes.mp4':guarded?'guard.mp4':'demo.mp4';
const poses = {edge:'Palm edge',index:'Index finger', pinch:'Pinch', pinky:'Little finger', tabs:'Two fingers', zoom:'Three fingers',
  none:'No hand', neutral:'Neutral', open:'Open palm', fist:'Closed fist'};
const actions = {scroll_up:'Scroll up', click:'Click', scroll_down:'Scroll down',
  history_back:'Go back',history_forward:'Go forward',prev_tab:'Previous tab',next_tab:'Next tab'};
const chapters = isSwipe ? [
  [0, 32, 'open', 'Navigate back', 'The open hand pauses before moving left. Motion is measured in palm lengths so the trigger adapts to distance.'],
  [75, 110, 'open', 'Navigate forward', 'Moving the open hand right reverses the command. A pause after a swipe keeps the return movement from immediately undoing it.'],
  [150, 193, 'tabs', 'Flick to the previous tab', 'The fingertips briefly blur. The detector uses the preceding two-finger pose together with leftward motion of both the fingertips and the palm.'],
  [225, 253, 'tabs', 'Flick to the next tab', 'A rightward motion with two fingers advances one tab. Look for the short streak following the fingertips.'],
] : guarded ? [
  [0, 16, 'index', 'Locked while pointing', 'With the fist setting enabled, pointing or pinching by itself cannot start an action.'],
  [36, 56, 'fist', 'Ready for one gesture', 'A tucked thumb and a steady fist for 0.65 seconds unlock the camera controls for five seconds.'],
  [78, 98, 'pinch', 'Click once, then lock', 'The fingertips stay together long enough for one click. That uses the permission from the fist.'],
  [114, 161, 'index', 'Pointing stays quiet', 'The same raised finger that normally scrolls now has no effect. Enable “Require a fist” in Customize to try this.'],
] : [
  [0, 17, 'index', 'Hold to scroll up', 'The index finger stays raised and the palm settles. Scrolling repeats until the hand relaxes.'],
  [48, 68, 'pinch', 'One click per pinch', 'Thumb and index finger meet while the other three fingers stay up. A second click needs a visible release.'],
  [96, 123, 'pinky', 'Reverse direction', 'With just the little finger extended, the same steady hold scrolls down.'],
  [156, 211, 'tabs', 'Why no tab change?', 'Two raised fingers prepare a tab switch. The hand stays in place, so the detector waits for a sideways swipe.'],
  [244, 264, 'zoom', 'Why no zoom?', 'Three fingers prepare a zoom. The hand would need to travel up or down to trigger it.'],
];
const bones = [[0,1,2,3,4],[0,5,6,7,8],[5,9,10,11,12],[9,13,14,15,16],[13,17,18,19,20],[17,0]];
const buttons = chapters.map(([start, target, pose],i)=>{
  const end = chapters[i+1]?.[0] || frames.length;
  const matches = events.filter(([f])=>f>=start && f<end);
  const button = document.createElement('button');
  const time = document.createElement('time'), title = document.createElement('span'), subtitle = document.createElement('small');
  time.textContent = (target/fps).toFixed(2)+' s';
  title.textContent = poses[pose]+(isSwipe?(i%2?' · Right':' · Left'):'');
  subtitle.textContent = matches.length ? (actions[matches[0][1]] || matches[0][1]) +
    (matches.length>1 ? ' × '+matches.length : ' once') : 'Pose only';
  title.append(subtitle); button.append(time,title);
  button.onclick = ()=>{ video.pause(); seek(target); };
  byId('chapters').append(button);
  return button;
});
let previous = -1;
function draw(points, frame, start) {
  const c = context;
  c.clearRect(0,0,960,540);
  if(!points.length) return;
  c.lineCap = 'round';
  c.lineJoin = 'round';
  if(isSwipe) {
    // In mirrored view the arc follows the midpoint of fingertips 8 and 12.
    c.beginPath();
    let pen=false;
    for(let f=Math.max(frame-7,start); f<=frame; ++f){
      const p=frames[f][1];
      if(!p.length){pen=false; continue;}
      const x=(p[8][0]+p[12][0])/2, y=(p[8][1]+p[12][1])/2;
      if(pen) c.lineTo(x,y);
      else c.moveTo(x,y);
      pen=true;
    }
    c.lineWidth=9; c.strokeStyle='#563d2390'; c.stroke();
    c.lineWidth=5; c.strokeStyle='#ffda83'; c.stroke();
  }
  c.beginPath();
  for (const [a,...b] of bones) {
    c.moveTo(...points[a]);
    for (const i of b) c.lineTo(...points[i]);
  }
  c.lineWidth = 6; c.strokeStyle = '#032b29d9'; c.stroke();
  c.lineWidth = 2.8; c.strokeStyle = '#99ffdb'; c.stroke();
  points.forEach(([x,y],i)=>{
    const tip = i>0 && i%4===0;
    c.beginPath(); c.arc(x,y,tip?6:4,0,Math.PI*2);
    c.fillStyle = tip ? '#ffda83' : '#f5ffff';
    c.fill();
    c.strokeStyle='#032b29'; c.lineWidth=2; c.stroke();
  });
}
function render(index) {
  const frame = Math.max(0, Math.min(frames.length-1,index));
  if(frame===previous) return;
  previous=frame;
  const [pose, points] = frames[frame];
  const current = chapters.findLastIndex(([start])=>start<=frame);
  const history = events.filter(([when])=>when<=frame);
  const recent = history.filter(([when])=>when>=chapters[current][0]);
  const last = recent.at(-1);
  draw(points,frame,chapters[current][0]);
  scrub.value = frame;
  const time = (frame/fps).toFixed(2);
  scrub.setAttribute('aria-valuetext',time+' seconds, '+poses[pose]);
  byId('elapsed').value=time;
  byId('pose').textContent=poses[pose];
  byId('frame').textContent=(frame+1)+' / '+frames.length;
  byId('action').textContent=last?(actions[last[1]]||last[1])+(recent.length>1?' × '+recent.length:''):'None yet';
  byId('progress').textContent=history.length+' / '+events.length+(events.length===1?' action':' actions');
  buttons.forEach((button,i)=>button.setAttribute('aria-current',String(current===i)));
  byId('headline').textContent=chapters[current][3];
  byId('explanation').textContent=chapters[current][4];
}
function seek(frame) {
  video.currentTime=(frame+.1)/fps;
  render(frame);
}
function reflect() {
  const running=!video.paused && !video.ended;
  byId('run').setAttribute('aria-label', running ? 'Pause replay' : video.ended ? 'Restart replay' : 'Play replay');
  byId('run').querySelector('path').setAttribute('d',running?'M7 5h3v14H7zM14 5h3v14h-3z':'M7 5l12 7-12 7z');
}
function sync() {render(Math.floor((video.currentTime+.0005)*fps));}
function displayFrame(now, info) {
  if(!video.seeking && !video.paused) render(Math.round(info.mediaTime*fps));
  video.requestVideoFrameCallback(displayFrame);
}
if(video.requestVideoFrameCallback) video.requestVideoFrameCallback(displayFrame);
else video.addEventListener('timeupdate',sync);
video.addEventListener('seeked',sync);
video.onplay=reflect;
video.onpause=()=>{reflect();sync();};
video.onended=()=>{reflect();render(frames.length-1);};
video.onerror=()=>{byId('problem').hidden=false;};
byId('run').onclick=()=>{
  if(video.paused) video.play().catch(e=>{if(e.name!=='AbortError') byId('problem').hidden=false;});
  else video.pause();
};
video.onclick=()=>byId('run').click();
byId('overlay').onclick=()=>{
  const layer=byId('tracking');
  layer.hidden=!layer.hidden;
  byId('overlay').setAttribute('aria-pressed',String(!layer.hidden));
};
byId('rate').onclick=()=>{
  const speeds=[1,.5,.25];
  video.playbackRate=speeds[(speeds.indexOf(video.playbackRate)+1)%speeds.length];
  byId('rate').textContent=video.playbackRate+'×';
  byId('rate').setAttribute('aria-label','Playback speed '+video.playbackRate+' times');
};
scrub.oninput=()=>{const target=Number(scrub.value);video.pause();seek(target);};
render(0);
