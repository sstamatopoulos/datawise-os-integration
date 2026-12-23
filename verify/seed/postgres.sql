-- A historian's long table: one row per tag per reading, timestamps stored
-- the way most historians store them -- naive, in the plant's local time
-- (Europe/Riga here). The gate's `timezone:` option has to turn them back into
-- instants; verify/expect.yaml checks every value against its UTC timestamp,
-- so an hour's shift anywhere fails the run.
--
-- Values follow verify/sim/seed.py:
--   temperature(t) = 20 + 0.5 * ((t / 3600) % 10)       t = Unix seconds
--   energy(t)      = 0.25 * (t / 3600)

CREATE TABLE history (
    tagname  text             NOT NULL,
    ts       timestamp        NOT NULL,     -- without time zone, local
    value    double precision NOT NULL
);

INSERT INTO history (tagname, ts, value)
SELECT 'AHU1.SupplyTemp',
       h AT TIME ZONE 'Europe/Riga',
       20 + 0.5 * ((extract(epoch FROM h)::bigint / 3600) % 10)
FROM generate_series(date_trunc('hour', now()) - interval '47 hours', date_trunc('hour', now()), interval '1 hour') AS h
UNION ALL
SELECT 'AHU1.Energy',
       h AT TIME ZONE 'Europe/Riga',
       0.25 * (extract(epoch FROM h)::bigint / 3600)
FROM generate_series(date_trunc('hour', now()) - interval '47 hours', date_trunc('hour', now()), interval '1 hour') AS h
UNION ALL
-- A tag nobody asked for: it must not come back.
SELECT 'AHU2.SupplyTemp', h AT TIME ZONE 'Europe/Riga', 99
FROM generate_series(date_trunc('hour', now()) - interval '47 hours', date_trunc('hour', now()), interval '1 hour') AS h;

-- What the gate should be given: SELECT and nothing else.
CREATE ROLE gate LOGIN PASSWORD 'verify-password';
GRANT SELECT ON history TO gate;
