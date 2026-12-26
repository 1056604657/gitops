# v0.11 隔离联调 · GitOps 与集群

**启用前先看[准入安装与拒绝测试](admission.md)。** 只使用隔离的模拟目标。服务尚未就绪时保持生产调度关闭。

先按[百度云内网构建与 Dockerfile 标准](https://github.com/1056604657/cicd-1122/blob/main/manuals/intranet.md)准备镜像和服务。确认 CCE 节点经内网读取项目 PLF 的 CCR，Argo CD 只读内部 GitLab。

[返回首页](../README.md) · [本地渲染](lab.md) · [GitLab 侧安装](https://github.com/1056604657/cicd-1122/blob/main/manuals/bridge.md)

这一版提供可发起远端写入的控制器适配器。仅用于空白的隔离演练环境。PRD 表示第二个模拟集群。启用后真的会推送 Git 并请求同步，禁止使用真实生产网络、凭据和业务数据。

## 1. 手工准备

1. 在内部新建私有演练 GitOps 项目，按[取用页](../COPY.md)下载对应版本，把 code 里的 components、projects 和 .gitignore 放到内部仓库根。工具目录单独从已审核交付包复制到控制主机 /opt/delivery/tools，设为 Runner 只读。控制任务不会运行刚克隆的项目脚本。
2. 只接 project-a 的一个服务。将两个演练集群分别登记为 cluster-a-stg 和 cluster-a-prd，预建命名空间 project-a-stg 和 project-a-prd。授予各自拉取候选区的权限。配置演练专用的网络策略、资源限制与准入。集群 API 只允许管理侧访问，不给业务集群互通路由。
3. 在两个独立 Argo CD 实例上分别配置对该仓库的只读访问。检查 bootstrap/cloud-a 下各自的 project.yaml 和 applications.yaml，替换 GitLab 地址，仓库 URL 必须与控制端配置字面一致。核对项目、命名空间、应用生成规则后按环境依次导入。不得导入业务供应商可写的生成规则。保持主分支无 target.yaml，直至首次试点。
4. STG 允许自动同步。PRD 关闭自动同步、自动清理和自愈。为受控执行身份只开放本项目单个应用的 get 和 sync，禁止 override、修改应用定义和历史回滚。检查具体版本中任意修订同步的权限。禁止供应商或 PM 持有该凭据。
5. 控制主机准备 Git、Kustomize 5.7.1、Python 3.12、PyYAML 6.0.3、kubectl、argocd、crane 和 notation。使用分开的 kubeconfig 上下文，management 只读各自控制平面的 Application，contexts 只读相应业务命名空间的 Deployment、Service 和 Pod。用固定的 Argo CD 地址及受限令牌调用模拟 PRD，核对它和 management.prd 指向同一实例。安装受信 CA。检查镜像仓库的签名兼容性。
6. 为两个演练目标各准备一条受控内部 HTTPS 探测路径，分别指向本服务。禁止重定向。预期 /healthz 返回 ok，/version 返回本次完整源提交。无需对公网暴露。服务无流量入口时先配置内部探针代理。

## 2. 每次发布实际修改什么

| 步骤 | 受控变化 | 确认方式 |
|---|---|---|
| 测试 | 新快照和 STG 指针 | 读 Argo 期望与实际同步修订、Deployment、副本镜像 ID 及 HTTP 探测 |
| 制单 | 新增本服务 PRD 候选快照，保持 PRD 指针不变 | PM 审查申请 MR 中的完整清单，生成器不直接跟踪 snapshots |
| 批准后 | 到时更新同一服务的 PRD 指针 | 复核旧指针和现网。等待 ApplicationSet 选中确切提交与路径后再发显式同步 |
| 验收 | 不写入新目标 | 同步、健康、代数、副本数、摘要、版本接口在设定的观察时间内通过，控制端记为 completed |

共享 main 只允许专用写入身份快进。对比整笔文件差异，拒绝无关路径和远端推进。两个项目同时写入时，落后的任务需要重新取证，不能强推。控制任务使用普通 Git push，不会替代服务端保护规则。仓库令牌没有目录隔离能力，须核对权限和独立审计。

## 3. 停发与失败处置

- 管理员在受控主机创建 STOP 标记，停掉后续发布计划。核对已排队的 Argo 操作。GitLab 取消作业、撤销申请都不会自动撤销已经接收的同步。
- 读取 delivery.db 中的阶段、发布单和快照。逐项核对远端提交、应用映射、同步历史、工作负载、各副本和业务探测。未知状态不得直接重试。PRD 新部署无旧版本时没有可恢复快照。
- 本轮未启用真实自动回退。按[恢复手册](../docs/rollout.md)核实原单恢复授权和数据库兼容，必要时单独申请，只恢复对应服务。不得回退整个仓库、手改共享主分支或清空状态库解除阻塞。
- 单容器、单平台、单副本组是此次观测假设。运行时只给出配置摘要或多架构索引时会拒绝。健康与版本探测不能证明业务正确。接入真实系统前仍需业务指标、目标端准入实测、失联拒绝测试、受控对账和验证过的恢复流程。

[部署实现](../code/tools/delivery.py) · [检查清单](preflight.md) · [反向演练](rehearsal.md)
