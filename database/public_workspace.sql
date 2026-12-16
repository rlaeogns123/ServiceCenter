USE repairlens_service_center;

CREATE TABLE IF NOT EXISTS service_request_spaces (
    request_id INT UNSIGNED PRIMARY KEY,
    workspace_key BINARY(16) NOT NULL,
    INDEX ix_service_workspace (workspace_key, request_id),
    FOREIGN KEY (request_id) REFERENCES service_requests (request_id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS service_workspace_stock (
    workspace_key BINARY(16) NOT NULL,
    part_id SMALLINT UNSIGNED NOT NULL,
    quantity SMALLINT UNSIGNED NOT NULL,
    reserved SMALLINT UNSIGNED NOT NULL DEFAULT 0,
    PRIMARY KEY (workspace_key, part_id),
    CHECK (reserved <= quantity),
    FOREIGN KEY (part_id) REFERENCES parts (part_id)
) ENGINE=InnoDB;
