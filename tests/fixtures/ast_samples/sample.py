"""AST extraction test fixture — Python sample."""

import os
from pathlib import Path


class Animal:
    """Base class."""

    def __init__(self, name: str) -> None:
        self.name = name

    def speak(self) -> str:
        return "..."


class Dog(Animal):
    """Subclass with inheritance."""

    def bark(self, volume: int = 5) -> str:
        result = format_sound("woof", volume)
        return result


def standalone(x: int, y: int) -> int:
    """A module-level function."""
    return add(x, y)
