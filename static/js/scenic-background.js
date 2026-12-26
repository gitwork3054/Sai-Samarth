(function(){
'use strict';
if(!window.THREE)return;
const T=window.THREE,cv=document.getElementById('scenic-canvas');
if(!cv)return;
const motion=matchMedia('(prefers-reduced-motion: reduce)');
const mobile=matchMedia('(max-width: 700px)').matches;
let R;
try{R=new T.WebGLRenderer({canvas:cv,antialias:!mobile, powerPreference:'low-power'})}catch(e){return}
R.setPixelRatio(Math.min(devicePixelRatio,mobile?1:1.5));
const S=new T.Scene(),cam=new T.PerspectiveCamera(55,1,.1,900);
S.fog=new T.Fog(0,45,150);
const hemi=new T.HemisphereLight(0xbcd4ff,0x4a3428,.65),sun=new T.DirectionalLight(0xffd09a,1.25);
sun.position.set(-40,30,-30);S.add(hemi,sun);

const sky={top:{value:new T.Color()},hor:{value:new T.Color()},dir:{value:new T.Vector3()}};
const dome=new T.Mesh(new T.SphereGeometry(500,32,16),new T.ShaderMaterial({side:T.BackSide,depthWrite:false,uniforms:sky,
vertexShader:'varying vec3 p;void main(){p=position;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}',
fragmentShader:'uniform vec3 top,hor,dir;varying vec3 p;void main(){vec3 n=normalize(p);float d=max(dot(n,dir),0.);vec3 c=mix(hor,top,pow(max(n.y,0.),.55));c+=vec3(1.,.72,.4)*(pow(d,900.)*1.4+pow(d,12.)*.35);gl_FragColor=vec4(c,1.);}'}));
S.add(dome);

const hash=(x,y)=>{const s=Math.sin(x*127.1+y*311.7)*43758.5453;return s-Math.floor(s)};
const noise=(x,y)=>{const i=Math.floor(x),j=Math.floor(y),f=x-i,g=y-j,u=f*f*(3-2*f),v=g*g*(3-2*g),a=hash(i,j),b=hash(i+1,j),c=hash(i,j+1),d=hash(i+1,j+1);return a+(b-a)*u+(c-a)*v+(a-b-c+d)*u*v};
const fbm=(x,y)=>{let s=0,a=.5;for(let o=0;o<5;o++){s+=a*noise(x,y);x*=2.03;y*=2.03;a*=.5}return s};
const geo=new T.PlaneGeometry(260,260,mobile?90:140,mobile?90:140);geo.rotateX(-Math.PI/2);
const P=geo.attributes.position,N=P.count,col=new Float32Array(N*3);
geo.setAttribute('color',new T.BufferAttribute(col,3));
const C=h=>new T.Color(h),tmp=C(0);
function land(fn){const h=new Float32Array(N),c=new Float32Array(N*3);for(let i=0;i<N;i++){const x=P.getX(i),z=P.getZ(i);h[i]=fn(x,z,tmp);c.set([tmp.r,tmp.g,tmp.b],i*3)}return{h,c}}
const rock=C('#4b4a55'),snow=C('#f4efe9'),moss=C('#3f4a35'),sandA=C('#b9622f'),sandB=C('#eaa55b'),reef=C('#1d7f86'),beach=C('#f1dcae'),palm=C('#2f6b45');
const alps=land((x,z,c)=>{const v=Math.min(1,Math.abs(x)/45+.12),r=1-Math.abs(2*fbm(x*.035,z*.035)-1),h=r*r*r*30*v-3;c.copy(moss).lerp(rock,T.MathUtils.smoothstep(h,0,5)).lerp(snow,T.MathUtils.smoothstep(h+noise(x*.4,z*.4)*4,11,15));return h});
const dunes=land((x,z,c)=>{const w=fbm(x*.02,z*.02)*9,d=1-Math.abs(Math.sin(x*.09+z*.045+w)),h=d*d*6+fbm(x*.04,z*.04)*5-3;c.copy(sandA).lerp(sandB,d);return h});
const lagoon=land((x,z,c)=>{const n=fbm(x*.045+9,z*.045+4),h=(n-.57)*24;c.copy(reef).lerp(beach,T.MathUtils.smoothstep(h,-1.5,.2)).lerp(palm,T.MathUtils.smoothstep(h,1,2));return h});
const terrain=new T.Mesh(geo,new T.MeshStandardMaterial({vertexColors:true,flatShading:true,roughness:.95}));
const water=new T.Mesh(new T.PlaneGeometry(900,900),new T.MeshStandardMaterial({color:0x1aa6b0,roughness:.18,metalness:.25,transparent:true,opacity:.82}));
water.rotation.x=-Math.PI/2;S.add(terrain,water);

// Scroll through the reference landscapes; keep the scenery independent of site content.
const K=[
[alps,'#1b2a57','#f29a76',17,11,-30,.13],
[alps,'#2d63a8','#bcd3e6',13,9,-30,.35],
[dunes,'#4a2f6b','#ff9b54',12,5,-30,.09],
[lagoon,'#0c6fb8','#b9ecec',15,3,0,.55],
[lagoon,'#201c4a','#ff7f6e',9,6,0,.06]
];
let s=0,mx=0,my=0,last='',raf=0,prev=0,elapsed=0,ready=false;
const ca=C(0),cb=C(0),look=new T.Vector3();
function size(){R.setSize(innerWidth,innerHeight,false);cam.aspect=innerWidth/Math.max(1,innerHeight);cam.updateProjectionMatrix();}
function progress(){const total=Math.max(1,document.documentElement.scrollHeight-innerHeight);return T.MathUtils.clamp(scrollY/total,0,1)*(K.length-1);}
function schedule(){if(!raf&&!document.hidden)raf=requestAnimationFrame(frame);}
function frame(now){
  raf=0;
  if(document.hidden)return;
  // Limit background rendering to 30fps (24fps on phones); never capture input.
  const minInterval=mobile?40:30;
  if(prev&&now-prev<minInterval&&!motion.matches){schedule();return;}
  const dt=prev?Math.min((now-prev)/1000,.08):.016;prev=now;
  elapsed+=dt;
  const goal=motion.matches?0:progress();
  s+= (goal-s)*(motion.matches?1:1-Math.exp(-dt*4));
  if(Math.abs(goal-s)<.002)s=goal;
  const i=Math.min(Math.floor(s),K.length-2),a=K[i],b=K[i+1],f=T.MathUtils.smoothstep(s-i,.10,.90),L=(x,y)=>x+(y-x)*f;
  const key=a[0]===b[0]?String(K.findIndex(k=>k[0]===a[0])):i+':'+f.toFixed(2);
  if(key!==last){
    last=key;
    for(let v=0;v<N;v++)P.setY(v,L(a[0].h[v],b[0].h[v]));
    for(let v=0;v<N*3;v++)col[v]=L(a[0].c[v],b[0].c[v]);
    P.needsUpdate=geo.attributes.color.needsUpdate=true;
    geo.computeVertexNormals();
  }
  sky.top.value.copy(ca.set(a[1])).lerp(cb.set(b[1]),f);
  sky.hor.value.copy(ca.set(a[2])).lerp(cb.set(b[2]),f);
  S.fog.color.copy(sky.hor.value);
  sky.dir.value.set(-.35,L(a[6],b[6]),-1).normalize();
  const t=motion.matches?0:elapsed;
  water.position.y=L(a[5],b[5])+Math.sin(t)*.05;
  cam.position.set(Math.sin(s*1.7)*7+(motion.matches?0:mx*3),L(a[3],b[3])-(motion.matches?0:my*2),48-s*9+Math.sin(t*.2)*1.5);
  look.set(motion.matches?0:mx*-2,L(a[4],b[4]),cam.position.z-45);
  cam.lookAt(look);dome.position.copy(cam.position);
  R.render(S,cam);
  if(!ready){ready=true;cv.classList.add('is-ready');}
  if(!motion.matches)schedule();
}
addEventListener('pointermove',e=>{if(e.pointerType==='mouse'){mx=e.clientX/innerWidth-.5;my=e.clientY/innerHeight-.5;}},{passive:true});
addEventListener('resize',()=>{size();schedule();},{passive:true});
document.addEventListener('visibilitychange',()=>{if(document.hidden){cancelAnimationFrame(raf);raf=0;prev=0;}else schedule();});
if(motion.addEventListener)motion.addEventListener('change',()=>{prev=0;schedule();});
cv.addEventListener('webglcontextlost',e=>{e.preventDefault();cancelAnimationFrame(raf);raf=0;cv.classList.remove('is-ready');});
cv.addEventListener('webglcontextrestored',()=>{ready=false;last='';prev=0;schedule();});
size();schedule();
})();
