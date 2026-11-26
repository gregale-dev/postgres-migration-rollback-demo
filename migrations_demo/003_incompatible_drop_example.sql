-- Reference example ONLY (kept outside migrations/ so it does not auto-run).
-- To test `gregale rollback <app> --to vN --restore-databases`:
-- 1. Deploy once with 001 + 002 applied and insert orders.
-- 2. Move or copy this file into migrations/003_drop_fulfillment_note.sql and deploy a broken release.
-- 3. Run `gregale rollback <app> --to <earlier-release> --restore-databases` to restore both code and DB
--    non-destructively into `<db>-before-v<revision>`.
ALTER TABLE orders
    DROP COLUMN IF EXISTS fulfillment_note;
