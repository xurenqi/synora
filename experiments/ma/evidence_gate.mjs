// T22. Run: node evidence_gate.mjs /path/to/wn-data-cmn.tab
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
const docs=[
  [
    "a",
    "周一在厨房煎鸡蛋时，把蓝色盘子打碎了"
  ],
  [
    "b",
    "周五在厨房煮面条时，把白色碗摔碎了"
  ],
  [
    "c",
    "姐姐骑自行车去图书馆借书"
  ],
  [
    "d",
    "弟弟坐公交车去博物馆看展览"
  ],
  [
    "e",
    "爷爷在银行把现金存到账户里"
  ],
  [
    "f",
    "奶奶在邮局寄出红色包裹"
  ],
  [
    "g",
    "我给猫洗澡，它抓伤了我的手"
  ],
  [
    "h",
    "我带狗去公园跑步，它弄脏了鞋"
  ],
  [
    "i",
    "小李在机场托运行李时遗失护照"
  ],
  [
    "j",
    "小王在车站买票时遗失钱包"
  ],
  [
    "k",
    "医生检查我的牙齿，预约了拔牙"
  ],
  [
    "l",
    "护士给我量体温，建议多喝水"
  ],
  [
    "m",
    "在海边捡到贝壳，放进绿色瓶子"
  ],
  [
    "n",
    "在山上采到松果，放进黄色袋子"
  ],
  [
    "o",
    "电脑主板烧坏，送去维修店更换"
  ],
  [
    "p",
    "手机屏幕碎裂，送去维修店更换"
  ],
  [
    "q",
    "朋友在剧院演奏钢琴，我坐在前排"
  ],
  [
    "r",
    "同事在广场弹吉他，我站在树下"
  ],
  [
    "s",
    "妈妈用土豆和牛肉做晚饭"
  ],
  [
    "t",
    "爸爸用番茄和鸡蛋做午饭"
  ],
  [
    "u",
    "我在河边拍摄白鹭，镜头沾上泥水"
  ],
  [
    "v",
    "我在动物园拍摄孔雀，相机没电"
  ],
  [
    "w",
    "邻居家的小孩把足球踢进窗户"
  ],
  [
    "x",
    "同学把篮球扔进学校的屋顶"
  ]
];
const cal=[
  [
    "a",
    "蓝盘子打碎"
  ],
  [
    "b",
    "白碗摔碎"
  ],
  [
    "c",
    "单车去图书馆借书"
  ],
  [
    "d",
    "不是图书馆，而是博物馆看展览"
  ],
  [
    "e",
    "祖父在银行存钱"
  ],
  [
    "f",
    "红色包裹寄出"
  ],
  [
    "g",
    "猫洗澡抓伤手"
  ],
  [
    "h",
    "狗在公园弄脏鞋"
  ],
  [
    null,
    "厨房打碎东西"
  ],
  [
    null,
    "不是猫洗澡，而是给鱼换水"
  ],
  [
    null,
    "不是寄包裹，而是领取快递"
  ],
  [
    null,
    "去公园买花"
  ],
  [
    null,
    "银行贷款买房"
  ],
  [
    null,
    "骑车摔伤膝盖"
  ],
  [
    null,
    "在厨房买冰箱"
  ],
  [
    null,
    "昨天看了电影"
  ]
];
const test=[
  [
    "i",
    "机场托运时丢了护照",
    "plain"
  ],
  [
    "j",
    "车站遗失的钱包",
    "plain"
  ],
  [
    "k",
    "大夫说要拔牙",
    "plain"
  ],
  [
    "l",
    "量体温之后喝水",
    "plain"
  ],
  [
    "m",
    "绿色瓶子里的贝壳",
    "plain"
  ],
  [
    "n",
    "黄色袋子装松果",
    "plain"
  ],
  [
    "o",
    "计算机主板烧坏",
    "plain"
  ],
  [
    "p",
    "移动电话屏幕碎裂",
    "plain"
  ],
  [
    "q",
    "剧院弹琴时我坐前排",
    "plain"
  ],
  [
    "r",
    "广场弹吉他时站在树下",
    "plain"
  ],
  [
    "s",
    "马铃薯炖牛肉做晚饭",
    "plain"
  ],
  [
    "t",
    "西红柿炒鸡蛋做午饭",
    "plain"
  ],
  [
    "u",
    "河边摄影时镜头沾泥水",
    "plain"
  ],
  [
    "v",
    "动物园相机没电",
    "plain"
  ],
  [
    "w",
    "足球进了窗户",
    "plain"
  ],
  [
    "x",
    "篮球掉在屋顶",
    "plain"
  ],
  [
    "i",
    "不是车站遗失钱包，而是机场遗失护照",
    "contrast"
  ],
  [
    "l",
    "不是拔牙，而是量体温",
    "contrast"
  ],
  [
    "p",
    "不是电脑主板，而是手机屏幕碎裂",
    "contrast"
  ],
  [
    "s",
    "不是番茄鸡蛋，而是土豆牛肉",
    "contrast"
  ],
  [
    "v",
    "不是河边拍白鹭，而是动物园拍孔雀",
    "contrast"
  ],
  [
    "x",
    "不是足球踢进窗户，而是篮球扔进屋顶",
    "contrast"
  ],
  [
    "o",
    "电脑不能开机，主板烧坏",
    "intrinsic"
  ],
  [
    "p",
    "手机屏幕没法显示，已经碎裂",
    "intrinsic"
  ],
  [
    null,
    "遗失了东西",
    "ambiguous"
  ],
  [
    null,
    "维修店更换零件",
    "ambiguous"
  ],
  [
    null,
    "拍摄鸟类",
    "ambiguous"
  ],
  [
    null,
    "做饭用了食材",
    "ambiguous"
  ],
  [
    null,
    "不是机场丢护照，而是在酒店遗失钥匙",
    "excluded"
  ],
  [
    null,
    "不是医院拔牙，而是做眼科手术",
    "excluded"
  ],
  [
    null,
    "不是手机屏幕，而是电视机遥控器坏了",
    "excluded"
  ],
  [
    null,
    "不是拍白鹭，而是去海洋馆看海豚",
    "excluded"
  ],
  [
    null,
    "不是足球，而是买了一双溜冰鞋",
    "excluded"
  ],
  [
    null,
    "我没买过吉他，买的是小提琴",
    "excluded"
  ],
  [
    null,
    "机场买了一束鲜花",
    "absent"
  ],
  [
    null,
    "银行办理护照",
    "absent"
  ],
  [
    null,
    "医生给猫接种疫苗",
    "absent"
  ],
  [
    null,
    "河边钓鱼吃烧烤",
    "absent"
  ],
  [
    null,
    "在学校做消防演练",
    "absent"
  ],
  [
    null,
    "修理冰箱压缩机",
    "absent"
  ]
];
function run(raw,docs,cal,test){
 const lex=new Map();for(const line of raw.split(/\r?\n/)){const [s,p,w]=line.split("\t");if(p==="cmn:lemma"&&w&&w.length>=2&&w.length<=8){if(!lex.has(w))lex.set(w,new Set());lex.get(w).add(s);}}
 const norm=x=>x.replace(/[^\p{L}\p{N}]/gu,"");
 const grams=x=>{x=norm(x);return Array.from({length:Math.max(0,x.length-1)},(_,i)=>x.slice(i,i+2));};
 const terms=x=>{x=norm(x);let t=new Set();for(let i=0;i<x.length;i++)for(let j=2;j<=Math.min(8,x.length-i);j++){const w=x.slice(i,i+j);if(lex.has(w))t.add(w);}return [...t];};
 const count=xs=>{let m=new Map();for(const x of xs)m.set(x,(m.get(x)||0)+1);return m;};
 const D=docs.map(([id,x])=>({id,x,g:count(grams(x)),t:terms(x),len:grams(x).length}));
 const N=D.length,avg=D.reduce((s,d)=>s+d.len,0)/N, idf=df=>Math.log(1+(N-df+.5)/(df+.5));
 const dfG=new Map(),dfS=new Map();for(const d of D){for(const g of d.g.keys())dfG.set(g,(dfG.get(g)||0)+1);for(const s of new Set(d.t.flatMap(w=>[...lex.get(w)])))dfS.set(s,(dfS.get(s)||0)+1);}
 const pair=(a,b)=>{if(a===b)return 0;const A=lex.get(a),B=lex.get(b);let s=0;for(const v of A)if(B.has(v))s+=idf(dfS.get(v)||0);return s/Math.sqrt(A.size*B.size);};
 function active(q){const m=q.match(/^不是[^，。；]*[，,；]\s*(?:而是|是)(.+)$/);return m?m[1]:q;}
 function candidates(q){const qg=[...new Set(grams(q))],qt=terms(q);return D.map(d=>{let bm=0,ls=0;for(const g of qg){const f=d.g.get(g)||0;if(f)bm+=idf(dfG.get(g))*f*2.2/(f+1.2*(.25+.75*d.len/avg));}for(const a of qt){if(!d.t.includes(a))ls+=Math.max(0,...d.t.map(b=>pair(a,b)));}return {id:d.id,score:bm+.5*ls};}).sort((a,b)=>b.score-a.score);}
 // Query evidence is a greedy nonoverlapping partition. Matching at least two
 // spans is heuristic support, not proof of independent external facts.
 function anchors(q,d){const s=norm(q),hits=[];for(let i=0;i<s.length;){let chosen=null;for(let k=Math.min(8,s.length-i);k>=2;k--){const a=s.slice(i,i+k);if(d.x.includes(a)){chosen={a,k,type:"literal"};break;}if(lex.has(a)&&d.t.some(b=>pair(a,b)>=.5)){chosen={a,k,type:"lexical"};break;}}if(chosen){hits.push(chosen);i+=chosen.k;}else i++;}
 const unique=[...new Map(hits.map(h=>[h.a,h])).values()];return {n:unique.length,literal:unique.filter(h=>h.type==="literal").length,coverage:unique.reduce((z,h)=>z+h.k,0)/Math.max(1,s.length)};}
 function extract(rows){return rows.map(([id,q,kind])=>{const a=active(q),full=candidates(q),focus=candidates(a);const form=r=>({id:r[0].id,score:r[0].score,margin:r[0].score?(r[0].score-r[1].score)/r[0].score:0});const chosen=focus[0];return {id,q,kind,base:form(full),scope:form(focus),support:anchors(a,D.find(d=>d.id===chosen.id))};});}
 const train=extract(cal),hold=extract(test);
 const methods=["base","scope","gate"];
 function decision(x,m,p){const a=m==="base"?x.base:x.scope;return a.score>=p.score&&a.margin>=p.margin&&a.margin>1e-12&&(m!=="gate"||(x.support.n>=p.n&&x.support.coverage>=p.cov));}
 function metrics(rows,m,p){let o={positive:0,negative:0,correct:0,wrong:0,abstain:0,falseAccept:0};for(const x of rows){const accept=decision(x,m,p);const a=m==="base"?x.base:x.scope;if(x.id!==null){o.positive++;if(!accept)o.abstain++;else if(a.id===x.id)o.correct++;else o.wrong++;}else{o.negative++;if(accept)o.falseAccept++;}}return o;}
 // Same calibration false acceptance cap (1/8); deterministic grid and tie break.
 const results={};for(const m of methods){let best=null;for(const score of [0.5,1,2,3,4,6,8])for(const margin of [.10,.25,.40,.60])for(const n of m==="gate"?[2,3]:[0])for(const cov of m==="gate"?[.25,.40,.55]:[0]){const p={score,margin,n,cov},v=metrics(train,m,p);if(v.falseAccept>1)continue;const key=[v.correct,-v.wrong,-v.falseAccept,-score,-margin,-n,-cov];if(!best||key.some((k,i)=>k!==best.key[i]&&key.slice(0,i).every((a,j)=>a===best.key[j])&&k>best.key[i]))best={p,v,key};}if(!best)throw Error("no threshold");const byKind={};for(const k of [...new Set(hold.map(x=>x.kind))])byKind[k]=metrics(hold.filter(x=>x.kind===k),m,best.p);results[m]={threshold:best.p,cal:best.v,test:metrics(hold,m,best.p),byKind,errors:hold.filter(x=>decision(x,m,best.p)&&(x.id===null||(m==="base"?x.base.id:x.scope.id)!==x.id)).map(x=>({q:x.q,expected:x.id,picked:(m==="base"?x.base:x.scope).id}))};}
 if(active("不是甲，而是乙")!=="乙"||active("不能开机")!=="不能开机")throw Error("scope assertion");
 for(const r of Object.values(results)){if(r.test.correct+r.test.wrong+r.test.abstain!==r.test.positive||r.cal.falseAccept>1)throw Error("metric assertion");}
 return results;
}
const buf=readFileSync(process.argv[2]);
const sha=createHash('sha1').update('blob '+buf.length+'\0').update(buf).digest('hex');
if(sha!=='66e1993d2580281e2e5b41a2a1e76173a9aa75e6')throw Error('Unexpected blob '+sha);
console.log(JSON.stringify(run(buf.toString('utf8'),docs,cal,test),null,2));
