# v0.11-lab · 集群准入手动配置

[控制端签名和准入服务](https://github.com/1056604657/cicd-1122/blob/main/manuals/admission.md) · [联调手册](bridge.md) · [注册生成器](../code/tools/registration.py) · [RBAC 示例](../code/bootstrap/cloud-a/admission/rbac.yaml)

**只使用空白、专用的模拟 PRD 集群和 project-a-prd 命名空间。** 需要支持 admissionregistration.k8s.io/v1 和 matchConditions 的 Kubernetes 1.30+。先向云厂商确认控制面可通过内网解析和访问准入地址，核实系统控制器实际身份。没有合适的测试环境时只做本地生成和审阅。勿在真实项目命名空间操作。

## 1. 逐项准备

1. 保持发布调度停止。验证当前 kubectl 上下文和集群唯一标识，预建 project-a-prd、argocd 和 delivery-system 命名空间。管理集群与业务集群分开时，下面的操作全部在模拟 PRD **业务集群**完成。启用 Pod Security 的 restricted 约束，预先核实没有其他可写入或注入工作负载的服务。
2. 独立登记 Argo CD 受限集群凭据，限定单个命名空间。样例在目标集群的 argocd 命名空间使用 project-a-prd-sync。另建 delivery-system 下 pilot-controller-read 服务账号，按[联调要求](bridge.md)只读业务范围，其额外的集群权限只允许 get 指定准入注册。采用短期凭据，令 Argo CD 使用实际同步身份。RBAC 授权会叠加，应移除旧的高权限绑定，特别是默认集群管理员凭据。
3. 由内部 CA 为准入网关签发 TLS 证书。SAN 需匹配内网域名。配置网关允许 API Server 来源，证书链必须受信。将单个专用 CA 公钥证书 PEM 和内网 URL 交给安装人员。不要传私钥。CA 文件原始字节的摘要须与控制端配置相同。
4. 按控制端手册启动准入进程。确保服务和状态库已可用。初次没有活动授权时，任何应用写入应被拒绝。确认 API Server 访问路径、审计和运维恢复入口独立于受管命名空间。

## 2. 生成并审核

在配套 GitOps 代码的 code/ 下执行。Python、PyYAML 和 OpenSSL 均从内网准备。复制到私有目录的文件不要回传公共仓库。GATE_URL 填写实际内网 HTTPS URL，必须以 /validate 结尾。下列步骤只生成本地文件。

```bash
set -eu
: "${GATE_URL:?请先填入内部 HTTPS 地址}"
umask 077
PRIVATE_DIR=$(mktemp -d)
sha256sum /etc/delivery/admission-ca.pem
python3 tools/registration.py --url "$GATE_URL" \
  --ca /etc/delivery/admission-ca.pem > "$PRIVATE_DIR/project-a-prd-gate.json"
```

手动检查以下内容。也可逐字段建立同样的注册，控制器会比对实际配置，任何差异都要先复核。

| 检查项 | 标准 |
|---|---|
| 作用范围 | 通过 kubernetes.io/metadata.name 精确选择 project-a-prd，无可由应用自行设置的豁免标签 |
| 拒绝策略 | failurePolicy 为 Fail，HTTPS，20 秒超时，AdmissionReview v1，sideEffects 为 None |
| 应用资源 | 仅同步身份可在有效授权内创建或更新获批的 Deployment、Service、ConfigMap。禁止清理和直接删除 |
| 子资源与控制器 | 限制直接提交 Pod、ReplicaSet、扩缩容、临时容器等。仅排除规定的系统控制器维护操作。逐项检查生成文件中的 matchConditions，重点验证副本重建、回收及节点驱逐 |
| 信任范围 | 系统控制器是可信主体。拒绝供应商模拟身份、获取服务账户令牌、写入其他工作负载入口、变更命名空间、冒充控制器或更新准入对象的权限 |

以下命令仅供获授权的集群管理员在隔离集群执行。审核 YAML、服务账号和上下文后分别进行服务端干跑。确认无误后先装准入，再授予同步权限。

```bash
set -eu
: "${LAB_CONTEXT:?请先指定隔离集群上下文}"
: "${PRIVATE_DIR:?请先生成注册文件}"
kubectl --context "$LAB_CONTEXT" apply --dry-run=server -f "$PRIVATE_DIR/project-a-prd-gate.json"
kubectl --context "$LAB_CONTEXT" apply --dry-run=server -f bootstrap/cloud-a/admission/rbac.yaml
kubectl --context "$LAB_CONTEXT" apply -f "$PRIVATE_DIR/project-a-prd-gate.json"
kubectl --context "$LAB_CONTEXT" apply -f bootstrap/cloud-a/admission/rbac.yaml
kubectl --context "$LAB_CONTEXT" get validatingwebhookconfiguration project-a-prd-gate -o yaml
```

禁止自动同步、自动清理、越权修订及自愈。试点不启用发布时段外需要写入干跑的服务端差异检查。控制器会比较注册内容，但注册存在不等于请求已到达服务。必须完成下面的验证。

## 3. 试点验收表

| 场景 | 预期与检查位置 |
|---|---|
| 没有活动申请时用受限同步身份提交 ConfigMap 服务端干跑 | 准入明确拒绝，服务日志有匹配 UID。仅看到 RBAC 拒绝不足以验证 webhook |
| 网关不可达、后端超时、CA 不符 | 集群拒绝匹配写入。恢复后再次验证。不可临时改为 Ignore |
| 改动匹配规则、失败策略或目标地址 | 控制器在同步前停发。优先在本地测试副本验证漂移 |
| PM 批准一个已在 STG 验证的签名镜像 | 自动复核并显式同步。实际镜像摘要、配置、Service 选择器和批准内容一致 |
| 修改摘要、启动命令、环境配置、服务类型，增加容器或使用其他身份 | 拒绝。使用隔离数据进行服务端干跑，并核对 UID |
| 撤回 Issue、超过时段、停止控制作业或创建 STOP 标记 | 尚未获准的后续写入失败。核对是否已有部分资源生效 |
| 授权结束后发生副本故障 | 可信控制器应能按原模板重建副本。核对实际创建者和镜像摘要。若身份不同则暂停接入并复核适配 |
| 并行运行 STG 和另一项目 | 新策略不匹配它们。核对独立账号、集群、命名空间和写权限 |

本版只对三个应用资源进行完整清单比对。排除明确的 API 默认值、服务地址分配及指定跟踪元数据。未知字段、注入容器和不支持的资源会拒绝。系统控制器维护的子对象不逐个重验镜像签名。须检查其他准入插件、云平台默认值与控制器身份。还需由 RBAC、网络策略和控制面保护其他资源、子资源和管理端点。

如遇故障先停发，保留注册和证据。由独立管理员修复 CA、服务和权限，重新做拒绝测试。需撤场时先撤销同步身份的写权限，确认没有在途变更，再由管理员按内部变更流程移除试点资源。不得为放行某笔申请直接关闭准入。
