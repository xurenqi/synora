// Run: node --test experiments/ma/star_map/network.test.cjs
const {test}=require('node:test');
const assert=require('node:assert/strict');
const vm=require('node:vm'),fs=require('node:fs'),path=require('node:path');
const ctx=vm.createContext({});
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
