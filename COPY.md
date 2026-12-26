# 部署操作与代码下载

[返回首页](README.md)　·　[发布与审批操作](https://github.com/1056604657/cicd-1122/blob/main/COPY.md)

[CI 与示例 ZIP](https://github.com/1056604657/cicd-1122/archive/refs/heads/main.zip)　·　[部署 ZIP](https://github.com/1056604657/gitops/archive/refs/heads/main.zip)　·　[配套 CI 源码](https://github.com/1056604657/cicd-1122/tree/c91caf425ab5ccf4edf6588f35de43c7fd605039/code)　·　[配套部署源码](https://github.com/1056604657/gitops/tree/957919639bd2004a384b69cb0c76705c40453260/code)

ZIP 跟随主分支。复现 v0.11-lab 时核对上方固定版本，仅复制 `code/` 中对应模块，保留隐藏文件和锁文件。通过获准渠道带入内网，真实配置和密钥不得回传。

**只看部署效果，展开第 1 项即可。** 第 2 至 5 项只用于空白的隔离演练集群。生产凭据和生产网络不得接入试点。

<details>
<summary><strong>1　离线查看 STG 和 PRD 差异，增加服务目录</strong></summary>

在配套的 gitops 仓库根目录执行。使用 Python 3.12、PyYAML 6.0.3、Git 和 Kustomize 5.7.1。kubeconform 0.6.7 是可选校验工具。

```bash
cd code
kustomize build projects/project-a/java-api/stg/cluster-a-stg/overlay
kustomize build projects/project-a/java-api/prd/cluster-a-prd/overlay
python3 tests/check.py
python3 tests/stage.py
python3 tests/observe_test.py
```

STG 一副本，PRD 两副本，命名空间和运行时配置不同。这一步会显示未绑定的镜像占位符，不能直接部署。检查 Deployment 的选择器和 Service 相符，ConfigMap 引用包含实际名称哈希。前端运行配置挂载至 Nginx 静态目录的 runtime 子目录。非敏感配置变更会产生新配置名和新 Pod 模板。不要用真实密码填充示例。

执行 `python3 tests/check.py --schema /opt/schemas/v1.32.0-standalone-strict` 时，只使用本地审核过的 Kubernetes 1.32.0 严格版独立 schema。按资源类型分别命名为 deployment.json、service.json、configmap.json。缺文件或含外部引用会失败。不带 --schema 仅做渲染与快照检查。接入前将脚本和校验文件版本对齐真实集群，并另行离线验证 Argo CD 的 CRD。内网构建准备见发布侧操作第 2 项。

**手工增加一个服务**

1. 在本仓库的 code 下，复制 `projects/project-a/go-api/` 的 base 和两个 overlay 到新的服务目录。前端以 frontend-web 为样例。不要复制其他服务的 target.yaml 或 snapshots。
2. 修改 base 的服务标签和两个 overlay 的 namePrefix，保持一致。检查环境和集群 ID、命名空间、CPU、内存、探针、端口、滚动参数、配置与副本。不需要给同一项目的每个服务重复建 AppProject。
3. 在受控的服务登记表及对应策略中登记新服务。若新增项目，应独立配置目标映射、控制器作用范围和授权。当前工具限定 project-a，不能靠改一个调用参数跨项目写入。
4. 再做渲染和负向检查。也可在干净副本里用 `python3 tools/init.py billing-api` 生成相同结构，前端加 `--web`。只创建新目录，目标存在时停止。先评审相对路径和差异。

</details>

<details>
<summary><strong>2　建共享仓库，分别配置两个环境</strong></summary>

[集群配置](code/bootstrap/cloud-a/)　·　[服务示例](code/projects/project-a/)　·　[公共组件](code/components/)　·　[受管工具](code/tools/)

1. 在内部新建私有演练 GitOps 项目，下载本页配套版本，把 code 里的 components、projects 和 .gitignore 放到内部仓库根。工具目录单独从已审核交付包复制到控制主机 /opt/delivery/tools，设为 Runner 只读。控制任务不会运行刚克隆的项目脚本。
2. 只接 project-a 的一个服务。将两个演练集群分别登记为 cluster-a-stg 和 cluster-a-prd，预建命名空间 project-a-stg 和 project-a-prd。授予各自拉取候选区的权限。配置演练专用的网络策略、资源限制与准入。集群 API 只允许管理侧访问，不给业务集群互通路由。
3. 在两个独立 Argo CD 实例上分别配置对该仓库的只读访问。检查 bootstrap/cloud-a 下各自的 project.yaml 和 applications.yaml，替换 GitLab 地址，仓库 URL 必须与控制端配置字面一致。核对项目、命名空间、应用生成规则后按环境依次导入。不得导入业务供应商可写的生成规则。保持主分支无 target.yaml，直至首次试点。
4. STG 允许自动同步。PRD 关闭自动同步、自动清理和自愈。为受控执行身份只开放本项目单个应用的 get 和 sync，禁止 override、修改应用定义和历史回滚。检查具体版本中任意修订同步的权限。禁止供应商或 PM 持有该凭据。
5. 控制主机准备 Git、Kustomize 5.7.1、Python 3.12、PyYAML 6.0.3、kubectl、argocd、crane 和 notation。使用分开的 kubeconfig 上下文，management 只读各自控制平面的 Application，contexts 只读相应业务命名空间的 Deployment、Service 和 Pod。用固定的 Argo CD 地址及受限令牌调用模拟 PRD，核对它和 management.prd 指向同一实例。安装受信 CA。检查镜像仓库的签名兼容性。
6. 为两个演练目标各准备一条受控内部 HTTPS 探测路径，分别指向本服务。禁止重定向。预期 /healthz 返回 ok，/version 返回本次完整源提交。无需对公网暴露。服务无流量入口时先配置内部探针代理。

项目 PLF 的 CCR 保存应用镜像。仅开放必要内网连接。试点采用两个独立 Argo CD 实例。是否集中部署到运维 PLF，等跨账号路由、权限及故障影响范围实测后再定。

</details>

<details>
<summary><strong>3　安装权限与准入检查，先做服务端干跑</strong></summary>

[注册生成器](code/tools/registration.py)　·　[RBAC 示例](code/bootstrap/cloud-a/admission/rbac.yaml)

**只使用空白、专用的模拟 PRD 集群和 project-a-prd 命名空间。** 需要支持 admissionregistration.k8s.io/v1 和 matchConditions 的 Kubernetes 1.30+。先向云厂商确认控制面可通过内网解析和访问准入地址，核实系统控制器实际身份。没有合适的测试环境时只做本地生成和审阅。勿在真实项目命名空间操作。

**准备**

1. 保持发布调度停止。验证当前 kubectl 上下文和集群唯一标识，预建 project-a-prd、argocd 和 delivery-system 命名空间。管理集群与业务集群分开时，下面的操作全部在模拟 PRD **业务集群**完成。启用 Pod Security 的 restricted 约束，预先核实没有其他可写入或注入工作负载的服务。
2. 独立登记 Argo CD 受限集群凭据，限定单个命名空间。样例在目标集群的 argocd 命名空间使用 project-a-prd-sync。另建 delivery-system 下 pilot-controller-read 服务账号，按第 2 项只读业务范围，其额外的集群权限只允许 get 指定准入注册。采用短期凭据，令 Argo CD 使用实际同步身份。RBAC 授权会叠加，应移除旧的高权限绑定，特别是默认集群管理员凭据。
3. 由内部 CA 为准入网关签发 TLS 证书。SAN 需匹配内网域名。配置网关允许 API Server 来源，证书链必须受信。将单个专用 CA 公钥证书 PEM 和内网 URL 交给安装人员。不要传私钥。CA 文件原始字节的摘要须与控制端配置相同。
4. 按控制端手册启动准入进程。确保服务和状态库已可用。初次没有活动授权时，任何应用写入应被拒绝。确认 API Server 访问路径、审计和运维恢复入口独立于受管命名空间。

**生成并审核**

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

</details>

<details>
<summary><strong>4　检查实际变更，现场演示放行与拒绝</strong></summary>

| 步骤 | 受控变化 | 确认方式 |
|---|---|---|
| 测试 | 新快照和 STG 指针 | 读 Argo 期望与实际同步修订、Deployment、副本镜像 ID 及 HTTP 探测 |
| 制单 | 新增本服务 PRD 候选快照，保持 PRD 指针不变 | PM 审查申请 MR 中的完整清单，生成器不直接跟踪 snapshots |
| 批准后 | 到时更新同一服务的 PRD 指针 | 复核旧指针和现网。等待 ApplicationSet 选中确切提交与路径后再发显式同步 |
| 验收 | 不写入新目标 | 同步、健康、代数、副本数、摘要、版本接口在设定的观察时间内通过，控制端记为 completed |

共享 main 只允许专用写入身份快进。对比整笔文件差异，拒绝无关路径和远端推进。两个项目同时写入时，落后的任务需要重新取证，不能强推。控制任务使用普通 Git push，不会替代服务端保护规则。仓库令牌没有目录隔离能力，须核对权限和独立审计。

**验收表**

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

</details>

<details>
<summary><strong>5　停发、恢复与撤场</strong></summary>

- 管理员在受控主机创建 STOP 标记，停掉后续发布计划。核对已排队的 Argo 操作。GitLab 取消作业、撤销申请都不会自动撤销已经接收的同步。
- 读取 delivery.db 中的阶段、发布单和快照。逐项核对远端提交、应用映射、同步历史、工作负载、各副本和业务探测。未知状态不得直接重试。PRD 新部署无旧版本时没有可恢复快照。
- 本轮未启用真实自动回退。按原单恢复预案核实原单恢复授权和数据库兼容，必要时单独申请，只恢复对应服务。不得回退整个仓库、手改共享主分支或清空状态库解除阻塞。
- 单容器、单平台、单副本组是此次观测假设。运行时只给出配置摘要或多架构索引时会拒绝。健康与版本探测不能证明业务正确。接入真实系统前仍需业务指标、目标端准入实测、失联拒绝测试、受控对账和验证过的恢复流程。

如遇故障先停发，保留注册和证据。由独立管理员修复 CA、服务和权限，重新做拒绝测试。需撤场时先撤销同步身份的写权限，确认没有在途变更，再由管理员按内部变更流程移除试点资源。不得为放行某笔申请直接关闭准入。

</details>

旧版完整设计和操作记录保留在[整理前的固定版本](https://github.com/1056604657/gitops/tree/91197e7b5a634e20f893927b944aaf3438dca1b9)。日常只维护首页和本页。
