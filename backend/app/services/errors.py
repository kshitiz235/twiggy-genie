"""Errors that are safe to show to a user or an AI model."""


class ServiceError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code  # short and stable, for programs
        self.message = message  # plain language, for people
