from google.protobuf import descriptor as _descriptor
from google.protobuf import message as _message
from collections.abc import Mapping as _Mapping
from typing import ClassVar as _ClassVar, Optional as _Optional, Union as _Union

DESCRIPTOR: _descriptor.FileDescriptor

class UploadFileRequest(_message.Message):
    __slots__ = ()
    BODY_FIELD_NUMBER: _ClassVar[int]
    body: UploadDto
    def __init__(self, body: _Optional[_Union[UploadDto, _Mapping]] = ...) -> None: ...

class UploadFileResponse(_message.Message):
    __slots__ = ()
    DATA_FIELD_NUMBER: _ClassVar[int]
    data: str
    def __init__(self, data: _Optional[str] = ...) -> None: ...

class UploadDto(_message.Message):
    __slots__ = ()
    LOCAL_FILE_FIELD_NUMBER: _ClassVar[int]
    OSS_FILE_FIELD_NUMBER: _ClassVar[int]
    local_file: str
    oss_file: str
    def __init__(self, local_file: _Optional[str] = ..., oss_file: _Optional[str] = ...) -> None: ...
