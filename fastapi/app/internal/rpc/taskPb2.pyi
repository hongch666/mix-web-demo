from google.protobuf import descriptor as _descriptor
from google.protobuf import message as _message
from typing import ClassVar as _ClassVar, Optional as _Optional

DESCRIPTOR: _descriptor.FileDescriptor

class TriggerUpdateAnalyzeCachesRequest(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class TriggerVectorSyncRequest(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class TriggerInitHashCacheRequest(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class TriggerClearAnalyzeCachesRequest(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class TriggerNeo4jSyncRequest(_message.Message):
    __slots__ = ()
    FORCE_FULL_FIELD_NUMBER: _ClassVar[int]
    force_full: bool
    def __init__(self, force_full: _Optional[bool] = ...) -> None: ...

class TriggerWarehouseSyncRequest(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class TriggerUpdateAnalyzeCachesResponse(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class TriggerVectorSyncResponse(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class TriggerInitHashCacheResponse(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class TriggerClearAnalyzeCachesResponse(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class TriggerNeo4jSyncResponse(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class TriggerWarehouseSyncResponse(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...
