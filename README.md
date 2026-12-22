<div align="center">
  <img src="front/public/logo.jpg" width="128" alt="AIGCNovel logo" />

  <h1>AIGCNovel</h1>

  <p><strong>AI 驱动的视觉小说创作与发行平台</strong><br />
  从一段小说文本，到可玩、可发布、可统计的互动叙事作品</p>

  <p>
    <a href="https://github.com/Xihe-51/AIGCNovel/actions/workflows/ci.yml"><img src="https://github.com/Xihe-51/AIGCNovel/actions/workflows/ci.yml/badge.svg" alt="CI" /></a>
    <img src="https://img.shields.io/badge/Vue-3.3-42b883?logo=vue.js&logoColor=white" alt="Vue 3" />
    <img src="https://img.shields.io/badge/Flask-3-000000?logo=flask&logoColor=white" alt="Flask" />
    <img src="https://img.shields.io/badge/MySQL-8-4479A1?logo=mysql&logoColor=white" alt="MySQL 8" />
    <img src="https://img.shields.io/badge/TypeScript-5.2-3178C6?logo=typescript&logoColor=white" alt="TypeScript" />
  </p>
</div>

***

## 这是什么

AIGCNovel 是一个面向\*\*中文视觉小说（Galgame）\*\*的一体化创作平台。它把「写剧本 → 配素材 → 调演出 → 试玩校验 → 发布上架」串成一条流水线，核心是把叙事内容当成结构化数据（IR）来管理，而不是堆一堆图片和文本文件。

平台由两部分组成：

- **创作端**：场景编辑器、剧情图、变量与条件系统、立绘舞台、素材库、AI 生成、版本与发布。

- **运行时**：一个可独立打包的播放器，支持存档、分支、成就、图鉴、多语言、多周目继承，也能导出成纯静态网页离线运行。

当你把一份小说或剧本丢进「导入小说」，后端会先解析成 AST，跑一轮静态诊断（未定义标签、自环分支、资源路径可疑、未绑定角色……），确认无误后再一次性写库，并把源文本、诊断结果和 source map 一起存档，方便回溯。

## 主要能力

### 创作端

| 模块    | 能力                                                              |
| ----- | --------------------------------------------------------------- |
| 项目管理  | 新建/复制/删除项目、封面、标签、搜索、统计看板、整体导出                                   |
| 场景编辑  | 对白/旁白/选项节点、演出指令、效果、条件、场景锁、快捷键、撤销重做                              |
| 立绘舞台  | 拖拽摆位、图层顺序、尺寸缩放、表情与服装差分、轻动态立绘、抠图上传                               |
| 剧情结构  | 剧情图编辑器（节点/连线/手势）、章节管理、分支路径、变量系统、术语表                             |
| 角色系统  | 角色卡、立绘组（差分）、批量配音、音色导演                                           |
| 导入小说  | 小说/剧本 → AST → 诊断报告 → 一次性落库（章节/场景/节点/角色/分支）                      |
| AI 助手 | 文本续写与生成、图像生成（通义 / 本地 SD）、配乐（火山 / MusicGen）、TTS 配音、RAG 人设检索、会话记忆 |
| 质量工具  | 剧情巡检、全分支自动试玩与回归、覆盖率、条件调试器、试玩埋点与数据报告                             |
| 发布运营  | 版本快照与回滚、发布向导、公开更新日志、静态网页导出、玩家存档                                 |

### 播放器运行时

- 打字机文本、历史回顾、自动/快进、语音与 BGM/音效混音（淡入 + 语音闪避）

- 变量与条件求值、分支跳转、标签跳转、章节快捷跳转、路线图鉴

- 存档槽位、继续游戏、已读记录、成就、CG 图鉴、结局收集

- 多语言界面（简体中文 / 繁体中文 / English / 日本語）

- 多周目继承（变量 `persist` + 玩家 `project_meta`）

- 键盘、手柄、触屏操作，内置调试面板

- 在 `front/` 运行 `npm run build:player` 生成 `dist-player/`，再从作品列表导出静态网页包。解压后可部署到静态 HTTP 服务的子目录。导出时会列出缺失、空白或无法打包的本地素材，补齐后再试。第三方链接保留原地址，离线使用前请先将外链素材导入项目。
- 作品列表的「导出 JSON 包」用于备份可编辑的工程。v2 会保留章节、场景锁、演出、成就、译文、角色音色、变量绑定与跨周目设置、皮肤和术语。仍可导入 v1 工程。副本默认私有，重新分配所有剧情编号，不继承成员、玩家进度、版本历史和市场引用计数。
- JSON 包保存素材地址，不内嵌媒体文件。在原服务器用同一账号导入时，本人的项目素材会复制到新目录。不同服务器、不同账号或原文件丢失时，请按导入提示到素材库补传缺失文件。旧副本也可以直接替换引用原项目的素材，替换只更新副本的草稿。

### 全分支试玩与按结局导出

- 在创作页打开「质量 → 自检 → 全分支试玩」。报告按已保存的剧本和变量初始值推演，列出各结局的一条最短走法、卡点、自动跳转受阻和未覆盖内容。点击选项或节点可以回到对应台词。重复经过同一个选项时，每次选择都会单独记录。
- 推演会检查场景锁、台词和分支条件、数值变化与结局顺序。它不读取玩家存档，也不模拟点击耗时、读者行为或跨周目继承。剧情图的结构回路检查和发布规则保持独立，试玩中有出口的回路也可能触发发布检查。
- 推演至少允许 3,000 个状态和 24,000 次转移，长篇会随节点数提高上限。超过预算时报告会标注结果不完整，不判定无出口循环。存在回路或推演未完成时，路线总数显示为「—」。每类最多展示 60 条，单条走法最多展示前 16 次选择。
- 在作品列表中导出主线小说、有声剧脚本或分镜脚本 DOCX，可以指定结局或留空。指定结局时按推演得到的完整路线导出，找不到该结局会说明原因。留空时每次选择第一个可走的选项，主线陷入循环时会提示更换路线。

## 技术栈

| 层      | 选型                                                                           |
| ------ | ---------------------------------------------------------------------------- |
| 前端     | Vue 3 + TypeScript + Vite 4 + Vue Router 4 + Element Plus + ECharts + Vitest |
| 后端     | Flask 3 + Flask-SQLAlchemy + Flask-JWT-Extended + Flask-Cors                 |
| 存储     | MySQL 8（`utf8mb4`）、Redis（缓存与 Celery broker，可选）                               |
| 异步     | Celery（`ASYNC_ENABLED=false` 时自动同步回退）                                        |
| 生成式 AI | Ollama（本地文本）/ DeepSeek（云端文本）、通义万相 / 本地 Stable Diffusion、火山引擎 TTS / MusicGen  |
| 上下文    | LangChain 会话记忆 + FAISS 向量库（角色人设检索）                                           |

## 快速开始

### 环境要求

| 依赖      | 版本                   | 说明              |
| ------- | -------------------- | --------------- |
| Python  | 3.11+（开发环境实测 3.13.9） | 后端              |
| Node.js | 18+（开发环境实测 20.x）     | 前端              |
| MySQL   | 8.x                  | 必须              |
| Redis   | 7.x                  | 可选，缺失时缓存与异步自动降级 |
| Ollama  | 可选                   | 本地文本生成与向量嵌入     |

### 1. 启动后端

```powershell
cd back
python -m venv .venv
.\.venv\Scripts\activate

# 最小可用依赖（不含本地大模型推理栈）
pip install flask flask-sqlalchemy flask-cors flask-jwt-extended flask-migrate `
  pymysql python-dotenv redis celery requests pillow psutil python-docx langchain `
  langchain-community langchain-ollama faiss-cpu pytest

copy .env.example .env
# 打开 .env，至少填写 DB_USER / DB_PASSWORD / SECRET_KEY
```

建好数据库：

```sql
CREATE DATABASE aigc DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
```

启动：

```powershell
.\.venv\Scripts\python.exe manage.py
# 服务地址 http://127.0.0.1:8088
```

开发环境默认通过 `db.create_all()` 补齐缺失的表。已有表结构需要按迁移历史升级。

#### 已有数据库升级

先备份数据库及 `back/static`。在 `back` 目录激活虚拟环境，确认 `.env` 指向要升级的数据库。以下命令适用于已由 Alembic 管理、当前版本为 `7b5c1d9e4a20`、`4f2dac9be731`、`d23c6a87be94` 或 `c8f6e2a413bd` 的库，在启动新版服务前执行。

```powershell
$env:AUTO_CREATE_TABLES = "false"
python -m flask --app manage:app db current
python -m flask --app manage:app db upgrade
python -m flask --app manage:app db current
```

本次迁移先增加成就归档字段（`4f2dac9be731`），再解除已读、结局进度对草稿行的外键依赖（`d23c6a87be94`），保留玩家和作品约束。玩家进度若仍引用仅在发布版中存在的节点或结局，降级前要先恢复对应的草稿行。

升级到 `c8f6e2a413bd` 后，编辑器会跟踪改稿前已有的配音和逐句译文。单条保存、保存全场和全局替换都会保留原资源，分别标记需要校对的配音和语种。撤回原文、确认保留、更新或移除对应资源可解除相应提示。发布检查会提醒作者，允许确认后继续发布。迁移不会推测历史录音或译文是否匹配，降级会丢失校对标记。

升级到 `42d395eac6bf` 后，草稿试玩与正式阅读的存档、已读、跨周目变量、成就、结局和音乐解锁独立保存。已有云端记录保留在正式阅读区。降级前如有试玩记录，迁移会停止，以免合并同名存档造成数据丢失。请同时更新前后端，并重新生成需要使用新播放器的静态包。

浏览器按账号或访客、播放模式和作品分开保存进度，静态包按部署目录与作品区分。旧的本地进度缺少归属信息，会保留在原键下，不再自动载入。登录用户仍可在正式版的读档面板取回已有云存档。

如果旧库由 `create_all()` 建表且 `db current` 没有版本号，请先在备份副本中核对现有结构与历史迁移。仅在结构与 `7b5c1d9e4a20` 一致时执行 `python -m flask --app manage:app db stamp 7b5c1d9e4a20` 登记基线，再运行升级。直接对已有表重放建库迁移会报错。

> 默认关闭热重载（`watchdog` 会监视整个 `site-packages`，加载 torch 时误触发重载会直接 crash）。改完 Python 代码请手动重启，或临时设置 `FLASK_USE_RELOADER=1`。

### 2. 启动前端

```powershell
cd front
npm install
npm run dev
# http://localhost:5174（5173 常被其它服务占用，因此 strictPort 固定在 5174）
```

首次进入 `/login` 注册一个账号即可开始创建项目。

> 后端地址硬编码在 `front/src/utils/request.ts` 的 `BASE_URL`（默认 `http://127.0.0.1:8088`）。后端换地址或端口时记得同步修改。

### 3. 可选：Redis 与异步任务

`back/.env` 里保持 `CACHE_ENABLED=false`、`ASYNC_ENABLED=false` 时系统完全可用（用于本机开发）：

- 缓存不可用会打日志 `[cache] Redis 不可达，已降级为无缓存`，并在响应里跳过缓存命中；

- broker 不可用时 AI 任务走同步回退，接口仍能返回结果。

想开启的话：

```powershell
docker run -d --name aigc-redis -p 6380:6379 --restart unless-stopped redis:7-alpine
```

然后把 `.env` 中 `CACHE_ENABLED` / `ASYNC_ENABLED` 置为 `true`，并运行 `back/start_worker.bat` 启动 Celery worker。

### 4. 可选：本地生成式 AI

- **文本**：安装 [Ollama](https://ollama.com/)，`ollama pull qwen2.5:7b`，`TEXT_BACKEND=ollama`。

- **人设检索**：`ollama pull nomic-embed-text`，`RAG_ENABLED=true`。

- **本地出图**：把 SD1.5 权重放到 `back/.models/`（`Counterfeit-V2.5_fp16.safetensors` + `lcm-lora-sdv1-5.safetensors`），`IMAGE_BACKEND=local`。默认 CPU 推理并带可用内存守卫（低于阈值直接拒绝加载）。

- **本地配乐**：`MUSIC_BACKEND=musicgen`，权重放 `back/.models/musicgen-small`。

- 云端后端（DeepSeek / 通义 / 火山）在 `.env` 填对应密钥即可，留空则不启用。

权重与 `*.safetensors` 不入库（见 `.gitignore`），需要自行下载。

## 剧本语法

「导入小说」支持两种输入：**纯小说文本** 和 **带演出指令的剧本**。纯文本不含 `@` 指令时，按标题/场景/对白/旁白解析，行为与早期版本一致。

```text
# 第一章 雨夜
## 场景：旧公寓

@bg /static/bg/rain-night.jpg
@bgm /static/bgm/suspense.mp3

【旁白】雨点砸在生锈的窗框上。
林瑶：「你终于来了。」
@show 林瑶 28

@label 分歧
@choice
- 相信她 -> 信任线
- 转身离开 -> 离开线

#信任线
林瑶：「……谢谢。」
@jump 收尾
```

| 语法                               | 含义                     |
| -------------------------------- | ---------------------- |
| `# 标题`                           | 章节                     |
| `## 标题`（`###`/`####` 同理）         | 场景                     |
| `第N章` / `第N场` / `场景：xxx`         | 中文章节与场景标题              |
| `姓名：「台词」` / `姓名：“台词”` / `姓名：台词`  | 角色对白                   |
| `【旁白】内容` / `旁白：内容`               | 旁白                     |
| `@bg <路径>`                       | 背景图（建议以 `/` 开头的资源路径）   |
| `@bgm <路径>` / `@sound <路径>`      | 背景音乐 / 音效              |
| `@show 角色名 [立绘id]` / `@hide 角色名` | 立绘显示 / 隐藏              |
| `@wait <毫秒>`                     | 停顿                     |
| `@label 标签名` / `#标签名`            | 定义跳转标签                 |
| `@jump 标签名`                      | 跳转                     |
| `@choice` + `- 选项 -> 标签`         | 分支选项（支持 `->` `→` `=>`） |

解析后会产出三级 AST（章节 → 场景 → 节点）和诊断列表：

| 诊断码                           | 级别      | 含义                                              |
| ----------------------------- | ------- | ----------------------------------------------- |
| `unresolved_label`            | error   | `@jump` / 选项指向了不存在的标签                           |
| `self_loop_branch`            | warning | 分支目标与起点是同一节点，已被忽略                               |
| `directive_asset_suspect`     | warning | `@bg`/`@bgm`/`@sound` 的值不像资源路径（不含 `/`），播放时会加载失败 |
| `unbound_character`           | warning | 对白说话人不在项目角色表中                                   |
| `directive_unbound_character` | warning | `@show`/`@hide` 引用的角色不存在，指令被跳过                  |
| `too_many_directives`         | warning | 单节点立绘图层数超上限                                     |
| `avatar_not_found`            | warning | 指定的立绘 id 不存在，已回退默认立绘                            |

预览接口不会写库，确认诊断无误后再点「写入」，编译结果会连同源文本与诊断一起存进 `project_sources`。

## 测试与质量门禁

```powershell
# 后端单测（在 back/ 目录下执行）
cd back
.\.venv\Scripts\python.exe -m pytest tests -q

# 前端
cd front
npm run type-check     # vue-tsc 类型检查
npm run test:run       # Vitest 全量单测
npm run verify         # type-check + test:run
npm run build          # 生产构建
npm run build:player   # 播放器静态发布包（dist-player/）
```

`docs/_src/` 下的 E2E 脚本（`test_batch12_e2e.py` \~ `test_batch16_e2e.py`、`test_audit_e2e.py` 等）会真实写入 MySQL 并调用 AI 服务，依赖本地全量环境，因此**不在 CI 中运行**，请在开发机上手动执行；其中 `test_music_voice_paths.py` 是离线契约脚本，CI 会跑。

## 持续集成

[`.github/workflows/ci.yml`](.github/workflows/ci.yml) 做的是最小回归门禁：

- **frontend**：`npm ci` → `npm run build`（类型检查 + 生产构建）

- **backend**：`python -m compileall` 全量语法门禁 → `test_music_voice_paths.py` 离线路径契约

需要 MySQL / Redis / Ollama / 大模型权重的端到端用例不进入 CI。
