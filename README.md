# Digital_id

## 双碳核验与核算赛场运行包（0.9.3）

本仓库保留原有手写数字识别代码，并新增赛题八的现场运行辅助代码。核验核算主链由合作方提供的 Docker 镜像 `carbon-audit-pipeline_0.9.3.tar` 承载，并以 Git LFS 保存；竞赛数据、结果模板、现场 Key 和运行结果均不提交到 GitHub。

`0.9.3` 新增压缩包自动解压、按表集选择输入、输出挂载校验和原子写盘；核验与核算逻辑不变。镜像入口为：

```text
python -m app.main --input-dir /input --output-dir /output
```

## 仓库内最小冒烟样例

`carbon_audit_093/sample_input/` 含八张必需 CSV 的表头和前 5 条记录，仅用于验证 Docker 镜像能加载、输入表能识别、输出目录能写入。它不是完整竞赛数据，不能用于评估精度，也不能直接用于按正式模板提交。

在已执行 `git lfs pull` 并导入镜像后，可在 Ubuntu 运行：

```bash
cd ~/Digital_id
mkdir -p /tmp/carbon092-smoke-output
rm -f /tmp/carbon092-smoke-output/核算结果.csv /tmp/carbon092-smoke-output/核验结果.csv

docker run --rm --network none \
  -v "$PWD/carbon_audit_093/sample_input":/input:ro \
  -v /tmp/carbon092-smoke-output:/output \
  carbon-audit-pipeline:0.9.3

ls -lh /tmp/carbon092-smoke-output
head -n 3 /tmp/carbon092-smoke-output/核算结果.csv
head -n 3 /tmp/carbon092-smoke-output/核验结果.csv
```

若此处能生成两张结果 CSV，则镜像加载、挂载、基本输入接口和写盘流程均正常；之后再切换为组委会下发的正式输入目录。

## 交付文件

赛前将下列文件准备到 Ubuntu 服务器的 `~/carbon092/`：

```text
carbon-audit-pipeline_0.9.3.tar       # Git LFS 中的合作方镜像
templates/核算结果_模板.csv             # 合作方提供，未纳入 GitHub
templates/核验结果_模板.csv             # 合作方提供，未纳入 GitHub
assemble_submission.py                # 本仓库 carbon_audit_093/ 下的文件
```

建议先用 Git LFS 下载镜像和脚本，再通过 SFTP 上传两份结果模板。以下命令在 Ubuntu 服务器执行（需处于允许联网时段）：

```bash
cd ~
git clone https://github.com/Cloud-Squirrel/Digital_id.git
cd ~/Digital_id
git lfs pull

mkdir -p ~/carbon092/templates
cp carbon_audit_093/carbon-audit-pipeline_0.9.3.tar ~/carbon092/
cp carbon_audit_093/assemble_submission.py ~/carbon092/
```

如无法使用 GitHub 或 Git LFS，可改用图形化 SFTP 上传。命令行 SFTP 示例在**本机**执行，替换账号、地址和本地文件路径：

```bash
sftp <用户名>@<服务器地址>
mkdir carbon092
put /本地路径/carbon-audit-pipeline_0.9.3.tar carbon092/
put /本地路径/核算结果_模板.csv carbon092/templates/
put /本地路径/核验结果_模板.csv carbon092/templates/
put /本地路径/assemble_submission.py carbon092/
bye
```

> 若 SFTP 不支持直接上传到尚未创建的 `templates/`，先 SSH 登录服务器并执行 `mkdir -p ~/carbon092/templates`，再上传。

## Ubuntu / SSH 一次性准备

以下命令在 Ubuntu SSH 终端执行：

```bash
mkdir -p ~/carbon092/templates ~/carbon092/raw_output ~/carbon092/submit
cd ~/carbon092

# 导入合作方 0.9.3 镜像；成功后应显示 Loaded image
docker load -i carbon-audit-pipeline_0.9.3.tar

# 确认镜像标签
docker image ls | grep carbon-audit-pipeline
```

## 运行 0.9.3 主链

假定组委会输入目录为 `/mnt/data/sjysx`。若现场实际目录不同，只替换这一个宿主机路径；容器内路径固定为 `/input`、`/output`。

```bash
cd ~/carbon092

# 清理上一次的两份原始结果，避免混入旧文件
rm -f raw_output/核算结果.csv raw_output/核验结果.csv

# 运行主链：不需要联网、GPU、API 或输入恢复智能体
docker run --rm --name carbon092 --network none \
  -v /mnt/data/sjysx:/input:ro \
  -v "$PWD/raw_output":/output \
  carbon-audit-pipeline:0.9.3 \
  --input-dir /input --output-dir /output | tee run.log
```

如果组委会将数据作为压缩包放在某一目录，0.9.3 会自动解压并选择可用表集；仍将**包含该压缩包的目录**挂载到 `/input`，无需先手工解压。

运行后先检查：

```bash
ls -lh raw_output
head -n 3 raw_output/核算结果.csv
head -n 3 raw_output/核验结果.csv
tail -n 50 run.log
```

## 按模板生成最终提交文件

合作方说明要求将模板信用代码中的 `MA` 改为 `MB`，并按模板预置的“统一社会信用代码 + 年份”行顺序填入结果。不要用 Excel 手工排序或直接把结果文件追加到模板末尾。

```bash
cd ~/carbon092
python3 assemble_submission.py \
  --raw-dir "$PWD/raw_output" \
  --template-dir "$PWD/templates" \
  --output-dir "$PWD/submit"

ls -lh submit
head -n 3 submit/核算结果.csv
head -n 3 submit/核验结果.csv
```

脚本会在键缺失、键重复或键集合不一致时停止，不生成可能错位的提交文件。最终仅提交：

```text
~/carbon092/submit/核算结果.csv
~/carbon092/submit/核验结果.csv
```

## 可选：赛场内网 Qwen3.6 输入恢复智能体

`carbon_audit_recovery_agent/` 是可选的前置适配层，不替代 0.9.3 主链。它只向赛场内网 Qwen3.6 发送文件名、编码、表头、行数等结构元数据，并限制模型只能选择已注册的映射/适配工具；原始输入保持只读，不能由模型任意执行代码或虚构业务数据。

仅当 0.9.3 不能自动识别现场输入结构时才使用。先按上文导入 `carbon-audit-pipeline:0.9.3`，在本仓库根目录构建恢复器：

```bash
docker build -f carbon_audit_recovery_agent/Dockerfile \
  -t carbon-audit-recovery-agent:0.1 .
```

领取现场 Key 后创建本地配置文件（该文件已被 `.gitignore` 排除）：

```bash
cd ~/Digital_id/carbon_audit_recovery_agent
cp internal_llm.txt.template internal_llm.txt
# 编辑 internal_llm.txt，仅填写 LLM_API_KEY= 后的现场 Key
```

运行恢复器。它会将最终两张提交表写入 `~/carbon092/recovery_output/`，审计轨迹单独写入 `~/carbon092/audit/`：

```bash
cd ~/Digital_id/carbon_audit_recovery_agent
bash run_recovery_agent.sh \
  /mnt/data/sjysx \
  ~/carbon092/recovery_output \
  ~/carbon092/audit
```

若内网 API 不可用且八张表能被唯一识别，恢复器会自动使用确定性映射；存在歧义、缺表或主链失败时会停止，并在 `audit/recovery_trace.json` 中说明原因。

## 常用排查命令

```bash
pwd                         # 当前目录
ls -lah                     # 查看文件
docker images               # 查看已导入镜像
docker ps -a                # 查看容器状态
tail -n 100 run.log         # 查看运行日志最后 100 行
rm -f 明确文件名            # 仅删除明确指定的文件
```

不要在不确定的目录执行 `rm -rf`。若 Docker 未启动或没有权限，先联系竞赛环境管理员，不要自行安装或升级 Docker。
