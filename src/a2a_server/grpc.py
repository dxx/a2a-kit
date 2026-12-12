"""GRPC 相关处理模块"""

import grpc
from collections.abc import AsyncIterable
from contextvars import ContextVar
from typing import Any

from a2a.server.request_handlers import RequestHandler
from a2a.server.request_handlers.grpc_handler import DefaultGrpcServerCallContextBuilder
from a2a.server.context import ServerCallContext
from a2a.server.request_handlers import GrpcHandler
from a2a.compat.v0_3.grpc_handler import CompatGrpcHandler
from a2a.types import a2a_pb2, a2a_pb2_grpc
from a2a.compat.v0_3 import a2a_v0_3_pb2, a2a_v0_3_pb2_grpc

from a2a_common.constants import METHOD_SEND_JSON_RPC_1_0, METHOD_STREAM_JSON_RPC_1_0


# 由鉴权拦截器写入本次 gRPC 调用的可信身份，builder 读取后搬进 state['auth']。
current_grpc_auth: ContextVar[Any | None] = ContextVar(
    "a2a_current_grpc_auth", default=None
)
"""由鉴权拦截器写入本次 gRPC 调用的可信身份，builder 读取后搬进 state['auth']。"""


_current_grpc_method: ContextVar[str | None] = ContextVar(
    "a2a_current_grpc_method", default=None
)
"""使用 ContextVar 在本次 gRPC 调用所属的协程上下文中传递方法名，
避免全局 dict 的并发/内存泄漏问题。每个 RPC 在独立 task 中执行，
因此 ContextVar 天然按调用隔离。
"""


class GRPCStreamingAwareContextBuilder(DefaultGrpcServerCallContextBuilder):
    """在 ServerCallContext.state 中写入本次 gRPC 调用的方法名与可信身份。"""

    def build(self, context: grpc.aio.ServicerContext) -> ServerCallContext:
        server_call_context = super().build(context)
        method = _current_grpc_method.get()
        if method:
            server_call_context.state["method"] = method
        auth = current_grpc_auth.get()
        if auth is not None:
            server_call_context.state["auth"] = auth
        return server_call_context


class StreamingAwareGrpcHandler(GrpcHandler):
    """继承 GrpcHandler，在调用前通过 ContextVar 注入 method 标记。"""

    async def SendMessage(
        self,
        request: a2a_pb2.SendMessageRequest,
        context: grpc.aio.ServicerContext,
    ) -> a2a_pb2.SendMessageResponse:
        token = _current_grpc_method.set(METHOD_SEND_JSON_RPC_1_0)
        try:
            return await super().SendMessage(request, context)
        finally:
            _current_grpc_method.reset(token)

    async def SendStreamingMessage(
        self,
        request: a2a_pb2.SendMessageRequest,
        context: grpc.aio.ServicerContext,
    ) -> AsyncIterable[a2a_pb2.StreamResponse]:
        token = _current_grpc_method.set(METHOD_STREAM_JSON_RPC_1_0)
        try:
            async for item in super().SendStreamingMessage(request, context):
                yield item
        finally:
            _current_grpc_method.reset(token)


class StreamingAwareCompatGrpcHandler(CompatGrpcHandler):
    """继承 CompatGrpcHandler，在调用前通过 ContextVar 注入 method 标记。"""

    async def SendMessage(
        self,
        request: a2a_v0_3_pb2.SendMessageRequest,
        context: grpc.aio.ServicerContext,
    ) -> a2a_v0_3_pb2.SendMessageResponse:
        token = _current_grpc_method.set(METHOD_SEND_JSON_RPC_1_0)
        try:
            return await super().SendMessage(request, context)
        finally:
            _current_grpc_method.reset(token)

    async def SendStreamingMessage(
        self,
        request: a2a_v0_3_pb2.SendMessageRequest,
        context: grpc.aio.ServicerContext,
    ) -> AsyncIterable[a2a_v0_3_pb2.StreamResponse]:
        token = _current_grpc_method.set(METHOD_STREAM_JSON_RPC_1_0)
        try:
            async for item in super().SendStreamingMessage(request, context):
                yield item
        finally:
            _current_grpc_method.reset(token)


def init_grpc_server(grpc_server: grpc.aio.Server, request_handler: RequestHandler):
    """初始化 GRPC 服务"""

    grpc_handler_servicer = StreamingAwareGrpcHandler(
        request_handler, GRPCStreamingAwareContextBuilder()
    )
    a2a_pb2_grpc.add_A2AServiceServicer_to_server(
        grpc_handler_servicer, grpc_server
    )

def init_compat_grpc_server(compat_grpc_server: grpc.aio.Server, request_handler: RequestHandler):
    """初始化 GRPC v0.3 兼容服务"""

    compat_grpc_handler_servicer = StreamingAwareCompatGrpcHandler(
        request_handler, GRPCStreamingAwareContextBuilder()
    )
    a2a_v0_3_pb2_grpc.add_A2AServiceServicer_to_server(
        compat_grpc_handler_servicer, compat_grpc_server
    )
