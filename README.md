# Kubernetes 部署代码

这里存放 Kustomize 配置、Argo CD 配置及配套工具。**所有方案、发版规范和手动配置步骤都在 [cicd-1122](https://github.com/1056604657/cicd-1122) 维护。** [查看搭建与操作](https://github.com/1056604657/cicd-1122/blob/main/COPY.md)

| 目录 | 用途 |
|---|---|
| [components/workload](code/components/workload/) | 公共 Deployment 和 Service |
| [projects/project-a](code/projects/project-a/) | 每个服务一份基础配置，按环境和集群设置差异 |
| [bootstrap/cloud-a](code/bootstrap/cloud-a/) | STG 和 PRD 各自的 Argo CD 项目、应用生成规则，以及模拟 PRD 的权限示例 |
| [tools](code/tools/) 和 [tests](code/tests/) | 生成快照、切换目标、检查部署结果及本地测试 |

在仓库根目录预览一个服务，不连接集群。

```bash
kustomize build code/projects/project-a/go-api/stg/cluster-a-stg/overlay
```

结果含占位镜像，不能直接部署。发布控制器将镜像摘要写入固定快照，Argo CD 按各服务的 `target.yaml` 选取快照。请勿将整个仓库或 `bootstrap/` 递归应用到集群。
