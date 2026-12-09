-- Role used by the public dashboard: read-only. If its password leaks through Streamlit Cloud,
-- nobody can delete or change the history.
-- Run it in the Neon SQL Editor AFTER the first collection (the tables must exist).
-- Use a long random password with letters and digits only; Neon rejects weak passwords.

CREATE ROLE dashboard_reader WITH LOGIN PASSWORD 'replace-with-a-long-random-password';
GRANT CONNECT ON DATABASE neondb TO dashboard_reader;
GRANT USAGE ON SCHEMA public TO dashboard_reader;
GRANT SELECT ON prices, meta TO dashboard_reader;
