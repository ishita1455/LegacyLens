"""Model classes for integration test fixtures."""


class BaseModel:
    """Base class with common persistence and validation methods."""

    def validate(self):
        """Validate the model's data. Returns True if valid."""
        return True

    def save(self):
        """Persist the model. Returns True on success."""
        if self.validate():
            return True
        return False


class UserModel(BaseModel):
    """User model with authentication support."""

    def __init__(self, username: str, password_hash: str):
        self.username = username
        self.password_hash = password_hash

    def authenticate(self, password_hash: str) -> bool:
        """Authenticate by validating state and checking credentials."""
        if not self.validate():
            return False
        return self.password_hash == password_hash
