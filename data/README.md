# Data sources

The fuel price file, `fuel-prices-for-be-assessment.csv`, was supplied with the assignment.

The place coordinates in `us_places.csv` are derived from the [GeoNames US postal download](https://download.geonames.org/export/zip/US.zip), downloaded December 7, 2026. [GeoNames](https://www.geonames.org/) licenses its data under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

The `build_places` command groups postal rows from the 50 states and DC by normalized place name and state. Each row gives the most frequent spelling (alphabetically first in a tie), mean latitude and longitude in degrees rounded to five decimal places, and the number of source rows.
