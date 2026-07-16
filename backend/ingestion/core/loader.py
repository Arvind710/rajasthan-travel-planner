import logging
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Base, IngestionLog

from ..normalize.currency import normalize_price_currency
from ..normalize.geofence import validate_geofence
from ..normalize.resolve import is_match, merge_records
from .source import NormalizedRecord

logger = logging.getLogger(__name__)

def get_model_by_tablename(tablename: str):
    for c in Base.registry._class_registry.values():
        if hasattr(c, "__tablename__") and c.__tablename__ == tablename:
            return c
    return None

class Loader:
    def __init__(self, session: AsyncSession, source_name: str):
        self.session = session
        self.source_name = source_name
        self.records_added = 0
        self.records_updated = 0
        self.failures = 0

    async def load(self, records: list[NormalizedRecord]):
        try:
            # Threshold check
            stmt = select(IngestionLog).where(IngestionLog.source == self.source_name).order_by(IngestionLog.timestamp.desc()).limit(1)
            res = await self.session.execute(stmt)
            last_log = res.scalars().first()
            if last_log:
                prev_count = last_log.records_added + last_log.records_updated
                if prev_count > 0:
                    drop_ratio = (prev_count - len(records)) / prev_count
                    if drop_ratio > 0.3:
                        alarm_msg = f"ALARM: Source {self.source_name} record count dropped by {drop_ratio*100:.1f}% (> 30%)"
                        logger.error(alarm_msg)
                        # Log alarm and abort
                        alarm_log = IngestionLog(
                            source=self.source_name,
                            records_added=0, records_updated=0, failures=len(records),
                            message=alarm_msg
                        )
                        self.session.add(alarm_log)
                        await self.session.commit()
                        raise ValueError(alarm_msg)

            upserted_ids = set()
            for record in records:
                try:
                    obj_id = await self._upsert(record)
                    if obj_id:
                        upserted_ids.add(obj_id)
                except Exception as e:
                    logger.error(f"Failed to upsert record {record.data.get('name')}: {e}", exc_info=True)
                    self.failures += 1

            # Defunct logic (EV-P2-05): find existing entities from this source not in records and mark defunct
            from app.db.models import Base
            for c in Base.registry._class_registry.values():
                if hasattr(c, "__tablename__") and hasattr(c, "source_url") and hasattr(c, "defunct"):
                    stmt = select(c).where(c.source_url.like(f"%{self.source_name}%"))
                    existing = await self.session.execute(stmt)
                    for item in existing.scalars().all():
                        if item.id not in upserted_ids and not item.defunct:
                            item.defunct = True
                            self.session.add(item)
                            self.records_updated += 1

            await self._write_log()
            await self.session.commit()
        except Exception as e:
            await self.session.rollback()
            raise e

    async def _upsert(self, record: NormalizedRecord):
        model_cls = get_model_by_tablename(record.table_name)
        if not model_cls:
            raise ValueError(f"Unknown table name: {record.table_name}")

        data = record.data

        # EC-E-09: geocode outside Rajasthan's bbox (+50km buffer) -> quarantine,
        # never reject outright (kept for manual review, per edgecase.md).
        if not validate_geofence(data) and hasattr(model_cls, "quarantined"):
            logger.warning(
                f"geofence_quarantine table={record.table_name} name={data.get('name')!r} "
                f"lat={data.get('geo_lat')} lon={data.get('geo_lon')}"
            )
            data = {**data, "quarantined": True}

        # EC-E-10: a price without a declared currency can't be trusted.
        data = normalize_price_currency(data)

        city_id = data.get("city_id")

        if city_id:
            stmt = select(model_cls).where(model_cls.city_id == city_id)
        else:
            stmt = select(model_cls)

        result = await self.session.execute(stmt)
        candidates = result.scalars().all()

        pk_cols = [c.name for c in model_cls.__table__.primary_key.columns]
        match_obj = None
        for cand in candidates:
            cand_dict = {c.name: getattr(cand, c.name) for c in cand.__table__.columns}

            # Check PK match first
            if all(pk in data and data[pk] is not None for pk in pk_cols):
                if all(cand_dict.get(pk) == data[pk] for pk in pk_cols):
                    match_obj = cand
                    break

            if is_match(cand_dict, data):
                match_obj = cand
                break

        if match_obj:
            exist_dict = {c.name: getattr(match_obj, c.name) for c in match_obj.__table__.columns}
            merged_dict = merge_records(exist_dict, data)
            for field in ["id", "slug"]:
                if field in merged_dict:
                    del merged_dict[field]
            for k, v in merged_dict.items():
                if hasattr(match_obj, k) and k != 'id':
                    setattr(match_obj, k, v)
            self.session.add(match_obj)
            self.records_updated += 1
            return match_obj.id if hasattr(match_obj, 'id') else None
        else:
            if "id" not in data:
                id_col = model_cls.__table__.columns.get('id')
                if id_col is not None and str(id_col.type) == 'INTEGER' and id_col.autoincrement:
                    pass
                else:
                    data["id"] = str(uuid.uuid4())
            if "slug" not in data and "name" in data and hasattr(model_cls, "slug"):
                import re
                base_slug = re.sub(r'[^a-z0-9]+', '-', str(data["name"]).lower()).strip('-')
                data["slug"] = f"{base_slug}-{data['id'][:8]}" if "id" in data else base_slug
            new_obj = model_cls(**{k: v for k, v in data.items() if hasattr(model_cls, k)})
            self.session.add(new_obj)
            self.records_added += 1
            return new_obj.id if hasattr(new_obj, 'id') else None

    async def _write_log(self):
        log = IngestionLog(
            source=self.source_name,
            records_added=self.records_added,
            records_updated=self.records_updated,
            failures=self.failures
        )
        self.session.add(log)
