from fastapi import Depends
from sqlalchemy.orm import Session
from src.database.conn import get_db


def get_service(service_type):
    def dependency(db: Session = Depends(get_db)):
        return service_type(db)
    return dependency
