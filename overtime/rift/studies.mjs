export const spec={
  "deck": 28,
  "dock": 5.4,
  "mount": 12,
  "throat": 4,
  "stages": [
    [
      "0",
      "Landing",
      0,
      0,
      "Seat the deck and test the twelve workshop docks.",
      "Flight kit + eight drives",
      "Levelling feet take the load. The centre stays closed."
    ],
    [
      "I",
      "Transfer",
      0,
      4.8,
      "Send a sealed sample to a paired receiver. A distorted view of the far side confirms lock.",
      "Frame, hoists, pumps, backfill, rebar",
      "An upright gate accepts a pallet. Jaws close around a separate metal sphere."
    ],
    [
      "II",
      "Buffer",
      0,
      4.8,
      "Keep both mouths open for repeated freight cycles. Charge between consignments.",
      "Power modules, wiring, switches, hoist",
      "Capacitor banks flank the ring. Twin return lines take heat to a pair of fin coolers."
    ],
    [
      "III",
      "Pivot",
      0,
      5.4,
      "Turn the transfer axis skyward. The same trunnions now support an upward launch.",
      "Traction units, freight equipment, controls",
      "Cradle tips through 90 degrees. The guide shows the midpoint. Clear the table first."
    ],
    [
      "IV",
      "Survey",
      16,
      6.8,
      "Check whether the remote receiver is aligned before widening the opening.",
      "Optical viewports and relay racks",
      "Four isolated optical towers sight across the bore. Opposed gauges move together."
    ],
    [
      "V",
      "Confinement",
      34,
      9,
      "Increase aperture lifetime under load. The coils support the fictional catalyst field.",
      "Cooling plant, vacuum pumps, condensers",
      "Four D-shaped coils wrap the pressure vessel. A shuttered crown protects the exit."
    ],
    [
      "VI",
      "Synchronise",
      96,
      11,
      "Time a sequence of short openings so that an orbital package can pass between them.",
      "Mirrors and vacuum pumps",
      "Two acceleration chambers exchange a timed pulse. An external lift services the collars."
    ],
    [
      "VII",
      "Aperture",
      184,
      13,
      "Send a larger receiver into orbit and confirm that its mouth is stable.",
      "Spectrometers and spectrum records",
      "Segmented armour surrounds a continuous bore. Muzzle petals rest in the folded position."
    ],
    [
      "VIII",
      "Alignment",
      320,
      15,
      "Establish the final long-distance link from orbit. The ground launcher supplies and aligns it.",
      "Control hardware, optics, fibre and thermal assemblies",
      "Four shield jaws unfold. A spherical image forms between them before the transfer."
    ]
  ]
}
;
export // Overtime • Rift study. Metres, +Y up, loading lane faces +Z. All parts are original geometry.
function fabricate(T,spec,s){
 const {Group,Vector3:V,Mesh,MeshStandardMaterial:Paint,BoxGeometry,ExtrudeGeometry,Shape,CylinderGeometry,SphereGeometry,TorusGeometry,TubeGeometry,CatmullRomCurve3,Quaternion,Matrix4}=T
 const PI=Math.PI, tau=PI*2, root=new Group, poses=[],cache=new Map
 root.name='OT_'+spec.stages[s][1]
 const swatches={gun:[0x23313c,.64,.38],iron:[0x536272,.64,.36],black:[0x101a22,.36,.48],white:[0xe1e0cf,.22,.32],trim:[0xbcbdaf,.27,.49],orange:[0xf07520,.23,.32],gold:[0xefad38,.35,.34],copper:[0xbb6439,.7,.27],nickel:[0x9eafba,.83,.21],glass:[0x153847,.5,.14],lens:[0x113448,.8,.1,0x0b3547],silver:[0xb7c1c9,.95,.18],ice:[0x91fffc,.15,.2,0x39f8ff],signal:[0xffbc57,.1,.26,0xff650f]}
 const mats={}
 for(const [key,[color,metalness,roughness,emissive=0]] of Object.entries(swatches))mats[key]=new Paint({color,metalness,roughness,emissive,emissiveIntensity:key=='ice'?2.2:1,name:key})
 const get=(key,make)=>{if(!cache.has(key))cache.set(key,make());return cache.get(key)}
 function group(parent,name,x=0,y=0,z=0,ry=0){let o=new Group;o.position.set(x,y,z);o.rotation.y=ry;o.name=name;parent.add(o);return o}
 function part(p,g,c,x,y,z){let o=new Mesh(g,mats[c]);p.add(o);o.position.set(x,y,z);o.name=c;return o}
 function box(p,c,x,y,z,w,h,d,b=0){
  let g=get(b?[w,h,d,b].join('b'):'unit',()=>{
   if(!b)return new BoxGeometry()
   let a=w/2,e=d/2,t=Math.min(b,a*.9,e*.9),shape=new Shape()
   ;[[-a+t,-e],[a-t,-e],[a,-e+t],[a,e-t],[a-t,e],[-a+t,e],[-a,e-t],[-a,-e+t]].forEach(([i,j],n)=>n?shape.lineTo(i,j):shape.moveTo(i,j))
   shape.closePath()
   let v=Math.min(t*.18,h*.19,.075)
   return new ExtrudeGeometry(shape,{depth:h-2*v,bevelSegments:1,bevelSize:v,bevelThickness:v,curveSegments:1}).rotateX(-PI/2).translate(0,-h/2+v,0)
  })
  let o=part(p,g,c,x,y,z);if(!b)o.scale.set(w,h,d);return o
 }
 function cyl(p,c,x,y,z,r,h,n=32,top=1){
  let o=part(p,get('c'+n+'_'+top,()=>new CylinderGeometry(top,1,1,n)),c,x,y,z);o.scale.set(r,h,r);return o
 }
 function ball(p,c,x,y,z,r){let o=part(p,get('ball',()=>new SphereGeometry(1,40,24)),c,x,y,z);o.scale.setScalar(r);return o}
 function hoop(p,c,x,y,z,r,t,n=64){let o=part(p,get(['t',r,t,n].join(),()=>new TorusGeometry(r,t,8,n)),c,x,y,z);o.rotation.x=PI/2;return o}
 function beam(p,c,a,b,w,d=0){
  let A=new V(...a),B=new V(...b),mid=A.clone().lerp(B,.5),h=A.distanceTo(B)
  let q=d?box(p,c,...mid,w,h,d):cyl(p,c,...mid,w,h,12)
  q.quaternion.setFromUnitVectors(new V(0,1,0),B.sub(A).normalize());return q
 }
 function pipe(p,c,points,r,closed=false){
  let path=new CatmullRomCurve3(points.map(q=>new V(...q)),closed)
  return part(p,new TubeGeometry(path,points.length*4,r,8,closed),c,0,0,0)
 }
 function round(p,n,fn,offset=0){for(let i=0;i<n;i++)fn(group(p,'Sector',0,0,0,offset+tau*i/n),i)}
 function motion(g,key,values){poses.push({g,key,values});g.userData.drive=true;return g}
 // A true annular section keeps the bore open. Alternating panels reveal the joint lines.
 function band(p,c,y,R,r,h,N=64){
  let g=get(['ann',R,r,h,N].join(),()=>{
   const a=h/2,t=Math.min(h*.13,(R-r)*.14,.15)
   return new T.LatheGeometry([[r,-a+t],[r+t,-a],[R-t,-a],[R,-a+t],[R,a-t],[R-t,a],[r+t,a],[r,a-t],[r,-a+t]].map(([x,y])=>new T.Vector2(x,y)),N)
  });return part(p,g,c,0,y,0)
 }
 function vents(p,x,y,z,w,count,dy,dir=0){
  let v=group(p,'Vent',x,y,z,dir);box(v,'black',0,0,0,w,count*dy,.045)
  for(let j=0;j<count;j++)box(v,'iron',0,(j-(count-1)/2)*dy,.04,w*.94,dy*.34,.083).rotation.x=-.22
 }
 function cradle(p,x,y,z,turn=0){
  let g=group(p,'Sphere_cell',x,y,z,turn)
  cyl(g,'black',0,.15,0,.49,.3,12);cyl(g,'nickel',0,.34,0,.4,.12)
  ball(g,'silver',0,.76,0,.39);hoop(g,'copper',0,.76,0,.395,.016)
  round(g,3,a=>{box(a,'gun',0,.53,.41,.19,.84,.145,.04);box(a,'orange',0,.95,.38,.21,.22,.26,.06);box(a,'ice',0,.65,.49,.065,.29,.018)})
 }
 // Only the optical image is luminous. The retained sphere is a separate clamped package.
 function mouth(p,y,r){
  let lens=group(p,'Far_field_image',0,y)
  ball(lens,'lens',0,0,0,r)
  for(let i of [-1,1]){
   hoop(lens,'ice',0,i*r*.09,0,r*.998,r*.009)
   hoop(lens,'nickel',0,i*r*.37,0,r*.932,r*.012)
  }
  for(let j=0;j<45;j++){
   let a=j*2.39996,H=((j*61)%97)/52-.92,R=Math.sqrt(1-H*H)
   cyl(lens,j%3?'nickel':'ice',r*R*Math.sin(a),r*H,r*R*Math.cos(a),r*(.003+j%5*.0014),r*.008,6)
  }
  motion(lens,'scale',[1,1,.12,.025,.025,.4,1,1,1])
 }
 const deck=group(root,'Landing_deck')
 const W=spec.deck
 box(deck,'gun',0,-.58,0,W-.15,1.02,W-.15,1.55)
 box(deck,'iron',0,-.11,0,W-.05,.16,W-.05,1.58)
 box(deck,'black',0,-.015,0,W,.07,W,1.6)
 round(deck,4,(a,i)=>{
  for(let j of [-10,-5,0,5,10]){
   if(j==0)continue
   box(a,'gun',j,-.92,12.62,2.9,.96,2.52,.52)
   cyl(a,'nickel',j,-1.51,12.62,.59,.75,16)
   cyl(a,'orange',j,-1.27,12.62,.79,.24,16)
   cyl(a,'black',j,-1.98,12.62,1,.28,12,.8)
   box(a,'trim',j,-.43,13.86,4.76,.65,.25,.09)
   for(let k of [-1,1])box(a,'gun',j+k*1.92,-.43,14,.19,.59,.09)
  }
  for(let j=-1;j<=1;j++){
   let q=group(a,'Dock',j*6.36,0,10.15)
   box(q,'iron',0,.032,0,5.98,.07,6.94,.34)
   box(q,'gun',0,.07,0,5.5,.05,5.65,.31)
   for(let k of [-1,1]){
    box(q,'trim',k*2.52,.104,0,.23,.04,5.33)
    box(q,'black',k*1.78,.1,0,.31,.04,4.79)
    box(q,'nickel',k*1.78,.136,0,.105,.04,4.79)
    for(let m of [-1,1]){
     box(q,'black',k*2.4,.16,m*2.29,.63,.21,.96,.12)
     box(q,'orange',k*2.4,.29,m*2.29,.47,.14,.64,.1)
    }
   }
   for(let k=0;k<=3*i+j+1;k++)box(q,'trim',-1.12+k*.19,.112,-2.54,.098,.04,.31)
   box(q,(3*i+j+1)<8+(s>=1)+(s>=3)+(s>=6)*2?'ice':'signal',0,.142,2.65,1.25,.05,.06)
   for(let k of [-1,1])box(q,'white',k*1.65,.08,-3.09,2.68,.05,.2)
  }
  box(a,'iron',0,.048,6.21,11.8,.082,.52)
  for(let j of [-1,1]){
   box(a,'iron',j*10.97,.06,10.97,2.68,.14,3,.33)
   for(let k=0;k<5;k++)cyl(a,'nickel',j*(3+k*2.14),.61,13.69,.054,1.17,8)
   for(let k of [.58,1.17])beam(a,k>1?'orange':'iron',[j*3,k,13.69],[j*11.6,k,13.69],.057)
  }
  if(i%2===0)for(let j=0;j<10;j++){
   box(a,'gun',0,-.1-j*.196,14.15+j*.31,4.92,.18,.336)
   box(a,'gold',0,-.002-j*.196,14.29+j*.31,4.9,.025,.04)
  }
  else box(a,'black',0,-.26,13.9,4.89,.44,.25)
  if(i!=1){
   let u=group(a,'Deck_service',11.33,0,11.33,PI/4)
   box(u,'black',0,.61,0,2.03,1.22,1.75,.23)
   box(u,'white',0,1.31,0,2.19,.26,1.87,.2)
   vents(u,0,.69,.89,1.58,5,.145)
   cyl(u,'nickel',0,2.39,0,.092,2);cyl(u,'ice',0,3.42,0,.155,.53);cyl(u,'gun',0,3.74,0,.19,.12)
  }
 })
 let cab=group(deck,'Operator_cabin',-11.35,0,-10.99,PI*.2)
 box(cab,'gun',0,.7,0,3.86,1.36,3.26,.5)
 box(cab,'white',0,1.84,0,4.05,1.25,3.39,.47)
 box(cab,'glass',0,3.05,0,3.96,1.25,3.32,.49)
 for(let j of [-1,1])for(let k of [-1,1])box(cab,'gun',j*1.41,3.04,k*1.65,.107,1.26,.12)
 box(cab,'black',0,3.72,0,4.22,.2,3.61,.46)
 box(cab,'white',0,3.97,0,4.3,.38,3.73,.46)
 box(cab,'orange',0,2.29,1.72,2.94,.19,.12)
 box(cab,'ice',0,3.68,1.84,2.51,.067,.046)
 for(let j of [-1,1]){vents(cab,j*.85,1.73,1.72,1.07,4,.127);cyl(cab,'iron',j*1.2,4.57,0,.05,.85)}
 let base=spec.mount/2
 cyl(deck,'gun',0,.16,0,base,.28,64);band(deck,'nickel',.33,base-.19,4.52,.16)
 cyl(deck,'black',0,.39,0,4.49,.13,64)
 round(deck,16,(a,j)=>{
  box(a,'iron',0,.49,5.21,1.93,.34,1.23,.15)
  box(a,j%4===0?'orange':'trim',0,.698,5.32,1.52,.08,.49,.07)
  for(let k of [-1,1])cyl(a,'gun',.74*k,.7,4.92,.093,.071,6)
  if(!s)box(a,'gun',0,.48,3.47,1.13,.08,1.65,.18)
 })
 if(!s){band(deck,'orange',.5,2.46,2.34,.12);cyl(deck,'iron',0,.51,0,2.21,.16,16)}
 const height=spec.stages[s][2]
 if(s){for(let i=0;i<s;i++){
  let a=group(deck,'Catalyst_'+(i+1),0,0,0,PI/8+tau*i/8)
  cradle(a,0,.61,5.19)
 }}
 if(s>=1&&s<=4){
  let gateway=group(root,'Portal_assembly'),z=spec.stages[s][3]
  for(let k of [-1,1]){
   box(gateway,'gun',k*4.19,(z+.66)*.5,0,1.58,z-.55,3.42,.42)
   box(gateway,'white',k*4.28,(z+.79)*.5,0,1.67,z-.97,2.56,.39)
   box(gateway,'orange',k*4.28,z-1.32,1.29,1.04,1.67,.18,.06)
   for(let j of [-1,1]){
    beam(gateway,'black',[k*4.11,1,j*2.74],[k*4.11,z-.39,j*.82],.24)
    beam(gateway,'nickel',[k*4.11,z-1.55,j*1.61],[k*4.11,z-.39,j*.82],.18)
   }
   for(let [r,x,w,c] of [[1.14,4.23,1.8,'gun'],[.94,5.16,.24,'orange'],[.71,5.32,.15,'iron'],[.41,5.41,.12,'nickel']])
    cyl(gateway,c,k*x,z,0,r,w).rotation.z=PI/2
  }
  let gate=group(gateway,'Trunnion',0,z,0)
  gate.rotation.x=s<3?PI/2:s===3?PI/4:0
  if(s===3)motion(gate,'x',[PI/2,PI/2,1.34,.785,.24,0,0,.785,PI/2])
  band(gate,'black',0,3.32,spec.throat/2,.97)
  band(gate,'nickel',.46,3.18,2.09,.22)
  band(gate,'ice',.588,2.19,2.08,.063)
  round(gate,24,(a,i)=>{
   box(a,i%6===0?'orange':'white',0,.38,2.85,.699,.67,.92,.095)
   box(a,'gun',0,.744,2.87,.44,.086,.31)
   if(i%3===0)box(a,'ice',0,.8,2.87,.28,.045,.086)
   if(s>=2)box(a,'gun',0,-.39,3.33,.43,.69,.36,.07)
  })
  for(let j=0;j<(s>=2?5:2);j++)hoop(gate,'copper',0,-.74+j*.175,0,3.312,.085)
  let lock=group(gate,'Aperture_lock')
  round(lock,12,a=>box(a,'gold',0,.65,2.31,.25,.14,.22))
  motion(lock,'y',[0,0,.2,.2,.29,.29,.12,0,0])
  if(s<=2){
   mouth(gate,0,1.936)
   for(let j of [-1,1]){
    box(gateway,'gun',j*1.12,2.41,4.85,.32,3.93,1.25,.14)
    box(gateway,'orange',j*1.24,3.81,3.54,.2,.49,5.81,.06)
   }
   for(let k=0;k<18;k++)cyl(gateway,'nickel',0,3.85,.73+k*.318,.145,2.3,12).rotation.z=PI/2
   let crate=group(gateway,'Sample_case',0,4.56,5.23)
   box(crate,'orange',0,0,0,1.38,1.08,1.38,.12)
   for(let j of [-1,1])box(crate,'black',j*.4,0,0,.12,1.11,1.42)
   motion(crate,'z',[5.23,5.23,4.44,2.16,1.17,1.17,5.23,5.23,5.23]);motion(crate,'scale',[1,1,1,1,.001,.001,.001,1,1])
  }
 }
 if(s>=2){
  for(let j of [-1,1]){
   let q=group(root,'Capacitor',j*3.47,.55,-3.36)
   box(q,'iron',0,1.77,0,2.58,3.54,2.34,.35)
   for(let k of [-1,0,1]){
    cyl(q,'copper',k*.69,2.24,1.09,.302,3.44)
    for(let y of [.62,1.78,3.81])cyl(q,'black',k*.69,y,1.09,.35,.17)
   }
   box(q,'white',0,4,0,2.68,.48,2.84,.25)
   vents(q,0,1.97,-1.18,2.03,12,.21,PI)
   for(let k of [-.21,.21])pipe(q,k>0?'gun':'copper',[[k,4,0],[k,4.7,0],[j*1.61+k,5.23,1.24],[j*1.82+k,3.49,2.11],[j*.72+k,2.96,3.31]],.141)
  }
 }
 if(s>=4&&s<6){
  round(root,4,(q,i)=>{
   let h=16
   box(q,'black',0,h/2,6.41,1.56,h,1.69,.22)
   box(q,'white',0,h*.48,7.18,1.23,h*.78,.5,.12)
   box(q,'orange',0,h-.8,6.44,2.15,1.59,2.4,.29)
   for(let j=0;j<5;j++)box(q,'gun',0,2+j*.36,6.41,1.92,.21,2.07,.06)
   let eye=group(q,'Laser_'+i,0,h-.84,5.43)
   cyl(eye,'gun',0,0,0,.64,1.05).rotation.x=PI/2
   cyl(eye,'ice',0,0,-.55,.38,.08).rotation.x=PI/2
   motion(eye,'x',[0,.07,0,-.07,0])
   if(s===4&&i<2)beam(q,'ice',[0,h-.84,4.86],[0,h-.84,-4.86],.013)
  },PI/4)
  if(s===4){band(root,'trim',10.2,4.27,3.5,1.02);round(root,4,q=>beam(q,'iron',[0,10.2,3.81],[0,13.6,6.41],.27),PI/4)}
 }

// Rear servicing arm. The optical head parks clear of the opening.
 function crane(x,z,h,l){
  const q=group(root,'Hoist',x,.1,z)
  box(q,'black',0,h*.46,0,1.11,h*.94,1.34,.16)
  box(q,'trim',0,h*.45,.62,.8,h*.8,.2,.06)
  for(let j=0;j<h-1;j+=.45)box(q,'iron',-.59,j+.35,0,.19,.08,.75)
  cyl(q,'gun',0,h,0,.87,.91,16)
  let swivel=group(q,'Hoist_slew',0,h,0)
  let a=s==4?-Math.atan2(x,-z):-1.37
  if(s===2)a=.37
  swivel.rotation.y=a
  motion(swivel,'y',[a,a,a+.22,a+.22,a])
  beam(swivel,'orange',[0,0,0],[0,.31*l,l],.81,.81)
  beam(swivel,'nickel',[0,-.63,.2],[0,.31*l-.54,l],.132)
  for(let k of [0,1])cyl(swivel,'gun',0,.31*l*k,l*k,.6,1.13,16).rotation.z=PI/2
  box(swivel,'iron',0,l*.31-.57,l,.63,1.16,.84,.12)
  cyl(swivel,'black',0,l*.31-1.46,l,.09,1.1,12)
  cyl(swivel,'gold',0,l*.31-2,l,.46,.21,12)
 }
 if(s<5)crane(s===4?7:10,-10.83,s===4?14.88:s===2?7.32:2.12,s===4?11.56:5)
 if(s==3)ball(root,'silver',0,5.4,0,.92)
 function catwalk(p,y,r){
  band(p,'iron',y,r,r-1.78,.24)
  for(let j of [.62,1.28])hoop(p,'orange',0,y+j,0,r-.16,.061,48)
  round(p,24,a=>{cyl(a,'gun',0,y+.62,r-.16,.066,1.35,8);if(r>6)beam(a,'gun',[0,y-1.14,r-1.87],[0,y-.1,r-.3],.115)})
 }
 if(s==4){
  band(root,'gun',3.06,3.61,2.46,5.22)
  round(root,8,a=>{for(let i=0;i<8;i++)cyl(a,'nickel',0,1.38+.39*i,3.55,.35,.14,12)},PI/8)
  catwalk(root,4.9,4.8)
 }
 if(s>=5){
  let reactor=group(root,'Pressure_chamber')
  band(reactor,'gun',16,4.09,2.12,30)
  for(let y of [1.34,3,6,8,11,15,20,24,27,29.6,31])band(reactor,'iron',y,4.43,4,.48)
  round(reactor,8,q=>{
   for(let k of [-1,1])cyl(q,k>0?'copper':'nickel',k*.32,15.48,4.28,.127,27,12)
   for(let j of [4.15,10.83,21,28.15]){
    box(q,'gun',0,j,4.43,1.31,1.66,.42,.1)
    box(q,'trim',0,j,4.69,1.02,1.31,.14)
    box(q,'ice',0,j+.3,4.782,.59,.131,.052)
   }
  },PI/8)
  round(reactor,4,(a,i)=>{
   const points=[[0,5.5,4.2],[0,5.5,6.86],[0,7.88,8.21],[0,13,8.78],[0,21,8.78],[0,26,8.34],[0,28.75,6.61],[0,28.75,4.05],[0,23,3.87],[0,10,3.87]]
   for(let j=-2;j<=2;j++)pipe(a,'copper',points.map(([x,y,z])=>[x+j*.47,y,z]),.213,true)
   for(let j of [-1,1])pipe(a,'iron',points.map(([x,y,z])=>[x+j*1.26,y,z]),.178,true)
   for(let j=0;j<7;j++){
    let A=points[j],B=points[j+1]
    beam(a,'white',[0,A[1],A[2]+.6],[0,B[1],B[2]+.6],3.31,.81)
    box(a,'gun',0,A[1],A[2]+.47,3.54,.38,1.56,.11)
   }
   for(let j of [10,24]){box(a,'orange',0,j,9.36,3.5,.59,.8,.15);box(a,'black',0,j,9.8,2,.28,.1)}
   box(a,'black',0,17.23,9.81,.53,4.02,.15)
   box(a,'ice',0,17.23,9.91,.192,3.22,.09)
   box(a,'iron',0,3,7,3.5,5,3.4,.54)
   beam(a,'black',[0,.8,9],[0,7,6.74],1.04,1.02)
  },PI/4)
  for(let y of [7.6,17.2,26.45])catwalk(reactor,y,6.18)
  band(reactor,'gun',31.9,6.45,3.37,3.37)
  band(reactor,'white',33.39,6.11,3.35,1.22)
  band(reactor,'ice',33.82,3.45,3.24,.27)
  round(reactor,24,q=>box(q,'iron',0,31.92,6.53,.74,1.69,.34,.11))
  catwalk(reactor,30.57,7.18)
  if(s===5)mouth(reactor,31.87,3.31)
 }
 if(s>=6){
  const mast=group(root,'Launch_column')
  const top=height, last=s===8
  const radius=s===6?9.2:s===7?11.6:14.5
  const neck=last?256:s===7?159:96,span=neck-34, count=s===6?2:s===7?4:7
  const h=span/count
  round(mast,4,q=>{
   let line=[[0,1,11.3],[0,9,10.5],[0,22,8.53],[0,34,radius*.67]]
   for(let j=0;j<3;j++){
    let A=line[j],B=line[j+1]
    beam(q,'gun',A,B,4.19,3.26)
    beam(q,'white',[0,A[1],A[2]+1.48],[0,B[1],B[2]+1.48],3.72,1.21)
    box(q,'iron',0,A[1]+.36,A[2],4.63,1.31,4.6,.3)
    for(let k of [-1,1])beam(q,'nickel',[k*2.1,A[1],A[2]],[k*2.1,B[1],B[2]],.215)
   }
   box(q,'orange',0,9.39,12.85,3.5,.59,.24)
  })
  band(mast,'black',34+span*.5,radius*.64,3.26,span)
  for(let i=0;i<count;i++){
   const Y=34+i*h
   let block=group(mast,'Field_section_'+(i+1),0,Y,0)
   band(block,'iron',2,radius+1.15,3.24,4)
   for(let k of [.55,3.55])band(block,'black',k,radius+1.44,radius,.46)
   catwalk(block,3.08,radius+2.16)
   const coil=group(block,'Trim_rotor_'+i,0,4.24,0)
   round(coil,18,(q,k)=>box(q,k%3?'iron':'orange',0,0,radius-.87,1.53,.6,1.61,.081))
   motion(coil,'y',[0,0,0,.32,.32,.32,.32,0,0].map(t=>t*(i%2?-1:1)))
   for(let j=0;j<25;j++)band(block,'copper',5.2+(h-6)*j/25,radius*.813,radius*.628,(h-6)/28,48)
   round(block,8,(q,j)=>{
    let w=radius*.59
    if(last&&i>=2&&i<=5)w*=.65
    box(q,'gun',0,h*.5+2.39,radius*.86,w+.52,h-5.1,radius*.23,.38)
    box(q,'white',0,h*.5+2.48,radius*.976,w,h-6.16,radius*.204,.55)
    for(let k of [-1,1]){
     box(q,'iron',k*(w*.5-.39),h*.5+2.2,radius*1.073,.14,h-8.26,.14)
     for(let f of [.22,.49,.78])box(q,'gun',k*w*.28,h*f+1.8,radius*1.082,.44,.27,.27)
    }
    box(q,'black',0,h*.57,radius*1.081,.64,h*.37,.26,.1)
    box(q,'ice',0,h*.58,radius*1.094,.23,h*.256,.14)
    box(q,j%2?'orange':'gun',0,h-1,radius,w*.68,1.16,radius*.225,.17)
   },PI/8)
  }
  band(mast,'iron',neck-1.42,radius*1.16,radius*.63,2.84)
  band(mast,'ice',neck-.22,radius*.676,radius*.63,.33)
  // Stand-off mast and retractable umbilicals.
  let gantry=group(mast,'Service_mast',radius+6.4,0,-7),towerH=neck-4
  for(let j of [-1,1])for(let k of [-1,1])box(gantry,'iron',j*1.56,towerH/2,k*1.56,.43,towerH,.43)
  for(let i=0;i<towerH-3;i+=6){
   box(gantry,'gun',0,i+1.21,0,3.91,.51,3.91)
   round(gantry,4,q=>beam(q,'iron',[-1.57,i+1,1.54],[1.57,Math.min(towerH,i+7),1.54],.2,.31))
  }
  let lift=group(gantry,'Lift',0,9,2.74)
  box(lift,'orange',0,0,0,4.15,3.32,2.41,.33)
  box(lift,'glass',0,.32,1.22,3.8,1.59,.16)
  motion(lift,'posY',[9,12,18,23,23,19,13,9])
  for(let i=0;i<count;i++){
   let q=group(gantry,'Arm_'+i,0,35+h*i,0)
   let a=Math.atan2(-radius-6.4,7)
   q.rotation.y=a
   let l=Math.hypot(radius+6.4,7)-radius-1
   beam(q,'gun',[0,0,0],[0,0,l],1.35,1.52)
   beam(q,'orange',[0,-4,0],[0,0,l],.43,.43)
   for(let k of [-1,1])beam(q,'nickel',[k*.66,.83,0],[k*.66,.83,l],.132)
   motion(q,'y',[a,a,a-.86,a-.86,a-.86,a])
  }
  if(s>=7){
   let wide=last?1:.44
   const head=group(mast,'Lens_crown',0,neck,0)
   band(head,'iron',2*wide,radius+2.7,4.32,4*wide)
   band(head,'orange',4.06*wide,radius+3,radius+1,.35)
   band(head,'gun',1.19*wide,radius+3.42,radius+2,.74)
   round(head,4,(a,i)=>{
    let q=group(a,'Jaw_'+i,0,3.79*wide,radius-1.25)
    q.scale.setScalar(wide)
    const b=last?.426:-.138
    q.rotation.x=b
    let coords=[[0,0,0],[0,18,3],[0,39,-.6],[0,51,-14]]
    for(let j=0;j<3;j++){
     let A=coords[j],B=coords[j+1]
     beam(q,'black',A,B,10.16,7.71)
     beam(q,'white',[0,A[1],A[2]+3],[0,B[1],B[2]+3],11.23,5.3)
     for(let k of [-1,1]){
      beam(q,'iron',[k*4.6,A[1],A[2]-2.9],[k*4.6,B[1],B[2]-2.9],1.39,2.6)
      beam(q,'copper',[k*2.07,A[1],A[2]-4.26],[k*2.07,B[1],B[2]-4.26],1.76)
     }
     cyl(q,'iron',...A,5.67,11.8,24).rotation.z=PI/2
     cyl(q,'orange',...A,3.86,12.13,24).rotation.z=PI/2
     cyl(q,'black',...A,2.86,12.7,20).rotation.z=PI/2
    }
    box(q,'gun',0,50.7,-14.5,10.6,6.61,6.2,.84)
    box(q,'ice',0,51,-17.76,5.44,4.02,.61)
    if(last)motion(q,'x',[b,b,.52,.6,.6,.52,b,b])
   },PI/4)
   if(last)mouth(head,34,21.32)
  }
 }
 return {root,poses}
}

export // Overtime • Rift study. Metres, +Y up, entry faces +Z. All parts are original geometry.
function induction(T,spec,s,family){
 const {Group,Vector3:V,Mesh,MeshStandardMaterial:Paint,BoxGeometry,ExtrudeGeometry,Shape,CylinderGeometry,SphereGeometry,TorusGeometry,TubeGeometry,CatmullRomCurve3,Quaternion,Matrix4}=T
 const PI=Math.PI, tau=PI*2, root=new Group, cache=new Map
 root.name='OT_'+family+'_'+s
 const swatches={gun:[0x23313c,.64,.38],iron:[0x536272,.64,.36],black:[0x101a22,.36,.48],white:[0xe1e0cf,.22,.32],trim:[0xbcbdaf,.27,.49],orange:[0xf07520,.23,.32],gold:[0xefad38,.35,.34],copper:[0xbb6439,.7,.27],nickel:[0x9eafba,.83,.21],glass:[0x153847,.5,.14],lens:[0x113448,.8,.1,0x0b3547],silver:[0xb7c1c9,.95,.18],ice:[0x91fffc,.15,.2,0x39f8ff],signal:[0xffbc57,.1,.26,0xff650f]}
 const mats={}
 for(const [key,[color,metalness,roughness,emissive=0]] of Object.entries(swatches))mats[key]=new Paint({color,metalness,roughness,emissive,emissiveIntensity:key=='ice'?2.2:1,name:key})
 const get=(key,make)=>{if(!cache.has(key))cache.set(key,make());return cache.get(key)}
 function group(parent,name,x=0,y=0,z=0,ry=0){let o=new Group;o.position.set(x,y,z);o.rotation.y=ry;o.name=name;parent.add(o);return o}
 function part(p,g,c,x,y,z){let o=new Mesh(g,mats[c]);p.add(o);o.position.set(x,y,z);o.name=c;return o}
 function box(p,c,x,y,z,w,h,d,b=0){
  let g=get(b?[w,h,d,b].join('b'):'unit',()=>{
   if(!b)return new BoxGeometry()
   let a=w/2,e=d/2,t=Math.min(b,a*.9,e*.9),shape=new Shape()
   ;[[-a+t,-e],[a-t,-e],[a,-e+t],[a,e-t],[a-t,e],[-a+t,e],[-a,e-t],[-a,-e+t]].forEach(([i,j],n)=>n?shape.lineTo(i,j):shape.moveTo(i,j))
   shape.closePath()
   let v=Math.min(t*.18,h*.19,.075)
   return new ExtrudeGeometry(shape,{depth:h-2*v,bevelSegments:1,bevelSize:v,bevelThickness:v,curveSegments:1}).rotateX(-PI/2).translate(0,-h/2+v,0)
  })
  let o=part(p,g,c,x,y,z);if(!b)o.scale.set(w,h,d);return o
 }
 function cyl(p,c,x,y,z,r,h,n=32,top=1){
  let o=part(p,get('c'+n+'_'+top,()=>new CylinderGeometry(top,1,1,n)),c,x,y,z);o.scale.set(r,h,r);return o
 }
 function ball(p,c,x,y,z,r){let o=part(p,get('ball',()=>new SphereGeometry(1,40,24)),c,x,y,z);o.scale.setScalar(r);return o}
 function hoop(p,c,x,y,z,r,t,n=64){let o=part(p,get(['t',r,t,n].join(),()=>new TorusGeometry(r,t,8,n)),c,x,y,z);o.rotation.x=PI/2;return o}
 function beam(p,c,a,b,w,d=0){
  let A=new V(...a),B=new V(...b),mid=A.clone().lerp(B,.5),h=A.distanceTo(B)
  let q=d?box(p,c,...mid,w,h,d):cyl(p,c,...mid,w,h,12)
  q.quaternion.setFromUnitVectors(new V(0,1,0),B.sub(A).normalize());return q
 }
 function pipe(p,c,points,r,closed=false){
  let path=new CatmullRomCurve3(points.map(q=>new V(...q)),closed)
  return part(p,new TubeGeometry(path,points.length*4,r,8,closed),c,0,0,0)
 }
 function round(p,n,fn,offset=0){for(let i=0;i<n;i++)fn(group(p,'Sector',0,0,0,offset+tau*i/n),i)}

 const tracks=[]
 function move(g,key,values,clip='tier'){
   const target=(key==='scale'?g.scale.x:key==='y'||key==='x'||key==='z'?g.rotation[key]:g.position[key.slice(-1)])
   tracks.push({g,key,values,clip,target});g.userData.drive=true
 }
 function motion(g,key,values){move(g,key,values,'hub');return g}
 function lift(g,dist,at=.1,end=.7) {
   let y=g.position.y
   move(g,'py',[[0,y-dist],[at,y-dist],[end-.04,y+.03*dist],[end,y],[1,y]])
 }
 function slide(g,key,from,to,at,end){
   move(g,key,[[0,from],[at,from],[end,to],[1,to]])
 }
 // A true annular section keeps the bore open. Alternating panels reveal the joint lines.
 function band(p,c,y,R,r,h,N=64){
  let g=get(['ann',R,r,h,N].join(),()=>{
   const a=h/2,t=Math.min(h*.13,(R-r)*.14,.15)
   return new T.LatheGeometry([[r,-a+t],[r+t,-a],[R-t,-a],[R,-a+t],[R,a-t],[R-t,a],[r+t,a],[r,a-t],[r,-a+t]].map(([x,y])=>new T.Vector2(x,y)),N)
  });return part(p,g,c,0,y,0)
 }
 function vents(p,x,y,z,w,count,dy,dir=0){
  let v=group(p,'Vent',x,y,z,dir);box(v,'black',0,0,0,w,count*dy,.045)
  for(let j=0;j<count;j++)box(v,'iron',0,(j-(count-1)/2)*dy,.04,w*.94,dy*.34,.083).rotation.x=-.22
 }
 const deck=group(root,'Landing_deck')
 const W=spec.deck
 box(deck,'gun',0,-.58,0,W-.15,1.02,W-.15,1.55)
 box(deck,'iron',0,-.11,0,W-.05,.16,W-.05,1.58)
 box(deck,'black',0,-.015,0,W,.07,W,1.6)
 round(deck,4,(a,i)=>{
  for(let j of [-10,-5,0,5,10]){
   if(j==0)continue
   box(a,'gun',j,-.92,12.62,2.9,.96,2.52,.52)
   cyl(a,'nickel',j,-1.51,12.62,.59,.75,16)
   cyl(a,'orange',j,-1.27,12.62,.79,.24,16)
   cyl(a,'black',j,-1.98,12.62,1,.28,12,.8)
   box(a,'trim',j,-.43,13.86,4.76,.65,.25,.09)
   for(let k of [-1,1])box(a,'gun',j+k*1.92,-.43,14,.19,.59,.09)
  }
  for(let j=-1;j<=1;j++){
   let q=group(a,'Dock',j*6.36,0,10.15)
   box(q,'iron',0,.032,0,5.98,.07,6.94,.34)
   box(q,'gun',0,.07,0,5.5,.05,5.65,.31)
   for(let k of [-1,1]){
    box(q,'trim',k*2.52,.104,0,.23,.04,5.33)
    box(q,'black',k*1.78,.1,0,.31,.04,4.79)
    box(q,'nickel',k*1.78,.136,0,.105,.04,4.79)
    for(let m of [-1,1]){
     box(q,'black',k*2.4,.16,m*2.29,.63,.21,.96,.12)
     box(q,'orange',k*2.4,.29,m*2.29,.47,.14,.64,.1)
    }
   }
   for(let k=0;k<=3*i+j+1;k++)box(q,'trim',-1.12+k*.19,.112,-2.54,.098,.04,.31)
   box(q,(3*i+j+1)<8+(s>=1)+(s>=3)+(s>=6)*2?'ice':'signal',0,.142,2.65,1.25,.05,.06)
   for(let k of [-1,1])box(q,'white',k*1.65,.08,-3.09,2.68,.05,.2)
  }
  box(a,'iron',0,.048,6.21,11.8,.082,.52)
  for(let j of [-1,1]){
   box(a,'iron',j*10.97,.06,10.97,2.68,.14,3,.33)
   for(let k=0;k<5;k++)cyl(a,'nickel',j*(3+k*2.14),.61,13.69,.054,1.17,8)
   for(let k of [.58,1.17])beam(a,k>1?'orange':'iron',[j*3,k,13.69],[j*11.6,k,13.69],.057)
  }
  if(i%2===0)for(let j=0;j<10;j++){
   box(a,'gun',0,-.1-j*.196,14.15+j*.31,4.92,.18,.336)
   box(a,'gold',0,-.002-j*.196,14.29+j*.31,4.9,.025,.04)
  }
  else box(a,'black',0,-.26,13.9,4.89,.44,.25)
  if(i!=1){
   let u=group(a,'Deck_service',11.33,0,11.33,PI/4)
   box(u,'black',0,.61,0,2.03,1.22,1.75,.23)
   box(u,'white',0,1.31,0,2.19,.26,1.87,.2)
   vents(u,0,.69,.89,1.58,5,.145)
   cyl(u,'nickel',0,2.39,0,.092,2);cyl(u,'ice',0,3.42,0,.155,.53);cyl(u,'gun',0,3.74,0,.19,.12)
  }
 })
 let cab=group(deck,'Operator_cabin',-11.35,0,-10.99,PI*.2)
 box(cab,'gun',0,.7,0,3.86,1.36,3.26,.5)
 box(cab,'white',0,1.84,0,4.05,1.25,3.39,.47)
 box(cab,'glass',0,3.05,0,3.96,1.25,3.32,.49)
 for(let j of [-1,1])for(let k of [-1,1])box(cab,'gun',j*1.41,3.04,k*1.65,.107,1.26,.12)
 box(cab,'black',0,3.72,0,4.22,.2,3.61,.46)
 box(cab,'white',0,3.97,0,4.3,.38,3.73,.46)
 box(cab,'orange',0,2.29,1.72,2.94,.19,.12)
 box(cab,'ice',0,3.68,1.84,2.51,.067,.046)
 for(let j of [-1,1]){vents(cab,j*.85,1.73,1.72,1.07,4,.127);cyl(cab,'iron',j*1.2,4.57,0,.05,.85)}
 let base=spec.mount/2
 cyl(deck,'gun',0,.16,0,base,.28,64);band(deck,'nickel',.33,base-.19,4.52,.16)
 cyl(deck,'black',0,.39,0,4.49,.13,64)
 round(deck,16,(a,j)=>{
  box(a,'iron',0,.49,5.21,1.93,.34,1.23,.15)
  box(a,j%4===0?'orange':'trim',0,.698,5.32,1.52,.08,.49,.07)
  for(let k of [-1,1])cyl(a,'gun',.74*k,.7,4.92,.093,.071,6)
  if(!s)box(a,'gun',0,.48,3.47,1.13,.08,1.65,.18)
 })
 if(!s){band(deck,'orange',.5,2.46,2.34,.12);cyl(deck,'iron',0,.51,0,2.21,.16,16)}
 const height=spec.stages[s][2]
// Rear servicing arm. The optical head parks clear of the opening.
 function crane(x,z,h,l){
  const q=group(root,'Hoist',x,.1,z)
  box(q,'black',0,h*.46,0,1.11,h*.94,1.34,.16)
  box(q,'trim',0,h*.45,.62,.8,h*.8,.2,.06)
  for(let j=0;j<h-1;j+=.45)box(q,'iron',-.59,j+.35,0,.19,.08,.75)
  cyl(q,'gun',0,h,0,.87,.91,16)
  let swivel=group(q,'Hoist_slew',0,h,0)
  let a=s==4?-Math.atan2(x,-z):-1.37
  if(s===2)a=.37
  swivel.rotation.y=a
  motion(swivel,'y',[a,a,a+.22,a+.22,a])
  beam(swivel,'orange',[0,0,0],[0,.31*l,l],.81,.81)
  beam(swivel,'nickel',[0,-.63,.2],[0,.31*l-.54,l],.132)
  for(let k of [0,1])cyl(swivel,'gun',0,.31*l*k,l*k,.6,1.13,16).rotation.z=PI/2
  box(swivel,'iron',0,l*.31-.57,l,.63,1.16,.84,.12)
  cyl(swivel,'black',0,l*.31-1.46,l,.09,1.1,12)
  cyl(swivel,'gold',0,l*.31-2,l,.46,.21,12)
 }

 if(s===0)crane(10,-10.83,2.12,5)
 function catwalk(p,y,r){
  band(p,'iron',y,r,r-1.78,.24)
  for(let j of [.62,1.28])hoop(p,'orange',0,y+j,0,r-.16,.061,48)
  round(p,24,a=>{cyl(a,'gun',0,y+.62,r-.16,.066,1.35,8);if(r>6)beam(a,'gun',[0,y-1.14,r-1.87],[0,y-.1,r-.3],.115)})
 }

if(s>=5&&family==='B'){
  let reactor=group(root,'Pressure_chamber')
  if(s===5)lift(reactor,33,.06,.59)
  band(reactor,'gun',16,4.09,2.12,30)
  for(let y of [1.34,3,6,8,11,15,20,24,27,29.6,31])band(reactor,'iron',y,4.43,4,.48)
  round(reactor,8,q=>{
   for(let k of [-1,1])cyl(q,k>0?'copper':'nickel',k*.32,15.48,4.28,.127,27,12)
   for(let j of [4.15,10.83,21,28.15]){
    box(q,'gun',0,j,4.43,1.31,1.66,.42,.1)
    box(q,'trim',0,j,4.69,1.02,1.31,.14)
    box(q,'ice',0,j+.3,4.782,.59,.131,.052)
   }
  },PI/8)
  round(reactor,4,(a,i)=>{
   const points=[[0,5.5,4.2],[0,5.5,6.86],[0,7.88,8.21],[0,13,8.78],[0,21,8.78],[0,26,8.34],[0,28.75,6.61],[0,28.75,4.05],[0,23,3.87],[0,10,3.87]]
   for(let j=-2;j<=2;j++)pipe(a,'copper',points.map(([x,y,z])=>[x+j*.47,y,z]),.213,true)
   for(let j of [-1,1])pipe(a,'iron',points.map(([x,y,z])=>[x+j*1.26,y,z]),.178,true)
   for(let j=0;j<7;j++){
    let A=points[j],B=points[j+1]
    beam(a,'white',[0,A[1],A[2]+.6],[0,B[1],B[2]+.6],3.31,.81)
    box(a,'gun',0,A[1],A[2]+.47,3.54,.38,1.56,.11)
   }
   for(let j of [10,24]){box(a,'orange',0,j,9.36,3.5,.59,.8,.15);box(a,'black',0,j,9.8,2,.28,.1)}
   box(a,'black',0,17.23,9.81,.53,4.02,.15)
   box(a,'ice',0,17.23,9.91,.192,3.22,.09)
   box(a,'iron',0,3,7,3.5,5,3.4,.54)
   beam(a,'black',[0,.8,9],[0,7,6.74],1.04,1.02)
  },PI/4)
  for(let y of [7.6,17.2,26.45])catwalk(reactor,y,6.18)
  band(reactor,'gun',31.9,6.45,3.37,3.37)
  band(reactor,'white',33.39,6.11,3.35,1.22)
  band(reactor,'ice',33.82,3.45,3.24,.27)
  round(reactor,24,q=>box(q,'iron',0,31.92,6.53,.74,1.69,.34,.11))
  catwalk(reactor,30.57,7.18)
  if(s===5)cyl(reactor,'gun',0,33.88,0,3.3,.14,48)
 }
 if(s>=6&&family==='B'){
  const mast=group(root,'Launch_column')
  const top=height, last=s===8
  const radius=s===6?9.2:s===7?11.6:14.5
  const neck=last?256:s===7?159:96,span=neck-34, count=s===6?2:s===7?4:7
  const h=span/count
  round(mast,4,q=>{
   let line=[[0,1,11.3],[0,9,10.5],[0,22,8.53],[0,34,radius*.67]]
   for(let j=0;j<3;j++){
    let A=line[j],B=line[j+1]
    beam(q,'gun',A,B,4.19,3.26)
    beam(q,'white',[0,A[1],A[2]+1.48],[0,B[1],B[2]+1.48],3.72,1.21)
    box(q,'iron',0,A[1]+.36,A[2],4.63,1.31,4.6,.3)
    for(let k of [-1,1])beam(q,'nickel',[k*2.1,A[1],A[2]],[k*2.1,B[1],B[2]],.215)
   }
   box(q,'orange',0,9.39,12.85,3.5,.59,.24)
  })
  lift(band(mast,'black',34+span*.5,radius*.64,3.26,span),span,.06,.7)
  for(let i=0;i<count;i++){
   const Y=34+i*h
   let block=group(mast,'Field_section_'+(i+1),0,Y,0)
   lift(block,h+2+i*h,.1+.45*i/count,.3+.47*i/count);slide(block,'y',PI/4,0,.11+.45*i/count,.34+.47*i/count)
   band(block,'iron',2,radius+1.15,3.24,4)
   for(let k of [.55,3.55])band(block,'black',k,radius+1.44,radius,.46)
   catwalk(block,3.08,radius+2.16)
   const coil=group(block,'Trim_rotor_'+i,0,4.24,0)
   round(coil,18,(q,k)=>box(q,k%3?'iron':'orange',0,0,radius-.87,1.53,.6,1.61,.081))
   motion(coil,'y',[0,0,0,.32,.32,.32,.32,0,0].map(t=>t*(i%2?-1:1)))
   for(let j=0;j<25;j++)band(block,'copper',5.2+(h-6)*j/25,radius*.813,radius*.628,(h-6)/28,48)
   round(block,8,(q,j)=>{
    let w=radius*.59
    if(last&&i>=2&&i<=5)w*=.65
    box(q,'gun',0,h*.5+2.39,radius*.86,w+.52,h-5.1,radius*.23,.38)
    box(q,'white',0,h*.5+2.48,radius*.976,w,h-6.16,radius*.204,.55)
    for(let k of [-1,1]){
     box(q,'iron',k*(w*.5-.39),h*.5+2.2,radius*1.073,.14,h-8.26,.14)
     for(let f of [.22,.49,.78])box(q,'gun',k*w*.28,h*f+1.8,radius*1.082,.44,.27,.27)
    }
    box(q,'black',0,h*.57,radius*1.081,.64,h*.37,.26,.1)
    box(q,'ice',0,h*.58,radius*1.094,.23,h*.256,.14)
    box(q,j%2?'orange':'gun',0,h-1,radius,w*.68,1.16,radius*.225,.17)
   },PI/8)
  }
  let ring=group(mast,'Terminal',0,neck,0);lift(ring,neck-35,.13,.71)
  band(ring,'iron',-1.42,radius*1.16,radius*.63,2.84)
  band(ring,'ice',-.22,radius*.676,radius*.63,.33)
  // Stand-off mast and retractable umbilicals.
  let gantry=group(mast,'Service_mast',radius+6.4,0,-7),towerH=neck-4
  lift(gantry,towerH,.02,.67)
  for(let j of [-1,1])for(let k of [-1,1])box(gantry,'iron',j*1.56,towerH/2,k*1.56,.43,towerH,.43)
  for(let i=0;i<towerH-3;i+=6){
   box(gantry,'gun',0,i+1.21,0,3.91,.51,3.91)
   round(gantry,4,q=>beam(q,'iron',[-1.57,i+1,1.54],[1.57,Math.min(towerH,i+7),1.54],.2,.31))
  }
  let carriage=group(gantry,'Lift',0,9,2.74)
  box(carriage,'orange',0,0,0,4.15,3.32,2.41,.33)
  box(carriage,'glass',0,.32,1.22,3.8,1.59,.16)
  motion(carriage,'posY',[9,12,18,23,23,19,13,9])
  for(let i=0;i<count;i++){
   let q=group(gantry,'Arm_'+i,0,35+h*i,0)
   let a=Math.atan2(-radius-6.4,7)
   q.rotation.y=a
   let l=Math.hypot(radius+6.4,7)-radius-1
   beam(q,'gun',[0,0,0],[0,0,l],1.35,1.52)
   beam(q,'orange',[0,-4,0],[0,0,l],.43,.43)
   for(let k of [-1,1])beam(q,'nickel',[k*.66,.83,0],[k*.66,.83,l],.132)
   motion(q,'y',[a,a,a-.86,a-.86,a-.86,a])
  }
  if(s>=7){
   let wide=last?1:.44
   const head=group(mast,'Lens_crown',0,neck,0)
   lift(head,neck-35,.13,.71)
   band(head,'iron',2*wide,radius+2.7,4.32,4*wide)
   band(head,'orange',4.06*wide,radius+3,radius+1,.35)
   band(head,'gun',1.19*wide,radius+3.42,radius+2,.74)
   round(head,4,(a,i)=>{
    let q=group(a,'Jaw_'+i,0,3.79*wide,radius-1.25)
    q.scale.setScalar(wide)
    const b=last?.53:.26
    q.rotation.x=b
    let coords=[[0,0,0],[0,18,3],[0,39,-.6],[0,51,-14]]
    for(let j=0;j<3;j++){
     let A=coords[j],B=coords[j+1]
     beam(q,'black',A,B,10.16,7.71)
     beam(q,'white',[0,A[1],A[2]+3],[0,B[1],B[2]+3],11.23,5.3)
     for(let k of [-1,1]){
      beam(q,'iron',[k*4.6,A[1],A[2]-2.9],[k*4.6,B[1],B[2]-2.9],1.39,2.6)
      beam(q,'copper',[k*2.07,A[1],A[2]-4.26],[k*2.07,B[1],B[2]-4.26],1.76)
     }
     cyl(q,'iron',...A,5.67,11.8,24).rotation.z=PI/2
     cyl(q,'orange',...A,3.86,12.13,24).rotation.z=PI/2
     cyl(q,'black',...A,2.86,12.7,20).rotation.z=PI/2
    }
    box(q,'gun',0,50.7,-14.5,10.6,6.61,6.2,.84)
    box(q,'ice',0,51,-17.76,5.44,4.02,.61)
    slide(q,'x',.11,b,.65,.94)
    if(last)move(q,'x',[b,b,b,b,.67,.72,.48,.68,.8],'fire')
   },PI/4)

  }
 }

return {root,tracks}}