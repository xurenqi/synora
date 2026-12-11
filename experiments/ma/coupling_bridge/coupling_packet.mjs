// Isolated research bridge. No production caller, files, network or persistence.
// Use the existing MA index, cue provider and IDF, not a second tokenizer or graph.
import {maCues, maIdf} from '../../../rebuild/ma_runtime/dsh_ma.mjs';

export function couplingPacket(ma, query, context='', day=ma.rows.at(-1)?.day??0){
 const {rows,index}=ma;
 if(!index || index.words.length!==rows.length || index.ids.size!==rows.length)
   throw Error('MA index required');
 if(typeof query!=='string'||typeof context!=='string'||!Number.isFinite(day)||day<(rows.at(-1)?.day??0))
   throw Error('invalid query or day');
 const n=rows.length;
 const cues=[...new Set([...maCues(query),...maCues(context)])];
 const raw=cues.filter(w=>index.df.has(w)).map(w=>[w,maIdf(n,index.df,w)]);
 const total=raw.reduce((s,[,v])=>s+v,0);
 // Preserve both scales: frozen M2 used unit seeds, so the scale must be
 // selected on a dev set, not silently assumed compatible with its threshold.
 const seeds=raw.map(([node,idf])=>({node,idf,weight:idf/total}));
 const nodes=[...index.df.keys()].map(node=>({node,df:index.df.get(node),idf:maIdf(n,index.df,node)}));
 const edges=[];
 for(const {node:source} of nodes){
   const count=index.countAt(source,day);
   for(const [target,c] of index.outgoing(source,day)){
     // Exactly the effective directional edge used by existing MA_P.
     const weight=.7*c/(count+2);
     if(weight>0 && Number.isFinite(weight))edges.push({source,target,weight});
   }
 }
 return {schema:1,day,seeds,unknown:cues.filter(w=>!index.df.has(w)),nodes,edges,
  // Candidate projection only; do not copy original message text.
  candidates:rows.map((r,i)=>({ref:r.id,terms:[...index.words[i]]})),
  policy:{seed:'existing MA IDF / sum',edge:'existing MA_P effective weight',
   projection:'term mass times IDF divided by sqrt(term count)'}};
}

export function projectCoupled(packet,mass){
 const idf=new Map(packet.nodes.map(n=>[n.node,n.idf]));
 return packet.candidates.map(({ref,terms})=>({ref,score:terms.reduce((sum,w)=>sum+(mass.get(w)||0)*idf.get(w),0)/Math.sqrt(Math.max(1,terms.length))}))
  .filter(x=>x.score>0).sort((a,b)=>b.score-a.score||a.ref.localeCompare(b.ref));
}
