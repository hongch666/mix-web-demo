from fastapi import APIRouter

from .aiAdmin import router as aiAdminRouter
from .aiChat.aiChatRouter import router as aiChatRouter
from .aiHistory.aiHistoryRouter import router as aiHistoryRouter
from .algorithm.algorithmRouter import router as algorithmRouter
from .analyze.analyzeRouter import router as analyzeRouter
from .apiLog.apiLogRouter import router as apiLogRouter
from .generate.generateRouter import router as generateRouter
from .graphSearch import router as graphSearchRouter
from .mcpAdmin import router as mcpAdminRouter
from .task import router as taskRouter
from .test.testRouter import router as testRouter
from .user.userRouter import router as userRouter
from .vectorSearch import router as vectorSearchRouter

# 所有路由列表
routers: list[APIRouter] = [
    analyzeRouter,
    apiLogRouter,
    aiChatRouter,
    generateRouter,
    testRouter,
    taskRouter,
    aiAdminRouter,
    mcpAdminRouter,
    aiHistoryRouter,
    userRouter,
    graphSearchRouter,
    vectorSearchRouter,
    algorithmRouter,
]

__all__: list[str] = [
    "routers",
    "userRouter",
    "aiChatRouter",
    "analyzeRouter",
    "generateRouter",
    "aiAdminRouter",
    "mcpAdminRouter",
    "aiHistoryRouter",
    "apiLogRouter",
    "testRouter",
    "taskRouter",
    "graphSearchRouter",
    "vectorSearchRouter",
    "algorithmRouter",
]
