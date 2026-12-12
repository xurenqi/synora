"""CPU compatibility: exact small integer-convolution accumulator via float32.
Restrict to constant small weights; no re-training or approximate weight rewrite.
For each ConvInteger, bound absolute accumulator by 255*255*prod(kernel
and channels-per-group), below 2^24, so float32 integer sums are exact.
"""
import sys,math
import onnx
from onnx import helper as h, TensorProto as T, numpy_helper
import numpy as np

def lower(src,dst):
 m=onnx.load(src)
 g=m.graph
 init={x.name:x for x in g.initializer}
 names={v for n in g.node for v in list(n.input)+list(n.output)}
 count=0
 output=[]
 for n in g.node:
  if n.op_type!="ConvInteger":
   output.append(n);continue
  assert not n.domain and len(n.input)>=2 and len(n.output)==1
  x,w=n.input[:2]
  wt=init[w]
  dims=list(wt.dims)
  assert len(dims)>=3 and wt.data_type in (T.INT8,T.UINT8),dims
  assert math.prod(dims[1:])*255*255<2**24,dims
  prefix="dllm_lower_"+str(count)+"_"
  count+=1
  assert not any(v.startswith(prefix) for v in names)
  def cast(v,name,to=T.FLOAT):
   out=prefix+name
   output.append(h.make_node("Cast",[v],[out],to=to))
   return out
  def sub(a,b,name):
   out=prefix+name
   output.append(h.make_node("Sub",[a,b],[out]))
   return out
  xf=cast(x,"x")
  wf=cast(w,"w")
  if len(n.input)>2 and n.input[2]:
   # ONNX ConvInteger requires x zero point to be scalar.
   xf=sub(xf,cast(n.input[2],"xz"),"xcenter")
  if len(n.input)>3 and n.input[3]:
   z=n.input[3]
   # scalar or per-output-channel weight zero point, reshape to broadcast.
   zi=init.get(z)
   assert zi is not None,"dynamic weight zero point unsupported"
   zp=numpy_helper.to_array(zi)
   assert zp.size in (1,dims[0]),(zp.shape,dims)
   shape=[zp.size]+[1]*(len(dims)-1)
   shape_name=prefix+"shape"
   g.initializer.append(numpy_helper.from_array(np.array(shape,dtype=np.int64),shape_name))
   zf=cast(z,"wz")
   rz=prefix+"wzr"
   output.append(h.make_node("Reshape",[zf,shape_name],[rz]))
   wf=sub(wf,rz,"wcenter")
  dest=prefix+"conv"
  conv=h.make_node("Conv",[xf,wf],[dest],name=prefix+"conv")
  conv.attribute.extend(n.attribute)
  output.append(conv)
  output.append(h.make_node("Cast",[dest],list(n.output),to=T.INT32))
 del g.node[:]
 g.node.extend(output)
 assert count>0
 onnx.checker.check_model(m)
 onnx.save(m,dst)
 print("LOWERED_CONVINTEGER",count,flush=True)

if __name__=="__main__":lower(*sys.argv[1:])
