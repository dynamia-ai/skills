# 同事安装与手动运行

## 每位同事的准备

- 安装 Codex 及本技能。仓库合并后在要使用的项目运行 `npx skills add dynamia-ai/skills --skill hami-weekly-handover`；可加 `-g` 安装到个人全局。PR 未合并时先检出 PR 分支，在本地使用 `npx skills add . --skill hami-weekly-handover`，或将该技能目录链接到自己的 Codex skills 目录。不要覆盖已有同名技能。
- Python 3.10+、GitHub CLI `gh`。本人自行完成 `gh auth login --hostname github.com` 并验证 `gh auth status --hostname github.com`；只需本人有权访问的公开 GitHub 读取能力，不申请写仓库权限。现有更广权限不改变本技能只读采集范围。
- 本人的飞书账号及已授权文档工具。使用 lark-cli 时另装适配该 CLI 的 wiki/doc 技能，确认本人能读指定 space/父节点及历史稿；正式交付时需创建/编辑/上传附件权限。命令语法以本机工具帮助为准，不共享登录文件，不把 token 写入 prompt。
- 能够读取社区公共来源的搜索/浏览工具；对需登录的来源仅使用本人会话。不要求同事获取他人的账号。
- 海报：`curl`、ImageMagick 的 `magick`、librsvg 的 `rsvg-convert`，以及可用中文字体（如 Noto Sans CJK 或 PingFang SC）。先检查 `--version`。海报头像从 GitHub 公共 URL 下载，不上传任何数据。
- 将 `SKILL_DIR` 设置为安装目录的绝对路径；`RUN_DIR` 设置为仓库外的新目录，例如自己的临时工作目录。脚本不读取 `.env`，不绑定个人路径，不携带任何密钥。
- 可选覆盖父节点时，提供 `FEISHU_SPACE_ID` 与 `FEISHU_PARENT_NODE`。Codex 按这两个变量定位并验证父节点；采集脚本本身不访问飞书。

## 一段可复制的中文 Codex 提示词

将日期换成要交付的周五。默认只预览；确认材料后，把“只做本地预览”改为“将核对后的报告安全写入指定飞书父节点”。

```text
请使用 $hami-weekly-handover，制作截止 2026-12-18 的 HAMi 中文周报，只做本地预览，不写飞书、不发消息。
在当前机器执行，使用我本人已有的合法授权。按技能默认的“HAMi 社区周报原始草稿”父节点只读检查本期与上期；如我设置 FEISHU_SPACE_ID 和 FEISHU_PARENT_NODE 则使用该配置。
先整理社区会议、活动、视频、社交媒体及里程碑，列来源链接、读取结果和可具体回答的待补材料；再整理 Project-HAMi 公开 GitHub 管理报告、双语海报和源数据附件。
日期使用技能固定窗口，特别处理首次交接 2026-12-11 15:00 至 2026-12-18 12:00，标注不可直接环比。窗口尚未结束就停止正式采集，仅给窗口预览与准备清单。
运行产物放在仓库外的新目录。失败数据不能填零，重跑保留人工编辑；不能唯一匹配文档或缺少安全更新能力时停止写入并给本地增量稿。最后列出文件位置、实际完成的验证、未验证项目及下一步材料。
```

## 验证与只读试运行

```sh
python3 -m unittest discover -s "$SKILL_DIR/tests" -v
python3 "$SKILL_DIR/scripts/window.py" --end 2026-12-18
# 离线合成数据演练，目录必须不存在，不使用 GitHub/飞书或真实用户数据
python3 "$SKILL_DIR/tests/offline_demo.py" --out "$RUN_DIR/offline-demo"
# 已结束日期的公开 GitHub 只读采集，通常需要数分钟
python3 "$SKILL_DIR/scripts/collect.py" --end 2026-12-11 --out "$RUN_DIR/read-only-collection"
python3 "$SKILL_DIR/scripts/preview.py" --activity "$RUN_DIR/read-only-collection/activity.json" --out "$RUN_DIR/read-only-preview"
```

离线演练生成合成 JSON、digest、本地报告预览、海报 spec 和中英 SVG；存在 rsvg-convert 时再生成 PNG。它证明本地数据链路可工作，不证明 GitHub API、社区来源、真实头像、飞书权限或写入可用。演练产物显式标记 SYNTHETIC，不得交付为真实周报。

## 重跑与补跑

始终显式传 `--end YYYY-MM-DD`，使用新的 RUN_DIR；与执行日期无关。正常补跑如 `--end 2026-12-25`，首次过渡补跑仍为 `--end 2026-12-18`，无需手工改起点。2026-12-11 的中午窗口只作历史口径试验，不能拿它替换已有 15:00 旧报告。

同一截止日期只写同一份唯一文档。读取旧稿及本地快照，列出按 URL/ID 去重后的新增和更正；人工修改优先保留。若无法原子校验版本或没有上次可信快照，交付本地增量供人工合入。保持本地源数据和时间戳，解释因评论删除、仓库变化造成的重跑差异。不要把试运行产生的空社区占位稿直接写入飞书。

## 隐私和发布边界

提交到代码库的只有技能、可移植脚本和明确合成的测试。运行目录、真实原始数据、机器人记忆、认证、通知路径和历史文档内容均不得提交。默认父节点和公开来源 URL 是可配置定位信息，不是凭据；个人运行产物可能包含内部纪要，需由本人妥善保存。验证期间无飞书写入或消息，正式调用也不触发定时任务或其他通知集成。
