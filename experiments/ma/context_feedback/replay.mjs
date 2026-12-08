import {maCues,maSignals} from '../../../rebuild/ma_runtime/dsh_ma.mjs';
function replay(maCues,maSignals){
 const topics=[
 ["相机","旅行","工作","出游","拍摄项目","银色微单","黑色单反"],
 ["橘子","早餐","送礼","早饭","礼物","砂糖橘","爱媛果冻橙"],
 ["电脑","游戏","办公","打游戏","处理文档","台式机","轻薄本"],
 ["耳机","通勤","录音","坐地铁","录音棚","入耳式","封闭式"],
 ["咖啡","早晨","晚上","起床","睡前","美式","低因拿铁"],
 ["键盘","家里","公司","在家","办公室","茶轴","静音红轴"],
 ["鞋子","跑步","徒步","晨跑","爬山","蓝色跑鞋","灰色登山鞋"],
 ["笔记","学习","会议","上课","开会","方格纸","横线本"],
 ["屏幕","绘画","编程","画画","写代码","数位屏","竖屏显示器"],
 ["音乐","运动","休息","锻炼","放松","摇滚","钢琴曲"],
 ["背包","短途","长途","近郊","远行","十二升","四十升"],
 ["茶叶","自己","客人","独饮","招待","白茶","乌龙茶"]
 ];
 const rows=[],examples=[],neg=[];
 function append(id,text,parent,day){rows.push({id,text,parent,day});}
 for(let j=0;j<topics.length;j++){
  const [topic,a,b,altA,altB,fa,fb]=topics[j];
  for(let k=0;k<2;k++){
   const ctx=k?b:a,alt=k?altB:altA, fact=k?fb:fa, id=`${j}-${k}`,day=1+j*.2+k*.05;
   append(id+"q",`之前聊过${topic}，关于${ctx}怎么选`, "",day);
   append(id+"a",`${ctx}的时候，我选的是${fact}。`,id+"q",day+.001);
   append(id+"r","好的，这个选择先记下来。",id+"a",day+.002);
   for(const [kind,qs] of Object.entries({train:[`${topic} ${ctx} 选什么`,`${ctx}的${topic}是哪种`,`记得${topic}${ctx}的选择吗`],repeat:[`${topic} ${ctx} 选什么`],paraphrase:[`我${ctx}用的${topic}是什么`,`好像聊过${ctx}的${topic}`],alias:[`${alt}用的${topic}是什么`,`你记得${topic}在${alt}时怎么选吗`]})){
    for(const q of qs)examples.push({kind,j,k,q,target:id+"a"});
   }
  }
  neg.push({kind:"no_answer",j,q:`${topic}维修费用是多少`,target:null});
 }
 const pool=(q,mode)=>maSignals(rows,q,"",4).filter(x=>x[mode]>1e-12).sort((a,b)=>b[mode]-a[mode]||a.id.localeCompare(b.id)).slice(0,20).map(x=>({id:x.id,v:x[mode]}));
 const cases=[...examples,...neg].map(e=>({...e,cues:maCues(e.q),pools:Object.fromEntries(["A","P","G"].map(m=>[m,pool(e.q,m)]))}));
 const train=cases.filter(e=>e.kind==="train"&&e.j<10);
 const tests=cases.filter(e=>e.kind!=="train").map(e=>({...e,group:e.kind==="no_answer"?"no_answer":e.j>=10?"unseen_topic":e.kind}));
 const methods=["A","P","G","A_global","A_exact","A_context"];
 function rng(seed){let s=seed>>>0;return()=>{s=(Math.imul(1664525,s)+1013904223)>>>0;return s/4294967296;};}
 const similarity=(a,b)=>{const bset=new Set(b),n=a.filter(x=>bset.has(x)).length;return n/(a.length+b.length-n||1);};
 function rank(e,method,history,t){
  const mode=["P","G"].includes(method)?method:"A";
  return e.pools[mode].map(c=>{
   let p=0,n=0;
   if(method.startsWith("A_"))for(const h of history.get(c.id)||[]){
    const sim=method==="A_global"?1:method==="A_exact"?Number(h.q===e.q):similarity(h.cues,e.cues);
    const w=(method==="A_context"&&sim<.25?0:sim)*2**(-(t-h.t)/100);
    p+=Math.max(h.r,0)*w;n+=Math.max(-h.r,0)*w;
   }
   return {...c,score:c.v*(1+.5*(p-n)/(4+p+n))};
  }).sort((a,b)=>b.score-a.score||a.id.localeCompare(b.id));
 }
 const output={corpus_rows:rows.length,train_queries:train.length,eval_queries:tests.length,replicates:40,conditions:{}};
 for(const noise of [.15,.35]){
  const stats={};
  for(let seed=1;seed<=40;seed++){
   const rand=rng(seed),order=Array.from({length:6},()=>train.map(e=>({e,key:rand()})).sort((a,b)=>a.key-b.key).map(x=>x.e)).flat();
   const schedules=order.map(()=>[rand(),rand()]);
   for(const method of methods){
    const history=new Map(),pending=[];
    for(let t=0;t<order.length;t++){
     const e=order[t],c=rank(e,method,history,t)[0];
     if(c){
      const [u,v]=schedules[t],correct=c.id===e.target;
      const r=u<.2?(correct?2:-2):u<.7?(correct!==(v<noise)?1:-1):0;
      if(r)pending.push({id:c.id,q:e.q,cues:e.cues,t,r});
     }
     if((t+1)%6===0){for(const h of pending){if(!history.has(h.id))history.set(h.id,[]);history.get(h.id).push(h);}pending.length=0;}
    }
    for(const e of tests){
     const r=rank(e,method,history,order.length), key=method+":"+e.group;
     const s=stats[key]??(stats[key]={n:0,top1:0,top3:0,coverage20:0,nonempty:0});
     s.n++;s.top1+=Number(!!e.target&&r[0]?.id===e.target);s.top3+=Number(!!e.target&&r.slice(0,3).some(x=>x.id===e.target));s.coverage20+=Number(!!e.target&&r.some(x=>x.id===e.target));s.nonempty+=Number(r.length>0);
    }
   }
  }
  output.conditions[noise]=Object.fromEntries(Object.entries(stats).map(([k,s])=>[k,{n:s.n,top1:s.top1/s.n,top3:s.top3/s.n,coverage20:s.coverage20/s.n,nonempty:s.nonempty/s.n}]));
 }
 return output;
}
console.log(JSON.stringify(replay(maCues,maSignals),null,2));
