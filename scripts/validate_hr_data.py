"""
HR Analytics — Independent Data Validation Script
==================================================

Purpose
-------
Recompute every published dashboard figure directly from the source Excel
workbook, independently of Power BI, and reconcile the results against the
expected values. If a DAX measure is wrong, the two will disagree.

Why this exists
---------------
A Power BI visual will happily render an incorrect number. The only way to
know a measure is right is to compute it a second way and compare. This
script is that second way.

It caught three real defects in this project:
  1. DAX operator precedence (&& binds tighter than ||) inflating historical
     headcount - 2005 read 441 instead of 44.
  2. Tenure anchored to the reporting date for everyone, crediting departed
     employees with years after they left.
  3. Beginning-of-period headcount using <= instead of a strict <.

Usage
-----
    pip install pandas openpyxl
    python validate_hr_data.py

Set DATA_PATH below to point at your copy of the workbook.
"""

import sys
import numpy as np
import pandas as pd

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

DATA_PATH = "data/HR_Dataset.xlsx"   # adjust if you run this from elsewhere

# The reporting snapshot. All "latest period" figures are measured as at this
# date, and it is also the anchor for the tenure of employees who are still
# active. It matches the last date present in the data.
SNAPSHOT = pd.Timestamp("2020-12-31")

# Expected values - the answer key the dashboard must reproduce.
EXPECTED = {
    "total_employees":      1075,
    "active_headcount":      652,
    "exited_employees":      423,
    "departments":             6,
    "leave_records":        7048,
    "training_records":      536,
    "training_cost_total": 80037316,
    "top_headcount_dept":  "Operations",
    "top_leave_dept":      "Operations",
    "top_training_dept":   "Operations",
    # Active headcount at each year end (drives the step chart)
    "headcount_by_year": {
        2005: 44,  2006: 107, 2007: 189, 2008: 240, 2009: 314, 2010: 377,
        2011: 448, 2012: 460, 2013: 499, 2014: 514, 2015: 506, 2016: 551,
        2017: 603, 2018: 646, 2019: 664, 2020: 652,
    },
    # Attrition components for a spot-checked year
    "attrition_2009": {"beginning": 240, "ending": 314, "pct": -26.71},
}

# Collects the outcome of every check so we can print a summary at the end.
results = []


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------

def check(label, actual, expected):
    """Compare one computed value against its expected value and record it."""
    passed = actual == expected
    results.append((label, actual, expected, passed))
    status = "PASS" if passed else "FAIL"
    print(f"  [{status}] {label:<38} got={actual!s:<14} expected={expected!s}")
    return passed


def heading(text):
    print(f"\n{'=' * 74}\n{text}\n{'=' * 74}")


# ---------------------------------------------------------------------------
# Load the workbook
# ---------------------------------------------------------------------------

def load_tables(path):
    """Read all five sheets and normalise the column names.

    Several source columns carry stray leading/trailing spaces (e.g.
    ' Employee Name', 'Leave Type '). Stripping them here means the rest of
    the script can refer to clean names.
    """
    try:
        sheets = pd.read_excel(path, sheet_name=None)   # None -> dict of all sheets
    except FileNotFoundError:
        sys.exit(f"ERROR: could not find the workbook at '{path}'.\n"
                 f"Edit DATA_PATH at the top of this script.")

    for name, df in sheets.items():
        df.columns = [str(c).strip() for c in df.columns]

    return (sheets["Employee"], sheets["Leaves"], sheets["Training"],
            sheets["Financial Statistics"], sheets["Department"])


emp, leaves, training, financial, dept = load_tables(DATA_PATH)


# ---------------------------------------------------------------------------
# Derived columns
# ---------------------------------------------------------------------------

# An employee is active if they have no exit date. This is the definition the
# whole model rests on, so it is worth stating once, explicitly.
emp["Is_Active"] = emp["Exit_Date"].isna()

# Tenure must be measured to the point the person left - NOT to the snapshot -
# otherwise a leaver keeps accruing tenure after they are gone. Active staff
# are measured to the snapshot because they are still accruing.
tenure_end = emp["Exit_Date"].fillna(SNAPSHOT)
emp["Tenure_Years"] = tenure_end.dt.year - emp["Date_Of_Employment"].dt.year


def tenure_band(years):
    """Bucket tenure into the bands used on the dashboard."""
    if years <= 2:
        return "0-2 Years"
    if years <= 5:
        return "3-5 Years"
    if years <= 10:
        return "6-10 Years"
    return "11+ Years"


emp["Tenure_Band"] = emp["Tenure_Years"].apply(tenure_band)
BAND_ORDER = ["0-2 Years", "3-5 Years", "6-10 Years", "11+ Years"]

# Pre-extract the two date columns as numpy arrays. The point-in-time
# headcount function is called once per year, and array comparison is both
# faster and easier to read than a row-wise loop.
hire_dates = emp["Date_Of_Employment"].values.astype("datetime64[D]")
exit_dates = emp["Exit_Date"].values.astype("datetime64[D]")   # NaT where active


def active_headcount(as_of):
    """Count employees who were employed on a given date.

    Someone counts if they had been hired on or before that date AND either
    never left, or left after it.

    This mirrors the DAX measure:
        Employee[Date_Of_Employment] <= AsOf
            && ( ISBLANK(Employee[Exit_Date]) || Employee[Exit_Date] > AsOf )

    Note the bracketing. In DAX, && binds tighter than ||, so dropping the
    parentheses around the OR silently changes the meaning to
        (hired AND never left) OR (left after AsOf)
    which counts future leavers as active in years before they were hired.
    That was defect #1.
    """
    d = np.datetime64(pd.Timestamp(as_of).date())
    still_here = np.isnat(exit_dates) | (exit_dates > d)
    return int(((hire_dates <= d) & still_here).sum())


def headcount_at_period_start(year):
    """Headcount on the first day of a year, before any of that year's activity.

    Uses a strict '<' on the hire date: someone hired on 1 January was not
    on the books at the start of that day. Using '<=' here was defect #3.
    """
    start = np.datetime64(f"{year}-01-01")
    still_here = np.isnat(exit_dates) | (exit_dates >= start)
    return int(((hire_dates < start) & still_here).sum())


# ---------------------------------------------------------------------------
# Section 1 - Data quality profiling
# ---------------------------------------------------------------------------

heading("SECTION 1  Data quality profiling")

print("\nTable row counts:")
for name, df in [("Employee", emp), ("Leaves", leaves), ("Training", training),
                 ("Financial Statistics", financial), ("Department", dept)]:
    print(f"  {name:<22} {len(df):>6,} rows")

print("\nReferential integrity - every foreign key must resolve to an employee:")
valid_ids = set(emp["Employee_Id"])
for name, df, col in [("Leaves", leaves, "Employee Id"),
                      ("Training", training, "Employee ID"),
                      ("Financial Statistics", financial, "Employee ID")]:
    orphans = (~df[col].isin(valid_ids)).sum()
    check(f"{name}: orphan employee IDs", int(orphans), 0)

# Scenario_Key is undocumented in the source, but profiling shows it maps 1:1
# onto DepartmentID. Confirming that is what licenses using it as a join key.
print("\nKey discovery - is Employee[Scenario_Key] the same as Department[DepartmentID]?")
key_map = emp.groupby("Scenario_Key")["Department"].unique()
dept_map = dept.set_index("DepartmentID")["Department"]
consistent = all(
    len(depts) == 1 and depts[0] == dept_map.get(key)
    for key, depts in key_map.items()
)
check("Scenario_Key maps 1:1 to DepartmentID", consistent, True)

# The same employee appears in two tables with a department. They must agree.
print("\nCross-table consistency:")
merged = emp.merge(financial[["Employee ID", "Department"]],
                   left_on="Employee_Id", right_on="Employee ID",
                   suffixes=("_emp", "_fin"))
mismatches = (merged["Department_emp"] != merged["Department_fin"]).sum()
check("Employee vs Financial department", int(mismatches), 0)

# Coverage check. This is how the single-year limitation in the leave data was
# found - before it could silently produce a meaningless year-over-year figure.
print("\nDate coverage:")
leave_years = sorted(int(y) for y in leaves["Date"].dt.year.unique())
training_years = sorted(int(y) for y in training["Date"].dt.year.unique())
print(f"  Leave records span years:     {leave_years}")
print(f"  Training records span years:  {training_years}")
print(f"  Hire dates span:              "
      f"{emp['Date_Of_Employment'].dt.year.min()} - "
      f"{emp['Date_Of_Employment'].dt.year.max()}")
if len(leave_years) == 1:
    print(f"  NOTE: leave data covers only {leave_years[0]}. A year-over-year")
    print( "        comparison has no prior-year baseline and must return blank.")


# ---------------------------------------------------------------------------
# Section 2 - Recompute the reported figures
# ---------------------------------------------------------------------------

heading("SECTION 2  Recomputing the dashboard figures")

print("\nHeadline counts:")
check("Total employees", len(emp), EXPECTED["total_employees"])
check("Active headcount (snapshot)", int(emp["Is_Active"].sum()),
      EXPECTED["active_headcount"])
check("Exited employees", int((~emp["Is_Active"]).sum()),
      EXPECTED["exited_employees"])
check("Departments", emp["Department"].nunique(), EXPECTED["departments"])
check("Leave records", len(leaves), EXPECTED["leave_records"])
check("Training records", len(training), EXPECTED["training_records"])

# --- Requirement 1 & 9: active headcount by department and tenure ---
print("\nRequirement 1 - active headcount by department x tenure:")
active = emp[emp["Is_Active"]]
matrix = (pd.crosstab(active["Department"], active["Tenure_Band"])
            .reindex(columns=BAND_ORDER, fill_value=0))
matrix["Total"] = matrix.sum(axis=1)
print(matrix.sort_values("Total", ascending=False).to_string())
check("Matrix grand total = active headcount",
      int(matrix["Total"].sum()), EXPECTED["active_headcount"])

print("\nRequirement 9 - department with highest active headcount:")
dept_headcount = active["Department"].value_counts()
check("Top headcount department", dept_headcount.idxmax(),
      EXPECTED["top_headcount_dept"])

# --- Requirement 2: the step chart series ---
print("\nRequirement 2 - active headcount at each year end:")
for year, expected in EXPECTED["headcount_by_year"].items():
    check(f"Headcount {year}", active_headcount(f"{year}-12-31"), expected)

# --- Requirement 3: gender x tenure ---
print("\nRequirement 3 - active headcount by gender x tenure:")
gender = (pd.crosstab(active["_Sex"], active["Tenure_Band"])
            .reindex(columns=BAND_ORDER, fill_value=0))
gender["Total"] = gender.sum(axis=1)
print(gender.to_string())
check("Gender totals sum to active headcount",
      int(gender["Total"].sum()), EXPECTED["active_headcount"])

# --- Requirement 4: attrition ---
# The brief defines attrition as (Beginning - Ending) / Average. Because the
# firm grew, this is negative in most years: it measures net headcount change,
# not turnover. The conventional turnover rate is reported alongside it.
print("\nRequirement 4 - attrition by year:")
print(f"  {'Year':<6}{'Begin':>7}{'End':>7}{'Avg':>9}{'Attrition%':>12}{'Turnover%':>11}")
for year in range(2006, 2021):
    begin = headcount_at_period_start(year)
    end = active_headcount(f"{year}-12-31")
    avg = (begin + end) / 2
    attrition_pct = (begin - end) / avg * 100 if avg else float("nan")
    leavers = int((emp["Exit_Date"].dt.year == year).sum())
    turnover_pct = leavers / avg * 100 if avg else float("nan")
    print(f"  {year:<6}{begin:>7}{end:>7}{avg:>9.1f}"
          f"{attrition_pct:>11.2f}%{turnover_pct:>10.2f}%")

spot = EXPECTED["attrition_2009"]
begin_09 = headcount_at_period_start(2009)
end_09 = active_headcount("2009-12-31")
attr_09 = round((begin_09 - end_09) / ((begin_09 + end_09) / 2) * 100, 2)
print("\n  Spot check on 2009:")
check("Beginning headcount 2009", begin_09, spot["beginning"])
check("Ending headcount 2009", end_09, spot["ending"])
check("Attrition % 2009", attr_09, spot["pct"])

# --- Requirement 5: leaves by department ---
print("\nRequirement 5 - leaves by department (ranked):")
leaves_by_dept = (leaves.merge(emp[["Employee_Id", "Department"]],
                              left_on="Employee Id", right_on="Employee_Id")
                        .groupby("Department").size()
                        .sort_values(ascending=False))
for rank, (name, count) in enumerate(leaves_by_dept.items(), start=1):
    print(f"  {rank}. {name:<26} {count:>6,}")
check("Rank 1 leave department", leaves_by_dept.idxmax(),
      EXPECTED["top_leave_dept"])
check("Leave records reconcile", int(leaves_by_dept.sum()),
      EXPECTED["leave_records"])

# --- Requirement 6: leave change vs last year ---
print("\nRequirement 6 - leave change vs prior year:")
leaves_per_year = leaves.groupby(leaves["Date"].dt.year).size()
if len(leaves_per_year) < 2:
    print(f"  Only one year of leave data ({leaves_per_year.index[0]}) is present,")
    print( "  so (current - prior) / prior is undefined. The DAX measure")
    print( "  correctly returns blank; a month-over-month variant is used instead.")
    check("YoY comparison is genuinely unavailable", len(leaves_per_year), 1)

# --- Requirements 7 & 10: training cost ---
print("\nRequirements 7 & 10 - training cost by department:")
training_by_dept = (training.merge(emp[["Employee_Id", "Department"]],
                                   left_on="Employee ID", right_on="Employee_Id")
                            .groupby("Department")["Training Cost"].sum()
                            .sort_values(ascending=False))
for name, cost in training_by_dept.items():
    share = cost / training_by_dept.sum() * 100
    print(f"  {name:<26} ${cost:>12,}  ({share:4.1f}%)")
print(f"  {'TOTAL':<26} ${training_by_dept.sum():>12,}")
check("Max training cost department", training_by_dept.idxmax(),
      EXPECTED["top_training_dept"])
check("Total training cost", int(training_by_dept.sum()),
      EXPECTED["training_cost_total"])


# ---------------------------------------------------------------------------
# Section 3 - Retention insight
# ---------------------------------------------------------------------------

heading("SECTION 3  Retention analysis")

# This is the finding that only becomes visible once tenure is attributed
# correctly. With tenure anchored to the snapshot instead of the exit date,
# leavers' mean tenure reads 8.0 years and the pattern disappears entirely.
leavers = emp[~emp["Is_Active"]]
within_2 = int((leavers["Tenure_Years"] <= 2).sum())
within_5 = int((leavers["Tenure_Years"] <= 5).sum())

print(f"\n  Total departures:            {len(leavers)}")
print(f"  Left within 2 years:         {within_2} ({within_2/len(leavers)*100:.1f}%)")
print(f"  Left within 5 years:         {within_5} ({within_5/len(leavers)*100:.1f}%)")
print(f"  Mean tenure at exit:         {leavers['Tenure_Years'].mean():.1f} years")

voluntary = int((emp["Employment_Status"] == "Voluntary Termination").sum())
print(f"  Voluntary departures:        {voluntary} "
      f"({voluntary/len(leavers)*100:.1f}% of all exits)")

print("\n  Top termination reasons:")
for reason, count in emp["Termination_Reason"].value_counts().head(5).items():
    print(f"    {reason:<34} {count:>4}")

# Demonstrate the cost of getting tenure wrong.
naive_tenure = SNAPSHOT.year - leavers["Date_Of_Employment"].dt.year
print(f"\n  If tenure were anchored to the snapshot for everyone:")
print(f"    mean tenure at exit would read {naive_tenure.mean():.1f} years "
      f"instead of {leavers['Tenure_Years'].mean():.1f}")
print(f"    {int((naive_tenure != leavers['Tenure_Years']).sum())} of "
      f"{len(leavers)} leavers would be overstated")


# ---------------------------------------------------------------------------
# Summary
# ---------------------------------------------------------------------------

heading("VALIDATION SUMMARY")

passed = sum(1 for *_, ok in results if ok)
failed = len(results) - passed

print(f"\n  Checks run:    {len(results)}")
print(f"  Passed:        {passed}")
print(f"  Failed:        {failed}")

if failed:
    print("\n  Failed checks:")
    for label, actual, expected, ok in results:
        if not ok:
            print(f"    - {label}: got {actual}, expected {expected}")
    print("\n  RESULT: FAILED - the dashboard and this script disagree.")
    sys.exit(1)

print("\n  RESULT: PASSED - every figure reconciles with the expected values.\n")
