class ResumeStudioException(Exception):
    """Base exception for Resume Studio."""
    pass

class FileSizeLimitExceededError(ResumeStudioException):
    """Raised when an uploaded file exceeds the configured byte size."""
    pass

class UnsupportedFileTypeError(ResumeStudioException):
    """Raised when an uploaded file is not a supported MIME type or extension."""
    pass

class PDFParsingError(ResumeStudioException):
    """Raised when raw PDF stream cannot be extracted or parsed."""
    pass

class RenderingEngineNotFoundError(ResumeStudioException):
    """Raised when no compatible headless browser binary is found."""
    pass
