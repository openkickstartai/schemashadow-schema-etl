# SchemaShadow

Extracts implicit schema contracts from your Python ETL code via AST analysis. Catches schema drift before it catches you at 3 AM.

## What it does

Your pandas/polars/PySpark code is full of hidden assumptions:
- `df['user_id'].astype(int)` → expects `user_id` to be castable to int
- `df.groupby('region')` → expects `region` column to exist
- `df[df['price'] > 0]` → expects `price` is numeric

SchemaShadow finds **every** one of these and builds a machine-readable shadow schema.

## Install

```bash
pip install -r requirements.txt  # only pytest for testing
# Zero runtime dependencies — pure stdlib
```

## Usage

```bash
# Summary report
python schemashadow.py your_pipeline.py

# JSON output
python schemashadow.py your_pipeline.py --format json

# Drift detection against actual schema
python schemashadow.py your_pipeline.py --actual-schema actual.json --format sarif
```

### Actual schema JSON format

```json
{
  "user_id": {"type": "int64"},
  "region": {"type": "string"},
  "price": {"type": "float64"}
}
```

## Docker

```bash
docker build -t schemashadow .
docker run --rm -v $(pwd):/data schemashadow /data/pipeline.py --format json
```

## CI Integration

Returns exit code 1 when drift is detected — wire it into your PR checks:

```yaml
- run: python schemashadow.py etl/*.py --actual-schema schema.json --format sarif
```

## License

MIT
