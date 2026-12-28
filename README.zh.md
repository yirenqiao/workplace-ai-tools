# 现场AI实验室（workplace-ai-tools）

[日本語](README.ja.md) ／ [English](README.md)

用只在公司电脑上运行的 AI，减少公司里“每天都有点麻烦”的事。

![LocalMind 画面：带出处的回答](apps/01-localmind/docs/img/zh/answer.png)

| # | 作品 | 想减少的麻烦 | 状态 |
|---|---|---|---|
| 1 | [**LocalMind** 公司内部LLM平台](apps/01-localmind/) | 想用 AI，但资料不能出公司 | 已公开 |
| 2 | [**HelpDesk AI** 内部咨询](apps/02-helpdesk/) | 同样的问题反复来，集中在一个人身上 | 已公开 |
| 3 | [**ShiruBase** 内部文档检索](apps/03-shirubase/) | 找不到规程，不知道以哪份为准 | 已公开 |
| 4 | [**InsightDesk AI** 提问出图表](apps/04-insightdesk/) | Excel 汇总和月报太花时间 | 已公开 |
| 5 | [**MacroRescue** 抢救 Excel 宏](apps/05-macrorescue/) | 写宏的人离职了，没人敢改 | 已公开 |
| 6 | [**KamiZero** 纸张和 PDF 数据化](apps/06-kamizero/) | 手工录入发票和订单 | 已公开 |
| 7 | [**HoshiCheck** SCS★3 自查](apps/07-hoshicheck/) | 客户要求提供安全评价 | 已公开 |
| 8 | [**LogSentinel AI** 攻击监视](apps/08-logsentinel/) | 没有人看日志 | 已公开 |
| 9 | [**VulnDojo** 漏洞诊断练习场](apps/09-vulndojo/) | 不知道自己系统哪里弱 | 已公开 |
| 10 | [**FlowForge AI** 用语言做自动化](apps/10-flowforge/) | 每天的手工作业没完没了 | 已公开 |
| 11 | [**PulseWatch AI** 故障顾问](apps/11-pulsewatch/) | 系统停了，用户最先发现 | 已公开 |
| 12 | [**AgentGate** AI代理的关卡](apps/12-agentgate/) | 不放心让 AI 操作系统 | 已公开 |
| 13 | [**StrataDB** AI的记忆库](apps/13-stratadb/) | AI 用得越多，API 费用越高 | 已公开 |
| 14 | [**DataStory** 用网页讲数据](apps/14-datastory/) | 只有数字没人看 | 已公开 |

## 所有作品的共同点

- **初始设置下不会把文字发送到外部。** 只有主动选择的人才会使用商用 API。机密资料和含有个人信息的文字，无论如何设置都不会发送。
- **没有 AI 也能用。** 没有模型、断网、API 停止时，会在画面上说明原因，并切换到不用 AI 的功能。
- **数字由程序计算。** AI 的回答带有出处，并核对其中的数字是否出自资料。
- **可以切换日语、中文、英语。** 增加一个语言文件就能支持其他语言。

这些功能放在共用的 [`packages/ai-core`](packages/ai-core/) 和 [`packages/ui`](packages/ui/) 中。

## 运行

Windows：解压 [Releases](https://github.com/yirenqiao/workplace-ai-tools/releases) 中各作品的 zip，双击 `Start_（作品名）.bat`。

从源码运行（Python 3.11 以上）：

```bash
git clone https://github.com/yirenqiao/workplace-ai-tools
cd workplace-ai-tools
python -m venv .venv
.venv/bin/pip install -e packages/ai-core -e apps/01-localmind -e apps/02-helpdesk -e apps/03-shirubase -e apps/04-insightdesk -e apps/05-macrorescue -e apps/06-kamizero -e apps/07-hoshicheck -e apps/08-logsentinel -e apps/09-vulndojo -e apps/10-flowforge -e apps/11-pulsewatch -e apps/12-agentgate -e apps/13-stratadb -e apps/14-datastory
.venv/bin/python -m localmind      # LocalMind
.venv/bin/python -m helpdesk       # HelpDesk AI
.venv/bin/python -m shirubase      # ShiruBase
.venv/bin/python -m insightdesk    # InsightDesk AI
.venv/bin/python -m macrorescue    # MacroRescue
.venv/bin/python -m kamizero       # KamiZero
.venv/bin/python -m hoshicheck     # HoshiCheck
.venv/bin/python -m logsentinel    # LogSentinel AI
.venv/bin/python -m vulndojo       # VulnDojo
.venv/bin/python -m flowforge      # FlowForge AI
.venv/bin/python -m pulsewatch     # PulseWatch AI
.venv/bin/python -m agentgate      # AgentGate
.venv/bin/python -m stratadb       # StrataDB
.venv/bin/python -m datastory      # DataStory
```

Windows 请把 `.venv/bin/` 换成 `.venv\Scripts\`。

## 做不到的事

- 目前公开的是 LocalMind、HelpDesk AI、ShiruBase、InsightDesk AI、MacroRescue、KamiZero、HoshiCheck、LogSentinel AI、VulnDojo、FlowForge AI、PulseWatch AI、AgentGate、StrataDB 和 DataStory，共14个。
- 同时运行两个以上时，每个都会加载模型，需要相应的内存。
- 以一台电脑一个人使用为前提，没有登录和权限管理。
- AI 的回答可能出错。各作品的 README 写明了已知的限制。

## 关于制作方式

这是个人开发，设计、代码、文章和视频都使用了生成式 AI。
样例中的公司、人物、金额全部是虚构的。效果金额是估算，可以在画面上看到计算公式。

许可证为 [Apache-2.0](LICENSE)，使用的第三方内容见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。
