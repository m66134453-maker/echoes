# Echoes · 播客与研究每日追踪

完全免费、无需服务器、每天北京时间早上 08:00 自动更新的个人播客追踪网站。

## 零代码 4 步上线指南

1. **上传文件到 GitHub**
   - 注册/登录 [GitHub](https://github.com/)，点击右上角 `+` → `New repository`，取名 `echoes`，设为 `Public`，点击 `Create repository`。
   - 点击页面上的 `uploading an existing file`，把解压后的所有文件和文件夹（包括 `.github` 文件夹）全部拖进去，点击底部的 `Commit changes`。

2. **填入免费的 Gemini API 密钥**
   - 打开 [Google AI Studio](https://aistudio.google.com/apikey) 免费创建一个 API Key 并复制。
   - 回到你的 GitHub 仓库，点击顶部的 `Settings` → 左侧 `Secrets and variables` → `Actions` → `New repository secret`。
   - Name 填：`GEMINI_API_KEY`，Secret 粘贴刚才复制的密钥，点击 `Add secret`。

3. **开启免费网站**
   - 在同一个 `Settings` 页面，点击左侧 `Pages`。
   - 在 `Branch` 下拉框选 `main`，点 `Save`。等待约 1 分钟，页面顶部就会出现你的专属网址（`https://你的用户名.github.io/echoes/`）。

4. **触发第一次抓取**
   - 点击仓库顶部的 `Actions` → 左侧 `Daily Echoes Feed Update` → 右侧 `Run workflow` → 绿色按钮 `Run workflow`。
   - 等待约 1 分钟跑完，刷新你的网址即可看到最新抓取的播客摘要！之后每天早上 08:00 它会自动更新。
