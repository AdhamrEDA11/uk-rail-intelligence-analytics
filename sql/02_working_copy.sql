-- ---------------------------------------------------------------------------
-- 02  working copy                                         (T-SQL, runs on both)
--
-- Was: a hand-written SELECT ... INTO that lived in no file, after a manual
-- copy of the raw table. railway is the table everything downstream reads, so
-- its shape is written down here instead of being implied by a query.
--
-- Two decisions the original made silently, during the hand export, are made
-- explicitly here:
--
--   Refund_Request   'Yes'/'No' text -> BIT (SQL Server's boolean)
--   Journey_Date_Clean / Purchase_Date_Clean
--                    the two extra date columns the committed CSV carries.
--                    They are exact copies of Date_of_Journey and
--                    Date_of_Purchase (checked on all 31,653 rows), and no
--                    notebook, script or SQL file in the repository reads them.
--                    They are kept, not dropped, only so the exported CSV keeps
--                    the same 20 columns Power BI already points at.
-- ---------------------------------------------------------------------------

DROP TABLE IF EXISTS railway;

CREATE TABLE railway (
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
    Refund_Request      BIT,
    Journey_Date_Clean  DATE,
    Purchase_Date_Clean DATE,
    source_row          INT
);

INSERT INTO railway (
    Transaction_ID, Date_of_Purchase, Time_of_Purchase, Purchase_Type, Payment_Method,
    Railcard, Ticket_Class, Ticket_Type, Price, Departure_Station, Arrival_Destination,
    Date_of_Journey, Departure_Time, Arrival_Time, Actual_Arrival_Time, Journey_Status,
    Reason_for_Delay, Refund_Request, Journey_Date_Clean, Purchase_Date_Clean, source_row
)
SELECT
    Transaction_ID,
    Date_of_Purchase,
    Time_of_Purchase,
    Purchase_Type,
    Payment_Method,
    Railcard,
    Ticket_Class,
    Ticket_Type,
    Price,
    Departure_Station,
    Arrival_Destination,
    Date_of_Journey,
    Departure_Time,
    Arrival_Time,
    Actual_Arrival_Time,
    Journey_Status,
    Reason_for_Delay,
    CAST(CASE WHEN Refund_Request = 'Yes' THEN 1 ELSE 0 END AS BIT),
    CAST(Date_of_Journey  AS DATE),
    CAST(Date_of_Purchase AS DATE),
    source_row
FROM railway_raw;
