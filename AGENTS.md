# GIS 制图 Skill 维护约定

此目录是本机安装的 `gis-scientific-mapping` Skill。用户要求修改此 Skill 时，把经过验证的本次修改同步到仓库已配置的 GitHub `origin/main`。

1. 修改前核对 `git status --short --branch` 与 `git remote -v`。已有未提交内容按实际归属保留。
2. 完成修改后运行相关验证，检查暂存差异，只提交本次涉及的 Skill 文件。示例成果应来自随包的合成示例数据。
3. 提交并运行 `git push origin main`。用 `git ls-remote origin refs/heads/main` 确认远端提交与本次本机提交一致。遇到远端分歧时先查看差异并正常整合，避免强制推送。
4. 在回复中给出 GitHub 提交链接。如果同步受阻，说明已完成的本机修改及具体阻塞。用户明确要求仅修改本机时，遵循当次要求。
