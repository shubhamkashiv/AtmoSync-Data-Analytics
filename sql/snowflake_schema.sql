-- Provision the AtmoSync Snowflake objects using the SYSADMIN role.
USE ROLE SYSADMIN;

-- Create the project database if it does not already exist.
CREATE DATABASE IF NOT EXISTS ATMOSYNC_DB;

-- Create the raw sensor-data schema inside the project database.
CREATE SCHEMA IF NOT EXISTS ATMOSYNC_DB.RAW_DATA;

-- Create the table used by pipeline/snowflake_writer.py for sensor inserts.
CREATE TABLE IF NOT EXISTS ATMOSYNC_DB.RAW_DATA.SENSOR_READINGS (
    CONTAINER_ID VARCHAR(50),
    TIMESTAMP TIMESTAMP_NTZ,
    TEMPERATURE FLOAT,
    HUMIDITY FLOAT,
    VIBRATION FLOAT,
    INGESTED_AT TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP()
);
