from __future__ import annotations


class ProfileStore:
    def __init__(self, memory):
        self.memory = memory

    def read(self) -> dict:
        return self.memory.read_profile()

