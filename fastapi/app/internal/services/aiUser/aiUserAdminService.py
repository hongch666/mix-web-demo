import asyncio
from functools import lru_cache
from typing import Literal

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import Messages
from app.core.errors import BusinessException
from app.internal.cache import AiUserConfigCache
from app.internal.clients import SpringClient
from app.internal.crud import AiUserConfigMapper
from app.internal.models import AiUserConfig
from app.internal.schemas import (
    AiModelCreate,
    AiUserConfigData,
    AiUserCreate,
    AiUserItem,
    AiUserPage,
    AiUserProfile,
    AiUserUpdate,
)


class AiUserAdminService:
    """协调 Spring AI 用户资料与 FastAPI 模型配置写入"""

    def __init__(
        self, spring: SpringClient, mapper: AiUserConfigMapper, cache: AiUserConfigCache
    ) -> None:
        self._spring = spring
        self._mapper = mapper
        self._cache = cache

    async def list_users(
        self,
        db: AsyncSession,
        keyword: str,
        enabled: int | None,
        configured: bool | None,
        page: int,
        size: int,
    ) -> AiUserPage:
        config_rows, users = await asyncio.gather(
            self._mapper.list_all(db), self._spring.get_ai_users()
        )
        configs = {row.user_id: row for row in config_rows}
        items = []
        for user in users:
            user_id = user["id"]
            config = configs.get(user_id)
            if configured is not None and configured != (config is not None):
                continue
            if enabled is not None and (config is None or config.enabled != enabled):
                continue
            if not any(
                keyword.casefold() in value.casefold()
                for value in (user["name"], config.service_key if config else "")
            ):
                continue
            data = (
                AiUserConfigData.model_validate(config).model_dump(
                    exclude={"id", "user_id"}
                )
                if config
                else {}
            )
            items.append(
                AiUserItem(
                    **AiUserProfile.model_validate(user).model_dump(),
                    user_id=user_id,
                    name=user["name"],
                    configured=config is not None,
                    config_id=config.id if config else None,
                    **data,
                )
            )
        items.sort(
            key=lambda item: (not item.configured, item.sort_order or 0, item.user_id)
        )
        start = (page - 1) * size
        return AiUserPage(total=len(items), items=items[start : start + size])

    async def create(self, db: AsyncSession, request: AiUserCreate) -> AiUserConfigData:
        profile = request.model_dump(
            include={"name", "email", "img", "signature"}, exclude_none=True
        )
        user = await self._spring.create_ai_user(profile)
        return await self._create_config(
            db, user["id"], AiModelCreate.model_validate(request.model_dump())
        )

    async def create_config(
        self, db: AsyncSession, user_id: int, request: AiModelCreate
    ) -> AiUserConfigData:
        await self._require_ai_user(user_id)
        return await self._create_config(db, user_id, request)

    async def _create_config(
        self, db: AsyncSession, user_id: int, request: AiModelCreate
    ) -> AiUserConfigData:
        row = AiUserConfig(user_id=user_id, **request.model_dump())
        db.add(row)
        return await self._save(db, row)

    async def update(
        self, db: AsyncSession, user_id: int, request: AiUserUpdate
    ) -> AiUserConfigData:
        row = await self._require_config(db, user_id)
        profile_fields = {"email", "img", "signature"}
        profile = request.model_dump(
            include=profile_fields, exclude_unset=True, exclude_none=True
        )
        if profile:
            await self._spring.update_ai_user(user_id, profile)
        for field, value in request.model_dump(
            exclude=profile_fields, exclude_unset=True
        ).items():
            setattr(row, field, value)
        return await self._save(db, row)

    async def toggle(
        self, db: AsyncSession, user_id: int, enabled: int
    ) -> AiUserConfigData:
        row = await self._require_config(db, user_id)
        row.enabled = enabled
        return await self._save(db, row)

    async def move(
        self, db: AsyncSession, user_id: int, direction: Literal["up", "down"]
    ) -> AiUserConfigData:
        """按展示顺序上移或下移 AI 模型配置并重排 sort_order"""
        configs = sorted(
            await self._mapper.list_all(db),
            key=lambda config: (config.sort_order, config.user_id),
        )
        target = next((config for config in configs if config.user_id == user_id), None)
        if target is None:
            raise BusinessException.not_found(Messages.AI_MODEL_CONFIG_NOT_FOUND)
        index = configs.index(target)
        adjacent = index - 1 if direction == "up" else index + 1
        if not 0 <= adjacent < len(configs):
            return AiUserConfigData.model_validate(target)
        configs[index], configs[adjacent] = configs[adjacent], configs[index]
        for order, config in enumerate(configs):
            config.sort_order = order
        await db.flush()
        await db.refresh(target)
        data = AiUserConfigData.model_validate(target)
        await db.commit()
        await self._cache.invalidate()
        return data

    async def rebind(
        self, db: AsyncSession, config_id: int, user_id: int
    ) -> AiUserConfigData:
        row = await db.get(AiUserConfig, config_id)
        if row is None:
            raise BusinessException.not_found(Messages.AI_MODEL_CONFIG_NOT_FOUND)
        await self._require_ai_user(user_id)
        row.user_id = user_id
        return await self._save(db, row)

    async def remove(self, db: AsyncSession, user_id: int) -> None:
        row = await self._require_config(db, user_id)
        await db.delete(row)
        await db.commit()
        await self._cache.invalidate()

    async def _require_ai_user(self, user_id: int) -> None:
        if not any(user["id"] == user_id for user in await self._spring.get_ai_users()):
            raise BusinessException.not_found(Messages.SPRING_AI_USER_NOT_FOUND)

    async def _require_config(self, db: AsyncSession, user_id: int) -> AiUserConfig:
        row = await self._mapper.get_by_user_id(db, user_id)
        if row is None:
            raise BusinessException.not_found(Messages.AI_MODEL_CONFIG_NOT_FOUND)
        return row

    async def _save(self, db: AsyncSession, row: AiUserConfig) -> AiUserConfigData:
        try:
            await db.flush()
            await db.refresh(row)
            data = AiUserConfigData.model_validate(row)
            await db.commit()
        except IntegrityError as error:
            await db.rollback()
            raise BusinessException.conflict(
                Messages.AI_USER_CONFIG_CONFLICT
            ) from error
        await self._cache.invalidate()
        return data


@lru_cache
def get_ai_user_admin_service(
    spring: SpringClient,
    mapper: AiUserConfigMapper,
    cache: AiUserConfigCache,
) -> AiUserAdminService:
    return AiUserAdminService(spring, mapper, cache)
