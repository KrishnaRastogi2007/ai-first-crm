"""Bounded PostgreSQL aggregates; never fetch raw CRM records for charts."""

from datetime import datetime

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


class AnalyticsRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def dashboard(self, start: datetime, end: datetime, as_of: datetime) -> dict:
        # One statement gives every metric the same PostgreSQL snapshot. Only the
        # selected month is scanned for historical charts; backlog KPIs are live.
        result = await self.db.execute(text("""
            WITH period_interactions AS MATERIALIZED (
                SELECT id, user_id, interaction_type, interaction_date,
                       details->>'sentiment' AS sentiment, discussed_products
                FROM interactions
                WHERE interaction_date >= :start AND interaction_date < :end
                  AND (request_key IS NULL OR request_key NOT LIKE 'whatsapp:%')
            ),
            product_mentions AS (
                SELECT DISTINCT ON (i.id, product->>'id')
                       i.id AS interaction_id, i.interaction_date,
                       product->>'id' AS product_id, product->>'name' AS name,
                       (EXTRACT(DAY FROM i.interaction_date AT TIME ZONE 'UTC')::int - 1) / 7 AS week
                FROM period_interactions i
                CROSS JOIN LATERAL jsonb_array_elements(
                    CASE WHEN jsonb_typeof(CAST(i.discussed_products AS jsonb)) = 'array'
                         THEN CAST(i.discussed_products AS jsonb) ELSE '[]'::jsonb END
                ) AS product
                WHERE product->>'id' ~ '^[1-9][0-9]{0,9}$'
                  AND (CASE WHEN product->>'id' ~ '^[1-9][0-9]{0,9}$'
                            THEN CAST(product->>'id' AS bigint) END) <= 2147483647
                  AND NULLIF(trim(product->>'name'), '') IS NOT NULL
                ORDER BY i.id, product->>'id', product->>'name'
            ),
            product_totals AS (
                SELECT CAST(product_id AS integer) AS product_id,
                       (array_agg(name ORDER BY interaction_date DESC, interaction_id DESC))[1] AS name,
                       count(*) AS discussions,
                       ARRAY[count(*) FILTER (WHERE week=0), count(*) FILTER (WHERE week=1),
                             count(*) FILTER (WHERE week=2), count(*) FILTER (WHERE week=3),
                             count(*) FILTER (WHERE week=4)] AS weeks
                FROM product_mentions GROUP BY product_id
                ORDER BY discussions DESC, product_id LIMIT 8
            ),
            meetings AS (
                SELECT user_id, count(*) AS total FROM period_interactions
                WHERE interaction_type='meeting' GROUP BY user_id
            ),
            completions AS (
                SELECT actor_id, count(DISTINCT record_id) AS total
                FROM audit_events
                WHERE resource='followups' AND action IN ('INSERT','UPDATE')
                  AND changes->'status'->>'new'='completed'
                  AND created_at >= :start AND created_at < :end
                GROUP BY actor_id
            ),
            representatives AS (
                SELECT u.id AS user_id, u.name, u.is_active,
                       coalesce(m.total,0) AS meetings,
                       coalesce(c.total,0) AS completed_followups
                FROM users u LEFT JOIN meetings m ON m.user_id=u.id
                LEFT JOIN completions c ON c.actor_id=u.id
                WHERE u.role='field_representative'
                  AND (coalesce(m.total,0)>0 OR coalesce(c.total,0)>0)
                ORDER BY coalesce(m.total,0)+coalesce(c.total,0) DESC,
                         coalesce(m.total,0) DESC, u.id LIMIT 10
            ),
            backlog AS (
                SELECT count(*) AS open_followups,
                       count(*) FILTER (WHERE due_date < :as_of) AS overdue_followups
                FROM followups WHERE status IN ('pending','in_progress')
            ),
            interaction_counts AS (
                SELECT count(*) FILTER (WHERE interaction_type='visit') AS visits,
                       count(*) FILTER (WHERE interaction_type='call') AS calls,
                       count(*) FILTER (WHERE sentiment='positive') AS positive,
                       count(*) FILTER (WHERE sentiment='mixed') AS mixed,
                       count(*) FILTER (WHERE sentiment='negative') AS negative,
                       count(*) FILTER (WHERE sentiment='neutral') AS neutral,
                       count(*) FILTER (WHERE sentiment IS NULL OR sentiment NOT IN
                         ('positive','mixed','negative','neutral')) AS unrecorded
                FROM period_interactions
            )
            SELECT jsonb_build_object(
                    'assigned_hcps', (SELECT count(*) FROM hcps WHERE assigned_to IS NOT NULL),
                    'visits', i.visits, 'calls', i.calls,
                    'open_followups', b.open_followups, 'overdue_followups', b.overdue_followups,
                    'flagged_reviews', (SELECT count(*) FROM interaction_reviews WHERE status='flagged')
                ) AS kpis,
                coalesce((SELECT jsonb_agg(to_jsonb(p) ORDER BY p.discussions DESC,p.product_id)
                          FROM product_totals p), '[]'::jsonb) AS products,
                coalesce((SELECT jsonb_agg(to_jsonb(r) ORDER BY r.meetings+r.completed_followups DESC,
                                             r.meetings DESC,r.user_id) FROM representatives r), '[]'::jsonb) AS representatives,
                jsonb_build_object('positive',i.positive,'mixed',i.mixed,'negative',i.negative,
                                   'neutral',i.neutral,'unrecorded',i.unrecorded) AS sentiment
            FROM interaction_counts i CROSS JOIN backlog b
        """), {"start": start, "end": end, "as_of": as_of})
        return dict(result.mappings().one())
