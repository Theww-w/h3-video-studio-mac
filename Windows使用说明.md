# Windows安装与使用

这是同一套源码的Windows启动入口，不含Python或FFmpeg安装包。

1. 把完整仓库解压到D盘可写目录，例如 `D:\CodexProjects\H3Studio`。
2. 安装Windows版Python 3.12，保留Python Launcher与Tcl/Tk组件。已有项目自带 `runtime\python.exe` 的用户可继续使用原运行环境。
3. 准备FFmpeg：将 `ffmpeg.exe` 和 `ffprobe.exe` 放入项目的 `runtime` 文件夹，或确保二者已在PATH。只使用你信任的FFmpeg发行来源。
4. 双击 `setup.cmd` 安装本地Python依赖。依赖写入项目 `.venv`，临时文件写入项目 `work`，pip缓存写入 `D:\CodexData\cache\pip`。脚本不会修改系统安全设置或自动安装Python。
5. 双击 `start.cmd`，按“小白快速开始.md”使用。

Mac仍用原来的 `setup.command`、`start.command` 和应用打包入口，不运行Windows脚本。

升级前保留本机配置、产品方案、素材和任务记录。本分支没有附带任何个人API密钥、产品照片或生成视频。Windows连接中心输入的密钥只在本次运行使用；也可自行在本机配置 `DEEPSEEK_API_KEY`、`RUNNINGHUB_API_KEY`、`DOUBAO_API_KEY` 环境变量。

本分支与Mac本机另行开发的豆包客户端控制尚未合并。请先在Mac将已跑通代码保存到独立分支，不要用本分支整目录覆盖Mac项目。
