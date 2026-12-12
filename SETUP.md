# 主播端部署

Windows 10/11，推荐 Python 3.11 x64。先用 py -0p 和实际版本命令确认解释器存在。安装可信来源的 FFmpeg 与 FFprobe，使用同一发行包。可以单独指定 bin 目录，无需改系统 PATH。

~~~powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (!(Test-Path config.local.json)) { Copy-Item config.example.json config.local.json }
~~~

在 config.local.json 中设置 ffmpeg_bin 和 recordings。工作目录要与原片隔离，路径建议用正斜杠。首次先选空目录，watch 会处理该目录已有的所有受支持文件。

~~~powershell
.\studio.bat doctor
$env:TEST_FFMPEG_BIN = "D:\Tools\ffmpeg\bin"
.\.venv\Scripts\python.exe -m unittest -v
~~~

按本机路径修改测试环境变量。没有 FFmpeg 时媒体联测会跳过。自动化测试使用合成媒体、模拟 OBS、模拟 AI 及模拟上传，无需账号。

## 选择录制方式

- 默认 folder。由直播软件开启本地同步录制，程序只监听目录。原片最好一场一个 MKV 或 MP4，跨文件对局暂不拼接。输出与输入不能混放。
- 可选 obs。先执行 .\.venv\Scripts\python.exe -m pip install -r requirements-obs.txt。在 OBS 启用带密码的本地 WebSocket，确认录制路径匹配并保持 OBS 已打开。通过本机环境变量 OBS_PASSWORD 提供密码，设置 capture 为 obs。只使用一种同步控制方式。程序按轮询观察推流，发现推流时启动录制，连续三次未推流会尝试停止它启动的录制。重启或无法确认归属时留给主播停录。手动停止录制后若仍在推流，下次轮询会重新开始。请先在非正式场次验证。

## 校准分集

从同一布局的完整画面截取两张 PNG，分别对应进入对局和结束结算。放入工作目录 templates/start.png、templates/end.png。选择两个状态有明显区别且不受弹幕、人脸、动画影响的固定区域作为 roi。默认每两秒抽样，标记应连续出现两次。提示画面过短就缩短采样间隔。素材尺寸和界面变化后重新校准。

~~~powershell
.\studio.bat process "D:\Recordings\sample.mkv"
.\studio.bat status
~~~

查看工作目录内每个任务的 review.json。matches 以秒为单位，例如 [[15, 925], [980, 1800]]。检查每局是否完整，修正后设置 confirmed 为 true，再运行同一 process 命令。缺模板也可用此方式手填。已有计划会优先复用，重新分析请将旧 review.json 另存后移出任务目录。旧导出会保留。分段边界受关键帧限制，要逐局试播。不能直接把合成测试结果视为主播实际游戏的识别准确率。

## 常驻运行

确认样本后运行 .\studio.bat watch，保持终端开启。Ctrl+C 停止监听，正在处理的任务可能需要等待。重新运行会检查已有工作目录。不要同时用两个工作目录处理同一批投稿。未经授权保持上传关闭。
