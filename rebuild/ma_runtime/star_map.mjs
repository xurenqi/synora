/* Adapted from DSH-Memory dashboard/network.js, b84d4be8c3c37127ec499c99e90ceff95529e681.
MIT License

Copyright (c) 2026 大肥鱼 (dsh-hippocampus contributors)

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

Synora modifications: same-layer candidate selection, normalized thermal palette,
explicit directed trace overlay, low-power mode and browser fallbacks.
*/
/* Read-only association projection. No memory writes, external libraries or requests. */
(() => {
  'use strict'
  const TAU = Math.PI * 2
  const RING_GAIN = [1, .55, .3, .16]
  const clamp = (v, a, b) => Math.max(a, Math.min(b, v))
  const number = v => Number.isFinite(Number(v)) ? Number(v) : 0
  const stable = (a, b) => String(a).localeCompare(String(b), 'en')
  const PROFILES = [{ maxDepth:3,fanout:6,maxNodes:90 },{ maxDepth:4,fanout:10,maxNodes:180 },{ maxDepth:5,fanout:14,maxNodes:360 },{ maxDepth:6,fanout:18,maxNodes:600 }]
  const gainAt = level => RING_GAIN[level] ?? .16 * Math.pow(.55, level-3)
  const radiusAt = level => [0,.34,.64,.91][level] ?? .91+(level-3)*.27
  const edgeKey = e => JSON.stringify([String(e.source),String(e.target)].sort(stable))
  const directedKey = e => JSON.stringify([String(e.source),String(e.target)])
  function wordKey(word) {
    let a=2166136261,b=2246822507
    for(const char of String(word)){const c=char.codePointAt(0);a=Math.imul(a^c,16777619);b=Math.imul(b^c,3266489909)}
    return 'local-'+(a>>>0).toString(16).padStart(8,'0')+(b>>>0).toString(16).padStart(8,'0')
  }
  function diffGraph(before,after) {
    const oldNodes=new Set((before?.nodes||[]).map(n=>String(n.id))),newNodes=new Set((after?.nodes||[]).map(n=>String(n.id)))
    const oldEdges=new Map((before?.edges||[]).map(e=>[edgeKey(e),number(e.weight)])),newEdges=new Map((after?.edges||[]).map(e=>[edgeKey(e),number(e.weight)]))
    return { addedNodes:[...newNodes].filter(id=>!oldNodes.has(id)),removedNodes:[...oldNodes].filter(id=>!newNodes.has(id)),
      addedEdges:[...newEdges.keys()].filter(id=>!oldEdges.has(id)),removedEdges:[...oldEdges.keys()].filter(id=>!newEdges.has(id)),
      changedEdges:[...newEdges.keys()].filter(id=>oldEdges.has(id)&&oldEdges.get(id)!==newEdges.get(id)) }
  }
  // Display weight is normalized by the caller; never infer facts from a visual link.
  const PALETTE = [[84,142,233],[88,199,213],[169,155,207],[237,190,114],[239,128,100]]
  function thermal(weight) {
    const x=clamp(number(weight),0,1)*4, i=Math.min(3,Math.floor(x)), t=x-i
    return 'rgb('+PALETTE[i].map((v,k)=>Math.round(v+(PALETTE[i+1][k]-v)*t)).join(',')+')'
  }
  const GOLDEN_ANGLE = Math.PI * (3 - Math.sqrt(5))
  const normalize = p => { const length = Math.hypot(p.x, p.y, p.z) || 1; return { x: p.x / length, y: p.y / length, z: p.z / length } }
  const cross = (a, b) => ({ x: a.y * b.z - a.z * b.y, y: a.z * b.x - a.x * b.z, z: a.x * b.y - a.y * b.x })
  function rotatePoint(p, yaw, pitch) {
    const cy = Math.cos(yaw), sy = Math.sin(yaw), cp = Math.cos(pitch), sp = Math.sin(pitch)
    const x = p.x * cy + p.z * sy, z = -p.x * sy + p.z * cy
    return { x, y: p.y * cp - z * sp, z: p.y * sp + z * cp }
  }

  // Screen-space virtual trackball, unit quaternion orientation.
  const qUnit=q=>{const n=Math.hypot(...q);return n>1e-12&&Number.isFinite(n)?q.map(v=>v/n):[1,0,0,0]}
  const qMul=(a,b)=>[a[0]*b[0]-a[1]*b[1]-a[2]*b[2]-a[3]*b[3],a[0]*b[1]+a[1]*b[0]+a[2]*b[3]-a[3]*b[2],a[0]*b[2]-a[1]*b[3]+a[2]*b[0]+a[3]*b[1],a[0]*b[3]+a[1]*b[2]-a[2]*b[1]+a[3]*b[0]]
  const qAxis=(x,y,z,a)=>[Math.cos(a/2),x*Math.sin(a/2),y*Math.sin(a/2),z*Math.sin(a/2)]
  const defaultOrientation=()=>qUnit(qMul(qAxis(1,0,0,.24),qAxis(0,1,0,-.4)))
  function qPoint(p,q){
    const v={x:q[1],y:q[2],z:q[3]},t=cross(v,p),u=cross(v,t)
    return {x:p.x+2*(q[0]*t.x+u.x),y:p.y+2*(q[0]*t.y+u.y),z:p.z+2*(q[0]*t.z+u.z)}
  }
  function ballPoint(p,cx,cy,r){
    const x=(p.x-cx)/r,y=(p.y-cy)/r,d=Math.hypot(x,y)
    // Hyperbolic skirt remains responsive outside the virtual sphere.
    return normalize({x,y,z:d<Math.SQRT1_2?Math.sqrt(1-d*d):.5/Math.max(d,1e-9)})
  }
  function ballDelta(a,b){
    const dot=clamp(a.x*b.x+a.y*b.y+a.z*b.z,-1,1),v=cross(a,b)
    if(dot<-.999999){const u=normalize(cross(a,Math.abs(a.x)<.8?{x:1,y:0,z:0}:{x:0,y:1,z:0}));return [0,u.x,u.y,u.z]}
    return qUnit([1+dot,v.x,v.y,v.z])
  }
  // Visual-only visibility: loading glow, actual simulated light and manual
  // rotation wake. Dormant nodes reach zero without changing field state.
  function starVisibility(light,age,wake){
    const opening=.52*(1-smooth01(number(age)/12))
    const active=clamp(Math.sqrt(Math.max(0,number(light)-.003))*1.85,0,1)
    return clamp(Math.max(opening,active,number(wake)*.20),0,1)
  }
  function wakeVisibility(age){return 1-smooth01(Math.max(0,number(age)) / 1.8)}

  function cleanGraph(nodes, edges) {
    const byId = new Map()
    for (const n of nodes || []) if (n?.id != null && !byId.has(String(n.id))) {
      byId.set(String(n.id), { ...n, id: String(n.id), weight: Math.max(0, number(n.weight)), memoryIds: [...(n.memoryIds || [])] })
    }
    const pairs = new Map()
    for (const e of edges || []) {
      const a = String(e.source), b = String(e.target), weight = number(e.weight)
      if (a === b || !byId.has(a) || !byId.has(b) || weight <= 0) continue
      const [source, target] = [a, b].sort(stable), key = JSON.stringify([source, target])
      const prev=pairs.get(key)||{source,target,weight:0,directions:[]}
      if(e.kind==='type_feedback'){
        prev.typeFeedback=true
        if(e.signed_bonus>0)prev.positiveType=true
        if(e.signed_bonus<0)prev.negativeType=true
      }else if(e.kind==='type_word_observation')prev.typeWord=true
      prev.weight=Math.max(prev.weight,weight)
      if(e.directed===true)prev.directions.push({source:a,target:b,weight,raw_weight:number(e.raw_weight)})
      pairs.set(key,prev)
    }
    const links = [...pairs.values()], adj = new Map([...byId.keys()].map(id => [id, []]))
    for (const e of links) { adj.get(e.source).push({ id: e.target, weight: e.weight }); adj.get(e.target).push({ id: e.source, weight: e.weight }) }
    for (const row of adj.values()) row.sort((a, b) => b.weight - a.weight || stable(a.id, b.id))
    return { byId, links, adj }
  }

  function chooseCore(graph, memories) {
    const represented = new Set([...graph.byId.values()].flatMap(n => n.memoryIds))
    const rank = m => (m.pinned ? 4 : 0) + clamp(number(m.importance), 0, 100) / 50
      + Math.min(1.5, Math.log1p(Math.max(0, number(m.stability))) / 6) + (m.semantic ? .35 : 0) + (m.archived ? 0 : .5)
    const memory = (memories || []).filter(m => represented.has(m.id)).slice().sort((a, b) => rank(b) - rank(a) || stable(a.id, b.id))[0]
    let candidates = [...graph.byId.values()].filter(n => !memory || n.memoryIds.includes(memory.id))
    const concrete = candidates.filter(n => n.kind !== 'cat')
    if (concrete.length) candidates = concrete
    const score = n => (graph.adj.get(n.id).reduce((s, e) => s + e.weight, 0) + 1) / Math.sqrt(1 + n.weight)
    candidates.sort((a, b) => score(b) - score(a) || stable(a.id, b.id))
    return { id: candidates[0]?.id || '', memoryId: memory?.id || '' }
  }

  function buildModel(nodes, edges, memories = [], rootId = '', options = {}) {
    const graph = cleanGraph(nodes, edges), core = chooseCore(graph, memories)
    const maxDepth=clamp(Math.floor(number(options.maxDepth)||3),1,6),fanout=clamp(Math.floor(number(options.fanout)||6),1,18),maxNodes=clamp(Math.floor(number(options.maxNodes)||90),1,600)
    const root = graph.byId.has(rootId) ? rootId : core.id
    if (!root) return { rootId: '', defaultRootId: '', coreMemoryId: '', nodes: [], edges: [], omitted: 0, counts: Array(maxDepth+1).fill(0),maxDepth,fanout,maxNodes }
    const found = new Map([[root, { id: root, level: 0, score: 1, parent: null, branch: root }]])
    let frontier = [root]
    // Minimum reachable hop is the displayed layer. Within a layer, retain the
    // strongest parent path. Defaults use six outgoing edges and the engine's
    // three-layer gains; expanded profiles are read-only visual exploration.
    for (let level = 1; level <= maxDepth && frontier.length; level++) {
      const candidates = new Map()
      for (const id of frontier) {
        const here = found.get(id)
        for (const edge of graph.adj.get(id).slice(0, fanout)) {
          if (found.has(edge.id)) continue
          const score = here.score * gainAt(level) * (.45 + .55 * clamp(edge.weight,0,1))
          const old = candidates.get(edge.id)
          if (!old || score > old.score || (score === old.score && stable(id,old.parent)<0)) {
            candidates.set(edge.id, {id:edge.id,level,score,parent:id,branch:level===1?edge.id:here.branch})
          }
        }
      }
      const next = [...candidates.values()].sort((a,b)=>b.score-a.score||stable(a.id,b.id)).slice(0,Math.max(0,maxNodes-found.size))
      for (const n of next) found.set(n.id,n)
      frontier = next.map(n=>n.id)
    }
    const children = new Map([...found.keys()].map(id => [id, []]))
    for (const n of found.values()) if (n.parent) children.get(n.parent).push(n.id)
    for (const row of children.values()) row.sort((a, b) => found.get(b).score - found.get(a).score || stable(a, b))
    const previous=options.previousModel?.rootId===root?new Map(options.previousModel.nodes.map(n=>[n.id,n])):new Map()
    // Distribute the first branches over a sphere, then grow every branch in a
    // cone around its parent direction. This is a volume, not a tilted 2D disc.
    const assign = id => {
      const n = found.get(id), row = children.get(id)
      const kept=[]
      for(const kid of row){
        const child=found.get(kid),old=previous.get(kid),oldParent=previous.get(id)
        const parentStable=n.level===0||oldParent&&Math.hypot(n.direction.x-oldParent.direction.x,n.direction.y-oldParent.direction.y,n.direction.z-oldParent.direction.z)<1e-8
        if(old?.direction&&old.parent===id&&old.level===child.level&&parentStable){child.direction={...old.direction};kept.push(child.direction)}
      }
      row.forEach((kid, i) => {
        const child = found.get(kid)
        if(child.direction){assign(kid);return}
        if(previous.size&&kept.length){
          const candidates=Array.from({length:48},(_,j)=>{
            if(n.level===0){const y=1-2*(j+.5)/48,r=Math.sqrt(1-y*y),a=j*GOLDEN_ANGLE+.6;return{x:Math.cos(a)*r,y,z:Math.sin(a)*r}}
            const d=n.direction,u=normalize(cross(d,Math.abs(d.y)>.85?{x:1,y:0,z:0}:{x:0,y:1,z:0})),v=cross(d,u)
            const s=(child.level===2?.58:.38)*Math.sqrt((j+.6)/48),a=j*GOLDEN_ANGLE+child.level*.9
            return normalize({x:d.x*Math.cos(s)+(u.x*Math.cos(a)+v.x*Math.sin(a))*Math.sin(s),y:d.y*Math.cos(s)+(u.y*Math.cos(a)+v.y*Math.sin(a))*Math.sin(s),z:d.z*Math.cos(s)+(u.z*Math.cos(a)+v.z*Math.sin(a))*Math.sin(s)})
          })
          const room=d=>Math.min(...kept.map(k=>Math.hypot(d.x-k.x,d.y-k.y,d.z-k.z)))
          candidates.sort((a,b)=>room(b)-room(a));child.direction=candidates[0]
        } else if (n.level === 0) {
          const y = 1 - 2 * (i + .5) / row.length, ring = Math.sqrt(1 - y * y), azimuth = i * GOLDEN_ANGLE + .6
          child.direction = { x: Math.cos(azimuth) * ring, y, z: Math.sin(azimuth) * ring }
        } else {
          const d = n.direction, u = normalize(cross(d, Math.abs(d.y) > .85 ? { x: 1, y: 0, z: 0 } : { x: 0, y: 1, z: 0 })), v = cross(d, u)
          const spread = (child.level === 2 ? .58 : .38) * Math.sqrt((i + .6) / row.length)
          const azimuth = i * GOLDEN_ANGLE + child.level * .9
          const c = Math.cos(spread), s = Math.sin(spread), a = Math.cos(azimuth), b = Math.sin(azimuth)
          child.direction = normalize({ x: d.x*c + (u.x*a+v.x*b)*s, y: d.y*c + (u.y*a+v.y*b)*s, z: d.z*c + (u.z*a+v.z*b)*s })
        }
        kept.push(child.direction)
        assign(kid)
      })
    }
    found.get(root).direction = { x: 0, y: 0, z: 0 }
    assign(root)
    const ceilings=[1];for(let level=1;level<=maxDepth;level++)ceilings[level]=ceilings[level-1]*gainAt(level)
    const result = [...found.values()].map(n => {
      const relative = clamp(n.score / ceilings[n.level], 0, 1)
      const radius = n.level ? radiusAt(n.level) + (1 - relative) * .07 : 0
      return { ...graph.byId.get(n.id), ...n, radius,
        position: { x: n.direction.x * radius, y: n.direction.y * radius, z: n.direction.z * radius } }
    })
    const visible = new Set(found.keys()), counts = Array(maxDepth+1).fill(0)
    for (const n of result) counts[n.level]++
    const links = graph.links.filter(e => visible.has(e.source) && visible.has(e.target)).map(e => ({ ...e,
      tree: found.get(e.source).parent === e.target || found.get(e.target).parent === e.source }))
    return { rootId: root, defaultRootId: core.id, coreMemoryId: core.memoryId, nodes: result, edges: links,
      omitted: graph.byId.size - result.length, counts,maxDepth,fanout,maxNodes }
  }


  // Bounded visual simulation only. The graph's original weights are never
  // changed, and simulated activation is never recorded as MA evidence.
  const STEP=.02, QUEUE_LIMIT=768, FANOUT=3, TRAIL_LIMIT=96
  const smooth01=x=>{x=clamp(x,0,1);return x*x*(3-2*x)}
  // Display envelope only: strong 80 ms transfers still get a visible 280 ms sweep.
  // This does not change the event arrival, energy, or firing threshold.
  function trailShape(p,time){
    const age=time-p.start,duration=p.duration,tail=.85
    if(age<=0||age>=duration+tail)return {front:0,alpha:0}
    const front=smooth01(age/duration)
    const alpha=smooth01(age/.16)*(1-smooth01((age-duration)/tail))*(.25+.7*Math.sqrt(p.energy))
    return {front,alpha}
  }
  class PulseField {
    constructor(nodes=[],edges=[],rng=Math.random) {
      this.rng=rng;this.time=0;this.carry=0;this.nextSeed=0;this.queue=[];this.trails=[];this.global=0
      this.nodes=[];this.ids=new Map();this.groups=new Map()
      for(const n of nodes.slice(0,600)){
        const id=String(n.id);if(this.ids.has(id))continue
        const group=String(n.group_id??n.branch??id)
        const v={id,group,energy:0,light:0,after:0,fatigue:0,ready:0,links:new Map()}
        this.ids.set(id,this.nodes.length);this.nodes.push(v)
        if(!this.groups.has(group))this.groups.set(group,{size:0,pressure:0,fired:0})
        this.groups.get(group).size++
      }
      const link=(from,to,w)=>{
        const i=this.ids.get(String(from)),j=this.ids.get(String(to))
        if(i===undefined||j===undefined||i===j||!Number.isFinite(w)||w<=0)return
        const row=this.nodes[i].links;row.set(j,Math.max(row.get(j)||0,clamp(w,0,1)))
      }
      for(const e of edges.slice(0,2400)){
        if(e.directed===true)link(e.source,e.target,e.weight)
        else{link(e.source,e.target,e.weight);link(e.target,e.source,e.weight)}
      }
      for(const n of this.nodes)n.links=[...n.links].sort((a,b)=>b[1]-a[1]).slice(0,8)
      this.fired=0;this.sent=0;this.dropped=0;this.peakQueue=0
    }
    inject(id,amount){
      const n=this.nodes[this.ids.get(String(id))]
      if(n&&Number.isFinite(amount)&&amount>0)n.energy=clamp(n.energy+amount,0,1)
    }
    brightness(id){return this.nodes[this.ids.get(String(id))]?.light||0}
    seed(){
      const size=this.nodes.length;if(!size)return
      const count=Math.min(size,Math.max(1,Math.min(3,Math.ceil(size/80))))
      const chosen=new Set()
      for(let k=0;k<count;k++){
        let i=Math.floor(clamp(number(this.rng()),0,.999999)*size)
        while(chosen.has(i))i=(i+1)%size
        chosen.add(i);this.inject(this.nodes[i].id,.65+.28*clamp(number(this.rng()),0,1))
      }
      this.nextSeed=this.time+.55+1.0*clamp(number(this.rng()),0,1)
    }
    advance(seconds,randomInput=true){
      // Clamp wall-clock catch-up; no replay after a hidden tab or stall.
      if(!Number.isFinite(seconds)||seconds<=0)return
      this.carry+=Math.min(seconds,.12)
      while(this.carry+1e-10>=STEP){this.carry=Math.max(0,this.carry-STEP);this.step(randomInput)}
    }
    step(randomInput){
      this.time+=STEP
      this.trails=this.trails.filter(p=>this.time-p.start<p.duration+.85)
      const size=this.nodes.length;if(!size)return
      const decay=Math.pow(2,-STEP/2),recover=Math.exp(-STEP/1.8)
      for(const n of this.nodes){n.energy*=decay;n.after*=Math.pow(2,-STEP/1.6);n.fatigue*=recover}
      this.global*=Math.exp(-STEP/.8)
      for(const g of this.groups.values()){g.pressure*=recover;g.fired=0}
      const pending=[]
      for(const p of this.queue){
        if(p.at<=this.time+1e-9)this.nodes[p.to].energy=Math.min(1,this.nodes[p.to].energy+p.energy)
        else pending.push(p)
      }
      this.queue=pending
      if(randomInput&&this.time>=this.nextSeed)this.seed()
      const eligible=[]
      for(let i=0;i<size;i++){
        const n=this.nodes[i],g=this.groups.get(n.group)
        // Competing groups raise the threshold; activity in a node's own
        // group is not treated as a negative semantic relation.
        const other=Math.max(0,this.global-g.pressure*g.size/size)
        const threshold=.25+n.fatigue+.35*this.global+.22*other
        if(n.energy>=threshold&&n.ready<=this.time)eligible.push([i,n.energy-threshold])
      }
      eligible.sort((a,b)=>b[1]-a[1]||a[0]-b[0])
      const cap=Math.max(1,Math.ceil(size*.045))
      let fires=0
      for(const [i] of eligible.slice(0,cap)){
        const n=this.nodes[i],g=this.groups.get(n.group),release=n.energy
        n.energy=0;n.ready=this.time+.25;n.after=Math.min(1,n.after+.55+.45*release)
        n.fatigue=Math.min(.48,n.fatigue+.12);g.fired++;fires++;this.fired++
        // Only positive finite weights. Total outgoing energy <= .78*release.
        // A dominant link gets a larger share; weak edges incur extra loss.
        const links=n.links.filter(([j,w])=>w>=.16&&this.nodes[j].ready<=this.time)
        const selected=links.slice(0,FANOUT),total=selected.reduce((a,e)=>a+e[1],0)
        for(const [j,w] of selected){
          const energy=.78*release*w/total*(.35+.65*w)
          if(energy<.025)continue
          if(this.queue.length>=QUEUE_LIMIT){this.dropped++;continue}
          const delay=(.08+.62*(1-w))*(.85+.30*clamp(number(this.rng()),0,1))
          const transfer=clamp(delay,.08,.7)
          this.queue.push({to:j,energy,at:this.time+transfer});this.sent++
          // Bounded visual records of actual *simulated* transfers only.
          if(this.trails.length<TRAIL_LIMIT)this.trails.push({from:n.id,to:this.nodes[j].id,start:this.time,duration:Math.max(.28,transfer),energy})
        }
      }
      this.peakQueue=Math.max(this.peakQueue,this.queue.length)
      this.global=Math.min(1,this.global+fires/Math.max(1,size*.12)*.18)
      for(const g of this.groups.values())g.pressure=Math.min(1,g.pressure+g.fired/Math.max(1,g.size*.2)*.16)
      // Smooth visual envelope separate from energy/reset. A budget limits
      // sustained dense input, without changing the underlying graph weights.
      const targets=this.nodes.map(n=>clamp(Math.max(n.after,n.energy*.75)*(1-.38*this.global),0,1))
      const budget=Math.max(.8,size*.24),sum=targets.reduce((a,b)=>a+b,0),scale=Math.min(1,budget/Math.max(.0001,sum))
      for(let i=0;i<size;i++){
        const n=this.nodes[i],target=targets[i]*scale,tau=target>n.light?.23:.75
        n.light=clamp(n.light+(target-n.light)*(1-Math.exp(-STEP/tau)),0,1)
      }
      const lightSum=this.nodes.reduce((a,n)=>a+n.light,0)
      if(lightSum>budget){const f=budget/lightSum;for(const n of this.nodes)n.light*=f}
    }
    stats(){return {nodes:this.nodes.length,fired:this.fired,sent:this.sent,dropped:this.dropped,queued:this.queue.length,peakQueue:this.peakQueue,energy:this.nodes.reduce((a,n)=>a+n.energy,0),light:this.nodes.reduce((a,n)=>a+n.light,0),global:this.global}}
  }

  class View {
    constructor(canvas, onSelect) {
      this.canvas = canvas; this.ctx = canvas.getContext('2d'); this.onSelect = onSelect
      this.rawNodes = []; this.rawEdges = []; this.memories = []; this.nodes = []; this.edges = []
      this.selected = ''; this.hover = ''; this.zoom = 1.25; this.panX=0; this.panY=0; this.pointers=new Map(); this.pinch=null; this.orientation=defaultOrientation();this.wakeAt=-Infinity;this.wakeLevel=0;this.visualOpacity=new Map()
      this.reducedMotion = typeof matchMedia==='function'?matchMedia('(prefers-reduced-motion: reduce)'):{matches:false}
      this.paused = this.reducedMotion.matches; this.dirty = true; this.lastFrame = 0; this.wave = null
      this.layoutAt = 0; this.signature = ''; this.visible = true; this.drag = null
      this.context='';this.stage=0;this.lowPower=false;this.trace=[];this.growth=null;this.lastChange=null;this.extent=1;this.fromExtent=1
      this.labelHits = [];this.simulated=false;this.field=null;this.simWall=0
      if (typeof ResizeObserver==='function') { this.resizeObserver = new ResizeObserver(() => this.resize()); this.resizeObserver.observe(canvas.parentElement) }
      else window.addEventListener('resize',()=>this.resize())
      if (typeof IntersectionObserver==='function') { this.observer = new IntersectionObserver(rows => { this.visible = !!rows[0]?.isIntersecting; this.dirty = true }); this.observer.observe(canvas) }
      const motionChange = () => { if (this.reducedMotion.matches) {this.paused=true;this.setSimulation(false)}; this.dirty=true; this.onSelect?.(this.nodes.find(n=>n.id===this.selected)||null) }
      if(this.reducedMotion.addEventListener)this.reducedMotion.addEventListener('change',motionChange)
      else if(this.reducedMotion.addListener)this.reducedMotion.addListener(motionChange)
      this.resize(); this.bind()
      const tick = now => {
        const dt = Math.min(50, now - (this.lastFrame || now))
        const active=this.simulated&&!this.reducedMotion.matches&&this.visible&&!document.hidden&&this.width&&this.height
        if(!active)this.simWall=0
        if (this.visible && this.width && this.height && !document.hidden &&
            (this.dirty || active || (!this.lowPower && (!this.paused || this.wave || this.growth || this.trace.length || (!this.reducedMotion.matches && this.nodes.length))) || now - this.layoutAt < 600 || now-this.wakeAt<2000) &&
            (this.dirty || now - this.lastFrame >= 1000/(this.lowPower?20:30))) {
          if(active&&this.field){this.field.advance(this.simWall?Math.min(.12,(now-this.simWall)/1000):0);this.simWall=now}
          if (!this.lowPower && !this.paused && !this.drag && now - (this.lastInteraction || 0) > 1600) this.orientation=qUnit(qMul(qAxis(0,1,0,dt*.00009),this.orientation))
          this.draw(now); this.dirty = false; this.lastFrame = now
        }
        this.animation = requestAnimationFrame(tick)
      }
      this.animation = requestAnimationFrame(tick)
    }
    resize() {
      const rect = this.canvas.getBoundingClientRect(), ratio = Math.min(this.lowPower?1:2, typeof devicePixelRatio==='number'?devicePixelRatio:1)
      this.width = rect.width; this.height = rect.height
      this.canvas.width = Math.round(rect.width * ratio); this.canvas.height = Math.round(rect.height * ratio)
      this.ctx.setTransform(ratio, 0, 0, ratio, 0, 0); this.dirty = true
    }
    setData(nodes, edges, memories = [], context = '') {
      if(context!==this.context){this.context=context;this.orientation=defaultOrientation();this.wakeAt=-Infinity;this.wakeLevel=0;this.zoom=1.25;this.panX=0;this.panY=0;this.signature='';this.nodes=[];this.edges=[];this.model=null;this.rawNodes=[];this.rawEdges=[];this.selected='';this.stage=0;this.lastChange=null;this.growth=null;this.wave=null;this.trace=[];this.labelHits=[]}
      const signature = JSON.stringify([nodes, edges, memories.map(m => [m.id, m.pinned, m.importance, m.stability, m.archived, m.semantic])])
      const initialized=!!this.signature,delta=diffGraph({nodes:this.rawNodes,edges:this.rawEdges},{nodes,edges})
      this.rawNodes = nodes; this.rawEdges = edges; this.memories = memories
      this.setActivation(this.trace)
      if (signature === this.signature) return
      this.signature = signature
      if(initialized&&Object.values(delta).some(v=>v.length)){
        this.lastChange={...delta,at:Date.now()}
        if(!this.reducedMotion.matches)this.growth={...delta,nodes:new Set(delta.addedNodes),edges:new Set([...delta.addedEdges,...delta.changedEdges]),start:performance.now(),duration:2400}
      }
      this.arrange(nodes.some(n => n.id === this.selected) ? this.selected : '', initialized, true)
    }
    arrange(id, animate = true, preserve = false) {
      const now = performance.now(), old = new Map(this.nodes.map(n => [n.id, this.position(n, now)]))
      this.model = buildModel(this.rawNodes, this.rawEdges, this.memories, id, {...PROFILES[this.stage],previousModel:preserve?this.model:null})
      this.selected = this.model.rootId
      this.nodes = this.model.nodes.map(n => {
        const phase = parseInt(wordKey(n.id).slice(-6),16) / 0xffffff * TAU
        return { ...n, starPhase:phase, starRate:.00066+(phase%1)*.00022,
          from: animate && !this.reducedMotion.matches ? old.get(n.id) || old.get(n.parent) || { x: 0, y: 0, z: 0 } : n.position }
      })
      this.fromExtent=this.extent;this.extent=Math.max(1,...this.nodes.map(n=>n.radius+.07));if(!animate||this.reducedMotion.matches)this.fromExtent=this.extent
      this.edges = this.model.edges; this.layoutAt = now; this.dirty = true
      if(this.simulated)this.rebuildPulseField()
      this.hover='';this.labelHits=[];document.getElementById('graphTooltip').hidden=true
      this.canvas.setAttribute('aria-label', `三维星光差序联想图，当前中心 ${this.nodes.find(n => n.id === this.selected)?.label || '暂无'}。单指自由旋转，双指或滚轮缩放，方向键旋转，点击星光或词语向三维空间扩散。`)
    }
    position(n, now) {
      const t = this.reducedMotion.matches ? 1 : clamp((now - this.layoutAt) / 520, 0, 1), ease = 1 - Math.pow(1 - t, 3)
      return { x: n.from.x + (n.position.x - n.from.x) * ease, y: n.from.y + (n.position.y - n.from.y) * ease, z: n.from.z + (n.position.z - n.from.z) * ease }
    }
    project(p) {
      const t=this.reducedMotion?.matches?1:clamp((performance.now()-(this.layoutAt||0))/520,0,1),extent=(this.fromExtent||1)+((this.extent||1)-(this.fromExtent||1))*(1-Math.pow(1-t,3))
      const rotated = qPoint({x:p.x/extent,y:p.y/extent,z:p.z/extent}, this.orientation), perspective = 3.4 / (3.4 - rotated.z)
      const scale = Math.min(this.width * .39, this.height * .37) * this.zoom
      return { x: this.width / 2 + this.panX + rotated.x * scale * perspective, y: this.height / 2 + this.panY + rotated.y * scale * perspective, depth: rotated.z, scale: perspective }
    }
    point(n, now = performance.now()) { return this.project(this.position(n, now)) }
    at(x, y) {
      const hits = this.nodes.filter(n=>!this.simulated||(this.visualOpacity.get(n.id)||0)>.06).map(n => ({ n, p: this.point(n) })).filter(({ n, p }) => Math.hypot(p.x - x, p.y - y) < (n.level === 0 ? 26 : Math.max(12,14*p.scale)))
      const dot = hits.sort((a, b) => b.p.depth - a.p.depth)[0]?.n
      if (dot) return dot
      const label = this.labelHits.find(b => x >= b.x && x <= b.x + b.w && y >= b.y && y <= b.y + b.h)
      return label && this.nodes.find(n => n.id === label.id)
    }
    select(id, reveal = false) {
      const chosen = this.rawNodes.some(n => n.id === id) ? id : this.model?.defaultRootId
      if (!chosen) return
      this.hover = ''; this.labelHits = []
      document.getElementById('graphTooltip').hidden = true
      if (chosen !== this.selected) {this.panX=0;this.panY=0;this.arrange(chosen)}
      // Clicking a node explores the graph; it does not claim a real MA activation.
      this.wave = null
      this.lastInteraction = performance.now(); this.dirty = true
      this.onSelect?.(this.nodes.find(n => n.id === this.selected) || null, reveal)
    }
    rebuildPulseField(){
      const ids=new Set(this.nodes.map(n=>n.id))
      this.field=new PulseField(this.nodes,this.rawEdges.filter(e=>ids.has(String(e.source))&&ids.has(String(e.target))))
      this.simWall=0
    }
    setSimulation(on){
      this.simulated=!!on&&!this.reducedMotion.matches
      if(this.simulated)this.rebuildPulseField();else this.field=null
      this.simWall=0;this.canvas.dataset.simulation=this.simulated?'active':'off';this.dirty=true
      return this.simulated
    }
    setLowPower(on) {this.lowPower=!!on;this.resize();this.dirty=true}
    // An explicit, directed activation trace supplied by the caller. No synthesized path.
    setActivation(trace=[]) { const ids=new Set(this.rawNodes.map(n=>String(n.id))); const links=new Set(this.rawEdges.flatMap(e=>e.directed===true?[directedKey(e)]:[directedKey(e),directedKey({source:e.target,target:e.source})])); this.trace=Array.isArray(trace)?trace.filter(t=>t&&ids.has(String(t.source))&&ids.has(String(t.target))&&links.has(directedKey(t))&&Number.isFinite(t.strength)&&t.strength>0).slice(0,600).map(t=>({source:String(t.source),target:String(t.target),strength:clamp(t.strength,0,1)})):[];this.dirty=true }
    wake(){
      const now=performance.now();if(this.reducedMotion.matches)return
      // Repeated motion holds the glow; no energy injection or extra pulses.
      this.wakeLevel=Math.min(1,this.wakeLevel*wakeVisibility((now-this.wakeAt)/1000)+.32)
      this.wakeAt=now;this.dirty=true
    }
    rotate(dx, dy = 0) {
      this.orientation=qUnit(qMul(qMul(qAxis(1,0,0,dy),qAxis(0,1,0,dx)),this.orientation))
      this.lastInteraction=performance.now();this.wake();this.dirty=true
    }
    dragRotate(a,b){
      const r=Math.max(32,Math.min(this.width,this.height)*.45),cx=this.width/2+this.panX,cy=this.height/2+this.panY
      const delta=ballDelta(ballPoint(a,cx,cy,r),ballPoint(b,cx,cy,r))
      this.orientation=qUnit(qMul(delta,this.orientation))
      this.lastInteraction=performance.now();this.wake();this.dirty=true
    }
    expand() { if(this.stage>=PROFILES.length-1)return;this.stage++;this.arrange(this.selected,true,true);this.onSelect?.(this.nodes.find(n=>n.id===this.selected)||null) }
    collapse() { this.stage=0;this.arrange(this.selected,true,true);this.onSelect?.(this.nodes.find(n=>n.id===this.selected)||null) }
    reset() { this.zoom = 1.25; this.panX=0;this.panY=0; this.orientation=defaultOrientation();this.wakeAt=-Infinity;this.wakeLevel=0;this.stage=0;this.arrange(this.model?.defaultRootId,true);this.select(this.selected) }
    togglePause() { this.paused = !this.paused; this.dirty = true; return this.paused }
    zoomAt(value, fromX=this.width/2, fromY=this.height/2, toX=fromX, toY=fromY) {
      if(![value,fromX,fromY,toX,toY].every(Number.isFinite)||!this.width||!this.height)return
      const next=clamp(value,.35,10), ratio=next/this.zoom
      this.panX=clamp(toX-this.width/2-(fromX-this.width/2-this.panX)*ratio,-this.width*next,this.width*next)
      this.panY=clamp(toY-this.height/2-(fromY-this.height/2-this.panY)*ratio,-this.height*next,this.height*next)
      this.zoom=next;this.lastInteraction=performance.now();this.dirty=true
    }
    bind() {
      const c=this.canvas, xy=e=>{const r=c.getBoundingClientRect();return{x:e.clientX-r.left,y:e.clientY-r.top}}
      const pair=()=>{const [a,b]=[...this.pointers.values()];return {x:(a.x+b.x)/2,y:(a.y+b.y)/2,d:Math.max(8,Math.hypot(a.x-b.x,a.y-b.y))}}
      c.addEventListener('pointerdown',e=>{
        if(e.button!==0||this.pointers.size>=2)return
        const p=xy(e);this.pointers.set(e.pointerId,p);c.setPointerCapture(e.pointerId);c.style.cursor='grabbing'
        this.lastInteraction=performance.now()
        if(this.pointers.size===2){this.pinch=pair();this.drag.moved=true;this.hover='';document.getElementById('graphTooltip').hidden=true;return}
        this.drag={start:p,last:p,node:this.at(p.x,p.y),moved:false,id:e.pointerId}
      })
      c.addEventListener('pointermove',e=>{
        const p=xy(e)
        if(this.pointers.has(e.pointerId)){
          this.pointers.set(e.pointerId,p)
          if(this.pointers.size===2){const next=pair(),prev=this.pinch;this.zoomAt(this.zoom*next.d/prev.d,prev.x,prev.y,next.x,next.y);this.pinch=next;return}
          const d=this.drag;if(!d||e.pointerId!==d.id)return
          if(Math.hypot(p.x-d.start.x,p.y-d.start.y)>4)d.moved=true
          if(d.moved&&(p.x!==d.last.x||p.y!==d.last.y))this.dragRotate(d.last,p)
          d.last=p;return
        }
        if(this.pointers.size||e.pointerType==='touch')return
        const n=this.at(p.x,p.y);this.hover=n?.id||'';c.style.cursor=n?'pointer':'grab'
        const tooltip=document.getElementById('graphTooltip');tooltip.hidden=!n
        if(n){tooltip.textContent=n.label+' · 点击查看关联';tooltip.style.left=clamp(p.x+12,4,Math.max(4,this.width-180))+'px';tooltip.style.top=Math.max(0,p.y-32)+'px'}
        this.dirty=true
      })
      const end=(e,cancelled=false)=>{
        if(!this.pointers.has(e.pointerId))return
        const wasPinch=this.pointers.size===2,d=this.drag
        this.pointers.delete(e.pointerId);this.pinch=null
        if(this.pointers.size){const [id,p]=this.pointers.entries().next().value;this.drag={id,start:p,last:p,node:null,moved:true}}
        else{this.drag=null;c.style.cursor='grab';if(!cancelled&&!wasPinch&&d&&!d.moved&&d.node)this.select(d.node.id,true)}
        if(c.hasPointerCapture(e.pointerId))c.releasePointerCapture(e.pointerId)
      }
      c.addEventListener('pointerup',e=>end(e));c.addEventListener('pointercancel',e=>end(e,true))
      c.addEventListener('lostpointercapture',e=>end(e,true))
      c.addEventListener('pointerleave',()=>{document.getElementById('graphTooltip').hidden=true;this.hover='';this.dirty=true})
      c.addEventListener('wheel',e=>{e.preventDefault();const p=xy(e);this.zoomAt(this.zoom*Math.exp(-e.deltaY*.001),p.x,p.y)},{passive:false})
      c.addEventListener('keydown',e=>{
        const actions={ArrowLeft:()=>this.rotate(-.16),ArrowRight:()=>this.rotate(.16),ArrowUp:()=>this.rotate(0,-.12),ArrowDown:()=>this.rotate(0,.12),r:()=>this.reset(),'+':()=>this.zoomAt(this.zoom*1.2),'-':()=>this.zoomAt(this.zoom/1.2)}
        if(actions[e.key]){e.preventDefault();actions[e.key]();this.dirty=true}
      })
    }
    sphere(radius, alpha, pulse = false, offset = { x: 0, y: 0, z: 0 }) {
      const ctx = this.ctx, curves = [], steps = 64
      const latitude = pulse ? [0] : [-.55, 0, .55]
      for (const y of latitude) {
        const ring = Math.sqrt(1-y*y)
        curves.push(Array.from({ length: steps + 1 }, (_, i) => { const a = i / steps * TAU; return { x: Math.cos(a)*ring*radius, y: y*radius, z: Math.sin(a)*ring*radius } }))
      }
      for (const azimuth of [0, Math.PI/3, Math.PI*2/3]) curves.push(Array.from({ length: steps + 1 }, (_, i) => {
        const a = i / steps * TAU
        return { x: Math.cos(a)*Math.cos(azimuth)*radius, y: Math.sin(a)*radius, z: Math.cos(a)*Math.sin(azimuth)*radius }
      }))
      for (const curve of curves) {
        const projected = curve.map(p => this.project({ x: p.x+offset.x, y: p.y+offset.y, z: p.z+offset.z }))
        for (const front of [false, true]) {
          ctx.beginPath()
          for (let i=1; i<projected.length; i++) {
            const a=projected[i-1], b=projected[i]
            if (((a.depth+b.depth) >= 0) !== front) continue
            ctx.moveTo(a.x,a.y);ctx.lineTo(b.x,b.y)
          }
          ctx.globalAlpha = alpha * (front ? 1 : .27)
          ctx.strokeStyle = pulse ? '#cf8056' : '#c6a277';ctx.lineWidth = pulse ? 1.35 : .8;ctx.stroke()
        }
      }
      ctx.globalAlpha = 1
    }
    draw(now) {
      const ctx = this.ctx, w = this.width, h = this.height, sim=this.simulated&&this.field
      ctx.clearRect(0, 0, w, h)
      if(sim){ctx.fillStyle='#101525';ctx.fillRect(0,0,w,h)}
      this.labelHits = []
      this.canvas.dataset.nodeCount=String(this.nodes.length);this.canvas.dataset.edgeCount=String(this.edges.length)
      this.canvas.dataset.nodeStyle='soft-starlight';this.canvas.dataset.twinkle=this.reducedMotion.matches?'reduced':'gentle'
      if (!this.nodes.length) {this.wave=null;this.growth=null;this.canvas.dataset.center='';this.canvas.dataset.wave='idle';this.canvas.dataset.growth='idle';return}
      const waveAge = this.wave ? now - this.wave.start : -1
      if (this.wave && waveAge > this.wave.duration) this.wave = null
      const growthAge=this.growth?now-this.growth.start:0
      if(this.growth&&growthAge>this.growth.duration)this.growth=null
      const growthPulse=this.growth?1-growthAge/this.growth.duration:0
      const points = new Map(this.nodes.map(n => [n.id, this.point(n, now)])), byId = new Map(this.nodes.map(n => [n.id, n]))
      const color = (level,kind) => kind==='dialogue_type'?'#b394ee':kind==='type_word'?'#d7aa61':(sim?['#e0caff','#b9dcff','#cec0ff','#abc9ff']:['#c99249', '#d89a73', '#b7a271', '#ae9cbe'])[Math.min(3,level)]
      const wake=Number.isFinite(this.wakeAt)?this.wakeLevel*wakeVisibility((now-this.wakeAt)/1000):0
      this.visualOpacity=new Map(this.nodes.map(n=>[n.id,sim?starVisibility(sim.brightness(n.id),sim.time,wake):1]))
      const rest=sim?(.085*(1-smooth01(sim.time/12))+.075*wake):0
      this.canvas.dataset.wake=wake.toFixed(3)
      for (const edge of this.edges) {
        const a = points.get(edge.source), b = points.get(edge.target), na = byId.get(edge.source), nb = byId.get(edge.target)
        const level = Math.max(na.level, nb.level), hovered = edge.source === this.hover || edge.target === this.hover
        const growing=this.growth?.edges.has(edgeKey(edge))
        const edgeDepth = clamp(.8 + (a.depth+b.depth)*.27,.3,1.2)
        const baseAlpha=level<4?[1,.42,.27,.17][level]:.17*Math.pow(.78,level-3),strength=Math.min(1,.45+edge.weight/4)
        ctx.globalAlpha = hovered ? .76 : growing ? .2+growthPulse*.6 : (edge.tree ? Math.max(.28,baseAlpha) : .13) * edgeDepth * strength
        if(sim)ctx.globalAlpha=hovered?.26:rest
        ctx.beginPath(); ctx.moveTo(a.x, a.y); ctx.lineTo(b.x, b.y); ctx.strokeStyle = edge.negativeType&&edge.positiveType?'#a78bfa':edge.negativeType?'#df707f':edge.positiveType?'#48a9a6':edge.typeWord?'#9ca3af':sim?'#a6a0e9':thermal(edge.weight); ctx.lineWidth = (edge.tree?0.85:0.55)+2.1*clamp(edge.weight,0,1); if(edge.negativeType)ctx.setLineDash([4,4]);ctx.stroke();if(edge.negativeType)ctx.setLineDash([])
        if (!sim && edge.tree && this.wave && !this.reducedMotion.matches) {
          const child = na.parent === nb.id ? na : nb, parent = child === na ? nb : na
          const t = (waveAge - 300 - (child.level - 1) * 500) / 560
          if (t >= 0 && t <= 1) {
            const p = points.get(parent.id), q = points.get(child.id)
            const x=p.x+(q.x-p.x)*t,y=p.y+(q.y-p.y)*t,r=4.5
            const glow=ctx.createRadialGradient(x,y,0,x,y,r)
            glow.addColorStop(0,'#fff9e2');glow.addColorStop(.24,'#d9b478ad');glow.addColorStop(1,'#d9b47800')
            ctx.globalAlpha=.8/child.level;ctx.fillStyle=glow;ctx.fillRect(x-r,y-r,r*2,r*2)
          }
        }
      }
      // Light travels from the emitting node along a displayed edge. Keep the
      // network's resting lines faint; never brighten a whole edge from the
      // endpoint brightness alone. No additional activation is generated.
      if(sim){
        const displayed=new Set(this.edges.map(edgeKey))
        for(const trail of sim.trails){
          if(!displayed.has(edgeKey({source:trail.from,target:trail.to})))continue
          const a=points.get(trail.from),b=points.get(trail.to)
          if(!a||!b)continue
          const {front,alpha}=trailShape(trail,sim.time)
          if(alpha<=.005||front<=0)continue
          const x=a.x+(b.x-a.x)*front,y=a.y+(b.y-a.y)*front
          if(Math.hypot(x-a.x,y-a.y)<.4)continue
          const glow=ctx.createLinearGradient(a.x,a.y,x,y)
          glow.addColorStop(0,'rgba(166,145,236,.28)')
          glow.addColorStop(.65,'rgba(189,169,255,.82)')
          glow.addColorStop(.9,'rgba(226,211,255,.95)')
          glow.addColorStop(1,'rgba(189,169,255,.18)')
          ctx.globalAlpha=alpha*.95;ctx.strokeStyle=glow;ctx.lineWidth=this.lowPower?1.6:2.3
          ctx.beginPath();ctx.moveTo(a.x,a.y);ctx.lineTo(x,y);ctx.stroke()
        }
      }
      // Direction markers are drawn only for the explicitly supplied trace.
      for(const t of this.trace) {
        const a=points.get(t.source),b=points.get(t.target);if(!a||!b)continue
        const dx=b.x-a.x,dy=b.y-a.y,len=Math.hypot(dx,dy);if(len<1)continue
        const u=this.lowPower||this.reducedMotion.matches ? .72 : .15+.7*((now%1800)/1800)
        const x=a.x+dx*u,y=a.y+dy*u,k=4+3*t.strength
        ctx.globalAlpha=.45+.5*t.strength;ctx.strokeStyle='#fff1c9';ctx.lineWidth=1+t.strength
        ctx.beginPath();ctx.moveTo(a.x,a.y);ctx.lineTo(b.x,b.y);ctx.stroke()
        ctx.fillStyle='#fff1c9';ctx.beginPath();ctx.moveTo(x+dx/len*k,y+dy/len*k);ctx.lineTo(x-dx/len*k-dy/len*k*.6,y-dy/len*k+dx/len*k*.6);ctx.lineTo(x-dx/len*k+dy/len*k*.6,y-dy/len*k-dx/len*k*.6);ctx.closePath();ctx.fill()
      }
      ctx.globalAlpha = 1
      const ordered = [...this.nodes].sort((a, b) => points.get(a.id).depth - points.get(b.id).depth)
      for (const n of ordered) {
        const p = points.get(n.id), isCore = n.level === 0, isHover = n.id === this.hover
        const born=!!this.growth?.nodes.has(n.id),pulse=Math.max(born?growthPulse:0,this.wave ? Math.max(0,1-Math.abs(waveAge-(n.level*500+400))/400) : 0)
        const shimmer=this.reducedMotion.matches?.3:Math.pow((1+Math.sin(now*n.starRate+n.starPhase))/2,6)
        const light=sim?sim.brightness(n.id):this.lowPower?0:Math.max(shimmer*.7,pulse,isHover?.75:0)
        const r=(isCore?5.4:Math.max(1.9,3.4-n.level*.22)+Math.min(.55,Math.sqrt(n.weight)*.06))*p.scale*(1+light*.08)
        const opacity=(isCore?1:n.level<4?[1,.96,.83,.68][n.level]:Math.max(.3,.68*Math.pow(.83,n.level-3))) * clamp(.82+p.depth*.28,.5,1) * (born?clamp(growthAge/450,.08,1):1)
        ctx.save();ctx.translate(p.x,p.y)
        if(sim){
          const visible=isHover?Math.max(.65,this.visualOpacity.get(n.id)):this.visualOpacity.get(n.id)
          if(visible<=.001){ctx.restore();continue}
          const halo=r*(2.4+visible*4.8)
          if(visible>.015){
            if(this.lowPower){ctx.globalAlpha=visible*.22;ctx.fillStyle=color(n.level,n.kind);ctx.beginPath();ctx.arc(0,0,halo*.72,0,TAU);ctx.fill()}
            else{const glow=ctx.createRadialGradient(0,0,0,0,0,halo);glow.addColorStop(0,color(n.level,n.kind)+'af');glow.addColorStop(1,color(n.level,n.kind)+'00');ctx.globalAlpha=visible*.85;ctx.fillStyle=glow;ctx.fillRect(-halo,-halo,halo*2,halo*2)}
          }
          ctx.globalAlpha=visible;ctx.fillStyle=visible>.65?'#fff5ff':color(n.level,n.kind);ctx.beginPath();ctx.arc(0,0,r*(.85+.55*visible),0,TAU);ctx.fill();ctx.restore();continue
        }
        if(this.lowPower){ctx.globalAlpha=opacity;ctx.fillStyle=color(n.level,n.kind);ctx.beginPath();ctx.arc(0,0,r,0,TAU);ctx.fill();ctx.restore();continue}
        // A tiny light source with feathered bloom, not an outlined star symbol.
        const halo=r*(isCore?5.5:4)+light*5
        const glow=ctx.createRadialGradient(0,0,0,0,0,halo)
        glow.addColorStop(0,color(n.level,n.kind)+'65');glow.addColorStop(.25,color(n.level,n.kind)+'29');glow.addColorStop(.65,color(n.level,n.kind)+'09');glow.addColorStop(1,color(n.level,n.kind)+'00')
        ctx.globalAlpha=opacity*(.6+light*.35);ctx.fillStyle=glow;ctx.fillRect(-halo,-halo,halo*2,halo*2)
        // Faint diffraction light only becomes noticeable at the twinkle peak.
        ctx.save();ctx.rotate(Math.sin(n.starPhase)*.12)
        const rayLength=r*(isCore?3.5:2.7)+light*5
        const ray=ctx.createLinearGradient(-rayLength,0,rayLength,0)
        ray.addColorStop(0,color(n.level,n.kind)+'00');ray.addColorStop(.38,color(n.level,n.kind)+'38');ray.addColorStop(.5,'#fff7d9');ray.addColorStop(.62,color(n.level,n.kind)+'38');ray.addColorStop(1,color(n.level,n.kind)+'00')
        ctx.strokeStyle=ray;ctx.lineWidth=isCore?1:.65;ctx.shadowColor=color(n.level,n.kind);ctx.shadowBlur=4
        ctx.globalAlpha=opacity*((isCore?.14:.025)+light*.25)
        for(let axis=0;axis<2;axis++){ctx.beginPath();ctx.moveTo(-rayLength,0);ctx.lineTo(rayLength,0);ctx.stroke();ctx.rotate(Math.PI/2)}
        ctx.restore()
        const point=ctx.createRadialGradient(0,0,0,0,0,r*1.7)
        point.addColorStop(0,'#fffefa');point.addColorStop(.1,'#fff9e6');point.addColorStop(.27,color(n.level,n.kind)+'d5');point.addColorStop(.46,color(n.level,n.kind)+'70');point.addColorStop(.73,color(n.level,n.kind)+'18');point.addColorStop(1,color(n.level,n.kind)+'00')
        ctx.globalAlpha=opacity*(.86+light*.14);ctx.fillStyle=point;ctx.fillRect(-r*1.7,-r*1.7,r*3.4,r*3.4)
        ctx.restore()
      }
      ctx.globalAlpha = 1
      // Place important labels first; hide colliding secondary labels, never the selected label.
      const boxes = [], labels = [...this.nodes].sort((a, b) => (b.id === this.hover) - (a.id === this.hover) || a.level - b.level || b.score - a.score)
      for (const n of labels) {
        const p = points.get(n.id), core = n.level === 0, hover = n.id === this.hover
        const labelOpacity=sim?(hover?1:this.visualOpacity.get(n.id)||0):1
        if(labelOpacity<.08)continue
        const text = n.label.length > 11 ? n.label.slice(0, 10) + '…' : n.label
        ctx.font = `${core || hover ? '600' : '400'} ${core ? 16 : 12}px "Microsoft YaHei",sans-serif`
        const width = ctx.measureText(text).width + 14, y = p.y + (core ? 31 : 20), box = { x: p.x - width / 2, y: y - 13, w: width, h: 21 }
        if (!core && !hover && (boxes.some(b => box.x < b.x + b.w + 3 && box.x + box.w + 3 > b.x && box.y < b.y + b.h + 2 && box.y + box.h + 2 > b.y) || box.x < 3 || box.x + box.w > w - 3 || box.y + box.h > h - 8)) continue
        boxes.push(box); this.labelHits.push({ ...box, id: n.id }); ctx.globalAlpha=labelOpacity;ctx.fillStyle = sim ? (core?'#352c51ed':'#202638dc') : core ? '#fff3dfed' : '#fffaf1d9'; ctx.beginPath(); if(ctx.roundRect)ctx.roundRect(box.x, box.y, box.w, box.h, 7);else ctx.rect(box.x,box.y,box.w,box.h); ctx.fill()
        ctx.globalAlpha = labelOpacity*(core || hover ? 1 : clamp(.85+p.depth*.2,.58,1))
        ctx.fillStyle = sim ? (core||hover?'#eee4ff':'#aab1d1') : core ? '#9d603c' : hover ? '#975a37' : n.level >= 3 ? '#9a8c7d' : '#876d55'; ctx.textAlign = 'center'; ctx.fillText(text, p.x, y + 2)
        ctx.globalAlpha = 1
      }
      this.canvas.dataset.zoom=String(this.zoom);this.canvas.dataset.rotation = this.orientation.map(v=>v.toFixed(5)).join(',')
      this.canvas.dataset.center = this.selected
      this.canvas.dataset.wave = this.wave ? 'active' : 'idle'
      this.canvas.dataset.layout = 'spherical-3d'
      this.canvas.dataset.growth = this.growth ? 'active' : 'idle'
    }
  }
  globalThis.SynoraStarMap = { buildModel, View, PulseField, trailShape, rotatePoint, qUnit,qMul,qAxis,qPoint,ballPoint,ballDelta,starVisibility,wakeVisibility, diffGraph,wordKey,thermal,profiles:PROFILES.map(p=>({...p})),ringGain: [...RING_GAIN] }
})()
