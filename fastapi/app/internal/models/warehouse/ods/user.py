from clickhouse_sqlalchemy import types
from sqlalchemy import Column

from ..base import WarehouseModel


class OdsUser(WarehouseModel):
    """ClickHouse ODS 层用户表 ods_user，与 MySQL user 表同构（不含 password）"""

    __tablename__ = "ods_user"
    id = Column(types.Int64, primary_key=True)
    github_id = Column(types.Int64)
    github_login = Column(types.String)
    github_url = Column(types.String)
    name = Column(types.String)
    email = Column(types.String)
    phone = Column(types.String)
    age = Column(types.Int32)
    role = Column(types.String)
    img = Column(types.String)
    signature = Column(types.String)
    auth_provider = Column(types.String)
    last_login_at = Column(types.DateTime)
    create_at = Column(types.DateTime)
    update_at = Column(types.DateTime)
