// The same 21-joint drawing is used for camera and recorded landmarks.
const HFHand = (() => {
  const ink = '#102e2b', mint = '#b6f4da', shade = '#76cfae', bright = '#edfff5', gold = '#ffca7c';
  const ease = x => .5 - .5 * Math.cos(Math.PI * Math.max(0, Math.min(1, x)));
  const mix = (a,b,t) => a + (b-a)*t;
  const circle = (x,y,r,color) => '<circle cx="'+x+'" cy="'+y+'" r="'+r+'" fill="'+color+'"/>';
  const stroke = (d,color,w,extra='') => '<path d="'+d+'" stroke="'+color+'" fill="none" stroke-width="'+w+'" stroke-linejoin="round" stroke-linecap="round" '+extra+'/>';
  const outline = (d,color) => '<path d="'+d+'" fill="'+color+'" stroke="'+ink+'" stroke-width="4" stroke-linejoin="round"/>';
  const group = (svg,transform) => '<g transform="'+transform+'">'+svg+'</g>';
  const line = points => 'M'+points.map(p => p.join(' ')).join(' L');
  const bones = [[0,1,2,3,4],[0,5,6,7,8],[5,9,10,11,12],[9,13,14,15,16],[13,17,18,19,20],[17,0]];

  function landmarks(svg, points, aspect=1) {
    if (!points || points.length !== 21) {svg.replaceChildren(); return;}
    // Keep the hand legible even when the camera sees a wide room. Preserve
    // aspect and lateral travel while leaving space for the text cues.
    const xs=points.map(p=>p[0]), ys=points.map(p=>p[1]);
    const left=Math.min(...xs), top=Math.min(...ys);
    const width=Math.max(...xs)-left, height=Math.max(...ys)-top;
    const scale=Math.min(590, 492/(aspect*width), 248/height);
    const w=width*aspect*scale, h=height*scale;
    const cx=left+width/2, cy=top+height/2;
    const midX=Math.max(30+w/2,Math.min(650-w/2,340+(cx-.5)*440));
    const midY=Math.max(59+h/2,Math.min(326-h/2,193+(cy-.5)*118));
    const xy=points.map(([x,y])=>[midX+(x-cx)*scale*aspect,midY+(y-cy)*scale]);
    svg.innerHTML = bones.map(ids=>stroke(line(ids.map(i=>xy[i])),mint,3.5)).join('') +
      xy.map(([x,y],i)=>circle(x,y,i%4===0&&i?6.5:4.5,i%4===0&&i?gold:bright)).join('');
  }

  function arrow(x, y, angle, intensity) {
    const trail = stroke('M-40 0H25',gold,4,'stroke-dasharray="3 9"');
    return group('<g opacity="'+intensity+'">'+trail+stroke('M6 -15L23 0L6 15',gold,5)+'</g>',
      'translate('+x+' '+y+') rotate('+angle+')');
  }

  // Digit centerlines use a common palm, separate knuckle positions and
  // bend directions. The curling fingertips move back towards the palm.
  function hand(pose, close, pinching) {
    const fingers = [
      [283,183,259,98,32], [321,172,312,72,33],
      [359,179,375,88,32], [394,196,425,125,29]
    ];
    const count = {tabs:2,zoom:3,index:1,pinky:0,open:4,pinch:4}[pose];
    let fingersBack='', fingersFront='', joints='';
    fingers.forEach(([x,y,tx,ty,width],i) => {
      let bend = i<count || (pose==='pinky' && i===3) ? close : 1;
      let targetX = mix(tx, x + (1.5-i)*3, bend);
      let targetY = mix(ty, y+27, bend);
      let jointX = mix((tx+x)*.5, x, bend);
      let jointY = mix(y+(ty-y)*.55, y-16, bend);
      if (pose==='pinch' && i===0) {
        targetX=mix(250,228,pinching); targetY=mix(105,164,pinching);
        jointX=mix(263,265,pinching); jointY=mix(125,125,pinching);
      }
      const path='M'+x+' '+(y+16)+' L'+x+' '+y+' Q'+jointX+' '+(jointY-20*bend)+' '+jointX+' '+jointY+' L'+targetX+' '+targetY;
      if (bend<.54) {
        fingersBack+=stroke(path,ink,width+7)+stroke(path,mint,width);
        joints+=stroke(line([[x,y],[jointX,jointY],[targetX,targetY]]),'#52b493',2.4);
        joints+=circle(targetX,targetY,5.5,'#117865')+circle(jointX,jointY,4,'#117865');
      } else {
        const d='M'+x+' '+(y+3)+' Q'+jointX+' '+(jointY-12)+' '+jointX+' '+jointY+' L'+targetX+' '+targetY;
        fingersFront+=stroke(d,ink,width+6)+stroke(d,shade,width)+stroke('M'+jointX+' '+jointY+'L'+targetX+' '+(targetY-3),mint,width-5);
        fingersFront+=circle(targetX,targetY,4.5,'#227f67');
      }
    });
    const palm=outline('M267 175Q337 152 407 183Q420 236 381 282L379 313Q340 331 297 312L294 288Q256 257 263 218Z',mint);
    const wrist=stroke('M298 301Q338 314 379 300',shade,3);
    const sides=stroke('M270 180Q260 226 277 253M406 186Q416 232 388 270',ink,3.6);
    let thumb;
    if (pose==='pinch') {
      const tx=mix(205,228,pinching),ty=mix(191,164,pinching);
      thumb='M300 262Q262 244 237 214L'+tx+' '+ty;
    } else if (pose==='open'&&close<.54) {
      thumb='M296 264Q273 233 244 216L211 189';
    } else {
      thumb='M293 264Q265 241 281 222Q306 205 344 221';
    }
    const thumbShape=stroke(thumb,ink,41)+stroke(thumb,mint,34);
    const structure=stroke('M295 271Q284 250 273 243',mint,26)+
      stroke('M290 237Q317 246 321 273','#5fbf9e',3);
    const base=stroke('M274 183Q344 170 402 192',mint,14);
    const overlay=pose==='pinch'&&pinching>.93 ?
      circle(228,164,9,gold)+'<circle cx="228" cy="164" r="21" stroke="'+gold+'" stroke-width="3" fill="none"/>' : '';
    return palm+fingersBack+base+sides+wrist+joints+fingersFront+thumbShape+structure+overlay;
  }

  function demo(svg, mode, elapsed, pointScroll) {
    let x=0, y=0, turn=0, pose=mode, close=0, pinch=0, cue='', arrows='';
    const period=mode==='switch'?5.2:mode==='pinch'?2.9:4.0;
    const t=(elapsed%period)/period;
    const wave=ease((t-.15)/.18)-ease((t-.64)/.18);
    const direct=t<.5?1:-1;
    if (mode==='tabs'||mode==='open'||mode==='zoom') {
      const offset=wave*140-70;
      if(mode==='zoom') {
        y=offset*-.34;
        arrows=arrow(502,130,-90,direct===1?1:.4)+arrow(502,265,90,direct===-1?1:.4);
        cue=direct===1?'Up to zoom in':'Down to zoom out';
      } else {
        x=offset; turn=offset*.055;
        arrows=arrow(133,194,180,direct===-1?1:.4)+arrow(547,194,0,direct===1?1:.4);
        cue=mode==='tabs'?(direct===1?'Right for next tab':'Left for previous tab'):(direct===1?'Right to go forward':'Left to go back');
      }
    } else if (mode==='pinch') {
      pinch=ease((t-.1)/.18)-ease((t-.64)/.18);
      cue=t<.28?'Bring fingertips together':t<.64?'Hold for one click':'Separate to reset';
      arrows=arrow(122,161,0,.9);
    } else if (mode==='switch') {
      pose='open';
      close=ease((t-.70)/.13)-ease((t-.92)/.07);
      x=68*(ease((t-.49)/.12)-ease((t-.90)/.1));
      cue=t<.46?'Hold still for 2 seconds':t<.70?'Move to select an app':'Close your fist to choose';
      const progress=Math.min(1,t/.4);
      arrows=t<.46?'<circle r="29" cx="514" cy="193" stroke="#39655e" fill="none" stroke-width="5"/><circle r="29" cx="514" cy="193" stroke="'+gold+'" fill="none" stroke-linecap="round" stroke-width="5" stroke-dasharray="'+(progress*182.2)+' 183" transform="rotate(-90 514 193)"/>':t<.70?arrow(563,191,0,1):'';
    } else {
      const up=mode==='index';
      if (pointScroll) {
        pose='index'; y=wave*(up?-35:35);
        cue=t<.15?'Set your center':t<.68?'Move '+(up?'up':'down')+' and hold':'Return to center';
      } else {
        cue=up?'Hold your index finger up':'Hold your little finger up';
      }
      arrows=arrow(506,195+Math.sin(t*4*Math.PI)*10,up?-90:90,1);
    }
    const frame=stroke('M155 100V69H186 M494 69H525V100 M155 292V323H186 M494 323H525V292','#598779',2.3);
    const scale=mode==='zoom'||(pointScroll&&['index','pinky'].includes(mode)) ? .88 : 1;
    const body=group(hand(pose,close,pinch),'translate('+(340+x)+' '+(196+y)+') scale('+scale+') rotate('+turn+') translate(-334 -190)');
    svg.innerHTML=frame+body+arrows;
    return cue;
  }
  return { demo, landmarks };
})();
