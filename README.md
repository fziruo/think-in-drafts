# 再磨一稿 · Think in Drafts

**好本子，是一稿一稿磨出来的。**

为中文科研项目申报设计的 Codex Skill。拿到指南时，用它梳理必答条款和技术分工。已有申报书时，可以只改一段创新点、核一张考核表，或沿着某个指标检查多家单位的稿件是否一致。

[技能入口](skills/think-in-drafts/SKILL.md) · [创新点完整示例](skills/think-in-drafts/references/innovation.md) · [考核与证据](skills/think-in-drafts/references/assessment.md) · [课题分工](skills/think-in-drafts/references/workshare.md)

## 试用

把下列请求交给已加载本技能的助手。例子使用虚构条款，不需要提供申报原件。

> 请用 $think-in-drafts 检查一项指标。模拟指南要求甲、乙两种纹理的缺陷漏检率分别≤2%。试验中甲类100个真实缺陷漏检1个，乙类100个漏检3个。帮我判断是否达到要求，给出两行课题考核表。只写“专家评审”够吗？

应能指出甲类1%达标、乙类3%未达标，合计2%不能代替分组判定。方法栏要说清实物参照、匹配和统计口径。是否需要第三方测试按实际文件核实。

还可以这样问。

- “我只负责一个课题。请列出要自己写的栏目、要交给总体组的材料，以及要从合作方拿到的数据。”
- “这段创新点读起来像研究内容。请保留原来写得好的因果判断，给一版重写和改动理由。”
- “两家单位共做同一子任务。请把责任写进分工表，再从考核表反查有没有遗漏。”

## 使用方式

仓库中的 [skills/think-in-drafts](skills/think-in-drafts) 是可独立复制的技能目录。将该目录整体放入本机 Codex 的技能目录，例如 `~/.codex/skills/think-in-drafts/`。启动新会话后用 `$think-in-drafts` 调用。维护者可以让本机安装目录链接到仓库中的技能目录，直接使用这份源码。已有同名目录时先核对内容，避免误覆盖。也可在支持读取本地文件的助手中直接指定 [SKILL.md](skills/think-in-drafts/SKILL.md) 的路径。

核心写作无需额外 Python 包。可选的 DOCX 检索脚本仅用 Python 标准库，PDF 文字比对另需 `pypdf`。在 Python 3.11 环境可执行 `python -m pip install "pypdf>=6,<7"`。脚本参数和能力边界见[实施与交付](skills/think-in-drafts/references/review.md)。

## 分工、路线和进度图怎样分开画

![课题分工示例，缺陷清单交给定位环节，现场复核返回异常卷段](overview.svg)

[可编辑底图](skills/think-in-drafts/assets/diagrams.drawio)包含三页。分工图说明交付，路线图说明验证不通过时回到哪一步，进度图标出跨阶段的交接和启动条件。

## 使用边界

示例以虚构的卷材检测任务为主，另含背光模组等跨领域示范，数字和表头只演示写法。按当次申报文件、系统模板与团队确认结果填报。事实、引文、承诺和署名由申报团队核定。本地脚本只读输入文件，打印结果可能含路径与原文。助手如何处理输入取决于所用环境，使用前请核实保密和工具使用要求。

## 验证与维护

在仓库根目录执行 `python -m unittest discover -s tests -v`。测试使用临时生成的文档，未安装 pypdf 时跳过 PDF 用例。提交新例子请用虚构材料，不提交真实项目文本、截图或修订历史。新增写法应能说明哪个具体判断会因此改变。

许可见 [LICENSE](LICENSE)。
