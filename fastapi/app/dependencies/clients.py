from typing import Annotated

from fastapi import Depends

from app.internal.clients import (
    GozeroClient,
    NestjsClient,
    SpringClient,
    get_gozero_client,
    get_nestjs_client,
    get_spring_client,
)


def provide_gozero_client() -> GozeroClient:
    """装配 GoZero 客户端单例（内部已注入 gRPC 客户端底座）"""
    return get_gozero_client()


def provide_nestjs_client() -> NestjsClient:
    """装配 NestJS 客户端单例（内部已注入 gRPC 客户端底座）"""
    return get_nestjs_client()


def provide_spring_client() -> SpringClient:
    """装配 Spring 客户端单例（内部已注入 gRPC 客户端底座）"""
    return get_spring_client()


GozeroClientDep = Annotated[GozeroClient, Depends(provide_gozero_client)]
NestjsClientDep = Annotated[NestjsClient, Depends(provide_nestjs_client)]
SpringClientDep = Annotated[SpringClient, Depends(provide_spring_client)]
