# 平台部署包

本文件夹是可独立运行的本地部署包，包含 Streamlit 应用、331 格展示数据、地图预览、参数配置、依赖清单和操作文档。它不包含数 GB 的原始多光谱影像，也不需要连接原项目的 `outputs/` 目录。

## 启动平台

Windows 安装 Python 3.12 后，首次使用请在本文件夹打开 PowerShell，创建虚拟环境并安装依赖：

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-platform.txt
```

完成安装后，双击 `Visualization.cmd` 启动应用并打开浏览器。终端需保持打开，按 `Ctrl+C` 停止服务。以后再次启动时直接双击即可。

也可以在 PowerShell 中直接启动：

```powershell
.\.venv\Scripts\python.exe -m streamlit run app/streamlit_app.py --server.address 127.0.0.1 --server.port 8501 --server.headless false
```

项目配置已关闭 Streamlit 首次启动的 Email 提示，并设置自动打开浏览器。默认只绑定 `127.0.0.1`，用于本机访问。

## 主要内容

- `app/`：界面代码、331 格网格数据和 12 个显示图层预览。
- `src/m3m/`：平台计算、管理建议、数据读取、可视化和语言切换代码。
- `data_notes/`：观测目录、处方参数及计算说明。
- `.streamlit/config.toml`：主题、浏览器统计和服务器设置。
- `requirements-platform.txt`：运行依赖。
- `tests/` 与 `requirements-platform-dev.txt`：pytest 自动化测试代码及测试运行依赖。
- `docs/`：用户手册、功能测试报告和本包部署指南。

## 运行自动化测试

部署包启动并安装运行依赖后，在本文件夹执行：

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-platform-dev.txt
.\.venv\Scripts\python.exe -m pytest -v
```

需要重建展示资源时，须回到完整研究项目及原始处理成果；本部署包只提供运行所需的预生成轻量数据。
