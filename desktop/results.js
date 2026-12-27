'use strict';
const get=id=>document.getElementById(id);
const topLevel=window.gestureScores;
const names={history_back:'Back',history_forward:'Forward',prev_tab:'Previous tab',next_tab:'Next tab',
  index:'Index',tabs:'Two fingers',zoom:'Three fingers',pinch:'Pinch',
  scroll_up:'Scroll up',scroll_down:'Scroll down',click:'Click',app_switcher_start:'Show app switcher',
  app_switcher_cancel:'Cancel app switcher',app_switcher_commit:'Choose app',zoom_in:'Zoom in',zoom_out:'Zoom out',
  recovered:'Recovered',lost:'Lost passes',activated:'New activations',silenced:'Now quiet',
  pass:'Pass',miss:'Miss',wrong:'Wrong',multiple:'Multiple',timing:'Timing',quiet:'Quiet',unwanted:'Unwanted',observed:'Observed'};
const info={
  holdout:'Twelve people performed four movements three times. We saw the first 48 results during development. We tested the other 96 after the first revision, then used all 144 to check for regressions.',
  extra:'Two additional takes per movement from the same twelve people. We tested these after the first revision and reused them for regression checks.',
  first:'One take per movement from twelve people outside the development group. Earlier aggregate results on this set were known during development.',
  dev:'These nine people supplied the development recordings. One source appears twice with different annotations. The repeated label is excluded by default.',
  postures:'Twenty people each demonstrated an index finger, two fingers, three fingers and an OK sign. We looked for the pose during the labeled interval. Actions are shown separately because these clips have no command labels.',
  everyday:'Typing, pointing, snapping, touchscreen use, a puzzle and handwashing. Even one action counts as unwanted. Compare these 30 recordings with the same clips using fist lock.',
  guarded:'The same 30 activities with fist lock enabled. A tucked fist held steady for 0.65 seconds unlocks one gesture. This sample cannot establish that all accidental commands are prevented.',
  wearable:'BiCE-HG shows the backs of open hands from a first-person camera. All 46 movements point right after mirroring. This tests Forward only, across two recordings per person.',
  signs:'All 174 sign-language videos were selected before testing. Any desktop command is an error. Repeated performances of the same sign are related.',
  'signs-guarded':'The same 174 videos with fist lock on. Each clip starts locked. A quiet clip here does not guarantee the lock will stay closed in live use.',
  'sequence-final':'Both detectors saw the same 299 clips from the earlier benchmark.',
  'sequence-speed':'The same 299 sequences as the swipe comparison, replayed twice as fast. We count the two playback rates separately.',
  'sequence-slow':'The same 100 validation sequences shown in the 30 fps test. We saw aggregate results before the last revision.',
  'sequence-fast':'The same 100 validation sequences played twice as fast. We saw aggregate results before the last revision.',
  'sequence-check':'These 120 sequences were first evaluated with an earlier detector. They now serve as regression checks.',
  'sequence-training':'These 64 sequences helped develop recognition of broad palm sweeps.',
  'sequence-extra':'These 180 additional development sequences come from three recording dates.',
  mixed:'Exploratory footage includes signing, counting, waves and other motions. These clips have no HandsFree command labels. The counts describe detector output only.',
};
const pageSize=10;
let mode='camera', sample=[], page=0;
function el(tag,text,cls){
  const node=document.createElement(tag);
  if(text!=null) node.textContent=text;
  if(cls) node.className=cls;
  return node;
}
const number=x=>x.toLocaleString('en-US');
const nameFor=id=>names[id]||id.replaceAll('_',' ');
const options=(id,all,values)=>{
  const select=get(id), old=select.value;
  select.replaceChildren(new Option(all,''),...Array.from(new Set(values),x=>new Option(nameFor(x),x)));
  if(values.includes(old)) select.value=old;
};
const outcome=r=>r[mode].verdict;
const transitions=['recovered','lost','activated','silenced'];
function change(r){
  const before=r[mode].previous_verdict;
  if(!before||before==='observed') return '';
  if(before==='quiet'&&outcome(r)==='unwanted') return 'activated';
  if(before==='unwanted'&&outcome(r)==='quiet') return 'silenced';
  if(before==='pass'&&outcome(r)!=='pass') return 'lost';
  if(before!=='pass'&&outcome(r)==='pass') return 'recovered';
  return '';
}
function showChanges(scored,usual,hasControls){
  const panel=get('changes');
  panel.replaceChildren();
  if(!scored.length||!scored[0][mode].previous_verdict||scored[0][mode].verdict==='observed') return;
  const correct=scored.filter(r=>r[mode].previous_verdict===(usual?'quiet':'pass')).length;
  panel.append(el('span','Earlier detector · '+correct+' / '+scored.length+(usual?' quiet':' passed')));
  const keys=usual?[]:['recovered','lost'];
  if(hasControls) keys.push('activated','silenced');
  for(const key of keys){
    const count=sample.filter(r=>change(r)===key).length;
    if(!count&&key==='silenced') continue;
    const label={recovered:'recovered',lost:'lost',activated:'new false positives',silenced:'now quiet'}[key];
    const node=el(count?'button':'span',count+' '+label+(count?' ↓':''),key);
    if(key==='activated') node.title='Previously quiet clips that now cause a command';
    if(count) node.onclick=()=>{
      get('expected').value='';
      get('verdict').value=key;
      page=0; list();
      get('clips-title').scrollIntoView({block:'start'});
      get('rows').firstChild?.focus({preventScroll:true});
    };
    panel.append(node);
  }
}
const isSequence=group=>group.startsWith('sequence-');
const rate=group=>['sequence-fast','sequence-speed'].includes(group)?30:15;
const target=r=>r.expected||(r.split==='mixed'?'':'quiet');
const available=new Set(topLevel.flatMap(r=>r.split==='holdout'?[r.split,r.batch]:[r.split]));
for(const option of Array.from(get('set').options)) if(!available.has(option.value)) option.remove();
for(const group of document.querySelectorAll('optgroup')) if(!group.children.length) group.remove();
const requested=new URLSearchParams(location.search).get('set');
if(available.has(requested)) get('set').value=requested;
function render(){
  const group=get('set').value;
  const other=group==='mixed', usual=['everyday','guarded','signs','signs-guarded'].includes(group), labeled=!other&&!usual;
  const sequence=isSequence(group), postures=group==='postures';
  const keep=group==='dev'&&get('repeat').checked;
  sample=topLevel.filter(r=>(r.split===group||(r.split==='holdout'&&r.batch===group))&&(keep||!r.duplicate));
  get('repeat-label').hidden=group!=='dev';
  for(const key of ['camera','offline']) get(key).setAttribute('aria-pressed',String(key===mode));
  const scored=sequence?sample.filter(r=>r.expected):sample;
  const right=scored.filter(r=>other?r[mode].events.length:outcome(r)===(usual?'quiet':'pass')).length;
  get('total').textContent=right+' / '+scored.length;
  get('criterion').textContent=other?'Clips with actions':usual?'Clips with no commands':
    (right*100/scored.length).toFixed(1)+(sequence?'% · Correct swipes':'% · One correct, timed action');
  if(postures) get('criterion').textContent='Poses held for 6+ frames';
  if(group==='wearable') get('criterion').textContent='One Forward action';
  const errors=['miss','wrong','multiple','timing'].map(v=>[v,sample.filter(r=>outcome(r)===v).length]);
  const errorLabel={miss:'missed',wrong:'wrong',multiple:'multiple',timing:'mistimed'};
  get('failures').textContent=labeled?sample.length-right:sample.reduce((n,r)=>n+r[mode].events.length,0);
  get('fail-label').textContent=labeled?errors.filter(([,n])=>n).map(([id,n])=>n+' '+errorLabel[id]).join(' · ')||'Errors':other?'Recorded actions':'Unwanted actions';
  if(sequence){
    const controls=sample.filter(r=>!r.expected);
    get('failures').textContent=controls.filter(r=>outcome(r)==='quiet').length+' / '+controls.length;
    get('fail-label').textContent='Other poses with no actions';
  }
  const sum=key=>sample.reduce((n,r)=>n+r[key].frames,0);
  const dropped=sum('offline')-sum(mode);
  get('frames').textContent=number(sum(mode));
  get('frame-label').textContent='Frames processed'+(dropped?' · '+dropped+' dropped':'');
  let rule='';
  if(sequence) rule=' Each clip has 30 frames, played at an assumed '+rate(group)+' fps. A swipe must produce exactly one correct action. Stop and thumb gestures should produce none.';
  else if(group==='wearable') rule=' A pass requires exactly one Forward command during the entire clip.';
  else if(labeled&&!postures) rule=' Each four-second clip must produce exactly one correct action from two frames before the annotated start through six frames after the end.';
  get('note').textContent=info[group]+rule;
  get('breakdown').replaceChildren();
  const categories=postures?['index','tabs','zoom','pinch']:['history_back','history_forward','prev_tab','next_tab'];
  if(labeled) for(const expected of categories){
    const cases=sample.filter(r=>r.expected===expected);
    if(!cases.length) continue;
    const passed=cases.filter(r=>outcome(r)==='pass').length;
    const measure=el('div',null,'measure');
    const bar=el('progress');bar.max=cases.length;bar.value=passed;
    bar.setAttribute('aria-label',names[expected]+' correct');
    measure.append(el('span',names[expected]),bar,el('span',passed+' / '+cases.length));
    get('breakdown').append(measure);
  }
  get('target-label').textContent=postures?'Pose':'Action';
  get('expected').setAttribute('aria-label',postures?'Filter by pose':'Filter by action');
  get('detected-label').textContent=postures?'Longest matching run':'Detected';
  options('expected',postures?'All poses':'All actions',sample.map(target).filter(Boolean));
  get('expected').parentElement.hidden=!labeled;
  options('verdict','All outcomes',[...sample.map(outcome),...sample.map(change).filter(Boolean)]);
  showChanges(scored,usual,usual||sequence);
  get('verdict').parentElement.hidden=other;
  page=0; list();
}
function details(r){
  get('clip').textContent=r.file;
  if(isSequence(r.split)){
    const wanted=r.expected?names[r.expected]:'no actions';
    get('interval').textContent='Source gesture · '+nameFor(r.batch)+'. Expected '+wanted+
      ' across all 30 frames at an assumed '+rate(r.split)+' fps. No timing labels are available.';
  } else if(r.split==='wearable'){
    get('interval').textContent=(r.batch==='full_lighting/sitting'?'Seated in full light':'Standing in low light')+'. Expected one Forward command after horizontal mirroring.';
  } else get('interval').textContent=r.expected?
    'Expected '+names[r.expected]+'. Annotated movement from frame '+r.start+' to '+r.end+' at 30 fps, counting from zero.'+(r.duplicate?' Same source as take 1.':''):
    r.split==='mixed'?'Observation only. No expected control action.':'Expected no commands during this activity.';
  const compare=get('compare'); compare.replaceChildren();
  for(const key of ['camera','offline']){
    const m=r[key];
    const heading=el('h3',(key==='camera'?'Real time':'Every frame')+' · '+names[m.verdict]);
    const body=el('p',m.tracked+' of '+m.frames+' frames with a tracked hand.');
    if(r.split==='postures') body.textContent+=' The expected pose appeared in '+m.match_frames+
      ' frames in the labeled interval. Longest run of consecutive matches was '+m.longest_run+' frames.';
    const log=el('ol');
    for(const [time,event] of m.events) log.append(el('li',time.toFixed(3)+' s · '+nameFor(event)));
    compare.append(heading,body,m.events.length?log:el('p','No actions.'));
    if(m.previous_verdict){
      const previous=el('details');
      const summaryText='Earlier detector · '+names[m.previous_verdict]+' · '+summary(m.previous_events);
      previous.append(el('summary',summaryText),el('p',m.previous_frames+' frames processed.'));
      const entries=el('ol');
      for(const [time,event] of m.previous_events) entries.append(el('li',time.toFixed(3)+' s · '+nameFor(event)));
      if(entries.children.length) previous.append(entries);
      compare.append(previous);
    }
  }
  if(r.offline.palm_run!=null){
    const s=r.offline;
    const outcome=s.open_finish?'The palm was open as it reached the far third.':
      s.outer?'The hand reached the far third edge-on.':
      s.wide?'The sweep ended before the far third.':
      s.palm_run<5?'The recording had fewer than five consecutive palm frames.':
      'No continuous sweep covered 30% of the view in the expected direction.';
    compare.append(el('h3','Palm movement · Every frame'),
      el('p','The longest open or edge-on run lasted '+s.palm_run+' frames. The palm moved up to '+
        s.travel_pct+'% of the view in the expected direction, or '+s.continuous_pct+'% within one continuous sweep.'),
      el('p',outcome+' This measure uses uninterrupted poses. The detector can also use knuckle positions and image motion when fingers blur.','help'));
  }
  get('detail').showModal();
  get('detail').scrollTop=0;
}
function summary(events){
  const counts=new Map();
  for(const [,a] of events) counts.set(a,(counts.get(a)||0)+1);
  return [...counts].map(([a,n])=>nameFor(a)+(n>1?' × '+n:'')).join(' · ')||'None';
}
function list(){
  const expected=get('expected').value, verdict=get('verdict').value;
  const matches=transitions.includes(verdict)?change:outcome;
  const filtered=sample.filter(r=>(!expected||expected===target(r))&&(!verdict||verdict===matches(r)));
  const start=page*pageSize, end=Math.min(start+pageSize,filtered.length);
  const rows=get('rows'); rows.replaceChildren();
  for(const r of filtered.slice(start,end)){
    const button=el('button',null,'entry'), status=outcome(r);
    button.setAttribute('aria-haspopup','dialog');
    button.append(el('span',r.file+(r.duplicate?' · duplicate':'')),
      el('span',names[target(r)]||'Unlabeled'),
      el('span',r.split==='postures'?r[mode].longest_run+' frames':summary(r[mode].events)),
      el('span',change(r)==='recovered'?'Recovered':names[status],'badge '+status));
    button.onclick=()=>details(r);
    rows.append(button);
  }
  get('page').textContent=filtered.length?(start+1)+'–'+end+' of '+filtered.length:'No matching clips';
  get('prev').disabled=page===0;
  get('next').disabled=end>=filtered.length;
}
get('set').onchange=()=>{
  get('expected').value=get('verdict').value='';
  render();
};
get('repeat').onchange=render;
for(const key of ['camera','offline']) get(key).onclick=()=>{mode=key;render();};
for(const key of ['expected','verdict']) get(key).onchange=()=>{page=0;list();};
for(const [id,step] of [['prev',-1],['next',1]]) get(id).onclick=()=>{
  page+=step;list();
  get('clips-title').scrollIntoView({block:'start'});
  get('rows').firstChild?.focus({preventScroll:true});
};
get('close').onclick=()=>get('detail').close();
render();
