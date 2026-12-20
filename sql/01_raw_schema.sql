-- ---------------------------------------------------------------------------
-- 01  raw landing table                                    (T-SQL, runs on both)
--
-- Replaces the SSMS "Import Flat File" wizard, which was the only thing that
-- ever created this table: the wizard renamed the headers to snake_case, mapped
-- empty strings to NULL, and typed the dates, times and price. Nothing recorded
-- that mapping, so it is written down here.
--
-- Faithful on purpose: values keep the shape they have in the file, except for
-- the types the original analysis relied on (Price for MIN/MAX/AVG, the date and
-- time columns for comparisons). 'None' in Railcard is a literal string in the
-- file, not a NULL, so it stays a string here.
--
-- No key: the raw file is landed as it is, and whether the transaction ids are
-- unique is a fact the audit reports rather than something that aborts a load.
-- source_row records the file's own order, so the export can reproduce the CSV
-- row for row without relying on physical table order.
-- ---------------------------------------------------------------------------

DROP TABLE IF EXISTS railway_raw;

CREATE TABLE railway_raw (
    Transaction_ID      VARCHAR(36),
    Date_of_Purchase    DATE,
    Time_of_Purchase    TIME,
    Purchase_Type       VARCHAR(30),
    Payment_Method      VARCHAR(30),
    Railcard            VARCHAR(30),
    Ticket_Class        VARCHAR(30),
    Ticket_Type         VARCHAR(30),
    Price               INT,
    Departure_Station   VARCHAR(100),
    Arrival_Destination VARCHAR(100),
    Date_of_Journey     DATE,
    Departure_Time      TIME,
    Arrival_Time        TIME,
    Actual_Arrival_Time TIME,
    Journey_Status      VARCHAR(30),
    Reason_for_Delay    VARCHAR(50),
    Refund_Request      VARCHAR(10),
    source_row          INT
);
