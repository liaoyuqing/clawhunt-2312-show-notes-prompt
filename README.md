# 节目介绍生成（ip.show_notes.v1）

把一场节目的**脱敏转写稿 + 章节时间轴 + 项目配置**整理成一份节目介绍草稿，产出 `ip.show_notes.v1` JSON，作为 L1 草稿进入复核队列。本仓库是 ClawHunt 交付单 2312（S5-IP-015）的完整交付物：提示词、调用代码、禁用词表、后置检查、五期虚构样例、单元测试与证据日志。

> 所有样例中的栏目、嘉宾、企业、品牌、数据均为虚构，仅用于演示与评测。

## 交付物

| 路径 | 说明 |
| --- | --- |
| `prompts/ip.show_notes.v1.md` | 提示词正文（版本号、字段规则、事实约束、用语禁令、自检清单） |
| `prompts/ip.show_notes.v1.meta.json` | 提示词元数据：版本、输出 schema、由代码注入的 `timeline` |
| `show_notes/schema.py` | 输出 JSON Schema（draft 2020-12）与字段长度常量，`PROMPT_VERSION="ip.show_notes.v1"` |
| `show_notes/generator.py` | 调用编排：脱敏 → 渲染提示词 → 模型 → 解析 → 代码注入 timeline → 后置检查 → 失败重试 1 次 |
| `show_notes/postcheck.py` | 后置检查：字段长度、禁用词、品牌白名单、数字溯源、金额用语、guest_bio 可溯源、timeline 逐字一致、交付标记 |
| `show_notes/desensitize.py` | 统一脱敏入口：手机号、邮箱、证件号、银行卡号、链接、座机、配置实体词 |
| `show_notes/queue.py` | L1 草稿队列（JSONL），跨进程文件锁 + 员工/嘉宾双确认双闸门 |
| `show_notes/providers.py` | `local-rules-v1` 确定性本地 provider（样例可复现）、脚本化 provider（测试重试）、可选 HTTP provider（仅环境变量） |
| `show_notes/cli.py` | `generate` / `validate` / `validate-samples` / `trace` / `schema` |
| `show_notes/data/banned_words.txt` | 禁用词表：绝对化/夸大/背书三类，含允许搭配白名单 |
| `show_notes/data/brand_watchlist.txt` | 未授权品牌观察表（虚构品牌） |
| `schemas/show_notes.schema.json` | 由 `schema` 命令导出的 JSON Schema |
| `samples/` | 五期虚构输入与已提交输出（`ep01`–`ep05`） |
| `docs/checks/` | 真实运行证据：pytest、样例校验、guest_bio 核对表 |
| `tests/test_variance_provider.py` | 变异 provider：确定性注入真实 LLM 常见偏差，证明后置检查确实拦得住 |

## 快速开始

```powershell
python -m pip install -r requirements.txt

# 生成一期（确定性本地 rules provider）
python -m show_notes.cli generate `
  --config samples/project_configs/ep01.json `
  --transcript samples/transcripts/ep01.txt `
  --chapters samples/chapters/ep01.chapters.json `
  --episode-id FX-PRJ-01 `
  --out samples/outputs/ep01.show_notes.json `
  --now 2026-12-07T00:00:00Z

# 校验全部样例 / 单份校验 / 导出 schema / 生成事实核对表
python -m show_notes.cli validate-samples
python -m show_notes.cli validate --output samples/outputs/ep01.show_notes.json --config samples/project_configs/ep01.json --transcript samples/transcripts/ep01.txt --chapters samples/chapters/ep01.chapters.json
python -m show_notes.cli schema --out schemas/show_notes.schema.json
python -m show_notes.cli trace --out-md docs/checks/guest_bio_trace.md --out-csv docs/checks/guest_bio_trace.csv
```

`generate` 的 `--provider mock` 为默认值，不联网；`--provider http` 仅在显式选择时启用，配置只从环境变量 `SHOW_NOTES_LLM_BASE_URL`、`SHOW_NOTES_LLM_API_KEY`、`SHOW_NOTES_LLM_MODEL` 读取，未配置会直接报错。`--queue` 可把通过检查的草稿写入 L1 队列。

## 测试

```powershell
python -m pytest -v
```

实测（Python 3.11.9 / pytest 8.4.2）：**76 passed in 0.77s**，完整日志见 `docs/checks/pytest.log`，样例校验输出见 `docs/checks/validate_samples.log`。测试覆盖：

- Schema 与字段长度（五期全部通过；标题恰好 3 条，4 条标题被 `title_count` 拒绝；越界标题/简介/简介过短/要点数量/空章节标题均被拒绝）；
- 确定性：同一输入同一 `--now` 两次生成逐字节一致，且与已提交样例一致；
- guest_bio：必须包含嘉宾显示名和每条配置事实的全部关键片段；连接词与语序调整可通过，缺事实、缺姓名、编造头衔/公司、超长均被拒；核对表 20 行无 `UNMATCHED`；
- 禁用词与重试：「保证」「最好」「第一」各触发一次拦截后重试成功；两次失败抛 `ShowNotesRejected` 且不写队列；修复指令包含被拦词；7 个绝对化/夸大/背书词参数化拦截；「第一部分」不误报；
- 品牌白名单、数字溯源（转写稿 / 章节标题 / 配置事实）、金额用语；
- timeline：改写标题、删除章节均被拒；模型自行输出的 `timeline` 被代码丢弃并替换为章节原文；
- 脱敏：手机号/邮箱/企业全称/证件号/银行卡号被掩码，送进提示词的文本不含原始 PII；
- 变异 provider：按确定性注入模拟真实 LLM 的典型偏差（超长标题、超长 intro、编造头衔、禁用词、timeline 缺项），断言逐类拦截、重试后修复或两次失败拒绝；
- 队列：L1 状态、双确认前禁止发布、同一草稿去重、交付标记被篡改时拦截；8 线程 × 50 条并发追加，断言 400 行且逐行可解析。

## 校验有效性：规则 provider 与变异 provider

样例由 `local-rules-v1` 生成，它和后置检查共享同一套字段与词汇知识，因此只能证明**流水线确定性**（同输入同输出、样例可复现），不能单独证明校验规则有效。为避免自证，`tests/test_variance_provider.py` 引入 `VarianceProvider`：它在本地 provider 的基础上，按确定性规则注入真实 LLM 常见偏差——标题超 30 字、intro 超 160 字、guest_bio 编造「前谷歌首席架构师」、intro 夹带「保证」、timeline 缺项，并断言后置检查逐类命中、修复后第二次通过；连续两次注入则抛 `ShowNotesRejected` 且不写队列。因此本仓库同时具备「确定性样例」与「对独立偏差的拦截证明」。

## 验收对照

| 验收项 | 实现 | 证据 |
| --- | --- | --- |
| AC1 五期样例过 Schema 且字数不超 | `validate_document` + `test_sample_matches_schema` / `test_sample_field_limits` / `test_schema_rejects_out_of_limit_fields` | `docs/checks/validate_samples.log`（5/5 PASS）、`docs/checks/pytest.log` |
| AC2 guest_bio 事实可溯源 | `check_guest_bio` 校验显示名 + 每条事实的 anchors 全覆盖，再按「事实原文 / anchors / 连接词」消费剩余文本，任何配置外内容即拒；`trace` 输出核对表 | 下表、`docs/checks/guest_bio_trace.csv`、`test_guest_bio_traceability.py` |
| AC3 绝对化/背书用语被拦截并重试 | `load_banned_lexicon` + `check_banned_words` + `generate` 的两次尝试 | `test_banned_words_retry.py`（3 个词的重试、2 次失败拒绝、修复指令、7 词参数化） |

### guest_bio 事实核对表（五期 × 4 个片段，全部 UNMATCHED=0）

| 期 | 显示名（name） | 必须覆盖的事实（fact_id） | 核对结果 |
| --- | --- | --- | --- |
| ep01 | 林见川 | 晨岭智造联合创始人(g1)；工业机器人集成从业十二年(g2)；关注中小制造企业产线改造(g3) | 4/4 命中，无配置外文本 |
| ep02 | 周慕青 | 澄野数据创始人(g1)；数据治理项目从业九年(g2)；关注零售企业会员数据运营(g3) | 4/4 命中，无配置外文本 |
| ep03 | 陈砚舟 | 北屿能源技术负责人(g1)；储能系统集成从业十年(g2)；关注工商业储能安全设计(g3) | 4/4 命中，无配置外文本 |
| ep04 | 苏晗 | 鹿鸣设计联合创始人(g1)；品牌空间设计从业八年(g2)；关注小型商业空间动线(g3) | 4/4 命中，无配置外文本 |
| ep05 | 顾行远 | 远帆物流运营合伙人(g1)；区域配送网络从业十五年(g2)；关注城配车队调度效率(g3) | 4/4 命中，无配置外文本 |

核对表由 `trace` 命令从配置生成：每期输出 1 行显示名 + 3 行事实，共 20 行；完整逐字比对（含 `config_text` 列）见 `docs/checks/guest_bio_trace.csv`。

## 实现要点

1. **timeline 结构上不可改写**：模型只被要求输出四个字段；`parse_model_output` 显式丢弃模型返回的 `timeline`，`assemble_document` 从章节对象逐字注入 start/end/title。即使模型输出时间轴，也不会进入最终 JSON。
2. **字数按 Unicode 码点**：`len()` 计数，汉字与标点各算一个；schema 的 `minLength`/`maxLength` 与后置检查同口径。
3. **数字溯源范围**：转写稿 + 项目配置事实 + 各章节标题。数字按阿拉伯数字/中文数字/百分比/金额分别提取；金额另由金额用语规则兜底。
4. **重试只做一次**：第 1 次失败后把违规项拼成修复指令（含被拦词与字段），第 2 次仍失败即抛 `ShowNotesRejected`，不写队列、不产出草稿。
5. **脱敏先于提示词**：`generate` 第一步就调用统一脱敏入口，含配置实体词最长优先匹配；提示词、`meta.sanitized`、`desensitize_counts` 都基于脱敏后文本。
6. **L1 双确认 + 队列文件锁**：队列条目固定 `review_level=L1`、`staff_confirmed=false`、`guest_confirmed=false`、`publish_blocked=true`；`assert_publishable` 要求两个确认都为真，否则抛 `PublishBlocked`。`queue_lock(path)` 在 Windows 用 `msvcrt.locking`、POSIX 用 `fcntl.flock`，`append` 持锁完成「去重 + 追加」，避免多进程/多线程写坏 JSONL。AI 不计算金额，赞助与合作由员工在复核时手动标注。

## 集成对接点

- **统一脱敏入口**：生产环境应复用平台既有脱敏服务；本仓库的 `desensitize()` 可直接替换为同一接口的适配层，但调用时机必须保持在拼提示词之前。
- **章节服务**：输入章节来自平台章节表，`status=draft|confirmed` 原样透传；timeline 只读，不合并、不润色。
- **LLM 网关**：`ChatCompletionProvider` 只读取三个环境变量，不内置密钥；未配置时抛 `ProviderError`，不会静默降级。
- **复核队列**：当前为带跨进程文件锁的 JSONL 队列，生产替换为审核表/消息队列时保持字段（`draft_id`、`status`、双确认、`publish_blocked`）不变即可；业务表落库使用 UUID `id`、`org_id`、`site_id`、`created_at`、`created_by`、`updated_at`、`deleted_at`。
- **赞助/合作标注**：不在生成阶段写入，由员工在复核界面手动标注，生成结果不包含购买入口、优惠码、赞助商字段。

## 风险与边界

- 本地 provider 是确定性规则实现，用于证明**流水线与校验**可复现，不代表真实 LLM 的文案质量；接真实模型后仍需人工复核与更大规模评测。
- 禁用词表是黑名单，同义改写、拆字、谐音仍可能绕过；需要配合人工复核与定期扩充词表。
- 脱敏覆盖常见 PII 模式与配置实体词，无法保证覆盖所有敏感信息；上游统一脱敏仍是最终兜底。
- 数字溯源对中文数字只做出现性判断，不做语义换算；金额判断为规则兜底，不构成财务口径。
- 队列已加跨进程文件锁，压测 8 线程 × 50 条无丢失；共享网络文件系统上的锁语义未验证。

## 版本纪律

提示词、字段、字数、禁用规则、后置检查的任何改动都必须升版本号（如 `ip.show_notes.v1` → `ip.show_notes.v2`），并同步更新 `show_notes/schema.py`、`show_notes/postcheck.py`、`schemas/show_notes.schema.json` 与样例。
