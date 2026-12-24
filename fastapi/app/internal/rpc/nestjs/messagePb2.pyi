from google.protobuf import descriptor as _descriptor
from google.protobuf import message as _message
from collections.abc import Mapping as _Mapping
from typing import ClassVar as _ClassVar, Optional as _Optional, Union as _Union

DESCRIPTOR: _descriptor.FileDescriptor

class SendEmailCodeRequest(_message.Message):
    __slots__ = ()
    BODY_FIELD_NUMBER: _ClassVar[int]
    body: InternalEmailCodeSendDto
    def __init__(self, body: _Optional[_Union[InternalEmailCodeSendDto, _Mapping]] = ...) -> None: ...

class SendSmsCodeRequest(_message.Message):
    __slots__ = ()
    BODY_FIELD_NUMBER: _ClassVar[int]
    body: InternalSmsCodeSendDto
    def __init__(self, body: _Optional[_Union[InternalSmsCodeSendDto, _Mapping]] = ...) -> None: ...

class SendEmailCodeResponse(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class SendSmsCodeResponse(_message.Message):
    __slots__ = ()
    DATA_FIELD_NUMBER: _ClassVar[int]
    data: SendSmsCodeData
    def __init__(self, data: _Optional[_Union[SendSmsCodeData, _Mapping]] = ...) -> None: ...

class InternalEmailCodeSendDto(_message.Message):
    __slots__ = ()
    CODE_FIELD_NUMBER: _ClassVar[int]
    EMAIL_FIELD_NUMBER: _ClassVar[int]
    EXPIRE_MINUTES_FIELD_NUMBER: _ClassVar[int]
    TYPE_FIELD_NUMBER: _ClassVar[int]
    code: str
    email: str
    expire_minutes: float
    type: str
    def __init__(self, code: _Optional[str] = ..., email: _Optional[str] = ..., expire_minutes: _Optional[float] = ..., type: _Optional[str] = ...) -> None: ...

class InternalSmsCodeSendDto(_message.Message):
    __slots__ = ()
    PHONE_FIELD_NUMBER: _ClassVar[int]
    TYPE_FIELD_NUMBER: _ClassVar[int]
    phone: str
    type: str
    def __init__(self, phone: _Optional[str] = ..., type: _Optional[str] = ...) -> None: ...

class SendSmsCodeData(_message.Message):
    __slots__ = ()
    CODE_FIELD_NUMBER: _ClassVar[int]
    code: str
    def __init__(self, code: _Optional[str] = ...) -> None: ...
