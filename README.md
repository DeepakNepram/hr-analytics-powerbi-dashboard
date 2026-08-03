# HR Analytics Dashboard — Power BI

> An end-to-end HR analytics solution built in Power BI for a US-based HR consulting firm, analysing **16 years of employee lifecycle data** (2005–2020) across headcount, attrition, leave and training-investment metrics.

![Power BI](https://img.shields.io/badge/Power%20BI-F2C811?style=for-the-badge&logo=powerbi&logoColor=black)
![DAX](https://img.shields.io/badge/DAX-01579B?style=for-the-badge)
![Power Query](https://img.shields.io/badge/Power%20Query-217346?style=for-the-badge)
![Excel](https://img.shields.io/badge/Microsoft%20Excel-217346?style=for-the-badge&logo=microsoftexcel&logoColor=white)

---

## Table of Contents

- [Business Problem](#business-problem)
- [Dataset](#dataset)
- [Data Model](#data-model)
- [Key DAX Logic](#key-dax-logic)
- [Requirements & Results](#requirements--results)
- [Key Insights](#key-insights)
- [Data Quality & Validation](#data-quality--validation)
- [Dashboard](#dashboard)
- [Repository Structure](#repository-structure)
- [How to Use](#how-to-use)
- [Skills Demonstrated](#skills-demonstrated)

---

## Business Problem

A US-based HR consulting firm operating since 2005 needed reporting support for workforce analysis. Their internal BI team was at capacity, so the engagement was scoped to deliver a set of correctly-calculated reports and a consolidated dashboard covering:

- Active headcount segmented by department and tenure
- Long-run headcount trend (2005–2015)
- Gender and tenure demographics
- Attrition rate for any selected period
- Leave volumes, departmental ranking and period-on-period change
- Training-cost distribution across departments

The emphasis was explicitly on **calculation correctness** — the outputs feed downstream analysis, so every measure had to be verifiably right rather than merely plausible.

---

## Dataset

A five-table HR dataset of **9,740 records** covering the full employee lifecycle.

| Table | Rows | Grain | Contents |
|---|---:|---|---|
| `Employee` | 1,075 | One row per employee | Hire/exit dates, department, grade, gender, education, termination reason, satisfaction |
| `Leaves` | 7,048 | One row per leave taken | Employee, leave type, date |
| `Training` | 536 | One row per employee-training | Training name, type, man-hours, cost |
| `Financial Statistics` | 1,075 | One row per employee | Monthly salary, CTC, bonus, performance rating |
| `Department` | 6 | One row per department | Department name, company cost, headcount target |

**Population:** 1,075 employees — 652 active, 423 exited — across 6 departments, spanning hires from 2005 to 2020.

---

## Data Model

A star schema with `Employee` as the central linking table and a dedicated date dimension.

```
                    ┌──────────────┐
                    │  Department  │
                    └──────┬───────┘
                           │ DepartmentID
                           │
                    ┌──────┴───────┐
       ┌────────────┤   Employee   ├────────────┐
       │            └──────┬───────┘            │
       │                   │                    │
┌──────┴──────┐    ┌───────┴────────┐    ┌──────┴──────┐
│   Leaves    │    │   Financial    │    │  Training   │
└──────┬──────┘    │   Statistics   │    └──────┬──────┘
       │           └────────────────┘           │
       │                                        │
       └──────────────┬─────────────────────────┘
                      │
               ┌──────┴───────┐
               │   Calendar   │  ← also drives point-in-time headcount
               └──────────────┘
```

**Design decision worth highlighting:** `Calendar` is deliberately **not** related to `Employee`. Because an employee has *two* relevant dates (hire and exit), no single relationship can express "was this person employed on date X". Instead the headcount measures read the selected date via `MAX(Calendar[Date])` and filter `Employee` on both dates — while `Calendar` stays actively related to `Leaves` and `Training` so standard time-intelligence still works there.

`Employee[Scenario_Key]` was identified during profiling as an exact match for `Department[DepartmentID]`, and is used as the join key.

---

## Key DAX Logic

**Point-in-time active headcount** — the core measure, reused across four requirements. It reconstructs who was employed on any selected date rather than relying on a static status flag:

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

**Attrition rate** — implemented to the client's specified formula, *(Beginning HC − Ending HC) ÷ Average HC*:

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

Attrition % = DIVIDE ( [Beginning Headcount] - [Ending Headcount], [Average Headcount] )
```

Because the firm grew over the period, this formula returns negative values in growth years — it measures *net headcount change*, not turnover. A standard turnover metric (`leavers ÷ average headcount`) was added alongside it so the dashboard reports both interpretations rather than a single potentially misleading number.

**Tenure attribution** — tenure is measured to the exit date for leavers and to the reporting snapshot only for active staff, preventing departed employees from accruing tenure after they left:

```dax
Tenure (Years) =
VAR EndRef =
    IF ( ISBLANK ( Employee[Exit_Date] ),
         DATE ( 2020, 12, 31 ),
         Employee[Exit_Date] )
RETURN
    DATEDIFF ( Employee[Date_Of_Employment], EndRef, YEAR )
```

The complete measure library — **22 DAX measures and 4 calculated columns** — is documented in [`docs/DAX_Measures.md`](docs/DAX_Measures.md).

---

## Requirements & Results

| # | Requirement | Implementation | Result |
|:--|---|---|---|
| 1 | Active headcount by department & tenure, colour-highlighted | Matrix + conditional formatting colour scale | 652 active; Operations highest at 274 |
| 2 | Step chart of active headcount 2005–2015 | Stepped line chart on point-in-time measure | Grew 44 → 506; peak 514 (2014) |
| 3 | Gender & tenure headcount | Clustered column, gender legend | Male 379 / Female 273 |
| 4 | Attrition rate for selected period | BOP/EOP/Average headcount measures + year slicer | e.g. 2015: +1.57% (net), 14.5% turnover |
| 5 | Rank 1 department by leaves | `RANKX` over departments | Operations — 3,026 leaves |
| 6 | Leave change % vs last year | `SAMEPERIODLASTYEAR` YoY pattern | Correctly blank — dataset is single-year (see note) |
| 7 | Maximum training cost department | `TOPN` over department totals | Operations — $33.66M |
| 8 | Consolidated dashboard | Single page, cross-filtering + slicers | Delivered |
| 9 | Highest active headcount department | `TOPN` over headcount measure | Operations — 274 |
| 10 | Total training cost per department | `SUM` by department | $80.04M across 6 departments |

**Note on Requirement 6:** all 7,048 leave records fall within 2020, so a year-over-year comparison has no prior-year baseline and correctly returns blank. Rather than fabricate a number, the measure was built to the correct YoY pattern (so it activates automatically if history is added) and a month-over-month variant was supplied for the dashboard. This limitation is documented rather than hidden.

---

## Key Insights

**Retention risk is front-loaded.** Once tenure was measured correctly against exit dates, **53% of all departures occurred within the first two years** of employment and 80% within five years. Average tenure at exit is 3.2 years. This reframes the retention problem from a general one to a specifically early-lifecycle one — onboarding, early engagement and first-role fit are where intervention would pay off.

**Attrition is overwhelmingly voluntary.** 338 of 423 exits (80%) were voluntary, led by *More Money* (136), *Career Change* (79) and *Another Position* (55) — a compensation-competitiveness and internal-mobility signal rather than a performance-management one.

**Operational concentration.** Operations accounts for 42% of active headcount, 43% of all leave records and 42% of training spend ($33.66M of $80.04M) — proportionate, but it makes Operations the single highest-leverage department for any workforce intervention.

**Sustained growth with a recent plateau.** Headcount grew roughly 15× from 44 (2005) to a peak of 664 (2019), settling at 652 in 2020 — the first sustained flattening in the series.

---

## Data Quality & Validation

Every figure in the dashboard was verified rather than accepted at face value. A Python (pandas) validation script — [`scripts/validate_hr_data.py`](scripts/validate_hr_data.py) — recomputes each published figure directly from the source workbook, independently of Power BI, and reconciles the results against expected values: **38 automated checks** spanning referential integrity, key mapping, and every reported metric.

Data profiling performed before modelling:

- **Referential integrity** — confirmed every `Employee ID` in Leaves, Training and Financial Statistics resolves to the Employee master (zero orphans)
- **Key discovery** — established `Employee[Scenario_Key]` ≡ `Department[DepartmentID]`
- **Consistency** — cross-checked department values between Employee and Financial Statistics (zero mismatches)
- **Coverage** — identified the single-year limitation of the leave data before it could silently corrupt a YoY metric

Three calculation defects were identified and corrected during validation:

| Defect | Impact | Resolution |
|---|---|---|
| Operator precedence in filter logic — `&&` binds tighter than `\|\|`, so an unparenthesised OR counted future leavers as active in earlier years | Headcount inflated from 44 to 441 in 2005 | Parenthesised the OR condition |
| Tenure anchored to the reporting date for all employees, including leavers | 393 of 423 leavers overstated; mean tenure 8.0 vs true 3.2 years | Tenure measured to `Exit_Date` for exited staff |
| Period-boundary condition used `<=` instead of `<` for beginning-of-period headcount | Employees hired on day 1 wrongly counted as present at period start | Changed to strict inequality |

The first defect is a good illustration of why validation matters: the error was invisible at the final data point (both versions converge at 652 in 2020) and only appeared in historical years.

---

## Dashboard

![Dashboard Overview](images/dashboard-overview.png)

*Consolidated single-page report combining all ten requirements, with Year, Department, Gender and Contract Type slicers driving cross-filtered visuals.*

<!-- Add further screenshots as you capture them:
![Headcount Matrix](images/headcount-matrix.png)
![Attrition Analysis](images/attrition-analysis.png)
-->

---

## Repository Structure

```
hr-analytics-powerbi-dashboard/
├── README.md
├── dashboard/
│   ├── HR_Analytics_Dashboard.pbix      # Power BI report file
│   └── HR_Analytics_Dashboard.pdf       # Static export for quick viewing
├── data/
│   └── HR_Dataset.xlsx                  # Source data (5 tables)
├── docs/
│   ├── Power_BI_Build_Guide.pdf         # Full technical documentation
│   ├── DAX_Measures.md                  # Complete measure library
│   └── Project_Requirements.pdf         # Original brief
├── scripts/
│   └── validate_hr_data.py              # Independent validation — 38 checks
└── images/
    └── dashboard-overview.png           # Dashboard screenshots
```

---

## How to Use

1. **View without Power BI** — open `dashboard/HR_Analytics_Dashboard.pdf` for a static export, or browse the screenshots in `images/`.
2. **Explore interactively** — install [Power BI Desktop](https://powerbi.microsoft.com/desktop/) (free) and open `dashboard/HR_Analytics_Dashboard.pbix`.
3. **Rebuild from scratch** — `docs/Power_BI_Build_Guide.pdf` documents the full build: data model, Power Query preparation, every calculated column and measure, and visual-by-visual construction steps.

4. **Verify the numbers yourself** — the validation script recomputes every figure from the source data and reconciles it against the expected values:

   ```bash
   pip install pandas openpyxl
   python scripts/validate_hr_data.py
   ```

   It exits with a non-zero status if any check fails, so it can be wired into an automated pipeline.

---

## Skills Demonstrated

**Power BI & DAX** — star-schema data modelling, disconnected date-dimension patterns for point-in-time calculations, 22 DAX measures including `CALCULATE`/`FILTER` context manipulation, `RANKX`, `TOPN`, `SAMEPERIODLASTYEAR` time intelligence, conditional formatting and slicer-driven interactivity.

**Data preparation** — Power Query cleansing, type enforcement, column standardisation and relationship design across five source tables.

**Data validation & governance** — scripted reconciliation in Python (pandas) against the source data, referential-integrity profiling, defect identification and root-cause analysis, documented data limitations.

**HR domain analysis** — employee lifecycle metrics, headcount and attrition methodology, tenure banding, leave and training-cost analysis.

**Technical documentation** — a 15-page build guide enabling full reproduction of the solution by another analyst, with a verified answer key for output validation.

**Business communication** — translating raw records into decision-ready insight, and reporting a metric's limitations (Requirement 6, and the net-change vs turnover distinction in attrition) rather than presenting a misleading single figure.

---

## Tools

`Power BI Desktop` · `DAX` · `Power Query (M)` · `Microsoft Excel` · `Python (pandas)`

---

*Built as a portfolio project. The dataset is a training dataset and contains no real employee information.*
