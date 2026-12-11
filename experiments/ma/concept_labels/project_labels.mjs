// Research-only graph projection. Reuse the existing persistent MA Index and
// maSignals. Original index/edges remain authoritative and untouched.
// Added nodes use the same DF and directed association statistics; no parallel
// search database, no M2 invocation or special exact-match ranking.
import fs from 'node:fs';
import {PersistentHybridMA} from '../../../rebuild/ma_runtime/persistent_ma.mjs';
import {configureMACues,maSignals} from '../../../rebuild/ma_runtime/dsh_ma.mjs';

const HALF_LIFE=30;
function add(map,key,amount,day){
 const old=map.get(key);
 const base=old?old[0]*2**(-(day-old[1])/HALF_LIFE):0;
 map.set(key,[base+amount,day]);
}
function edge(index,a,b,amount,day){
 if(!index.pairs.has(a))index.pairs.set(a,new Map());
 add(index.pairs.get(a),b,amount,day);
}
export function project(snapshot,active){
 const m=new PersistentHybridMA(snapshot), ix=m.index;
 for(const row of m.rows){
  const tags=active[row.id]??[], pos=ix.ids.get(row.id), original=ix.words[pos];
  const terms=new Set(original), added=new Set();
  for(const tag of tags){
   if(!tag.node.startsWith('@label:')||terms.has(tag.node)||added.has(tag.node))continue;
   added.add(tag.node);
   ix.df.set(tag.node,(ix.df.get(tag.node)||0)+1);
   const members=[...new Set(tag.members.map(v=>v[0]).filter(v=>terms.has(v)))];
   if(!members.length)continue;
   // Reuse the existing per-source association budget and timestamp decay.
   // Only observed constituent words are connected, never unrelated neighbors.
   add(ix.count,tag.node,1,row.day);
   for(const word of members){
    edge(ix,tag.node,word,1/members.length,row.day);
    // Reverse association is deliberately weak and uses the existing outgoing
    // normalization. The original pair statistics are not overwritten.
    add(ix.count,word,1/members.length,row.day);
    edge(ix,word,tag.node,1/members.length,row.day);
   }
  }
  ix.words[pos]=[...original,...added];
 }
 return m;
}
function rank(rows,mode,visible){
 return rows.filter(x=>!visible.has(x.id)&&x[mode]>1e-12)
  .sort((a,b)=>b[mode]-a[mode]||a.id.localeCompare(b.id))
  .map(x=>({id:x.id,score:x[mode]}));
}
function run(p){
 const base=new PersistentHybridMA(p.snapshot);
 const tagged=project(p.snapshot,p.active);
 const visible=new Set(p.visible??[]);
 function scores(m,words){
  configureMACues([['__research_query__',words],['',[]]]);
  const rows=maSignals(m.rows,'__research_query__','',p.day,30,m.index);
  return Object.fromEntries(['B','A','P'].map(mode=>[mode,rank(rows,mode,visible)]));
 }
 const baseline=scores(base,p.cues), expanded=scores(tagged,[...new Set([...p.cues,...p.nodes])]);
 const ix=tagged.snapshot().index;
 // Existing ordinary term DF and edge statistics must not change.
 const originalDF=new Map(p.snapshot.index.df), nextDF=new Map(ix.df);
 const originalPairs=new Map(p.snapshot.index.pairs), nextPairs=new Map(ix.pairs.map(([k,v])=>[k,new Map(v)]));
 if([...originalDF].some(([k,v])=>nextDF.get(k)!==v))throw Error('ordinary df changed');
 for(const [k,vs] of originalPairs)for(const [v,w] of vs){
  if(JSON.stringify(nextPairs.get(k)?.get(v))!==JSON.stringify(w))throw Error('ordinary pair overwritten');
 }
 return {baseline,expanded,projection:{words:ix.df.length,edges:ix.pairs.reduce((n,[,v])=>n+v.length,0),tag_df:ix.df.filter(([k])=>k.startsWith('@label:')),tag_edges:ix.pairs.flatMap(([a,vs])=>vs.filter(([b])=>a.startsWith('@label:')||b.startsWith('@label:')).map(([b,v])=>[a,b,v]))}};
}
if(process.argv[1]&&import.meta.url===new URL('file://'+process.argv[1]).href){
 const p=JSON.parse(fs.readFileSync(0,'utf8'));
 process.stdout.write(JSON.stringify(run(p)));
}
