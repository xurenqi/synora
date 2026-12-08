import {maCues,maSignals} from '../../../rebuild/ma_runtime/dsh_ma.mjs';
function experiment(maCues,maSignals){
 const topics=[
 ["钢笔","签字","速记","签文件","随手记录","蓝墨水","黑墨水"],
 ["台灯","阅读","维修","看书","修东西","暖光","冷光"],
 ["外套","骑车","散步","骑行","走路","防风衣","针织衫"],
 ["杯子","热饮","冷饮","喝热水","喝冰水","陶瓷杯","玻璃杯"],
 ["手表","游泳","开会","下水","会议","潜水表","机械表"],
 ["相册","家庭","同事","家人","工作伙伴","木质封面","皮质封面"],
 ["雨伞","旅行","上班","出游","通勤","折叠伞","长柄伞"],
 ["手套","园艺","清洁","种花","打扫","棉布","橡胶"],
 ["吉他","练习","演出","练琴","登台","尼龙弦","钢弦"],
 ["鼠标","设计","竞技","做图","打比赛","轨迹球","无线鼠标"],
 ["香水","约会","日常","见面","平时","木质调","柑橘调"],
 ["枕头","午睡","夜间","午休","晚上","记忆棉","乳胶"],
 ["水壶","登山","健身","爬山","运动","保温壶","塑料瓶"],
 ["地毯","客厅","书房","起居室","阅读室","羊毛","棉麻"],
 ["行李箱","出差","度假","商务旅行","休假","二十寸","二十八寸"],
 ["自行车","山地","城市","山路","市区","硬尾车","折叠车"],
 ["袜子","冬天","夏天","寒冷","炎热","羊毛袜","薄棉袜"],
 ["电池","遥控器","玩具","遥控","儿童玩具","碱性","充电"],
 ["眼镜","开车","看书","驾驶","阅读","偏光镜","老花镜"],
 ["餐具","露营","宴客","野炊","招待","钛合金","瓷器"],
 ["植物","阳台","室内","露台","屋里","月季","绿萝"],
 ["麦克风","播客","唱歌","录节目","歌唱","动圈","电容"],
 ["手电","夜跑","停电","夜间运动","断电","头灯","充电手电"],
 ["收纳盒","衣物","零件","衣服","螺丝","布盒","透明盒"]
 ];
 const splits={train:topics.slice(0,8),dev:topics.slice(8,16),test:topics.slice(16)};
 const modes=["A","G","P"];
 const rank=(a)=>a.sort((x,y)=>y.score-x.score||x.id.localeCompare(y.id));
 const overlap=(q,s)=>{const a=maCues(q),b=new Set(maCues(s));return a.filter(v=>b.has(v)).length/(a.length||1);};
 const data={};
 for(const [split,ts] of Object.entries(splits)){
  const rows=[],cases=[];
  for(let j=0;j<ts.length;j++){
   const [topic,a,b,aa,bb,fa,fb]=ts[j];const id=`${j}-`,add=(suffix,text,parent="",day=1)=>rows.push({id:id+suffix,text,parent:parent?id+parent:"",day});
   add("aq",`我们聊${a}用的${topic}。`);add("a",`我在${a}时用${fa}。`,"aq",1.01);add("ack","知道了。","a",1.02);
   add("bq",`说起${b}场合的${topic}。`,"",1.1);add("b",`我在${b}时用${fb}。`,"bq",1.11);
   add("friend",`朋友说${a}用的${topic}要买新款。`,"",1.2);
   add("old",`我以前的${topic}颜色是蓝色。`,"",1.3);
   add("new",`我换了${topic}，现在是绿色，不是蓝色。`,"",1.4);
   const e=(kind,q,targets,visible=[])=>cases.push({split,topic,kind,q,targets:targets.map(x=>id+x),visible:visible.map(x=>id+x)});
   e("direct",`我${a}用的${topic}是什么？`,["a"]);
   e("linked",`记得${b}场合的${topic}吗？`,["b"]);
   e("alias",`我${aa}用的${topic}是哪种？`,["a"]);
   e("alias",`好像说过${bb}用的${topic}？`,["b"]);
   e("current",`我现在的${topic}是什么颜色？`,["new"]);
   e("history",`我以前的${topic}是什么颜色？`,["old"]);
   e("subject",`朋友提过${a}用的${topic}，我自己用什么？`,["a"]);
   e("no_answer",`我的${topic}多少钱？`,[]);
   e("no_answer",`我的${topic}在哪里买的？`,[]);
   e("visible",`我${a}用的${topic}是什么？`,[],["aq","a","ack"]);
  }
  rows.sort((a,b)=>a.day-b.day||a.id.localeCompare(b.id)); const byId=new Map(rows.map(r=>[r.id,r]));
  data[split]=cases.map(e=>{
   const ss=maSignals(rows,e.q,"",2);
   const pools=Object.fromEntries(modes.map(m=>[m,rank(ss.filter(x=>x[m]>1e-12&&!e.visible.includes(x.id)).map(x=>({...x,score:x[m]}))).slice(0,20)]));
   const ids=[...new Set(modes.flatMap(m=>pools[m].map(x=>x.id)))];
   const features=ids.map(id=>{const x=byId.get(id),p=byId.get(x.parent);
    const ranks=modes.map(m=>{const i=pools[m].findIndex(v=>v.id===id);return i<0?0:i+1;});
    return {id,ranks,overlap:overlap(e.q,x.text+" "+(p?.text||"")),own:overlap(e.q,x.text),votes:ranks.filter(r=>r>0&&r<=3).length};
   });
   return {...e,features,pools:Object.fromEntries(modes.map(m=>[m,pools[m].map(x=>({id:x.id,score:x.score}))]))};
  });
 }
 function ranked(e,w,k,lex){
  return rank(e.features.map(x=>({...x,score:x.ranks.reduce((s,r,i)=>s+(r?w[i]/(k+r):0),0)*(1+lex*x.overlap)})));
 }
 const positive=e=>e.targets.length>0;
 function tally(cases,fn){
  const out={n:cases.length,answerable:0,unanswerable:0,top1:0,top3:0,coverage:0,correct:0,wrong:0,reject:0,falseAccept:0,byKind:{}};
  for(const e of cases){
   const {r,accept}=fn(e);const hit=id=>e.targets.includes(id),p=positive(e);
   const b=out.byKind[e.kind]??(out.byKind[e.kind]={n:0,correct:0,wrong:0,reject:0,top1:0,top3:0});b.n++;
   if(p){out.answerable++;out.top1+=Number(hit(r[0]?.id));out.top3+=Number(r.slice(0,3).some(x=>hit(x.id)));out.coverage+=Number(r.some(x=>hit(x.id)));b.top1+=Number(hit(r[0]?.id));b.top3+=Number(r.slice(0,3).some(x=>hit(x.id)));}else out.unanswerable++;
   if(!accept||!r.length){out.reject++;b.reject++;}else if(hit(r[0].id)){out.correct++;b.correct++;}else{out.wrong++;b.wrong++;if(!p)out.falseAccept++;}
  }
  return out;
 }
 const utility=s=>(s.correct-s.wrong)/s.n;
 const rconfig=[];
 for(const w of [[1,1,1],[1,1,0],[2,1,0],[1,2,0],[2,1,1]])for(const k of [1,10,60])for(const lex of [0,1,3])rconfig.push({w,k,lex});
 // Rank selection uses answerable train queries only; never touches test.
 const rankQuality=(c)=>{const s=tally(data.train,e=>({r:ranked(e,c.w,c.k,c.lex),accept:true}));return (s.top1+0.25*s.top3)/s.answerable;};
 rconfig.sort((a,b)=>rankQuality(b)-rankQuality(a)); const cfg=rconfig[0];
 const gates=[];
 for(const overlapMin of [0,.15,.25,.35,.45,.55])for(const margin of [0,.05,.1,.2,.35])for(const votes of [0,1,2,3])gates.push({overlapMin,margin,votes});
 function gated(e,g){
  const r=ranked(e,cfg.w,cfg.k,cfg.lex),x=r[0],m=x?(x.score-(r[1]?.score??0))/(x.score||1):0;
  return {r,accept:!!x&&x.overlap>=g.overlapMin&&m>=g.margin&&x.votes>=g.votes};
 }
 const gstats=gates.map(g=>({g,s:tally(data.dev,e=>gated(e,g))})).sort((a,b)=>utility(b.s)-utility(a.s)||b.s.correct-a.s.correct||a.s.wrong-b.s.wrong);
 const gate=gstats[0].g;
 const methods=Object.fromEntries(modes.map(m=>[m,e=>({r:e.pools[m],accept:true})]));
 methods.RRF=e=>({r:ranked(e,[1,1,1],60,0),accept:true});
 methods.fusion=e=>({r:ranked(e,cfg.w,cfg.k,cfg.lex),accept:true});
 methods.gated=e=>gated(e,gate);
 const metrics={},details={};
 for(const [split,cases] of Object.entries(data)){
  metrics[split]=Object.fromEntries(Object.entries(methods).map(([m,fn])=>[m,tally(cases,fn)]));
  details[split]=cases.map(e=>({topic:e.topic,kind:e.kind,q:e.q,targets:e.targets,visible:e.visible,results:Object.fromEntries(Object.entries(methods).map(([m,fn])=>{const {r,accept}=fn(e);return [m,{top3:r.slice(0,3),accept}];}))}));
 }
 return {splits:Object.fromEntries(Object.entries(splits).map(([k,v])=>[k,v.map(x=>x[0])])),cfg,gate,utility:"(correct-wrong)/N",metrics,details};
}
console.log(JSON.stringify(experiment(maCues,maSignals),null,2));
