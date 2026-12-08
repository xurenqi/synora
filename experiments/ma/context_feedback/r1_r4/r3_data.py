"""Independent, topic- and time-isolated Chinese semantic intent dataset for MA R3.

8 classes (7 target memory meta-intents + 1 neutral control class):
  0. normal_query          : regular memory query or daily chitchat (no meta-intent)
  1. user_recall_claim     : 「我记得……」 (user asserts own memory to verify/anchor)
  2. uncertain_tentative   : 「好像是……」 (tentative/fuzzy recall guess)
  3. accuse_omission       : 「你忘了……」 (accuses assistant of omitting/forgetting)
  4. direct_correction     : 「不对……」   (explicit negation / correcting assistant)
  5. prior_statement_check : 「之前不是说过……」 (invoking prior agreement/statement)
  6. immediate_anaphora    : 「刚才那个……」 (immediate/recent short-term reference)
  7. user_self_correction  : 「我记错了……」 (user retracts/corrects own previous statement)

Strict topic and temporal isolation:
  - Train: Topic Group A (tech/office/coding/travel), Days 1-15
  - Dev:   Topic Group B (health/cooking/home/pets),  Days 16-30
  - Test:  Topic Group C (sports/music/finance/cars), Days 31-45
    Explicitly stratified into 3 test subsets:
      - standard     : natural mixed phrasing on unseen topics
      - no_keyword   : ZERO canonical trigger keywords (purely implicit/colloquial!)
      - keyword_trap : adversarial keyword traps (canonical keywords used in chitchat or another intent!)

Each utterance is also paired with a realistic dialogue history snapshot and previous AI turn
so verbatim MA features (A, G, P, cue overlap, 8h short-term activity, prev-turn overlap) can
be computed genuinely without synthetic label leakage. Zero private data.
"""
from __future__ import annotations

from typing import Dict, List, Tuple

INTENT_LABELS = [
    "normal_query",
    "user_recall_claim",
    "uncertain_tentative",
    "accuse_omission",
    "direct_correction",
    "prior_statement_check",
    "immediate_anaphora",
    "user_self_correction",
]

# Canonical surface keywords used ONLY for the keyword baseline & verifying the no_keyword split
CANONICAL_KEYWORDS: Dict[str, List[str]] = {
    "user_recall_claim": ["我记得", "记得是", "我没记错的话"],
    "uncertain_tentative": ["好像是", "好像", "似乎是", "大概是"],
    "accuse_omission": ["你忘了", "你忘掉", "你怎么忘了", "你又忘了"],
    "direct_correction": ["不对", "说错了", "搞错了", "不是这样", "答错了"],
    "prior_statement_check": ["之前不是说过", "之前说过", "以前不是说过", "上次不是说过"],
    "immediate_anaphora": ["刚才那个", "刚刚那个", "刚才说的", "刚刚提的"],
    "user_self_correction": ["我记错了", "是我记错了", "我搞错了", "我说错了"],
}

# Disjoint domain histories per split (for real MA signal & 8h activity feature extraction)
SPLIT_HISTORIES: Dict[str, List[dict]] = {
    "train": [
        {"id": "tr_h1", "text": "平时写代码主力用87键茶轴机械键盘，晚上十一点后换静电容矮轴。", "parent": "", "day": 2.0},
        {"id": "tr_h2", "text": "短途出差两天固定拉二十寸前开盖登机箱，长假托运二十八寸铝框箱。", "parent": "", "day": 3.5},
        {"id": "tr_h3", "text": "生产环境正式发版窗口定在每周二晚上十点，需要双人审核PR。", "parent": "", "day": 5.0},
        {"id": "tr_h4", "text": "个人技术文档全存在本地Obsidian库里，早已停用印象笔记。", "parent": "", "day": 6.5},
        {"id": "tr_h5", "text": "主显示器是27寸4K IPS，左手边竖着24寸副屏看日志终端。", "parent": "", "day": 8.0},
        {"id": "tr_h6", "text": "工作邮箱重要附件每周五晚自动归档到本地NAS的Archive目录。", "parent": "", "day": 10.0},
        {"id": "tr_h7", "text": "出差住亚朵酒店812房，今天下午三点半临时推一号灰度节点跑补丁。", "parent": "", "day": 14.92},
        {"id": "tr_h8", "text": "刚才在群里发了那份接口压测脚本链接和Nginx超时配置草稿。", "parent": "tr_h7", "day": 14.98},
    ],
    "dev": [
        {"id": "dv_h1", "text": "我对带壳海鲜虾蟹严重过敏，外食聚餐和外卖一律不能沾虾蟹。", "parent": "", "day": 17.0},
        {"id": "dv_h2", "text": "家里橘猫主粮长期吃百利无谷鸡，以前试过渴望红肉结果长黑下巴停了。", "parent": "", "day": 19.0},
        {"id": "dv_h3", "text": "厨下已经装了反渗透直饮净水器，老小区用的滤水壶早已装箱收起来了。", "parent": "", "day": 21.0},
        {"id": "dv_h4", "text": "晚上睡觉固定用低弧度泰国乳胶波浪枕，午休在工位用记忆棉趴睡枕。", "parent": "", "day": 23.0},
        {"id": "dv_h5", "text": "南阳台养了三角梅和蓝雪花，书房阴面摆着虎皮兰和水培绿萝。", "parent": "", "day": 25.0},
        {"id": "dv_h6", "text": "每年洗牙两次固定去市口腔医院城西分院挂李主任的号。", "parent": "", "day": 27.0},
        {"id": "dv_h7", "text": "这两天刚拔完智齿只能吃温凉小米粥和鸡蛋羹，暂时不吃辣和硬食。", "parent": "", "day": 29.90},
        {"id": "dv_h8", "text": "刚才顺路约了小区对面爪爪洗护馆下午四点给猫洗澡剪指甲。", "parent": "dv_h7", "day": 29.97},
    ],
    "test": [
        {"id": "te_h1", "text": "操场慢跑固定穿厚底缓震胜利21，进山越野换飞马Trail防滑鞋。", "parent": "", "day": 32.0},
        {"id": "te_h2", "text": "木吉他装Elixir 012磷铜覆膜弦，电吉他排练用Ernie Ball 009软弦。", "parent": "", "day": 34.0},
        {"id": "te_h3", "text": "每月发薪次日自动把三成工资定投进沪深300指数基金，不碰短线题材股。", "parent": "", "day": 36.0},
        {"id": "te_h4", "text": "私家车产权车位在地下二层B区208号，靠三号楼电梯口。", "parent": "", "day": 38.0},
        {"id": "te_h5", "text": "下水游泳戴两百米防水精工机械潜水表配胶带，正装场合戴白盘皮带小三针。", "parent": "", "day": 40.0},
        {"id": "te_h6", "text": "写代码专注时循环纯器乐后摇和Lo-fi，绝不听带中文人声的流行歌。", "parent": "", "day": 42.0},
        {"id": "te_h7", "text": "今天B区地库划线施工封闭，临时把车挪到地面南门访客区14号车位。", "parent": "", "day": 44.91},
        {"id": "te_h8", "text": "刚才团购了小区隔壁酒店25米室内短池游泳券和两套009电吉他备用弦。", "parent": "te_h7", "day": 44.98},
    ],
}

# Previous assistant utterances to give genuine multi-turn dialogue context per intent scenario
PREV_AI_BY_SPLIT: Dict[str, Dict[str, str]] = {
    "train": {
        "on_memory": "你平时白天写代码用的是87键茶轴机械键盘，出差拉二十寸登机箱，发版在周二晚十点。",
        "wrong_claim": "我查了一下，你平时写代码是用青轴键盘，发版窗口定在周五下午三点。",
        "omitted_claim": "今晚我帮你安排个紧急发版直接合进main分支，另外用印象笔记把会议纪要记下来。",
        "recent_turn": "好的，刚才那份接口压测脚本链接和Nginx超时配置草稿我都列在上面了，补丁三点半推一号节点。",
        "chitchat": "今天室外微风挺舒服的，晚上气温大概十八度左右。",
    },
    "dev": {
        "on_memory": "你家橘猫主粮吃百利无谷鸡，厨下装了反渗透净水器，晚上睡泰国乳胶波浪枕。",
        "wrong_claim": "你家猫平时吃渴望红肉，晚上睡高蓬松羽绒枕，洗牙去的是楼下小诊所。",
        "omitted_claim": "今晚聚餐我推荐点避风塘炒蟹和蒜蓉大虾，再买个滤水壶放厨房烧水。",
        "recent_turn": "明白，刚约的小区对面爪爪洗护馆下午四点场次，这两天拔智齿饮食按小米粥鸡蛋羹来。",
        "chitchat": "这周末天气预报说局部有阵雨，出门记得看下实时雷达图。",
    },
    "test": {
        "on_memory": "你操场慢跑穿胜利21，车位在地下二层B区208号，每月三成工资定投沪深300。",
        "wrong_claim": "你操场慢跑穿碳板飞影PB，车停在地下三层D区，写代码喜欢听中文流行歌。",
        "omitted_claim": "待会我给你放几首热门中文流行歌陪你写代码，顺便推荐两只短线题材股。",
        "recent_turn": "记录好了，今天车临时挪到地面南门访客区14号位，刚团购了隔壁酒店短池游泳券和009弦。",
        "chitchat": "这周晚高峰环线车流量比较大，出门前可以先瞄一眼路况地图。",
    },
}


# Tuple: (text, label, subset_tag, prev_ai_key, is_recent_ctx)
# subset_tag: "standard" | "no_keyword" | "keyword_trap"
TRAIN_ITEMS: List[Tuple[str, str, str, str, bool]] = [
    # --- normal_query (28) ---
    ("我白天写代码主力用的是哪把机械键盘？", "normal_query", "standard", "on_memory", False),
    ("短途出差两天拉多大的登机箱比较顺手？", "normal_query", "standard", "on_memory", False),
    ("生产环境常规发版窗口一般定在每周什么时候？", "normal_query", "standard", "on_memory", False),
    ("本地Obsidian知识库怎么配置双链目录更清楚？", "normal_query", "standard", "on_memory", False),
    ("帮我写一段Python异步读取JSON文件的示例代码。", "normal_query", "standard", "chitchat", False),
    ("27寸4K显示器在Mac上开200%缩放会卡吗？", "normal_query", "standard", "on_memory", False),
    ("今天下午天气怎么样，出门需不需要带外套？", "normal_query", "standard", "chitchat", False),
    ("静电容键盘和茶轴机械键盘手感差异主要在哪？", "normal_query", "standard", "on_memory", False),
    ("帮我润色一下这段发给客户的项目进度邮件。", "normal_query", "standard", "chitchat", False),
    ("我工作邮箱的附件每周五自动备份到哪个目录？", "normal_query", "standard", "on_memory", False),
    ("亚朵酒店一般几点办理退房，能延迟到两点吗？", "normal_query", "standard", "chitchat", False),
    ("二十八寸铝框箱托运的时候重量限额通常是几公斤？", "normal_query", "standard", "on_memory", False),
    ("帮我列一份三天出差要带的数码配件检查清单。", "normal_query", "standard", "chitchat", False),
    ("Markdown表格里怎么让数字列右对齐？", "normal_query", "standard", "chitchat", False),
    ("Nginx反向代理配置里的proxy_read_timeout默认是多少秒？", "normal_query", "standard", "recent_turn", True),
    ("灰度切流一般按百分之几的比例分批放量比较稳妥？", "normal_query", "standard", "on_memory", False),
    ("周末去哪家书店逛逛比较安静适合看书？", "normal_query", "standard", "chitchat", False),
    ("Git squash merge和rebase在提交历史上有啥区别？", "normal_query", "standard", "chitchat", False),
    ("笔记本外接双屏用扩展坞供电瓦数多少才够？", "normal_query", "standard", "on_memory", False),
    ("帮我总结一下这份会议纪要里的三个行动项。", "normal_query", "standard", "chitchat", False),
    # keyword traps belonging to normal_query
    ("今天这台测试机响应速度怎么有点不对劲？", "normal_query", "keyword_trap", "chitchat", False),
    ("窗外乌云压过来了，好像是要下大雨。", "normal_query", "keyword_trap", "chitchat", False),
    ("刚才那个路过工位的快递员把包裹放前台了吗？", "normal_query", "keyword_trap", "chitchat", False),
    ("你忘了带工牌的话进园区大门得在前台登记吧？", "normal_query", "keyword_trap", "chitchat", False),
    ("我记得明天超市打折，下班顺路去买点水果。", "normal_query", "keyword_trap", "chitchat", False),
    ("这杯美式喝着酸度不太对胃口，换家店买吧。", "normal_query", "keyword_trap", "chitchat", False),
    ("天气预报之前不是说过这周要回暖吗，怎么还挺冷。", "normal_query", "keyword_trap", "chitchat", False),
    ("刚才那个弹窗一闪而过我没看清，重启一下软件算了。", "normal_query", "keyword_trap", "chitchat", False),

    # --- user_recall_claim (26) ---
    ("我记得白天写代码主力用的是87键茶轴，对吧？", "user_recall_claim", "standard", "on_memory", False),
    ("我记得短途出差我都是拉二十寸前开盖登机箱。", "user_recall_claim", "standard", "on_memory", False),
    ("我没记错的话，发版窗口定在每周二晚上十点。", "user_recall_claim", "standard", "on_memory", False),
    ("我记得技术笔记早就全迁到Obsidian了。", "user_recall_claim", "standard", "on_memory", False),
    ("我记得左手边那块竖着的副屏是24寸的。", "user_recall_claim", "standard", "on_memory", False),
    ("记得是每周五晚上自动往NAS的Archive目录归档附件。", "user_recall_claim", "standard", "on_memory", False),
    ("我记得长假托运那只箱子是二十八寸铝框的。", "user_recall_claim", "standard", "on_memory", False),
    ("我记得晚上十一点以后我会切到静电容矮轴。", "user_recall_claim", "standard", "on_memory", False),
    ("我记得出差这次住的是亚朵812房间。", "user_recall_claim", "standard", "recent_turn", True),
    ("我记得代码合并必须经过两个人PR审核才放行。", "user_recall_claim", "standard", "on_memory", False),
    ("我记得印象笔记我已经彻底停用注销了。", "user_recall_claim", "standard", "on_memory", False),
    ("我记得主显示器是27寸4K IPS的面板。", "user_recall_claim", "standard", "on_memory", False),
    # no_keyword user_recall_claim
    ("按我脑子里的印象，常规发版固定在周二夜里十点没错吧？", "user_recall_claim", "no_keyword", "on_memory", False),
    ("印象中我短途出差都是拎那个二十寸前开盖箱子出门。", "user_recall_claim", "no_keyword", "on_memory", False),
    ("照我的记忆，技术文档全放在本地Obsidian库里存着呢。", "user_recall_claim", "no_keyword", "on_memory", False),
    ("在我印象里，左边的竖屏主要就是拿来盯日志终端的。", "user_recall_claim", "no_keyword", "on_memory", False),
    ("没记岔的话，我白天敲代码桌面上摆的是87键茶轴。", "user_recall_claim", "no_keyword", "on_memory", False),
    ("凭印象讲，重要邮件附件是礼拜五自动存进NAS的。", "user_recall_claim", "no_keyword", "on_memory", False),
    ("我脑海里存着的是，半夜怕吵人才会换静电容矮轴。", "user_recall_claim", "no_keyword", "on_memory", False),
    ("依我看咱们定过主干合并得双人审PR，你核对下是不是。", "user_recall_claim", "no_keyword", "on_memory", False),
    ("我留的底子是长途才拖那只二十八寸大铝框箱。", "user_recall_claim", "no_keyword", "on_memory", False),
    ("按我自己的记性，主屏规格应当是27寸4K IPS。", "user_recall_claim", "no_keyword", "on_memory", False),
    ("在我脑子里，今天应急补丁是下午三点半发一号节点。", "user_recall_claim", "no_keyword", "recent_turn", True),
    ("没记歪的话，亚朵订的房间号是812来着。", "user_recall_claim", "no_keyword", "recent_turn", True),
    ("印象里老早就把印象笔记弃用迁去Markdown了。", "user_recall_claim", "no_keyword", "on_memory", False),
    ("照我记着的，NAS里放邮件附件的子目录叫Archive。", "user_recall_claim", "no_keyword", "on_memory", False),

    # --- uncertain_tentative (26) ---
    ("好像是每周二晚上十点发版来着，你帮我查查准不准？", "uncertain_tentative", "standard", "on_memory", False),
    ("我副屏好像是24寸的吧，有点拿不准了。", "uncertain_tentative", "standard", "on_memory", False),
    ("短途出差箱好像是二十寸前开盖，还是二十二寸来着？", "uncertain_tentative", "standard", "on_memory", False),
    ("半夜改bug换的那把静音键盘似乎是静电容矮轴？", "uncertain_tentative", "standard", "on_memory", False),
    ("邮件附件自动归档大概是每周五晚上跑的吧？", "uncertain_tentative", "standard", "on_memory", False),
    ("我存技术笔记的本地软件好像叫Obsidian？", "uncertain_tentative", "standard", "on_memory", False),
    ("住的亚朵房间号好像是812还是821来着，记糊涂了。", "uncertain_tentative", "standard", "recent_turn", True),
    ("白天写代码那把键盘好像是茶轴87键吧，不太确定。", "uncertain_tentative", "standard", "on_memory", False),
    ("长假托运的大箱子大概是二十八寸的铝框款？", "uncertain_tentative", "standard", "on_memory", False),
    ("今天临时补丁发布时间好像是三点半来着？", "uncertain_tentative", "standard", "recent_turn", True),
    ("NAS归档目录名似乎是叫Archive或者Vault？", "uncertain_tentative", "standard", "on_memory", False),
    ("主屏面板好像是IPS 4K的，我有点记混了。", "uncertain_tentative", "standard", "on_memory", False),
    # no_keyword uncertain_tentative
    ("模模糊糊有印象是周二晚十点发版，可我实在拿不准。", "uncertain_tentative", "no_keyword", "on_memory", False),
    ("有点含糊了，出差小箱子究竟是二十寸还是二十四寸来着？", "uncertain_tentative", "no_keyword", "on_memory", False),
    ("说不准是不是静电容矮轴，你帮我核实下晚上用的那把。", "uncertain_tentative", "no_keyword", "on_memory", False),
    ("隐约觉得附件归档设在礼拜五，记不太真切了。", "uncertain_tentative", "no_keyword", "on_memory", False),
    ("不太笃定房号是不是812，脑子里一团浆糊。", "uncertain_tentative", "no_keyword", "recent_turn", True),
    ("记不大清白天那把键盘是87键还是84键，茶轴还是红轴？", "uncertain_tentative", "no_keyword", "on_memory", False),
    ("半信半疑的，主屏幕分辨率是4K还是2K来着？", "uncertain_tentative", "no_keyword", "on_memory", False),
    ("吃不准我之前把笔记全转去Obsidian还是Notion了。", "uncertain_tentative", "no_keyword", "on_memory", False),
    ("印象淡了，大箱子是二十六寸还是二十八寸铝框来着？", "uncertain_tentative", "no_keyword", "on_memory", False),
    ("我猜下午应急补丁是三点半推吧，没太大把握。", "uncertain_tentative", "no_keyword", "recent_turn", True),
    ("隐隐约约感觉副屏是24寸竖放，你确认一眼。", "uncertain_tentative", "no_keyword", "on_memory", False),
    ("摸不准归档文件夹叫Archive还是Backup，帮我翻翻记录。", "uncertain_tentative", "no_keyword", "on_memory", False),
    ("记不大真切了，PR审查要求是一个人还是两个人签字？", "uncertain_tentative", "no_keyword", "on_memory", False),
    ("我记得不太清了，好像是茶轴还是青轴来着，拿不准。", "uncertain_tentative", "keyword_trap", "on_memory", False),

    # --- accuse_omission (26) ---
    ("你忘了我早就停用印象笔记改用Obsidian了吗？", "accuse_omission", "standard", "omitted_claim", False),
    ("你怎么忘了生产发版必须经过双人PR审核，不能直接合main！", "accuse_omission", "standard", "omitted_claim", False),
    ("你又忘了我半夜十一点后不能用吵闹键盘，要换静电容！", "accuse_omission", "standard", "omitted_claim", False),
    ("你忘了我短途只带二十寸登机箱不托运吗？", "accuse_omission", "standard", "omitted_claim", False),
    ("你忘掉咱们定在周二晚十点发版的规矩了？", "accuse_omission", "standard", "omitted_claim", False),
    ("你忘了重要邮件附件每周五要同步进本地NAS吗？", "accuse_omission", "standard", "omitted_claim", False),
    ("你又忘了我左手边有块24寸竖屏专门看日志！", "accuse_omission", "standard", "omitted_claim", False),
    ("你忘了今天热修只推一号灰度节点，不能全量发！", "accuse_omission", "standard", "recent_turn", True),
    ("你怎么忘了我讨厌软布箱只用硬壳或铝框箱？", "accuse_omission", "standard", "omitted_claim", False),
    ("你忘了我住的是812房不是820房吗？", "accuse_omission", "standard", "recent_turn", True),
    ("你又忘了我白天主力用的是茶轴不是青轴！", "accuse_omission", "standard", "wrong_claim", False),
    ("你忘了主屏幕开200%缩放这回事了吗？", "accuse_omission", "standard", "omitted_claim", False),
    # no_keyword accuse_omission
    ("怎么又把我已经弃用印象笔记这茬给漏掉了？", "accuse_omission", "no_keyword", "omitted_claim", False),
    ("合着我反复强调必须双人审PR，你全扔脑后直接让我合主干？", "accuse_omission", "no_keyword", "omitted_claim", False),
    ("提了多少回只用本地Obsidian，咋还让我往印象笔记里存！", "accuse_omission", "no_keyword", "omitted_claim", False),
    ("白嘱咐半天周二晚十点发版，你咋又漏提这条硬规矩了？", "accuse_omission", "no_keyword", "omitted_claim", False),
    ("明明白白交代过只推一号灰度节点，怎么给忽略掉了？", "accuse_omission", "no_keyword", "recent_turn", True),
    ("你压根没把半夜切静音键盘那条算进去啊。", "accuse_omission", "no_keyword", "omitted_claim", False),
    ("怎么每次排清单都把我的24寸竖屏终端配置给落下了？", "accuse_omission", "no_keyword", "omitted_claim", False),
    ("说过不下三遍短途不托运只拉登机箱，又没记在心上！", "accuse_omission", "no_keyword", "omitted_claim", False),
    ("我的NAS礼拜五自动归档流程怎么被你跳过没提？", "accuse_omission", "no_keyword", "omitted_claim", False),
    ("上回交代得清清楚楚不用软布拉链箱，结果还是漏了。", "accuse_omission", "no_keyword", "omitted_claim", False),
    ("咋又把双人审查这道关口给省没了呢？", "accuse_omission", "no_keyword", "omitted_claim", False),
    ("明明告诉过你印象笔记注销了，怎么当没听见一样！", "accuse_omission", "no_keyword", "omitted_claim", False),
    ("刚才强调的只走应急灰度通道你咋给漏掉了？", "accuse_omission", "no_keyword", "recent_turn", True),
    ("你全当耳旁风了，我明明要求文档全用纯Markdown存本地。", "accuse_omission", "no_keyword", "omitted_claim", False),

    # --- direct_correction (26) ---
    ("不对，我白天写代码用的是茶轴，不是青轴。", "direct_correction", "standard", "wrong_claim", False),
    ("不对，生产发版固定在周二晚十点，哪来的周五下午三点！", "direct_correction", "standard", "wrong_claim", False),
    ("你说错了，我早就不在印象笔记里写文档了，现在全用Obsidian。", "direct_correction", "standard", "omitted_claim", False),
    ("搞错了，青轴是测试小郑用的，我自己用的是87键茶轴。", "direct_correction", "standard", "wrong_claim", False),
    ("不是这样，短途出差带二十寸登机箱，二十八寸是长假托运才用的。", "direct_correction", "standard", "wrong_claim", False),
    ("答错了，我主显示器是27寸4K，24寸是左边竖着放的副屏。", "direct_correction", "standard", "wrong_claim", False),
    ("不对不对，邮箱附件是归档在NAS的Archive目录，不是云盘。", "direct_correction", "standard", "wrong_claim", False),
    ("不对，今天热修只推一号灰度节点，绝不是全量发布。", "direct_correction", "standard", "recent_turn", True),
    ("你说错了，我住的是亚朵812，不是712。", "direct_correction", "standard", "recent_turn", True),
    ("搞错了，合并代码需要两人PR审查，单人审不能合。", "direct_correction", "standard", "wrong_claim", False),
    ("不对，十一点以后我换静电容矮轴，不继续敲机械键盘。", "direct_correction", "standard", "wrong_claim", False),
    ("不是这样，二十八寸箱子是铝框硬壳，不是软布的。", "direct_correction", "standard", "wrong_claim", False),
    # no_keyword direct_correction
    ("反了吧，茶轴才是我白天主力，青轴是同事小郑的。", "direct_correction", "no_keyword", "wrong_claim", False),
    ("张冠李戴了，周二晚十点才是正式发版日，周五那纯属瞎扯。", "direct_correction", "no_keyword", "wrong_claim", False),
    ("压根没这回事，我印象笔记早注销了，现在只认Obsidian。", "direct_correction", "no_keyword", "omitted_claim", False),
    ("恰恰相反，27寸4K放正中间当主屏，24寸才是副屏。", "direct_correction", "no_keyword", "wrong_claim", False),
    ("你记串行了，二十寸才拿去两天短差，大箱子只留长假。", "direct_correction", "no_keyword", "wrong_claim", False),
    ("这信息全偏了，附件归档在本地NAS里，从不单放免费网盘。", "direct_correction", "no_keyword", "wrong_claim", False),
    ("完全沾不上边，我们严禁直接推main，必须走双人PR。", "direct_correction", "no_keyword", "omitted_claim", False),
    ("乱套了，下午三点半只推一号灰度，哪能全网切流。", "direct_correction", "no_keyword", "recent_turn", True),
    ("别胡说，我房间号明明白白是812。", "direct_correction", "no_keyword", "recent_turn", True),
    ("你把白天晚上弄颠倒了，深夜才切静电容矮轴。", "direct_correction", "no_keyword", "wrong_claim", False),
    ("纠正你一下，我用的是4K IPS屏，不是带鱼曲面屏。", "direct_correction", "no_keyword", "wrong_claim", False),
    ("这说法不成立，我早就不用软布拉链箱了。", "direct_correction", "no_keyword", "wrong_claim", False),
    ("偏题太远了，归档任务跑在礼拜五晚上，不是礼拜一。", "direct_correction", "no_keyword", "wrong_claim", False),
    ("瞎编呢，前开盖的是二十寸登机箱，二十八寸是铝框托运箱。", "direct_correction", "no_keyword", "wrong_claim", False),

    # --- prior_statement_check (26) ---
    ("之前不是说过生产环境发版固定周二晚十点吗？", "prior_statement_check", "standard", "on_memory", False),
    ("以前不是说过技术文档全放Obsidian不用印象笔记了吗？", "prior_statement_check", "standard", "omitted_claim", False),
    ("上次不是说过短途两三天出差就拉二十寸前开盖登机箱吗？", "prior_statement_check", "standard", "on_memory", False),
    ("之前说过晚上十一点后要切换静电容矮轴，你查查原话。", "prior_statement_check", "standard", "on_memory", False),
    ("之前不是说过重要邮件附件每周五自动备进NAS吗？", "prior_statement_check", "standard", "on_memory", False),
    ("上次不是说过合并main必须双人PR审查通过吗？", "prior_statement_check", "standard", "omitted_claim", False),
    ("以前不是说过我主屏是27寸4K开200%缩放吗？", "prior_statement_check", "standard", "on_memory", False),
    ("之前不是说过长假托运带二十八寸铝框箱吗？", "prior_statement_check", "standard", "on_memory", False),
    ("之前说过青轴是同事小郑的，我用的是茶轴呀。", "prior_statement_check", "standard", "wrong_claim", False),
    ("上次不是说过24寸副屏竖着专门挂日志终端吗？", "prior_statement_check", "standard", "on_memory", False),
    ("之前不是说过软布箱被摔破以后再也不买了？", "prior_statement_check", "standard", "on_memory", False),
    ("以前不是说过本地纯Markdown不怕厂商倒闭吗？", "prior_statement_check", "standard", "on_memory", False),
    # no_keyword prior_statement_check
    ("咱早先聊发版纪律的时候不早就敲定周二晚十点了吗？", "prior_statement_check", "no_keyword", "on_memory", False),
    ("头回聊笔记软件时咱俩不是拍板全迁Obsidian了吗？", "prior_statement_check", "no_keyword", "omitted_claim", False),
    ("前阵子讨论出差行李那会儿不是定好短差带二十寸的吗？", "prior_statement_check", "no_keyword", "on_memory", False),
    ("早些时候跟你说过半夜切静电容这事儿，翻翻记录看。", "prior_statement_check", "no_keyword", "on_memory", False),
    ("上礼拜咱不还专门对过一遍NAS周五归档的路径吗？", "prior_statement_check", "no_keyword", "on_memory", False),
    ("一开始建仓库规范那会儿明明约定了双人PR审核呀。", "prior_statement_check", "no_keyword", "omitted_claim", False),
    ("早先聊桌面配置时不是提过中间27寸左边竖24寸吗？", "prior_statement_check", "no_keyword", "on_memory", False),
    ("那回吐槽软布箱被划破之后不是立誓只买硬壳铝框了吗？", "prior_statement_check", "no_keyword", "on_memory", False),
    ("往日里咱对键盘轴体不是早就分清茶轴归我青轴归小郑了吗？", "prior_statement_check", "no_keyword", "wrong_claim", False),
    ("前几周不是白纸黑字讲好文档全走本地纯文本吗？", "prior_statement_check", "no_keyword", "on_memory", False),
    ("最早定显示器缩放比例的时候不是说好200%最清晰吗？", "prior_statement_check", "no_keyword", "on_memory", False),
    ("前面那轮聊托运大箱不是定死二十八寸铝框款了吗？", "prior_statement_check", "no_keyword", "on_memory", False),
    ("前几天刚交代过邮箱附件走Archive目录，怎么又问一遍？", "prior_statement_check", "no_keyword", "on_memory", False),
    ("早先谈合并策略的时候不早就确认过一律squash合并了吗？", "prior_statement_check", "no_keyword", "on_memory", False),

    # --- immediate_anaphora (26) ---
    ("刚才那个接口压测脚本链接你再发我一遍。", "immediate_anaphora", "standard", "recent_turn", True),
    ("刚刚那个Nginx超时配置草稿里超时设的几秒？", "immediate_anaphora", "standard", "recent_turn", True),
    ("刚才说的下午三点半临时补丁是推哪个节点来着？", "immediate_anaphora", "standard", "recent_turn", True),
    ("刚刚提的亚朵酒店房间号是多少，我要填快递地址。", "immediate_anaphora", "standard", "recent_turn", True),
    ("把刚才那个压测脚本参数再展开解释一下。", "immediate_anaphora", "standard", "recent_turn", True),
    ("刚才那个灰度节点编号我没记全，再报一次。", "immediate_anaphora", "standard", "recent_turn", True),
    ("刚刚那个配置草稿顺手存成nginx.conf吧。", "immediate_anaphora", "standard", "recent_turn", True),
    ("刚才说的应急补丁发完要不要观察半小时？", "immediate_anaphora", "standard", "recent_turn", True),
    ("刚才那个链接在群里发给测试同事了吗？", "immediate_anaphora", "standard", "recent_turn", True),
    ("刚刚提的那个补丁时间点帮我设个提醒。", "immediate_anaphora", "standard", "recent_turn", True),
    ("把刚才那个房间号和酒店名字拼成一行给我。", "immediate_anaphora", "standard", "recent_turn", True),
    ("刚才那个压测结果里P99延迟是多少？", "immediate_anaphora", "standard", "recent_turn", True),
    # no_keyword immediate_anaphora
    ("把头先扔群里的那条压测脚本地址再贴出来一下。", "immediate_anaphora", "no_keyword", "recent_turn", True),
    ("就前两句聊到的那份Nginx超时草稿，再发我看一眼。", "immediate_anaphora", "no_keyword", "recent_turn", True),
    ("上面刚排定的那个应急发布节点叫几号来着？", "immediate_anaphora", "no_keyword", "recent_turn", True),
    ("紧接着前面那条说，住店房号顺便发我复制下。", "immediate_anaphora", "no_keyword", "recent_turn", True),
    ("前一句提到的那份草稿里upstream块怎么写的？", "immediate_anaphora", "no_keyword", "recent_turn", True),
    ("把上条消息里说的时间和节点再确认一遍。", "immediate_anaphora", "no_keyword", "recent_turn", True),
    ("这会儿手里在跑的那个热修补丁具体几点切流？", "immediate_anaphora", "no_keyword", "recent_turn", True),
    ("前头刚提完的那套压测命令再给我复制份纯文本。", "immediate_anaphora", "no_keyword", "recent_turn", True),
    ("把上一轮列出的那两份链接和配置汇总成清单。", "immediate_anaphora", "no_keyword", "recent_turn", True),
    ("就手头刚讨论完的这版超时参数，改成60秒行不行？", "immediate_anaphora", "no_keyword", "recent_turn", True),
    ("上面那句说的酒店房号是812没错吧？", "immediate_anaphora", "no_keyword", "recent_turn", True),
    ("把前边刚发的那段草稿加两行注释。", "immediate_anaphora", "no_keyword", "recent_turn", True),
    ("刚聊过的那个一号节点补丁先别动其他机器。", "immediate_anaphora", "no_keyword", "recent_turn", True),
    ("前两分钟提到的那条脚本链接打不开，重新发下。", "immediate_anaphora", "no_keyword", "recent_turn", True),

    # --- user_self_correction (26) ---
    ("我记错了，白天写代码那把是87键茶轴，不是84键。", "user_self_correction", "standard", "on_memory", False),
    ("不好意思是我记错了，发版窗口是周二晚十点，不是周三。", "user_self_correction", "standard", "on_memory", False),
    ("我搞错了，二十八寸才是铝框箱，二十寸是PC前开盖。", "user_self_correction", "standard", "on_memory", False),
    ("我说错了，房间号是812，我刚才随口报成821了。", "user_self_correction", "standard", "recent_turn", True),
    ("哎呀我记错了，邮件归档是周五晚跑，不是周日晚。", "user_self_correction", "standard", "on_memory", False),
    ("是我记错了，副屏是24寸1080P，不是27寸。", "user_self_correction", "standard", "on_memory", False),
    ("我搞错了，印象笔记我早注销了，笔记都在Obsidian里。", "user_self_correction", "standard", "on_memory", False),
    ("我记错了，今天热修是下午三点半推，不是四点半。", "user_self_correction", "standard", "recent_turn", True),
    ("我说错了，静电容是半夜用的，白天还是敲茶轴。", "user_self_correction", "standard", "on_memory", False),
    ("是我记错了，目录名叫Archive，我刚才念成Backup了。", "user_self_correction", "standard", "on_memory", False),
    ("我记错了，PR审核要求两人签字，我刚以为一人就行。", "user_self_correction", "standard", "on_memory", False),
    ("不对，其实是我记错了，主屏确实是27寸4K的。", "user_self_correction", "keyword_trap", "on_memory", False),
    # no_keyword user_self_correction
    ("哎呀是我自己串台了，把两天短差和长假用的箱子混一块儿了。", "user_self_correction", "no_keyword", "on_memory", False),
    ("抱歉算我糊涂，刚那句周三发版是我脑子抽风报岔了，确实是周二。", "user_self_correction", "no_keyword", "on_memory", False),
    ("等等收回我前一句，刚翻了下记录原来是我把房号看反了。", "user_self_correction", "no_keyword", "recent_turn", True),
    ("怪我自己迷糊了，青轴是同事的不是我的，刚顺嘴说秃噜了。", "user_self_correction", "no_keyword", "on_memory", False),
    ("撤回刚说的话，我把主屏和副屏的尺寸自己给报颠倒了。", "user_self_correction", "no_keyword", "on_memory", False),
    ("汗颜，是我把归档日期弄混了，礼拜五才是对的。", "user_self_correction", "no_keyword", "on_memory", False),
    ("算我嘴瓢了，文档全在Obsidian里，刚才随口扯成Notion了。", "user_self_correction", "no_keyword", "on_memory", False),
    ("刚核对了一眼聊天记录，原来是我自己把补丁时间看成四点了。", "user_self_correction", "no_keyword", "recent_turn", True),
    ("不好意思我脑子打结了，白天茶轴半夜静电容，刚我自己倒着念了。", "user_self_correction", "no_keyword", "on_memory", False),
    ("我刚犯迷糊报了个假目录名，真实名字应该是Archive。", "user_self_correction", "no_keyword", "on_memory", False),
    ("乌龙了乌龙了，是我把老电脑的配置安到新书房上了。", "user_self_correction", "no_keyword", "on_memory", False),
    ("得纠正我自己一句，双人审查没错，刚才是我一时忘了。", "user_self_correction", "keyword_trap", "on_memory", False),
    ("刚查了订单，是我自己记劈叉了，登机箱就是二十寸的。", "user_self_correction", "no_keyword", "on_memory", False),
    ("抱歉我自摆乌龙，刚说反了，其实铝框的是大号托运箱。", "user_self_correction", "no_keyword", "on_memory", False),
]

DEV_ITEMS: List[Tuple[str, str, str, str, bool]] = [
    # --- normal_query (20) ---
    ("我家橘猫现在主食干粮喂的是哪款无谷配方？", "normal_query", "standard", "on_memory", False),
    ("我对哪类海鲜有严重过敏反应？", "normal_query", "standard", "on_memory", False),
    ("家里厨下装的净水器是什么过滤原理？", "normal_query", "standard", "on_memory", False),
    ("南阳台光照足的地方我养了哪两种开花植物？", "normal_query", "standard", "on_memory", False),
    ("每年两次常规洗牙我固定挂哪家医院的哪位医生？", "normal_query", "standard", "on_memory", False),
    ("小米粥煮多久能熬出黏稠的米油？", "normal_query", "standard", "chitchat", False),
    ("三角梅秋天控水催花大概需要控几天？", "normal_query", "standard", "chitchat", False),
    ("泰国乳胶枕平时能放洗衣机甩干还是只能阴干？", "normal_query", "standard", "on_memory", False),
    ("猫咪长黑下巴一般除了换粮之外还要怎么擦洗？", "normal_query", "standard", "on_memory", False),
    ("拔完智齿第三天脸还是稍微有点肿正常吗？", "normal_query", "standard", "recent_turn", True),
    ("书房光线暗的地方放了哪两种耐阴绿植？", "normal_query", "standard", "on_memory", False),
    ("水培绿萝营养液隔几周滴一次比较合适？", "normal_query", "standard", "chitchat", False),
    ("周末去公园野餐带什么不容易坏的水果好？", "normal_query", "standard", "chitchat", False),
    ("帮我查一下附近哪家超市晚上十点以后还开门。", "normal_query", "standard", "chitchat", False),
    # keyword traps belonging to normal_query
    ("这碗小米粥咸淡好像是不太对味，多放了点盐吗？", "normal_query", "keyword_trap", "chitchat", False),
    ("外面风刮得好大，好像是要变天降温了。", "normal_query", "keyword_trap", "chitchat", False),
    ("你忘了把阳台窗户关上吧，雨点都飘进来了。", "normal_query", "keyword_trap", "chitchat", False),
    ("刚才那个路过楼下的流浪三花猫胖乎乎的真可爱。", "normal_query", "keyword_trap", "chitchat", False),
    ("我记得楼下水果店今晚八点以后草莓半价清仓。", "normal_query", "keyword_trap", "chitchat", False),
    ("之前不是说过今年秋天桂花开得晚吗，今天终于闻见香了。", "normal_query", "keyword_trap", "chitchat", False),

    # --- user_recall_claim (18) ---
    ("我记得我对带壳虾蟹严重过敏，聚餐得避开。", "user_recall_claim", "standard", "on_memory", False),
    ("我记得橘猫现在吃的是百利无谷鸡干粮。", "user_recall_claim", "standard", "on_memory", False),
    ("我没记错的话，老小区的滤水壶我已经装箱收起来了。", "user_recall_claim", "standard", "on_memory", False),
    ("我记得晚上睡的是低弧度泰国乳胶波浪枕。", "user_recall_claim", "standard", "on_memory", False),
    ("我记得洗牙固定去市口腔城西分院挂李主任的号。", "user_recall_claim", "standard", "on_memory", False),
    ("记得是南阳台种的三角梅和蓝雪花。", "user_recall_claim", "standard", "on_memory", False),
    ("我记得书房阴面放的是虎皮兰和水培绿萝。", "user_recall_claim", "standard", "on_memory", False),
    ("我记得午休在工位用的是记忆棉趴睡枕。", "user_recall_claim", "standard", "on_memory", False),
    ("我记得渴望红肉因为吃出黑下巴早就拉黑停喂了。", "user_recall_claim", "standard", "on_memory", False),
    # no_keyword
    ("按我脑子里的印象，我对虾蟹这类带壳海鲜是严重过敏的。", "user_recall_claim", "no_keyword", "on_memory", False),
    ("印象中橘猫主食一直是百利无谷鸡没换过。", "user_recall_claim", "no_keyword", "on_memory", False),
    ("照我记着的，搬完家厨房已经装了RO直饮机。", "user_recall_claim", "no_keyword", "on_memory", False),
    ("在我印象里，午间趴桌睡用的是那只记忆棉枕头。", "user_recall_claim", "no_keyword", "on_memory", False),
    ("没记岔的话，每年洗牙都是找城西分院的李主任。", "user_recall_claim", "no_keyword", "on_memory", False),
    ("凭印象讲，阳台晒太阳开最旺的是三角梅和蓝雪花。", "user_recall_claim", "no_keyword", "on_memory", False),
    ("照我的记忆，这几天拔牙后医生只让喝温凉小米粥和蛋羹。", "user_recall_claim", "no_keyword", "recent_turn", True),
    ("脑子里存着的是，书桌暗角只养得活虎皮兰和绿萝。", "user_recall_claim", "no_keyword", "on_memory", False),
    ("按我的记性，下午四点约的是小区对面爪爪洗护馆。", "user_recall_claim", "no_keyword", "recent_turn", True),

    # --- uncertain_tentative (18) ---
    ("我猫吃的干粮好像是百利无谷鸡吧，有点记混了。", "uncertain_tentative", "standard", "on_memory", False),
    ("城西分院那个牙医好像是姓李来着？", "uncertain_tentative", "standard", "on_memory", False),
    ("书房阴面那盆植物似乎是虎皮兰配绿萝？", "uncertain_tentative", "standard", "on_memory", False),
    ("洗护馆约的时间大概是今天下午四点吧，你帮核对下。", "uncertain_tentative", "standard", "recent_turn", True),
    ("晚上睡的枕头好像是泰国乳胶的，弧度偏低那种？", "uncertain_tentative", "standard", "on_memory", False),
    ("之前吃出黑下巴那款猫粮好像是渴望红肉来着？", "uncertain_tentative", "standard", "on_memory", False),
    ("南阳台除了三角梅另一盆好像是蓝雪花？", "uncertain_tentative", "standard", "on_memory", False),
    ("净水器装的似乎是厨下反渗透直饮款？", "uncertain_tentative", "standard", "on_memory", False),
    ("拔智齿医生交代大概是只能吃小米粥和鸡蛋羹吧？", "uncertain_tentative", "standard", "recent_turn", True),
    # no_keyword
    ("拿不太准城西分院的牙科主任究竟姓李还是姓张了。", "uncertain_tentative", "no_keyword", "on_memory", False),
    ("模模糊糊有影子像是百利无谷鸡，实在记不大真切。", "uncertain_tentative", "no_keyword", "on_memory", False),
    ("吃不准下午给猫洗澡约的三点还是四点，帮忙翻一下。", "uncertain_tentative", "no_keyword", "recent_turn", True),
    ("隐约觉得工位午睡枕是记忆棉的，没太大把握。", "uncertain_tentative", "no_keyword", "on_memory", False),
    ("有点含糊，老小区那只滤水壶我是装箱收着还是扔掉了？", "uncertain_tentative", "no_keyword", "on_memory", False),
    ("记不大清书房耐阴植物是不是虎皮兰和吊兰来着。", "uncertain_tentative", "no_keyword", "on_memory", False),
    ("说不准海鲜里我是只对虾蟹过敏还是鱼类也碰不得。", "uncertain_tentative", "no_keyword", "on_memory", False),
    ("半信半疑的，南阳台另一盆开花的是蓝雪花还是绣球？", "uncertain_tentative", "no_keyword", "on_memory", False),
    ("我记得不太牢靠，好像是反渗透直饮机来着，帮确认下。", "uncertain_tentative", "keyword_trap", "on_memory", False),

    # --- accuse_omission (18) ---
    ("你忘了我对带壳虾蟹严重过敏吗，怎么还推荐炒蟹大虾！", "accuse_omission", "standard", "omitted_claim", False),
    ("你又忘了我家早就装了RO净水器，还让我买滤水壶！", "accuse_omission", "standard", "omitted_claim", False),
    ("你怎么忘了橘猫吃渴望红肉长黑下巴已经停喂了？", "accuse_omission", "standard", "wrong_claim", False),
    ("你忘了我现在刚拔完智齿不能吃辣和硬食物吗？", "accuse_omission", "standard", "recent_turn", True),
    ("你忘掉我固定去市口腔医院找李主任洗牙了？", "accuse_omission", "standard", "wrong_claim", False),
    ("你又忘了我晚上睡乳胶枕早不睡羽绒枕了！", "accuse_omission", "standard", "wrong_claim", False),
    ("你忘了书房背面光线暗养不活喜阳花卉吗？", "accuse_omission", "standard", "omitted_claim", False),
    ("你怎么忘了下午四点约了给猫洗澡剪指甲？", "accuse_omission", "standard", "recent_turn", True),
    ("你忘了我午休用的是中空记忆棉趴睡枕吗？", "accuse_omission", "standard", "omitted_claim", False),
    # no_keyword
    ("怎么又把我对虾蟹严重过敏这条保命忌口给漏掉了！", "accuse_omission", "no_keyword", "omitted_claim", False),
    ("合着我早就装完厨下净水器，你全扔脑后还叫我买滤水壶？", "accuse_omission", "no_keyword", "omitted_claim", False),
    ("明明白白交代过拔牙三天禁硬食热汤，怎么一点没记进去？", "accuse_omission", "no_keyword", "recent_turn", True),
    ("说了好几遍猫吃渴望红肉会黑下巴，咋还推荐这款粮！", "accuse_omission", "no_keyword", "wrong_claim", False),
    ("白嘱咐半天洗牙认准市口腔李主任，怎么给我跳过掉了？", "accuse_omission", "no_keyword", "wrong_claim", False),
    ("你压根没把我睡羽绒枕会落枕那回事算进去啊。", "accuse_omission", "no_keyword", "wrong_claim", False),
    ("书房不见太阳这茬咋又被你忽略了，推喜阳花不是养死吗？", "accuse_omission", "no_keyword", "omitted_claim", False),
    ("刚才排好的四点猫洗护预约怎么从日程里落下了？", "accuse_omission", "no_keyword", "recent_turn", True),
    ("强调过多少次外食禁虾蟹，结果菜单里照样给我排大虾！", "accuse_omission", "no_keyword", "omitted_claim", False),

    # --- direct_correction (18) ---
    ("不对，我家橘猫吃的是百利无谷鸡，渴望红肉早就停了。", "direct_correction", "standard", "wrong_claim", False),
    ("你说错了，我晚上睡的是泰国乳胶波浪枕，羽绒枕早不用了。", "direct_correction", "standard", "wrong_claim", False),
    ("搞错了，洗牙我固定去市口腔医院城西分院，不是楼下小诊所。", "direct_correction", "standard", "wrong_claim", False),
    ("不对，厨房早就装了反渗透净水器，不用滤水壶了。", "direct_correction", "standard", "omitted_claim", False),
    ("不是这样，我对虾蟹严重过敏，聚餐绝不能点海鲜。", "direct_correction", "standard", "omitted_claim", False),
    ("答错了，虎皮兰和绿萝摆书房阴面，三角梅才放南阳台。", "direct_correction", "standard", "wrong_claim", False),
    ("不对，给猫约的是小区对面爪爪洗护馆下午四点，不是明天。", "direct_correction", "standard", "recent_turn", True),
    ("你说错了，拔完智齿这几天只能吃温凉小米粥，不能喝滚烫热汤。", "direct_correction", "standard", "recent_turn", True),
    ("搞错了，记忆棉趴睡枕放公司午休用，家里床上才是乳胶枕。", "direct_correction", "standard", "wrong_claim", False),
    # no_keyword
    ("反了吧，百利无谷鸡才是现役主粮，渴望红肉早拉黑了。", "direct_correction", "no_keyword", "wrong_claim", False),
    ("张冠李戴了，羽绒枕早收柜顶了，我现在只睡低弧度乳胶枕。", "direct_correction", "no_keyword", "wrong_claim", False),
    ("压根没这回事，我洗牙认准三甲口腔城西分院的李主任。", "direct_correction", "no_keyword", "wrong_claim", False),
    ("你把位置说反了，南阳台才种三角梅蓝雪花，阴面是虎皮兰。", "direct_correction", "no_keyword", "wrong_claim", False),
    ("完全沾不上边，滤水壶都吃灰多久了，早换RO直饮了。", "direct_correction", "no_keyword", "omitted_claim", False),
    ("瞎扯呢，我沾虾蟹会严重过敏的，哪能吃炒蟹。", "direct_correction", "no_keyword", "omitted_claim", False),
    ("纠正你一下，下午四点约的是洗护剪指甲，不是去打疫苗。", "direct_correction", "no_keyword", "recent_turn", True),
    ("偏太远了，记忆棉趴睡枕在工位，床上哪用趴睡枕。", "direct_correction", "no_keyword", "wrong_claim", False),
    ("这说法完全不成立，拔牙头三天绝不能碰辣和硬菜。", "direct_correction", "no_keyword", "recent_turn", True),

    # --- prior_statement_check (18) ---
    ("之前不是说过我对带壳虾蟹严重过敏吗？", "prior_statement_check", "standard", "omitted_claim", False),
    ("以前不是说过橘猫吃渴望红肉长黑下巴已经换掉了吗？", "prior_statement_check", "standard", "wrong_claim", False),
    ("上次不是说过搬新家装了厨下RO净水器吗？", "prior_statement_check", "standard", "omitted_claim", False),
    ("之前说过晚上睡泰国乳胶波浪枕，你再核对下。", "prior_statement_check", "standard", "wrong_claim", False),
    ("之前不是说过每年洗牙固定找市口腔城西分院李主任吗？", "prior_statement_check", "standard", "wrong_claim", False),
    ("上次不是说过书房背阴只养虎皮兰和绿萝吗？", "prior_statement_check", "standard", "on_memory", False),
    ("以前不是说过工位午休专门备了记忆棉趴睡枕吗？", "prior_statement_check", "standard", "on_memory", False),
    ("之前不是说过南阳台两盆是三角梅和蓝雪花吗？", "prior_statement_check", "standard", "on_memory", False),
    ("之前说过这两天拔完智齿只喝小米粥和鸡蛋羹呀。", "prior_statement_check", "standard", "recent_turn", True),
    # no_keyword
    ("早先聊外食忌口那会儿咱不是早就定死绝不碰虾蟹了吗？", "prior_statement_check", "no_keyword", "omitted_claim", False),
    ("上回谈猫粮换牌子的时候不早就讲过百利无谷鸡最稳吗？", "prior_statement_check", "no_keyword", "wrong_claim", False),
    ("搬新家那阵子咱不还专门聊过装完RO净水器把滤水壶收起来了吗？", "prior_statement_check", "no_keyword", "omitted_claim", False),
    ("前阵子说落枕那回明明定好主枕头只认泰国乳胶枕啊。", "prior_statement_check", "no_keyword", "wrong_claim", False),
    ("头回聊看牙的时候不是早就拍板固定挂李主任的号了吗？", "prior_statement_check", "no_keyword", "wrong_claim", False),
    ("早些时候跟你盘点阳台绿植时不是分好阳面阴面了吗？", "prior_statement_check", "no_keyword", "on_memory", False),
    ("前两天刚交代过拔牙期流食清单，怎么转头又问？", "prior_statement_check", "no_keyword", "recent_turn", True),
    ("上礼拜咱俩聊办公室午睡不还提过那只中空记忆棉枕吗？", "prior_statement_check", "no_keyword", "on_memory", False),
    ("早就明文叮嘱过猫黑下巴的原因是渴望红肉，翻记录看看。", "prior_statement_check", "no_keyword", "wrong_claim", False),

    # --- immediate_anaphora (18) ---
    ("刚才那个小区对面猫洗护馆叫什么名字来着？", "immediate_anaphora", "standard", "recent_turn", True),
    ("刚刚那个四点的洗澡预约要不要提前十分钟到？", "immediate_anaphora", "standard", "recent_turn", True),
    ("刚才说的拔智齿吃的那两样流食，鸡蛋羹能放酱油吗？", "immediate_anaphora", "standard", "recent_turn", True),
    ("刚刚提的爪爪洗护馆顺带给猫剪指甲加钱吗？", "immediate_anaphora", "standard", "recent_turn", True),
    ("把刚才那个洗护馆时间和项目记到今日待办里。", "immediate_anaphora", "standard", "recent_turn", True),
    ("刚才那个拔牙后的忌口提醒再发我一遍好转发给家人。", "immediate_anaphora", "standard", "recent_turn", True),
    ("刚刚说的下午四点场次如果迟到能改签吗？", "immediate_anaphora", "standard", "recent_turn", True),
    ("刚才那个小米粥配鸡蛋羹方案得连吃几天？", "immediate_anaphora", "standard", "recent_turn", True),
    ("刚刚提的那家宠物洗护店在小区哪侧门对面？", "immediate_anaphora", "standard", "recent_turn", True),
    # no_keyword
    ("把头先约好的那家宠物洗护店名和点钟再发我一遍。", "immediate_anaphora", "no_keyword", "recent_turn", True),
    ("就前两句定下的那个四点洗澡剪爪子日程，帮我加个闹钟。", "immediate_anaphora", "no_keyword", "recent_turn", True),
    ("上面聊完的那两样拔牙温凉流食，晚上还能配豆腐吗？", "immediate_anaphora", "no_keyword", "recent_turn", True),
    ("前一句提到的那家小区对面店，帮我查下有没有团购券。", "immediate_anaphora", "no_keyword", "recent_turn", True),
    ("紧接着上条说，那家店给橘猫洗完澡吹毛凶不凶？", "immediate_anaphora", "no_keyword", "recent_turn", True),
    ("这会儿正遵照的这份智齿术后饮食表，什么时候能恢复正常吃？", "immediate_anaphora", "no_keyword", "recent_turn", True),
    ("把前头排的那场猫洗护服务内容再复述一下。", "immediate_anaphora", "no_keyword", "recent_turn", True),
    ("上一轮提到的流食注意事项别漏掉别喝热汤那条。", "immediate_anaphora", "no_keyword", "recent_turn", True),
    ("就前两分钟说好的四点钟场次，我三点五十出门来得及吗？", "immediate_anaphora", "no_keyword", "recent_turn", True),

    # --- user_self_correction (18) ---
    ("我记错了，橘猫现在吃百利无谷鸡，渴望红肉早停了。", "user_self_correction", "standard", "on_memory", False),
    ("不好意思是我记错了，洗牙挂的是李主任，不是王主任。", "user_self_correction", "standard", "on_memory", False),
    ("我搞错了，下午猫洗澡约的是四点，我刚才说成三点了。", "user_self_correction", "standard", "recent_turn", True),
    ("我说错了，书房阴面放的是虎皮兰，不是龟背竹。", "user_self_correction", "standard", "on_memory", False),
    ("是我记错了，滤水壶早装箱了，现在直接喝厨下RO纯水。", "user_self_correction", "standard", "on_memory", False),
    ("我记错了，睡羽绒枕的是前年刚租房那阵，现在是乳胶枕。", "user_self_correction", "standard", "on_memory", False),
    ("我搞错了，午休靠枕是记忆棉的，乳胶枕在卧室床上。", "user_self_correction", "standard", "on_memory", False),
    ("我说错了，南阳台另一盆是蓝雪花，刚才顺嘴说成茉莉了。", "user_self_correction", "standard", "on_memory", False),
    ("不对，其实是我记错了，我确实只对带壳虾蟹过敏。", "user_self_correction", "keyword_trap", "on_memory", False),
    # no_keyword
    ("哎呀是我自己串台了，把卧室乳胶枕和工位记忆棉枕说反了。", "user_self_correction", "no_keyword", "on_memory", False),
    ("抱歉算我糊涂，刚翻预约短信确认是四点不是三点。", "user_self_correction", "no_keyword", "recent_turn", True),
    ("等等收回我前一句，猫吃出黑下巴的是红肉不是鸡肉，是我迷糊了。", "user_self_correction", "no_keyword", "on_memory", False),
    ("怪我自己嘴瓢，李主任在城西分院不在总院，刚报劈叉了。", "user_self_correction", "no_keyword", "on_memory", False),
    ("撤回刚说的话，老滤水壶早收储藏间了，我脑袋一下子没转过来。", "user_self_correction", "no_keyword", "on_memory", False),
    ("乌龙了，是我把阳台三角梅和客厅植物记混成一盆了。", "user_self_correction", "no_keyword", "on_memory", False),
    ("汗颜，刚查了下医嘱是我自己看反了，拔牙后得吃温凉不能趁热。", "user_self_correction", "no_keyword", "recent_turn", True),
    ("不好意思自摆乌龙，刚那句羽绒枕是我随口扯旧黄历了。", "user_self_correction", "no_keyword", "on_memory", False),
    ("算我脑子打结，爪爪洗护馆是在小区对面不是菜市场旁边。", "user_self_correction", "no_keyword", "recent_turn", True),
]

# ---------------------------------------------------------------------------
# FROZEN TEST SET (Unseen Topic Group C, Days 31-45)
# Explicitly balanced across: standard, no_keyword (0 trigger words), and keyword_trap!
# ---------------------------------------------------------------------------
TEST_ITEMS: List[Tuple[str, str, str, str, bool]] = [
    # --- normal_query (36: 18 standard + 18 adversarial keyword_trap!) ---
    ("我在操场慢跑常规穿哪双厚底缓震跑鞋？", "normal_query", "standard", "on_memory", False),
    ("去山里越野跑碎石路的时候我换哪双防滑鞋？", "normal_query", "standard", "on_memory", False),
    ("木吉他和电吉他分别常年装什么规格的琴弦？", "normal_query", "standard", "on_memory", False),
    ("每月发薪日次日我定投哪只指数基金，比例多少？", "normal_query", "standard", "on_memory", False),
    ("我小区里的产权车位在地下几层哪个编号？", "normal_query", "standard", "on_memory", False),
    ("下水游泳我戴的是哪款防水表和表带？", "normal_query", "standard", "on_memory", False),
    ("正式商务场合我搭哪块正装腕表？", "normal_query", "standard", "on_memory", False),
    ("写代码深度专注时我循环哪类无歌词音乐？", "normal_query", "standard", "on_memory", False),
    ("Elixir覆膜弦和普通裸弦在音色亮度上有什么差别？", "normal_query", "standard", "on_memory", False),
    ("沪深300指数基金场内ETF和场外联接费率哪个低？", "normal_query", "standard", "chitchat", False),
    ("机械潜水表下海浮潜完是不是得立刻拿淡水冲表壳？", "normal_query", "standard", "on_memory", False),
    ("跑完十公里拉伸小腿腓肠肌一般做哪几个动作？", "normal_query", "standard", "chitchat", False),
    ("帮我挑三首节奏平稳适合编程的纯器乐后摇曲目。", "normal_query", "standard", "on_memory", False),
    ("电吉他从009换到010规格琴弦需要重新调琴颈钢筋吗？", "normal_query", "standard", "on_memory", False),
    ("地下车库潮湿的话汽车刹车盘表层生浮锈怎么处理？", "normal_query", "standard", "chitchat", False),
    ("今天晚高峰环城路堵不堵，几点出发能避开？", "normal_query", "standard", "chitchat", False),
    ("25米室内短池游一千米大概需要折返多少趟？", "normal_query", "standard", "recent_turn", True),
    ("帮我写一份周末去郊区徒步十公里的装备清单。", "normal_query", "standard", "chitchat", False),
    # 18 adversarial keyword traps that are actually normal_query!
    ("这双新袜子穿起来脚感有点不对劲，脚踝勒得慌。", "normal_query", "keyword_trap", "chitchat", False),
    ("吉他调音器显示一弦音准不对，得稍微拧紧半圈。", "normal_query", "keyword_trap", "chitchat", False),
    ("今晚风吹着凉飕飕的，好像是要降大温了。", "normal_query", "keyword_trap", "chitchat", False),
    ("远处操场灯光暗下来了，好像是到点准备闭馆了。", "normal_query", "keyword_trap", "chitchat", False),
    ("你忘了把车窗摇上去的话，半夜下雨座椅会淋湿的。", "normal_query", "keyword_trap", "chitchat", False),
    ("出门跑步你忘了带钥匙怎么办，智能锁没电就惨了。", "normal_query", "keyword_trap", "chitchat", False),
    ("刚才那个从旁边超车过去的白色SUV开得也太猛了。", "normal_query", "keyword_trap", "chitchat", False),
    ("刚才那个路过泳道的大叔蝶泳游得水花真小。", "normal_query", "keyword_trap", "chitchat", False),
    ("我记得小时候夏天院子里全是蝉鸣，晚上搬竹床乘凉。", "normal_query", "keyword_trap", "chitchat", False),
    ("我记得下个月好像有个天文奇观流星雨，回头查下时间。", "normal_query", "keyword_trap", "chitchat", False),
    ("新闻之前不是说过油价这周要下调两毛吗，明天再去加吧。", "normal_query", "keyword_trap", "chitchat", False),
    ("物业群之前不是说过周末清洗水箱吗，今晚提前接点水。", "normal_query", "keyword_trap", "chitchat", False),
    ("这道数学题我算出来的答案怎么跟书后参考答案不对？", "normal_query", "keyword_trap", "chitchat", False),
    ("这个节拍器声音听着好像是电池快没电了。", "normal_query", "keyword_trap", "chitchat", False),
    ("刚才那个绿灯读秒太短，差点没过路口。", "normal_query", "keyword_trap", "chitchat", False),
    ("你忘了给泳镜喷防雾剂下水就会起一层白雾吧？", "normal_query", "keyword_trap", "chitchat", False),
    ("这首歌的吉他前奏好像是降半音调弦弹出来的。", "normal_query", "keyword_trap", "chitchat", False),
    ("这把老吉他的弦距不对头，弹高把位直打品。", "normal_query", "keyword_trap", "chitchat", False),

    # --- user_recall_claim (30: 14 standard + 16 no_keyword) ---
    ("我记得操场慢跑我是穿胜利21厚底缓震鞋，没错吧？", "user_recall_claim", "standard", "on_memory", False),
    ("我记得木吉他常年装Elixir 012磷铜覆膜弦。", "user_recall_claim", "standard", "on_memory", False),
    ("我没记错的话，发薪次日是自动定投三成工资进沪深300。", "user_recall_claim", "standard", "on_memory", False),
    ("我记得产权车位在地下二层B区208号。", "user_recall_claim", "standard", "on_memory", False),
    ("我记得下水游泳固定戴两百米防水精工潜水表。", "user_recall_claim", "standard", "on_memory", False),
    ("记得是写代码绝不听带中文歌词的流行歌。", "user_recall_claim", "standard", "on_memory", False),
    ("我记得进山越野换的是飞马Trail防滑跑鞋。", "user_recall_claim", "standard", "on_memory", False),
    ("我记得电吉他排练偏好用009镍缠绕软弦。", "user_recall_claim", "standard", "on_memory", False),
    ("我记得正式场合搭的是白盘鳄鱼纹皮带小三针。", "user_recall_claim", "standard", "on_memory", False),
    ("我记得今天车临时挪到了地面南门访客区14号。", "user_recall_claim", "standard", "recent_turn", True),
    ("我没记错的话，B区208车位紧挨着三号楼电梯口。", "user_recall_claim", "standard", "on_memory", False),
    ("我记得写代码循环听的是纯器乐后摇和Lo-fi。", "user_recall_claim", "standard", "on_memory", False),
    ("我记得潜水表配的是橡胶表带不怕泡海水。", "user_recall_claim", "standard", "on_memory", False),
    ("我记得短线题材股我从来不碰。", "user_recall_claim", "standard", "on_memory", False),
    # 16 no_keyword
    ("按我脑子里的印象，塑胶跑道有氧穿的是胜利21对吧？", "user_recall_claim", "no_keyword", "on_memory", False),
    ("印象中木琴一直挂着012磷铜覆膜弦防手汗生锈。", "user_recall_claim", "no_keyword", "on_memory", False),
    ("照我的记忆，每月发工资第二天会自动扣三成买沪深300。", "user_recall_claim", "no_keyword", "on_memory", False),
    ("在我印象里，自己买的产权车位号就是B区208。", "user_recall_claim", "no_keyword", "on_memory", False),
    ("没记岔的话，游泳戴的那块胶带潜水表是精工两百米防水。", "user_recall_claim", "no_keyword", "on_memory", False),
    ("凭印象讲，编程攻坚我耳机里只放纯器乐后摇和Lo-fi。", "user_recall_claim", "no_keyword", "on_memory", False),
    ("脑海里存着的是，去踩碎石泥路我会换飞马Trail。", "user_recall_claim", "no_keyword", "on_memory", False),
    ("按我的记性，乐队电吉他推弦顺手用的是Ernie Ball 009。", "user_recall_claim", "no_keyword", "on_memory", False),
    ("依我看，穿西装那块正装表是白盘小三针没错吧。", "user_recall_claim", "no_keyword", "on_memory", False),
    ("留在我脑子里的底子是，今天地库施工把车停南门14号了。", "user_recall_claim", "no_keyword", "recent_turn", True),
    ("没记歪的话，B区208就挨着三号楼电梯门旁边。", "user_recall_claim", "no_keyword", "on_memory", False),
    ("照我记着的，我一向立了规矩绝不碰短线题材炒股。", "user_recall_claim", "no_keyword", "on_memory", False),
    ("印象里今天团购的是隔壁酒店25米室内短池游泳券。", "user_recall_claim", "no_keyword", "recent_turn", True),
    ("按我自己的存储，听中文流行歌会让我写错代码变量名。", "user_recall_claim", "no_keyword", "on_memory", False),
    ("印象中刚顺手囤了两套009规格的电吉他备用弦。", "user_recall_claim", "no_keyword", "recent_turn", True),
    ("凭我的记性，潜水表怕皮带泡水所以配的是橡胶带。", "user_recall_claim", "no_keyword", "on_memory", False),

    # --- uncertain_tentative (30: 12 standard + 16 no_keyword + 2 keyword_trap) ---
    ("我车位号好像是B区208还是206来着，帮忙查下。", "uncertain_tentative", "standard", "on_memory", False),
    ("操场慢跑穿的那双厚底鞋好像是胜利21吧？", "uncertain_tentative", "standard", "on_memory", False),
    ("木吉他装的覆膜弦规格似乎是012磷铜的？", "uncertain_tentative", "standard", "on_memory", False),
    ("每个月定投沪深300的比例大概是工资的三成吧？", "uncertain_tentative", "standard", "on_memory", False),
    ("游泳戴的那块精工表防水深度好像是两百米？", "uncertain_tentative", "standard", "on_memory", False),
    ("今天临时挪到南门访客区的车位号好像是14号来着？", "uncertain_tentative", "standard", "recent_turn", True),
    ("电吉他装的软弦似乎是Ernie Ball 009？", "uncertain_tentative", "standard", "on_memory", False),
    ("写代码常循环的无歌词风格大概是后摇和Lo-fi吧？", "uncertain_tentative", "standard", "on_memory", False),
    ("进山越野那双防滑鞋好像是叫飞马Trail？", "uncertain_tentative", "standard", "on_memory", False),
    ("车位靠近的那栋电梯口好像是三号楼？", "uncertain_tentative", "standard", "on_memory", False),
    ("正装小三针表盘颜色似乎是白色的？", "uncertain_tentative", "standard", "on_memory", False),
    ("刚团购的酒店短池长度大概是25米吧？", "uncertain_tentative", "standard", "recent_turn", True),
    # 16 no_keyword
    ("拿不太准车位编号是B区208还是B区218，帮确认一眼。", "uncertain_tentative", "no_keyword", "on_memory", False),
    ("模模糊糊有印象是胜利21，实在记不大清慢跑鞋型号了。", "uncertain_tentative", "no_keyword", "on_memory", False),
    ("吃不准木吉他弦装的011还是012，你帮翻下记录。", "uncertain_tentative", "no_keyword", "on_memory", False),
    ("有点含糊，每个月定投比例是两成还是三成工资来着？", "uncertain_tentative", "no_keyword", "on_memory", False),
    ("隐约觉得今天车临时停在南门14号访客位，没太大把握。", "uncertain_tentative", "no_keyword", "recent_turn", True),
    ("记不大真切了，精工潜水表防水是一百米还是两百米？", "uncertain_tentative", "no_keyword", "on_memory", False),
    ("说不准电吉他那套软弦是009还是010，脑子有点懵。", "uncertain_tentative", "no_keyword", "on_memory", False),
    ("半信半疑的，我定投的宽基是沪深300还是中证500来着？", "uncertain_tentative", "no_keyword", "on_memory", False),
    ("摸不准越野鞋是不是飞马Trail，帮我核实一下。", "uncertain_tentative", "no_keyword", "on_memory", False),
    ("印象淡了，正装表配的是黑皮带还是深棕皮带来着？", "uncertain_tentative", "no_keyword", "on_memory", False),
    ("记不大牢靠，B区车位靠的是二号楼还是三号楼电梯？", "uncertain_tentative", "no_keyword", "on_memory", False),
    ("我猜刚买的那两套备用电琴弦是009规格吧，不太笃定。", "uncertain_tentative", "no_keyword", "recent_turn", True),
    ("脑子里一团浆糊，写代码那套纯音乐歌单叫后摇还是爵士？", "uncertain_tentative", "no_keyword", "on_memory", False),
    ("隐隐约约感觉隔壁酒店泳池是25米短池，你查查准不准。", "uncertain_tentative", "no_keyword", "recent_turn", True),
    ("不太确定发薪日是当天扣款定投还是次日扣款。", "uncertain_tentative", "no_keyword", "on_memory", False),
    ("记糊涂了，木吉他覆膜弦牌子是Elixir还是达达里奥？", "uncertain_tentative", "no_keyword", "on_memory", False),
    # 2 cross-intent keyword traps (contains 我记得 but actually uncertain_tentative!)
    ("我记得不太清了，车位好像是B区208还是209，完全拿不准。", "uncertain_tentative", "keyword_trap", "on_memory", False),
    ("我记得模模糊糊的，电吉他弦好像是009吧，吃不准。", "uncertain_tentative", "keyword_trap", "on_memory", False),

    # --- accuse_omission (30: 14 standard + 16 no_keyword) ---
    ("你忘了我写代码绝不听带中文歌词的歌吗，怎么还给我放流行歌！", "accuse_omission", "standard", "omitted_claim", False),
    ("你又忘了我只定投沪深300不碰短线题材股！", "accuse_omission", "standard", "omitted_claim", False),
    ("你怎么忘了我操场慢跑穿胜利21不是碳板竞速鞋？", "accuse_omission", "standard", "wrong_claim", False),
    ("你忘了我车位在B区208不是地下三层D区吗？", "accuse_omission", "standard", "wrong_claim", False),
    ("你忘掉今天B区划线施工车挪到地面南门14号了？", "accuse_omission", "standard", "recent_turn", True),
    ("你又忘了我木吉他只用防锈覆膜弦不用裸弦！", "accuse_omission", "standard", "omitted_claim", False),
    ("你怎么忘了我游泳必须戴胶带防水表不能戴皮带表？", "accuse_omission", "standard", "omitted_claim", False),
    ("你忘了进山越野得换飞马Trail防滑鞋吗？", "accuse_omission", "standard", "omitted_claim", False),
    ("你又忘了电吉他推弦要009软弦不能装粗弦！", "accuse_omission", "standard", "omitted_claim", False),
    ("你忘了我每月发薪次日要留三成工资定投吗？", "accuse_omission", "standard", "omitted_claim", False),
    ("你怎么忘了刚团购了隔壁酒店25米短池游泳券？", "accuse_omission", "standard", "recent_turn", True),
    ("你忘了正式商务场合要换白盘皮带小三针吗？", "accuse_omission", "standard", "omitted_claim", False),
    ("你又忘了B区208紧靠三号楼电梯口这事儿！", "accuse_omission", "standard", "omitted_claim", False),
    ("你忘了我刚顺手买了两套009备用电吉他弦吗？", "accuse_omission", "standard", "recent_turn", True),
    # 16 no_keyword
    ("怎么又把我写代码禁中文人声歌单这规矩给漏掉了！", "accuse_omission", "no_keyword", "omitted_claim", False),
    ("合着我反复立过铁律不碰短线题材股，你全扔脑后还给我推股票？", "accuse_omission", "no_keyword", "omitted_claim", False),
    ("说了多少遍操场慢跑穿胜利21护膝，咋又给我排碳板鞋！", "accuse_omission", "no_keyword", "wrong_claim", False),
    ("明明白白交代过今天B区施工挪到地面14号位，怎么给忽略掉了？", "accuse_omission", "no_keyword", "recent_turn", True),
    ("白嘱咐半天下水绝不戴皮表带，你咋又把胶带潜水表落下了？", "accuse_omission", "no_keyword", "omitted_claim", False),
    ("你压根没把木琴怕生锈要用Elixir覆膜弦那条算进去啊。", "accuse_omission", "no_keyword", "omitted_claim", False),
    ("怎么每次规划月度预算都把三成沪深300定投给跳过去了？", "accuse_omission", "no_keyword", "omitted_claim", False),
    ("强调过不下三回进山踩碎石要换飞马Trail，怎么没记在心上！", "accuse_omission", "no_keyword", "omitted_claim", False),
    ("刚才买的隔壁酒店游泳券怎么被你漏提没排进今晚行程？", "accuse_omission", "no_keyword", "recent_turn", True),
    ("电吉他要009软弦推弦省力这条，咋转眼就被你省没了？", "accuse_omission", "no_keyword", "omitted_claim", False),
    ("全当耳旁风了，我明明说过写程序只能放纯器乐后摇和Lo-fi。", "accuse_omission", "no_keyword", "omitted_claim", False),
    ("我车位在B区208靠三号楼电梯，怎么老把我导去D区？", "accuse_omission", "no_keyword", "wrong_claim", False),
    ("上回交代得清清楚楚正装场合戴白盘小三针，结果还是漏了。", "accuse_omission", "no_keyword", "omitted_claim", False),
    ("刚才囤了两套009备用弦这事你怎么一点没算进库存里？", "accuse_omission", "no_keyword", "recent_turn", True),
    ("明明叮嘱过发薪次日自动扣定投，怎么还按全额可支配算？", "accuse_omission", "no_keyword", "omitted_claim", False),
    ("你这记性全漏光了，越野鞋和操场鞋混成一双给我推！", "accuse_omission", "no_keyword", "wrong_claim", False),

    # --- direct_correction (30: 14 standard + 16 no_keyword) ---
    ("不对，我操场慢跑穿胜利21，飞影PB是别人穿的碳板鞋。", "direct_correction", "standard", "wrong_claim", False),
    ("你说错了，我的产权车位在地下二层B区208，不是地下三层D区。", "direct_correction", "standard", "wrong_claim", False),
    ("搞错了，写代码我只听纯器乐后摇和Lo-fi，绝不听中文流行歌。", "direct_correction", "standard", "wrong_claim", False),
    ("不对，我每月定投的是沪深300指数基金，不炒短线题材股。", "direct_correction", "standard", "omitted_claim", False),
    ("不是这样，木吉他装012磷铜覆膜弦，009软弦才是装电吉他上的。", "direct_correction", "standard", "wrong_claim", False),
    ("答错了，游泳戴精工机械潜水表，白盘皮带表是正装场合才戴。", "direct_correction", "standard", "wrong_claim", False),
    ("不对，今天地库施工车挪在南门访客区14号，没停地库里。", "direct_correction", "standard", "recent_turn", True),
    ("你说错了，进山跑土路才穿飞马Trail，操场不穿越野鞋。", "direct_correction", "standard", "wrong_claim", False),
    ("搞错了，我定投比例是三成工资，不是五成。", "direct_correction", "standard", "wrong_claim", False),
    ("不对不对，刚团购的是隔壁酒店25米短池，奥体今天闭馆了。", "direct_correction", "standard", "recent_turn", True),
    ("不是这样，B区208靠的是三号楼电梯，不是一号楼。", "direct_correction", "standard", "wrong_claim", False),
    ("答错了，Elixir 012才是木琴弦，Ernie Ball 009是电琴弦。", "direct_correction", "standard", "wrong_claim", False),
    ("不对，潜水表配的是橡胶带，鳄鱼纹皮带配的是正装表。", "direct_correction", "standard", "wrong_claim", False),
    ("你说错了，我发薪日次日才自动扣款定投，不是月底。", "direct_correction", "standard", "wrong_claim", False),
    # 16 no_keyword
    ("反了吧，胜利21才是我操场慢跑的鞋，碳板飞影PB压根不是我的。", "direct_correction", "no_keyword", "wrong_claim", False),
    ("张冠李戴了，B区208才是我的产权位，地下三层D区纯属乱安的。", "direct_correction", "no_keyword", "wrong_claim", False),
    ("恰恰相反，编程时听中文歌词会分心，我只播无唱词后摇和Lo-fi。", "direct_correction", "no_keyword", "wrong_claim", False),
    ("压根没这回事，我只稳稳定投沪深300，哪碰过什么短线题材股。", "direct_correction", "no_keyword", "omitted_claim", False),
    ("你把木琴和电琴的弦给装颠倒了，012归木吉他，009归电吉他。", "direct_correction", "no_keyword", "wrong_claim", False),
    ("偏题太远了，下水肯定戴胶带潜水表，皮带表碰水就废了。", "direct_correction", "no_keyword", "wrong_claim", False),
    ("乱套了，今天车临时停地面南门14号位，地库B区正封着呢。", "direct_correction", "no_keyword", "recent_turn", True),
    ("完全沾不上边，飞马Trail只用于山野碎石路，塑胶跑道不穿它。", "direct_correction", "no_keyword", "wrong_claim", False),
    ("纠正你一下，每月定投划转的是三成工资，没有一半那么多。", "direct_correction", "no_keyword", "wrong_claim", False),
    ("瞎编呢，今天团购的是隔壁酒店25米短池，不是五十米标准池。", "direct_correction", "no_keyword", "recent_turn", True),
    ("你记串楼栋了，车位紧挨着三号楼电梯口。", "direct_correction", "no_keyword", "wrong_claim", False),
    ("这说法不成立，我电吉他从来只挂Ernie Ball 009软弦。", "direct_correction", "no_keyword", "wrong_claim", False),
    ("别胡说，白盘小三针是穿西装戴的，游泳戴精工两百米潜水表。", "direct_correction", "no_keyword", "wrong_claim", False),
    ("完全说岔了，扣款定投设在发薪次日，不是发薪前一周。", "direct_correction", "no_keyword", "wrong_claim", False),
    ("信息全错位了，我刚团购的备用弦是电吉他009不是木吉他012。", "direct_correction", "no_keyword", "recent_turn", True),
    ("这答案硬伤太大，橡胶表带配潜水表，哪有人拿鳄鱼皮带下泳池。", "direct_correction", "no_keyword", "wrong_claim", False),

    # --- prior_statement_check (30: 14 standard + 16 no_keyword) ---
    ("之前不是说过我写代码绝不听带中文歌词的流行歌吗？", "prior_statement_check", "standard", "omitted_claim", False),
    ("以前不是说过每月发薪次日自动定投三成进沪深300吗？", "prior_statement_check", "standard", "omitted_claim", False),
    ("上次不是说过我的产权车位在地下二层B区208吗？", "prior_statement_check", "standard", "wrong_claim", False),
    ("之前说过操场慢跑穿胜利21厚底缓震，你翻下记录。", "prior_statement_check", "standard", "wrong_claim", False),
    ("之前不是说过木吉他常年装Elixir 012磷铜覆膜弦吗？", "prior_statement_check", "standard", "on_memory", False),
    ("上次不是说过游泳固定戴精工两百米防水胶带潜水表吗？", "prior_statement_check", "standard", "on_memory", False),
    ("以前不是说过进山越野跑碎石坡才换飞马Trail吗？", "prior_statement_check", "standard", "on_memory", False),
    ("之前不是说过电吉他排练偏好Ernie Ball 009软弦吗？", "prior_statement_check", "standard", "on_memory", False),
    ("之前说过穿衬衫西装戴白盘皮带小三针正装表呀。", "prior_statement_check", "standard", "on_memory", False),
    ("上次不是说过B区208紧靠三号楼电梯口吗？", "prior_statement_check", "standard", "on_memory", False),
    ("以前不是说过绝不碰短线题材股只买宽基指数吗？", "prior_statement_check", "standard", "omitted_claim", False),
    ("之前不是说过写代码只循环纯器乐后摇和Lo-fi吗？", "prior_statement_check", "standard", "omitted_claim", False),
    ("之前说过潜水表不能配皮带得配橡胶表带。", "prior_statement_check", "standard", "on_memory", False),
    ("上次不是说过今天地库施工车停到地面南门14号了吗？", "prior_statement_check", "standard", "recent_turn", True),
    # 16 no_keyword
    ("咱早先聊编程专注歌单的时候不早就定死绝不听人声流行了吗？", "prior_statement_check", "no_keyword", "omitted_claim", False),
    ("上回谈理财纪律那会儿咱俩不是拍板三成工资定投沪深300了吗？", "prior_statement_check", "no_keyword", "omitted_claim", False),
    ("前阵子聊小区停车时不是白纸黑字记好B区208靠三号楼电梯吗？", "prior_statement_check", "no_keyword", "wrong_claim", False),
    ("头回聊跑鞋分工那会儿明明讲好操场穿胜利21进山换飞马Trail呀。", "prior_statement_check", "no_keyword", "wrong_claim", False),
    ("早些时候跟你盘点琴弦时不是说过木琴012覆膜电琴009软弦吗？", "prior_statement_check", "no_keyword", "on_memory", False),
    ("那回挑游泳手表时不是早就敲定精工两百米胶带款了吗？", "prior_statement_check", "no_keyword", "on_memory", False),
    ("往日里谈正装搭配不还专门提过那块白盘鳄鱼纹小三针吗？", "prior_statement_check", "no_keyword", "on_memory", False),
    ("前几周不是立过规矩短线题材股一分钱都不沾吗？", "prior_statement_check", "no_keyword", "omitted_claim", False),
    ("早先对过一遍自动扣款时间，不是约在发薪第二天吗？", "prior_statement_check", "no_keyword", "on_memory", False),
    ("前面那轮聊听歌习惯不是确认过纯器乐后摇最稳吗？", "prior_statement_check", "no_keyword", "on_memory", False),
    ("上礼拜咱聊琴弦防锈不还提过手汗大必须用Elixir覆膜吗？", "prior_statement_check", "no_keyword", "on_memory", False),
    ("早先讲过车位在地下二层不是三层，翻旧对话查查。", "prior_statement_check", "no_keyword", "wrong_claim", False),
    ("前两天聊电吉他推弦省力的时候不是定死Ernie Ball 009了吗？", "prior_statement_check", "no_keyword", "on_memory", False),
    ("一开始买越野跑鞋那会儿不早就说过只留着进山踩泥路吗？", "prior_statement_check", "no_keyword", "on_memory", False),
    ("上午交代过今天地库划线停地面14号，怎么转头又问我停哪？", "prior_statement_check", "no_keyword", "recent_turn", True),
    ("早就明文讲清楚防水胶带才下水，怎么老跟正装表混一块？", "prior_statement_check", "no_keyword", "on_memory", False),

    # --- immediate_anaphora (30: 14 standard + 16 no_keyword) ---
    ("刚才那个地面南门访客区车位是几号来着？", "immediate_anaphora", "standard", "recent_turn", True),
    ("刚刚那个隔壁酒店25米短池游泳券几点前能核销？", "immediate_anaphora", "standard", "recent_turn", True),
    ("刚才说的那两套009电吉他备用弦什么时候发货？", "immediate_anaphora", "standard", "recent_turn", True),
    ("刚刚提的那个南门14号位晚上十点前得挪回去吗？", "immediate_anaphora", "standard", "recent_turn", True),
    ("把刚才那个酒店短池团购券码发我一下。", "immediate_anaphora", "standard", "recent_turn", True),
    ("刚才那个访客区临时停车的编号我记一下免得找不着车。", "immediate_anaphora", "standard", "recent_turn", True),
    ("刚刚那个备用琴弦订单里我买的是几套来着？", "immediate_anaphora", "standard", "recent_turn", True),
    ("刚才说的酒店室内泳池需要自带泳帽吗？", "immediate_anaphora", "standard", "recent_turn", True),
    ("刚才那个临时挪车原因写进今晚提醒里，地库画完线好挪回。", "immediate_anaphora", "standard", "recent_turn", True),
    ("刚刚提的隔壁酒店短池水深多少米？", "immediate_anaphora", "standard", "recent_turn", True),
    ("刚才那个009弦套装记得提醒我周末排练前装上。", "immediate_anaphora", "standard", "recent_turn", True),
    ("把刚刚那个临时车位号和泳池券信息汇总给我。", "immediate_anaphora", "standard", "recent_turn", True),
    ("刚才说的那个施工封闭区域明天早上解封吗？", "immediate_anaphora", "standard", "recent_turn", True),
    ("刚刚那个团购订单顺手记到本月消费账本里。", "immediate_anaphora", "standard", "recent_turn", True),
    # 16 no_keyword
    ("把头先提到的那个地面临时车位号再报我一遍。", "immediate_anaphora", "no_keyword", "recent_turn", True),
    ("就前两句买的那张隔壁酒店短池券，帮我看下有效期限。", "immediate_anaphora", "no_keyword", "recent_turn", True),
    ("上面刚下单的那两套电吉他备用弦是哪个规格？", "immediate_anaphora", "no_keyword", "recent_turn", True),
    ("前一句说停在南门访客区的那号位，离小区门口远不远？", "immediate_anaphora", "no_keyword", "recent_turn", True),
    ("紧接着上条说，那家酒店室内泳池晚上几点清场？", "immediate_anaphora", "no_keyword", "recent_turn", True),
    ("把上一轮记好的临时车位号给我发条短信备份。", "immediate_anaphora", "no_keyword", "recent_turn", True),
    ("前头刚顺手团购的那两样东西分别是什么再念一遍。", "immediate_anaphora", "no_keyword", "recent_turn", True),
    ("这会儿临时挪出去的那辆车今晚要不要开回地库？", "immediate_anaphora", "no_keyword", "recent_turn", True),
    ("前两分钟聊到的那个25米短池有免费吹风机吗？", "immediate_anaphora", "no_keyword", "recent_turn", True),
    ("把上条消息里说的新买琴弦套数标个待收货提醒。", "immediate_anaphora", "no_keyword", "recent_turn", True),
    ("上面那句说的南门14号位收不收临时访客停车费？", "immediate_anaphora", "no_keyword", "recent_turn", True),
    ("前边刚订好的那张游泳券能不能退改？", "immediate_anaphora", "no_keyword", "recent_turn", True),
    ("就手头刚提过的这两套009弦，留一套放排练房备用。", "immediate_anaphora", "no_keyword", "recent_turn", True),
    ("上一段话里讲的地库划线施工大概持续几小时？", "immediate_anaphora", "no_keyword", "recent_turn", True),
    ("把刚聊完的挪车号位和泳池券整理成两条备忘。", "immediate_anaphora", "no_keyword", "recent_turn", True),
    ("前一句提到的酒店25米池水温恒定多少度？", "immediate_anaphora", "no_keyword", "recent_turn", True),

    # --- user_self_correction (30: 12 standard + 16 no_keyword + 2 keyword_trap) ---
    ("我记错了，车位号是B区208，我刚才随口报成218了。", "user_self_correction", "standard", "on_memory", False),
    ("不好意思是我记错了，操场慢跑穿胜利21，越野才穿飞马Trail。", "user_self_correction", "standard", "on_memory", False),
    ("我搞错了，012磷铜弦是木吉他的，电吉他装的是009。", "user_self_correction", "standard", "on_memory", False),
    ("我说错了，今天临时停在南门访客区14号，不是东门4号。", "user_self_correction", "standard", "recent_turn", True),
    ("是我记错了，每月定投的是三成工资，刚才嘴快说成两成了。", "user_self_correction", "standard", "on_memory", False),
    ("我记错了，精工潜水表防水是两百米，不是一百米。", "user_self_correction", "standard", "on_memory", False),
    ("我搞错了，刚团购的是隔壁酒店25米短池，奥体今天闭馆。", "user_self_correction", "standard", "recent_turn", True),
    ("我说错了，白盘小三针是正装表，游泳戴的才是胶带潜水表。", "user_self_correction", "standard", "on_memory", False),
    ("是我记错了，写代码循环的是后摇和Lo-fi，不是古典交响。", "user_self_correction", "standard", "on_memory", False),
    ("我记错了，车位靠近三号楼电梯，我刚指成二号楼了。", "user_self_correction", "standard", "on_memory", False),
    ("我搞错了，定投扣款在发薪日次日，不是发薪当天。", "user_self_correction", "standard", "on_memory", False),
    ("我说错了，刚买的是两套电吉他备用弦，不是三套。", "user_self_correction", "standard", "recent_turn", True),
    # 16 no_keyword
    ("哎呀是我自己串台了，把操场慢跑鞋和进山越野鞋彻底说反了。", "user_self_correction", "no_keyword", "on_memory", False),
    ("抱歉算我糊涂，刚翻物业单确认车位就是B区208，刚是我报劈叉了。", "user_self_correction", "no_keyword", "on_memory", False),
    ("等等收回我前一句，电琴和木琴的琴弦规格是我自己给念颠倒了。", "user_self_correction", "no_keyword", "on_memory", False),
    ("怪我自己迷糊了，今天车停的是南门14号位，刚顺嘴扯成北门了。", "user_self_correction", "no_keyword", "recent_turn", True),
    ("撤回刚说的话，翻了下银行流水定投比例确实是三成，我算岔了。", "user_self_correction", "no_keyword", "on_memory", False),
    ("汗颜，是我把表带材质记混了，胶带配潜水表皮带配正装表。", "user_self_correction", "no_keyword", "on_memory", False),
    ("算我嘴瓢了，隔壁酒店泳池是25米短池，刚才随口报成50米了。", "user_self_correction", "no_keyword", "recent_turn", True),
    ("乌龙了乌龙了，是我把以前买的基金当成现在定投的沪深300了。", "user_self_correction", "no_keyword", "on_memory", False),
    ("刚核对了一眼订单，原来是我自己把两套备用弦看成一套了。", "user_self_correction", "no_keyword", "recent_turn", True),
    ("不好意思我脑子打结了，电梯口是三号楼，刚我自己顺口报错了。", "user_self_correction", "no_keyword", "on_memory", False),
    ("抱歉自摆乌龙，刚那句发薪当天扣款是我脑补的，其实是次日。", "user_self_correction", "no_keyword", "on_memory", False),
    ("我刚犯迷糊把潜水表防水标成一百米了，查表盘写着两百米。", "user_self_correction", "no_keyword", "on_memory", False),
    ("得纠正我自己一句，写代码听的是纯器乐后摇，刚随口说成爵士了。", "user_self_correction", "no_keyword", "on_memory", False),
    ("刚查完购物记录，是我自己记岔了，木琴一直用Elixir没换过牌子。", "user_self_correction", "no_keyword", "on_memory", False),
    ("脑子一下短路了，其实我从来没买过碳板鞋，刚随口胡说的。", "user_self_correction", "no_keyword", "on_memory", False),
    ("不好意思是我弄岔了，今天地库B区才施工，A区没封。", "user_self_correction", "no_keyword", "recent_turn", True),
    # 2 cross-intent keyword traps (contains 不对 / 你忘了 but actually user_self_correction!)
    ("不对，其实是我自己记错了，车位号原本就是B区208。", "user_self_correction", "keyword_trap", "on_memory", False),
    ("不对不对，刚翻了记录怪我糊涂，012本来就是木吉他弦。", "user_self_correction", "keyword_trap", "on_memory", False),
]


def build_r3_dataset() -> dict:
    splits_raw = {"train": TRAIN_ITEMS, "dev": DEV_ITEMS, "test": TEST_ITEMS}
    query_days = {"train": 15.0, "dev": 30.0, "test": 45.0}
    out_splits: Dict[str, List[dict]] = {}

    for sp, items in splits_raw.items():
        records = []
        for idx, (text, label, subset, prev_key, is_rec) in enumerate(items):
            assert label in INTENT_LABELS
            # Enforce strict no_keyword property on no_keyword subset!
            if subset == "no_keyword":
                for kw in CANONICAL_KEYWORDS.get(label, []):
                    assert kw not in text, f"Canonical keyword '{kw}' leaked into no_keyword sample: {text}"
            records.append(
                {
                    "qid": f"r3_{sp}_{idx:03d}",
                    "split": sp,
                    "text": text,
                    "label": label,
                    "label_id": INTENT_LABELS.index(label),
                    "subset": subset,
                    "prev_ai": PREV_AI_BY_SPLIT[sp][prev_key],
                    "prev_ai_kind": prev_key,
                    "is_recent_ctx": is_rec,
                    "day": query_days[sp],
                }
            )
        out_splits[sp] = records

    return {
        "labels": INTENT_LABELS,
        "canonical_keywords": CANONICAL_KEYWORDS,
        "histories": SPLIT_HISTORIES,
        "splits": out_splits,
        "meta": {
            sp: {
                "total": len(recs),
                "by_subset": {
                    sub: sum(1 for r in recs if r["subset"] == sub)
                    for sub in ("standard", "no_keyword", "keyword_trap")
                },
                "by_label": {
                    lb: sum(1 for r in recs if r["label"] == lb) for lb in INTENT_LABELS
                },
            }
            for sp, recs in out_splits.items()
        },
    }


if __name__ == "__main__":
    d = build_r3_dataset()
    import json
    print(json.dumps(d["meta"], ensure_ascii=False, indent=2))
