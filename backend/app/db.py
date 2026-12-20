from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.orm import Session, sessionmaker

from .models import Base, DialectPack

DIALECT_DEFAULTS = {
    "Tiếng Huế (gợi ý)": [
        ("thế nào", "răng"), ("mày", "mi"), ("tao", "tau"), ("gì", "chi"),
        ("đâu", "mô"), ("sao", "răng"), ("vậy", "rứa"), ("này", "ni"), ("đó", "nớ"), ("kia", "tê"),
    ],
    "Miền Nam (gợi ý)": [
        ("quả dứa", "trái thơm"), ("đi vào", "đi vô"), ("bố", "ba"), ("mẹ", "má"),
        ("tôi", "tui"), ("bát", "chén"), ("thìa", "muỗng"), ("ngô", "bắp"),
        ("lạc", "đậu phộng"), ("vâng", "dạ"),
    ],
    "Miền Bắc (gợi ý)": [
        ("ba má", "bố mẹ"), ("trái thơm", "quả dứa"), ("đậu phộng", "lạc"), ("đi vô", "đi vào"),
        ("má", "mẹ"), ("tui", "tôi"), ("chén", "bát"), ("muỗng", "thìa"),
        ("bắp", "ngô"), ("hổng", "không"),
    ],
}


class Database:
    def __init__(self, database_url: str):
        connect_args = {"check_same_thread": False} if database_url.startswith("sqlite") else {}
        self.engine = create_engine(database_url, pool_pre_ping=True, connect_args=connect_args)

        if self.engine.dialect.name == "sqlite":

            @event.listens_for(self.engine, "connect")
            def _pragma(conn, _):
                conn.execute("PRAGMA foreign_keys=ON")
                conn.execute("PRAGMA journal_mode=WAL")

        new_dialect_table = not inspect(self.engine).has_table("dialect_packs")
        Base.metadata.create_all(self.engine)
        if new_dialect_table:
            with Session(self.engine) as session:
                session.add_all(
                    DialectPack(name=name, rules=[{"source": source, "target": target} for source, target in rules])
                    for name, rules in DIALECT_DEFAULTS.items()
                )
                session.commit()
        self._add_missing_columns()
        self._factory = sessionmaker(self.engine, expire_on_commit=False)

    def _add_missing_columns(self) -> None:
        """create_all không sửa bảng cũ; thêm các cột mới (nullable) cho database đã có dữ liệu."""
        columns = {c["name"] for c in inspect(self.engine).get_columns("segments")}
        if "dub_speed" not in columns:
            with self.engine.begin() as conn:
                conn.execute(text("ALTER TABLE segments ADD COLUMN dub_speed FLOAT NULL"))
        if "excluded" not in columns:
            with self.engine.begin() as conn:
                conn.execute(text("ALTER TABLE segments ADD COLUMN excluded BOOLEAN NOT NULL DEFAULT 0"))
        if "dub_character" not in columns:
            with self.engine.begin() as conn:
                conn.execute(text("ALTER TABLE segments ADD COLUMN dub_character VARCHAR(64) NULL"))

    @contextmanager
    def session(self) -> Iterator[Session]:
        s = self._factory()
        try:
            yield s
            s.commit()
        except Exception:
            s.rollback()
            raise
        finally:
            s.close()
