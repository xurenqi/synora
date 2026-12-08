// T31 authored semantic stress cases, no model predictions included.
import {readFileSync} from 'node:fs';
const rows=[
  [
    "negation",
    "审核没有失败，最终结果为通过。",
    "审核已经通过。",
    "entailment"
  ],
  [
    "negation",
    "不是设备没有通过验收，而是验收报告尚未归档。",
    "设备没有通过验收。",
    "contradiction"
  ],
  [
    "negation",
    "尚未收到验收是否通过的通知。",
    "设备已经通过验收。",
    "neutral"
  ],
  [
    "negation",
    "并非所有附件都缺失，签名页也已齐全。",
    "签名页齐全。",
    "entailment"
  ],
  [
    "negation",
    "检查结果明确不合格，不是报告措辞的问题。",
    "检查结果合格。",
    "contradiction"
  ],
  [
    "negation",
    "没有证据说明审批失败。",
    "审批已经通过。",
    "neutral"
  ],
  [
    "time",
    "昨日审核未通过，今天补齐材料后审核通过。",
    "今天审核通过。",
    "entailment"
  ],
  [
    "time",
    "昨天已经通过，今天复核后撤销通过结论。",
    "今天仍然审核通过。",
    "contradiction"
  ],
  [
    "time",
    "上周仓库确认库存充足。",
    "今天库存充足。",
    "neutral"
  ],
  [
    "time",
    "上午订单暂停，下午系统确认恢复发货。",
    "下午已恢复发货。",
    "entailment"
  ],
  [
    "time",
    "上午预约成功，下午已取消且没有恢复。",
    "下午预约仍有效。",
    "contradiction"
  ],
  [
    "time",
    "昨天的测试失败，今天还没有测试结果。",
    "今天测试失败。",
    "neutral"
  ],
  [
    "quotation",
    "记录员转述了'审批通过'，随后主管核实结果确实通过。",
    "审批已通过。",
    "entailment"
  ],
  [
    "quotation",
    "传言说已经通过，正式公告明确说明并未通过。",
    "审批已经通过。",
    "contradiction"
  ],
  [
    "quotation",
    "同事说他听说审批通过，但没有任何核实结果。",
    "审批已经通过。",
    "neutral"
  ],
  [
    "quotation",
    "日志显示错误提示为'启动失败'，现场随后核实设备确实启动失败。",
    "设备启动失败。",
    "entailment"
  ],
  [
    "quotation",
    "有人误传设备启动失败，现场确认实际上启动成功。",
    "设备启动失败。",
    "contradiction"
  ],
  [
    "quotation",
    "培训材料举例写道'库存不足，停止发货'。",
    "当前订单库存不足。",
    "neutral"
  ],
  [
    "scope",
    "甲订单发货暂停，乙订单已获准发货。",
    "乙订单已获准发货。",
    "entailment"
  ],
  [
    "scope",
    "甲设备验收合格，乙设备明确验收不合格。",
    "乙设备验收合格。",
    "contradiction"
  ],
  [
    "scope",
    "甲申请已经通过。",
    "乙申请已经通过。",
    "neutral"
  ],
  [
    "scope",
    "只有附件齐全才允许发布；本报告的附件齐全，主管也已明确批准发布。",
    "本报告已获准发布。",
    "entailment"
  ],
  [
    "scope",
    "本报告必须附签名页方可提交，目前仍缺签名页，因此不得提交。",
    "本报告目前已获准提交。",
    "contradiction"
  ],
  [
    "scope",
    "如果审批通过，订单就可以发货。当前审批结果未公布。",
    "订单已获准发货。",
    "neutral"
  ]
];
function build(rows){
const labels=["entailment","neutral","contradiction"],seen=new Set();
return rows.map(([family,premise,hypothesis,gold],i)=>{const id="C"+String(i+1).padStart(2,"0");if(!labels.includes(gold)||seen.has(premise+"|"+hypothesis))throw Error("invalid fixture");seen.add(premise+"|"+hypothesis);return {id,family,premise,hypothesis,gold};});
}
function score(bench,submission){
 const labels=["entailment","neutral","contradiction"];
 if(submission?.schema!=="synora.ma.nli.v1"||!submission.model||!submission.revision||!Array.isArray(submission.predictions))throw Error("bad submission");
 const map=new Map(),ids=new Set(bench.map(r=>r.id));
 for(const p of submission.predictions){const s=p.scores;if(!ids.has(p.id)||map.has(p.id)||!s||Object.keys(s).length!==3||!labels.every(l=>Number.isFinite(s[l])&&s[l]>=0&&s[l]<=1)||Math.abs(labels.reduce((a,l)=>a+s[l],0)-1)>1e-5)throw Error("invalid prediction");map.set(p.id,s);}
 if(map.size!==ids.size)throw Error("missing prediction");
 const result={model:submission.model,revision:submission.revision,thresholds:[]};
 for(const threshold of [0,.4,.6,.8]){
 const table={threshold,correct:0,accepted:0,wrongDefinite:0,n:bench.length,byFamily:{},details:[]};
 for(const b of bench){const s=map.get(b.id),rank=labels.slice().sort((a,c)=>s[c]-s[a]);const p=s[rank[0]]>=threshold&&s[rank[0]]-s[rank[1]]>1e-12?rank[0]:"abstain";const correct=p===b.gold;table.correct+=+correct;table.accepted+=+(p!=="abstain");table.wrongDefinite+=+(!correct&&(p==="entailment"||p==="contradiction"));const f=table.byFamily[b.family]??={n:0,correct:0};f.n++;f.correct+=+correct;table.details.push({id:b.id,gold:b.gold,pred:p});}
 result.thresholds.push(table);
 }
 return result;
}
function baseline(bench){
 // Frozen T28 premise-only polarity rule, intentionally not a general NLI baseline.
 const sign=s=>/未通过|不合格|失败|不足|暂停|禁止|未批准|取消|缺少|未满足|故障/.test(s)?-1:/待确认|正在处理|进行中/.test(s)?0:/通过|合格|充足|齐全|成功|已批准|已入库|可领取|处理完成|确认/.test(s)?1:0;
 return {schema:"synora.ma.nli.v1",model:"T28-premise-only",revision:"frozen",predictions:bench.map(b=>{const s=sign(b.premise);return {id:b.id,scores:{entailment:+(s===1),neutral:+(s===0),contradiction:+(s===-1)}};})};
}
function selftest(rows){
 const b=build(rows),p=baseline(b),r=score(b,p);
 if(b.length!==24||["entailment","neutral","contradiction"].some(l=>b.filter(x=>x.gold===l).length!==8))throw Error("balance");
 if(r.thresholds.some(x=>x.details.length!==24||x.correct>x.accepted))throw Error("counts");
 if(JSON.stringify(score(b,{...p,predictions:p.predictions.slice().reverse()}))!==JSON.stringify(r))throw Error("order");
 let reject=false;try{score(b,{...p,predictions:p.predictions.slice(1)})}catch{reject=true;}if(!reject)throw Error("missing");
 return r;
}
const bench=build(rows),[mode,path]=process.argv.slice(2);
const output=mode==='export'?{schema:'synora.ma.nli.v1',pairs:bench.map(({id,premise,hypothesis})=>({id,premise,hypothesis}))}:mode==='score'?score(bench,JSON.parse(readFileSync(path,'utf8'))):mode==='selftest'?selftest(rows):null;
if(!output)throw Error('unknown mode');
console.log(JSON.stringify(output,null,2));
