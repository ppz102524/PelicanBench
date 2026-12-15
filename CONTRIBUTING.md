# 参与开发

在独立分支中修改。提交前执行 README 的离线和浏览器测试。单元测试不得请求真实模型。新增评分规则时提供刚好过线、低一分、缺测和失败用例，修改题面或算法时请更新评分版本和文档。使用公开或自制的模拟数据，禁止把本地密钥、模型原文、私人配置或带有私人地址的截图放进提交。

主要文件分工如下。

- bench.py 管理本地请求、执行队列和历史记录。
- providers.py、gateway.py、custom_api.py 负责演示、Magpie 与自定义接口。
- cases.py、ability.py 和 grading.py 负责题目、答案与评分。
- verdict.py 管理逐项通过线和历史退化提示。
- preview.py、capture.cjs 和 vision.py 负责隔离预览、抽帧与视觉判分。
- assets 目录提供中文页面。demo.py 包含离线样例的原创 SVG，assets/demo.webp 为其预录循环。
