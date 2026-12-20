-- ---------------------------------------------------------------------------
-- 03  cleaning
--
-- The six normalisation rules from SQL/SQLQuery1(railway_cleaning).sql, run
-- non-interactively. They are the original statements, unchanged apart from the
-- schema name: the file used dbo.railway, this runs on main.railway.
--
-- What is NOT here: the CREATE DATABASE (the engine creates the database file
-- if it is missing, so a re-run never fails on "database already exists"), the
-- USE statement, and the twenty-odd exploratory SELECTs that were interleaved
-- with the UPDATEs. Those SELECTs are preserved in sql/99_profiling.sql, which
-- the pipeline never runs; `python -m rail_rebuild profile` runs them on demand.
--
-- Idempotent: every rule is a value replacement, so running the file twice
-- changes nothing the second time.
-- ---------------------------------------------------------------------------

-- Reason_for_Delay: merge the two spellings of the same cause
-- (original lines 46-48, 50-52, 54-56)
UPDATE railway SET Reason_for_Delay = 'Weather'        WHERE Reason_for_Delay = 'Weather Conditions';
UPDATE railway SET Reason_for_Delay = 'Staffing'       WHERE Reason_for_Delay = 'Staff Shortage';
UPDATE railway SET Reason_for_Delay = 'Signal Failure' WHERE Reason_for_Delay = 'Signal failure';

-- Reason_for_Delay: an on-time journey has no delay reason, not a missing one
-- (original lines 58-60). All 27,481 blank reasons in the file belong to
-- On Time rows, so this fills every blank and touches no delayed row.
UPDATE railway SET Reason_for_Delay = 'No Delay'
WHERE Journey_Status = 'On Time' AND Reason_for_Delay IS NULL;

-- Station names: one station, two spellings
-- (original lines 94-96, 98-100)
UPDATE railway SET Departure_Station   = 'Edinburgh' WHERE Departure_Station   = 'Edinburgh Waverley';
UPDATE railway SET Arrival_Destination = 'Edinburgh' WHERE Arrival_Destination = 'Edinburgh Waverley';
