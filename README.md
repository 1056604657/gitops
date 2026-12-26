# Kubernetes 部署代码

本仓库维护 Kustomize 配置、Argo CD 配置和部署工具。发布管理规范见 [CI/CD 与发版管理首页](https://github.com/1056604657/cicd-1122#readme)。

| 用途 | 对应代码 |
|---|---|
| 所有服务复用的运行规则和访问入口 | [components/workload](code/components/workload/) |
| 一个服务的基础配置和两套环境差异 | [projects/project-a/go-api](code/projects/project-a/go-api/) |
| Argo CD 项目、集群及清单选择规则 | [bootstrap/cloud-a](code/bootstrap/cloud-a/) 中的 go-api 示例 |
| 按服务生成目录、部署快照和授权配置 | [tools](code/tools/) |
| 离线渲染与跨项目隔离检查 | [tests](code/tests/) |

**运维规范**　[预览两套环境](https://github.com/1056604657/cicd-1122/blob/main/docs/05-lab.md) · [接入新服务](https://github.com/1056604657/cicd-1122/blob/main/docs/06-setup.md#接入集群) · [核对发版结果](https://github.com/1056604657/cicd-1122/blob/main/docs/07-operations.md)

示例清单含占位镜像。禁止直接向集群应用整个仓库。隔离试点中，Argo CD 只跟踪已登记服务的 `target.yaml` 所选快照。
