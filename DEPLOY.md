# 部署手册

面向要把本系统跑起来的人。按顺序照做即可。

---

## 一、本地运行

### Windows

```powershell
cd <项目目录>

# 首次：安装依赖
pip install -r requirements.txt

# 首次：配置密钥
copy .env.example .env
notepad .env
#   DEEPSEEK_API_KEY=sk-xxx      （对话模型）
#   DASHSCOPE_API_KEY=sk-xxx     （embedding 与 rerank）

# 启动（自带环境自检）
.\start.ps1
```

> 如果提示「无法加载文件，因为在此系统上禁止运行脚本」，先执行一次：
> ```powershell
> Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
> ```

**或者不用脚本，手动两步：**

```powershell
python scripts/check_env.py    # 先自检
python app.py                  # 再启动
```

### Linux / macOS

```bash
cd <项目目录>

python3 -m pip install -r requirements.txt
cp .env.example .env
nano .env                        # 填入两个 key

chmod +x start.sh
./start.sh
```

### 访问

浏览器打开 **http://127.0.0.1:8000**

自动生成的接口文档：**http://127.0.0.1:8000/docs**

### 停止

- 终端按 `Ctrl + C`
- 或直接关闭窗口
- 若端口仍被占用：`netstat -ano | findstr :8000` → `taskkill /PID <PID> /F`

---

## 二、部署到 Linux 服务器

### 前置条件

| 项 | 要求 |
|---|---|
| 系统 | Ubuntu 20.04+ / Debian 11+ / CentOS 8+ |
| Python | 3.10+ |
| 内存 | ≥ 1 GB（向量全部常驻内存） |
| 网络 | 能访问 `api.deepseek.com` 和 `dashscope.aliyuncs.com` |

> **重要**：本系统调用的是云端 API，**服务器必须能出网**。内网隔离环境需要改成自建模型，超出本手册范围。

### 步骤

```bash
# 1. 建用户与目录
sudo adduser --system --group rag
sudo mkdir -p /opt/rag
sudo chown rag:rag /opt/rag

# 2. 上传代码（在本地执行）
scp -r ./* user@server:/tmp/rag/
# 然后在服务器上：
sudo mv /tmp/rag/* /opt/rag/
sudo chown -R rag:rag /opt/rag

# 3. 建虚拟环境并装依赖
cd /opt/rag
sudo -u rag python3 -m venv .venv
sudo -u rag .venv/bin/pip install -r requirements.txt

# 4. 配置密钥（只有 rag 用户可读）
sudo -u rag cp .env.example .env
sudo -u rag nano .env
sudo chmod 600 .env
```

### systemd 服务

新建 `/etc/systemd/system/rag.service`：

```ini
[Unit]
Description=Enterprise RAG Service
After=network.target

[Service]
Type=simple
User=rag
Group=rag
WorkingDirectory=/opt/rag
Environment="PYTHONIOENCODING=utf-8"
ExecStart=/opt/rag/.venv/bin/python app.py
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable rag
sudo systemctl start rag

# 查看状态与日志
sudo systemctl status rag
sudo journalctl -u rag -f
```

### Nginx 反向代理

```nginx
server {
    listen 80;
    server_name rag.example.com;

    # 上传/响应体限制
    client_max_body_size 10m;

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;

        # 流式输出必需：关闭缓冲，否则前端会等全部生成完才显示
        proxy_buffering off;
        proxy_cache off;

        # 生成可能较慢，放宽超时
        proxy_read_timeout 120s;
        proxy_send_timeout 120s;
    }
}
```

```bash
sudo nginx -t && sudo systemctl reload nginx
```

**HTTPS**：用 certbot 一条命令即可

```bash
sudo apt install certbot python3-certbot-nginx
sudo certbot --nginx -d rag.example.com
```

---

## 三、环境变量

| 变量 | 必填 | 说明 |
|---|---|---|
| `DEEPSEEK_API_KEY` | ✅ | 对话模型密钥，用于生成答案 |
| `DASHSCOPE_API_KEY` | ✅ | 阿里百炼密钥，用于 embedding 与 rerank |
| `AUTH_SECRET` | 建议 | 登录令牌的签名密钥。不填会每次启动随机生成，导致用户需重新登录 |

**不要写进代码，不要提交到 git。** `.gitignore` 已忽略 `.env`，可用下面命令确认：

```bash
git check-ignore -v .env
```

生成 `AUTH_SECRET`：

```bash
python -c "import secrets; print(secrets.token_hex(32))"
```

---

## 四、更新知识库

### 索引是怎么存的

向量和切分结果存在 **`index.db`**（SQLite）里，不是每次启动重算。

每个文档用 **sha256(文件内容)** 做指纹，记在 `files` 表里。

### 两种更新方式

**方式一：命令行（推荐在服务器上用）**

```bash
cd /opt/rag
sudo -u rag .venv/bin/python scripts/build_index.py
sudo systemctl restart rag        # 重启才会重新加载到内存
```

**方式二：API 热重载（不用重启）**

```bash
# 1. 拿一个管理员令牌
curl -X POST http://127.0.0.1:8000/login \
     -H "Content-Type: application/json" \
     -d '{"username":"admin","password":"你的密码"}'

# 2. 调 reindex
curl -X POST http://127.0.0.1:8000/reindex \
     -H "Authorization: Bearer <上一步拿到的令牌>"
```

返回示例：

```json
{"added": ["public/新制度.md"], "updated": [], "removed": [],
 "unchanged": 10, "chunks": 41}
```

### 实测耗时

| 场景 | 耗时 | 实际向量化的文件数 |
|---|---|---|
| 首次建索引（10 份） | 2.4s | 10 |
| 无改动 | **0.01s** | 0 |
| 新增 1 份 | **0.37s** | 1 |
| 删除 1 份 | **0.01s** | 0 |

### 注意事项

- **改动一个文件，该文件的所有块会重算**（按文件粒度，不是按块粒度）。一个文件通常只有几块，影响很小。
- **删除文件后必须同步一次**，否则被删文档的块还留在索引里，仍能被检索到。
- `index.db` 可以安全删除，下次启动会自动重建（耗时等于首次建索引）。
- **不要手动编辑 `index.db`**，它是派生数据。

---

## 五、常见故障

| 现象 | 原因 | 处理 |
|---|---|---|
| `Address already in use` / 端口 8000 被占用 | 上一个进程没退干净 | `netstat -ano \| findstr :8000` 找 PID，再 `taskkill /PID <PID> /F` |
| `ModuleNotFoundError: No module named 'openai'` | 依赖没装 / 装到了别的 Python | 用 `python -m pip install -r requirements.txt`，注意 `python` 和 `pip` 是否同一个解释器 |
| `401` / `AuthenticationError` | key 错或过期 | 重新复制 key，注意不要带空格和引号 |
| `Access denied` / 模型不存在 | 百炼未开通该模型 | 控制台开通，或用 `python learn/list_models.py` 查可用模型 |
| `Connection error` / 超时 | 出不了网，或代理配置问题 | `curl -I https://api.deepseek.com` 测连通性 |
| `git push` 报 `Failed to connect ... after 0 ms` | 本地代理没开 | 启动代理软件，确认端口在监听 |
| 中文显示乱码 | 终端编码 | Windows 执行 `chcp 65001`，并设 `PYTHONIOENCODING=utf-8` |
| **页面能出答案但不流式（一次性全部出现）** | **Nginx 缓冲** | 反向代理加 `proxy_buffering off;` |
| 启动很久（10 秒以上） | 正常 | 启动时要把全部文档向量化，10 份文档约 8 秒 |
| 内存占用持续上涨 | 多进程各加载一份向量 | 每增加一个 uvicorn worker，就多一份向量内存，小语料建议单进程 |

---

## 六、安全注意事项

### 公网部署前必读

| 项 | 现状 | 还要做什么 |
|---|---|---|
| **身份认证** | ✅ 已实现：用户名密码登录，签发带签名的令牌（8 小时有效） | 生产环境换成公司 SSO 或接 LDAP |
| **角色来源** | ✅ 已修：角色从令牌解析，**请求体里的 role 被忽略** | — |
| **令牌签名** | ✅ HMAC-SHA256，伪造会被拒 | 设置固定的 AUTH_SECRET（见 .env.example） |
| **密码存储** | ✅ PBKDF2-SHA256 + 随机盐，20 万次迭代 | 定期轮换演示账号密码 |
| **HTTPS** | ❌ 本地是 HTTP | 公网必须上 HTTPS，否则密码明文传输 |
| **速率限制** | ❌ 未做 | Nginx limit_req，防止刷接口消耗 API 额度 |
| **审计日志** | ❌ 未做 | 记录谁在什么时候问了什么（合规要求） |

### 认证是怎么做的

`
POST /login  {username, password}
    → 校验 PBKDF2 哈希
    → 签发令牌：base64(payload).base64(hmac_sha256(payload))
       payload = {u: 用户名, r: 角色, exp: 过期时间}
    → 前端把令牌放在 Authorization: Bearer <token>

POST /ask  (Authorization: Bearer <token>)
    → 验签 → 检查过期 → 取出角色
    → 按角色过滤可见文档 → 检索
`

**关键设计：角色只存在于令牌里，而令牌是服务端签名的。前端改不了。**

**演示账号**（python scripts/make_users.py 生成，密码统一 demo1234）：

| 用户名 | 可见范围 |
|---|---|
| employee | 仅全员制度 |
| hr | 全员 + 人力制度 |
| finance | 全员 + 财务制度 |
| it | 全员 + 信息安全制度 |
| admin | 全部 |

> **注意**：演示密码是弱密码，**上线前必须更换**，并删除或禁用不需要的账号。

### 不要做的事

- ❌ 不要把 `.env` 提交到 git
- ❌ 不要把 8000 端口直接暴露到公网
- ❌ 不要在日志里打印 API key（本项目已避免）
- ❌ 不要把 `.env` 打进容器镜像或压缩包分发给他人

---

## 七、为什么没有提供 Docker

本机是 Windows 11 家庭版，Docker Desktop 需要 WSL2 支撑，而当前环境：

- WSL 功能未启用（需要管理员权限 + 重启）
- BIOS 虚拟化状态为关闭（需进 BIOS 设置）

**这是本机环境的限制，不是项目本身不能容器化。**

若要容器化，所需文件很简单：

```dockerfile
FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
EXPOSE 8000
CMD ["python", "app.py"]
```

```bash
docker build -t rag:1.0 .
docker run -d -p 8000:8000 --env-file .env rag:1.0
```

**注意：`.dockerignore` 里必须包含 `.env`，否则密钥会被打进镜像。**

```
.env
__pycache__/
*.pyc
.git/
docs/**/*.docx   # 视需要
```

---

## 八、上线检查清单

- [ ] `python scripts/check_env.py` 全部通过
- [ ] `.env` 权限为 600，且未提交到 git
- [ ] 服务随系统启动（systemd enable）
- [ ] Nginx 反代可用，且已关闭缓冲（流式正常）
- [ ] HTTPS 已配置
- [ ] 加了访问控制（至少 Basic Auth）
- [ ] 用真实文档替换 `docs/` 下的示例文档
- [ ] **重新校准拒答阈值**：`python eval/sweep_threshold.py`，选一个零误拒的值（当前示例语料下是 0.75）
- [ ] 跑一遍 `python eval/evaluate_gating.py 0.75`，确认在新语料上指标正常
- [ ] 把最终阈值写进 `app.py` 的 `RERANK_THRESHOLD`，并在启动日志里打印它
