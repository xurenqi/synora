import {HybridMA,maCues} from './dsh_ma.mjs';

const HALF_LIFE=30;
export const CAPACITY=512;
const clone=x=>JSON.parse(JSON.stringify(x));
const decay=(p,day)=>p?p[0]*2**(-(day-p[1])/HALF_LIFE):0;
function add(m,key,amount,day){
 m.set(key,[decay(m.get(key),day)+amount,day]);
}

// Incremental sufficient statistics. Lazy per-edge decay avoids rescaling all
// associations on every observation. Query-dependent activation is still computed.
class Index {
 constructor(state){
  this.words=state?.words??[];this.children=state?.children??[];
  this.ids=new Map(state?.ids??[]);this.df=new Map(state?.df??[]);
  this.count=new Map(state?.count??[]);
  this.pairs=new Map((state?.pairs??[]).map(([k,v])=>[k,new Map(v)]));
 }
 append(row){
  const j=this.words.length, words=maCues(row.text);
  const i=this.ids.get(row.parent);
  this.ids.set(row.id,j);this.words.push(words);this.children.push([]);
  for(const w of words)this.df.set(w,(this.df.get(w)||0)+1);
  if(i===undefined)return;
  this.children[i].push(j);
  if(!words.length)return;
  for(const x of this.words[i]){
   add(this.count,x,1,row.day);
   if(!this.pairs.has(x))this.pairs.set(x,new Map());
   for(const y of words)add(this.pairs.get(x),y,1/words.length,row.day);
  }
 }
 countAt(x,day){return decay(this.count.get(x),day)}
 *outgoing(x,day){for(const [y,p] of this.pairs.get(x)??[])yield [y,decay(p,day)]}
 snapshot(){return {words:this.words,children:this.children,ids:[...this.ids],df:[...this.df],
  count:[...this.count],pairs:[...this.pairs].map(([k,m])=>[k,[...m]])}}
}

export class PersistentHybridMA extends HybridMA {
 constructor(snapshot=null){
  super();
  if(snapshot!==null){
   // Private, checksummed storage snapshots only; no arbitrary import API.
   if(snapshot.version!==1||!Array.isArray(snapshot.rows)||snapshot.rows.length>CAPACITY||
      !snapshot.index||!Array.isArray(snapshot.links)||!Array.isArray(snapshot.ratings)||
      !Array.isArray(snapshot.confirmations)||!snapshot.dsh||typeof snapshot.dsh!=='object')
      throw Error('invalid state version or shape');
   for(const k of ['rows','dsh','links','ratings','confirmations'])this[k]=clone(snapshot[k]);
   this.index=new Index(clone(snapshot.index));
   if(this.index.words.length!==this.rows.length||this.index.children.length!==this.rows.length||
      this.index.ids.size!==this.rows.length||this.links.length!==this.rows.length||
      this.rows.some((r,i)=>this.index.ids.get(r.id)!==i||this.links[i].ref!==r.id))
      throw Error('invalid index shape');
  }else this.index=new Index();
 }
 observe(event){
  if(!this.index.ids.has(event.id)&&this.rows.length>=CAPACITY)throw Error('research capacity reached');
  if(!super.observe(event))return false;
  this.index.append(this.rows.at(-1));return true;
 }
 reindex(){this.index=new Index();for(const row of this.rows)this.index.append(row);}
 snapshot(){return clone({...super.snapshot(),version:1,index:this.index.snapshot()})}
 stats(){return {events:this.rows.length,words:this.index.df.size,
  edges:[...this.index.pairs.values()].reduce((n,m)=>n+m.size,0),
  ratings:this.ratings.length,confirmations:this.confirmations.length,
  latestDay:this.rows.at(-1)?.day??0}}
}
