# GitOps 部署

[看部署方案](docs/deployment.md) · [手动检查](manuals/preflight.md) · [取部署文件](COPY.md) · [返回 CI/CD](https://github.com/1056604657/cicd-1122)

**v0.11-lab 隔离试点**　[生产准入试点](manuals/admission.md) · [百度云内网构建与 Dockerfile 标准](https://github.com/1056604657/cicd-1122/blob/main/manuals/intranet.md) · [联调接入](manuals/bridge.md) · [本地演练](manuals/lab.md) · [浏览本版代码](https://github.com/1056604657/gitops/tree/957919639bd2004a384b69cb0c76705c40453260/code) · [下载与复制](COPY.md)

[远端写入与同步适配器](code/tools/delivery.py) · [控制端接入](https://github.com/1056604657/cicd-1122/blob/main/manuals/bridge.md)

包含五个服务的双环境 Kustomize 配置、Argo CD 示例和本地快照工具。未连接云环境。 设计基线为 v0.7。[试点适配器](manuals/bridge.md)默认关闭，真实 GitLab 和集群尚未联调。请勿接入生产。

**所有项目共用一个私有 GitOps 仓库**，按项目、服务、环境和集群分目录。各项目网络保持隔离。STG 自动同步。PRD 由控制任务在获批时段主动同步指定快照。Git 记录期望版本，实际运行版本从集群核对，恢复版本以已验证且仍兼容的快照为准。

[目录和双项目并发示例](docs/targets.md) · [为什么公共模板仍要锁定](docs/deployment.md) · [两种发布类型](https://github.com/1056604657/cicd-1122/blob/main/docs/changes.md)

## 按任务查找

| 我要做什么 | 从这里开始 |
|---|---|
| 判断 Argo CD 集中部署还是分开部署 | [管理范围与隔离](docs/deployment.md) |
| 查看目录、授权与多云迁移 | [一个服务的部署目标](docs/targets.md) |
| 选择同步方式、停发与回退 | [滚动更新和恢复](docs/rollout.md) |
| 手动演练失效审批和断网恢复 | [十三项演练](manuals/rehearsal.md) |
| 手动核对集群、项目和镜像仓库 | [首个项目接入前检查单](manuals/preflight.md) |
| 取一个服务的完整部署文件 | [部署文件目录与交付状态](COPY.md) |
| 找 Demo、GitLab 模板和发布审批流程 | [CI/CD 仓库](https://github.com/1056604657/cicd-1122) |

## 目录约定

- `docs/` 只放设计和规范。
- `manuals/` 只放操作步骤、预期结果与故障处理。
- `code/` 放部署文件、编译工具和测试。手册中的示例路径不作为同步源。

日常查看选 `main`。正式取用请认准取用页列出的已验证版本。不要把仓库根目录直接注册为 Argo CD 的应用路径。
