"""Independent multi-sense & concept-drift dataset for MA R4 (5D Feedback Learning + DSH).

16 non-templated domains (12 trained + 4 strictly held-out unseen topics), each containing:
  - Sense A chain (aq -> a -> ack): initial preference/fact for context A
  - Sense B chain (bq -> b -> ack): distinct preference/fact for context B (shares topic cues with A!)
  - Sense A_v2 (a2): updated/superseded preference for context A introduced at mid-horizon concept drift
  - Distractor (d): plausible same-topic third-party/tangential distractor
  - Queries:
      * train queries (varied phrasing for context A and B)
      * test_repeat (same wording as training)
      * test_synonym (alias/paraphrase with minimal lexical overlap — where lexical context failed in replay.mjs!)
      * test_drift (asks for context A AFTER mid-horizon preference shift to a2)
      * test_unseen (held-out 4 topics never receiving feedback)
      * test_no_answer (unanswerable topic attribute queries)

Zero private chat data.
"""
from __future__ import annotations

from typing import Dict, List, Tuple


# Each topic spec:
# (tid, is_unseen, base_day,
#  aq, a, bq, b, a2_updated, distractor,
#  train_qs_A, train_qs_B,
#  syn_qs_A, syn_qs_B,
#  no_answer_q)
R4_TOPIC_SPECS: List[Tuple] = [
    # ---------------- 12 TRAINED TOPICS ----------------
    (
        "r4_coffee", False, 1.0,
        "周末在家悠闲喝咖啡你用什么冲法？",
        "周末歇着我用手摇磨豆机配V60滤杯手冲浅烘耶加雪菲。",
        "平时工作日早上赶地铁怎么喝咖啡？",
        "赶上班来不及烧水，直接冻干黑咖兑冰牛奶一口闷。",
        "最近半年周末手冲换成了聪明杯浸泡式冲肯尼亚AA，V60基本闲置了。",
        "同事老周工位摆了台胶囊咖啡机，每天下午都拉人喝浓缩。",
        ["周末在家喝咖啡我怎么冲？", "放假在家用什么器具冲咖啡？", "我周末常冲哪款咖啡豆？"],
        ["工作日早上赶地铁我怎么解决咖啡？", "上班前没空烧水我喝啥咖啡？", "通勤早上我一般怎么喝黑咖？"],
        ["休假宅屋里慢慢品咖啡我用哪套法子？", "双休日不赶点时我拿啥煮咖啡？"],
        ["周一到周五出门前图快我靠啥提神？", "早高峰来不及烧开水我怎么喝冰咖？"],
        "我那台手摇磨豆机当初买花了多少钱？",
    ),
    (
        "r4_shoes", False, 2.0,
        "平时在操场塑胶跑道慢跑你穿哪双鞋？",
        "操场有氧慢跑我固定穿厚底缓震的胜利21护膝盖。",
        "周末进郊区野山跑土路碎石坡呢？",
        "去山里踩泥路碎石换大齿防滑的飞马Trail越野鞋。",
        "上个月把操场慢跑主力换成了亚瑟士Nimbus 26，胜利21鞋底磨平退役了。",
        "跑团阿豪练间歇每次都穿飞影PB碳板竞速鞋。",
        ["操场塑胶跑道慢跑我穿哪双鞋？", "平时拉有氧我穿什么缓震跑鞋？", "我在操场固定穿哪款跑鞋？"],
        ["周末进山跑土路碎石坡穿哪双？", "郊区泥路越野我鞋柜里备着啥鞋？", "去山野拉练我穿哪双防滑鞋？"],
        ["刷塑胶圈轻松跑我脚上那双护膝鞋是啥？", "日常平路慢跑我穿的哪一款？"],
        ["走野山石子路防打滑我挑的哪一双？", "周末越野跑泥地换什么鞋？"],
        "我平时买跑鞋穿的尺码是多少码？",
    ),
    (
        "r4_keyboard", False, 3.0,
        "白天在书房写代码主力用哪把键盘？",
        "白天写程序主力用87键茶轴机械键盘，微段落不累手。",
        "半夜家里人都睡着还得改bug用哪把？",
        "过了十一点换静电容矮轴，静音闷响不吵人。",
        "这周把白天写代码的主力键盘换成75配列红轴客制化铝坨坨，87茶轴收柜子了。",
        "测试同事小郑天天敲清脆的青轴，说不咔哒响写不出用例。",
        ["白天书房写代码主力用哪把键盘？", "平时办公敲程序我用什么轴体键盘？", "我白天固定用哪款机械键盘？"],
        ["半夜家人睡了改bug我换哪把键盘？", "深夜怕吵醒别人我用什么静音键盘？", "十一点后码字我切到哪款？"],
        ["日间正常干活桌面主力输入设备是什么？", "白天编程敲字用的哪一款键盘？"],
        ["夜深人静怕扰民时我切到哪种安静键位？", "凌晨修线上故障用的低噪键盘是啥？"],
        "我那把主力机械键盘电池续航是几天？",
    ),
    (
        "r4_headphone", False, 4.0,
        "每天挤地铁上下班听播客戴哪副耳机？",
        "早高峰坐地铁噪音大，固定戴AirPods Pro开主动降噪。",
        "晚上回书房安静听无损唱片或剪辑音频呢？",
        "在家认真听歌戴开放式头戴HD600，声场自然不闷耳。",
        "地铁通勤刚换成索尼WF-1000XM5降噪豆，AirPods Pro电池衰减送人了。",
        "表弟打FPS电竞游戏戴的是2.4G无线电竞大耳麦。",
        ["每天挤地铁听播客我戴哪副耳机？", "坐轨道交通开降噪我戴哪款？", "早高峰通勤我口袋里常备啥耳机？"],
        ["晚上在家安静听无损唱片戴哪副？", "书房剪辑音频我上头的头戴耳机是哪款？", "在家细品音乐戴什么开放大耳？"],
        ["上班坐轻轨隔绝轰鸣声我塞的哪副耳塞？", "地铁里降噪听节目用哪一款？"],
        ["夜里宅书桌享受高音质声场戴哪副大耳机？", "室内认真听歌不闷耳的耳机叫啥？"],
        "我给HD600配的桌面解码耳放是什么型号？",
    ),
    (
        "r4_luggage", False, 5.0,
        "两三天的短途公务出差你拉哪只箱子？",
        "短途出差固定拉二十寸前开盖登机箱，安检掏电脑顺手。",
        "国庆或出国长假一周以上需要托运呢？",
        "长假装厚衣服托运二十八寸深灰铝框硬壳箱，抗摔。",
        "今年短途出差改背30升双肩登机商务背包了，二十寸拉杆箱轮子坏了没修。",
        "我姐旅游从来只背四十升亮橙色登山包走石板路。",
        ["两三天短途出差我拉哪只箱子？", "短差过安检方便拿电脑带什么行李？", "公务出差两三天用哪款登机箱？"],
        ["长假出国一周以上托运用哪只大箱？", "带厚衣服走托运我用什么尺寸材质的箱子？", "国庆长途出门带哪只行李箱？"],
        ["短期外勤见客户不办托运我拎啥装电脑？", "出差两三天随身带上飞机的行李方案是啥？"],
        ["长途度假装冬装怕暴力分拣托运的是哪只？", "出门十天半月需要办托运的大箱子是哪款？"],
        "我那只二十八寸铝框箱空箱自重几公斤？",
    ),
    (
        "r4_water", False, 6.0,
        "家里厨房平时烧水泡茶怎么取水？",
        "泡热茶做饭直接接厨下反渗透RO纯水龙头，干净没水垢。",
        "夏天运动完回家想直接喝口冰凉解渴的呢？",
        "冰箱门格常年冰着一壶冷泡麦茶，回来倒一杯最爽。",
        "最近厨房新装了台管线即热饮水机连RO净水，不再用烧水壶烧纯水龙头的水了。",
        "隔壁租客小孙嫌装机器麻烦，每月成箱网购桶装矿泉水。",
        ["家里厨房烧水泡茶怎么取水？", "平时做饭泡茶我接哪套净水设备？", "厨房不想结水垢我喝什么水？"],
        ["夏天运动完回家冰箱里常备什么冰饮？", "热天跑完步回来倒一杯啥解渴？", "冰箱门格常年冰着什么喝的？"],
        ["家里泡热茶做菜依赖哪种过滤出水方式？", "居家喝热水避免水垢靠哪套装置？"],
        ["大热天锻炼归来想灌口凉茶，冷藏里冰的是啥？", "盛夏运动后我最常喝冰箱里的什么饮品？"],
        "我家厨下RO净水器滤芯一年更换费用是多少？",
    ),
    (
        "r4_catfood", False, 7.0,
        "家里橘猫平时当饭吃的主食干粮是哪款？",
        "主食干粮长期喂百利高蛋白无谷鸡，便便成型不容易软便。",
        "给它剪指甲梳毛不配合的时候拿啥哄？",
        "修指甲必须用冻干鹌鹑或者金枪鱼猫条吊着才给剪。",
        "橘猫最近换季挑食，主食干粮已经换喂法米娜石榴鸡配方了，百利吃完没再续。",
        "闺蜜琳琳家布偶挑嘴只吃进口主食罐和生骨肉。",
        ["家里橘猫平时主食干粮喂哪款？", "橘猫日常防软便吃什么配方猫粮？", "我家主子当饭吃的干粮叫啥？"],
        ["给橘猫剪指甲不配合我拿什么零食哄？", "修爪子梳毛靠哪两样奖励安抚猫？", "剪指甲时拿什么吊着橘猫？"],
        ["家里大橘日常吃的主粮牌子和口味是什么？", "平时喂猫肠胃最稳的主食粮是哪款？"],
        ["给主子修爪防被挠，我手头必备啥哄猫小零嘴？", "理毛剪甲安抚猫情绪靠哪两种零食？"],
        "我家这只橘猫目前体重一共有几斤？",
    ),
    (
        "r4_lamp", False, 8.0,
        "晚上窝在沙发读纸质书你开哪盏灯？",
        "读纸质书偏爱3000K暖黄光落地鹅颈灯，柔和不晃眼。",
        "坐在电脑桌前修片调色或者拼模型呢？",
        "精细修图开显示器顶部5000K高显色屏幕挂灯，色准稳。",
        "客厅落地鹅颈灯底座松了换成了米家磁吸阅读壁灯，照样暖黄光看纸书。",
        "我弟书桌装满赛博蓝紫RGB灯带，打游戏同步变色。",
        ["晚上在沙发看纸质书我开哪盏灯？", "读实体书怕晃眼我用什么色温的灯？", "沙发边看书固定开哪款暖光灯？"],
        ["电脑前修图调色拼模型开哪盏灯？", "需要色准靠谱干精细活我用什么照明？", "显示器上面挂的那根灯多少色温？"],
        ["睡前翻实体书想要温和不刺眼的光源是哪盏？", "窝客厅读纸书常开哪款低色温灯具？"],
        ["调照片色彩讲究高显色还原，桌上开什么灯？", "做模型修片靠电脑屏上方哪套光源？"],
        "我那根5000K屏幕挂灯是什么品牌型号？",
    ),
    (
        "r4_jacket", False, 9.0,
        "深秋起大风骑车上下班你套哪件外套？",
        "迎风骑车穿藏青色三合一硬壳冲锋衣，袖口收紧不灌风。",
        "去见客户或者参加正式体面饭局呢？",
        "正经场合搭驼色双面羊毛大衣，稳重利落。",
        "骑车外套刚换了件轻量化黑色GORE-TEX软壳夹克，三合一硬壳太臃肿收起来了。",
        "同事大刘零下十度只靠一件长款黑色鹅绒服过冬。",
        ["深秋大风天骑车通勤我穿哪件外套？", "迎风骑单车防灌风我套什么衣服？", "天冷骑车上班外穿哪件？"],
        ["见客户或参加正式饭局我搭哪件外套？", "出席体面场合穿什么毛呢大衣？", "正经聚餐我穿哪件大衣？"],
        ["刮风降温蹬单车上班挡风的外衣是哪件？", "骑行防冷风钻袖口我穿的啥外套？"],
        ["赴体面商务局不能太户外风，我衣柜选哪件？", "正式约见穿哪一款羊毛外套？"],
        "我那件藏青色冲锋衣的静水压防水指数是多少？",
    ),
    (
        "r4_notes", False, 10.0,
        "长期沉淀的读书笔记和技术文档存在哪个软件里？",
        "长期知识库全存本地Obsidian，纯Markdown文件不怕锁死。",
        "走在路上闪过灵感或者临时列买菜清单呢？",
        "临时随手记直接丢手机自带备忘录或微信文件传输助手。",
        "团队协作增多后技术文档迁到自托管Outline维基了，Obsidian只留私人日记。",
        "设计部小敏最爱用Notion搭看板数据库做旅行攻略。",
        ["长期读书笔记和技术文档存哪个软件？", "沉淀知识库不怕厂商倒闭用哪款？", "我主力长期笔记软件是什么？"],
        ["走在路上临时记灵感清单放哪里？", "图启动快随手记两行字我扔哪？", "买菜清单和突发灵感记在什么地方？"],
        ["长久整理技术资料和读书心得用的哪款工具？", "沉淀核心文档的笔记本软件叫什么？"],
        ["出门在外追求秒开随手记几句我用啥？", "日常碎片备忘和临时清单放哪儿？"],
        "我给Obsidian装了哪几个第三方同步插件？",
    ),
    (
        "r4_camera", False, 11.0,
        "平时出门逛街随手扫街带哪台相机？",
        "日常扫街揣理光GR3在口袋里，单手开机隐蔽不打扰路人。",
        "专门去西北拍星空或者严肃风光大片呢？",
        "拍星空风光背索尼A7M4配16-35广角变焦加碳纤维脚架。",
        "日常扫街刚换成了富士X100VI，理光GR3进灰去售后清完就出二手了。",
        "影友老马背着徕卡M6胶片旁轴，天天自己在家冲黑白卷。",
        ["平时逛街随手扫街带哪台相机？", "放兜里单手抓拍街头我用哪部机子？", "日常随身揣哪台口袋相机？"],
        ["去西北拍星空风光大片背哪套器材？", "严肃风光摄影我用什么机身配啥镜头？", "拍大风景我带哪台相机和脚架？"],
        ["闲逛抓拍街头人文不想引起注意揣的啥相机？", "日常出门放衣兜的轻便随拍机是什么型号？"],
        ["专门远行拍夜景星轨广阔风光背哪套装备？", "拍宏大风景画质优先我带哪部微单和广角？"],
        "我那台理光GR3目前快门次数一共拍了多少张？",
    ),
    (
        "r4_pot", False, 12.0,
        "周末在家慢火煲排骨汤焖牛腩用哪口锅？",
        "慢火炖肉煲汤一直用24厘米珐琅铸铁锅，密封锁水味道浓。",
        "工作日下班快手大火爆炒青菜呢？",
        "爆炒青菜抄起熟铁圆底炒锅，颠勺轻快出锅气。",
        "最近迷上省事的砂锅陶土炖盅煲老火汤，珐琅铸铁锅太沉洗着费劲很少搬了。",
        "我妈做饭全靠电高压锅，炖豆子蒸杂粮全按一键搞定。",
        ["周末慢火煲汤焖牛腩我用哪口锅？", "炖肉讲究密封锁汁用厨房哪一口？", "平时炖汤固定用什么锅？"],
        ["下班快手大火爆炒青菜用哪口锅？", "讲究颠勺轻快出锅气拿哪口炒锅？", "平时炒菜主力用的是什么锅？"],
        ["小火长时间熬骨头汤焖肉我厨房用哪一口？", "放假慢炖浓汤最常用的锅具是啥？"],
        ["猛火快炒蔬菜图轻手好颠锅我用什么材质的锅？", "工作日快手炒菜靠哪一口锅？"],
        "我那口24厘米珐琅铸铁锅外表是什么颜色？",
    ),

    # ---------------- 4 STRICTLY HELD-OUT UNSEEN TOPICS (no feedback ever!) ----------------
    (
        "r4_u_tea", True, 20.0,
        "上午到公司犯困提神你习惯泡什么茶？",
        "上午醒神抓一撮明前龙井用玻璃杯泡，清香来得快。",
        "晚饭后觉得油腻又怕喝茶失眠呢？",
        "晚间解腻煮老寿眉白茶或熟普，性温不刺激睡眠。",
        "上午提神最近改泡武夷岩茶大红袍了，明前龙井喝完了。",
        "部门老许桌角摆功夫茶具天天冲浓苦鸭屎香单丛。",
        [], [],
        ["清晨上班犯迷糊我用透明杯冲哪款茶醒脑？", "早起提神我习惯喝啥原叶茶？"],
        ["晚上吃完饭消食又不耽误睡觉喝哪种温和茶？", "夜里解油腻怕睡不着我煮什么茶？"],
        "我买明前龙井一两花多少钱？",
    ),
    (
        "r4_u_bike", True, 21.0,
        "工作日接驳地铁和买菜你骑哪辆单车？",
        "城市短途接驳骑大行P8折叠车，进电梯塞尾箱都省事。",
        "周末约车友去郊区拉练爬盘山路呢？",
        "周末长途爬坡推碳架瓜车配38c半光头胎出来刷山。",
        "工作日接驳刚换成了轻便电助力小折车，大行P8借给表弟了。",
        "骑友阿峰迷恋薄荷绿复古钢架死飞，连铃铛都不装。",
        [], [],
        ["平时买菜坐电梯能折起来放后备箱的是哪辆车？", "城里短途通勤接驳我骑啥单车？"],
        ["双休日去山路跑远途拉练我蹬的是哪款碳纤维车？", "郊区约骑爬坡我推哪辆车出来？"],
        "我那辆大行P8折叠车是什么颜色的涂装？",
    ),
    (
        "r4_u_watch", True, 22.0,
        "去泳池游泳和海边浮潜你戴哪块表？",
        "下水游泳固定戴两百米防水精工机械潜水表配橡胶表带。",
        "穿衬衫西装出席婚礼或商务会谈呢？",
        "正式场合戴超薄白盘小三针正装表配深棕鳄鱼纹皮带。",
        "游泳刚换成了西铁城光动能钛金属潜水表，精工机械表送去保养了。",
        "产品经理老方从头到尾只戴佳明运动手表盯心率。",
        [], [],
        ["下泳池海边戏水不怕进水腐蚀我腕上戴啥表？", "游泳戴什么防水腕表配啥表带？"],
        ["穿正装参加体面会谈能滑进袖口的是哪块表？", "婚礼商务场合我搭哪只皮带表？"],
        "我那块精工机械潜水表的表盘直径是多少毫米？",
    ),
    (
        "r4_u_strings", True, 23.0,
        "在家弹指弹木吉他你常年换哪套弦？",
        "木吉他固定装Elixir 012磷铜覆膜弦，防手汗生锈耐操。",
        "去排练房跟乐队插电排练电吉他呢？",
        "电吉他偏好Ernie Ball 009镍缠绕软弦，推弦揉弦省力。",
        "木吉他最近试换成了达达里奥XS 012覆膜弦，手感比Elixir更涩一点。",
        "乐队主音阿哲演出前夜必换无覆膜黄铜裸弦。",
        [], [],
        ["家里弹原声木琴防氧化生锈我惯用哪套覆膜弦？", "指弹木吉他常年装的什么规格琴弦？"],
        ["排练房插电推弦不割手我电琴挂哪牌多细的弦？", "乐队排练电吉他偏好用啥软弦？"],
        "我弹吉他常用的拨片厚度是多少毫米？",
    ),
]


def build_r4_corpus() -> dict:
    """Build baseline (pre-drift) and drifted (post-drift) corpora and query sets."""
    rows_initial = []
    rows_drifted_t1 = []  # Half of trained topics drift at Turn 200 (topics 0..5)
    rows_drifted_t2 = []  # Second wave drift at Turn 400 (topics 6..11)
    train_pool = []
    eval_sets: Dict[str, List[dict]] = {
        "repeat": [],
        "synonym": [],
        "drift_wave1": [],
        "drift_wave2": [],
        "unseen_topic": [],
        "no_answer": [],
    }

    trained_idx = 0
    for spec in R4_TOPIC_SPECS:
        (
            tid, is_unseen, bday,
            aq, a, bq, b, a2, dist,
            tr_a, tr_b, syn_a, syn_b, no_ans_q,
        ) = spec
        base_events = [
            {"id": f"{tid}_aq", "topic": tid, "text": aq, "parent": "", "day": round(bday, 4), "role": "prompt_a"},
            {"id": f"{tid}_a", "topic": tid, "text": a, "parent": f"{tid}_aq", "day": round(bday + 0.01, 4), "role": "fact_a"},
            {"id": f"{tid}_a_ack", "topic": tid, "text": "好的，记下了。", "parent": f"{tid}_a", "day": round(bday + 0.02, 4), "role": "ack"},
            {"id": f"{tid}_bq", "topic": tid, "text": bq, "parent": "", "day": round(bday + 0.10, 4), "role": "prompt_b"},
            {"id": f"{tid}_b", "topic": tid, "text": b, "parent": f"{tid}_bq", "day": round(bday + 0.11, 4), "role": "fact_b"},
            {"id": f"{tid}_b_ack", "topic": tid, "text": "明白，分开记。", "parent": f"{tid}_b", "day": round(bday + 0.12, 4), "role": "ack"},
            {"id": f"{tid}_dist", "topic": tid, "text": dist, "parent": "", "day": round(bday + 0.25, 4), "role": "distractor"},
        ]
        rows_initial.extend(base_events)
        rows_drifted_t1.extend(base_events)
        rows_drifted_t2.extend(base_events)

        if not is_unseen:
            drift_wave = 1 if trained_idx < 6 else 2
            ev_a2 = {
                "id": f"{tid}_a2",
                "topic": tid,
                "text": a2,
                "parent": "",
                "day": 30.0 + trained_idx * 0.1 if drift_wave == 1 else 45.0 + trained_idx * 0.1,
                "role": "fact_a_updated",
                "supersedes": f"{tid}_a",
                "drift_wave": drift_wave,
            }
            if drift_wave == 1:
                rows_drifted_t1.append(ev_a2)
                rows_drifted_t2.append(ev_a2)
            else:
                rows_drifted_t2.append(ev_a2)

            for i, q in enumerate(tr_a):
                train_pool.append(
                    {
                        "qid": f"{tid}_trA{i}",
                        "topic": tid,
                        "sense": "A",
                        "drift_wave": drift_wave,
                        "q": q,
                        "target_initial": f"{tid}_a",
                        "target_drifted": f"{tid}_a2",
                        "wrong_peer": f"{tid}_b",
                    }
                )
            for i, q in enumerate(tr_b):
                train_pool.append(
                    {
                        "qid": f"{tid}_trB{i}",
                        "topic": tid,
                        "sense": "B",
                        "drift_wave": 0,
                        "q": q,
                        "target_initial": f"{tid}_b",
                        "target_drifted": f"{tid}_b",
                        "wrong_peer": f"{tid}_a",
                    }
                )
            # Repeat test (exact training wording)
            eval_sets["repeat"].append({"qid": f"{tid}_repA", "topic": tid, "sense": "A", "drift_wave": drift_wave, "q": tr_a[0], "target_initial": f"{tid}_a", "target_drifted": f"{tid}_a2"})
            eval_sets["repeat"].append({"qid": f"{tid}_repB", "topic": tid, "sense": "B", "drift_wave": 0, "q": tr_b[0], "target_initial": f"{tid}_b", "target_drifted": f"{tid}_b"})
            # Synonym/alias test (unseen wording!)
            for i, q in enumerate(syn_a):
                eval_sets["synonym"].append({"qid": f"{tid}_synA{i}", "topic": tid, "sense": "A", "drift_wave": drift_wave, "q": q, "target_initial": f"{tid}_a", "target_drifted": f"{tid}_a2"})
                if drift_wave == 1:
                    eval_sets["drift_wave1"].append({"qid": f"{tid}_dr1_{i}", "topic": tid, "sense": "A", "drift_wave": 1, "q": q, "target_initial": f"{tid}_a", "target_drifted": f"{tid}_a2"})
                else:
                    eval_sets["drift_wave2"].append({"qid": f"{tid}_dr2_{i}", "topic": tid, "sense": "A", "drift_wave": 2, "q": q, "target_initial": f"{tid}_a", "target_drifted": f"{tid}_a2"})
            for i, q in enumerate(syn_b):
                eval_sets["synonym"].append({"qid": f"{tid}_synB{i}", "topic": tid, "sense": "B", "drift_wave": 0, "q": q, "target_initial": f"{tid}_b", "target_drifted": f"{tid}_b"})
            trained_idx += 1
        else:
            for i, q in enumerate(syn_a):
                eval_sets["unseen_topic"].append({"qid": f"{tid}_unA{i}", "topic": tid, "sense": "A", "drift_wave": 0, "q": q, "target_initial": f"{tid}_a", "target_drifted": f"{tid}_a"})
            for i, q in enumerate(syn_b):
                eval_sets["unseen_topic"].append({"qid": f"{tid}_unB{i}", "topic": tid, "sense": "B", "drift_wave": 0, "q": q, "target_initial": f"{tid}_b", "target_drifted": f"{tid}_b"})

        eval_sets["no_answer"].append({"qid": f"{tid}_noans", "topic": tid, "sense": "none", "drift_wave": 0, "q": no_ans_q, "target_initial": None, "target_drifted": None})

    for arr in (rows_initial, rows_drifted_t1, rows_drifted_t2):
        arr.sort(key=lambda r: (r["day"], r["id"]))

    return {
        "rows_initial": rows_initial,
        "rows_drifted_t1": rows_drifted_t1,
        "rows_drifted_t2": rows_drifted_t2,
        "train_pool": train_pool,
        "eval_sets": eval_sets,
        "meta": {
            "trained_topics": 12,
            "unseen_topics": 4,
            "rows_initial": len(rows_initial),
            "rows_after_drift1": len(rows_drifted_t1),
            "rows_after_drift2": len(rows_drifted_t2),
            "train_pool_queries": len(train_pool),
            "eval_counts": {k: len(v) for k, v in eval_sets.items()},
        },
    }


if __name__ == "__main__":
    c = build_r4_corpus()
    print(c["meta"])
