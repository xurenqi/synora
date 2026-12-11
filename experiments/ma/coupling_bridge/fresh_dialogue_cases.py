"""New dialogue benchmark, frozen before evaluation.
Targets refer to specific historical source messages, not topic labels.
Naturalistic synthetic examples; not sampled from real user history.
"""
TEXTS=[]
CASES=[]
VISIBLE={}
def chain(session, messages, query, target, *, visible=()):
    start=len(TEXTS)
    TEXTS.extend((session,m) for m in messages)
    CASES.append((query,[str(start+i) for i in target]))
    if visible:VISIBLE[len(CASES)-1]=[str(start+i) for i in visible]

chain('bike',[
 '雨天骑车的时候后轮打滑',
 '后轮打滑之后我去检查花鼓',
 '花鼓拆开才发现轴承进水',
 '轴承最后换成密封型号6902',
 '骑车打滑的时候也检查过外胎，没有破损',
], '雨天骑车打滑那次最后换了什么零件？',[3])
chain('music',[
 '录音的时候遇到很明显的电流声',
 '电流声后来定位到接地回路',
 '接地回路是由音频接口和电脑连接造成的',
 '音频接口最终加了隔离变压器',
 '录音电流声不是麦克风坏了',
], '上次录音有电流声，最后怎么解决的？',[3])
chain('plant',[
 '阳台的薄荷突然叶片发黄',
 '叶片发黄后检查发现花盆积水',
 '花盆积水原来是排水孔堵住了',
 '排水孔疏通后我在底部铺了陶粒',
 '阳台薄荷平时放在散射光处',
], '阳台薄荷发黄那次最后做了什么？',[3])
chain('camera',[
 '夜景照片边缘出现奇怪的光斑',
 '光斑原来是镜头前的保护镜反光',
 '保护镜反光以后决定换一种镀膜',
 '镀膜选的是多层增透玻璃',
 '夜景照片是用三脚架拍的',
], '拍夜景有光斑时选了什么材料？',[3])
chain('wood',[
 '木工桌上的抽屉开合不顺畅',
 '抽屉卡住是因为导轨变形',
 '导轨拆下来测量发现安装孔偏移',
 '安装孔重新钻在距边缘十八毫米处',
 '抽屉把手是铜质的',
], '木工抽屉卡住那次，最后怎么修的？',[3])
chain('bread',[
 '烤面包时表皮总是裂得很厉害',
 '表皮开裂以后先检查发酵湿度',
 '发酵湿度不稳是因为水盘太小',
 '水盘改成不锈钢长方形容器',
 '烤面包上色其实一直正常',
], '那次面包裂开最后换了什么？',[3])
chain('two-sources',[
 '展览布置用到了投影仪',
 '灯光调试时检查了偏振片',
 '偏振片和投影仪需要一起校准',
 '校准用的是光度计',
 '光度计存放在储物柜第二层',
 '投影仪的遥控器放在会议室',
 '灯光的备用线放在仓库',
], '展览投影仪和灯光调试用的测量工具放在哪？',[4])
chain('two-sources-2',[
 '山地徒步时发现指南针不准',
 '野外地图也出现定位偏差',
 '指南针和地图的磁偏角需要重新校正',
 '校正参考的是地形测绘手册',
 '地形测绘手册借给了同事小许',
 '指南针装在背包外侧',
 '地图打印了两份',
], '徒步指南针和地图出问题那次，参考资料后来给了谁？',[4])
chain('exact',[
 '室内网关192.0.2.74用于水泵',
 '备用网关192.0.74.2用于照明',
 '传感器固件版本8.2.4',
 '电机固件版本8.4.2',
 '用C++写温度采集',
 '用C#写图形界面',
], '192.0.2.74用于什么？',[0])
start=len(TEXTS)-6
CASES.extend([('固件版本8.4.2对应什么？',[str(start+3)]),('C#写了什么？',[str(start+5)])])
# Non-targets deliberately overlap earlier themes and structural fragments.
CASES.extend([
 ('192.0.2.99用于什么？',[]),
 ('固件版本8.9.4对应什么？',[]),
 ('上次修花鼓换的电池是什么型号？',[]),
 ('那次录音的隔音窗是哪里买的？',[]),
 ('山地徒步摔坏的平板修了多少钱？',[]),
 ('我把珊瑚望远镜送给了谁？',[]),
])
