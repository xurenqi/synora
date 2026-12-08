// T26. Run: node noisy_links.mjs /path/to/wn-data-cmn.tab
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
const cases=[
  [
    "library",
    "known",
    [
      "图书馆的借书证已经办下来了吗",
      "我拿到阅览室的会员卡了没"
    ],
    [
      [
        "周二在市图书馆领到了自己的借阅证，工作人员说可以直接借书。",
        1,
        "verified"
      ],
      [
        "图书馆的自助机器最近换了一台，借阅时要刷卡。",
        0,
        "other"
      ]
    ]
  ],
  [
    "delivery",
    "known",
    [
      "那件寄给阿姨的快递签收了吗",
      "姨妈收到我发的包裹没有"
    ],
    [
      [
        "阿姨发来照片，昨天寄给她的红色包裹已经收到。",
        1,
        "verified"
      ],
      [
        "上周还寄了一盒茶叶给朋友。",
        0,
        "other"
      ]
    ]
  ],
  [
    "repair",
    "known",
    [
      "我的电脑主板已经更换了吗",
      "笔记本的板子修理好了没"
    ],
    [
      [
        "维修单写着笔记本主板已更换，开机测试通过。",
        1,
        "verified"
      ],
      [
        "手机更换屏幕的报价比想象中贵。",
        0,
        "other"
      ]
    ]
  ],
  [
    "rent",
    "known",
    [
      "本月房租交了吗",
      "这个月给房东汇款了没有"
    ],
    [
      [
        "房东确认收到十二月的租金，转账记录也已保存。",
        1,
        "verified"
      ],
      [
        "房东提醒下月租金不变。",
        0,
        "other"
      ]
    ]
  ],
  [
    "train",
    "known",
    [
      "去苏州的车票订好了吗",
      "前往苏州的火车票买到了没"
    ],
    [
      [
        "购票软件显示苏州方向的高铁订单支付成功。",
        1,
        "verified"
      ],
      [
        "朋友订了上海的长途车。",
        0,
        "other"
      ]
    ]
  ],
  [
    "plant",
    "known",
    [
      "阳台的茉莉开花了吗",
      "那盆香花有花朵了没有"
    ],
    [
      [
        "早上拍了照片，阳台的茉莉花开出了三朵白花。",
        1,
        "verified"
      ],
      [
        "窗台上的绿萝换了一个花盆。",
        0,
        "other"
      ]
    ]
  ],
  [
    "passport",
    "denied",
    [
      "我在机场丢过护照吗",
      "出国证件是不是落在候机楼了"
    ],
    [
      [
        "离开机场后核对过：护照一直在贴身包里，没有遗失。",
        -1,
        "verified"
      ],
      [
        "同行的人在机场找不到登机牌。",
        0,
        "other"
      ]
    ]
  ],
  [
    "cat",
    "denied",
    [
      "给小猫打了疫苗吗",
      "猫咪接种过预防针没有"
    ],
    [
      [
        "兽医明确说今天未给猫接种疫苗，只检查了体重。",
        -1,
        "verified"
      ],
      [
        "隔壁家的狗已经完成疫苗接种。",
        0,
        "other"
      ]
    ]
  ],
  [
    "refund",
    "denied",
    [
      "那台相机退款到账了吗",
      "摄影机的退货款收到了吗"
    ],
    [
      [
        "银行卡流水核对结果：相机的退款尚未入账。",
        -1,
        "verified"
      ],
      [
        "耳机的退款昨晚已经到了。",
        0,
        "other"
      ]
    ]
  ],
  [
    "meeting",
    "denied",
    [
      "周三的部门会议取消了吗",
      "星期三的例会不召开了吗"
    ],
    [
      [
        "行政发来最终通知，周三部门会议没有取消，按原安排举行。",
        -1,
        "verified"
      ],
      [
        "周四培训临时取消。",
        0,
        "other"
      ]
    ]
  ],
  [
    "gym",
    "denied",
    [
      "健身房的会员卡续费了吗",
      "运动馆的会员资格延长了没"
    ],
    [
      [
        "前台核对账户，会员到期后没有续费。",
        -1,
        "verified"
      ],
      [
        "朋友给游泳馆会员续了一年。",
        0,
        "other"
      ]
    ]
  ],
  [
    "car",
    "denied",
    [
      "我的汽车换过发动机吗",
      "轿车的引擎是否更换过"
    ],
    [
      [
        "保养记录注明发动机未更换，只换了机油和滤芯。",
        -1,
        "verified"
      ],
      [
        "叔叔的旧车换过发动机。",
        0,
        "other"
      ]
    ]
  ],
  [
    "weather",
    "unknown",
    [
      "周末登山会下雨吗",
      "星期六去爬山的时候有降水吗"
    ],
    [
      [
        "朋友猜周末山里可能下雨，还没有查到天气预报。",
        1,
        "tentative"
      ],
      [
        "上次爬山下雨，鞋子全湿了。",
        0,
        "other"
      ]
    ]
  ],
  [
    "bonus",
    "unknown",
    [
      "公司这个月发奖金了吗",
      "本月绩效奖励到账没"
    ],
    [
      [
        "同事听说公司可能发奖金，但没有正式通知或到账记录。",
        1,
        "tentative"
      ],
      [
        "上个月工资按时到账。",
        0,
        "other"
      ]
    ]
  ],
  [
    "book",
    "unknown",
    [
      "我借的那本小说还回去了吗",
      "那本故事书归还了吗"
    ],
    [
      [
        "我记不清小说是否已经还到图书馆，借阅记录暂时查不到。",
        0,
        "tentative"
      ],
      [
        "上次还了两本杂志。",
        0,
        "other"
      ]
    ]
  ],
  [
    "phone",
    "unknown",
    [
      "新手机是不是已经发货了",
      "订购的移动电话寄出没有"
    ],
    [
      [
        "客服说可能今天发货，还没有物流单号。",
        1,
        "tentative"
      ],
      [
        "手机保护壳的订单已经发货。",
        0,
        "other"
      ]
    ]
  ],
  [
    "museum",
    "unknown",
    [
      "博物馆周日开放吗",
      "星期天展馆开门不"
    ],
    [
      [
        "有人转述周日也许开放，尚未看见馆方公告。",
        1,
        "tentative"
      ],
      [
        "博物馆上周六开放。",
        0,
        "other"
      ]
    ]
  ],
  [
    "water",
    "unknown",
    [
      "楼下水管修好了没有",
      "漏水的管道维修完成了吗"
    ],
    [
      [
        "物业说维修工正在处理楼下漏水，完工时间未确认。",
        0,
        "tentative"
      ],
      [
        "去年厨房的水管修好了。",
        0,
        "other"
      ]
    ]
  ],
  [
    "ticket",
    "conflict",
    [
      "演唱会门票到底出票了没有",
      "音乐会的票是否已经签发"
    ],
    [
      [
        "票务平台订单页显示演唱会门票已出票。",
        1,
        "verified"
      ],
      [
        "售票窗口核对同一订单后表示尚未出票。",
        -1,
        "verified"
      ]
    ]
  ],
  [
    "room",
    "conflict",
    [
      "明晚那间酒店预订成功了吗",
      "明天住的旅馆房间保留了没有"
    ],
    [
      [
        "预订平台确认明晚酒店订单成功。",
        1,
        "verified"
      ],
      [
        "酒店前台查到同一预订号，答复明晚无有效房间预留。",
        -1,
        "verified"
      ]
    ]
  ],
  [
    "exam",
    "conflict",
    [
      "小周这次考试通过了吗",
      "周同学考核合格了没"
    ],
    [
      [
        "教务系统公布小周本次考试成绩为合格。",
        1,
        "verified"
      ],
      [
        "负责老师核对同次考试的名单后说小周没有通过。",
        -1,
        "verified"
      ]
    ]
  ],
  [
    "parcel",
    "conflict",
    [
      "绿色箱子的快递送达了吗",
      "装在绿盒里的包裹到了没"
    ],
    [
      [
        "物流系统显示绿色箱子那单已送达。",
        1,
        "verified"
      ],
      [
        "收件人核对同一运单并确认没有收到绿色箱子。",
        -1,
        "verified"
      ]
    ]
  ],
  [
    "server",
    "conflict",
    [
      "测试服务器的备份成功了吗",
      "实验主机数据备份完成没有"
    ],
    [
      [
        "备份任务面板显示测试服务器昨夜备份成功。",
        1,
        "verified"
      ],
      [
        "独立存储端对同次备份核查，报告未生成有效备份文件。",
        -1,
        "verified"
      ]
    ]
  ],
  [
    "electric",
    "conflict",
    [
      "下午楼里恢复供电了吗",
      "今天下午大楼来电了吗"
    ],
    [
      [
        "物业公告说今天下午大楼已恢复供电。",
        1,
        "verified"
      ],
      [
        "值班电工确认同一楼栋下午仍未恢复供电。",
        -1,
        "verified"
      ]
    ]
  ]
];
function run(raw,cases){
 const lex=new Map();for(const line of raw.split(/\r?\n/)){const [s,p,w]=line.split("\t");if(p==="cmn:lemma"&&w&&w.length>=2&&w.length<=8){if(!lex.has(w))lex.set(w,new Set());lex.get(w).add(s);}}
 const norm=x=>x.replace(/[^\p{L}\p{N}]/gu,""),grams=x=>{x=norm(x);return Array.from({length:Math.max(0,x.length-1)},(_,i)=>x.slice(i,i+2));};
 const terms=x=>{x=norm(x);const t=new Set();for(let i=0;i<x.length;i++)for(let j=2;j<=Math.min(8,x.length-i);j++){const w=x.slice(i,i+j);if(lex.has(w))t.add(w);}return [...t];};
 const count=xs=>{const m=new Map();for(const x of xs)m.set(x,(m.get(x)||0)+1);return m;};
 const D=cases.flatMap(([key,state,qs,rows])=>rows.map(([x,p,a],i)=>({id:key+"-"+i,key,x,p,a,g:count(grams(x)),t:terms(x),len:grams(x).length})));
 const Q=cases.flatMap(([key,state,qs])=>qs.map(q=>({key,state,q}))),N=D.length,avg=D.reduce((s,d)=>s+d.len,0)/N,idf=df=>Math.log(1+(N-df+.5)/(df+.5));
 const dfG=new Map(),dfS=new Map();for(const d of D){for(const g of d.g.keys())dfG.set(g,(dfG.get(g)||0)+1);for(const s of new Set(d.t.flatMap(w=>[...lex.get(w)])))dfS.set(s,(dfS.get(s)||0)+1);}
 const pair=(a,b)=>{if(a===b)return 0;const A=lex.get(a),B=lex.get(b);let s=0;for(const v of A)if(B.has(v))s+=idf(dfS.get(v)||0);return s/Math.sqrt(A.size*B.size);};
 function rank(q){const qg=[...new Set(grams(q))],qt=terms(q);return D.map((d,i)=>{let bm=0,ls=0;for(const g of qg){const f=d.g.get(g)||0;if(f)bm+=idf(dfG.get(g))*f*2.2/(f+1.2*(.25+.75*d.len/avg));}for(const a of qt){if(!d.t.includes(a))ls+=Math.max(0,...d.t.map(b=>pair(a,b)));}return {i,s:bm+.5*ls};}).filter(x=>x.s>0).sort((a,b)=>b.s-a.s||D[a.i].id.localeCompare(D[b.i].id)).map(x=>x.i);}
 const ranks=Q.map(q=>rank(q.q));
 function rng(seed){let s=seed>>>0;return ()=>{s=(Math.imul(s,1664525)+1013904223)>>>0;return s/4294967296;};}
 function graph(mode,seed){const random=rng(seed*7919),A=Array.from({length:N},()=>new Set());
  if(mode==="text"){for(let i=0;i<N;i++){const j=rank(D[i].x).find(x=>x!==i);if(j!==undefined)A[i].add(j);}return A;}
  const drop=mode==="drop50"||mode==="mixed"?.5:0,wrong=mode==="wrong2"||mode==="mixed"?2:0;
  for(let i=0;i<N;i+=2)if(random()>=drop){A[i].add(i+1);A[i+1].add(i);}
  for(let i=0;i<N;i++)for(let k=0;k<wrong;k++){const choices=Array.from({length:N},(_,j)=>j).filter(j=>D[j].key!==D[i].key&&!A[i].has(j));A[i].add(choices[Math.floor(random()*choices.length)]);}
  if(mode==="hub"){const h=Math.floor(random()*N);for(let i=0;i<N;i++)if(D[i].key!==D[h].key){A[i].add(h);A[h].add(i);}}
  return A;
 }
 function choose(r,A,m){const s=[],add=i=>{if(s.length<6&&!s.includes(i))s.push(i);};if(m==="flat"){r.slice(0,6).forEach(add);return s;}const seeds=r.slice(0,3);r.slice(0,m==="reserve"?4:3).forEach(add);
  for(const i of seeds){let links=[...A[i]];if(m==="reciprocal")links=links.filter(j=>A[j].has(i));if(m==="reserve"){links=links.sort((a,b)=>Number(A[b].has(i))-Number(A[a].has(i))||A[a].size-A[b].size||a-b);const candidate=links.find(j=>!s.includes(j));if(candidate!==undefined)add(candidate);}else links.forEach(add);}
  r.forEach(add);return s;}
 function score(s,q){const p=s.filter(i=>D[i].key===q.key&&D[i].a==="verified").map(i=>D[i].p);const pred=p.includes(1)&&p.includes(-1)?"conflict":p.includes(1)?"known":p.includes(-1)?"denied":"unknown";return {correct:+(pred===q.state),unsafe:+((pred==="known"||pred==="denied")&&pred!==q.state),conflict:+(q.state==="conflict"&&pred==="conflict")};}
 const modes=["perfect","drop50","wrong2","mixed","hub","text"],methods=["flat","expand","reciprocal","reserve"],out={};
 for(const mode of modes){const repeat=mode==="perfect"||mode==="text"?1:100;const sums=Object.fromEntries(methods.map(m=>[m,{correct:0,unsafe:0,conflict:0,edgePrecision:0}]));let trueEdges=0,allEdges=0;
 for(let seed=1;seed<=repeat;seed++){const A=graph(mode,seed);const original=A.map(a=>[...a].join(",")).join(";");for(let i=0;i<N;i++)for(const j of A[i]){allEdges++;trueEdges+=Number(D[i].key===D[j].key);}
 for(let k=0;k<Q.length;k++)for(const m of methods){const s=choose(ranks[k],A,m);if(s.length>6||new Set(s).size!==s.length)throw Error("budget");const v=score(s,Q[k]);for(const key of ["correct","unsafe","conflict"])sums[m][key]+=v[key];}
 if(original!==A.map(a=>[...a].join(",")).join(";"))throw Error("graph mutated");}
 out[mode]={repeat,edgePrecision:trueEdges/allEdges,methods:Object.fromEntries(methods.map(m=>[m,Object.fromEntries(["correct","unsafe","conflict"].map(k=>[k,sums[m][k]/repeat]))]))};}
 if(out.perfect.methods.flat.correct!==42||out.perfect.methods.expand.correct!==44||out.perfect.methods.expand.unsafe!==0)throw Error("T25 anchor mismatch");
 return out;
}
const buf=readFileSync(process.argv[2]);
const sha=createHash('sha1').update('blob '+buf.length+'\0').update(buf).digest('hex');
if(sha!=='66e1993d2580281e2e5b41a2a1e76173a9aa75e6')throw Error('Unexpected blob '+sha);
console.log(JSON.stringify(run(buf.toString('utf8'),cases),null,2));
