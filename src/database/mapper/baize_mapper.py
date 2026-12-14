"""Access registrations using the existing AM application identifier contract."""

from sqlalchemy.orm import Session

from src.database.table.baize_table import BaizeTool


def name_exists(db: Session, name: str) -> bool:
    return db.query(BaizeTool.id).filter_by(tool_name=name).first() is not None


def delete_application(db: Session, app_id: str) -> int:
    return db.query(BaizeTool).filter_by(app_id=app_id).delete(synchronize_session=False)
