USE repairlens_service_center;

-- 접수 상태, 방문 구역, 배정된 기사
SELECT r.request_id, m.model_code, z.name AS zone, c.name AS customer,
       t.name AS technician, r.status, r.created_at
FROM service_requests r JOIN models m USING (model_id) JOIN service_zones z USING (zone_id)
JOIN demo_actors c ON c.actor_id = r.customer_id
LEFT JOIN demo_actors t ON t.actor_id = r.technician_id
ORDER BY r.request_id DESC;

-- 접수별 모의 결제와 확정 견적
SELECT q.request_id, p.name AS part, q.part_quantity,
       q.labor_fee + q.part_unit_price * q.part_quantity AS quote_amount, d.amount AS demo_paid, d.paid_at
FROM repair_quotes q LEFT JOIN parts p USING (part_id) LEFT JOIN demo_payments d USING (request_id)
ORDER BY q.request_id DESC;

-- 부품의 남은 수량과 누적 사용량
SELECT p.part_code, p.name, s.bin_code, s.quantity AS on_hand, s.reserved,
       s.quantity - s.reserved AS available, COALESCE(SUM(u.quantity), 0) AS used
FROM parts p JOIN part_stock s USING (part_id) LEFT JOIN part_usage u USING (part_id)
GROUP BY p.part_id, s.bin_code, s.quantity, s.reserved
ORDER BY s.bin_code;

-- 고객이 보는 단계 이력
SELECT e.request_id, a.name AS actor, e.kind, e.message, e.created_at
FROM request_events e JOIN demo_actors a USING (actor_id)
ORDER BY e.event_id DESC;

-- 수리 불가 접수에 대해 센터가 안내한 대체 모델
SELECT r.request_id, old.model_code AS original_model, replacement.model_code AS recommended_model, p.reason
FROM replacement_recommendations p JOIN service_requests r USING (request_id)
JOIN models old ON old.model_id = r.model_id JOIN models replacement ON replacement.model_id = p.model_id
ORDER BY r.request_id DESC;
