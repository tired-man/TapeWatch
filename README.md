# TapeWatch · 全市场智能盯盘系统

TapeWatch 是一个面向全市场（**A 股 / 美股 / 港股 / 加密货币 / 期货外汇**）的实时盯盘与 AI 异动归因系统，采用 **Python 3.12 异步核心引擎 + React 专业多屏看板 + Tauri v2 桌面极简悬浮窗** 架构。

## 核心能力

- **跨市场统一数据总线**：内置 `TradingSessionManager` 自动识别各市场盘前、连续竞价、午休、盘后及 7x24 状态；提供 Binance 公共 WebSocket、东财/公开行情轮询框架以及**高拟真多市场回放模拟器**（休市期间也能一键演示大单扫货、挂单墙撤单、炸板预警与突发快讯）。
- **盘口逐笔异动引擎 (`TapeEngine`)**：基于 `deque` 滑动时间窗实时检测主力大单扫货 (`LARGE_SWEEP`)、冰山拆单 (`ICEBERG_ORDER`)、巨额挂单墙撤单欺骗 (`BOOK_WALL_SPOOF`)、A 股涨停封单骤减炸板 (`LIMIT_SEAL_CHANGE`)、极速拉升/跳水 (`RAPID_MOVE`) 与量比突刺。
- **流式技术指标 (`TechnicalEngine`)**：实时增量合成 1m/5m/15m/1h K 线，计算日内锚定 `VWAP`（含标准差通道）、`EMA(9/21/60)`、`RSI(14)`、`MACD`、`ATR(14)`、布林带挤压与自定义支撑/阻力位突破告警。
- **事件驱动 AI 异动归因 (`AIAttributionEngine`)**：内置 4 套专业级 System Prompts（见 `backend/engines/prompts.py`），在 `P0/P1` 异动时结合 20 分钟关联快讯与技术位置输出结构化归因与假突破风险评估（未配置 LLM Key 时自动优雅降级为确定性规则归因）。
- **持仓风控与多渠道分级告警 (`PortfolioRiskEngine` + `AlertHub`)**：实时计算跨市场持仓浮盈、距止损距离与 ATR 移动止损击穿 (`P0`)；支持指纹冷却去重与 Telegram / 飞书 / 钉钉 / Bark 异步推送。
- **双形态前端**：
  - `/`：Web 专业多屏看盘工作台（支持 **红涨绿跌 / 绿涨红跌** 一键切换、Lightweight Charts K 线叠加大单信号打点、OrderBook 深度条与逐笔瀑布流）。
  - `/overlay`：桌面极简透明置顶悬浮窗（支持透明度调节、鼠标穿透、`Alt+Space` 老板键一键隐藏与 `P0/P1` 异动抽屉提醒）。

## 快速启动

### 1. 启动后端核心引擎
```bash
cp .env.example .env
python3 -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt
uvicorn backend.main:app --host 0.0.0.0 --port 8765 --reload
```

### 2. 启动前端 Web 看板与悬浮窗预览
```bash
cd frontend
npm install
npm run dev
```
- 完整专业看盘看板：`http://localhost:5173/`
- 桌面极简悬浮窗预览：`http://localhost:5173/overlay`

### 3. 运行 Tauri v2 桌面端（需本机安装 Rust 工具链与系统 WebView 依赖）
```bash
cd src-tauri
cargo tauri dev
```

### 4. 运行后端单元测试
```bash
.venv/bin/pytest -v
```