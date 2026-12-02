# RunningHub 单次试跑

先在工作站用获准素材生成一轮参考包。此入口会从该轮文件夹上传明确配置的图片，把文本传给工作流，并下载输出节点的 MP4。当前入口在终端。每轮允许显式提交一次，恢复下载不会再提交。

## 准备本地配置

从 RunningHub 网页确认工作流 ID，导出 API 格式 JSON。把下面内容存到批次目录的 runninghub.local.json，并替换字母占位符。节点字段名在 API 导出的 inputs 中查看。三视图、口播节点存在时，按图例增加输入项。若已经确认该工作流需要 Plus，添加 "instanceType": "plus"。

    {
      "host": "www.runninghub.cn",
      "workflowId": "实际工作流ID",
      "outputNode": "最终MP4输出节点ID",
      "inputs": [
        {"nodeId": "宫格图片节点ID", "fieldName": "image", "file": "H3参考包/对标12宫格.jpg"},
        {"nodeId": "提示词节点ID", "fieldName": "实际文本字段名", "textFile": "H3参考包/初版.txt"}
      ]
    }

可用 file 上传批次内的三视图，用 textFile 载入口播文本，或用 value 填入常量。不要把密钥放入配置。

## 在 Mac 运行一次

在项目目录执行 bash，设置批次路径。输入密钥时终端不回显，密钥只保留在当前终端环境。

    bash
    read -r -s -p "RunningHub API key: " RUNNINGHUB_API_KEY
    export RUNNINGHUB_API_KEY
    echo
    batch="/从 Finder 拖进终端的批次目录"
    .venv/bin/python runninghub.py submit "$batch" --config "$batch/runninghub.local.json"

提交可能消耗 RunningHub 额度。成功会保存 RunningHub任务.json，并等待最多约 15 分钟。下次查询已有任务：

    .venv/bin/python runninghub.py resume "$batch"

若提交时网络断开且未保存任务 ID，先到 RunningHub 网页查看已有任务。拿到任务 ID 后执行：

    .venv/bin/python runninghub.py resume "$batch" --config "$batch/runninghub.local.json" --task-id 实际任务ID

输出保存在批次的 03_H3生成视频。用工作站手动导入该 MP4，可和对标对比。自动评价后复测、提示词锁版和口播变量替换尚未接入。

接口参考：https://www.runninghub.cn/runninghub-api-doc-en/doc-8287472

## 从工作站提交
点击顶部 RunningHub，选择含有记录.json 的批次目录。按云端 API 工作流导出的节点填写产品图、12 宫格、提示词和 MP4 输出映射。可以用本机环境变量或在掩码框输入本次密钥。提交一次后，再选同一批次会续查。

在提交窗口也可以点「导入工作流 JSON」。工作站会读取已启用的 H3 T8 连线，自动填入两张参考图、提示词和唯一的 MP4 输出节点。云端工作流 ID 仍取自 RunningHub 中保存后的链接。
