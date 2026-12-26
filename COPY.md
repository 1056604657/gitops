# 取用部署文件

[首页](README.md) · [部署方案](docs/deployment.md) · [手动检查](manuals/preflight.md) · [取 CI 模板与 Demo](https://github.com/1056604657/cicd-1122/blob/main/COPY.md)

**v0.11-lab**　[生产准入试点](manuals/admission.md) · [百度云内网构建与 Dockerfile 标准](https://github.com/1056604657/cicd-1122/blob/main/manuals/intranet.md) · [手动操作与验证边界](manuals/lab.md) · [固定版本目录](https://github.com/1056604657/gitops/tree/957919639bd2004a384b69cb0c76705c40453260/code) · [下载完整版本 ZIP](https://github.com/1056604657/gitops/archive/957919639bd2004a384b69cb0c76705c40453260.zip)

[v0.11 手动联调与权限](manuals/bridge.md)

**新增准入依赖**　请同时更新两库的控制端、集群工具及配置，不能混用 v0.10。先读[准入手册](manuals/admission.md)，不得将 bootstrap 下的权限资源批量导入。

只取 ZIP 的 `code/` 下所需内容。文档请读 main，代码请按下表配套下载。演练不接生产。

| 仓库 | 配套代码提交 |
|---|---|
| CI/CD | [c91caf425a](https://github.com/1056604657/cicd-1122/tree/c91caf425ab5ccf4edf6588f35de43c7fd605039/code) |
| GitOps | [957919639b](https://github.com/1056604657/gitops/tree/957919639bd2004a384b69cb0c76705c40453260/code) |

| 要取什么 | 本版位置 |
|---|---|
| 管理实例和应用生成规则 | [code/bootstrap/](https://github.com/1056604657/gitops/tree/957919639bd2004a384b69cb0c76705c40453260/code/bootstrap) |
| 集群映射与平台资源 | 由内部平台单独管理，本版不含真实注册和权限 |
| 服务共用基础清单 | `code/projects/<项目>/<服务>/base/` |
| STG 环境差异示例 | `code/projects/<项目>/<服务>/stg/<集群>/overlay/` |
| 期望目标与版本引用（内部生成） | `code/projects/<项目>/<服务>/<环境>/<集群>/target.yaml` |
| 可独立渲染的版本快照（内部生成） | `code/projects/<项目>/<服务>/<环境>/<集群>/snapshots/<版本>/` |
| 本版必需的共用组件 | [code/components/](https://github.com/1056604657/gitops/tree/957919639bd2004a384b69cb0c76705c40453260/code/components) |

[五个服务](code/projects/project-a/) · [工具](code/tools/) · [测试](code/tests/)

## 复制边界

内部 GitLab 使用一个 `platform/gitops` 项目。一个项目对应 `projects/<项目>/`，取一个服务时保留它在共享仓库中的路径。公开仓库的提交 SHA 不可直接当作内部仓库的 SHA，应按内部已验证的快照提交绑定目标。

- 首次接入从同一个已验证版本取 `base/`、依赖的 `components/` 及 STG 的 `overlay/` 示例，保留相对路径。核对项目、服务、集群和命名空间后，替换示例标识。只取镜像补丁无法组成完整应用。
- 不复制旧的 `target.yaml`、`snapshots/`、生产差异、集群身份或密钥。内部受控任务生成本服务的自包含快照并校验渲染结果，再绑定内部提交。STG 验证后单独登记 PRD 差异，生产放行后才更新其目标。
- 平台资源与业务服务分开取用。服务接入不需要复制所有项目的集群注册信息。
- 单文件可打开对应版本的文件并选择 **Raw**。批量取用时，先选取用页指定的版本，再用 **Code → Download ZIP**，只提取列出的目录。保留隐藏文件。
