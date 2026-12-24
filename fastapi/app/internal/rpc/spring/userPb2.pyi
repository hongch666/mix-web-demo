from google.protobuf.internal import containers as _containers
from google.protobuf import descriptor as _descriptor
from google.protobuf import message as _message
from collections.abc import Iterable as _Iterable, Mapping as _Mapping
from typing import ClassVar as _ClassVar, Optional as _Optional, Union as _Union

DESCRIPTOR: _descriptor.FileDescriptor

class GetAllAiUsersRequest(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class CreateAiUserRequest(_message.Message):
    __slots__ = ()
    BODY_FIELD_NUMBER: _ClassVar[int]
    body: AiUserProfileDTO
    def __init__(self, body: _Optional[_Union[AiUserProfileDTO, _Mapping]] = ...) -> None: ...

class UpdateAiUserRequest(_message.Message):
    __slots__ = ()
    BODY_FIELD_NUMBER: _ClassVar[int]
    ID_FIELD_NUMBER: _ClassVar[int]
    body: AiUserProfileDTO
    id: int
    def __init__(self, body: _Optional[_Union[AiUserProfileDTO, _Mapping]] = ..., id: _Optional[int] = ...) -> None: ...

class GetUserByIdRequest(_message.Message):
    __slots__ = ()
    ID_FIELD_NUMBER: _ClassVar[int]
    id: int
    def __init__(self, id: _Optional[int] = ...) -> None: ...

class CreateGithubTokenTicketRequest(_message.Message):
    __slots__ = ()
    BODY_FIELD_NUMBER: _ClassVar[int]
    body: GithubTokenTicketCreateDTO
    def __init__(self, body: _Optional[_Union[GithubTokenTicketCreateDTO, _Mapping]] = ...) -> None: ...

class GetUsersByIdsRequest(_message.Message):
    __slots__ = ()
    BODY_FIELD_NUMBER: _ClassVar[int]
    body: BatchIdsDTO
    def __init__(self, body: _Optional[_Union[BatchIdsDTO, _Mapping]] = ...) -> None: ...

class GetUsersByNameRequest(_message.Message):
    __slots__ = ()
    NAME_FIELD_NUMBER: _ClassVar[int]
    name: str
    def __init__(self, name: _Optional[str] = ...) -> None: ...

class FindOrCreateGithubUserRequest(_message.Message):
    __slots__ = ()
    BODY_FIELD_NUMBER: _ClassVar[int]
    body: GithubUserInternalDTO
    def __init__(self, body: _Optional[_Union[GithubUserInternalDTO, _Mapping]] = ...) -> None: ...

class BindGithubAccountRequest(_message.Message):
    __slots__ = ()
    BODY_FIELD_NUMBER: _ClassVar[int]
    body: OAuthBindDTO
    def __init__(self, body: _Optional[_Union[OAuthBindDTO, _Mapping]] = ...) -> None: ...

class BindGoogleAccountRequest(_message.Message):
    __slots__ = ()
    BODY_FIELD_NUMBER: _ClassVar[int]
    body: OAuthBindDTO
    def __init__(self, body: _Optional[_Union[OAuthBindDTO, _Mapping]] = ...) -> None: ...

class FindOrCreateGoogleUserRequest(_message.Message):
    __slots__ = ()
    BODY_FIELD_NUMBER: _ClassVar[int]
    body: OAuthIdentityDTO
    def __init__(self, body: _Optional[_Union[OAuthIdentityDTO, _Mapping]] = ...) -> None: ...

class CreateGoogleTokenTicketRequest(_message.Message):
    __slots__ = ()
    BODY_FIELD_NUMBER: _ClassVar[int]
    body: GithubTokenTicketCreateDTO
    def __init__(self, body: _Optional[_Union[GithubTokenTicketCreateDTO, _Mapping]] = ...) -> None: ...

class FindOrCreateWechatUserRequest(_message.Message):
    __slots__ = ()
    BODY_FIELD_NUMBER: _ClassVar[int]
    body: OAuthIdentityDTO
    def __init__(self, body: _Optional[_Union[OAuthIdentityDTO, _Mapping]] = ...) -> None: ...

class CreateWechatTokenTicketRequest(_message.Message):
    __slots__ = ()
    BODY_FIELD_NUMBER: _ClassVar[int]
    body: GithubTokenTicketCreateDTO
    def __init__(self, body: _Optional[_Union[GithubTokenTicketCreateDTO, _Mapping]] = ...) -> None: ...

class ExchangeWechatTokenRequest(_message.Message):
    __slots__ = ()
    BODY_FIELD_NUMBER: _ClassVar[int]
    body: GithubTokenExchangeDTO
    def __init__(self, body: _Optional[_Union[GithubTokenExchangeDTO, _Mapping]] = ...) -> None: ...

class BindWechatAccountRequest(_message.Message):
    __slots__ = ()
    BODY_FIELD_NUMBER: _ClassVar[int]
    body: OAuthBindDTO
    def __init__(self, body: _Optional[_Union[OAuthBindDTO, _Mapping]] = ...) -> None: ...

class IsAdminUserRequest(_message.Message):
    __slots__ = ()
    ID_FIELD_NUMBER: _ClassVar[int]
    id: int
    def __init__(self, id: _Optional[int] = ...) -> None: ...

class GetNeo4jSyncUsersRequest(_message.Message):
    __slots__ = ()
    UPDATED_AFTER_FIELD_NUMBER: _ClassVar[int]
    updated_after: str
    def __init__(self, updated_after: _Optional[str] = ...) -> None: ...

class GetAllAiUsersResponse(_message.Message):
    __slots__ = ()
    DATA_FIELD_NUMBER: _ClassVar[int]
    data: UserListVO
    def __init__(self, data: _Optional[_Union[UserListVO, _Mapping]] = ...) -> None: ...

class CreateAiUserResponse(_message.Message):
    __slots__ = ()
    DATA_FIELD_NUMBER: _ClassVar[int]
    data: UserVO
    def __init__(self, data: _Optional[_Union[UserVO, _Mapping]] = ...) -> None: ...

class UpdateAiUserResponse(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class GetUserByIdResponse(_message.Message):
    __slots__ = ()
    DATA_FIELD_NUMBER: _ClassVar[int]
    data: UserVO
    def __init__(self, data: _Optional[_Union[UserVO, _Mapping]] = ...) -> None: ...

class CreateGithubTokenTicketResponse(_message.Message):
    __slots__ = ()
    DATA_FIELD_NUMBER: _ClassVar[int]
    data: GithubTokenTicketVO
    def __init__(self, data: _Optional[_Union[GithubTokenTicketVO, _Mapping]] = ...) -> None: ...

class GetUsersByIdsResponse(_message.Message):
    __slots__ = ()
    DATA_FIELD_NUMBER: _ClassVar[int]
    data: _containers.RepeatedCompositeFieldContainer[UserVO]
    def __init__(self, data: _Optional[_Iterable[_Union[UserVO, _Mapping]]] = ...) -> None: ...

class GetUsersByNameResponse(_message.Message):
    __slots__ = ()
    DATA_FIELD_NUMBER: _ClassVar[int]
    data: _containers.RepeatedCompositeFieldContainer[UserVO]
    def __init__(self, data: _Optional[_Iterable[_Union[UserVO, _Mapping]]] = ...) -> None: ...

class FindOrCreateGithubUserResponse(_message.Message):
    __slots__ = ()
    DATA_FIELD_NUMBER: _ClassVar[int]
    data: UserVO
    def __init__(self, data: _Optional[_Union[UserVO, _Mapping]] = ...) -> None: ...

class BindGithubAccountResponse(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class BindGoogleAccountResponse(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class FindOrCreateGoogleUserResponse(_message.Message):
    __slots__ = ()
    DATA_FIELD_NUMBER: _ClassVar[int]
    data: UserVO
    def __init__(self, data: _Optional[_Union[UserVO, _Mapping]] = ...) -> None: ...

class CreateGoogleTokenTicketResponse(_message.Message):
    __slots__ = ()
    DATA_FIELD_NUMBER: _ClassVar[int]
    data: GithubTokenTicketVO
    def __init__(self, data: _Optional[_Union[GithubTokenTicketVO, _Mapping]] = ...) -> None: ...

class FindOrCreateWechatUserResponse(_message.Message):
    __slots__ = ()
    DATA_FIELD_NUMBER: _ClassVar[int]
    data: UserVO
    def __init__(self, data: _Optional[_Union[UserVO, _Mapping]] = ...) -> None: ...

class CreateWechatTokenTicketResponse(_message.Message):
    __slots__ = ()
    DATA_FIELD_NUMBER: _ClassVar[int]
    data: GithubTokenTicketVO
    def __init__(self, data: _Optional[_Union[GithubTokenTicketVO, _Mapping]] = ...) -> None: ...

class ExchangeWechatTokenResponse(_message.Message):
    __slots__ = ()
    DATA_FIELD_NUMBER: _ClassVar[int]
    data: UserLoginVO
    def __init__(self, data: _Optional[_Union[UserLoginVO, _Mapping]] = ...) -> None: ...

class BindWechatAccountResponse(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class IsAdminUserResponse(_message.Message):
    __slots__ = ()
    DATA_FIELD_NUMBER: _ClassVar[int]
    data: bool
    def __init__(self, data: _Optional[bool] = ...) -> None: ...

class GetNeo4jSyncUsersResponse(_message.Message):
    __slots__ = ()
    DATA_FIELD_NUMBER: _ClassVar[int]
    data: _containers.RepeatedCompositeFieldContainer[UserSyncVO]
    def __init__(self, data: _Optional[_Iterable[_Union[UserSyncVO, _Mapping]]] = ...) -> None: ...

class AiUserProfileDTO(_message.Message):
    __slots__ = ()
    EMAIL_FIELD_NUMBER: _ClassVar[int]
    IMG_FIELD_NUMBER: _ClassVar[int]
    NAME_FIELD_NUMBER: _ClassVar[int]
    SIGNATURE_FIELD_NUMBER: _ClassVar[int]
    email: str
    img: str
    name: str
    signature: str
    def __init__(self, email: _Optional[str] = ..., img: _Optional[str] = ..., name: _Optional[str] = ..., signature: _Optional[str] = ...) -> None: ...

class AuthorizationVO(_message.Message):
    __slots__ = ()
    BOUND_AT_FIELD_NUMBER: _ClassVar[int]
    PROVIDER_FIELD_NUMBER: _ClassVar[int]
    PROVIDER_LOGIN_FIELD_NUMBER: _ClassVar[int]
    PROVIDER_URL_FIELD_NUMBER: _ClassVar[int]
    bound_at: str
    provider: str
    provider_login: str
    provider_url: str
    def __init__(self, bound_at: _Optional[str] = ..., provider: _Optional[str] = ..., provider_login: _Optional[str] = ..., provider_url: _Optional[str] = ...) -> None: ...

class BatchIdsDTO(_message.Message):
    __slots__ = ()
    IDS_FIELD_NUMBER: _ClassVar[int]
    ids: _containers.RepeatedScalarFieldContainer[int]
    def __init__(self, ids: _Optional[_Iterable[int]] = ...) -> None: ...

class GithubTokenExchangeDTO(_message.Message):
    __slots__ = ()
    TICKET_FIELD_NUMBER: _ClassVar[int]
    ticket: str
    def __init__(self, ticket: _Optional[str] = ...) -> None: ...

class GithubTokenTicketCreateDTO(_message.Message):
    __slots__ = ()
    USER_ID_FIELD_NUMBER: _ClassVar[int]
    USERNAME_FIELD_NUMBER: _ClassVar[int]
    user_id: int
    username: str
    def __init__(self, user_id: _Optional[int] = ..., username: _Optional[str] = ...) -> None: ...

class GithubTokenTicketVO(_message.Message):
    __slots__ = ()
    EXPIRES_IN_FIELD_NUMBER: _ClassVar[int]
    TICKET_FIELD_NUMBER: _ClassVar[int]
    expires_in: int
    ticket: str
    def __init__(self, expires_in: _Optional[int] = ..., ticket: _Optional[str] = ...) -> None: ...

class GithubUserInternalDTO(_message.Message):
    __slots__ = ()
    AVATAR_URL_FIELD_NUMBER: _ClassVar[int]
    EMAIL_FIELD_NUMBER: _ClassVar[int]
    GITHUB_ID_FIELD_NUMBER: _ClassVar[int]
    GITHUB_LOGIN_FIELD_NUMBER: _ClassVar[int]
    GITHUB_NAME_FIELD_NUMBER: _ClassVar[int]
    GITHUB_URL_FIELD_NUMBER: _ClassVar[int]
    avatar_url: str
    email: str
    github_id: str
    github_login: str
    github_name: str
    github_url: str
    def __init__(self, avatar_url: _Optional[str] = ..., email: _Optional[str] = ..., github_id: _Optional[str] = ..., github_login: _Optional[str] = ..., github_name: _Optional[str] = ..., github_url: _Optional[str] = ...) -> None: ...

class OAuthBindDTO(_message.Message):
    __slots__ = ()
    IDENTITY_FIELD_NUMBER: _ClassVar[int]
    USER_ID_FIELD_NUMBER: _ClassVar[int]
    identity: OAuthIdentityDTO
    user_id: int
    def __init__(self, identity: _Optional[_Union[OAuthIdentityDTO, _Mapping]] = ..., user_id: _Optional[int] = ...) -> None: ...

class OAuthIdentityDTO(_message.Message):
    __slots__ = ()
    AVATAR_URL_FIELD_NUMBER: _ClassVar[int]
    EMAIL_FIELD_NUMBER: _ClassVar[int]
    PROVIDER_DATA_FIELD_NUMBER: _ClassVar[int]
    PROVIDER_LOGIN_FIELD_NUMBER: _ClassVar[int]
    PROVIDER_NAME_FIELD_NUMBER: _ClassVar[int]
    PROVIDER_URL_FIELD_NUMBER: _ClassVar[int]
    PROVIDER_USER_ID_FIELD_NUMBER: _ClassVar[int]
    avatar_url: str
    email: str
    provider_data: str
    provider_login: str
    provider_name: str
    provider_url: str
    provider_user_id: str
    def __init__(self, avatar_url: _Optional[str] = ..., email: _Optional[str] = ..., provider_data: _Optional[str] = ..., provider_login: _Optional[str] = ..., provider_name: _Optional[str] = ..., provider_url: _Optional[str] = ..., provider_user_id: _Optional[str] = ...) -> None: ...

class UserListVO(_message.Message):
    __slots__ = ()
    LIST_FIELD_NUMBER: _ClassVar[int]
    TOTAL_FIELD_NUMBER: _ClassVar[int]
    list: _containers.RepeatedCompositeFieldContainer[UserVO]
    total: int
    def __init__(self, list: _Optional[_Iterable[_Union[UserVO, _Mapping]]] = ..., total: _Optional[int] = ...) -> None: ...

class UserLoginVO(_message.Message):
    __slots__ = ()
    ACCESS_TOKEN_FIELD_NUMBER: _ClassVar[int]
    EXPIRES_IN_FIELD_NUMBER: _ClassVar[int]
    ONLINE_DEVICE_COUNT_FIELD_NUMBER: _ClassVar[int]
    REFRESH_EXPIRES_IN_FIELD_NUMBER: _ClassVar[int]
    REFRESH_TOKEN_FIELD_NUMBER: _ClassVar[int]
    SESSION_ID_FIELD_NUMBER: _ClassVar[int]
    TOKEN_TYPE_FIELD_NUMBER: _ClassVar[int]
    USER_ID_FIELD_NUMBER: _ClassVar[int]
    USERNAME_FIELD_NUMBER: _ClassVar[int]
    access_token: str
    expires_in: int
    online_device_count: int
    refresh_expires_in: int
    refresh_token: str
    session_id: str
    token_type: str
    user_id: int
    username: str
    def __init__(self, access_token: _Optional[str] = ..., expires_in: _Optional[int] = ..., online_device_count: _Optional[int] = ..., refresh_expires_in: _Optional[int] = ..., refresh_token: _Optional[str] = ..., session_id: _Optional[str] = ..., token_type: _Optional[str] = ..., user_id: _Optional[int] = ..., username: _Optional[str] = ...) -> None: ...

class UserSyncVO(_message.Message):
    __slots__ = ()
    AGE_FIELD_NUMBER: _ClassVar[int]
    CREATED_AT_FIELD_NUMBER: _ClassVar[int]
    EMAIL_FIELD_NUMBER: _ClassVar[int]
    ID_FIELD_NUMBER: _ClassVar[int]
    IMG_FIELD_NUMBER: _ClassVar[int]
    NAME_FIELD_NUMBER: _ClassVar[int]
    PHONE_FIELD_NUMBER: _ClassVar[int]
    ROLE_FIELD_NUMBER: _ClassVar[int]
    SIGNATURE_FIELD_NUMBER: _ClassVar[int]
    UPDATED_AT_FIELD_NUMBER: _ClassVar[int]
    age: int
    created_at: str
    email: str
    id: int
    img: str
    name: str
    phone: str
    role: str
    signature: str
    updated_at: str
    def __init__(self, age: _Optional[int] = ..., created_at: _Optional[str] = ..., email: _Optional[str] = ..., id: _Optional[int] = ..., img: _Optional[str] = ..., name: _Optional[str] = ..., phone: _Optional[str] = ..., role: _Optional[str] = ..., signature: _Optional[str] = ..., updated_at: _Optional[str] = ...) -> None: ...

class UserVO(_message.Message):
    __slots__ = ()
    AGE_FIELD_NUMBER: _ClassVar[int]
    AUTH_PROVIDER_FIELD_NUMBER: _ClassVar[int]
    AUTHORIZATIONS_FIELD_NUMBER: _ClassVar[int]
    EMAIL_FIELD_NUMBER: _ClassVar[int]
    ID_FIELD_NUMBER: _ClassVar[int]
    IMG_FIELD_NUMBER: _ClassVar[int]
    LAST_LOGIN_AT_FIELD_NUMBER: _ClassVar[int]
    LOGIN_STATUS_FIELD_NUMBER: _ClassVar[int]
    NAME_FIELD_NUMBER: _ClassVar[int]
    ONLINE_DEVICE_COUNT_FIELD_NUMBER: _ClassVar[int]
    PASSWORD_FIELD_NUMBER: _ClassVar[int]
    PHONE_FIELD_NUMBER: _ClassVar[int]
    ROLE_FIELD_NUMBER: _ClassVar[int]
    SIGNATURE_FIELD_NUMBER: _ClassVar[int]
    age: int
    auth_provider: str
    authorizations: _containers.RepeatedCompositeFieldContainer[AuthorizationVO]
    email: str
    id: int
    img: str
    last_login_at: str
    login_status: int
    name: str
    online_device_count: int
    password: str
    phone: str
    role: str
    signature: str
    def __init__(self, age: _Optional[int] = ..., auth_provider: _Optional[str] = ..., authorizations: _Optional[_Iterable[_Union[AuthorizationVO, _Mapping]]] = ..., email: _Optional[str] = ..., id: _Optional[int] = ..., img: _Optional[str] = ..., last_login_at: _Optional[str] = ..., login_status: _Optional[int] = ..., name: _Optional[str] = ..., online_device_count: _Optional[int] = ..., password: _Optional[str] = ..., phone: _Optional[str] = ..., role: _Optional[str] = ..., signature: _Optional[str] = ...) -> None: ...
