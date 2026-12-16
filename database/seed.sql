USE repairlens_service_center;

-- 이 파일의 이름, 제품, 가격, 구역과 선반은 수업 시연용이다.
INSERT INTO demo_actors VALUES
    ('customer-a', '고객 A', 'customer'), ('customer-b', '고객 B', 'customer'),
    ('center', '센터 담당자', 'center'),
    ('tech-a', '기사 A', 'technician'), ('tech-b', '기사 B', 'technician')
ON DUPLICATE KEY UPDATE name = demo_actors.name;

INSERT INTO service_zones VALUES
    (1, '동부 시연 구역'), (2, '중부 시연 구역'), (3, '서부 시연 구역')
ON DUPLICATE KEY UPDATE name = service_zones.name;

INSERT INTO models VALUES
    (1, '세탁기', 'RL-WASH-100', '시연용 세탁기 100', 28000),
    (2, '세탁기', 'RL-WASH-200', '시연용 세탁기 200', 30000),
    (3, '냉장고', 'RL-COOL-100', '시연용 냉장고 100', 35000),
    (4, '냉장고', 'RL-COOL-200', '시연용 냉장고 200', 38000),
    (5, '진공청소기', 'RL-VAC-100', '시연용 진공청소기 100', 18000),
    (6, '진공청소기', 'RL-VAC-200', '시연용 진공청소기 200', 22000)
ON DUPLICATE KEY UPDATE name = models.name;

INSERT INTO parts VALUES
    (1, 'RL-DRN-H100', '배수 호스', 12000),
    (2, 'RL-DRN-F100', '배수 필터', 9000),
    (3, 'RL-COOL-TH1', '온도 센서', 24000),
    (4, 'RL-COOL-FN1', '순환 팬', 35000),
    (5, 'RL-VAC-F100', '먼지 필터', 8000),
    (6, 'RL-VAC-B100', '브러시 헤드', 17000)
ON DUPLICATE KEY UPDATE name = parts.name;

INSERT INTO model_parts VALUES
    (1, 1), (1, 2), (2, 1), (2, 2), (3, 3), (3, 4), (4, 3), (4, 4),
    (5, 5), (5, 6), (6, 5), (6, 6)
ON DUPLICATE KEY UPDATE model_id = model_parts.model_id;

INSERT INTO part_stock (part_id, bin_code, quantity) VALUES
    (1, 'A-01', 24), (2, 'A-02', 24), (3, 'B-01', 16),
    (4, 'B-02', 16), (5, 'C-01', 18), (6, 'C-02', 18)
ON DUPLICATE KEY UPDATE part_id = part_stock.part_id;
