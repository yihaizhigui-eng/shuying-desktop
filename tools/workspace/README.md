# 六个开源项目拉取工具

**直接打开 Start.cmd 即可选项目。** 默认只预览，不会改动已有工程。本工具只包含六个公开项目。可独立下载整个 workspace 目录，所有文件放在一起。

## 最简单的操作

1. 安装 [Git for Windows](https://git-scm.com/downloads/win)。建议 Git 2.39 或更高版本。使用 Windows PowerShell 5.1 或 PowerShell 7。
2. 解压到本机文件夹，双击 `Start.cmd`。直接按回车只看清单。命令行方式请在工具所在文件夹打开 PowerShell。
3. 选 2，再选项目编号或范围。输入 P 拉全部六个，输入编号只拉一个。 输入存放项目的完整路径，例如 `D:\Projects`。每个项目会落在自己的同名子文件夹里。
4. 需要更新时选 3。先自行保存工作。保存版本单选 5，恢复选 6，按版本单核对选 7。恢复建议用新的空目录。
5. 紧跟每项的结果。全部通过时进程退出码为 0。某项失败会显示原因，能继续的其他项目照常处理，整批返回非零。若 Windows 阻止脚本，先检查文件来源和本机执行策略，不降低全机策略。也可以按各项目 README 单独用 Git。

## 命令行

**先预览。** 不访问网络，不创建项目目录。

```powershell
.\Get-Projects.ps1 -Action Plan -Scope Public
```

**拉取单个项目或六个公开项目。** 在工具目录执行，目标路径可自行改。

```powershell
.\Get-Projects.ps1 -Action Clone -Project shuying-desktop -Destination "D:\Projects"
.\Get-Projects.ps1 -Action Clone -Scope Public -Destination "D:\Projects"
```


**更新和检查。** Sync 会补齐缺少的仓库，仅将干净的 main 快进到所查的远端版本。Verify 不带版本单时核对远端 main，需要联网。

```powershell
.\Get-Projects.ps1 -Action Sync -Scope Public -Destination "D:\Projects"
.\Get-Projects.ps1 -Action Verify -Scope Public -Destination "D:\Projects"
```

**按某一天的版本恢复。** 首先将全部选定项目更新到预期的远端 main，再执行 Freeze。版本单要放到项目目录之外，下面使用的 D 盘及父目录须已存在。每次另取一个新文件名。

```powershell
.\Get-Projects.ps1 -Action Freeze -Scope Public -Destination "D:\Projects" -LockFile "D:\versions-01.json"
.\Get-Projects.ps1 -Action Restore -Scope Public -Destination "D:\Restored" -LockFile "D:\versions-01.json"
.\Get-Projects.ps1 -Action Verify -Scope Public -Destination "D:\Restored" -LockFile "D:\versions-01.json"
```

新副本按清单中的提交号检出，通常处于分离 HEAD 状态。核对后，从这个版本继续开发可在仓库内执行 `git switch -c work/from-snapshot`。已有同版本目录保持原样。版本单仅记录提交号，需保留包含这些提交的分支、发布标签或独立 Git 备份。没有提交对象时，清单无法凭空恢复内容。

## 工具会保护哪些内容

- Clone 只补缺。已有同名但来源不一致、不是普通仓库、工作区有变动或版本不同都不会覆盖。SSH 地址、改名后的 origin 和 Git 工作树也会被保守地跳过。
- Sync 不自动合并分叉，不重置、暂存或删除文件，不切换正在开发的分支。遇到本地提交、未跟踪文件、正在进行的 Git 操作、可能被快进覆盖的忽略文件时会报错。先在独立目录保存工作。
- Verify 检查 Git 对象连通性、清单地址、提交号、README 和可识别的子模块、LFS 指针状态。带版本单时按清单核对本机。它不能验证安装包、运行依赖、模型、工作流、数据库或软件功能。
- Freeze 仅在所选仓库全部通过时创建全新的 JSON 文件。不会覆盖旧版本单。Restore 只为缺少的项目拉取新副本。已有不同版本时会提示改用空目录。
- 若远端未发布、无权限或网络不通，请先确认仓库状态。若克隆中断留下目录，先检查其中内容，再换空目录重试。不会自动清理残留。
- 如有子模块，先核对 `.gitmodules` 的来源，再按项目说明初始化。使用 Git LFS 时，安装后在相应仓库执行 `git lfs pull`，再核对。不要把用户资料或密钥放在项目目录中。

## 项目清单

| 编号 | 项目 | 仓库 | 范围 |
|---|---|---|---|
| 1 | 述影 AI 桌面版 | shuying-desktop | 开源 |
| 2 | 述影漫界 | shuying-manjie-studio | 开源 |
| 3 | 述影 AI 网页端 | shuying-web | 开源 |
| 4 | 述影新 UI 2 | shuying-ui-lab | 开源 |
| 5 | 龟龟 TTS | guigui-tts | 开源 |
| 6 | GuiguiMotion | guigui-motion | 开源 |

命令行可用 `-Project 仓库名` 精确选择一个项目，或用 `-Scope Public` 或 `-Scope All` 指定范围。未指定动作时只预览。默认范围为公开项目。无 `-Destination` 时使用当前目录下的 Projects。

`projects.json` 只包含项目名称、可见性、分支与账号。不要写入个人路径或任何凭据。新项目上线、改名或更换默认分支后需同步更新清单、脚本校验和 README。
