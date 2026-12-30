BEGIN;

-- The reason can contain IDs and amounts; the rule is the same text without
-- them, so rejections can be counted per rule.
ALTER TABLE public.rejections
    ADD COLUMN rule TEXT;

-- Best guess for rows that are already stored; the next pipeline run replaces them.
UPDATE public.rejections
SET rule = regexp_replace(reason, '\S*[0-9]\S*', '?', 'g');

ALTER TABLE public.rejections
    ALTER COLUMN rule SET NOT NULL;

COMMIT;
