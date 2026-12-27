# Private competition inputs

The supplied v1 archive has no explicit redistribution grant. The authorized local copies are ignored by Git. Never force-add them. The importer reads a directory with these files.

- `restaurants.json` and `dishes.json` for JSON
- `restaurants.csv` and `dishes.csv` for CSV
- Original `intents.json` for both official formats

The default is `data/twiggy_genie_v1/`. Preserve the bytes, including line endings. The [official v1 checksums](../backend/app/ingestion/loader.py) distinguish the inspected inputs from modified data. See [setup](../README.md#3-seed-the-official-catalogue) and [data rules](../docs/dataset.md). The tests use synthetic inputs in temporary directories and never require redistribution of the bundle.
