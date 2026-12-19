from __future__ import annotations


class AgentError(Exception):
    """An error whose public_message is safe to show to the end user."""

    def __init__(self, public_message: str, *, status_code: int = 500) -> None:
        super().__init__(public_message)
        self.public_message = public_message
        self.status_code = status_code


class ModelError(AgentError):
    def __init__(self, public_message: str = "模型服务暂时不可用，请稍后重试", *, status_code: int = 503) -> None:
        super().__init__(public_message, status_code=status_code)


class BudgetError(AgentError):
    def __init__(self, public_message: str = "本任务已达到模型 token 预算，无法继续生成") -> None:
        super().__init__(public_message, status_code=400)


class SearchError(AgentError):
    def __init__(self, public_message: str = "文献检索服务暂时不可用，请稍后重试", *, status_code: int = 503) -> None:
        super().__init__(public_message, status_code=status_code)


class VectorStoreError(AgentError):
    def __init__(self, public_message: str = "向量检索服务暂时不可用，请稍后重试", *, status_code: int = 503) -> None:
        super().__init__(public_message, status_code=status_code)


class ArtifactError(AgentError):
    def __init__(self, public_message: str = "任务产物保存失败，请稍后重试", *, status_code: int = 503) -> None:
        super().__init__(public_message, status_code=status_code)


class RunNotFoundError(AgentError):
    def __init__(self) -> None:
        super().__init__("任务运行不存在", status_code=404)


class RunConflictError(AgentError):
    def __init__(self, message: str = "任务运行冲突") -> None:
        super().__init__(message, status_code=409)
