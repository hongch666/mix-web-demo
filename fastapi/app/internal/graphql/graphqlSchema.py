import strawberry
from strawberry.extensions import DisableIntrospection

from .chatGraphqlQueries import ChatQueries
from .statsGraphqlQueries import StatsQueries
from .userGraphqlQueries import UserQueries


@strawberry.type
class Query(StatsQueries, UserQueries, ChatQueries):
    """FastAPI 联邦子图查询入口"""


schema = strawberry.federation.Schema(
    query=Query,
    federation_version="2.3",
    extensions=[DisableIntrospection()],
)
