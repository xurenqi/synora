// HotpotQA public validation distractor sample. No dataset text redistributed.
// Save five dataset-server JSON responses for offsets 0,1000,2000,3000,4000, length 20, and pass as CLI arguments.
import {readFileSync} from 'node:fs';
function run(rows){
 const methods=["bm25","split","bridge","split_bridge"],ks=[2,4],out={},types={},meta={rows:rows.length,comparison:0,bridge:0,splitQueries:0,ids:[]};
 const tok=s=>String(s??"").normalize("NFKC").toLowerCase().match(/[\p{L}\p{N}]+/gu)??[];
 const blank=()=>({n:0,complete:0,any:0,recall:0});
 for(const k of ks){out[k]=Object.fromEntries(methods.map(m=>[m,blank()]));types[k]={comparison:Object.fromEntries(methods.map(m=>[m,blank()])),bridge:Object.fromEntries(methods.map(m=>[m,blank()]))};}
 function record(z,rank,gold){const h=rank.filter(i=>gold.has(i)).length;z.n++;z.complete+=+(h===gold.size);z.any+=+(h>0);z.recall+=h/gold.size;}
 for(const item of rows){
 const q=item.row,documents=q.context.title.map((title,i)=>({title,body:q.context.sentences[i].join(" "),words:tok(title+" "+title+" "+q.context.sentences[i].join(" "))}));
 if(documents.length!==10||!types[2][q.type])throw Error("unexpected format");
 const ids=new Map(documents.map((d,i)=>[d.title,i])),gold=new Set(q.supporting_facts.title.map(t=>ids.get(t)));if(gold.has(undefined)||gold.size!==2||ids.size!==10)throw Error("missing/ambiguous evidence");
 meta[q.type]++;meta.ids.push({index:item.row_idx,id:q.id});
 const N=documents.length,tf=documents.map(d=>{const m=new Map();for(const t of d.words)m.set(t,(m.get(t)||0)+1);return m;}),avg=documents.reduce((s,d)=>s+d.words.length,0)/N;
 const idf=t=>{const n=tf.filter(m=>m.has(t)).length;return Math.log(1+(N-n+.5)/(n+.5));};
 function ranking(query){const terms=[...new Set(tok(query))];const scores=tf.map((m,i)=>terms.reduce((s,t)=>{const f=m.get(t)||0;return s+idf(t)*2.2*f/(f+1.2*(.25+.75*documents[i].words.length/avg));},0));return {scores,rank:Array.from(scores,(_,i)=>i).sort((a,b)=>scores[b]-scores[a]||a-b)};}
 const full=ranking(q.question),parts=q.question.split(/\s+(?:and|or|versus|vs\.?|compared (?:with|to))\s+|[;:]/i).map(s=>s.trim()).filter(s=>tok(s).length>=2).slice(0,3);
 const valid=parts.length>=2;if(valid)meta.splitQueries++;
 const sub=valid?parts.map(ranking):[];
 const norm=s=>tok(s).join(" ");
 const bodyNorm=documents.map(d=>" "+norm(d.body)+" ");
 // Title link: exact normalized multiword title (or single word >=5 chars) occurs in seed body.
 function link(i,j){const t=norm(documents[j].title);return i!==j&&t.length>=5&&bodyNorm[i].includes(" "+t+" ");}
 function select(mode,k){const a=[],seen=new Set();const add=i=>{if(a.length<k&&!seen.has(i)){a.push(i);seen.add(i);}};add(full.rank[0]);
 if(mode.includes("split")&&valid){for(const s of sub){const i=s.rank.find(j=>!seen.has(j)&&s.scores[j]>0);if(i!==undefined)add(i);}}
 if(mode.includes("bridge")){const seed=a.slice();const candidates=full.rank.filter(j=>!seen.has(j)&&seed.some(i=>link(i,j)));for(const j of candidates)add(j);}
 for(const i of full.rank)add(i);return a;}
 for(const k of ks)for(const m of methods){const rank=m==="bm25"?full.rank.slice(0,k):select(m,k);if(rank.length!==k||new Set(rank).size!==k)throw Error("budget");record(out[k][m],rank,gold);record(types[k][q.type][m],rank,gold);}
 }
 if(new Set(meta.ids.map(x=>x.id)).size!==rows.length)throw Error("duplicate IDs");
 return {meta,out,types};
}
const expected=[0,1000,2000,3000,4000].flatMap(x=>Array.from({length:20},(_,i)=>x+i));
const rows=process.argv.slice(2).flatMap(p=>{const z=JSON.parse(readFileSync(p,'utf8'));if(z.partial||z.rows.length!==20||z.rows.some(r=>r.truncated_cells?.length))throw Error('incomplete input');return z.rows;});
if(JSON.stringify(rows.map(r=>r.row_idx))!==JSON.stringify(expected))throw Error('row index mismatch');
const result=run(rows);const expectedIds=["5a8b57f25542995d1e6f1371","5a8c7595554299585d9e36b6","5a85ea095542994775f606a8","5adbf0a255429947ff17385a","5a8e3ea95542995a26add48d","5abd94525542992ac4f382d2","5a85b2d95542997b5ce40028","5a87ab905542996e4f3088c1","5a7bbb64554299042af8f7cc","5a8db19d5542994ba4e3dd00","5a7166395542994082a3e814","5a877e5d5542993e715abf7d","5ab3b0bf5542992ade7c6e39","5ab56e32554299637185c594","5ab6d09255429954757d337d","5a75e05c55429976ec32bc5f","5ab3e45655429976abd1bcd4","5ab29c24554299449642c932","5ae0d4c9554299603e418468","5a8133725542995ce29dcbdb","5ab55b0c554299488d4d995e","5ae4a1875542995ad6573dd2","5abae3205542996cc5e49edc","5ab5a4555542997d4ad1f19c","5abbd85a5542993f40c73be1","5abe731255429965af743f0e","5a77bef05542992a6e59dfaf","5a9064d05542990a9849360f","5a8c30f6554299240d9c20d1","5ae5ffbb5542996de7b71ad4","5ae213de5542997283cd23b9","5a81cb2c5542990a1d231ec4","5a7605f85542994ccc91868d","5ae07b0155429945ae95935d","5abcf17655429959677d6b5c","5ae1b1aa5542997283cd223f","5ab9587d55429970cfb8ea7e","5ab81cd955429916710eaff7","5a77a9df55429967ab10521c","5a85a2845542997175ce1fe1","5abc40835542993a06baf8ba","5a883afc5542994846c1ce48","5ae0b68e55429906c02daafb","5a7dacff5542991319bc93e0","5adf6f075542993344016c91","5a7be1ab5542997c3ec972a9","5a8753d95542994846c1cd63","5a794f8155429970f5fffe95","5ab53bee554299637185c526","5ac1a5b45542991316484b8b","5a79edfe5542990198eaf006","5a72a3c45542994cef4bc3ac","5abfd3d65542994516f4550b","5ae39fb85542990afbd1e197","5a7e1a2955429965cec5ea5d","5ab7bf3f5542991d322237a8","5a837121554299123d8c2128","5ae616ce5542992663a4f259","5ae375955542990afbd1e15d","5abcff225542993a06baf9ea","5a902d5155429933b8a2048d","5a7758895542994aec3b729c","5ae81032554299540e5a572a","5a8e42d15542995a26add4a6","5abbc3a955429931dba144f9","5ae206c45542994d89d5b311","5a80b9e85542992bc0c4a7ed","5a8a1dbc55429970aeb7025a","5ab9c3e1554299753720f852","5a84f5865542991dd0999e30","5abcf299554299700f9d7936","5ae4581e55429970de88d92f","5a7785af55429949eeb29ec2","5ae3639b5542991a06ce99b2","5ae779a555429952e35ea931","5abe822155429976d4830b48","5ae385df5542992f92d82305","5a77720255429967ab10517f","5a80de9b55429938b6142226","5ae15ae25542990adbacf767","5ac49a1c5542996feb3fe905","5ae1fced5542997283cd230e","5a7b1c6b55429931da12c9ca","5a807e6f5542995d8a8ddf80","5a712fca5542994082a3e641","5a771d6155429966f1a36c6d","5ae2ad6b5542996483e64a3d","5a8f137355429918e830d180","5ae4f6c755429960a22e022a","5a8dd47c5542995a26add3fa","5ab3d764554299233954ffc7","5ab30f9a554299233954fef2","5a8af0a355429950cd6afc1c","5a85018d5542997b5ce3ff98","5adc6c4c5542994650320ce0","5a73b8d655429908901be31f","5ab30ebf554299753aec592c","5ab41b8c5542996a3a969f40","5ab52cb2554299637185c4f1","5ae52ba755429908b6326538"];if(JSON.stringify(result.meta.ids.map(x=>x.id))!==JSON.stringify(expectedIds))throw Error('row id mismatch');
console.log(JSON.stringify(result,null,2));
