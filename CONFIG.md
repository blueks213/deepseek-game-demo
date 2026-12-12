# 本地配置和投稿适配

复制 config.example.json 为 config.local.json，修改后重启。相对路径从项目根目录解析。工作目录和模板默认在 local/studio。不要把账号、截图或凭据提交到仓库。

|字段|说明|
|---|---|
|capture / obs_port|folder 监听已有录像，obs 使用本机 OBS，默认 4455|
|recordings / work / ffmpeg_bin|输入目录、任务目录、工具目录。工具目录留空时查找 PATH|
|poll_seconds / stable_seconds|每 5 秒检查，文件大小与修改时间稳定 90 秒且 Windows 可独占打开后处理|
|roi / threshold|整张模板和视频共用的归一化左、上、右、下坐标。相似度默认 0.93，两个模板分数太接近就忽略|
|step_seconds / min_seconds|默认每 2 秒采样，拒绝短于 120 秒的候选|
|lead_seconds / tail_seconds|前后各保留 6 秒，出现重叠需人工调整|
|allow_ai / ai_roi|默认关闭。仅在主播授权、明确设置局部区域、提供 DEEPSEEK_API_KEY 后，向官方接口发送低置信截图。不得选含个人信息区域。建议只写入审核记录，不能直接触发投稿|
|platform / approved_destination|目标标识和主播已批准的同一目标。留空或不一致都不发送|
|upload_command|受信任的本机程序及参数数组，必须自行审核。默认空数组|
|auto_upload|默认 false。配置目标后仍须将对应 manifest.json 的 approved 改为 true。开启后会处理所有满足条件的历史任务，务必先隔离输入和工作目录|

## 上传程序协议

每局启动一次进程，工作目录为项目根。标准输入为 UTF-8 JSON，含 destination、idempotency_key 和 item。item 包含 video 和 cover 本地路径，title、description、tags、start、end。成功需退出码 0，标准输出只写 {"ok":true,"remote_id":"平台稿件ID"}。上传程序应按幂等键去重。凭据仅通过本机安全配置读取。

内置 upload_https.py 适用于接受此协议的自有 HTTPS 网关。主播确认网关后设置 STUDIO_UPLOAD_URL 和 STUDIO_UPLOAD_TOKEN，platform 与 approved_destination 填写网关主机名。upload_command 可设为 [".venv/Scripts/python.exe","upload_https.py"]。它 POST multipart/form-data，包含 metadata JSON、video MP4、cover JPEG，发送 Bearer 认证和 Idempotency-Key，要求返回 HTTP 200 或 201 及上述回执。不能把普通平台网页填成上传接口。B 站、抖音等平台的账号授权、分片上传和投稿参数需要专用适配器。

## 故障处理

review 表示待修正，queued 表示已导出等待投稿，sent 只说明接收端已返回成功回执，不保证审核或公开。check_remote 表示已有不确定回执或已发送其他版本。先在平台核对，确认未收到后再备份并移出对应 .receipt 以重新排队。禁止在结果未知时盲目重发。原始路径、大小和修改时间决定任务身份，移动或修改文件可能产生新任务。请保留工作目录。分析中断后会从文件起点重做，已完成的分集导出按版本复用。
