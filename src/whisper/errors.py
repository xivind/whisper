class DomainError(Exception):
    message = "Something went wrong."

    def __str__(self) -> str:
        return self.message


class InvalidId(DomainError):
    message = (
        "An id is 3 to 6 characters from 0123456789abcdefghjkmnpqrstvwxyz, "
        "e.g. jd3k9x."
    )
