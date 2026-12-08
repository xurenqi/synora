import {maSignals} from '../../../rebuild/ma_runtime/dsh_ma.mjs';
function correction(maSignals){
 const topics=[
 ["相机","银色微单","黑色单反","朋友借了一台白色相机"],
 ["橘子","砂糖橘","爱媛果冻橙","朋友买了沃柑"],
 ["电脑","台式机","轻薄本","朋友刚换了游戏本"],
 ["耳机","入耳式","头戴式","朋友试用骨传导耳机"],
 ["咖啡","美式","低因拿铁","朋友点了卡布奇诺"],
 ["键盘","茶轴","静音红轴","朋友买了青轴键盘"],
 ["鞋子","蓝色跑鞋","灰色跑鞋","朋友穿了红色跑鞋"],
 ["笔记","方格纸","横线本","朋友买了空白笔记本"],
 ["屏幕","数位屏","竖屏显示器","朋友换了曲面屏幕"],
 ["音乐","摇滚","钢琴曲","朋友喜欢爵士音乐"],
 ["背包","十二升","四十升","朋友买了二十升背包"],
 ["茶叶","白茶","乌龙茶","朋友喜欢绿茶"]
 ];
 const ages=[.5,3,6,12,24,72],halves=[1,3,6,12],out={topics:topics.length,ages_hours:ages,halves_hours:halves,results:{}};
 for(const age of ages){
  const day=5+age/24,rows=[];
  for(let j=0;j<topics.length;j++){
   const [topic,old,latest,distractor]=topics[j];
   rows.push({id:j+"old",text:`我最初选的${topic}是${old}。`,parent:"",day:2});
   rows.push({id:j+"old_ack",text:"好的，记下了。",parent:j+"old",day:2.001});
   rows.push({id:j+"new",text:`我改选了${topic}，现在用的是${latest}。`,parent:"",day:5});
   rows.push({id:j+"new_ack",text:"好，更新一下。",parent:j+"new",day:5.001});
   rows.push({id:j+"distractor",text:distractor,parent:"",day:day-.1/24});
  }
  rows.sort((a,b)=>a.day-b.day||a.id.localeCompare(b.id));
  const stats={};
  for(let j=0;j<topics.length;j++){
   const topic=topics[j][0];
   for(const [intent,q] of [["current",`我现在选的${topic}是什么`],["current",`${topic}我选了哪个`],["history",`我最初选的${topic}是什么`],["history",`以前我选了什么${topic}`]]){
    const target=j+(intent==="current"?"new":"old");
    const signals=maSignals(rows,q,"",day);
    for(const mode of ["A","G"]){
     const pool=signals.filter(s=>s[mode]>1e-12).sort((a,b)=>b[mode]-a[mode]||a.id.localeCompare(b.id)).slice(0,20);
     for(const [kind,h] of [["base",0],...halves.flatMap(h=>[["recent",h],["gated",h]])]){
      const boost=kind!=="base"&&!(kind==="gated"&&/最初|以前|之前|原来/.test(q));
      const r=pool.map(x=>({id:x.id,score:x[mode]*(boost?1+2**(-(day-x.day)*24/h):1)})).sort((a,b)=>b.score-a.score||a.id.localeCompare(b.id));
      const key=mode+":"+kind+(h?":"+h:"")+":"+intent;
      const s=stats[key]??(stats[key]={n:0,top1:0,top3:0,distractor1:0});
      s.n++;s.top1+=Number(r[0]?.id===target);s.top3+=Number(r.slice(0,3).some(x=>x.id===target));s.distractor1+=Number(r[0]?.id===j+"distractor");
     }
    }
   }
  }
  out.results[age]=Object.fromEntries(Object.entries(stats).map(([k,s])=>[k,{n:s.n,top1:s.top1/s.n,top3:s.top3/s.n,distractor1:s.distractor1/s.n}]));
 }
 return out;
}
console.log(JSON.stringify(correction(maSignals),null,2));
