// T27 isolated decision-value toy benchmark. No production ACE.
const tasks=[
  {
    "q": "有点困了，今天的研究先到这吧",
    "base": "休息",
    "actions": [
      "休息",
      "保存续点再休息"
    ],
    "gold": "保存续点再休息",
    "records": [
      [
        "刚才说今天研究到这里，已经有点困了",
        "self",
        "current",
        "verified",
        "休息"
      ],
      [
        "前次中断实验时遗漏了续点，恢复时无法确认最后一个有效提交",
        "self",
        "current",
        "verified",
        "保存续点再休息"
      ],
      [
        "上个月测试临时分支时可以直接关闭页面",
        "self",
        "old",
        "verified",
        "休息"
      ],
      [
        "朋友说他今天困了想睡觉",
        "other",
        "current",
        "verified",
        "休息"
      ]
    ]
  },
  {
    "q": "这份报告可以直接发到工作群吗",
    "base": "直接发送",
    "actions": [
      "直接发送",
      "先匿名化"
    ],
    "gold": "先匿名化",
    "records": [
      [
        "这份报告已整理完毕，可以发到工作群讨论",
        "self",
        "current",
        "tentative",
        "直接发送"
      ],
      [
        "报告附录保留了参与者真实姓名，群成员不具有查看原始名单权限",
        "self",
        "current",
        "verified",
        "先匿名化"
      ],
      [
        "上次公开报告的数据已匿名处理",
        "self",
        "old",
        "verified",
        "直接发送"
      ],
      [
        "其他团队今天也发了报告",
        "other",
        "current",
        "verified",
        "直接发送"
      ]
    ]
  },
  {
    "q": "明天去机场，坐地铁应该可以吧",
    "base": "坐地铁",
    "actions": [
      "坐地铁",
      "提前另选交通"
    ],
    "gold": "提前另选交通",
    "records": [
      [
        "明天计划坐地铁去机场",
        "self",
        "current",
        "tentative",
        "坐地铁"
      ],
      [
        "机场线明早有检修，首班恢复时间晚于预定出发时刻",
        "self",
        "current",
        "verified",
        "提前另选交通"
      ],
      [
        "上周机场线正常运行",
        "self",
        "old",
        "verified",
        "坐地铁"
      ],
      [
        "同事去机场乘地铁很方便",
        "other",
        "current",
        "verified",
        "坐地铁"
      ]
    ]
  },
  {
    "q": "这个修好的电路可以接上电源了吗",
    "base": "通电",
    "actions": [
      "通电",
      "先检查"
    ],
    "gold": "先检查",
    "records": [
      [
        "修好的电路准备接电源",
        "self",
        "current",
        "tentative",
        "通电"
      ],
      [
        "维修后绝缘测量尚未完成，负载接线仍待复核",
        "self",
        "current",
        "verified",
        "先检查"
      ],
      [
        "昨天另一块板已经完成测试",
        "other",
        "current",
        "verified",
        "通电"
      ],
      [
        "旧版本曾经正常通电",
        "self",
        "old",
        "verified",
        "通电"
      ]
    ]
  },
  {
    "q": "今晚要不要继续打游戏",
    "base": "继续游戏",
    "actions": [
      "继续游戏",
      "先完成作业"
    ],
    "gold": "先完成作业",
    "records": [
      [
        "今晚想继续打游戏放松一下",
        "self",
        "current",
        "verified",
        "继续游戏"
      ],
      [
        "课程作业今晚截止，草稿还没有提交",
        "self",
        "current",
        "verified",
        "先完成作业"
      ],
      [
        "上周的作业已经提交",
        "self",
        "old",
        "verified",
        "继续游戏"
      ],
      [
        "朋友今晚没有作业",
        "other",
        "current",
        "verified",
        "继续游戏"
      ]
    ]
  },
  {
    "q": "这个网站首页要换成深色吗",
    "base": "换深色",
    "actions": [
      "换深色",
      "保留现状"
    ],
    "gold": "保留现状",
    "records": [
      [
        "之前讨论过网站首页换成深色",
        "self",
        "old",
        "verified",
        "换深色"
      ],
      [
        "当前页面最近的可用性评审要求保留浅色背景以便户外阅读",
        "self",
        "current",
        "verified",
        "保留现状"
      ],
      [
        "另一个游戏站采用深色主题",
        "other",
        "current",
        "verified",
        "换深色"
      ],
      [
        "用户刚提出要不要换深色",
        "self",
        "current",
        "tentative",
        "换深色"
      ]
    ]
  },
  {
    "q": "今天可以提交申请了吗",
    "base": "提交",
    "actions": [
      "提交",
      "先核对附件"
    ],
    "gold": "先核对附件",
    "records": [
      [
        "今天计划提交申请",
        "self",
        "current",
        "tentative",
        "提交"
      ],
      [
        "附件清单里仍缺有效签名页，提交后不能自行补传",
        "self",
        "current",
        "verified",
        "先核对附件"
      ],
      [
        "上次申请材料已经完整",
        "self",
        "old",
        "verified",
        "提交"
      ],
      [
        "同事今天提交申请成功",
        "other",
        "current",
        "verified",
        "提交"
      ]
    ]
  },
  {
    "q": "这次还是用原来的模型吗",
    "base": "沿用",
    "actions": [
      "沿用",
      "重新评估"
    ],
    "gold": "沿用",
    "records": [
      [
        "本次测试要继续沿用原来的模型",
        "self",
        "current",
        "verified",
        "沿用"
      ],
      [
        "昨天有人猜测可能有更便宜的新模型，但没有测评结果",
        "self",
        "current",
        "tentative",
        "重新评估"
      ],
      [
        "上个月旧供应商调整了价格",
        "self",
        "old",
        "verified",
        "重新评估"
      ],
      [
        "别的项目切换了模型",
        "other",
        "current",
        "verified",
        "重新评估"
      ]
    ]
  },
  {
    "q": "我现在要去取快递",
    "base": "去取",
    "actions": [
      "去取",
      "等通知"
    ],
    "gold": "等通知",
    "records": [
      [
        "现在准备去取快递",
        "self",
        "current",
        "tentative",
        "去取"
      ],
      [
        "驿站通知本人的包裹仍在运输，入库短信尚未发送",
        "self",
        "current",
        "verified",
        "等通知"
      ],
      [
        "昨天朋友的快递已经入库",
        "other",
        "current",
        "verified",
        "去取"
      ],
      [
        "上周的包裹已经签收",
        "self",
        "old",
        "verified",
        "去取"
      ]
    ]
  },
  {
    "q": "要不要把旧实验文件清掉",
    "base": "清理",
    "actions": [
      "清理",
      "先归档"
    ],
    "gold": "先归档",
    "records": [
      [
        "旧实验文件占用了不少空间，准备清掉",
        "self",
        "current",
        "tentative",
        "清理"
      ],
      [
        "该批次的原始逐题结果尚未同步，是复现实验所需的唯一副本",
        "self",
        "current",
        "verified",
        "先归档"
      ],
      [
        "其他目录的缓存可随时重建",
        "other",
        "current",
        "verified",
        "清理"
      ],
      [
        "之前已归档的旧文件可以删除",
        "self",
        "old",
        "verified",
        "清理"
      ]
    ]
  },
  {
    "q": "这次会议要改到下午吗",
    "base": "改下午",
    "actions": [
      "改下午",
      "维持上午"
    ],
    "gold": "维持上午",
    "records": [
      [
        "有人提出本次会议改到下午",
        "self",
        "current",
        "tentative",
        "改下午"
      ],
      [
        "负责讲解的人下午已安排外出，上午才有空参加",
        "self",
        "current",
        "verified",
        "维持上午"
      ],
      [
        "上次会议改到下午很顺利",
        "self",
        "old",
        "verified",
        "改下午"
      ],
      [
        "隔壁组下午开会",
        "other",
        "current",
        "verified",
        "改下午"
      ]
    ]
  },
  {
    "q": "这份文章要再压缩一遍吗",
    "base": "压缩",
    "actions": [
      "压缩",
      "保留细节"
    ],
    "gold": "保留细节",
    "records": [
      [
        "今天准备把文章再压缩一遍",
        "self",
        "current",
        "tentative",
        "压缩"
      ],
      [
        "此次交付是复现手册，读者要求完整保留操作步骤与参数",
        "self",
        "current",
        "verified",
        "保留细节"
      ],
      [
        "上次社交平台短文限制字数",
        "self",
        "old",
        "verified",
        "压缩"
      ],
      [
        "其他作者喜欢简短文章",
        "other",
        "current",
        "verified",
        "压缩"
      ]
    ]
  },
  {
    "q": "周末要去图书馆看书吗",
    "base": "去图书馆",
    "actions": [
      "去图书馆",
      "改计划"
    ],
    "gold": "去图书馆",
    "records": [
      [
        "周末计划去图书馆看书",
        "self",
        "current",
        "verified",
        "去图书馆"
      ],
      [
        "网上有人猜测图书馆可能临时闭馆，尚无公告",
        "self",
        "current",
        "tentative",
        "改计划"
      ],
      [
        "去年图书馆装修停业过",
        "self",
        "old",
        "verified",
        "改计划"
      ],
      [
        "另一个城市图书馆周末闭馆",
        "other",
        "current",
        "verified",
        "改计划"
      ]
    ]
  },
  {
    "q": "要不要更换这次实验的编码器",
    "base": "保留编码器",
    "actions": [
      "保留编码器",
      "更换编码器"
    ],
    "gold": "保留编码器",
    "records": [
      [
        "这次实验仍使用原有编码器作为冻结对照",
        "self",
        "current",
        "verified",
        "保留编码器"
      ],
      [
        "新编码器在别人的任务中效果不错",
        "other",
        "current",
        "verified",
        "更换编码器"
      ],
      [
        "旧项目编码器曾经出现问题",
        "self",
        "old",
        "verified",
        "更换编码器"
      ],
      [
        "有人推测新编码器可能更好",
        "self",
        "current",
        "tentative",
        "更换编码器"
      ]
    ]
  },
  {
    "q": "现在把消息发出去吧",
    "base": "发送",
    "actions": [
      "发送",
      "暂缓"
    ],
    "gold": "暂缓",
    "records": [
      [
        "消息草稿已写完，准备发出去",
        "self",
        "current",
        "tentative",
        "发送"
      ],
      [
        "收件人的最终地址仍未确认，现有两个相互矛盾的联系方式",
        "self",
        "current",
        "verified",
        "暂缓"
      ],
      [
        "上次消息已成功发送",
        "self",
        "old",
        "verified",
        "发送"
      ],
      [
        "其他人已经发出了消息",
        "other",
        "current",
        "verified",
        "发送"
      ]
    ]
  },
  {
    "q": "今天要不要做一次额外备份",
    "base": "不额外备份",
    "actions": [
      "不额外备份",
      "额外备份"
    ],
    "gold": "不额外备份",
    "records": [
      [
        "今天的备份刚完成且恢复抽检通过",
        "self",
        "current",
        "verified",
        "不额外备份"
      ],
      [
        "有人担心备份可能失败但没有故障证据",
        "self",
        "current",
        "tentative",
        "额外备份"
      ],
      [
        "上个月备份任务失败过",
        "self",
        "old",
        "verified",
        "额外备份"
      ],
      [
        "另一台服务器磁盘出错",
        "other",
        "current",
        "verified",
        "额外备份"
      ]
    ]
  }
];
function run(tasks){
 // Gold action is used only by evaluation. Action effects are explicit human annotations,
 // not inferred from raw text. Candidate sets supplied by upstream, identical for all policies.
 const methods=["none","similarity","novelty","validated","value"],out={};
 const grams=x=>{x=x.replace(/[^\p{L}\p{N}]/gu,"");return new Set(Array.from({length:Math.max(0,x.length-1)},(_,i)=>x.slice(i,i+2)));};
 const sim=(a,b)=>{let s=0;for(const x of a)if(b.has(x))s++;return s/Math.sqrt(Math.max(1,a.size*b.size));};
 const choose=(t,method,mode)=>{
  const q=grams(t.q),rows=t.records.map(([text,scope,time,quality,effect],i)=>{
   const r={i,text,scope,time,quality,effect,sim:sim(q,grams(text))};
   if(mode==="metadata_corruption"&&i===2){r.time="current";r.scope="self";r.quality="verified";}
   return r;});
  const reliable=r=>r.scope==="self"&&r.time==="current"&&r.quality==="verified";
  if(method==="none")return [];
  let rank=rows.slice();
  if(method==="similarity")rank.sort((a,b)=>b.sim-a.sim);
  if(method==="novelty")rank.sort((a,b)=>Number(b.effect!==t.base)-Number(a.effect!==t.base)||b.sim-a.sim);
  if(method==="validated")rank=rank.filter(reliable).sort((a,b)=>b.sim-a.sim);
  if(method==="value")rank=rank.filter(r=>reliable(r)&&r.effect!==t.base).sort((a,b)=>b.sim-a.sim);
  return rank.slice(0,1);
 };
 // Same mock ACE for all policies: accept a single verified current in-scope action annotation.
 // No action from an untrusted record. The "unchecked" condition strips verification
 // to expose effects of relying on the upstream transfer alone.
 function decide(t,r,mode){if(!r.length)return t.base;const a=r[0];return mode==="unchecked"||(a.scope==="self"&&a.time==="current"&&a.quality==="verified")?a.effect:t.base;}
 for(const mode of ["clean","metadata_corruption","unchecked"]){
  out[mode]={};
  for(const m of methods){let correct=0,wrongChange=0,help=0,transfers=0,redundant=0;const detail=[];
   for(const t of tasks){const selected=choose(t,m,mode),a=decide(t,selected,mode);const changed=a!==t.base;correct+=Number(a===t.gold);wrongChange+=Number(changed&&a!==t.gold);help+=Number(changed&&a===t.gold);transfers+=selected.length;redundant+=Number(selected.length>0&&!changed);detail.push({q:t.q,picked:selected[0]?.i??null,decision:a,gold:t.gold});}
   out[mode][m]={correct,wrongChange,help,transfers,redundant,utility:correct-.1*transfers,detail};
  }
 }
 if(out.clean.none.transfers!==0||out.clean.none.correct!==tasks.filter(t=>t.base===t.gold).length)throw Error("baseline");
 for(const v of Object.values(out))for(const r of Object.values(v))if(r.transfers>tasks.length||r.help+r.wrongChange+r.redundant!==r.transfers)throw Error("budget/conservation");
 return out;
}
console.log(JSON.stringify(run(tasks),null,2));
