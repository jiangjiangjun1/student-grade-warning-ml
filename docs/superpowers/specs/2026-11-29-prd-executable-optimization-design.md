# PRD 可执行优化设计

| 项目 | 内容 |
|---|---|
| 设计日期 | 2026-11-29 |
| 目标文档 | `student-grade-warning-prd.md` |
| 目标版本 | V1.1，开发基线候选 |
| 设计状态 | 待用户审核 |
| 范围 | 将现有 PRD 补齐为可直接开发、测试和验收的工程基线 |

## 1. 目标与边界

### 1.1 目标

V1.1 必须让开发者在不需要重新解释业务规则的情况下，完成 Django 模型、CSV 导入、特征快照、模型训练、批量预测、预警干预、期末回验、报表和测试。

“可执行”在本文档中定义为：

- 每个 P0 功能都有稳定编号、明确约束、异常行为和验收场景。
- CSV 字段有唯一名称、类型、取值范围、缺失规则和错误码。
- 数据实体有主键、唯一键、外键、索引和不可变规则。
- 状态转换有触发动作、执行角色、前置条件、目标状态和重试规则。
- 核心接口有输入、输出、权限范围、事务边界、幂等规则和失败结果。
- 模型训练、切分、指标、阈值和解释结果可以复现并追溯。
- 页面展示字段、操作、筛选、空状态和错误状态与数据契约一致。

### 1.2 保持不变

- 保留 V1.0 的全部 P0 功能，不新增业务范围。
- 保留教师和教务管理者两级角色，不增加学生端或家长端。
- 保留第 8 周末预测时点、红黄蓝分级和干预回验闭环。
- 保留 Python、Django、SQLite、scikit-learn 和 XGBoost 技术栈。
- 保留现有系统功能模块图及其 P0/P1 边界。

### 1.3 明确不做

- 不在 PRD 中加入 Django 目录结构、具体视图代码或完整技术设计。
- 不进行并发压力测试，不提供吞吐量或并发能力承诺。
- 不把模拟数据实验结果表述为真实高校应用效果。
- 不新增真实教务系统接入、学生端、自动处分或自动修改成绩。

## 2. 文档结构与版本管理

保留现有 17 章主结构，在原位置补齐必要子章节。

- 文档升级为 V1.1，状态为“开发基线候选”。
- 第 1 章增加版本记录表，记录 V1.0 到 V1.1 的变更原因和影响范围。
- 使用稳定编号：
  - P0 功能主项：`FR-xx`
  - 细分功能需求：`FR-xx-yy`
  - 数据实体：`DM-xx`
  - 状态转换：`ST-xx`
  - 接口：`IF-xx`
  - 页面：`UI-xx`
  - 验收场景：`AC-xx`
- 每项 P0 必须在“功能需求、接口、页面、验收矩阵”中至少各出现一次。
- 只改规则时升级次版本；题目、角色、核心流程、预测时点、技术栈或验收范围变化时同步任务书、开题报告和功能图。

## 3. 数据契约

### 3.1 三条独立导入通道

| 导入类型 | 用途 | 是否可为模型标签 | 禁止进入特征 |
|---|---|---|---|
| `PROCESS` | 当前和历史课程的过程数据 | 否 | 不允许期末、补考和最终等级字段 |
| `HISTORICAL_OUTCOME` | 为历史课程记录提供训练标签 | 是，仅作为标签 | 不允许进入任何快照或模型输入 |
| `FOLLOW_UP` | 当前预测课程的期末回验 | 是，仅用于回验 | 不允许进入任何快照或模型输入 |

`PROCESS` 与 `HISTORICAL_OUTCOME` 通过 `student_no + course_offering_id` 连接形成历史训练样本。`FOLLOW_UP` 只能与既有预测记录进行回验连接。

### 3.2 过程数据 CSV

文件固定为 UTF-8 编码 CSV，最大 10 MB。下列字段为固定模板；表头必须完全匹配，不接受未知字段。

| 字段 | 类型 | 必填 | 规则 | 错误码 |
|---|---|---|---|---|
| `student_no` | 字符串 | 是 | 去除首尾空格后非空 | `INVALID_STUDENT_NO` |
| `course_offering_id` | 字符串 | 是 | 必须存在且唯一映射一个课程班 | `UNKNOWN_COURSE_OFFERING` |
| `observed_through_week` | 整数 | 是 | `1 <= value <= cutoff_week` | `INVALID_OBSERVATION_WEEK` |
| `data_updated_at` | ISO 8601 时间 | 是 | 必须不晚于课程班 `cutoff_at` | `FEATURE_AFTER_CUTOFF` |
| `assignment_completion_rate` | 小数 | 否 | `0 <= value <= 1` | `INVALID_RATE_RANGE` |
| `assignment_average_score` | 小数 | 否 | `0 <= value <= 100` | `INVALID_SCORE_RANGE` |
| `late_submission_count` | 整数 | 否 | `value >= 0` | `INVALID_NON_NEGATIVE_COUNT` |
| `missing_submission_count` | 整数 | 否 | `value >= 0` | `INVALID_NON_NEGATIVE_COUNT` |
| `quiz_completion_rate` | 小数 | 否 | `0 <= value <= 1` | `INVALID_RATE_RANGE` |
| `quiz_average_score` | 小数 | 否 | `0 <= value <= 100` | `INVALID_SCORE_RANGE` |
| `quiz_recent_delta` | 小数 | 否 | `-100 <= value <= 100` | `INVALID_SCORE_DELTA` |
| `attendance_rate` | 小数 | 否 | `0 <= value <= 1` | `INVALID_RATE_RANGE` |
| `absence_count` | 整数 | 否 | `value >= 0` | `INVALID_NON_NEGATIVE_COUNT` |
| `midterm_score` | 小数 | 否 | `0 <= value <= 100`；未公布时留空 | `INVALID_SCORE_RANGE` |
| `midterm_rank_percentile` | 小数 | 否 | `0 <= value <= 1`；未公布时留空 | `INVALID_RATE_RANGE` |
| `platform_active_days` | 整数 | 否 | `0 <= value <= cutoff_week * 7` | `INVALID_ACTIVE_DAYS` |
| `platform_study_minutes` | 小数 | 否 | `value >= 0` | `INVALID_STUDY_MINUTES` |
| `discussion_posts` | 整数 | 否 | `value >= 0` | `INVALID_NON_NEGATIVE_COUNT` |
| `prior_course_average` | 小数 | 否 | `0 <= value <= 100`；无历史课程时留空 | `INVALID_SCORE_RANGE` |
| `prior_failed_courses` | 整数 | 否 | `value >= 0`；无历史课程时留空 | `INVALID_NON_NEGATIVE_COUNT` |

约束：

- `student_no + course_offering_id` 在同一批次中唯一。
- 每名学生每个课程班只导入一条截至指定周次的聚合记录。
- 未知、重复或缺失表头属于阻断错误。
- 出现 `final_total_score`、`exam_score`、`makeup_score`、姓名、性别、民族、家庭收入等禁止字段时返回 `FORBIDDEN_FEATURE_FIELD`。
- 原始文件、哈希和行级错误只读保存；修正数据必须生成新批次。

### 3.3 历史结果和期末回验 CSV

两种文件使用相同列，但导入类型不同：

| 字段 | 类型 | 必填 | 规则 |
|---|---|---|---|
| `student_no` | 字符串 | 是 | 必须存在 |
| `course_offering_id` | 字符串 | 是 | 必须存在 |
| `final_total_score` | 小数 | 是 | `0 <= value <= 100` |
| `published_at` | ISO 8601 时间 | 是 | 不得早于课程结束时间 |

约束：

- `student_no + course_offering_id` 在单一批次中唯一。
- `HISTORICAL_OUTCOME` 只能连接历史课程班。
- `FOLLOW_UP` 只能连接已经有成功预测的当前课程班。
- 回验结果按 `student_no + course_offering_id` 匹配预测记录。
- 新回验批次不得修改旧批次或既有 `PredictionRecord`。

### 3.4 缺失值和数据完整度

- 身份与时间字段缺失属于阻断错误。
- 16 个模型特征字段均可为空白，但空白不得自动解释为 `0`。
- 完整度按 `非空模型特征数 / 16` 计算并保存到 `FeatureRecord`。
- 完整度低于 `0.80` 时，预测结果标记为 `INSUFFICIENT_DATA`，不输出可信概率。
- 完整度不低于 `0.80` 时，缺失值使用训练阶段拟合的 `SimpleImputer` 处理。
- 任何缺失值处理、标准化和编码步骤只允许来自当前模型版本保存的预处理流程。

## 4. 核心数据模型

| 编号 | 实体 | 关键字段与约束 |
|---|---|---|
| `DM-01` | `Student` | `student_no` 唯一；保存模拟姓名；不要求登录账号 |
| `DM-02` | `UserProfile` | 与 Django `User` 一对一；角色为 `TEACHER` 或 `ADMIN` |
| `DM-03` | `Term` | `code` 唯一；起止日期；默认总周数 16 |
| `DM-04` | `Course` | `code` 唯一；名称、学分、类型 |
| `DM-05` | `CourseOffering` | 学期、课程、教学班、教师、开始时间、结束时间、`cutoff_at`；业务键唯一 |
| `DM-06` | `Enrollment` | `student_no + course_offering_id` 唯一；状态 |
| `DM-07` | `DatasetBatch` | 导入类型、文件哈希、上传者、时间、状态、行数、错误摘要 |
| `DM-08` | `ProcessRecord` | 批次、选课、观测周次、数据更新时间及 16 个过程特征 |
| `DM-09` | `FeatureSnapshot` | 数据批次、`cutoff_at`、schema 版本、状态、记录数 |
| `DM-10` | `FeatureRecord` | 快照、选课、特征 JSON、完整度；快照内选课唯一 |
| `DM-11` | `HistoricalOutcome` | 历史训练样本标签、公布时间、导入批次 |
| `DM-12` | `ModelVersion` | 算法、参数、种子、数据/切分指纹、schema 版本、产物和指标 |
| `DM-13` | `ThresholdVersion` | 红黄蓝阈值、依据、创建时间、状态 |
| `DM-14` | `PredictionRun` | 快照、模型、阈值、范围、请求键、尝试次数、状态和执行者 |
| `DM-15` | `PredictionRecord` | 预测批次、选课、概率、等级、完整度、前三因素及版本引用 |
| `DM-16` | `InterventionCase` | 一条预警对应一个案例；负责人、状态、计划和取消原因 |
| `DM-17` | `InterventionUpdate` | 追加式措施、进度、记录人和时间 |
| `DM-18` | `FollowUpResult` | 回验批次、选课、期末总评、公布时间 |
| `DM-19` | `EvaluationResult` | 预测批次与回验批次组合、混淆矩阵、指标和生成时间 |
| `DM-20` | `AuditLog` | 操作者、动作、对象类型、对象编号、时间、结果和摘要 |

通用约束：

- 业务历史不物理删除；对象使用状态或有效标记失效。
- `PredictionRecord`、`FeatureRecord`、`InterventionUpdate`、`FollowUpResult` 和 `AuditLog` 为不可变记录。
- 同一时刻最多一个 `ACTIVE` 模型和一个 `ACTIVE` 阈值版本。
- 权限查询必须通过课程班授课关系或教务角色过滤，不能依赖前端隐藏。

## 5. 状态机

### 5.1 数据批次

| 编号 | 起始状态 | 动作 | 角色或系统 | 目标状态 |
|---|---|---|---|---|
| `ST-01` | `UPLOADED` | 开始校验 | 系统 | `VALIDATING` |
| `ST-02` | `VALIDATING` | 校验通过 | 系统 | `VALIDATED` |
| `ST-03` | `VALIDATING` | 校验失败 | 系统 | `VALIDATION_FAILED` |
| `ST-04` | `VALIDATED` | 构建快照 | 系统 | `FEATURE_BUILDING` |
| `ST-05` | `FEATURE_BUILDING` | 构建成功 | 系统 | `FEATURE_READY` |
| `ST-06` | `FEATURE_BUILDING` | 构建失败 | 系统 | `FEATURE_FAILED` |
| `ST-07` | `FEATURE_READY` | 归档且无运行中任务 | 教务管理者 | `CLOSED` |

`VALIDATION_FAILED` 和 `FEATURE_FAILED` 为终止状态；修正数据必须创建新批次。数据批次状态不包含预测状态。`HISTORICAL_OUTCOME` 和 `FOLLOW_UP` 批次只使用到 `VALIDATED`，不得进入 `FEATURE_BUILDING`。

### 5.2 预测批次

| 编号 | 起始状态 | 动作 | 目标状态 |
|---|---|---|---|
| `ST-08` | `QUEUED` | 开始执行 | `RUNNING` |
| `ST-09` | `RUNNING` | 全部记录成功 | `SUCCEEDED` |
| `ST-10` | `RUNNING` | 执行失败 | `FAILED` |
| `ST-11` | `FAILED` | 重试，尝试次数加一 | `QUEUED` |

`request_key` 全系统唯一。重复提交相同请求键时返回已有预测批次，不创建新批次。成功后不得原地重跑。

### 5.3 模型和阈值

| 编号 | 起始状态 | 动作 | 目标状态 |
|---|---|---|---|
| `ST-12` | `DRAFT` | 训练和评估完成且产物完整 | `EVALUATED` |
| `ST-13` | `EVALUATED` | 教务管理者确认启用 | `ACTIVE` |
| `ST-14` | `ACTIVE` | 启用新模型 | `RETIRED` |

模型启用必须校验模型文件、特征 schema、指标和数据指纹。阈值版本使用 `DRAFT → ACTIVE → RETIRED`，P0 通过配置文件创建，P1 才提供管理界面。

### 5.4 干预

| 编号 | 起始状态 | 动作 | 目标状态 |
|---|---|---|---|
| `ST-15` | `PENDING` | 确认并开始干预 | `IN_PROGRESS` |
| `ST-16` | `IN_PROGRESS` | 干预完成 | `COMPLETED` |
| `ST-17` | `COMPLETED` | 匹配期末回验结果 | `FOLLOWED_UP` |
| `ST-18` | `PENDING` | 取消并填写原因 | `CANCELLED` |
| `ST-19` | `IN_PROGRESS` | 取消并填写原因 | `CANCELLED` |

`FOLLOWED_UP` 后只允许追加说明。所有状态修改同时生成 `InterventionUpdate`。

## 6. 核心接口契约

| 编号 | 接口 | 输入 | 输出与关键约束 |
|---|---|---|---|
| `IF-01` | `import_dataset(file, import_type, actor)` | 文件、导入类型、操作者 | 创建只读 `DatasetBatch`；先校验文件类型、大小和哈希 |
| `IF-02` | `validate_dataset(batch_id, actor)` | 批次、操作者 | 行级错误、总错误数、可继续标志；阻断错误不得进入快照 |
| `IF-03` | `build_feature_snapshot(batch_id, cutoff_at, actor)` | 批次、时点、操作者 | 创建快照和逐条特征记录；再次执行使用幂等键 |
| `IF-04` | `train_model(dataset_version, algorithm, params, seed, actor)` | 数据版本、算法、参数、种子、操作者 | 仅教务可调用；保存可复现产物、指标和指纹 |
| `IF-05` | `activate_model(model_version_id, actor)` | 模型、操作者 | 仅教务可调用；事务中切换 ACTIVE/RETIRED |
| `IF-06` | `run_batch_prediction(snapshot_id, model_id, threshold_id, scope, actor, request_key)` | 快照、模型、阈值、范围、操作者、请求键 | 教师范围强制过滤；所有 `PredictionRecord` 在同一事务提交 |
| `IF-07` | `acknowledge_warning(prediction_id, actor)` | 预警、教师 | 创建或复用案例；不得修改原预测 |
| `IF-08` | `record_intervention(case_id, payload, actor)` | 措施、计划、目标状态、操作者 | 校验状态转换；追加更新记录 |
| `IF-09` | `import_followup(file, actor)` | 回验文件、操作者 | 独立批次；只用于回验 |
| `IF-10` | `evaluate_predictions(prediction_run_id, followup_batch_id, actor)` | 预测批次、回验批次、操作者 | 计算固定口径指标；保存后又不可变 |
| `IF-11` | `export_report(scope, filters, actor)` | 范围、筛选、操作者 | 导出前计算可见记录数；输出范围和时间写入审计日志 |

所有接口统一使用以下错误结果：

- `PERMISSION_DENIED`：当前角色不具备某项功能权限。
- `VALIDATION_FAILED`：输入不符合契约。
- `INVALID_STATE`：当前状态不允许该操作。
- `NOT_FOUND`：对象不存在或不在当前用户可见范围内；教师按编号访问他人对象统一返回该结果。
- `DUPLICATE_REQUEST`：相同幂等键已处理，返回已有结果。
- `PROCESSING_FAILED`：后台任务失败，保存可定位摘要。

## 7. 机器学习执行契约

### 7.1 数据和切分

- 样本单位为“学生 × 课程班 × 预测时点”。
- 正类为 `final_total_score < 60`。
- 最终测试集使用最后一个学期，且其中学生未出现在训练集和验证集。
- 训练与验证使用早期学期，先为学生分配训练或验证分组，再在组内进行 `StratifiedGroupKFold`。
- 切分清单保存为不可变文件，并记录 SHA-256。
- 最终测试集只用于一次性报告，不参与参数选择、阈值校准或模型选择。

### 7.2 模型和预处理

- 比较逻辑回归、随机森林和 XGBoost。
- 逻辑回归使用标准化和类别权重。
- 随机森林和 XGBoost 固定随机种子，并使用类别权重或 `scale_pos_weight` 处理不平衡。
- 缺失值填补、标准化和编码全部放入模型产物。
- SMOTE 如使用，只能在每个训练折内部执行；P0 优先使用类别权重，避免不必要的数据放大。
- 测试集禁止重采样。

### 7.3 模型产物

使用 `joblib` 保存一个整体产物，至少包含：

- 已拟合预处理流程和分类器。
- 特征名称与固定顺序。
- 类别映射。
- 算法参数和随机种子。
- 训练、验证、测试数据指纹。
- 特征 schema 版本。
- Python、scikit-learn、XGBoost、pandas 和 NumPy 版本。

### 7.4 指标和阈值

- 预警判定默认采用黄色阈值 0.45。
- 指标包括混淆矩阵、Accuracy、Recall、FPR、Precision、F1、AUC 和 Brier Score。
- 目标为 Accuracy `>= 0.80`、Recall `>= 0.80`、FPR `<= 0.30`、AUC `>= 0.80`。
- 目标未达到时必须报告真实结果并说明原因，不得修改口径或写成已达标。
- 阈值版本保存 `0.70 / 0.45 / 0.25` 及验证集依据。
- 历史预测永久引用生成时的模型和阈值版本。

### 7.5 可解释性

- 逻辑回归展示标准化特征贡献。
- 随机森林和 XGBoost使用 Tree SHAP。
- 每条预警保存贡献最大的前三个特征、方向及可读说明。
- 文案只表示与风险升高或降低相关，不表示因果关系。

## 8. 页面契约

### 8.1 教师页面

| 编号 | 页面 | 主要内容与操作 |
|---|---|---|
| `UI-01` | 登录 | 账号密码登录；错误不区分账号是否存在 |
| `UI-02` | 教师首页 | 本人课程、学生、风险分布、待确认和进行中数量 |
| `UI-03` | 我的课程 | 课程班、学生名单、截止时点、最近快照和预测状态 |
| `UI-04` | 数据导入 | 模板下载、上传、校验结果、批次历史和提交本人预测 |
| `UI-05` | 预警名单 | 按学期、课程班、等级、完整度和处理状态筛选 |
| `UI-06` | 预警详情 | 概率、等级、前三因素、版本信息、干预和回验 |
| `UI-07` | 我的报表 | 本人范围风险分布、闭环统计和导出 |

### 8.2 教务页面

| 编号 | 页面 | 主要内容与操作 |
|---|---|---|
| `UI-08` | 全局看板 | 全量学期、课程、教师和风险汇总 |
| `UI-09` | 基础管理 | 用户、角色、学期、课程、课程班和授课分配 |
| `UI-10` | 数据批次 | 全量批次、错误明细和快照状态 |
| `UI-11` | 模型中心 | 训练参数、指标、混淆矩阵、产物检查和模型启用 |
| `UI-12` | 预测任务 | 全量预测、执行状态、失败摘要和重试 |
| `UI-13` | 预警与干预监督 | 按教师、课程、等级和状态筛选，带原因重分派 |
| `UI-14` | 全量报表 | 风险、模型、干预和回验汇总导出 |

### 8.3 通用交互

- 风险等级同时显示文字和颜色。
- `INSUFFICIENT_DATA` 独立显示为“数据不足”。
- 表格区分“无数据”和“无权限”。
- 导出前显示数据范围、记录数量和导出时间。
- 高影响操作必须填写原因并二次确认。
- 训练和预测页面显示状态、开始时间、最近更新时间和失败摘要。
- 已成功的预测、历史和回验记录不提供编辑或删除入口。

## 9. 验收与非功能验证

### 9.1 P0 验收矩阵

| 编号 | 对应功能 | 前置数据 | 操作 | 预期结果 |
|---|---|---|---|---|
| `AC-01` | `FR-01` | 教师 A/B 各有课程 | A 请求 B 的预警 | 统一无权限结果且不泄露数据 |
| `AC-02` | `FR-02` | 学期、课程和教师 | 创建课程班和选课 | 业务键唯一且教师范围正确 |
| `AC-03` | `FR-03` | 合法及多类非法 CSV | 导入并校验 | 错误定位到行号和字段，阻断错误阻止快照 |
| `AC-04` | `FR-04` | 含第 9 周和期末字段的文件 | 构建快照 | 时点后记录和禁用字段被拒绝 |
| `AC-05` | `FR-05` | 固定历史和结果数据 | 训练三模型 | 使用同一契约，产物、指标和指纹完整 |
| `AC-06` | `FR-06` | 有效快照、活动模型和阈值 | 提交预测两次 | 输出完整预测；相同请求键不重复创建 |
| `AC-07` | `FR-07` | 两名教师和多名学生 | 查询预警 | 教师只看到本人范围；教务看到全量 |
| `AC-08` | `FR-08` | 红色预警 | 确认、更新、完成和取消 | 状态合法，更新追加，取消有原因 |
| `AC-09` | `FR-09` | 成功预测和期末文件 | 导入并回验 | 生成回验指标，原预测不变 |
| `AC-10` | `FR-10` | 教师和教务账号 | 导出报表 | 范围、数量、操作者和时间正确记录 |
| `AC-11` | `FR-11` | 历史预测和模型产物 | 查看追溯 | 可定位模型、阈值、快照、数据和操作者 |

### 9.2 验证方法

- 使用固定模拟数据和固定随机种子执行回归测试。
- 对每个状态转换测试允许和禁止的分支。
- 强制后台任务异常，确认事务回滚且没有部分 `PredictionRecord`。
- 检查相同输入和模型是否得到相同切分、指纹和指标。
- 测试重复哈希导入、重复请求键和重复回验。
- 测试未达到模型目标时页面和报告均显示真实结果。
- 验证权限在页面、服务层和导出入口同时生效。

### 9.3 性能边界

- 不进行压力测试、并发测试或吞吐量测试。
- 不引入 JMeter、Locust 等压测工具。
- 系统需要支持 5,000 条学生课程记录在单机单任务环境下完成导入、特征构建、训练、预测和回验。
- 批量任务必须展示状态、开始时间、最近更新时间和失败摘要。
- 执行耗时只记录实际结果，不作为 P0 验收门槛。
- 不宣称系统具备生产级高并发能力。

## 10. 验收标准

本改版完成后，PRD 必须满足：

- P0 功能、接口、页面和验收矩阵可以互相追溯。
- 所有 CSV 字段均可直接转化为表单校验和数据库字段。
- 历史结果、当前回验和过程特征完全隔离。
- 所有状态转换无重复定义、无未定义终止状态。
- 所有后台任务有幂等规则、事务边界和失败恢复规则。
- 模型训练和指标报告可在相同环境和种子下复现。
- 所有权限要求均有负向验收场景。
- 不包含压力测试或未经验证的性能承诺。
