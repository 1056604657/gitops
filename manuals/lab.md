# v0.10-lab · 手动渲染、生成快照与检查 STG

[首页](../README.md) · [取固定版本](../COPY.md) · [CI 端演练](https://github.com/1056604657/cicd-1122/blob/main/manuals/lab.md) · [接入条件](preflight.md)

五个 Demo 共用一套工作负载组件。只在隔离环境使用。示例域名不可解析，故意没有附带可直接同步的 target.yaml 或任何云凭据。先在本地做前两节，再考虑接入隔离 STG。

## 1. 不连接集群，手动看一次差异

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

执行 `python3 tests/check.py --schema /opt/schemas/v1.32.0-standalone-strict` 时，只使用本地审核过的 Kubernetes 1.32.0 严格版独立 schema。按资源类型分别命名为 deployment.json、service.json、configmap.json。缺文件或含外部引用会失败。不带 --schema 仅做渲染与快照检查。接入前将脚本和校验文件版本对齐真实集群，并另行离线验证 Argo CD 的 CRD。见[百度云内网构建与 Dockerfile 标准](https://github.com/1056604657/cicd-1122/blob/main/manuals/intranet.md)。

## 2. 手工增加一个服务

1. 在本仓库的 code 下，复制 `projects/project-a/go-api/` 的 base 和两个 overlay 到新的服务目录。前端以 frontend-web 为样例。不要复制其他服务的 target.yaml 或 snapshots。
2. 修改 base 的服务标签和两个 overlay 的 namePrefix，保持一致。检查环境和集群 ID、命名空间、CPU、内存、探针、端口、滚动参数、配置与副本。不需要给同一项目的每个服务重复建 AppProject。
3. 在受控的服务登记表及对应策略中登记新服务。若新增项目，应独立配置目标映射、控制器作用范围和授权。当前工具限定 project-a，不能靠改一个调用参数跨项目写入。
4. 再做渲染和负向检查。也可在干净副本里用 `python3 tools/init.py billing-api` 生成相同结构，前端加 `--web`。只创建新目录，目标存在时停止。先评审相对路径和差异。

## 3. 在内部仓库根目录生成 STG 目标

将公开仓库 code 的**内容**复制到独立的私有演练 GitOps 仓库根目录，保留 .gitignore。先完成[接入核对](preflight.md)。本节仅对受信演示输入操作。把工具里 `registry.example.invalid/project-a` 换为已核准的隔离镜像仓库前缀，同步核对 CI 端策略和测试常量。保留组件内的 placeholder 占位符及编译器对它的断言。镜像仓库对各环境只授予拉取权限。私有仓库须由平台配置所在命名空间的拉取身份。

在干净、单写者的独立工作副本中执行。先记下已评审的内部仓库基线。变量 DIGEST 来自[候选核对与导入](https://github.com/1056604657/cicd-1122/blob/main/manuals/lab.md)得到的单平台 manifest 摘要，形如 sha256 后接冒号及 64 位十六进制值。

```bash
BASE=$(git rev-parse HEAD)
git status --short
python3 tools/stage.py java-api "$DIGEST" "$BASE"
git log -2 --oneline
git diff --name-status "$BASE" HEAD
cat projects/project-a/java-api/stg/cluster-a-stg/target.yaml
```

只在本地产生提交。首次生成时，第一笔新增两份自包含快照文件，第二笔只改该服务的 STG 目标，revision 指向第一笔提交，snapshot 为渲染内容摘要。已指向同一快照时无需更新。发生报错不要推送部分结果，重新检查工作副本和基线。工具不检查真实审批、云端身份或远端锁。

**手动复核**　核对 target.yaml 的 revision 和 snapshot。将对应快照目录传给 `kustomize build`，核对镜像仓库和摘要、资源和配置，检查 diff 完整文件集合及其他项目无变化。也可以在另一个干净副本运行 `python3 tools/snapshot.py java-api stg "$DIGEST"`，只生成候选，不写目标。

## 4. 只接入隔离 STG

1. 在隔离的 Argo CD 中预先注册只读 Git 仓库、受限目标集群 cluster-a-stg 和预建命名空间 project-a-stg。业务网络不需要横向互通。控制器需要按范围访问集群 API。先确认仓库全量可读符合制度。
2. 核对 `bootstrap/cloud-a/stg/` 中两份文件。把 repoURL 改为同一内部仓库地址，检查控制平面命名空间、目标名称、AppProject 白名单与 ApplicationSet 文件生成规则。先应用 project.yaml，再应用 applications.yaml。使用明确的隔离管理集群上下文，禁止递归应用 bootstrap 目录。
3. 生成器读取 main 下匹配的 target.yaml。**STG 一旦有目标就会自动同步**。只在核验目标注册、前置检查、可信来源、完整差异与旧基线后，才由部门控制的写入身份将两笔快照与目标提交按原提交历史快进到内部演练分支 main。不能 squash、rebase、强推或用供应商账户写入。远端已变化时先重新核对。没有配置受控写入路径时停在本地检查。
4. 打开 Argo CD 的应用 project-a-stg-java-api，确认来源固定在目标的 revision，路径为对应 snapshots 子目录。核对 Synced、Healthy 和集群内实际副本。只读验证可运行下列命令，两个上下文分别指向管理集群和测试集群。
   
```bash
python3 tools/observe.py "$ARGO_CONTEXT" "$STG_CONTEXT" java-api "$REVISION" "$DIGEST"
kubectl --context "$STG_CONTEXT" -n project-a-stg port-forward service/java-api-http 18080:80
```

在另一个终端访问 http://127.0.0.1:18080/version 与 /readyz，核对版本与业务结果。observe.py 只接受单平台、单容器、运行时 imageID 明确可比的情况。集群若返回配置摘要、多架构索引或注入额外容器，需单独验证映射，不能静默放行。

## 5. PRD 和回退演练

生产示例未配置自动同步、自动清理或生产凭据。仅用于静态评审。不要把本地工具接入生产发布身份。两笔提交的预期旧值检查无法替代共享仓库的远端条件写入、持久锁、准入验证和审计。控制器对 applicationsSync、保留资源、连通性和重试的实际行为需结合版本验证。

先用[联合演练](https://github.com/1056604657/cicd-1122/blob/main/manuals/lab.md)生成一次模拟的失败恢复，查看激活目标恢复到原已验证快照的提交。真实环境还必须检查数据库兼容性、旧制品可拉取、恢复授权和业务验证。按[十三项演练](rehearsal.md)逐项留证。
