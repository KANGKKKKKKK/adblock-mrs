# adblock-mrs

[![Daily sync](https://github.com/KANGKKKKKKK/adblock-mrs/actions/workflows/sync.yml/badge.svg)](https://github.com/KANGKKKKKKK/adblock-mrs/actions/workflows/sync.yml)

将 [HaGeZi PRO mini](https://github.com/hagezi/dns-blocklists) 的官方 `wildcard/pro.mini-onlydomains.txt` 转为 mihomo `behavior: domain` / `format: mrs`，每日同步。**不是 HaGeZi 官方 MRS 服务，也不声称规则原创。** 不 fork 或同步整个规则库，不混入其他列表。

## 订阅

```text
https://raw.githubusercontent.com/KANGKKKKKKK/adblock-mrs/dist/hagezi-pro-mini.mrs
```

```yaml
rule-providers:
  hagezi-pro-mini:
    type: http
    behavior: domain
    format: mrs
    path: ./rule_provider/hagezi-pro-mini.mrs
    url: https://raw.githubusercontent.com/KANGKKKKKKK/adblock-mrs/dist/hagezi-pro-mini.mrs
    interval: 86400
```

需要自行引用到合适的 RULE-SET 策略；示例不会自动修改其他规则、DNS 或代理选择。请先验证设备所在网络能下载该 URL；GitHub/raw 在部分网络不可达，不能用本地缓存命中代替下载成功的证明。

PRO mini 沿用 Pro 的拦截取舍，只是裁剪长尾/体积；条目更少不等于误伤更少。MRS 节省文件体积，不等于已经测得等比例 CPU、内存或电量收益。遇到误拦请按上游流程报告。

## 发布与审计

- 每日 **08:23 UTC / Asia/Shanghai 16:23（UTC+8）**，以及手动 `workflow_dispatch`。GitHub cron 可能延迟；公开仓库长期无活动时 GitHub 可能停用定时任务，请监测 Actions。默认分支必须保持 `main`。
- 每次先解析上游 `main` 为完整 commit；规则与许可证均从该固定 commit 获取，禁止混用滚动文件。
- 严格验证 UTF-8、域名语法、重复项、头部声明数量与非空；不静默跳过坏行。
- 每个裸域转成 `+.domain`，保留**根域 + 所有子域**，不是误转成仅精确域。
- 使用锁定的官方 mihomo v1.19.34，下载前后的来源和 SHA-256 在 `converter.lock.json`。校验失败不执行；升级需要人工 PR/commit 更新锁定值并重新审查。
- 完整执行 **text → MRS → text**，独立检查每条回转语法并做全量集合相等与数量核验。
- 只有全部成功后，独立最小写权限 job 原子推进 `dist` Git 分支。下载/转换/验证失败不会触碰上一版。非 force push 与旧 dist commit 守卫防并发覆盖。
- 规则语义集合、MRS 和许可证均未变化时，不新建 dist commit、不发布；仅上游时间注释变化也不会无意义发布。此时 metadata 保持上次真正发布的来源，而本次检查记录留在 Actions。

[`dist`](https://github.com/KANGKKKKKKK/adblock-mrs/tree/dist) 包含：

| 文件 | 用途 |
| --- | --- |
| `hagezi-pro-mini.mrs` | 实际订阅产物 |
| `hagezi-pro-mini.txt` | 完整 `+.domain` 转换输入，可重建 |
| `source.txt` | 未改写的官方源，保留原注释/归属 |
| `metadata.json` | 上游/构建 commit、CI 链接、版本、完整文件哈希、数量、增减摘要、人工审批记录 |
| `SHA256SUMS` | 所有其他发布文件的 SHA-256 |
| `LICENSE`, `NOTICE`, `README.md` | 许可证、归属和说明 |

对同一版多文件审计，应使用 metadata 对应的 **dist commit URL**，而不是跨版本混读可变 `dist` 分支的 raw 文件。哈希是完整性校验，不等于独立代码签名或可复现构建证明。

## 数量/变动异常：必须人工确认

`policy.json` 当前设置：绝对数量 **50,000–300,000**；相对上一发布版（首次则相对审过的固定 bootstrap）数量变动 **>10%** 或增删总数 **>20%** 时停止。相同数量的大规模换表也会触发；禁止“失败就自动放宽”。格式、空表、重复、许可证变化、哈希及回转失败永远不能靠手动参数跳过。

1. 查看失败日志的 `LARGE_CHANGE_REVIEW`，记录 `upstream_commit`、`source_sha256`、`delta_sha256`、count、增删数量。前20条仅是预览，**不够完成审查**。
2. 在该固定上游 commit 检查原文件及完整上游 diff，下载当前 dist commit 的 `source.txt`。用本仓库 `parse_source` 严格解析两者，并用 `delta_info` 复算完整差集摘要。`delta_sha256` 是按字典序排序的完整 `added`/`removed` 域名数组、`sort_keys=True,separators=(',', ':')` JSON 的 SHA-256。首次对比 `policy.json` 的 bootstrap。
3. 确认原因合理后，在 Actions → Sync HaGeZi PRO mini → Run workflow，选择 `main`，填写：
   - `upstream_commit`：已审查的完整40位 commit；
   - `reviewed_source_sha256`：已审查源的 SHA-256；
   - `reviewed_delta_sha256`：已审查完整差集的 SHA-256；
   - `reviewed_count`：已审查的实际数量；
   - `review_reason`：20–500字符的公开依据，**不要包含任何私密信息**。
4. 五项均须精确匹配本次计算；如果期间 dist 变化，差集守卫会要求重新审查。审批随产物公开记录。普通 cron 永远不能批准异常。
5. 绝对数量界限或许可证改变需要先人工修改受审查的源代码/策略，不能靠 dispatch 绕过。原版在所有失败期间继续保留。

手动运行但不填写这些字段只是普通同步，不是大变动豁免。

## 供应链与权限

见 [SECURITY.md](SECURITY.md)。Python 标准库，无 pip/npm 安装；Actions 依赖全 SHA 固定。构建 job 只有 `contents: read`，不注入 PAT/部署密钥；发布 job 只有 `contents: write`，只处理白名单数据，不运行下载的二进制；checkout 均不持久化认证。GitHub_TOKEN 只在发布 push 时以临时配置提供，工作流不需要仓库 Secrets。

本仓库不包含任何设备配置、订阅凭据、API secret、设备路径或个人运行日志。只同步公开规则和可复现流水线。

## 许可证与来源

规则来自 **HaGeZi 与上游贡献者**，原许可证 GPL v3 原文随主分支及 dist 分发；详情见 [LICENSE](LICENSE) 和 [NOTICE](NOTICE)。流水线代码 GPL-3.0-only。原始及转换后可编辑文本都随 MRS 提供。转换器是 MetaCubeX/mihomo，源码和许可链接已锁定，不在 dist 中重新分发其可执行文件。无可用性、兼容性或误伤保证。

## 本地开发

Linux Python 3 标准库：

```sh
python3 -m unittest discover -s tests -v
python3 scripts/sync.py --output /tmp/adblock-mrs-new-output
```

输出路径必须不存在。支持 Linux amd64/arm64；输出仅本地生成，不执行发布。远端仓库必须已经存在。不要将本地私密文件放入本工作树。
