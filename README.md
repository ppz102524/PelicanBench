# PelicanBench · 模型对照测试

一个在本机浏览器里运行的中文模型测评工具。用骑车鹈鹕动画检查代码生成和动作表现，用糖果题检查推理，自动判分并列出失败项。支持同题双模型对照和历史复测。

**第一次打开就能离线体验，无需账号或密钥。** 演示使用项目自制动画与预设答案。真实测试要单独配置模型，按渠道计费。

[安装](#安装) · [接入模型](#接入模型) · [判定规则](#判定规则) · [常见问题](#常见问题) · [问题与建议](#问题与建议) · [English](docs/english.md)

[报告问题](https://github.com/ppz102524/PelicanBench/issues/new?template=bug_report.md) · [提出建议](https://github.com/ppz102524/PelicanBench/issues/new?template=feature_request.md) · [查看已有反馈](https://github.com/ppz102524/PelicanBench/issues)

![离线演示的工作台，示例分数仅用于说明界面](docs/demo.png)

## 安装

需要 Python 3.11 或以上。离线演示和纯文字题只依赖 Pillow。真实绘图还需要 Node.js 20+、Playwright 和浏览器。

**Windows**　解压后双击 `install.cmd`。脚本会在项目内建立虚拟环境，安装 Python 依赖，再询问是否安装绘图组件。随后双击 `start.cmd`。首次运行选择「青湾」或「浅滩」体验通过或单项失败。

**macOS / Linux 或手动安装**　在项目根目录执行以下命令。Windows PowerShell 可将 `python3` 换成 `python`，将 `.venv/bin/python` 换成 `.\.venv\Scripts\python.exe`。

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python start.py
```

需要真实绘图时安装项目锁定的 Node 依赖。有本机 Chrome、Edge 或 Chromium 时通常可以直接使用。没有可用浏览器时再执行第二行。

```sh
npm ci --ignore-scripts --no-audit --no-fund
npx playwright install chromium
```

后文的 `python` 指虚拟环境内的 Python。可用 `python start.py --check` 检查依赖，`python start.py --no-browser` 只打印本地访问地址，`python start.py --demo` 临时切换到演示模式。真实绘图的浏览器检查可运行 `python tests/verify_render.py`。

## 接入模型

Windows 运行 `start.cmd --configure`，其他平台运行 `python start.py --configure`。按提示选连接方式，再重新启动。

| 模式 | 怎样配置 | 怎样刷新 |
| --- | --- | --- |
| 离线演示 | 不配置即可使用。无模型调用 | 使用本地合成数据 |
| Magpie | 在 Claude Mom 启用名为 Magpie 的本机配置，地址为 `http://127.0.0.1:3425` | 点击「刷新模型」读取当前密钥可见的 `/v1/models` |
| OpenAI 兼容 | 使用 Chat Completions，填写包含版本路径的接口根地址、模型 ID 和看图能力 | 使用手填列表，修改配置后重启 |
| Anthropic 兼容 | 使用 Messages，填写包含版本路径的接口根地址、模型 ID 和看图能力 | 使用手填列表，修改配置后重启 |

也可以将 [pelican.example.json](pelican.example.json) 复制成 `pelican.local.json` 后编辑。配置放在项目根目录。自定义渠道会在根地址后追加 `/chat/completions` 或 `/messages`，无需再填完整端点。部分 Chat Completions 服务需要将 `token_field` 改为 `max_completion_tokens`。仅提供 Responses 接口的服务请先通过兼容网关转换。自定义模式一次连接一个根地址，使用非流式返回。

远程自定义 API 使用 HTTPS。启动时可在终端隐藏输入密钥，也可从环境变量 `PELICAN_API_KEY` 读取。密钥请勿放在 JSON、URL、截图或源码中。本机回环地址可不提供密钥。如果本机服务要求认证，使用上述环境变量。切换服务时检查域名及环境变量对应的密钥。

自动视觉评分需要另外配置一个支持图片的型号。建议给相同型号的不同渠道使用「型号 · 渠道」这样的显示名称，工具会排除同名型号自评。自定义模式可让两个模型使用同一个 API 根地址。没有独立评委时，绘图只显示技术核验，无法得到完整通过结论。

## 测试模式

| 方案 | 内容 | 每款模型每轮调用上限 |
| --- | --- | --- |
| 快速测评（默认） | 动态鹈鹕 + 糖果推理 | 2 次作答 + 1 次看图 |
| 测动画 | 动态鹈鹕 | 1 次作答 + 1 次看图 |
| 综合测评 | 随机场景动画、糖果、分档能力题、逻辑、指令、检索 | 6 次作答 + 1 次看图 |
| 三项客观题 | 逻辑、指令、长文检索 | 3 次作答 |

还可自由组合 8 个项目，包括只要求绘制一张 SVG 的静态原题。双模型或 3 轮时按数量相乘。真实请求发送前显示评委和次数，不自动重试或改用另一条渠道。已发出的请求即使手动停止仍可能计费。

## 判定规则

| 项目 | 默认通过条件 |
| --- | --- |
| 动态鹈鹕 | 视觉分 ≥ 75，长嘴、双轮、脚踏接触和骑行动作全部通过。先验证预览有变化，再从时序中抽取 6 帧交给评委 |
| 糖果推理 | 最少保证数为 21 颗。回答须简短，可含单位和句号，格式另列。可取圆形 9 颗、星形 12 颗 |
| 其他绘图 | 同一视觉通过线。静图检查 1 帧，随机场景动画还须核验指定场景和 6 位校验码 |
| 其他客观题 | 各题型每轮内容命中率 ≥ 80%，格式另列 |

**通过**要求每个选中项目、每个轮次都过线。左侧展开「通过线」可调整视觉、客观题和历史下降阈值。判定设置与结果一起保存，「按原条件复测」能恢复设置。

**未通过**会单列失败项、轮次、原因及实测值。点击条目可跳到对应作答。**证据不足**表示缺少有效评审、接口失败、截断、未完成或缺少可核验的预览。失败与缺测可以同时出现，两者分别列出。

![离线预设失败样例，显示应答 21 颗、收到 20 颗](docs/failed.png)

分数先按题型取多轮平均，再对各题型等权平均。未评分项不计零分，缺项时只展示已评均分。快速测评默认最低可通过总分是 87.5，但仍需通过动作核验。分数再高也无法抵消单项失败。

视觉评审采用一位可选评委。鹈鹕特征、自行车结构、姿态、构图、视觉完整性分别占 25%、25%、20%、15%、15%。每项 1 至 10 分，按权重折算。长嘴或双轮不符时最高 59 分，姿态或动作不符最高 69 分，场景及校验码不符时分别最高 79、89 分。关键项失败仍会单列。

### 怎样判断表现变化

1. 在可信状态下先跑 3 轮，保留原记录。要复查时点「按原条件复测」，确认模型、档位、题目种子、轮次和评委。
2. 在最近 25 份同名候选记录中，优先使用可比项最多的记录，数量相同取较新的一份。按渠道、模型、题面、轮次、请求档位和评分方法匹配，视觉题要求相同评委。不同型号之间只展示横向对比。
3. **疑似退化**仅在同一题型有至少 3 轮可比数据、平均降幅 ≥ 15 分、且至少三分之二轮次也下降 ≥ 15 分时提示。固定题与历史均分比较，变式题与同一道题的历史分比较。左侧调整警戒值会同时调整两个降幅门槛。

这些是可修改的筛查规则，没有做统计校准。通过只代表本次任务达标。固定糖果题可能被记住，单评委也会有偏差。若有警报，建议换时段复测，排查限流、推理档位和版本变动。接口回显或单次得分都不能证明模型身份。

## 常见问题

- **SVG 怎么没动？** 静态题只要求一张图。动画在离线隔离浏览器中录制约 4 秒。依赖外部资源、手动按钮或延时启动的作品可能无法核验。
- **模型出现了却不能用？** 实时列表只表示当前密钥能看到它。上游暂停、余额、限流及接口能力都可能影响调用。
- **记录在哪？** `records/` 保存原始题面、结果及预览，导出的 JSON 包含原文。不要公开上传。右上角「退出」会结束本机服务，单独关掉标签页不会中断正在执行的队列。
- **数据发到哪里？** 作答请求发到你配置的渠道，视觉评委只接收作品画面和评分要求，图中文字也会被看到。工具不会把密钥或作答上传给下列参考网站。详见 [安全说明](SECURITY.md)。

## 问题与建议

点击工作台顶部的「反馈」，或在 [GitHub Issues](https://github.com/ppz102524/PelicanBench/issues) 搜索已有反馈。相同问题可以在原帖补充。登录 GitHub 后就能提交和跟进回复。

- [报告问题](https://github.com/ppz102524/PelicanBench/issues/new?template=bug_report.md)时，请写下复现步骤、预期结果和实际表现。
- [提出建议](https://github.com/ppz102524/PelicanBench/issues/new?template=feature_request.md)时，说说你想完成什么、哪里不方便，以及希望怎样改进。新题目和评分建议也欢迎。

**反馈公开可见。** 工具不会自动上传测试数据。请先遮盖截图中的敏感信息，勿提交密钥、私人地址、配置文件、完整记录或原始回答。安全漏洞请勿公开披露，参见[安全说明](SECURITY.md)。

## 开发与验证

```sh
python -m unittest discover -s tests -v
python tests/check_ui.py
python tests/verify_render.py
```

后两项需要浏览器组件。测试使用模拟或合成数据，不调用真实模型。详见 [贡献指南](CONTRIBUTING.md)。

## 参考与许可

[鹈鹕观察站](https://manxue.facingagi.com/) 启发了场景、校验码和多帧检测。[Tihu 规则](https://tihu.app/rules/) 提供视觉评分维度参考。[CCFingerprint](https://github.com/HoneyMeta/ccfingerprint) 启发了可复测题库和历史观察。动态及静态题分别参考 [LINUX DO 社区实验](https://linux.do/t/topic/2702004) 和 [Simon Willison 的鹈鹕题](https://simonwillison.net/2024/Oct/25/pelicans-on-a-bicycle/)。本工具独立实现，不与这些项目共用评分服务或排行榜。

[MIT License](LICENSE) · Copyright © 2026 PelicanBench contributors
