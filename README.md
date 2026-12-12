# LiveArchive Studio

给游戏主播的 Windows 本地录播与分集原型。仓库沿用 deepseek-game-demo 网址。无需 DeepSeek 也可分集。

**交给主播电脑上的 AI Agent**，请它先读 [AGENTS.md](AGENTS.md)，再按 [部署步骤](SETUP.md) 和 [配置说明](CONFIG.md) 选择录制方案、校准样本、验证本地结果并适配主播指定的投稿平台。

~~~text
本地录制 → 文件稳定检查 → 开局和结算模板匹配 → 分集审核
→ FFmpeg 流复制 → 封面、标题、简介 → 投稿队列 → 授权适配器
~~~

- studio.bat doctor 检查环境，watch 常驻，process 加文件路径处理单份录像，status 列出任务。
- 默认监听已有录播目录。可选 OBS 本机联动。分集使用 Pillow 图像相似度和状态机，需先提供开局与结算模板。没有样本时可手动填写时间轴。封面为每局中间帧，文案来自固定模板。
- 投稿默认关闭。包含可替换的命令接口和自有 HTTPS 接收端客户端。没有预置抖音或 B 站发布权限。未安装真实平台适配器时只生成本地文件。
- 已在 Windows 用两局合成录像验证发现、分集、完整解码、封面生成、原片保护和重复提交保护。OBS 控制、网关、DeepSeek 使用模拟响应。未验证真实王者万象棋录像、主播机器或实际公开投稿。没有内置网页编辑器。

## 独立 DeepSeek 示例

一个独立的 Python 命令行示例。输入一句话，或从一张王者万象棋截图中指定游戏区域，调用 DeepSeek 官方接口判断大厅、对局、结算或未知。模型结果需要人工核对。本工具不会扫描录像、控制游戏或发布视频。

## Windows 快速开始

安装 Python 3.11，在仓库目录打开 PowerShell。首次安装运行以下两行。

~~~powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
~~~

选择一个示例运行。脚本会隐藏输入 API Key，已有 DEEPSEEK_API_KEY 环境变量时直接使用。不要把密钥写进命令、文件或聊天记录。

~~~powershell
.\run.ps1 -Text "用一句话介绍自走棋"
.\run.ps1 -Image "D:\game\sample.png" -Crop 300,100,1200,700
~~~

裁剪参数依次为左、上、右、下像素坐标，原点为图片左上角。请按自身截图调整，右边和下边不包含在选区内。仅使用已获授权的画面，排除昵称、聊天和摄像头。程序不会自动识别隐私。图片在本机裁剪、缩小至长边不超过 512 像素并重新编码，输入 YES 后才发送。文本直接发送。支持单张 PNG、JPEG、WebP。

返回示例为 {"state":"结算","rank":1}。无法确认名次时 rank 为 null。

## 费用和限制

真实请求会产生费用。默认 deepseek-flash，关闭思考，每次最多输出 128 Token，不自动重试。程序按北京时间使用本地 usage.sqlite 记录用量，限制每日 30 次、每日 0.15 元、每月 5 元。每次预留 0.00512 元，成功后按返回 Token 和每百万输入 2 元、输出 8 元估算，未收到用量时保留预留。仅记录本副本调用，删除账本会重置限制。估算不保证与账单一致，价格变动时需调整代码。详见 [官方价格](https://api-docs.deepseek.com/zh-cn/quick_start/pricing) 和 [图像输入](https://api-docs.deepseek.com/zh-cn/guides/vision/)。

离线测试用 .\.venv\Scripts\python.exe -m unittest -v，无需密钥。直接运行 demo.py 时需自行设置环境变量，参数见 --help。
