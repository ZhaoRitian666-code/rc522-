# -*- coding: utf-8 -*-
"""Part 1: analysis and design."""
import os

FIG = r'E:\CUBEmx\project_package\rc522\.tmp_exp1\diagrams'


def build(w):
    # ==================== 第一部分 ====================
    w.h1('第一部分：实验分析与设计（可加页）')

    # ---------- 一、实验内容描述 ----------
    w.h2('一、实验内容描述（问题域描述）')
    w.body('实验一完成了实验室智能试剂存取终端的需求分析，本实验在同一系统上完成设计、编码与测试。'
           '系统由 16 门试剂柜、STM32F103 主控、RC522 读卡模块、ESP32 联网模块和云端管理平台组成；'
           '本实验的对象是云端管理平台，终端只作为事件源，不修改固件。')
    w.body('问题域有四个硬约束。第一，试剂不是普通器材：危险等级、有效期、库存阈值和存放柜门必须与每一次存取绑定，'
           '取用过期或停用试剂必须被拒绝。第二，柜门权限不是角色权限的简单映射：同一用户对不同柜门可以分别拥有'
           '单人、双人、临时授权，授权还有生效时间与失效时间。第三，每一次刷卡都必须留痕：人、柜门、试剂、时间、'
           '数量、结果、拒绝原因缺一不可，未知卡也不能例外。第四，异常必须主动可见：库存不足、临期、过期、可疑卡、'
           '连续被拒、温湿度越界都要形成可处理的预警。')
    w.body('系统边界如下：云端平台负责账号、角色、RFID 卡、柜门、授权、试剂台账、存取记录、预警、统计与审计；'
           '终端负责读卡、开关锁和温湿度采集；二者通过 HTTP 设备接口交互。平台采用 Flask 应用工厂加蓝图组织，'
           '服务端渲染页面，SQLite 落库，不引入独立前端工程和额外中间件。')
    w.body('本实验交付四项结果：一是可运行的云端平台，共 9 个蓝图、48 条业务路由、10 张数据表；二是设计文档，'
           '包括系统结构图、精化类图、2 个核心用例的时序图、2 个核心模块的流程图与判定表；三是自动化测试套件，'
           '共 263 条用例；四是测试结果与缺陷记录。代码规模 13,680 行。')

    # ---------- 二、实验基本原理与设计 ----------
    w.h2('二、实验基本原理与设计（包括实验方案设计，实验手段的确定，试验步骤等，用硬件逻辑或者算法描述）')
    w.body('本实验采用面向对象设计，不采用结构化设计。原因有两条：实验一的分析模型是用例图、分析类图、时序图和状态图，'
           '设计阶段继续精化同一组对象，模型连续、可追溯；系统规则集中在对象状态与对象协作上（授权是否有效、'
           '试剂能否出库、记录如何绑定），用对象封装比用数据流拆分更直接。结构化设计中的模块划分与过程设计思想'
           '仍被使用：前者用于体系结构分层，后者用于核心模块的判定表与流程图。')

    w.h3('（一）实验原理')
    w.body('1. 抽象与逐步精化。分析类只回答系统有哪些对象；设计类要回答对象在代码中如何持久化、如何判定、如何协作。'
           '精化的做法是：保留有独立生命周期的实体，补充外键、状态、时间戳等设计属性，把散落在需求中的规则收敛为'
           '类的方法（如 DoorPermission.state、Reagent.is_unavailable），隐藏 SQLAlchemy 映射和序列化细节。')
    w.body('2. 高内聚低耦合。按职责分层：页面只负责展示，接口层只负责会话、权限、参数和响应，业务层集中判定与流程，'
           '模型层只表达数据与领域判断。依赖方向固定为页面→接口→服务→模型→数据库，不允许反向调用。这样做的直接'
           '结果是服务层可以在没有 HTTP 请求、没有浏览器、没有硬件的情况下被 pytest 直接调用。')
    w.body('3. 信息隐藏与可见性。类图用“-”标私人属性、“+”标公开方法。Python 没有编译期私有，工程上用单下划线约定'
           '内部属性，对外只暴露领域方法。外部代码不直接修改授权状态或预警状态，而是调用服务层，保证状态迁移只有一条路径。')
    w.body('4. 统一入口与多态。所有刷卡事件——硬件上报、模拟终端、手工补录——都走 record_event 一个入口，判定顺序只写'
           '一遍。预警不为每类对象建子表，而用 target_type + target_id 指向试剂、柜门、记录或设备，扫描与处理逻辑'
           '共用一套状态机。')
    w.body('5. 交互设计。核心用例先画时序图再编码。时序图强制回答三个问题：消息由谁发起、对象何时创建、返回值是什么。'
           '这样可以把“先查卡、再查授权、再查核验人、最后查试剂”的顺序固定下来，避免实现时把判定写散。')
    w.body('6. 测试原理。单元测试以白盒为主，按判定分支设计用例；黑盒用于补充等价类与边界。集成测试采用边组装边测试'
           '的渐增策略，先模型与服务，再接口，再页面与终端。每修复一个缺陷补一条回归用例，防止问题复发。')

    w.h3('（二）实验方案与总体步骤')
    w.body('实验按指导书步骤推进。步骤 2 的结构化设计与步骤 3 的面向对象设计合并为一条面向对象设计路线；'
           '步骤 2 的模块划分与过程设计分别落到体系结构和核心模块详细设计中。总体安排见表1。')
    w.table('实验方案与总体步骤',
            ['阶段', '指导书步骤', '本实验做法', '交付物'],
            [['体系结构设计', '3（1）', '分层、模块划分、依赖约束', '图1、图2、表2'],
             ['类设计', '3（2）', '10 个类、可见性、关联、设计决策', '图3、表3'],
             ['交互设计', '3（3）', '刷卡裁决、预警巡检两个用例', '图4、图5'],
             ['详细设计', '2（2）', '局部数据、判定表、流程图、伪代码', '表6、表7、图6、图7'],
             ['编码', '4', 'Python + Flask，统一命名、分层、异常、事务', '13,680 行代码、表10~表12'],
             ['测试', '5', '单元、集成、系统、验收；白盒为主、黑盒为辅', '263 条用例、表13~表22'],
             ['总结', '6', '结果分析、局限与改进', '第二部分']],
            [2.3, 2.0, 7.2, 2.7], font=9)

    # ---------- 体系结构设计 ----------
    w.h3('（三）体系结构设计')
    w.body('体系结构要同时满足四个约束：单机可部署、终端可替换、规则可测试、数据可追溯。据此采用五层结构，'
           '另设终端接入与横切工具。')
    w.body('表现层（templates/static）：Jinja2 服务端渲染，Bootstrap 5.3.3 与 ECharts 5.5.1 全部本地化，'
           '不依赖 CDN；按角色呈现学生、教师、管理员和模拟终端四类界面。')
    w.body('接口层（api/）：9 个蓝图、48 条路由——auth、users、perms、reagents、records、alerts、system、terminal、main；'
           '只做会话与 RBAC、参数校验、调用服务、渲染页面或返回 JSON。')
    w.body('业务层（services/）：8 个服务模块，承载事件裁决、预警扫描、试剂台账、用户权限、终端与日志；'
           '不导入 Flask request，保证可直接单测。')
    w.body('模型层（models.py）：10 张表、15 个枚举、领域属性与方法；用 SQLAlchemy 映射，不把业务规则写进视图。')
    w.body('数据层（SQLite）：单文件、事务、外键；课程环境零配置，部署时换 MySQL 只需改连接串。')
    w.body('终端接入：STM32/ESP32 走 /records/api/event 与 /api/heartbeat，模拟终端走 /terminal/api/operate；'
           '两条链路最终调用同一个 record_event。')
    w.body('横切：utils/decorators.py 提供 role_required、staff_required、admin_required；OpLog 记录关键操作；'
           'config.py 集中阈值与密钥。')

    w.figure(os.path.join(FIG, 'fig1_architecture.png'), 13.6, '系统体系结构图')
    w.body('依赖方向如图1箭头所示，自上而下，没有反向依赖。接口层不写业务规则，所以更换页面不影响判定；'
           '服务层不依赖请求上下文，所以 263 条用例中大部分可以脱离浏览器执行；模型层不依赖上层，'
           '所以同一套模型可同时服务 Web、设备接口和测试。')

    w.body('系统按职责划分为 5 个模块，见表2。')
    w.table('系统模块划分',
            ['模块', '职责', '主要路由与服务', '依赖'],
            [['M1 认证与权限', '登录、注册、审核；用户、卡、柜门、三级授权；RBAC',
              'auth、users、perms；user_service、perm_service', '无'],
             ['M2 试剂台账', '增删改查、筛选、库存调整、效期锁定、Excel 导入导出',
              'reagents；reagent_service', 'M1'],
             ['M3 存取记录', '统一事件裁决、双人核验、查询、溯源、导出、设备事件接口',
              'records、terminal；record_service', 'M1、M2'],
             ['M4 预警管理', '五类巡检、24 小时去重、处理与忽略、统计',
              'alerts；alert_service', 'M2、M3'],
             ['M5 系统管理', '仪表盘、设备心跳与在线判定、环境曲线、操作日志、模拟终端',
              'system、main；system_service、log_service、terminal_service', 'M1~M4']],
            [2.4, 5.6, 4.4, 1.8], font=8.8, first_col_left=True)

    w.figure(os.path.join(FIG, 'fig2_modules.png'), 14.2, '系统模块结构图')
    w.body('模块结构图只表达组成关系，不表达调用顺序。M1 是底座，M2、M3 依赖 M1 的账号与授权，M4 读取 M2 的台账'
           '和 M3 的记录，M5 聚合前四个模块的统计。依赖无环，任一模块可以单独测试；这也是后面能做渐增式集成测试的前提。')

    # ---------- 类的迭代设计 ----------
    w.h3('（四）类的迭代设计')
    w.body('实验一的分析类给出 User、Card、Door、Reagent、AccessRecord 等对象。设计阶段做四件事：补设计属性、'
           '定可见性、定关联重数、把规则收敛为方法。最终保留 10 个类，其中 6 个核心类见图3，4 个支撑类见表3。')

    w.figure(os.path.join(FIG, 'fig3_class.png'), 14.2, '核心类精化类图')
    w.body('图3只展开与存取裁决直接相关的 6 个类。Alert、Device、EnvRecord、OpLog 四个支撑类不参与刷卡判定，'
           '为避免连线交叉，其职责与关联统一列在表3。')

    w.table('类的职责、关键属性与关联',
            ['类', '职责与关键属性', '关键方法', '关联'],
            [['User', '账号、密码哈希、姓名、学号、角色、实验室、电话、状态',
              'set_password、check_password、has_role', '1:N Card、DoorPermission、AccessRecord'],
             ['Card', 'RFID 卡号、持卡人、卡状态、绑定时间', 'status_label', 'N:1 User'],
             ['DoorPermission', '用户对柜门的授权：类型、有效期、核验人、启用标志',
              'state、state_label、is_valid_now', 'N:1 User、Door'],
             ['Door', '柜门编号、名称、锁状态', 'display_name', 'N:1 Device；1:N Reagent、AccessRecord'],
             ['Device', '设备编号、位置、状态、最后心跳', '在线判定', '1:N Door、EnvRecord'],
             ['Reagent', '名称、规格、库存、危险等级、存放柜门、有效期、低库存阈值、状态',
              'is_low_stock、days_to_expiry、expiry_state、is_unavailable', 'N:1 Door；1:N AccessRecord'],
             ['AccessRecord', '卡号、人、柜门、试剂、操作、数量、结果、拒绝原因、核验人、时间、来源',
              'to_dict', 'N:1 User（操作人/核验人）、Door、Reagent'],
             ['Alert', '类型、级别、目标类型与 id、文案、状态、处理人、处理时间、备注',
              'type_label、level_label、status_label', 'N:1 User（处理人）'],
             ['EnvRecord', '设备、温度、湿度、采样时间', '—', 'N:1 Device'],
             ['OpLog', '操作人、动作、目标类型与 id、详情、IP、时间', '—', 'N:1 User']],
            [2.6, 5.2, 3.5, 2.9], font=8.4, first_col_left=True)

    w.body('类的设计决策有七条，每条都对应一个可验证的后果。')
    w.body('1. 角色不建子类。学生、教师、管理员的差异只在可访问的路由和可操作的数据，用 role 字段加 role_required '
           '装饰器即可；若建 Student、Teacher、Admin 子类，就要为继承写映射、登录写工厂，查询和权限反而复杂，收益为零。')
    w.body('2. 授权独立成类。同一用户对不同柜门可有不同权限类型和有效期，授权还记录双人核验人；放在 User 上是一对多，'
           '必须独立建表，并用 (user_id, door_id) 唯一约束保证一个用户在一扇门上只有一条授权。')
    w.body('3. 状态实时计算，不落库。DoorPermission.state 每次按 enabled、valid_from、valid_to 计算 '
           'active、pending、expired、disabled；不依赖定时任务改状态，不会出现“时间已过期但字段还是 active”的漂移。'
           '代价是每次判定多做两次时间比较，可以忽略。')
    w.body('4. 拒绝也落记录。record_event 无论允许还是拒绝都构造 AccessRecord；未知卡保留 card_uid，user_id 为空。'
           '拒绝记录是异常开门预警的唯一数据源，丢了就无法审计。')
    w.body('5. 四方绑定。记录同时保存 user_id、door_id、reagent_id、event_time；硬件只报柜门时也能落库，'
           '试剂可由柜门反查，但显式保存 door_id 保证溯源不依赖关联是否完整。')
    w.body('6. 预警目标多态。用 target_type + target_id 指向试剂、柜门、记录或设备，不为五类预警建五张子表；'
           '代价是没有数据库外键，目标是否存在由服务层保证。')
    w.body('7. BaseModel 统一序列化。to_dict() 只输出白名单字段，视图不手写字段映射，避免把密码哈希、内部状态'
           '带进 JSON。')
    w.body('图3中“-”表示映射列或内部状态，“+”表示领域方法。Python 没有编译期私有，工程上用单下划线约定，'
           '真正的边界由服务层和序列化白名单守住。')

    # ---------- 交互设计 ----------
    w.h3('（五）核心用例交互设计')

    w.body('1. 用例 UC-1：刷卡存取裁决。该用例覆盖硬件上报、模拟终端和手工补录三条入口，是本系统调用链最长、'
           '规则最密的用例，用例说明见表4。')
    w.table('UC-1 刷卡存取裁决用例说明',
            ['项目', '内容'],
            [['用例编号', 'UC-1'],
             ['参与者', '持卡人、读卡器或模拟终端、终端接口、记录服务'],
             ['前置条件', '设备在线；卡已绑定且未挂失；账号已审核启用；柜门存在'],
             ['触发事件', '读到卡号并提交柜门、试剂、操作类型、数量、核验卡'],
             ['主流程', '1 读卡；2 提交事件；3 接口校验会话或设备 Token；4 调用 record_event；5 参数校验；'
                        '6 卡与账号校验；7 柜门校验；8 授权校验；9 DUAL 时核验第二人；10 取用时校验试剂与库存；'
                        '11 构造记录；12 提交事务；13 返回结果；14 开锁或提示'],
             ['异常流程', '参数非法抛 ServiceError，不落记录；业务拒绝落 DENIED 记录并返回原因；数据库异常回滚'],
             ['后置条件', '记录落库；库存不变；关键入口写操作日志'],
             ['设计要点', '先失败先返回；拒绝原因唯一；未知卡留痕；双人核验必须是另一名有授权用户']],
            [2.4, 11.6], font=8.8, first_col_left=True)

    w.figure(os.path.join(FIG, 'fig4_seq_record.png'), 14.2, '刷卡存取裁决时序图')
    w.body('图4的 15 条消息对应代码中的一次同步调用。接口层在消息 1 之后完成鉴权，消息 2 进入服务层；'
           '消息 3~10 是四段校验，任何一段返回原因就跳过后续校验；消息 11~12 写记录并提交；消息 13~15 把结果'
           '送回页面或设备。把顺序固定为“卡→柜门→授权→核验人→试剂”有两个好处：拒绝原因稳定，测试可以逐条断言；'
           '不会出现先查库存再查卡导致的越权信息泄露。')

    w.body('2. 用例 UC-2：预警巡检与处理。预警不是定时任务，而是按需扫描：进入预警页或点击“立即巡检”时执行一次 scan()，'
           '同一类型同一对象在 24 小时内只生成一条。用例说明见表5。')
    w.table('UC-2 预警巡检与处理用例说明',
            ['项目', '内容'],
            [['用例编号', 'UC-2'],
             ['参与者', '教师、管理员、预警页面、预警服务'],
             ['前置条件', '教师或管理员已登录；台账、记录、环境数据已存在'],
             ['触发事件', '打开预警页，或 POST /alerts/scan'],
             ['主流程', '1 进入页面；2 调用 scan；3 扫描试剂库存、临期、过期；4 扫描近 24 小时可疑卡与连续拒绝；'
                        '5 扫描每台设备最新温湿度；6 每条候选按类型加对象查重；7 不存在则创建 Alert；'
                        '8 有新预警则提交；9 返回计数；10 页面展示；11 处理：pending 转 handled 或 ignored，'
                        '记录处理人、时间、备注'],
             ['异常流程', '无权限返回 403；重复处理被拒绝；扫描异常回滚'],
             ['后置条件', '预警去重；处理留痕；统计只计 pending'],
             ['设计要点', '按需扫描，不依赖常驻调度器；24 小时去重保证幂等；处理是单向状态机']],
            [2.4, 11.6], font=8.8, first_col_left=True)

    w.figure(os.path.join(FIG, 'fig5_seq_alert.png'), 14.2, '预警巡检时序图')
    w.body('图5只画巡检，处理动作在页面完成：handle() 只接受 handled 与 ignored 两种结果，且只允许从 pending 迁移；'
           '重复处理直接报错。这样预警不会被“点一下消失”，必须留下处理人和备注。')

    # ---------- 详细设计 ----------
    w.h3('（六）核心模块详细设计')

    w.body('1. 刷卡事件裁决模块。模块输入是卡号、柜门、试剂、操作类型、数量、核验卡号和来源；输出是 (record, ok)。'
           '局部数据见表6。')
    w.table('record_event 局部数据',
            ['变量', '类型', '含义', '生命周期'],
            [['card', 'Card', '卡与持卡人', '校验后保留到构造记录'],
             ['reason', 'String', '当前拒绝原因，空表示通过', '全程'],
             ['perm', 'DoorPermission', '授权及其实时状态', '授权校验后'],
             ['verifier', 'User', '双人核验人', 'DUAL 分支'],
             ['reagent', 'Reagent', '指定试剂', '指定试剂时'],
             ['record', 'AccessRecord', '待落库记录', '函数末尾'],
             ['ok', 'Boolean', '是否允许', '返回值']],
            [2.2, 3.4, 5.6, 2.8], font=9, first_col_left=True)

    w.body('判定表按代码顺序排列，先参数后业务，先卡后门，先授权后核验，先试剂状态后库存。任何一行命中即返回，'
           '后面的条件不再判断；因此每条拒绝原因唯一，测试可以精确断言。完整判定见表7。')
    w.table('record_event 判定表',
            ['序号', '条件（首个不满足）', '结果', '拒绝原因', '留痕'],
            [['1', '来源不在 mqtt/sim/manual/legacy', '抛异常', '记录来源不正确', '否'],
             ['2', '操作类型不是 out/in', '抛异常', '操作类型不正确', '否'],
             ['3', '卡号不是 8~20 位十六进制', '抛异常', '卡号格式不正确', '否'],
             ['4', '数量不是数字', '抛异常', '数量必须是数字', '否'],
             ['5', '指定试剂不存在', '抛异常', '试剂不存在', '否'],
             ['6', '卡未绑定', '拒绝', '卡未绑定用户', '是'],
             ['7', '卡已挂失', '拒绝', '卡片已挂失', '是'],
             ['8', '账号待审核', '拒绝', '账号待审核', '是'],
             ['9', '账号停用', '拒绝', '账号已停用', '是'],
             ['10', '未指定柜门', '拒绝', '未指定柜门', '是'],
             ['11', '柜门不存在', '拒绝', '柜门不存在', '是'],
             ['12', '无授权', '拒绝', '无该柜门授权', '是'],
             ['13', '授权停用', '拒绝', '授权已停用', '是'],
             ['14', '授权未生效', '拒绝', '授权尚未生效', '是'],
             ['15', '授权过期', '拒绝', '授权已过期', '是'],
             ['16', 'DUAL 未刷第二张卡', '拒绝', '该柜门需双人核验，请再刷一张卡', '是'],
             ['17', 'DUAL 使用本人另一张卡', '拒绝', '双人核验不能使用本人的另一张卡', '是'],
             ['18', '核验人卡异常', '拒绝', '核验人加对应原因', '是'],
             ['19', '核验人对该柜门无授权', '拒绝', '核验人无该柜门授权', '是'],
             ['20', '取用停用或过期试剂', '拒绝', '试剂已过期锁定或已停用', '是'],
             ['21', '取用数量大于库存', '拒绝', '库存不足，当前仅 X', '是'],
             ['22', '全部通过', '允许', '—', '是']],
            [1.1, 5.4, 1.5, 5.0, 1.2], font=8.4, new_page=True)

    w.figure(os.path.join(FIG, 'fig6_flow_record.png'), 12.2, 'record_event 判定流程图')
    w.body('流程图省略了赋值语句，只保留判定与出口。左中右三条失败路径最终都汇合到构造记录：参数级错误直接抛异常，'
           '不进入记录构造；业务级失败把 reason 写进 DENIED 记录。')

    w.body('核心代码与判定表一一对应（省略参数校验与记录字段列表）：')
    w.code('''
card, reason = check_card(uid)

if reason is None:
    if door is None:
        reason = '未指定柜门' if not door_id else '柜门不存在'
    else:
        _perm, reason = _check_permission(card.user, door)
        if reason is None and _perm.perm_type == PermType.DUAL:
            verifier, reason = _check_verifier(verify_uid, card.user, door)

if reason is None and reagent is not None:
    if reagent.is_unavailable and op_type == OpType.OUT:
        reason = '试剂已过期锁定或已停用'
    elif (op_type == OpType.OUT and quantity is not None
          and reagent.quantity < quantity):
        reason = f'库存不足，当前仅 {reagent.quantity:g}{reagent.unit}'

record = AccessRecord(...)
db.session.add(record)
db.session.commit()
return record, reason is None
''')
    w.body('该模块每次裁决最多 1 次卡查询、1 次柜门查询、1 次授权查询、1 次核验人卡查询、1 次授权复查、'
           '1 次试剂查询和 1 次插入，全部走主键或唯一索引，时间复杂度 O(1)，与记录总量无关。')

    w.body('2. 预警巡检模块。模块输入为空，输出五类新增计数；局部数据见表8，规则见表9。')
    w.table('预警巡检局部数据',
            ['变量', '类型', '含义'],
            [['counts', 'dict', '五类计数，最后汇总 total'],
             ['now / lookback / window', 'DateTime', '当前时刻、24 小时回看点、连续拒绝统计窗口'],
             ['suspicious', 'list', '近 24 小时未绑定卡或挂失卡的拒绝记录，最多 500 条'],
             ['recent', 'list', '统计窗口内带人员的拒绝记录，最多 500 条'],
             ['groups', 'dict', '按（用户，柜门）分组的连续拒绝'],
             ['latest / issues', 'EnvRecord / list', '每台设备最新环境记录与越界项']],
            [3.0, 3.2, 7.8], font=9, first_col_left=True)

    w.table('预警规则',
            ['类型', '触发条件', '级别', '目标', '去重键'],
            [['low_stock', '库存小于等于低库存阈值', 'warning', 'reagent', '类型+试剂 id'],
             ['expiring', '剩余有效期 0~7 天', 'warning', 'reagent', '类型+试剂 id'],
             ['expired', '剩余有效期小于 0 天', 'danger', 'reagent', '类型+试剂 id'],
             ['abnormal_door', '近 24 小时出现未绑定卡或挂失卡拒绝', 'danger', 'record', '类型+记录 id'],
             ['abnormal_door', '10 分钟内同一人同一门被拒至少 3 次', 'warning', 'door', '类型+柜门 id'],
             ['env', '最新温度低于 5℃或高于 30℃，湿度低于 20% 或高于 80%', 'danger', 'device', '类型+设备 id']],
            [2.8, 6.0, 1.6, 1.6, 2.2], font=8.8, first_col_left=True)

    w.figure(os.path.join(FIG, 'fig7_flow_alert.png'), 7.6, '预警巡检流程图')
    w.body('扫描是幂等的：创建前用 _recent_exists(type, target) 查询 24 小时内同类型同对象，存在就跳过；'
           '第二次巡检返回 total=0。处理状态机只允许 pending 转 handled 或 ignored，重复处理报错，处理人、'
           '处理时间与备注全部落库。')
    w.body('单次扫描最多读取 500 条拒绝记录（MAX_SCAN_RECORDS），试剂与环境按台账、设备数量线性遍历。'
           '10,000 条记录、20 个试剂、16 扇门的基准下，首次巡检 47.38 ms，去重巡检平均 29.20 ms。')

    # ---------- 编码 ----------
    w.h3('（七）编码实现')
    w.body('1. 语言与框架选择。系统属于数据管理型 Web 应用，核心是表单、列表、规则判定和报表，没有高并发与复杂算法。'
           '语言选择 Python 3.13，框架选择 Flask，理由是开发效率、可读性和测试成本，而不是技术时髦。选型见表10。')
    w.table('技术选型',
            ['层次', '选型', '版本', '选择理由'],
            [['语言', 'Python', '3.13.11', '表达力强、标准库全、课程环境无需编译'],
             ['Web 框架', 'Flask', '3.1.3', '轻量、蓝图清晰、48 条路由够用，不强制前后端分离'],
             ['ORM', 'Flask-SQLAlchemy / SQLAlchemy', '3.1.1 / 2.1.8', '模型即文档，事务边界清楚，SQLite 与 MySQL 可切换'],
             ['模板', 'Jinja2', '随 Flask', '服务端渲染，无 Node 构建链'],
             ['界面', 'Bootstrap / Bootstrap Icons', '5.3.3 / 1.11.3', '本地化、组件稳定、中文界面'],
             ['图表', 'ECharts', '5.5.1', '仪表盘趋势、占比、TOP5，本地引入'],
             ['Excel', 'openpyxl', '—', '台账导入、记录导出'],
             ['测试', 'pytest', '9.2.0', '夹具隔离、断言直接、无额外依赖'],
             ['部署', 'waitress', '—', 'Windows 下稳定的 WSGI 服务器，替代开发服务器']],
            [2.2, 4.6, 3.0, 4.4], font=8.6, first_col_left=True)

    w.body('2. 编码风格。目标系统的规范见表11，原则是让规则只有一处实现、让错误只有一种表达、让权限默认拒绝。')
    w.table('编码规范',
            ['项目', '规范', '示例或说明'],
            [['命名', '模块、函数、变量用 snake_case；类用 PascalCase；常量用 UPPER_CASE',
              'record_event、DoorPermission、MAX_SCAN_RECORDS'],
             ['分层', '页面不写 SQL，接口不写业务，服务不依赖 request', 'api → services → models'],
             ['异常', '参数与业务错误统一抛 ServiceError，接口转 400 或 409', '不把堆栈返回给用户'],
             ['事务', '一次业务一次 commit，失败回滚', 'record_event 末尾统一提交'],
             ['权限', '装饰器集中声明，默认拒绝', '@role_required("admin")'],
             ['密码', 'werkzeug 哈希，不存明文', 'set_password / check_password'],
             ['设备令牌', 'hmac.compare_digest 常量时间比较', 'X-Device-Token'],
             ['配置', '密钥与阈值走环境变量和 Config', 'SECRET_KEY、DEVICE_TOKEN'],
             ['前端资源', '全部本地化，不使用 CDN', 'static/vendor'],
             ['注释', '中文，解释“为什么”，不重复代码', '模块头写设计要点'],
             ['数据库', '外键加唯一约束，状态用枚举常量', '(user_id, door_id) 唯一']],
            [2.2, 7.2, 4.8], font=8.6, first_col_left=True)

    w.body('3. 关键代码。授权状态是判定链最容易被写错的地方。把它做成模型属性，任何入口拿到的状态都一致：')
    w.code('''
@property
def state(self):
    """授权状态：active / pending / expired / disabled"""
    if not self.enabled:
        return PermState.DISABLED
    now = datetime.now()
    if self.valid_from and now < self.valid_from:
        return PermState.PENDING
    if self.valid_to and now > self.valid_to:
        return PermState.EXPIRED
    return PermState.ACTIVE

def is_valid_now(self):
    return self.state == PermState.ACTIVE
''')
    w.body('这段代码没有数据库写入，也没有缓存；valid_from 与 valid_to 为空表示不限制。授权过期不需要定时任务，'
           '下一次判定自然得到 expired。')
    w.body('双人核验是安全要求最高的一段，单独封装，任何入口不得绕过：')
    w.code('''
def _check_verifier(raw_uid, primary_user, door):
    if not (raw_uid or '').strip():
        return None, '该柜门需双人核验，请再刷一张卡'
    try:
        uid = normalize_uid(raw_uid)
    except ServiceError as exc:
        return None, f'核验卡：{exc}'
    if primary_user:
        own_cards = {c.uid for c in primary_user.cards}
        if uid in own_cards:
            return None, '双人核验不能使用本人的另一张卡'
    card, reason = check_card(uid)
    if reason:
        return None, f'核验人{reason}'
    _perm, reason = _check_permission(card.user, door)
    if reason:
        return None, f'核验人{reason}'
    return card.user, None
''')

    w.body('4. 代码规模。统计口径为有效代码行，不含空行与纯注释；结果见表12。')
    w.table('代码规模',
            ['目录或文件', '内容', '行数'],
            [['api/', '9 个蓝图、48 条路由', '1,600'],
             ['services/', '8 个业务服务', '2,008'],
             ['models.py、app.py、config.py、extensions.py', '模型、应用工厂、配置', '682'],
             ['utils/', 'RBAC 装饰器', '44'],
             ['templates/', '23 个 Jinja2 模板', '4,729'],
             ['static/', '本地 JS 与 CSS', '314'],
             ['tests/', '7 个测试文件、263 条用例', '3,605'],
             ['init_db.py、door_server.py、run.py', '初始化、联调、启动脚本', '698'],
             ['合计', '—', '13,680']],
            [6.4, 5.6, 2.2], font=9, first_col_left=True)
    w.body('代码规模不是目标，但它说明系统不是演示脚本：服务层 2,008 行承载规则，测试 3,605 行与业务代码接近 1:1，'
           '规则改动有回归保护。')

    # ---------- 三、主要仪器设备及耗材 ----------
    w.h2('三、主要仪器设备及耗材')
    w.body('1. 硬件：个人计算机一台（Intel i5-12400、16 GB 内存、512 GB 固态硬盘）；STM32F103ZET6 主控板；'
           'RC522 读卡模块；16 门电磁锁试剂柜；ESP32-WROOM-32 联网模块；Mifare 1K 射频卡；ST-Link V2 下载器；'
           '12 V/5 A 直流电源。')
    w.body('2. 软件：Windows 11（10.0.26200）；Python 3.13.11；Flask 3.1.3；Flask-SQLAlchemy 3.1.1；'
           'SQLAlchemy 2.1.8；pytest 9.2.0；openpyxl；waitress；Bootstrap 5.3.3；Bootstrap Icons 1.11.3；'
           'ECharts 5.5.1；Chrome 或 Edge 浏览器；VS Code；Microsoft Word、Visio、PlantUML。')
    w.body('3. 网络：终端与平台处于同一局域网，通过 HTTP 通信；设备接口使用 X-Device-Token 鉴权。')
