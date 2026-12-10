"""Safe bridge-facing errors."""


class BridgeError(RuntimeError):
    """Base class for safe, non-secret bridge errors."""


class RemoteConnectionError(BridgeError):
    """The remote MCP endpoint could not be reached or initialized."""


class RemoteCatalogError(BridgeError):
    """The remote tool catalog could not be represented without data loss."""


class RemoteUploadError(BridgeError):
    """A direct file transfer failed or the backend rejected its upload."""


class RemoteDownloadError(BridgeError):
    """A direct asset download failed or the backend rejected it."""
