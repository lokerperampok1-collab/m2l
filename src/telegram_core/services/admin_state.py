from dataclasses import dataclass, field
from typing import Any


@dataclass
class AdminSessionState:
    step: str | None = None
    data: dict[str, Any] = field(default_factory=dict)


class AdminStateStore:
    def __init__(self) -> None:
        self._states: dict[int, AdminSessionState] = {}

    def get(self, user_id: int) -> AdminSessionState:
        return self._states.setdefault(user_id, AdminSessionState())

    def set_step(self, user_id: int, step: str | None, **data: Any) -> AdminSessionState:
        state = self.get(user_id)
        state.step = step
        if step is None:
            state.data = {}
        else:
            state.data.update(data)
        return state

    def clear(self, user_id: int) -> None:
        self._states.pop(user_id, None)
