// MuDoCo CC BY-NC 4.0, noncommercial research only. No source dialogues redistributed.
import {readFileSync} from 'node:fs';
import {createHash} from 'node:crypto';
function run(files){
 const pron=new Set("i me my mine myself we us our ours ourselves you your yours yourself yourselves he him his himself she her hers herself it its itself they them their theirs themselves".split(" "));
 const first=new Set("i me my mine myself".split(" ")),second=new Set("you your yours yourself".split(" "));
 const norm=s=>s.toLowerCase().replace(/[^\p{L}\p{N}\s]/gu,"").trim().replace(/\s+/g," ");
 const words=s=>new Set(s.split(" ").filter(Boolean)),overlap=(a,b)=>{const A=words(a),B=words(b);let n=0;for(const t of A)if(B.has(t))n++;return n/Math.sqrt(Math.max(1,A.size*B.size));};
 function examples(file){
 const ex=[];let docs=0;
 for(const d of file.rows){
 docs++;const tokens=d.sentences.flat(),speaker=d.speakers.flat(),turn=d.sentences.flatMap((s,i)=>s.map(()=>i));const spans=[];
 if(tokens.length!==speaker.length)throw Error("speaker mapping");
 for(let c=0;c<d.clusters.length;c++)for(const [a,b] of d.clusters[c]){
 if(a<0||b<a||b>=tokens.length)throw Error("span");
 const s=norm(tokens.slice(a,b+1).join(" ")),sp=speaker[a];
 const role=first.has(s)?sp:second.has(s)?(sp==="user"?"system":sp==="system"?"user":null):null;
 spans.push({a,b,c,s,sp,role,t:turn[a],pron:pron.has(s)});
 }
 spans.sort((a,b)=>a.a-b.a||a.b-b.b);
 for(const m of spans){
 const candidates=spans.filter(p=>p.b<m.a&&p.t<m.t);
 if(!candidates.length)continue;
 const has=candidates.some(p=>p.c===m.c);
 const features=candidates.map(p=>{const exact=+(m.s===p.s&&m.s!==""),sameRole=+(!!m.role&&m.role===p.role),conflict=+(!!m.role&&!!p.role&&m.role!==p.role),speakerSame=+(m.sp===p.sp),dist=1/(m.t-p.t),recency=1/(1+Math.log1p(m.a-p.b)),lex=overlap(m.s,p.s);return {p,y:+(p.c===m.c),x:[1,exact,sameRole,conflict,speakerSame,dist,recency,lex,+m.pron,+p.pron,+(m.pron&&p.pron),+(exact&&!m.pron)]};});
 ex.push({domain:file.domain,doc:d.doc_key,m,has,features});
 }
 }
 return {docs,ex};
 }
 const data=files.map(f=>({...f,...examples(f)})),train=data.filter(f=>f.split==="eval").flatMap(f=>f.ex),test=data.filter(f=>f.split==="test").flatMap(f=>f.ex);
 const w=Array(12).fill(0),sig=x=>1/(1+Math.exp(-x)),dot=(a,b)=>a.reduce((s,v,i)=>s+v*b[i],0);
 // Pair logistic regression, weight each anaphor equally. No test use.
 for(let epoch=0;epoch<120;epoch++){const grad=w.map(()=>0);for(const e of train)for(const f of e.features){const err=(sig(dot(w,f.x))-f.y)/e.features.length;for(let i=0;i<w.length;i++)grad[i]+=err*f.x[i];}for(let i=0;i<w.length;i++)w[i]-=.8*(grad[i]/train.length+(i?.005*w[i]:0));}
 const methods=["recent","exact","role","learned"],stats={},byDomain={};
 const blank=()=>({n:0,linked:0,correct:0,wrong:0,abstain:0,newN:0,newFalse:0,pronN:0,pronCorrect:0,roleN:0,roleCorrect:0,otherN:0,otherCorrect:0});
 for(const m of methods)stats[m]=blank();
 function record(z,e,pick){z.n++;z.linked+=+e.has;z.newN+=+!e.has;z.newFalse+=+(!e.has&&!!pick);z.correct+=+(!!pick&&pick.y===1);z.wrong+=+(!!pick&&pick.y===0);z.abstain+=+!pick;if(e.has){if(e.m.pron){z.pronN++;z.pronCorrect+=+(pick?.y===1);}if(e.m.role){z.roleN++;z.roleCorrect+=+(pick?.y===1);}else{z.otherN++;z.otherCorrect+=+(pick?.y===1);}}}
 for(const e of test){const group=byDomain[e.domain]??=Object.fromEntries(methods.map(m=>[m,blank()]));
 for(const m of methods){
 const score=f=>m==="recent"?f.p.b:m==="exact"?f.x[1]*100+f.x[7]*10+f.x[6]:m==="role"?f.x[2]*100-f.x[3]*100+f.x[1]*10+f.x[7]+f.x[6]:dot(w,f.x);
 const rank=e.features.slice().sort((a,b)=>score(b)-score(a)||b.p.b-a.p.b),pick=rank[0];
 record(stats[m],e,pick);record(group[m],e,pick);
 }}
 // Evaluate fixed .5 logistic gate separately. Pair probability not calibrated.
 const gated=blank();for(const e of test){const r=e.features.slice().sort((a,b)=>dot(w,b.x)-dot(w,a.x)||b.p.b-a.p.b)[0];record(gated,e,sig(dot(w,r.x))>=.5?r:null);}
 const testDocs=new Set(data.filter(f=>f.split==="test").flatMap(f=>f.rows.map(d=>d.doc_key))),trainDocs=new Set(data.filter(f=>f.split==="eval").flatMap(f=>f.rows.map(d=>d.doc_key)));
 if([...testDocs].some(x=>trainDocs.has(x)))throw Error("doc leakage");
 for(const z of [...Object.values(stats),gated])if(z.correct+z.wrong+z.abstain!==z.n)throw Error("counts");
 return {files:files.map(({path,sha,domain,split,rows})=>({path,sha,domain,split,docs:rows.length})),train:{n:train.length,docs:trainDocs.size},test:{n:test.length,docs:testDocs.size},weights:w,stats,gated,byDomain};
}
const manifest=[
  {
    "path": "jsonlines_output/mudoco_calling.json.eval.jsonlines",
    "sha": "9520451c075846d0898348be49616f9d2165d0a0",
    "domain": "calling",
    "split": "eval"
  },
  {
    "path": "jsonlines_output/mudoco_calling.json.test.jsonlines",
    "sha": "8e1dc3d3f2edc4d99c4aa1b7703e11a424ac7768",
    "domain": "calling",
    "split": "test"
  },
  {
    "path": "jsonlines_output/mudoco_messaging.json.eval.jsonlines",
    "sha": "3f38fd04e681323b3a7d9185c0e30b512c7915c9",
    "domain": "messaging",
    "split": "eval"
  },
  {
    "path": "jsonlines_output/mudoco_messaging.json.test.jsonlines",
    "sha": "0a3a307fe7cb91f23bf1bd822e03eb2902866c59",
    "domain": "messaging",
    "split": "test"
  },
  {
    "path": "jsonlines_output/mudoco_music.json.eval.jsonlines",
    "sha": "45fe99ae155e0c6596b1d7dc0956fd3a8ea22642",
    "domain": "music",
    "split": "eval"
  },
  {
    "path": "jsonlines_output/mudoco_music.json.test.jsonlines",
    "sha": "222256d4927e13ce2bef71db98623a16ff1432c2",
    "domain": "music",
    "split": "test"
  },
  {
    "path": "jsonlines_output/mudoco_news.json.eval.jsonlines",
    "sha": "23ead318f039e9877e53b50600dc3f80bf69a989",
    "domain": "news",
    "split": "eval"
  },
  {
    "path": "jsonlines_output/mudoco_news.json.test.jsonlines",
    "sha": "1fa50d0879e233e9386463e240c234885a23a410",
    "domain": "news",
    "split": "test"
  },
  {
    "path": "jsonlines_output/mudoco_reminders.json.eval.jsonlines",
    "sha": "4125f670f83ee0671978213d5469bfaacce965a8",
    "domain": "reminders",
    "split": "eval"
  },
  {
    "path": "jsonlines_output/mudoco_reminders.json.test.jsonlines",
    "sha": "0a05a6ab72b06d3c7dd56b9149dd9db7d260f75d",
    "domain": "reminders",
    "split": "test"
  },
  {
    "path": "jsonlines_output/mudoco_weather.json.eval.jsonlines",
    "sha": "fbec40dd9f815d3bcc462910ddc5a7aa29eb162e",
    "domain": "weather",
    "split": "eval"
  },
  {
    "path": "jsonlines_output/mudoco_weather.json.test.jsonlines",
    "sha": "56bbd314caa874e475db88d8ed3854ac39f3ede0",
    "domain": "weather",
    "split": "test"
  }
];
const root=process.argv[2];if(!root)throw Error('supply MuDoCo repository directory');
const files=manifest.map(f=>{const b=readFileSync(root+'/'+f.path);if(createHash('sha1').update('blob '+b.length+'\0').update(b).digest('hex')!==f.sha)throw Error('blob mismatch: '+f.path);return {...f,rows:b.toString('utf8').trim().split(/\r?\n/).map(JSON.parse)};});
console.log(JSON.stringify(run(files),null,2));
