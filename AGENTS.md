# AGENTS.md

本文件为在本仓库工作的 AI / 开发者提供上下文与约定。

## 项目简介

基于 `a2a-sdk` 的 A2A 协议客户端/服务端集成库，支持 JSON-RPC、REST/JSON、gRPC，兼容协议 1.0 与 0.3。

## 目录结构

```
src/
├── a2a_common/   # 协议常量与公共组件
├── a2a_client/   # 客户端模块
└── a2a_server/   # 服务端模块
examples/         # 各协议 / 框架示例
tests/            # pytest 测试
```

采用 src layout。新增模块需放入对应包，并更新该包 `__init__.py` 的导入与 `__all__`。

## 环境与命令

- Python >= 3.12，依赖由 `uv` 管理（见 `uv.lock`）。
- 安装依赖：`uv sync --group dev`（跑 examples 额外加 `--group examples`）。
- 运行测试：`uv run pytest -q`；指定文件：`uv run pytest tests/server/test_server_agent.py -v`。
- 已激活 `.venv` 时可用：`.venv/bin/python -m pytest -q`。

已知问题：`tests/server/test_server_agent.py::TestA2AServerAgentLifecycle` 有 2 个用例在当前基线即失败，与一般业务改动无关。

## 代码约定

- 注释与 docstring 使用中文。
- 保持现有风格：类型注解、`async/await`、protobuf / pydantic 模型。
- 不提交 secrets；示例中的 token 仅用于演示。

## 关键设计

- **Converter 模式**：请求/响应格式转换。
- **Context 模式**：HTTP header / gRPC metadata 通过 `ServerCallContext.state` 传递。
  - `state['headers']` / `state['grpc_context']` → `RequestContext.header_parameters`（客户端原始值，**不可信**）。
  - `state['auth']` → `RequestContext.auth`（服务端鉴权后的**可信身份**）。
  - `state['method']` → 区分 invoke / stream。
  - `tenant` 来自请求体（客户端声明），**不可用于鉴权**。
- **gRPC 每调用状态**：method / auth 使用 `ContextVar` 传递（`src/a2a_server/grpc.py`）。不要用全局 `dict` 以 `id(context)` 为 key 存储，会导致并发串号与内存泄漏。
- **RunnableAgent 抽象**：业务逻辑与 A2A 协议解耦，实现 `invoke()` / `stream()`。
- **多副本部署**：需配置 `shared_storage`（task store + 跨副本 event stream）。

## 修改 gRPC 相关代码时

- `method` 由 `StreamingAwareGrpcHandler` / `StreamingAwareCompatGrpcHandler` 在 `SendMessage` / `SendStreamingMessage` 中写入 `ContextVar`，再由 `GRPCStreamingAwareContextBuilder` 搬进 `state['method']`。
- `auth` 由鉴权拦截器写入 `current_grpc_auth`，builder 读取后写入 `state['auth']`。
- v0.3 兼容服务复用同一个 builder，改动需同时覆盖 `GrpcHandler` 与 `CompatGrpcHandler` 两条路径。
