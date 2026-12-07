# Fuel Route Planner

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

Drivers planning a US trip before departure. The first questions are where to refuel next and what the trip's fuel will cost.

## Product Purpose

Enter a starting point and destination, see the driving route, then inspect the recommended purchases. Keep the full fuel breakdown available without requiring it to understand the trip.

## Capabilities and Constraints

- The planning vehicle travels 500 miles per tank at 10 miles per US gallon.
- Prices come from the supplied station list. A station used only to price starting fuel is not a refueling stop.
- If no fuel plan is feasible, keep the drivable route visible and explain why cost is unavailable.
- Use the existing Django endpoint and map; the interface must not request a second route to display results.
