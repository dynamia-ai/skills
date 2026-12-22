---
name: aliyun-cdn-free-cert-renewal
description: 续期单个或多个阿里云 CDN 域名的免费个人测试 SSL 证书（DigiCert 基础版 90 天）：先只读核查公网 TLS 到期、CDN 绑定、阿里云账号与分页后的 CAS 既有实例，必要时经浏览器按 0 元核对申领实例，再用 aliyun CLI 绑定参数、申请签发、白名单核对证书元数据、切换 CDN 证书并在内存中从公网携 SNI 核验，可选按实际到期日规划下次单次续期日程。适用于阿里云 CDN 免费证书到期检查、批量续期、重入恢复、CAS 实例配置排查或续期排期；不适用于付费商用证书、通配符/多域名证书或未使用阿里云 CDN 的源站证书。
---

# 阿里云 CDN 免费证书续期

本技能用于为单个或多个阿里云 CDN 域名续期免费的个人测试 SSL 证书（DigiCert 基础版 90 天）。全程不下载证书私钥，通过阿里云数字证书管理服务（CAS）签发并由 CDN 按数字证书 ID 绑定。

所有命令示例仅使用 `example.com` 保留域名与双引号 shell 变量（如 `"$domain"`、`"$instance_id"`、`"$contact_id"`、`"$cert_id"`）。执行前须为对应变量赋值；关键命令前带有 `: "${var:?set var}"` 判空保护，防止未赋值或被示例值覆盖；不要在 shell 命令中直接填写未加引号的尖括号占位符，以免触发 shell 重定向。

## 前置条件与安全边界

执行前确认本地已安装并配置以下工具：

- `aliyun` CLI，且当前凭据具备 STS、CAS 和 CDN 的所需读写权限（证书接口默认地域为 `cn-hangzhou`）。
- `jq`、`python3` 与 `openssl`，用于白名单提取 CAS 元数据、毫秒级时间戳换算、内存中公网 TLS 校验以及读取可能已过期的旧证书；排查 DNS TXT 记录时可配合 `dig`。
- 需要到控制台申领新免费实例时，具备可用浏览器工具，优先使用 `ego-browser`。

遵守以下操作边界：

- 先完成只读核查，再进入任何写操作。申领实例、提交订单、收银台结算、修改 DNS 记录、申请签发、切换 CDN 绑定、执行回滚及修改日程，均须在明确授权后执行。
- 根据公网真实到期时间和用户授权时机决定是否立即续期，避免重复申领免费实例或过早签发导致 90 天有效期被提前消耗。
- 浏览器遇到账号登录、多因素认证或人机验证时，立即交由用户操作，不尝试绕过认证或验证码。
- 全程只使用 CAS 托管证书，不下载私钥到本地，也不把 TLS 会话原始输出写入磁盘。

## 检查现状，确定从哪一步继续

在发起任何变更前，先只读采集当前账号、公网 TLS 现状、CDN 旧绑定快照和全部 CAS 既有实例，并据此判断每个域名应从哪一步继续。

1. 核对当前 `aliyun` CLI 生效的账号身份，确认目标账号无误：

```sh
aliyun sts GetCallerIdentity
```

2. 为当前目标域名赋值（例如 `domain="docs.example.com"`），并从公网携 SNI 读取真实 TLS 证书的到期时间、主题备用名称（SAN）和序列号（即使旧证书已过期仍可读出）：

```sh
: "${domain:?set domain}"
openssl s_client -servername "$domain" -connect "$domain:443" </dev/null 2>/dev/null \
  | openssl x509 -noout -subject -issuer -dates -ext subjectAltName -serial
```

3. 逐个域名读取当前 CDN SSL 绑定信息，并保存旧绑定快照供核对与受限回滚使用。重点记录 `CertId`、`CertType`、`CertRegion`、`ServerCertificateStatus` 和 `CertExpireTime`：

```sh
: "${domain:?set domain}"
aliyun cdn DescribeDomainCertificateInfo --DomainName "$domain"
```

4. 按 `CurrentPage`、`ShowSize` 和 `TotalCount` 翻页列出当前账号下全部个人测试证书实例（返回结果位于 `InstanceList` 数组中）。若 `page * show_size < TotalCount`，递增 `page` 继续拉取，直到读完所有页：

```sh
page=1
show_size=50
aliyun cas ListInstances \
  --region cn-hangzhou \
  --InstanceType TEST \
  --CurrentPage "$page" \
  --ShowSize "$show_size" \
  | jq '{CurrentPage, ShowSize, TotalCount, InstanceList}'
```

5. 对每个目标域名关联的旧实例、已签发实例、在途 `pending` 实例、已配置本域名的 `inactive` 实例及候选空闲实例，先按列表输出为 `instance_id` 赋值，再调用 `GetInstanceDetail` 查看详情：

```sh
: "${instance_id:?set instance_id}"
aliyun cas GetInstanceDetail --region cn-hangzhou --InstanceId "$instance_id"
```

从旧实例详情中记录每个域名对应的基线参数，包括联系人 ID（`ContactIdList`）、密钥算法（如 `RSA_2048`）和验证方式（如 `DNS`）。按以下状态对每个目标域名归类，并向用户汇报结果后再决定下一步：

- **已生效**：CDN 已绑定有效的新证书且公网校验通过。直接跳过，不重新申请，也不重复切换。
- **已绑定、边缘节点传播中**：CDN 回读已绑定有效的新证书，但公网边缘节点尚未完成下发。直接等待并复验公网 TLS，不申领新实例，也不重复切换。
- **已签发但未部署**：CAS 实例已为 `normal` 且存在覆盖该域名的有效新 `CertificateId`，但尚未绑定到 CDN。跳过申领与签发，核对 `GetCertificateDetail` 后直接进入「切换 CDN 证书与公网核验」。
- **审核中（`pending`）**：等待验证完成并按需排查 TXT，不得重复申领，也不得重新调用 `ApplyCertificate`。
- **已配置本域名但尚未提交的 `inactive` 实例**：实例已绑定当前目标域名但尚未提交签发。核对并补齐实例参数后继续沿用原实例提交签发，不再多领新实例。
- **缺口域名**：不属于以上五类。仅复用已确认归属本次任务的未绑定空闲实例（不要未经确认占用共享账号中其他用途的空闲实例）；剩余缺口按每域名 1 张申领新实例。

## 浏览器申领免费证书实例

如果不存在缺口域名，跳过本节，按各域名状态直接进入对应 CLI 步骤。

1. 优先使用 `ego-browser`。操作浏览器前先读取 `ego-browser` 技能说明，遵循其操作指南。
2. 打开阿里云控制台的「数字证书管理服务 / SSL 证书管理 V2.0」。如果页面要求登录、多因素认证或人机验证，暂停自动化并请用户接手完成。
3. 进入个人测试证书的「购买/订阅实例」入口。
4. 将默认选中的付费 Pro 规格切换为免费的「DigiCert 基础版 90 天」。
5. 购买数量按缺口域名数设定，每个缺口域名对应 1 张实例，避免多领。
6. 确认所有附加服务均已关闭（包括但不限于自动部署、自动托管续费及其他增值项）。
7. 提交订单前核对订单页的应付金额，确认应付金额为 0；非 0 时立即停止。获得用户授权后提交订单。
8. 进入收银台后核对应付金额和实付金额；任一非 0 时立即停止，确认应付金额和实付金额均为 0 且已获结算授权后完成结算。
9. 结算完成后核实订单成功，并执行对账：按 `CurrentPage`、`ShowSize` 和 `TotalCount` 翻页重查 `aliyun cas ListInstances --region cn-hangzhou --InstanceType TEST`，确认新增且归属本次任务的未绑定空闲实例数量与缺口域名数一致，且没有多余实例或异常扣费订单。

## CLI 配置实例并申请签发

按域名逐个配置缺口域名的新实例。始终对照只读核查阶段获取的每域名旧实例基线。

1. 先为当前缺口域名的 `domain`、`instance_id` 和 `contact_id` 赋值，再使用 `UpdateInstance` 绑定域名、CSR 生成方式、密钥算法、验证方式和联系人。以下示例以常见基线 `RSA_2048` 和 `DNS` 为例，执行时按每域名旧实例基线调整：

```sh
: "${domain:?set domain}" "${instance_id:?set instance_id}" "${contact_id:?set contact_id}"
aliyun cas UpdateInstance \
  --region cn-hangzhou \
  --InstanceId "$instance_id" \
  --Domain "$domain" \
  --GenerateCsrMethod online \
  --KeyAlgorithm RSA_2048 \
  --ValidationMethod DNS \
  --ContactIdList.1 "$contact_id"
```

必须使用带序号的参数形式 `--ContactIdList.1 "$contact_id"`（多个联系人依次使用 `.2`、`.3`）。不要以 JSON 数组形式传递 `--ContactIdList`：传入 JSON 数组时接口可能返回成功，但联系人不会写入实例。

2. 回读实例详情，核实所有关键字段均已生效后再申请签发：

```sh
: "${instance_id:?set instance_id}"
aliyun cas GetInstanceDetail --region cn-hangzhou --InstanceId "$instance_id"
```

提交签发前确认以下四项：

- `Domain` 与 `"$domain"` 一致。
- `ContactIdList` 已写入预期联系人 ID。
- `KeyAlgorithm` 与 `ValidationMethod` 与旧实例基线一致。
- 自动托管续费相关开关处于关闭状态。

3. 获得用户授权后，仅对确认无误且不处于 `pending` 或已签发状态的实例调用 `ApplyCertificate`：

```sh
: "${instance_id:?set instance_id}"
aliyun cas ApplyCertificate \
  --region cn-hangzhou \
  --InstanceId "$instance_id"
```

4. 对 `GetInstanceDetail` 执行有界轮询（例如每 20 至 30 秒查询一次，设定明确上限如 10 至 15 分钟），观察签发状态变化：

- 域名解析托管在同一阿里云账号且满足自动验证条件时，系统会自动完成 DNS 验证。
- 实例状态为 `pending` 期间，不要重复调用 `ApplyCertificate`。
- 超过预期等待时间仍停留在 `pending` 时，从 `GetInstanceDetail` 读取验证主机名并赋值给 `validation_host`，运行 `dig TXT "$validation_host"` 核查公网 TXT 记录是否已创建且值匹配。如需新增或修改 DNS 记录（例如外部 DNS 解析或自动验证未生效），须在用户明确授权后操作，或将记录主机名与值交给用户添加。
- 达到轮询上限仍未签发时，停止轮询并向用户报告当前状态与 DNS 核查结果，不要无限等待。

5. 实例状态变为 `normal` 且签发成功后，从 `GetInstanceDetail` 提取数字 `CertificateId`（不要误用 `InstanceId`）和毫秒级 Unix 时间戳 `CertificateNotAfter`（核对有效期和排期均以此为准，不使用实例到期时间），分别赋值给 `cert_id` 和 `cert_not_after_ms`，再用 `jq` 白名单提取证书元数据并换算本地到期时间：

```sh
: "${cert_id:?set cert_id}" "${cert_not_after_ms:?set cert_not_after_ms}"
aliyun cas GetCertificateDetail --region cn-hangzhou --CertificateId "$cert_id" \
  | jq '{SubjectAlternativeNames, Serial, NotAfter}'
python3 -c 'import datetime, sys; ts = int(sys.argv[1]) / 1000; print(datetime.datetime.fromtimestamp(ts, datetime.timezone.utc).astimezone().isoformat())' "$cert_not_after_ms"
```

切换 CDN 前确认 `SubjectAlternativeNames` 覆盖 `"$domain"`，并记录规范化后的 `Serial`（转为小写，去除空白、冒号及 `0x` 前缀，并去掉前导 `0`）与 `NotAfter`，供公网校验比对。

## 切换 CDN 证书与公网核验

确认已保存目标域名的旧 CDN 绑定快照、已完成上述 `GetCertificateDetail` 白名单核对并取得切换授权后，逐个域名执行绑定与验证。以下步骤复用当前循环中的 `"$domain"` 与 `"$cert_id"`，不要在此处重置 `domain`。

1. 使用 CAS 证书数字 ID 绑定到目标 CDN 域名：

```sh
: "${domain:?set domain}" "${cert_id:?set cert_id}"
aliyun cdn SetCdnDomainSSLCertificate \
  --DomainName "$domain" \
  --SSLProtocol on \
  --CertType cas \
  --CertRegion cn-hangzhou \
  --CertId "$cert_id"
```

2. 回读 CDN 证书配置，确认 `ServerCertificateStatus` 为 `on`、`CertId` 已更新为 `"$cert_id"`，且到期时间与新证书一致：

```sh
: "${domain:?set domain}"
aliyun cdn DescribeDomainCertificateInfo --DomainName "$domain"
```

3. 使用 Python `ssl.create_default_context()` 携 `server_hostname` 在内存中从公网发起 TLS 校验，不将 TLS 会话内容写入磁盘。CDN 全网下发可能需要短暂时间；如首次探测仍返回旧证书，做有界重试：

```sh
: "${domain:?set domain}"
python3 - "$domain" <<'PY'
import json, re, socket, ssl, sys
host = sys.argv[1]
ctx = ssl.create_default_context()
with socket.create_connection((host, 443), timeout=10) as raw:
    with ctx.wrap_socket(raw, server_hostname=host) as tls:
        cert = tls.getpeercert()
san = [v for k, v in cert.get("subjectAltName", ()) if k == "DNS"]
serial = re.sub(r"^0x", "", re.sub(r"[\s:]", "", cert["serialNumber"]).lower()).lstrip("0") or "0"
print(json.dumps({"san": san, "serial": serial, "notBefore": cert["notBefore"], "notAfter": cert["notAfter"]}, ensure_ascii=False))
PY
```

该命令在信任链无效、证书过期或域名不匹配时返回非零退出状态。逐项确认以下四点全部通过，方可标记该域名续期完成：

- 命令退出码为 0（信任链与主机名校验均通过）。
- `san` 包含 `"$domain"`，且与 `GetCertificateDetail` 的 `SubjectAlternativeNames` 一致。
- 规范化后的 `serial` 与切换前不同，且与 `GetCertificateDetail` 的规范化 `Serial` 一致。
- `notAfter` 与 `GetCertificateDetail` 的 `NotAfter` 及 CAS `CertificateNotAfter` 一致。

## 部分失败与回滚

批量处理多个域名时，按域名独立跟踪状态，不因单个域名失败而误改动已完成验证的健康域名。

- **签发前或签发中失败**：保留已领实例和已查到的 TXT 信息，停止该域名的 CDN 切换，报告具体域名、阶段、接口返回和已观察状态。
- **CDN 切换失败或公网核验异常**（如脚本非零退出、SAN 不匹配、规范化 `serial` 未更新）：立即停止继续处理受影响域名，向用户报告现象、旧绑定快照与新绑定返回。
- **授权回滚**：仅当旧绑定快照中包含仍处于有效期内、且 SAN 覆盖 `"$domain"` 的旧 CAS 证书数字 ID 时，才允许在用户明确授权后按旧数字 `--CertId` 调用 `aliyun cdn SetCdnDomainSSLCertificate` 回滚；不得仅凭证书名称（`--CertName`）回滚，也不得回滚到已过期或不覆盖目标域名的证书。回滚后再次执行公网 TLS 校验确认恢复。若不存在可用的旧 CAS 证书数字 ID，立即停止并请用户提供替代的有效证书。回滚期间不自动删除实例或吊销证书。

## 安排下次续期日程

仅当用户明确要求安排或更新下次续期日程时执行本节。

1. 以所有已完成域名的实际证书到期时间（`CertificateNotAfter`，换算为本地时区）中最早的一个为基准，不使用实例到期时间，也不按执行当天加 90 天估算。
2. 结合用户本地时区和可处理工作日选定目标日期：
   - 避开周末及适用地区的法定节假日。
   - 安排在证书到期前尽量靠后的工作日，既留出处理 DNS 验证、人工登录和异常重试的安全缓冲，又避免过早续期浪费 90 天有效期。
3. 向用户确认拟定日期与调整范围。获得授权后，仅调整下一次单次日程的时间，保留原有提醒设置和事件描述；如需更新描述中的到期时间或域名清单，先说明变更内容。

## 交付汇报

完成后按域名汇总以下信息，并如实说明未完成的检查项：

- 实际执行的只读核查、实例申领与翻页对账结果。
- 每个域名的 `InstanceId`、新旧 `CertificateId`、规范化 `Serial` 与实际 `CertificateNotAfter`（注明时区）。
- CDN 回读结果与内存中公网携 SNI 验证结果（退出码、信任链、SAN、规范化序列号、有效期）。
- 存在部分失败或回滚时的受影响域名、当前状态与后续建议。
- 如已授权调整日程，列出新的单次日程日期、时区及保留项。
