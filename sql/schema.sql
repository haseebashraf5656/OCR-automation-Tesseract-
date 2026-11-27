-- =========================================================
-- OCR Automation Pipeline - Database Schema
-- Engine: SQLite
-- This file is informational / for manual inspection & setup.
-- The authoritative schema is defined via SQLAlchemy models in
-- models/database.py, which creates these tables automatically
-- on first run (Base.metadata.create_all).
-- =========================================================

PRAGMA foreign_keys = ON;

-- ---------------------------------------------------------
-- Table: ocr_records
-- Stores one row per unique document processed by the pipeline.
-- ---------------------------------------------------------
CREATE TABLE IF NOT EXISTS ocr_records (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    file_id             VARCHAR(128)  NOT NULL UNIQUE,
    file_hash           VARCHAR(64)   NOT NULL UNIQUE,
    file_name           VARCHAR(512)  NOT NULL,
    mime_type           VARCHAR(128)  NOT NULL,
    file_size           INTEGER       NOT NULL,
    width               INTEGER,
    height              INTEGER,
    upload_time         DATETIME      NOT NULL,
    drive_link          VARCHAR(1024) NOT NULL,
    raw_text            TEXT,
    clean_text          TEXT,
    confidence          FLOAT,
    processing_status   VARCHAR(32)   NOT NULL DEFAULT 'Pending',
    processing_duration FLOAT,
    created_at          DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at          DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS ix_ocr_records_file_hash    ON ocr_records (file_hash);
CREATE INDEX IF NOT EXISTS ix_ocr_records_status        ON ocr_records (processing_status);
CREATE INDEX IF NOT EXISTS ix_ocr_records_upload_time   ON ocr_records (upload_time);

-- ---------------------------------------------------------
-- Table: error_logs
-- Stores every failed attempt / exception encountered while
-- processing a given file, including retry attempt number.
-- ---------------------------------------------------------
CREATE TABLE IF NOT EXISTS error_logs (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    file_id        VARCHAR(128) NOT NULL,
    error_message  TEXT         NOT NULL,
    retry_attempt  INTEGER      NOT NULL DEFAULT 0,
    timestamp      DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    resolved       BOOLEAN      NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS ix_error_logs_file_id ON error_logs (file_id);
CREATE INDEX IF NOT EXISTS ix_error_logs_resolved ON error_logs (resolved);

-- ---------------------------------------------------------
-- Table: duplicate_logs
-- Separate audit trail of duplicate uploads detected via
-- SHA-256 hash comparison (bonus requirement #4).
-- ---------------------------------------------------------
CREATE TABLE IF NOT EXISTS duplicate_logs (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    file_id             VARCHAR(128) NOT NULL,
    file_name           VARCHAR(512) NOT NULL,
    file_hash           VARCHAR(64)  NOT NULL,
    original_record_id  INTEGER,
    detected_at         DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (original_record_id) REFERENCES ocr_records (id)
);

CREATE INDEX IF NOT EXISTS ix_duplicate_logs_file_hash ON duplicate_logs (file_hash);
