# GitOps 部署

[看部署方案](docs/deployment.md) · [手动检查](manuals/preflight.md) · [取部署文件](COPY.md) · [返回 CI/CD](https://github.com/1056604657/cicd-1122)

**预研设计 v0.6**　候选方案待试点，部署位置和参数可调整。尚无可部署的 Kubernetes 清单或 Argo CD 配置。公开示例不会接入真实集群。

**所有项目共用一个 GitOps 仓库**，先按项目分文件夹，再按服务、环境和集群记录当前版本。[看目录和 A、B 项目并发发版示例](docs/targets.md)。项目之间不互通。STG 自动同步，PRD 只允许受控任务同步已批准的固定快照。[为什么公共模板仍要锁定](docs/deployment.md) · [Normal Release 与 Special Release](https://github.com/1056604657/cicd-1122/blob/main/docs/changes.md)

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
- `code/` 留给实际部署文件，首批清单交付时创建。手册中的示例路径不作为同步源。

日常查看选 `main`。正式取用请认准取用页列出的已验证版本。不要把仓库根目录直接注册为 Argo CD 的应用路径。
