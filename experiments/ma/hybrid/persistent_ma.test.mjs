import test from 'node:test';
import assert from 'node:assert/strict';
import {HybridMA} from './dsh_ma.mjs';
import {PersistentHybridMA} from './persistent_ma.mjs';

test('incremental statistics match existing batch algorithm across append and restore',()=>{
 const base=new HybridMA();let m=new PersistentHybridMA();
 const rows=Array.from({length:80},(_,i)=>({id:'e'+i,day:i*3,parent:i%8?'e'+(i-1):'',
  text:['旧唱机转盘吱呀响','奶奶拿蜡烛擦皮带','唱片套里发现舞会门票','蓝色风铃书房窗边','新的玻璃灯塔'][i%5]}));
 for(const [i,r] of rows.entries()){
  base.observe(r);m.observe(r);
  if(i%9!==0&&i!==rows.length-1)continue;
  m=new PersistentHybridMA(m.snapshot());
  for(const query of ['旧唱机','玻璃灯塔','蜡烛擦皮带','未知线索'])for(const day of [r.day,r.day+30,r.day+730])for(const mode of ['A','P','G','B']){
   const a=base.inspect(query,'',{day,mode,limit:20}).ma,b=m.inspect(query,'',{day,mode,limit:20}).ma;
   assert.equal(a.length,b.length);
   // Floating point ties may change display order; compare all per-row signals
   // with a full-history batch reference for the chosen top set when not tied.
   const x=new Map(base.rows.map(row=>[row.id,row]));
   const old=base.inspect(query,'',{day,mode,limit:20}).ma;
   for(const row of b){const ref=old.find(v=>v.id===row.id);
    if(!ref){assert.ok(Math.abs(row.adjusted-old.at(-1).adjusted)<1e-10);continue;}
    for(const k of ['A','P','G','B','adjusted'])assert.ok(Math.abs(ref[k]-row[k])<1e-10,k);
   }
  }
 }
});
test('lazy edge statistics survive multi-year gaps',()=>{
 const base=new HybridMA(),m=new PersistentHybridMA();
 for(const e of [{id:'x',text:'旧唱机',day:1},{id:'y',text:'蜡烛',parent:'x',day:2},{id:'z',text:'旧唱机',day:50000},{id:'w',text:'蜡烛',parent:'z',day:50001}]){base.observe(e);m.observe(e)}
 const a=base.inspect('旧唱机','',{day:50002}).ma,b=m.inspect('旧唱机','',{day:50002}).ma;
 for(const r of b)assert.ok(Math.abs(a.find(x=>x.id===r.id).P-r.P)<1e-10);
});
