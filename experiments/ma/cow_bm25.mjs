// T21. Reproduce: node cow_bm25.mjs /path/to/wn-data-cmn.tab
/*
Copyright: 2013, 2014 Francis Bond, Shan Wang

Chinese Open WordNet

This software and database is being provided to you, the LICENSEE
under the following license.  By obtaining, using and/or copying this
software and database, you agree that you have read, understood, and
will comply with these terms and conditions:
  
  Permission to use, copy, modify and distribute this software and
  database and its documentation for any purpose and without fee or
  royalty is hereby granted, provided that you agree to comply with
  the following copyright notice and statements, including the
  disclaimer, and that the same appear on ALL copies of the software,
  database and documentation, including modifications that you make
  for internal use or for distribution.
  
Chinese Open Wordnet Copyright 2013,2014 by Francis Bond and Shan
Wang.  All rights reserved.
  
THIS SOFTWARE AND DATABASE IS PROVIDED "AS IS" AND WE MAKE NO
REPRESENTATIONS OR WARRANTIES, EXPRESS OR IMPLIED.  BY WAY OF EXAMPLE,
BUT NOT LIMITATION, WE MAKE NO REPRESENTATIONS OR WARRANTIES OF
MERCHANTABILITY OR FITNESS FOR ANY PARTICULAR PURPOSE OR THAT THE USE
OF THE LICENSED SOFTWARE, DATABASE OR DOCUMENTATION WILL NOT INFRINGE
ANY THIRD PARTY PATENTS, COPYRIGHTS, TRADEMARKS OR OTHER RIGHTS.
  
Title to copyright in this software, database and any associated
documentation shall at all times remain with the copyright holders and
LICENSEE agrees to preserve same.

*/
import {readFileSync} from 'node:fs';
import {createHash} from 'node:crypto';
const corpus=[
  [
    "a",
    "周六我把单车推到修理铺，后轮的内胎漏气了。"
  ],
  [
    "b",
    "为了周末骑行，我在店里给自行车换了车灯。"
  ],
  [
    "c",
    "妈妈在市场买了马铃薯，晚上炖了一锅牛肉。"
  ],
  [
    "d",
    "我把番茄和牛肉切好，放进锅里煮汤。"
  ],
  [
    "e",
    "朋友坐的士去机场，把蓝色围巾落在后座。"
  ],
  [
    "f",
    "我坐公交车到火车站，丢了一个黑色背包。"
  ],
  [
    "g",
    "大夫看过我的检查报告，建议下星期再复诊。"
  ],
  [
    "h",
    "我去药店买了退烧药，店员提醒饭后服用。"
  ],
  [
    "i",
    "会议结束后，我用计算机整理了客户的名单。"
  ],
  [
    "j",
    "旧笔记本开不了机，我送去店里修理。"
  ],
  [
    "k",
    "小区里有一只猫，躲在汽车底下不肯出来。"
  ],
  [
    "l",
    "弟弟在车库里给轿车清洗了座椅。"
  ],
  [
    "m",
    "我们晚上走到湖边，看见月亮倒映在水面。"
  ],
  [
    "n",
    "昨天去天文馆，听了关于月球形成的讲座。"
  ],
  [
    "o",
    "爷爷把坏掉的腕表送到钟表店更换电池。"
  ],
  [
    "p",
    "客厅的挂钟停了，我给它装上新电池。"
  ],
  [
    "q",
    "我在河边看见一只白鹭，拍下照片。"
  ],
  [
    "r",
    "我们在海边看到海鸥，风吹走了帽子。"
  ],
  [
    "s",
    "昨天我在储蓄所排队，给房东转了一笔钱。"
  ],
  [
    "t",
    "公司楼下的银行装修了，暂时不办理业务。"
  ],
  [
    "u",
    "我用手机给老师发了消息，请假一天。"
  ],
  [
    "v",
    "我用电话订了一张去南京的车票。"
  ],
  [
    "w",
    "孩子在客厅练习弹钢琴，邻居来敲门。"
  ],
  [
    "x",
    "我们在音乐厅听小提琴演出，坐在第三排。"
  ]
];
const queries=[
  [
    "a",
    "自行车的车胎破了那次"
  ],
  [
    "a",
    "哪次骑的车子漏气需要补胎"
  ],
  [
    "b",
    "单车换照明灯的事"
  ],
  [
    "b",
    "为出游准备新车灯"
  ],
  [
    "c",
    "谁买了土豆来烧牛肉"
  ],
  [
    "c",
    "家里炖牛肉用了什么薯类"
  ],
  [
    "d",
    "西红柿牛肉汤那顿"
  ],
  [
    "d",
    "切了红色蔬菜和肉煮汤"
  ],
  [
    "e",
    "出租车上遗失围巾"
  ],
  [
    "e",
    "去机场忘记拿下的蓝色物品"
  ],
  [
    "f",
    "乘公共汽车弄丢书包"
  ],
  [
    "f",
    "火车站附近不见的黑包"
  ],
  [
    "g",
    "医生让我过几天回医院"
  ],
  [
    "g",
    "医生读了化验结果后怎么安排"
  ],
  [
    "h",
    "买了降温药以后怎样吃"
  ],
  [
    "h",
    "买药时店员的服药提醒"
  ],
  [
    "i",
    "电脑上处理客户名册"
  ],
  [
    "i",
    "开完会之后用电脑做的事"
  ],
  [
    "j",
    "电脑无法启动后来怎么办"
  ],
  [
    "j",
    "送修的便携式电脑"
  ],
  [
    "k",
    "躲在轿车下面的猫咪"
  ],
  [
    "k",
    "小区那只不出来的动物"
  ],
  [
    "l",
    "在车库清理汽车内部"
  ],
  [
    "l",
    "弟弟洗车里面的椅子"
  ],
  [
    "m",
    "湖面上的月球倒影"
  ],
  [
    "m",
    "夜间散步时水里的月光"
  ],
  [
    "n",
    "有关月亮起源的报告"
  ],
  [
    "n",
    "天文馆那场介绍卫星诞生的活动"
  ],
  [
    "o",
    "手表没电以后去哪里了"
  ],
  [
    "o",
    "祖父修手表的那次"
  ],
  [
    "p",
    "墙上的时钟不走了"
  ],
  [
    "p",
    "家中报时的东西换了电池"
  ],
  [
    "q",
    "河岸边拍到的白色鸟"
  ],
  [
    "q",
    "在水边摄影时碰到的白鹭"
  ],
  [
    "r",
    "海岸的鸟和被风吹掉的帽子"
  ],
  [
    "r",
    "那次丢帽子的海滨散步"
  ],
  [
    "s",
    "银行里给房东汇款"
  ],
  [
    "s",
    "排队付房租的事"
  ],
  [
    "t",
    "银行翻修期间能否办事"
  ],
  [
    "t",
    "公司下面金融机构暂停营业"
  ],
  [
    "u",
    "用移动电话向老师告假"
  ],
  [
    "u",
    "给老师发短信说不去上课"
  ],
  [
    "v",
    "打电话预订火车票"
  ],
  [
    "v",
    "订去南京的票用了什么"
  ],
  [
    "w",
    "小孩在家练琴引来邻居"
  ],
  [
    "w",
    "孩子弹键盘乐器时有人敲门"
  ],
  [
    "x",
    "音乐会的弦乐演奏和座位"
  ],
  [
    "x",
    "听提琴时坐第几排"
  ],
  [
    null,
    "哪次买牛肉"
  ],
  [
    null,
    "哪次去银行"
  ],
  [
    null,
    "更换电池那件事"
  ],
  [
    null,
    "月亮的事情"
  ],
  [
    null,
    "不是修自行车也不是换车灯，哪次买了摩托车"
  ],
  [
    null,
    "没有乘车，坐飞机丢了手机"
  ],
  [
    null,
    "在医院住院做手术"
  ],
  [
    null,
    "从来没去过的动物园"
  ],
  [
    null,
    "给猫咪做疫苗"
  ],
  [
    null,
    "购买吉他"
  ],
  [
    null,
    "哪次办理护照"
  ],
  [
    null,
    "工厂的消防演习"
  ]
];
function run(raw, corpus, queries){
 const lex=new Map();
 for(const line of raw.split(/\r?\n/)){const [s,p,w]=line.split("\t");if(p==="cmn:lemma"&&w&&w.length>=2&&w.length<=8){if(!lex.has(w))lex.set(w,new Set());lex.get(w).add(s);}}
 const norm=x=>x.replace(/[^\p{L}\p{N}]/gu,"");
 const grams=x=>{x=norm(x);return [...x].slice(0,-1).map((v,i)=>v+[...x][i+1]);};
 const terms=x=>{x=norm(x);const t=new Set();for(let i=0;i<x.length;i++)for(let j=2;j<=Math.min(8,x.length-i);j++){const w=x.slice(i,i+j);if(lex.has(w))t.add(w);}return [...t];};
 const count=xs=>{const m=new Map();for(const x of xs)m.set(x,(m.get(x)||0)+1);return m;};
 const docs=corpus.map(([id,x])=>({id,g:count(grams(x)),t:terms(x),len:grams(x).length}));
 const N=docs.length, avg=docs.reduce((s,d)=>s+d.len,0)/N;
 const idf=df=>Math.log(1+(N-df+.5)/(df+.5));
 const dfG=new Map(),dfS=new Map();
 for(const d of docs){for(const g of d.g.keys())dfG.set(g,(dfG.get(g)||0)+1);const ss=new Set(d.t.flatMap(w=>[...lex.get(w)]));for(const s of ss)dfS.set(s,(dfS.get(s)||0)+1);}
 const pair=(a,b)=>{if(a===b)return 0;const A=lex.get(a),B=lex.get(b);let s=0;for(const v of A)if(B.has(v))s+=idf(dfS.get(v)||0);return s/Math.sqrt(A.size*B.size);};
 const methods=["overlap","bm25","hybrid","lex_only"];
 const out=Object.fromEntries(methods.map(m=>[m,{top1:0,top3:0,mrr:0,correct:0,wrong:0,abstain:0,negativeAccepted:0,details:[]}]));
 for(const [id,q] of queries){const qg=[...new Set(grams(q))],qt=terms(q);
  const rows=docs.map(d=>{let bm=0,ov=0,ls=0;for(const g of qg){const f=d.g.get(g)||0;if(f){ov++;bm+=idf(dfG.get(g))*f*2.2/(f+1.2*(.25+.75*d.len/avg));}}
  for(const a of qt){if(d.t.includes(a))continue;ls+=Math.max(0,...d.t.map(b=>pair(a,b)));}
  return {id:d.id,overlap:ov,bm25:bm,hybrid:bm+.5*ls,lex_only:ls};});
  for(const m of methods){const r=rows.slice().sort((a,b)=>b[m]-a[m]);const top=r[0],sec=r[1],v=top[m],margin=v-sec[m];const accept=v>=1&&margin>=.25*v&&margin>1e-12;
   const o=out[m];if(id){const actual=r.find(x=>x.id===id)[m];const rank=actual>0?r.filter(x=>x[m]>=actual-1e-12).length:Infinity;if(rank===1)o.top1++;if(rank<=3)o.top3++;o.mrr+=1/rank;if(accept){if(top.id===id)o.correct++;else o.wrong++;}else o.abstain++;}else if(accept)o.negativeAccepted++;
   o.details.push({id,q,top:top.id,score:v,margin,accept});}
 }
 for(const o of Object.values(out)){if(o.correct+o.wrong+o.abstain!==48)throw Error("count invariant");o.mrr/=48;}
 return {lexSize:lex.size,docs:docs.length,positive:48,negative:12,out};
}
const buf=readFileSync(process.argv[2]);
const sha=createHash('sha1').update('blob '+buf.length+'\0').update(buf).digest('hex');
if(sha!=='66e1993d2580281e2e5b41a2a1e76173a9aa75e6')throw Error('Unexpected blob '+sha);
console.log(JSON.stringify(run(buf.toString('utf8'),corpus,queries),null,2));
