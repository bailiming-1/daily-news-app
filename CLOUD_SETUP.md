# 云端 24/7 全自动部署与 Muse HTTP POST 联动指南

本指南只需 **3–5 分钟**，即可将「反重力 × Muse 联合情报早报」PWA App 免费托管到 **GitHub Pages**，实现：
- **电脑晚上完全关机也能自动运行**；
- **Muse 每天 08:15 刷完简报后通过 HTTP POST 即时触发云端双源融合并发布到 App**（同时每天 08:25 有云端定时兜底）；
- **零 Google API Key 当天就能跑通**（内置公开权威 RSS + 实时 GitHub Trending 免费直采），后续随时填入免费的 `GEMINI_API_KEY` 即可一键升级为全中文 AI 深度汇总与「高价值信息差」分析；
- 融合发布完成后，通过 **PushPlus** 给个人微信弹一条极简轻提醒直达手机 App。

---

## 第 1 步：在 GitHub 新建仓库并推送本地代码

1. 登录 GitHub，点击右上角 **+** → **New repository**，仓库名填例如 `daily-news-app`（建议设为 **Public**，因为 GitHub 免费账号的 GitHub Pages 需要 Public 仓库；仓库里**不包含任何密钥**，所有密钥均存在 GitHub 加密 Secrets 中）。
2. 在本机 PowerShell 中进入项目目录并推送（将下方 `<你的GitHub用户名>` 替换为你的真实用户名）：

```powershell
cd C:\Users\888\.gemini\antigravity\scratch\daily-news-app
git add .
git commit -m "feat: init Antigravity x Muse daily briefing PWA"
git remote add origin https://github.com/<你的GitHub用户名>/daily-news-app.git
git push -u origin main
```

---

## 第 2 步：开启 GitHub Pages（免费 HTTPS 手机 App 地址）

1. 打开你的 GitHub 仓库 → 顶部 **Settings** → 左侧 **Pages**。
2. 在 **Build and deployment → Source** 下拉菜单中，选择 **GitHub Actions**。
3. 稍后首次运行工作流后，你的专属早报 App 网址即为：
   `https://<你的GitHub用户名>.github.io/daily-news-app/`

---

## 第 3 步：配置 GitHub Secrets（按需填写，均加密存储）

打开仓库 **Settings → Secrets and variables → Actions → New repository secret**：

1. **`PUSHPLUS_TOKEN`**（推荐填写）：填入你之前申请好的 PushPlus Token，云端发布完 App 后会自动给你的个人微信发一条带 Top 3 导读与 App 链接的轻提醒。
2. **`GEMINI_API_KEY`**（可选，零 Key 也能先跑）：
   - **不填也能享受免费 AI 二次精编**：工作流已内置 `models: read` 权限，自动调用 **GitHub Models 免费内置推理**（`openai/gpt-4.1-mini` / `openai/gpt-4o-mini`）在双源合并后自动完成语义级去重、错分纠偏、去机翻腔润色与「🤖 AI 总编今日综述」，无需额外密钥或绑卡；
   - **也支持自带模型 Key**：填入免费的 `GEMINI_API_KEY`（https://aistudio.google.com/apikey ）可同时解锁云端 AI 联网采集 + Gemini 二次精编；或配置 `AI_API_KEY`（配合仓库 Variables 里的 `AI_BASE_URL` / `AI_MODEL`）接入 DeepSeek、通义千问等任意 OpenAI 兼容模型。

---

## 第 4 步：给 Muse 创建一个最小权限 GitHub Token 并发送联动指令

### 4.1 创建最小权限 Fine-Grained Token（最安全）
1. 打开 https://github.com/settings/personal-access-tokens/new
2. **Token name**：填 `muse-briefing-dispatch`
3. **Repository access**：选 **Only select repositories** → 只勾选 `daily-news-app` 这一个仓库。
4. **Permissions → Repository permissions**：
   - 将 **Contents** 设为 **Read and write**（触发 `repository_dispatch` 所需权限，其余权限全部保持 No access）。
5. 点击 **Generate token** 并复制生成的 Token（以 `github_pat_` 开头）。

### 4.2 直接复制发给 Muse 的 HTTP POST 联动指令
将下面模板中的 `<你的GitHub用户名>` 和 `<你的github_pat_Token>` 替换后，直接发给 **Muse**：

> 你每天 08:15 跑完 `Mei ri zi xun jian bao daily refresh` 每日资讯简报后，请立刻发起一次 HTTP POST 请求，把今天的简报推送给我的云端早报 App 自动融合发布：
> - **Method**: `POST`
> - **URL**: `https://api.github.com/repos/<你的GitHub用户名>/daily-news-app/dispatches`
> - **Headers**:
>   - `Accept: application/vnd.github+json`
>   - `Authorization: Bearer <你的github_pat_Token>`
>   - `X-GitHub-Api-Version: 2022-11-28`
>   - `Content-Type: application/json`
> - **JSON Body**:
>   ```json
>   {
>     "event_type": "muse-briefing",
>     "client_payload": {
>       "date": "<今天北京时间 YYYY-MM-DD>",
>       "text": "<今天 Muse 每日资讯简报完整正文>"
>     }
>   }
>   ```
> 只要返回 HTTP `204 No Content` 就代表投递成功，云端会在约 1 分钟内完成双源融合并更新我的手机 App。

---

## 第 5 步：手机上安装成独立 App（PWA）

1. 在仓库 **Actions** 页面点击 **Daily Briefing & Muse Fusion → Run workflow** 手动试跑一次，等绿勾完成后确认 Pages 网址可正常访问。
2. 用手机浏览器（iPhone 用 **Safari**，Android 用 **Chrome / Edge / 系统浏览器**）打开：
   `https://<你的GitHub用户名>.github.io/daily-news-app/`
3. 点浏览器菜单里的 **「添加到主屏幕」**，手机桌面就会出现专属的 **「每日早报」** App 图标，全屏打开、支持深浅色与离线阅读，晚上关电脑早上也能准点看到双源联合早报！
