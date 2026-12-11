// Run: node --test experiments/ma/star_map/network.test.cjs
const {test}=require('node:test');
const assert=require('node:assert/strict');
const vm=require('node:vm'),fs=require('node:fs'),path=require('node:path');
const ctx=vm.createContext({performance:{now:()=>0}});
vm.runInContext(fs.readFileSync(path.join(__dirname,'../../../rebuild/ma_runtime/star_map.mjs'),'utf8'),ctx);
const {buildModel,thermal,rotatePoint,profiles}=ctx.SynoraStarMap;
const n=id=>({id,label:id,weight:1}),e=(source,target,weight=1)=>({source,target,weight});
test('prefer strongest same-layer path when capped',()=>{
 const g=buildModel(['r','a','b','x','y'].map(n),[e('r','a'),e('r','b'),e('a','x',.0025),e('b','y')],[],'r',{maxNodes:4});
 assert(g.nodes.some(n=>n.id==='y'));assert(!g.nodes.some(n=>n.id==='x'));
});
test('palette endpoints and finite limits',()=>{
 assert.equal(thermal(0),'rgb(84,142,233)');assert.equal(thermal(1),'rgb(239,128,100)');
 assert.equal(thermal(-1),thermal(0));assert.equal(thermal(3),thermal(1));assert.equal(thermal(Infinity),thermal(0));
});
test('empty graph',()=>assert.equal(buildModel([],[]).nodes.length,0));
test('cycle and self link',()=>assert.equal(buildModel(['a','b','c'].map(n),[e('a','b'),e('b','c'),e('c','a'),e('a','a')],[],'a').edges.length,3));
const nodes=Array.from({length:801},(_,i)=>n(String(i))),edges=nodes.slice(1).map((v,i)=>e(String(Math.floor(i/8)),v.id,(i%7+1)/7));
for(const p of profiles) {
 test('bounded finite layout '+p.maxNodes,()=>{const g=buildModel(nodes,edges,[],'0',p);assert(g.nodes.length<=p.maxNodes);assert(g.nodes.every(n=>n.level<=p.maxDepth&&Object.values(n.position).every(Number.isFinite)));});
 test('unit directions '+p.maxNodes,()=>{const g=buildModel(nodes,edges,[],'0',p);assert(g.nodes.filter(n=>n.level).every(n=>Math.abs(Math.hypot(...Object.values(n.direction))-1)<1e-12));});
}
test('rotation norm',()=>assert(Math.abs(Math.hypot(...Object.values(rotatePoint({x:1,y:2,z:3},.9,1.2)))-Math.sqrt(14))<1e-12));

test('directed edges preserve metadata when visually merged',()=>{
 const g=buildModel(['a','b'].map(n),[{...e('a','b',.2),directed:true,raw_weight:.14},{...e('b','a',.8),directed:true,raw_weight:.56}],[],'a');
 assert.equal(g.edges.length,1);assert.equal(g.edges[0].weight,.8);assert.equal(g.edges[0].directions.length,2);assert(g.edges[0].directions.some(e=>e.source==='a'&&e.target==='b'&&e.raw_weight===.14));
});
test('directed activation cannot reverse a one-way edge',()=>{
 const view={rawNodes:['a','b'].map(n),rawEdges:[{...e('a','b'),directed:true}]};
 ctx.SynoraStarMap.View.prototype.setActivation.call(view,[{source:'a',target:'b',strength:.5},{source:'b',target:'a',strength:.5}]);
 assert.equal(view.trace.length,1);assert.equal(view.trace[0].source,'a');
});

const {PulseField}=ctx.SynoraStarMap;
function rng(seed=123){return ()=>{seed=(Math.imul(seed,1664525)+1013904223)>>>0;return seed/4294967296}}
const tick=(f,k,input=false)=>{for(let i=0;i<k;i++)f.step(input)};
test('pulse direction, duplicate edges and invalid weights',()=>{
 const f=new PulseField(['a','b','c'].map(n),[{...e('a','b'),directed:true},{...e('a','b',.5),directed:true},e('a','a'),e('b','c',NaN),e('c','b',-1)],rng());
 assert.equal(f.nodes[0].links.length,1);assert.equal(f.nodes[1].links.length,0);
 f.inject('a',1);tick(f,15);assert(f.brightness('b')>.1);assert.equal(f.brightness('c'),0);
 assert(f.sent===1);assert(f.queue.length===0);
});
test('strong paths arrive sooner than weak ones',()=>{
 const f=new PulseField(['a','b','c'].map(n),[e('a','b',1),e('a','c',.25)],()=>.5);
 f.inject('a',1);f.step(false);
 assert(f.queue.find(p=>p.to===1).at<f.queue.find(p=>p.to===2).at);
 assert(f.queue.reduce((a,p)=>a+p.energy,0)<=.78+1e-10);
});
test('fixed time step and hidden-tab catch-up cap',()=>{
 const a=new PulseField([n('a')],[],rng()),b=new PulseField([n('a')],[],rng());
 for(let i=0;i<100;i++)a.advance(.02);for(let i=0;i<50;i++)b.advance(.04);
 assert.equal(a.fired,b.fired);assert(Math.abs(a.brightness('a')-b.brightness('a'))<1e-9);
 const start=a.time;a.advance(1000);assert(a.time-start<.121);
});
test('empty and singleton fields stay finite',()=>{
 const a=new PulseField([],[],rng());tick(a,300,true);assert.equal(a.stats().light,0);
 const b=new PulseField([n('a')],[],rng());b.inject('a',Infinity);b.inject('a',-1);tick(b,200,true);
 assert(Number.isFinite(b.brightness('a')));
});
for(const type of ['cycle','hub','dense','isolated'])test('600 node bounded pulse field: '+type,()=>{
 const ns=Array.from({length:600},(_,i)=>({...n(String(i)),group_id:String(i%12)}));
 const es=[];
 if(type==='cycle')for(let i=0;i<600;i++)es.push(e(String(i),String((i+1)%600)));
 if(type==='hub')for(let i=1;i<600;i++)es.push(e('0',String(i)));
 if(type==='dense')for(let i=0;i<600;i++)for(let j=1;j<=4;j++)es.push(e(String(i),String((i+j)%600)));
 const f=new PulseField(ns,es,rng());
 for(let i=0;i<600;i++){if(i%20===0)for(const v of ns)f.inject(v.id,1);f.step(false);
  const stat=f.stats();assert(stat.queued<=768);assert(stat.light<=144+1e-8);assert(stat.global>=0&&stat.global<=1);
  assert(f.nodes.every(v=>Number.isFinite(v.energy)&&v.energy>=0&&v.energy<=1&&v.light>=0&&v.light<=1));
 }
 tick(f,2500);assert.equal(f.queue.length,0);assert(f.stats().light<.001);assert(f.stats().energy<.001);
});

test('edge sweep has continuous onset, direction and bounded afterglow',()=>{
 const {trailShape}=ctx.SynoraStarMap;
 const f=new PulseField(['a','b','c'].map(n),[{...e('a','b'),directed:true}],()=>.5);
 f.inject('a',1);f.step(false);
 assert.equal(f.trails.length,1);
 const p=f.trails[0];
 assert.equal(p.from,'a');assert.equal(p.to,'b');
 assert.equal(trailShape(p,p.start).alpha,0);
 assert(p.duration>=.28);assert(f.queue[0].at-p.start<.1);
 const first=trailShape(p,p.start+.04),mid=trailShape(p,p.start+.14),peak=trailShape(p,p.start+p.duration);
 assert(first.front>0&&first.front<mid.front&&mid.front<peak.front);
 assert(first.alpha<mid.alpha&&mid.alpha<=peak.alpha);
 assert.equal(peak.front,1);
 const tail=trailShape(p,p.start+p.duration+.4);
 assert(tail.alpha>0&&tail.alpha<peak.alpha);
 assert.equal(trailShape(p,p.start+p.duration+.86).alpha,0);
 tick(f,200,false);assert.equal(f.trails.length,0);
});
test('visual trails do not exceed the budget or change arrivals',()=>{
 const ns=Array.from({length:600},(_,i)=>n(String(i)));
 const es=ns.flatMap((v,i)=>[1,2,3,4].map(j=>e(v.id,String((i+j)%600))));
 const f=new PulseField(ns,es,rng());
 for(let i=0;i<300;i++){
  if(i%10===0)for(const v of ns)f.inject(v.id,1);
  f.step(false);
  assert(f.trails.length<=96);
  assert(f.queue.length<=768);
 }
 tick(f,2500,false);assert.equal(f.trails.length,0);
});

test('zoom anchor stays fixed and zoom bounds are finite',()=>{
 const v={width:400,height:500,zoom:1.25,panX:0,panY:0};
 const zoom=ctx.SynoraStarMap.View.prototype.zoomAt;
 zoom.call(v,2.5,250,300,260,320);
 assert.equal(v.zoom,2.5);assert.equal(v.panX,-40);assert.equal(v.panY,-30);
 zoom.call(v,100);assert.equal(v.zoom,10);
 zoom.call(v,0);assert.equal(v.zoom,.35);
 zoom.call(v,NaN);assert.equal(v.zoom,.35);
});

test('unit trackball quaternion supports full flips and roll',()=>{
 const {qUnit,qMul,qAxis,qPoint,ballPoint,ballDelta}=ctx.SynoraStarMap;
 const near=(a,b)=>assert(Math.abs(a-b)<1e-9);
 const v={x:0,y:0,z:1};
 let q=[1,0,0,0];
 for(let i=0;i<7200;i++)q=qUnit(qMul(qAxis(1,0,0,Math.PI/3600),q));
 near(Math.hypot(...q),1);near(qPoint(v,q).z,1);
 const flip=qPoint(v,qAxis(1,0,0,Math.PI));near(flip.z,-1);
 const a=ballPoint({x:150,y:100},100,100,40),b=ballPoint({x:100,y:150},100,100,40);
 const roll=ballDelta(a,b);assert(Math.abs(roll[3])>.3);
 const rotated=qPoint(a,roll);near(rotated.x,b.x);near(rotated.y,b.y);near(rotated.z,b.z);
 const opposite=ballDelta({x:1,y:0,z:0},{x:-1,y:0,z:0});
 near(qPoint({x:1,y:0,z:0},opposite).x,-1);
});
test('dormant starlight disappears and manual wake is bounded and reversible',()=>{
 const {starVisibility,wakeVisibility}=ctx.SynoraStarMap;
 assert.equal(starVisibility(0,0,0),.52);
 assert(starVisibility(0,6,0)<.52);assert.equal(starVisibility(0,12,0),0);
 assert.equal(starVisibility(.001,90,0),0);
 assert(starVisibility(.4,90,0)>.9);
 assert.equal(starVisibility(0,90,1),.2);
 assert(wakeVisibility(.9)>0&&wakeVisibility(.9)<1);
 assert.equal(wakeVisibility(1.8),0);
 const f=new PulseField([n('a')],[],rng());const before=f.stats();
 starVisibility(f.brightness('a'),100,1);
 assert.deepEqual(f.stats(),before);
});
