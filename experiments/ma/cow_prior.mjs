// T20: actual COW lexicon; supplied file must match Git blob 66e1993d2580281e2e5b41a2a1e76173a9aa75e6.
// Run: node cow_prior.mjs /path/to/wn-data-cmn.tab
// Source: https://github.com/omwn/omw-data/tree/main/wns/cow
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
const dataset=[
  [
    "e01",
    [
      "医生",
      "医院",
      "手术"
    ],
    [
      [
        "大夫",
        "医院"
      ],
      [
        "医师",
        "开刀"
      ],
      [
        "医生",
        "手术"
      ]
    ]
  ],
  [
    "e02",
    [
      "电脑",
      "维修",
      "主板"
    ],
    [
      [
        "计算机",
        "修理"
      ],
      [
        "电脑",
        "主板"
      ]
    ]
  ],
  [
    "e03",
    [
      "自行车",
      "轮胎",
      "公园"
    ],
    [
      [
        "单车",
        "车胎"
      ],
      [
        "自行车",
        "公园"
      ]
    ]
  ],
  [
    "e04",
    [
      "出租车",
      "机场",
      "行李"
    ],
    [
      [
        "的士",
        "行李"
      ],
      [
        "计程车",
        "机场"
      ],
      [
        "出租车",
        "机场"
      ]
    ]
  ],
  [
    "e05",
    [
      "土豆",
      "炒菜",
      "厨房"
    ],
    [
      [
        "马铃薯",
        "厨房"
      ],
      [
        "洋芋",
        "炒菜"
      ],
      [
        "土豆",
        "厨房"
      ]
    ]
  ],
  [
    "e06",
    [
      "番茄",
      "鸡蛋",
      "晚餐"
    ],
    [
      [
        "西红柿",
        "鸡蛋"
      ],
      [
        "番茄",
        "晚餐"
      ]
    ]
  ],
  [
    "e07",
    [
      "月亮",
      "摄影",
      "山顶"
    ],
    [
      [
        "月球",
        "拍照"
      ],
      [
        "月亮",
        "山顶"
      ]
    ]
  ],
  [
    "e08",
    [
      "警察",
      "车站",
      "钱包"
    ],
    [
      [
        "公安",
        "钱包"
      ],
      [
        "警察",
        "车站"
      ]
    ]
  ],
  [
    "e09",
    [
      "汽车",
      "发动机",
      "车库"
    ],
    [
      [
        "轿车",
        "引擎"
      ],
      [
        "汽车",
        "车库"
      ]
    ]
  ],
  [
    "e10",
    [
      "图书馆",
      "借书",
      "雨天"
    ],
    [
      [
        "阅览室",
        "借阅"
      ],
      [
        "图书馆",
        "雨天"
      ]
    ]
  ],
  [
    "e11",
    [
      "银行",
      "存款",
      "柜台"
    ],
    [
      [
        "银行",
        "储蓄"
      ],
      [
        "银行",
        "柜台"
      ]
    ]
  ],
  [
    "e12",
    [
      "河岸",
      "钓鱼",
      "夕阳"
    ],
    [
      [
        "岸边",
        "垂钓"
      ],
      [
        "河岸",
        "夕阳"
      ]
    ]
  ],
  [
    "e13",
    [
      "苹果",
      "水果",
      "超市"
    ],
    [
      [
        "苹果",
        "水果"
      ],
      [
        "果子",
        "超市"
      ]
    ]
  ],
  [
    "e14",
    [
      "苹果",
      "手机",
      "屏幕"
    ],
    [
      [
        "苹果",
        "手机"
      ],
      [
        "智能手机",
        "显示屏"
      ]
    ]
  ],
  [
    "e15",
    [
      "鼠标",
      "键盘",
      "游戏"
    ],
    [
      [
        "滑鼠",
        "键盘"
      ],
      [
        "鼠标",
        "游戏"
      ]
    ]
  ],
  [
    "e16",
    [
      "老鼠",
      "粮食",
      "仓库"
    ],
    [
      [
        "耗子",
        "仓库"
      ],
      [
        "老鼠",
        "粮食"
      ]
    ]
  ],
  [
    "e17",
    [
      "篮球",
      "球场",
      "比赛"
    ],
    [
      [
        "篮球",
        "竞赛"
      ],
      [
        "篮球",
        "球场"
      ]
    ]
  ],
  [
    "e18",
    [
      "足球",
      "球场",
      "训练"
    ],
    [
      [
        "足球",
        "练习"
      ],
      [
        "足球",
        "球场"
      ]
    ]
  ],
  [
    "e19",
    [
      "医生",
      "处方",
      "药店"
    ],
    [
      [
        "医师",
        "药房"
      ],
      [
        "医生",
        "处方"
      ]
    ]
  ],
  [
    "e20",
    [
      "电脑",
      "软件",
      "安装"
    ],
    [
      [
        "计算机",
        "程序"
      ],
      [
        "电脑",
        "安装"
      ]
    ]
  ],
  [
    "e21",
    [
      "杜鹃",
      "鸟类",
      "山林"
    ],
    [
      [
        "布谷鸟",
        "山林"
      ],
      [
        "杜鹃",
        "鸟类"
      ]
    ]
  ],
  [
    "e22",
    [
      "杜鹃",
      "花卉",
      "阳台"
    ],
    [
      [
        "映山红",
        "阳台"
      ],
      [
        "杜鹃",
        "花卉"
      ]
    ]
  ],
  [
    "e23",
    [
      "手表",
      "电池",
      "商店"
    ],
    [
      [
        "腕表",
        "电池"
      ],
      [
        "手表",
        "商店"
      ]
    ]
  ],
  [
    "e24",
    [
      "钟表",
      "维修",
      "墙壁"
    ],
    [
      [
        "时钟",
        "修理"
      ],
      [
        "钟表",
        "墙壁"
      ]
    ]
  ]
];
const negative=[
  [
    "苹果"
  ],
  [
    "杜鹃"
  ],
  [
    "医生"
  ],
  [
    "电脑"
  ],
  [
    "球场"
  ],
  [
    "火山",
    "喷发"
  ],
  [
    "海豚",
    "潜水"
  ],
  [
    "律师",
    "法院"
  ],
  [
    "小提琴",
    "音乐会"
  ],
  [
    "地震",
    "避难"
  ],
  [
    "飞机",
    "驾驶员"
  ],
  [
    "西瓜",
    "甜点"
  ]
];
function experiment(raw, dataset, negative) {
  const byWord=new Map(), bySense=new Map(); let rows=0;
  for(const line of raw.split(/\r?\n/)){const [s,p,w]=line.split("\t");if(p!=="cmn:lemma"||!w)continue;rows++;if(!byWord.has(w))byWord.set(w,new Set());if(!bySense.has(s))bySense.set(s,new Set());byWord.get(w).add(s);bySense.get(s).add(w);}
  const senses=w=>byWord.get(w)||new Set();
  const overlap=(a,b)=>{let n=0;for(const s of a)if(b.has(s))n++;return n;};
  const grams=w=>new Set([...w].slice(0,-1).map((c,i)=>c+[...w][i+1]));
  const pair=(a,b,kind)=>{if(a===b)return 1;if(kind==="exact")return 0; if(kind==="char"){const x=grams(a),y=grams(b),n=overlap(x,y);return n? n/(x.size+y.size-n):0;} const x=senses(a),y=senses(b),n=overlap(x,y);return n?(kind==="hard"?1:0.8*n/Math.sqrt(x.size*y.size)):0;};
  const queries=dataset.flatMap(([id,words,qs])=>qs.map(q=>({id,q,kind:q.every(w=>words.includes(w))?"exact":"paraphrase"}))).concat(negative.map(q=>({id:null,q,kind:"negative"})));
  const result={};const details=[];
  for(const kind of ["exact","char","hard","soft"]){
    const out={};for(const t of ["exact","paraphrase","negative"])out[t]={n:0,correct:0,wrong:0,abstain:0,top3:0};
    for(const {id,q,kind:t} of queries){const scored=dataset.map(([eid,ws])=>[eid,q.reduce((sum,w)=>sum+Math.max(...ws.map(v=>pair(w,v,kind))),0)/q.length]).sort((a,b)=>b[1]-a[1]);const best=scored[0],second=scored[1];const accepted=best[1]>=0.30&&best[1]-second[1]>=0.10-1e-12;const z=out[t];z.n++;if(id&&scored.findIndex(v=>v[0]===id)>=0){const score=scored.find(v=>v[0]===id)[1];if(score>0&&scored.filter(v=>v[1]>=score-1e-12).length<=3)z.top3++;}if(!accepted)z.abstain++;else if(best[0]===id)z.correct++;else z.wrong++;details.push({kind,t,id,q,best:best[0],score:best[1],margin:best[1]-second[1],accepted});}
    result[kind]=out;
  }
  const degree=[...byWord.values()].map(x=>x.size).sort((a,b)=>a-b);
  const quant=(a,p)=>a[Math.floor((a.length-1)*p)];
  const neighbors=w=>{const x=new Set();for(const s of senses(w))for(const v of bySense.get(s))if(v!==w)x.add(v);return x;};
  const expansion= [...byWord.keys()].sort().filter((w,i)=>i%101===0).map(w=>{const one=neighbors(w),two=new Set(one);for(const a of one)for(const b of neighbors(a))if(b!==w)two.add(b);return [one.size,two.size];});
  const a=expansion.map(x=>x[0]).sort((a,b)=>a-b),b=expansion.map(x=>x[1]).sort((a,b)=>a-b);
  const stats={rows,words:byWord.size,senses:bySense.size,polysemous:degree.filter(v=>v>1).length,degreeP95:quant(degree,.95),maxDegree:degree.at(-1),sample:expansion.length,oneHop:[quant(a,.5),quant(a,.95),a.at(-1)],twoHop:[quant(b,.5),quant(b,.95),b.at(-1)],queryOOV:[...new Set(queries.flatMap(x=>x.q))].filter(w=>!byWord.has(w))};
  if(Object.values(result).some(r=>Object.values(r).some(x=>x.correct+x.wrong+x.abstain!==x.n)))throw Error("count invariant");
  if(pair("不存在的测试词","不存在的测试词","soft")!==1||pair("不存在的测试词","另一个不存在词","soft")!==0)throw Error("OOV invariant");
  return {stats,result,details};
}
const buf=readFileSync(process.argv[2]);
const sha=createHash('sha1').update('blob '+buf.length+'\0').update(buf).digest('hex');
if(sha!== '66e1993d2580281e2e5b41a2a1e76173a9aa75e6')throw Error('Unexpected dictionary blob: '+sha);
console.log(JSON.stringify(experiment(buf.toString('utf8'),dataset,negative),null,2));
