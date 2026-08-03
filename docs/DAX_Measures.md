# DAX Measure Library

Complete reference for the HR Analytics dashboard — **4 calculated columns** and **22 measures**, grouped by purpose.

---

## Calendar Table

```dax
Calendar =
ADDCOLUMNS (
    CALENDAR ( DATE ( 2005, 1, 1 ), DATE ( 2020, 12, 31 ) ),
    "Year",       YEAR ( [Date] ),
    "Month No",   MONTH ( [Date] ),
    "Month",      FORMAT ( [Date], "MMM" ),
    "Year-Month", FORMAT ( [Date], "YYYY-MM" )
)
```

Marked as a date table. Actively related to `Leaves[Date]` and `Training[Date]`; intentionally **not** related to `Employee` (see README — point-in-time headcount pattern).

---

## Calculated Columns — `Employee`

### Tenure (Years)

Measured to the exit date for leavers, and to the reporting snapshot only for active staff.

```dax
Tenure (Years) =
VAR EndRef =
    IF ( ISBLANK ( Employee[Exit_Date] ),
         DATE ( 2020, 12, 31 ),   -- still active: measure to latest period
         Employee[Exit_Date] )    -- exited: measure only up to exit date
RETURN
    DATEDIFF ( Employee[Date_Of_Employment], EndRef, YEAR )
```

### Tenure Band

```dax
Tenure Band =
VAR t = Employee[Tenure (Years)]
RETURN
SWITCH (
    TRUE (),
    t <= 2,  "0-2 Years",
    t <= 5,  "3-5 Years",
    t <= 10, "6-10 Years",
    "11+ Years"
)
```

### Tenure Band Sort

Derived from `Tenure (Years)` rather than from `Tenure Band` — referencing the band column here would create a circular dependency when applying *Sort by column*.

```dax
Tenure Band Sort =
VAR t = Employee[Tenure (Years)]
RETURN
SWITCH ( TRUE (),
    t <= 2, 1,
    t <= 5, 2,
    t <= 10, 3,
    4 )
```

### Age

```dax
Age = DATEDIFF ( Employee[_Date_Of_Birth], DATE ( 2020, 12, 31 ), YEAR )
```

---

## 1. Base KPIs

```dax
Total Employees = DISTINCTCOUNT ( Employee[Employee_Id] )
```

```dax
Active Employees = CALCULATE ( [Total Employees], Employee[Employment_Status] = "Active" )
```

```dax
Exited Employees = CALCULATE ( [Total Employees], Employee[Employment_Status] <> "Active" )
```

> `Active Employees` reads the current status flag and is time-invariant. For anything with a date context, use `Active Headcount` below.

---

## 2. Point-in-Time Headcount

The core measure — reconstructs who was employed on the selected date from hire and exit dates. Used by Requirements 1, 2, 3 and 9.

```dax
Active Headcount =
VAR AsOf = MAX ( 'Calendar'[Date] )
RETURN
CALCULATE (
    DISTINCTCOUNT ( Employee[Employee_Id] ),
    FILTER (
        Employee,
        Employee[Date_Of_Employment] <= AsOf
            && ( ISBLANK ( Employee[Exit_Date] ) || Employee[Exit_Date] > AsOf )
    )
)
```

> **Parentheses are load-bearing.** `&&` binds tighter than `||`, so omitting the brackets around the OR silently evaluates as `(hired && no exit) || (exit > AsOf)`, which counts future leavers as active before they were hired.

---

## 3. Attrition

```dax
Beginning Headcount =
VAR StartDate = MIN ( 'Calendar'[Date] )
RETURN
CALCULATE (
    DISTINCTCOUNT ( Employee[Employee_Id] ),
    FILTER (
        Employee,
        Employee[Date_Of_Employment] < StartDate
            && ( ISBLANK ( Employee[Exit_Date] ) || Employee[Exit_Date] >= StartDate )
    )
)
```

> Uses strict `<` — someone hired on day 1 of the period was not on board at its start.

```dax
Ending Headcount =
VAR EndDate = MAX ( 'Calendar'[Date] )
RETURN
CALCULATE (
    DISTINCTCOUNT ( Employee[Employee_Id] ),
    FILTER (
        Employee,
        Employee[Date_Of_Employment] <= EndDate
            && ( ISBLANK ( Employee[Exit_Date] ) || Employee[Exit_Date] > EndDate )
    )
)
```

```dax
Average Headcount = DIVIDE ( [Beginning Headcount] + [Ending Headcount], 2 )
```

```dax
Attrition % = DIVIDE ( [Beginning Headcount] - [Ending Headcount], [Average Headcount] )
```

> Client-specified formula. Measures **net headcount change**, so it returns negative values in growth years.

```dax
Terminations =
VAR s = MIN ( 'Calendar'[Date] )
VAR e = MAX ( 'Calendar'[Date] )
RETURN
CALCULATE (
    DISTINCTCOUNT ( Employee[Employee_Id] ),
    FILTER ( Employee,
        NOT ISBLANK ( Employee[Exit_Date] )
            && Employee[Exit_Date] >= s
            && Employee[Exit_Date] <= e )
)
```

```dax
Attrition % (Standard) = DIVIDE ( [Terminations], [Average Headcount] )
```

> Conventional turnover metric, reported alongside the client formula so both interpretations are visible.

---

## 4. Leaves

```dax
Total Leaves = COUNTROWS ( Leaves )
```

```dax
Dept Leave Rank =
IF ( HASONEVALUE ( Department[Department] ),
     RANKX ( ALL ( Department[Department] ), [Total Leaves], , DESC, DENSE ) )
```

```dax
Rank 1 Leave Dept =
VAR t = ADDCOLUMNS ( ALL ( Department[Department] ), "@L", [Total Leaves] )
RETURN MAXX ( TOPN ( 1, t, [@L], DESC ), Department[Department] )
```

```dax
Leaves Last Year = CALCULATE ( [Total Leaves], SAMEPERIODLASTYEAR ( 'Calendar'[Date] ) )
```

```dax
Leave Change % = DIVIDE ( [Total Leaves] - [Leaves Last Year], [Leaves Last Year] )
```

> *(current period − prior period) ÷ prior period.* Returns blank on this dataset — all leave records fall in 2020, so there is no prior-year baseline.

```dax
Leaves Prev Month = CALCULATE ( [Total Leaves], DATEADD ( 'Calendar'[Date], -1, MONTH ) )
```

```dax
Leave Change % MoM = DIVIDE ( [Total Leaves] - [Leaves Prev Month], [Leaves Prev Month] )
```

---

## 5. Training

```dax
Total Training Cost = SUM ( Training[Training Cost] )
```

```dax
Total Training Hours = SUM ( Training[Man Hrs] )
```

```dax
Max Dept Training Cost = MAXX ( ALL ( Department[Department] ), [Total Training Cost] )
```

```dax
Top Training Cost Dept =
VAR t = ADDCOLUMNS ( ALL ( Department[Department] ), "@C", [Total Training Cost] )
RETURN MAXX ( TOPN ( 1, t, [@C], DESC ), Department[Department] )
```

```dax
Cost Per Training Hour = DIVIDE ( [Total Training Cost], [Total Training Hours] )
```

---

## 6. Department Ranking

```dax
Top Headcount Dept =
VAR t = ADDCOLUMNS ( ALL ( Department[Department] ), "@HC", [Active Headcount] )
RETURN MAXX ( TOPN ( 1, t, [@HC], DESC ), Department[Department] )
```

---

## Validation Reference

All measures were reconciled against an independently computed reference set derived from the source workbook by [`scripts/validate_hr_data.py`](../scripts/validate_hr_data.py). Expected outputs:

| Measure | Context | Expected |
|---|---|---:|
| `Active Headcount` | No date filter (2020 snapshot) | 652 |
| `Active Headcount` | Year = 2005 | 44 |
| `Active Headcount` | Year = 2015 | 506 |
| `Beginning Headcount` | Year = 2009 | 240 |
| `Ending Headcount` | Year = 2009 | 314 |
| `Attrition %` | Year = 2009 | −26.71% |
| `Total Leaves` | Year = 2020 | 7,048 |
| `Total Training Cost` | All | $80,037,316 |
| `Top Headcount Dept` | All | Operations |
| `Rank 1 Leave Dept` | All | Operations |

Full year-by-year answer key is in `Power_BI_Build_Guide.pdf`, Section 11.
