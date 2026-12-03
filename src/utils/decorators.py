"""Transactional decorator for service methods: commit on success, roll back on any exception."""
from functools import wraps


def transactional(fn):
    @wraps(fn)
    def run(self, *args, **kwargs):
        try:
            result = fn(self, *args, **kwargs)
            self.db.commit()
            return result
        except Exception:
            self.db.rollback()
            raise
    return run
