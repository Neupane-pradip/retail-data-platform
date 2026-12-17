BEGIN;

-- Latest rejected records per dataset, so data quality can be reported in dbt.
-- Each pipeline run replaces a dataset's rows (the JSON reports stay as well).
CREATE TABLE public.rejections (
    dataset TEXT NOT NULL,
    record_number INTEGER NOT NULL,
    reason TEXT NOT NULL,
    raw_record JSONB NOT NULL,
    rejected_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT rejections_pk
        PRIMARY KEY (dataset, record_number)
);

COMMIT;
