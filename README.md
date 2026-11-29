# Dublin's Emergency-Response Clock

A one-page Power BI dashboard that shows when Dublin waits longest for an ambulance or a fire engine. A heatmap shows the P90 (or median) response time in minutes by weekday and 3-hour time block, for full-year 2025.

## Files

| File | Purpose |
|---|---|
| `DMV_Assignment_DERC_star_schema.ipynb` | Prepares the data. The last cell exports the four tables below |
| `gold/fact_emergency_incidents_sample.csv` | One row per usable incident |
| `gold/dim_service.csv` | Ambulance / Fire |
| `gold/dim_date.csv` | One row per calendar day |
| `gold/dim_time_block.csv` | The 3-hour blocks used as heatmap columns |

## Rebuild the dashboard

1. Put `ambulance.csv` and `fire.csv` next to the notebook and run every cell from top to bottom. The last cell saves the `gold` folder and prints "Checks passed".
2. In Power BI, load the four CSV files from `gold`.
3. Create these relationships (many-to-one, from the dimension to the fact table):
   - `dim_date[DATE_KEY]` to `fact[DATE_KEY]`
   - `dim_service[SERVICE_KEY]` to `fact[SERVICE_KEY]`
   - `dim_time_block[BLOCK_START]` to `fact[TIME_BLOCK_START]`
4. Sort `BLOCK_LABEL` by `BLOCK_START`, and `DAY_NAME` by `DAY_INDEX`.
5. Add the measures listed below.
6. Build the matrix: Rows `DAY_NAME`, Columns `BLOCK_LABEL`, Values `Metric Value`. Set Cell elements, Background colour to the `Heat Colour` measure, and Font colour to the `Font Colour` measure (Format style: Field value).
7. Add the Service slicer (tiles), the Median / P90 toggle, and cards for the title, subtitle and slowest-slot banner. Set Edit interactions so the matrix does not filter the banner.

## Measures

| Measure | What it does |
|---|---|
| `Incidents` | Number of incidents |
| `Median_Response_Time`, `P90_Response_Time` | Median and 90th percentile in minutes. Blank when a cell has fewer than 50 incidents |
| `Selected Metric Name`, `Metric Value` | The Median / P90 toggle and the value it selects |
| `Metric Low`, `Metric High`, `Metric Bin` | Splits the values into 5 colour steps |
| `Heat Colour`, `Font Colour` | Cell background and text colour |
| `Dashboard Title`, `Dashboard Subtitle` | Titles that follow the selected service and metric |
| `Slowest Slot Text` | Banner naming the slowest weekday and time block |
| `Legend Range` | Lowest and highest value in minutes, for the legend |

## Checks after loading

- Full year, no other filters: Ambulance 72,729 incidents and Fire 10,134 incidents.
- A cell's P90 should match the same cell in the notebook's `heatmap_inclusive` table.
- The slowest-slot banner should name the same cell that has the yellow text.

## Notes

- The dashboard covers full-year 2025 only. There is no month or quarter filter, because a single month or quarter leaves too few incidents per cell, especially for Fire.
- Cells with fewer than 50 incidents are left blank.
- Intervals over 180 minutes are kept in the data and flagged in the `LONGER_THAN_180` column of the fact table.
