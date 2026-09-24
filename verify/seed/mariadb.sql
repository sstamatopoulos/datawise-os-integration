-- A metering application's wide table: one row per meter per hour, one column
-- per quantity, timestamps naive and in UTC. Values follow verify/sim/seed.py.

CREATE TABLE heat (
    meter    VARCHAR(32) NOT NULL,
    ts       DATETIME    NOT NULL,
    t_supply DOUBLE      NOT NULL,
    kwh      DOUBLE      NOT NULL
);

SET time_zone = '+00:00';

INSERT INTO heat (meter, ts, t_supply, kwh)
WITH RECURSIVE h (n, ts) AS (
    SELECT 0, TIMESTAMP(DATE_FORMAT(UTC_TIMESTAMP(), '%Y-%m-%d %H:00:00'))
    UNION ALL
    SELECT n + 1, ts - INTERVAL 1 HOUR FROM h WHERE n < 47
)
SELECT '5432', ts,
       20 + 0.5 * ((UNIX_TIMESTAMP(ts) DIV 3600) % 10),
       0.25 * (UNIX_TIMESTAMP(ts) DIV 3600)
FROM h
UNION ALL
SELECT '9999', ts, 99, 99 FROM h;

-- What the gate should be given: SELECT and nothing else.
CREATE USER 'gate'@'%' IDENTIFIED BY 'verify-password';
GRANT SELECT ON verify.heat TO 'gate'@'%';
