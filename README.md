# 隐私政策内容合规性检测与智能生成平台

这是一个面向移动应用隐私政策的合规服务原型系统，支持隐私政策文本接入、结构化展示、合规性检测、问题定位编辑、复检对比、报告导出，以及智能条款生成与补全。

## 功能特性

- 文本接入：支持粘贴隐私政策文本，也支持上传 `.txt` / `.md` 文件。
- 结构化展示：按章节和条款拆分隐私政策，便于定位与编辑。
- 合规性检测：覆盖完整性、可读性、模糊性三个维度。
- 分段异步检测：长文本会拆分为多个检测子任务，前端展示进度、耗时、分段数、异常子任务数和已返回问题数。
- 问题定位：点击检测结果表中的问题，可自动跳转到对应原文条款并高亮问题片段。
- 在线编辑与复检：可直接编辑结构化条款，再次检测后自动展示前后对比。
- 报告导出：支持 JSON、HTML 和可读性更强的 PDF 合规报告。
- 智能生成：支持按缺失要点补全条款，或根据描述生成隐私政策草案。

## 技术栈

- 前端：Vue 3、Element Plus、单页 HTML 原型
- 后端：Python `http.server`、OpenAI Python SDK 兼容 DashScope
- PDF：ReportLab
- 模型服务：DashScope 兼容 OpenAI Chat Completions API

## 项目结构

```text
.
├── backend/
│   ├── app.py                         # 后端 HTTP 服务与 API 路由
│   ├── requirements.txt               # Python 依赖
│   ├── prompts/                       # 合规检测与条款生成提示词
│   └── services/
│       ├── compliance_detector.py     # 合规检测、分段检测、兜底规则
│       ├── generator.py               # 智能条款生成
│       ├── llm_client.py              # LLM 客户端
│       ├── pdf_report.py              # PDF 报告生成
│       ├── prompt_loader.py           # Prompt 加载工具
│       └── text_store.py              # 文本读取与上下文截取
├── frontend/
│   └── index.html                     # 前端单页应用
├── .env.example                       # 环境变量示例
├── .gitignore
├── README.md
└── vercel.json
```

## 环境准备

建议使用 Python 3.9+。

```bash
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -r backend/requirements.txt
```

配置环境变量：

```bash
cp .env.example .env
export DASHSCOPE_API_KEY="你的 DashScope API Key"
export LLM_TIMEOUT_SECONDS=45
```

也可以把环境变量写入本地 shell 配置或部署平台的环境变量设置中。

## 本地运行

```bash
python3 backend/app.py
```

默认服务地址：

```text
http://127.0.0.1:9000/
```

## 使用流程

1. 打开首页，进入“合规性检测”工作台。
2. 粘贴或上传隐私政策文本。
3. 点击“结构化展示”，检查章节与条款拆分结果。
4. 点击“执行检测”，等待完整性、可读性、模糊性检测完成。
5. 点击任一检测结果行，系统会切换到“结构化文档”并高亮对应条款或问题片段。
6. 在编辑器中修改条款，点击“保存编辑”。
7. 再次执行检测，系统会基于编辑后的文本复检，并展示前后对比。
8. 在“报告导出”中导出 JSON、HTML 或 PDF 报告。

## API 概览

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `GET` | `/api/health` | 健康检查 |
| `POST` | `/api/upload-text` | 上传粘贴文本 |
| `POST` | `/api/upload-file` | 上传文本文件 |
| `POST` | `/api/compliance/detect` | 同步合规检测 |
| `POST` | `/api/compliance/detect-async` | 创建异步检测任务 |
| `GET` | `/api/compliance/detect-status?job_id=...` | 查询异步检测进度 |
| `POST` | `/api/generation/generate` | 智能生成条款 |
| `POST` | `/api/report/pdf` | 导出 PDF 报告 |

## 合规检测说明

系统会先将隐私政策拆分为多个章节片段，再分别执行可读性与模糊性检测；完整性检测会结合全文进行判断。检测过程中如果某个 LLM 子任务超时、返回结构异常或解析失败，该子任务会自动降级为本地规则检测，不会阻塞整次检测。

前端会动态显示：

- 检测百分比
- 当前检测阶段
- 已完成任务数 / 总任务数
- 分段数
- 已耗时
- 已返回问题数
- 异常子任务数

## 安全说明

- 不要将真实 API Key 写入代码或提交到 GitHub。
- 本项目通过 `DASHSCOPE_API_KEY` 环境变量读取模型服务密钥。
- `backend/uploads/`、`.env`、虚拟环境和缓存目录已加入 `.gitignore`。

## 常见问题

### 检测结束后结果消失

前端已避免自闭合 Element Plus 组件导致的 DOM 解析问题，并采用累积式检测结果合并策略，检测完成后不会清空已返回结果。

### 长隐私政策检测等待时间较长

系统已支持异步分段检测，并展示实时进度。如果 LLM API 长时间不返回，默认 45 秒超时后会降级为本地规则检测。可以通过 `LLM_TIMEOUT_SECONDS` 调整超时时间。

### PDF 导出失败

请确认已安装依赖：

```bash
python3 -m pip install -r backend/requirements.txt
```

PDF 导出依赖 `reportlab`。

## 许可

本项目用于隐私政策合规检测与智能生成原型验证，可根据业务需要继续扩展规则库、模型提示词和报告模板。
