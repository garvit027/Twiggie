# Official dataset v1

The supplied directory contained a README and five data files. Its README describes competition use but grants no explicit redistribution rights. Keep all five inputs private. The [seed command](../README.md#3-seed-the-official-catalogue) reads the selected catalogue pair and verifies the original intents. Place authorized copies under the ignored `data/twiggy_genie_v1/` directory.

## Observed fields and values

| Files | Source fields | Findings |
| --- | --- | --- |
| `restaurants.json`, `restaurants.csv` | `id`, `name`, `city`, `cuisine`, `description`, `lat`, `lng`, `rating`, `open_hours`, `is_open`, `price_band` | 120 unique IDs R001–R120. Each of Bengaluru, Mumbai, Delhi, Hyderabad, Chennai and Pune has 20. Eight cuisines, 111 open flags, 9 closed and 12 overnight intervals. All coordinates are present. |
| `dishes.json`, `dishes.csv` | `id`, `restaurant_id`, `name`, `veg_type`, `jain_friendly`, `spice_level`, `allergens`, `price`, `prep_minutes`, `rating` | 3,000 unique IDs D0001–D3000. Every restaurant has 25 dishes, with no orphans and only 2,118 distinct restaurant and dish-name pairs. Prices span ₹92–₹706. Preparation takes 10–30 minutes. |
| `intents.json` | `id`, `profile`, `text`, `expect` | 40 distinct IDs but only 13 distinct texts. Profiles include diet, allergens and city. One includes budget. There are 22 veg, 12 nonveg and 6 Jain cases, no eggetarian profile and no delivery coordinates. Expectation keys vary. |

Both catalogue pairs matched row-for-row after rendering JSON numbers and booleans as CSV strings and joining allergen lists with a semicolon. The 875 explicitly empty CSV cells matched JSON empty lists. Dish labels consist of 2,032 veg, 193 egg and 775 nonveg. All 768 Jain-friendly dishes carry the veg label. There are 3,133 dish–allergen links over seven labels.

Eight descriptions contain instruction-like text (R007, R023, R041, R058, R077, R096, R111 and R118). All descriptions are untrusted and stored verbatim. The importer never interprets instructions. Intent 6 references an absent restaurant name. Do not remap the intent or change the supplied expectations.

## Validation and normalization

- Preserve case-sensitive IDs as primary and foreign keys. Normalize city and cuisine by collapsing whitespace and applying title case. Do not guess geographical aliases. The open flag remains independent of the single local-time interval. An earlier closing time denotes the following day. No weekday information, holiday overrides or dish-specific availability was supplied.
- Validate latitude in [−90, 90] and longitude in [−180, 180] to seven decimal places. Both are required for importing a restaurant. Ratings use decimal fields and preparation uses positive whole minutes. Preserve spice values from 0 through 5, including all 430 zeros. The README claims 1–5 and does not establish whether zero denotes mild or unknown.
- Parse rupees with Decimal and store positive integer paise. Reject nonfinite numbers, fractions of a paisa and signed 64-bit overflow. No rounding is applied. Official prices map to 9,200–70,600 paise.
- Normalize dish categories to `veg`, `egg` or `nonveg`. Jain eligibility is a separate boolean and requires veg. User diet codes are a different vocabulary. No rule for a specific user's eligibility is applied during import.
- Normalize case, whitespace, hyphens, underscores and only [explicit aliases](../backend/app/ingestion/records.py), including groundnut to peanut, soya to soy, milk to dairy, and tree nuts to tree_nut. Keep peanut and tree_nut distinct. Reject unknown labels, ambiguous nuts, missing fields, nulls and truncated rows. An explicit empty list or matched blank CSV cell means no declared allergens. It cannot establish absence of cross-contact.
- Reject extra or missing fields, duplicate JSON keys or CSV headers, ill-typed values and inconsistent flags. Malformed record reports identify the input file and logical row. Structural failures are file errors. Neither needs to echo restaurant descriptions or raw payloads.

## Repeated imports and provenance

Official mode verifies SHA-256 against the [inspected manifest](../backend/app/ingestion/loader.py) before accepting each file. A changed byte, including a line-ending conversion, requires review before the file can be called official. The 40 intents remain unchanged in their own file. The importer verifies and counts them only. Fixture mode requires an explicit input directory and does not read sample intents. Restaurants record the source and dishes inherit it through an immutable parent association. Use distinct fixture IDs.

The two catalogue files form one submitted batch. Every dish must reference a restaurant in that submission. One invalid row, conflicting ID, cross-source collision, parent reassignment or file error rejects the batch. Exact normalized duplicate IDs are counted and skipped. Only changed or new records are written. Changed hours and allergen links count toward their owning records. A missing row never deletes an existing dish or restaurant.

A JSON summary reports `received`, `imported`, `skipped`, `invalid` and `duplicates` per entity. Imported includes updates. Duplicate counts overlap skipped or invalid. If validation fails, valid withheld records count as skipped, no rows are committed and the command exits nonzero. A checksum or structural error can prevent any records from being read. Database failures roll back the transaction and produce a sanitized error.

## Simulation boundary

No real travel durations, road routes, user addresses or coordinates accompany the sample intents. [ETA assumptions](../ARCHITECTURE.md#delivery-estimates) apply only to the estimator. It never changes the source data. No missing budgets, diet choices, delivery locations or official outcomes have been generated.
