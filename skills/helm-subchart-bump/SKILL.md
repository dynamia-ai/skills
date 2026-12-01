---
name: helm-subchart-bump
description: 升级父 Helm chart 内置（vendored）子 chart 的版本，并同步 Chart.lock、charts/*.tgz、README 依赖表等记录。适用于把 hami-resource-pool-manager、hami-metering 这类子 chart 升级、Chart.lock 与 Chart.yaml 不同步等问题；只改 chart 内容不涉及子 chart 版本时不要触发。
---

# 升级内置子 chart 并同步依赖记录

父 chart 用 `dependencies:` 声明子 chart，并把子 chart 的 tgz 一并提交到 `charts/<parent>/charts/`。升级一个子 chart，需要同时改四处：`Chart.yaml` 的版本、`Chart.lock`、内置 tgz、以及由 helm-docs 生成的 README 依赖表。只改 `Chart.yaml` 会在 `helm dependency build` 时报 lock 与依赖不同步。

先确认新版本真实存在，并记下当前版本：

```bash
helm show chart oci://ghcr.io/dynamia-ai/charts/<subchart> --version <new>
grep -A2 '<subchart>' charts/<parent>/Chart.lock
```

这个流程只改依赖记录：`Chart.yaml` 的版本、`Chart.lock`、内置 tgz 和 README 依赖表。

## 改 Chart.yaml

只改目标子 chart 的版本，不要顺手动其他依赖的约束：

```yaml
  - name: hami-resource-pool-manager
    alias: resourcePoolManager
    version: "0.0.10"
    repository: "oci://ghcr.io/dynamia-ai/charts"
```

## 重新生成 lock

```bash
helm dependency update charts/<parent>
cat charts/<parent>/Chart.lock
helm dependency build charts/<parent>   # 用 lock 校验约束与 digest
```

`helm dependency update` 会把所有依赖按约束重新解析，并删除过期的 tgz。对着 `git status` 确认：只多了新版本 tgz、少了旧版本 tgz，其他子 chart 的 tgz 字节不变。若有额外变化，说明有其他依赖被重新解析，先确认这是你要的结果再继续。

## 同步 README

README 的 `## Requirements` 表由 helm-docs 生成。本机没装 helm-docs 时按现有格式手改，并在 PR 里说明 CI 会复核；装了就跑仓库定义的文档生成 target（例如 `make update-chart-docs`），不要把生成的无关改动混进提交。

## 验证

`helm dependency update` 通过只说明依赖解析成功，不代表这个版本能装到现有集群。跑仓库既有的 chart 校验（`make verify-helm-chart` 或等价 target；先看 Makefile，不要自己拼命令），确认 lint、各 profile 渲染和子 chart 契约测试都通过，再提交。

## 提交

分支名用 conventional-commit 风格，提交信息写清子 chart、旧版本、新版本；PR 里说明改了哪些依赖记录，以及如果做过依赖约束处理，为什么这么做。
