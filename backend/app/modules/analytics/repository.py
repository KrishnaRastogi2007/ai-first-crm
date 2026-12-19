"""Bounded PostgreSQL aggregates for role-scoped analytics."""

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


class AnalyticsRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def is_representative(self, user_id: int) -> bool:
        return bool(await self.db.scalar(text("SELECT EXISTS(SELECT 1 FROM users WHERE id=:id AND role='field_representative')"), {"id": user_id}))

    async def options(self, can_rank: bool, all_products: bool, rep_query: str, product_query: str) -> dict:
        representatives = []
        if can_rank:
            representatives = (await self.db.execute(text("""
                SELECT id, name FROM users WHERE role='field_representative'
                AND (CAST(id AS text)=:q OR strpos(lower(name),lower(:q))>0)
                ORDER BY name,id LIMIT 30
            """), {"q": rep_query})).mappings().all()
        products = (await self.db.execute(text("""
            SELECT id,name FROM products WHERE (:internal OR status='approved')
            AND (CAST(id AS text)=:q OR strpos(lower(name),lower(:q))>0)
            ORDER BY name,id LIMIT 30
        """), {"internal": all_products, "q": product_query})).mappings().all()
        return {"representatives": list(representatives), "products": list(products)}

    async def dashboard(self, params: dict) -> dict:
        # One snapshot for the charts and KPIs. Only aggregate data leaves PostgreSQL.
        result = await self.db.execute(text("""
            WITH settings AS (
                SELECT CAST(:start AS timestamptz) AS start, CAST(:end AS timestamptz) AS finish,
                       CAST(:period_end AS timestamptz) AS due_finish,
                       CAST(:as_of AS timestamptz) AS as_of, CAST(:previous_start AS timestamptz) AS previous_start,
                       CAST(:previous_end AS timestamptz) AS previous_end,
                       CAST(:representative_id AS integer) AS rep, CAST(:product_id AS integer) AS product,
                       CAST(:interaction_type AS text) AS kind, CAST(:personal_scope AS boolean) AS personal,
                       CAST(:can_rank AS boolean) AS can_rank, CAST(:can_review AS boolean) AS can_review,
                       CAST(:can_compare AS boolean) AS can_compare,
                       CAST(:pitch_step AS integer) AS pitch_step, CAST(:activity_step AS integer) AS activity_step,
                       CAST(:activity_monthly AS boolean) AS activity_monthly
            ),
            filtered_interactions AS MATERIALIZED (
                SELECT i.id, i.hcp_id, i.user_id, i.interaction_type, i.interaction_date,
                       i.details->>'sentiment' AS sentiment, i.discussed_products,
                       i.interaction_date >= s.start AND i.interaction_date < s.finish AS current_period
                FROM interactions i CROSS JOIN settings s
                WHERE ((i.interaction_date >= s.start AND i.interaction_date < s.finish)
                    OR (s.can_compare AND i.interaction_date >= s.previous_start AND i.interaction_date < s.previous_end))
                  AND (s.rep IS NULL OR i.user_id=s.rep)
                  AND (s.kind IS NULL OR i.interaction_type=s.kind)
                  AND (s.product IS NULL OR CAST(i.discussed_products AS jsonb) @> jsonb_build_array(jsonb_build_object('id',s.product)))
                  AND (i.request_key IS NULL OR i.request_key NOT LIKE 'whatsapp:%')
            ),
            period_interactions AS MATERIALIZED (
                SELECT * FROM filtered_interactions WHERE current_period
            ),
            assigned AS (
                SELECT h.id FROM hcps h CROSS JOIN settings s
                WHERE h.assigned_to IS NOT NULL AND (s.rep IS NULL OR h.assigned_to=s.rep)
            ),
            product_mentions AS (
                SELECT DISTINCT ON (i.id, p->>'id')
                       i.id AS interaction_id, i.interaction_date, p->>'id' AS product_id, p->>'name' AS name,
                       ((i.interaction_date AT TIME ZONE 'UTC')::date - (s.start AT TIME ZONE 'UTC')::date) / s.pitch_step AS week
                FROM period_interactions i CROSS JOIN settings s
                CROSS JOIN LATERAL jsonb_array_elements(
                    CASE WHEN jsonb_typeof(CAST(i.discussed_products AS jsonb))='array'
                         THEN CAST(i.discussed_products AS jsonb) ELSE '[]'::jsonb END
                ) AS p
                WHERE p->>'id' ~ '^[1-9][0-9]{0,9}$'
                  AND (CASE WHEN p->>'id' ~ '^[1-9][0-9]{0,9}$' THEN CAST(p->>'id' AS bigint) END)<=2147483647
                  AND (s.product IS NULL OR p->>'id'=CAST(s.product AS text))
                  AND NULLIF(trim(p->>'name'),'') IS NOT NULL
                ORDER BY i.id,p->>'id',p->>'name'
            ),
            product_totals AS (
                SELECT CAST(product_id AS integer) AS product_id,
                       (array_agg(name ORDER BY interaction_date DESC,interaction_id DESC))[1] AS name,
                       count(*) AS discussions,
                       ARRAY[count(*) FILTER(WHERE week=0),count(*) FILTER(WHERE week=1),
                             count(*) FILTER(WHERE week=2),count(*) FILTER(WHERE week=3),
                             count(*) FILTER(WHERE week=4)] AS weeks
                FROM product_mentions GROUP BY product_id ORDER BY discussions DESC,product_id LIMIT 8
            ),
            scoped_tasks AS MATERIALIZED (
                SELECT f.id,f.status,f.due_date FROM followups f CROSS JOIN settings s
                WHERE (s.rep IS NULL OR f.assigned_to=s.rep)
                  AND ((s.kind IS NULL AND s.product IS NULL) OR EXISTS (
                      SELECT 1 FROM interactions i WHERE i.id=f.interaction_id
                      AND (NOT s.personal OR i.user_id=s.rep)
                      AND (s.kind IS NULL OR i.interaction_type=s.kind)
                      AND (s.product IS NULL OR CAST(i.discussed_products AS jsonb) @> jsonb_build_array(jsonb_build_object('id',s.product)))
                  ))
            ),
            completion_events AS MATERIALIZED (
                SELECT a.actor_id,a.record_id,(a.created_at>=s.start AND a.created_at<s.finish) AS current_period
                FROM audit_events a CROSS JOIN settings s
                WHERE a.resource='followups' AND a.action IN ('INSERT','UPDATE')
                  AND a.changes->'status'->>'new'='completed'
                  AND ((a.created_at>=s.start AND a.created_at<s.finish)
                    OR (s.can_compare AND a.created_at>=s.previous_start AND a.created_at<s.previous_end))
                  AND (s.rep IS NULL OR a.actor_id=s.rep)
                  AND ((s.kind IS NULL AND s.product IS NULL) OR EXISTS (SELECT 1 FROM scoped_tasks t WHERE t.id=a.record_id))
            ),
            meetings AS (
                SELECT user_id,count(*) AS total FROM period_interactions WHERE interaction_type='meeting' GROUP BY user_id
            ),
            completions AS (
                SELECT actor_id,count(DISTINCT record_id) AS total FROM completion_events WHERE current_period GROUP BY actor_id
            ),
            representatives AS (
                SELECT u.id AS user_id,u.name,u.is_active,coalesce(m.total,0) AS meetings,
                       coalesce(c.total,0) AS completed_followups
                FROM users u CROSS JOIN settings s LEFT JOIN meetings m ON m.user_id=u.id
                LEFT JOIN completions c ON c.actor_id=u.id
                WHERE s.can_rank AND u.role='field_representative' AND (s.rep IS NULL OR u.id=s.rep)
                  AND (coalesce(m.total,0)>0 OR coalesce(c.total,0)>0)
                ORDER BY coalesce(m.total,0)+coalesce(c.total,0) DESC,coalesce(m.total,0) DESC,u.id LIMIT 10
            ),
            backlog AS (
                SELECT count(*) FILTER(WHERE status IN ('pending','in_progress')) AS open_followups,
                       count(*) FILTER(WHERE status IN ('pending','in_progress') AND due_date<s.as_of) AS overdue_followups,
                       count(*) FILTER(WHERE status='pending' AND due_date>=s.as_of AND due_date>=s.start AND due_date<s.due_finish) AS pending,
                       count(*) FILTER(WHERE status='in_progress' AND due_date>=s.as_of AND due_date>=s.start AND due_date<s.due_finish) AS in_progress,
                       count(*) FILTER(WHERE status IN ('pending','in_progress') AND due_date<s.as_of AND due_date>=s.start AND due_date<s.due_finish) AS overdue,
                       count(*) FILTER(WHERE status='completed' AND due_date>=s.start AND due_date<s.due_finish) AS completed,
                       count(*) FILTER(WHERE status='cancelled' AND due_date>=s.start AND due_date<s.due_finish) AS cancelled
                FROM scoped_tasks CROSS JOIN settings s
            ),
            interaction_counts AS (
                SELECT count(*) FILTER(WHERE interaction_type='meeting' AND current_period) AS meetings,
                       count(*) FILTER(WHERE interaction_type='visit' AND current_period) AS visits,
                       count(*) FILTER(WHERE interaction_type='call' AND current_period) AS calls,
                       count(*) FILTER(WHERE interaction_type='meeting' AND NOT current_period) AS previous_meetings,
                       count(*) FILTER(WHERE interaction_type='visit' AND NOT current_period) AS previous_visits,
                       count(*) FILTER(WHERE interaction_type='call' AND NOT current_period) AS previous_calls,
                       count(*) FILTER(WHERE sentiment='positive' AND current_period) AS positive,
                       count(*) FILTER(WHERE sentiment='mixed' AND current_period) AS mixed,
                       count(*) FILTER(WHERE sentiment='negative' AND current_period) AS negative,
                       count(*) FILTER(WHERE sentiment='neutral' AND current_period) AS neutral,
                       count(*) FILTER(WHERE current_period AND (sentiment IS NULL OR sentiment NOT IN ('positive','mixed','negative','neutral'))) AS unrecorded
                FROM filtered_interactions
            ),
            activity AS (
                SELECT CASE WHEN s.activity_monthly THEN date_trunc('month',i.interaction_date AT TIME ZONE 'UTC')::date
                       ELSE (s.start AT TIME ZONE 'UTC')::date +
                            (((i.interaction_date AT TIME ZONE 'UTC')::date-(s.start AT TIME ZONE 'UTC')::date)/s.activity_step)*s.activity_step
                       END AS bucket_date,
                       count(*) FILTER(WHERE interaction_type='meeting') AS meetings,
                       count(*) FILTER(WHERE interaction_type='call') AS calls,
                       count(*) FILTER(WHERE interaction_type='visit') AS visits
                FROM period_interactions i CROSS JOIN settings s GROUP BY bucket_date
            ),
            compliance AS (
                SELECT count(*) FILTER(WHERE r.status IS NULL OR r.status='pending_review') AS pending_review,
                       count(*) FILTER(WHERE r.status='verified') AS verified,
                       count(*) FILTER(WHERE r.status='flagged') AS flagged
                FROM period_interactions i LEFT JOIN interaction_reviews r ON r.interaction_id=i.id
                CROSS JOIN settings s WHERE s.can_review
            ),
            completion_counts AS (
                SELECT count(DISTINCT record_id) FILTER(WHERE current_period) AS current_count,
                       count(DISTINCT record_id) FILTER(WHERE NOT current_period) AS previous_count FROM completion_events
            )
            SELECT jsonb_build_object(
                'assigned_hcps',(SELECT count(*) FROM assigned),
                'contacted_hcps',(SELECT count(DISTINCT i.hcp_id) FROM period_interactions i JOIN assigned h ON h.id=i.hcp_id),
                'visits',i.visits,'calls',i.calls,'meetings',i.meetings,
                'completed_followups',c.current_count,'open_followups',b.open_followups,'overdue_followups',b.overdue_followups,
                'flagged_reviews',CASE WHEN s.can_review THEN (SELECT count(*) FROM interaction_reviews r
                    JOIN interactions a ON a.id=r.interaction_id WHERE r.status='flagged'
                    AND (s.rep IS NULL OR a.user_id=s.rep) AND (s.kind IS NULL OR a.interaction_type=s.kind)
                    AND (s.product IS NULL OR CAST(a.discussed_products AS jsonb) @> jsonb_build_array(jsonb_build_object('id',s.product)))) END
                ) AS kpis,
                coalesce((SELECT jsonb_agg(to_jsonb(p) ORDER BY p.discussions DESC,p.product_id) FROM product_totals p),'[]'::jsonb) AS products,
                coalesce((SELECT jsonb_agg(to_jsonb(r) ORDER BY r.meetings+r.completed_followups DESC,r.meetings DESC,r.user_id) FROM representatives r),'[]'::jsonb) AS representatives,
                jsonb_build_object('positive',i.positive,'mixed',i.mixed,'negative',i.negative,'neutral',i.neutral,'unrecorded',i.unrecorded) AS sentiment,
                coalesce((SELECT jsonb_agg(to_jsonb(a) ORDER BY a.bucket_date) FROM activity a),'[]'::jsonb) AS activity,
                jsonb_build_object('pending',b.pending,'in_progress',b.in_progress,'overdue',b.overdue,'completed',b.completed,'cancelled',b.cancelled) AS followup_statuses,
                (SELECT to_jsonb(r) FROM compliance r) AS compliance,
                jsonb_build_object('meetings',i.meetings,'calls',i.calls,'visits',i.visits,'completed_followups',c.current_count) AS current_performance,
                jsonb_build_object('meetings',i.previous_meetings,'calls',i.previous_calls,'visits',i.previous_visits,'completed_followups',c.previous_count) AS previous_performance
            FROM interaction_counts i CROSS JOIN backlog b CROSS JOIN completion_counts c CROSS JOIN settings s
        """), params)
        return dict(result.mappings().one())
