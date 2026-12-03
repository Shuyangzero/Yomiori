# 桌面候选与正式发布

筹备时运行 `python scripts/maintenance_queue.py notes <上个发布标签> <候选分支>`，读取这两个提交之间已经登记的合并说明。结合候选上直接提交的改动和采纳的贡献整理 CHANGELOG，内部维护项留在交接记录。

1. 发布 PR 在 main 对齐 package.json、pyproject.toml、yomiori/__init__.py、锁文件和 CHANGELOG。确认目标 SHA 经过 PR 检查。
2. 在 main 上运行 Build desktop releases（不用填任何输入）。三平台 job 原生打包并冒烟 frozen backend，每份 Actions 产物包含安装包、更新索引、相应 blockmap 及 candidate.json。
3. 三个平台都打包成功后，同一 run 的 `Publish the release` 自动核对提交、版本、文件摘要和更新索引（`scripts/release_candidate.py verify`），然后建 tag `v<版本>`（指向这次构建的提交），把安装包和更新清单上传到公开的 GitHub Release，说明取 CHANGELOG 里这个版本那一节。任一平台失败就不发布。
4. 同一版本再运行一次，会删掉旧的同名 Release 和 tag，换成这次的提交和安装包。已安装的桌面版只在版本号变大时才会收到更新，所以要推送给用户就先改版本号再构建。
5. 查看正式 Release 的安装包和更新清单，按实际版本回访 issue。配置 main 必过项时选择 CI 最终 job `Yomiori acceptance`；先在真实 PR 验证通过和失败两种结果。
