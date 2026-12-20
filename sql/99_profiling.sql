-- ---------------------------------------------------------------------------
-- 99  profiling  (NOT part of the build)
--
-- The exploratory queries that were interleaved with the cleaning UPDATEs in
-- SQLQuery1(railway_cleaning).sql. They answer questions, they change nothing,
-- so they are out of the pipeline and available on demand:
--
--     python -m rail_rebuild profile
--
-- Kept because they are the evidence behind the cleaning rules: the null
-- counts, the duplicate check, the distinct value lists that showed 'Weather'
-- and 'Weather Conditions' were the same cause, and the Edinburgh spellings.
-- ---------------------------------------------------------------------------

-- Count nulls in the key columns (original lines 7-19)
SELECT
    COUNT(*) AS Total_Rows,
    SUM(CASE WHEN Railcard IS NULL THEN 1 ELSE 0 END)           AS Missing_Railcard,
    SUM(CASE WHEN Actual_Arrival_Time IS NULL THEN 1 ELSE 0 END) AS Missing_Actual_Arrival,
    SUM(CASE WHEN Reason_for_Delay IS NULL THEN 1 ELSE 0 END)    AS Missing_Reason
FROM railway_raw;

-- Duplicate transaction ids (original lines 21-26)
SELECT Transaction_ID, COUNT(*) AS Duplicate_Count
FROM railway_raw
GROUP BY Transaction_ID
HAVING COUNT(*) > 1;

-- Distinct values of every categorical column (original lines 28-44)
-- Railcard
SELECT Railcard, COUNT(*) AS n FROM railway_raw GROUP BY 1 ORDER BY 2 DESC;

-- Journey_Status
SELECT Journey_Status, COUNT(*) AS n FROM railway_raw GROUP BY 1 ORDER BY 2 DESC;

-- Ticket_Type
SELECT Ticket_Type, COUNT(*) AS n FROM railway_raw GROUP BY 1 ORDER BY 2 DESC;

-- Payment_Method
SELECT Payment_Method, COUNT(*) AS n FROM railway_raw GROUP BY 1 ORDER BY 2 DESC;

-- Ticket_Class
SELECT Ticket_Class, COUNT(*) AS n FROM railway_raw GROUP BY 1 ORDER BY 2 DESC;

-- Reason_for_Delay
SELECT Reason_for_Delay, COUNT(*) AS n FROM railway_raw GROUP BY 1 ORDER BY 2 DESC;

-- Delay reason for journeys with no actual arrival (original lines 65-70)
SELECT Journey_Status, COUNT(*) AS Missing_Arrival
FROM railway_raw
WHERE Actual_Arrival_Time IS NULL
GROUP BY Journey_Status;

-- Price sanity (original lines 72-80)
SELECT MIN(Price) AS Minimum_Price, MAX(Price) AS Maximum_Price, AVG(Price) AS Average_Price
FROM railway_raw;
SELECT COUNT(*) AS Rows_With_Non_Positive_Price FROM railway_raw WHERE Price <= 0;

-- Purchases dated after the journey (original lines 82-84)
SELECT COUNT(*) AS Purchased_After_Journey
FROM railway_raw
WHERE Date_of_Purchase > Date_of_Journey;

-- Station lists, raw vs cleaned (original lines 86-92 and 102-108)
-- Departure stations, raw
SELECT Departure_Station, COUNT(*) AS n FROM railway_raw GROUP BY 1 ORDER BY 2 DESC;

-- Arrival destinations, raw
SELECT Arrival_Destination, COUNT(*) AS n FROM railway_raw GROUP BY 1 ORDER BY 2 DESC;

-- Departure stations, cleaned
SELECT Departure_Station, COUNT(*) AS n FROM railway GROUP BY 1 ORDER BY 2 DESC;

-- Arrival destinations, cleaned
SELECT Arrival_Destination, COUNT(*) AS n FROM railway GROUP BY 1 ORDER BY 2 DESC;
