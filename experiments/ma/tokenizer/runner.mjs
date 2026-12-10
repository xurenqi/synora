import fs from 'node:fs';
import {PersistentHybridMA} from './persistent_ma.mjs';
import {maCues} from './dsh_ma.mjs';
import {performance} from 'node:perf_hooks';
const {rows,questions}=JSON.parse(fs.readFileSync(0,'utf8'));
const t=performance.now();
const m=new PersistentHybridMA();
for(const row of rows)m.observe(row);
const build_ms=performance.now()-t;
const stats=m.stats();
const bytes=Buffer.byteLength(JSON.stringify(m.snapshot().index));
const day=rows.at(-1).day+1;
const out=[];
let elapsed=0;
for(const q of questions){
 const start=performance.now();
 const r=m.inspect(q.query,'',{day,mode:'A',limit:3,now:8640000000});
 elapsed+=performance.now()-start;
 const hits=r.ma.map(x=>x.id), gold=new Set(q.gold);
 const matched=hits.filter(x=>gold.has(x)).length;
 out.push({query:q.query,category:q.category,gold:q.gold,hits,
   first:gold.has(hits[0]),matched,
   recall:gold.size?matched/gold.size:null,
   precision:hits.length?matched/hits.length:0});
}
const positive=out.filter(x=>x.gold.length),negative=out.filter(x=>!x.gold.length);
const totalMatches=out.reduce((n,x)=>n+x.matched,0);
const totalPredicted=out.reduce((n,x)=>n+x.hits.length,0);
const summary={top1:positive.filter(x=>x.first).length/positive.length,
 recall3:positive.reduce((n,x)=>n+x.recall,0)/positive.length,
 precision3:totalPredicted?totalMatches/totalPredicted:0,
 no_gold_nonempty:negative.filter(x=>x.hits.length).length,
 positives:positive.length,negatives:negative.length,
 avg_cues:rows.reduce((n,r)=>n+maCues(r.text).length,0)/rows.length};
console.log(JSON.stringify({stats,index_bytes:bytes,build_ms,avg_query_ms:elapsed/questions.length,summary,queries:out}));
