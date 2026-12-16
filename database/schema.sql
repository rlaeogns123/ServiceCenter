CREATE DATABASE IF NOT EXISTS repairlens_service_center
    CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
USE repairlens_service_center;

CREATE TABLE IF NOT EXISTS demo_actors (
    actor_id VARCHAR(24) PRIMARY KEY,
    name VARCHAR(40) NOT NULL,
    role ENUM('customer', 'center', 'technician') NOT NULL
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS service_zones (
    zone_id SMALLINT UNSIGNED PRIMARY KEY,
    name VARCHAR(50) NOT NULL UNIQUE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS models (
    model_id SMALLINT UNSIGNED PRIMARY KEY,
    category VARCHAR(40) NOT NULL,
    model_code VARCHAR(24) NOT NULL UNIQUE,
    name VARCHAR(80) NOT NULL,
    labor_fee INT UNSIGNED NOT NULL,
    INDEX ix_models_category (category)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS parts (
    part_id SMALLINT UNSIGNED PRIMARY KEY,
    part_code VARCHAR(24) NOT NULL UNIQUE,
    name VARCHAR(60) NOT NULL,
    unit_price INT UNSIGNED NOT NULL
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS model_parts (
    model_id SMALLINT UNSIGNED NOT NULL,
    part_id SMALLINT UNSIGNED NOT NULL,
    PRIMARY KEY (model_id, part_id),
    FOREIGN KEY (model_id) REFERENCES models (model_id),
    FOREIGN KEY (part_id) REFERENCES parts (part_id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS part_stock (
    part_id SMALLINT UNSIGNED PRIMARY KEY,
    bin_code VARCHAR(16) NOT NULL,
    quantity SMALLINT UNSIGNED NOT NULL,
    reserved SMALLINT UNSIGNED NOT NULL DEFAULT 0,
    CHECK (reserved <= quantity),
    FOREIGN KEY (part_id) REFERENCES parts (part_id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS service_requests (
    request_id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    customer_id VARCHAR(24) NOT NULL,
    submission_id BINARY(16) NOT NULL,
    model_id SMALLINT UNSIGNED NOT NULL,
    zone_id SMALLINT UNSIGNED NOT NULL,
    technician_id VARCHAR(24) NULL,
    issue VARCHAR(240) NOT NULL,
    status ENUM('submitted', 'assigned', 'en_route', 'on_site', 'quoting',
                'awaiting_payment', 'paid', 'completed', 'unrepairable') NOT NULL DEFAULT 'submitted',
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    UNIQUE (customer_id, submission_id),
    INDEX ix_customer_recent (customer_id, request_id),
    INDEX ix_technician_recent (technician_id, request_id),
    INDEX ix_service_status (status, request_id),
    FOREIGN KEY (customer_id) REFERENCES demo_actors (actor_id),
    FOREIGN KEY (technician_id) REFERENCES demo_actors (actor_id),
    FOREIGN KEY (model_id) REFERENCES models (model_id),
    FOREIGN KEY (zone_id) REFERENCES service_zones (zone_id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS request_events (
    event_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    request_id INT UNSIGNED NOT NULL,
    actor_id VARCHAR(24) NOT NULL,
    kind VARCHAR(32) NOT NULL,
    message VARCHAR(200) NOT NULL,
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    INDEX ix_request_events (request_id, event_id),
    FOREIGN KEY (request_id) REFERENCES service_requests (request_id),
    FOREIGN KEY (actor_id) REFERENCES demo_actors (actor_id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS repair_quotes (
    request_id INT UNSIGNED PRIMARY KEY,
    part_id SMALLINT UNSIGNED NULL,
    part_quantity SMALLINT UNSIGNED NOT NULL,
    part_unit_price INT UNSIGNED NOT NULL,
    labor_fee INT UNSIGNED NOT NULL,
    revision INT UNSIGNED NOT NULL DEFAULT 1,
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    CHECK ((part_id IS NULL AND part_quantity = 0 AND part_unit_price = 0)
           OR (part_id IS NOT NULL AND part_quantity BETWEEN 1 AND 5)),
    FOREIGN KEY (request_id) REFERENCES service_requests (request_id),
    FOREIGN KEY (part_id) REFERENCES parts (part_id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS demo_payments (
    request_id INT UNSIGNED PRIMARY KEY,
    amount INT UNSIGNED NOT NULL,
    paid_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    FOREIGN KEY (request_id) REFERENCES repair_quotes (request_id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS repair_work (
    work_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    request_id INT UNSIGNED NOT NULL,
    technician_id VARCHAR(24) NOT NULL,
    phase ENUM('diagnosis', 'repair') NOT NULL,
    note VARCHAR(240) NOT NULL,
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    UNIQUE (request_id, phase),
    FOREIGN KEY (request_id) REFERENCES service_requests (request_id),
    FOREIGN KEY (technician_id) REFERENCES demo_actors (actor_id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS part_usage (
    work_id BIGINT UNSIGNED NOT NULL,
    part_id SMALLINT UNSIGNED NOT NULL,
    quantity SMALLINT UNSIGNED NOT NULL CHECK (quantity BETWEEN 1 AND 5),
    PRIMARY KEY (work_id, part_id),
    FOREIGN KEY (work_id) REFERENCES repair_work (work_id),
    FOREIGN KEY (part_id) REFERENCES parts (part_id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS replacement_recommendations (
    request_id INT UNSIGNED PRIMARY KEY,
    model_id SMALLINT UNSIGNED NOT NULL,
    reason VARCHAR(240) NOT NULL,
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    FOREIGN KEY (request_id) REFERENCES service_requests (request_id),
    FOREIGN KEY (model_id) REFERENCES models (model_id)
) ENGINE=InnoDB;
