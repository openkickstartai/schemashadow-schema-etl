import json, pytest
from schemashadow import extract, build_schema, diff_schema, to_sarif

SAMPLE = """
import pandas as pd
df = pd.read_csv("data.csv")
df['user_id'].astype(int)
df.groupby('region')
filtered = df[df['price'] > 0]
df.merge(other, on='order_id')
df.dropna(subset=['email'])
df['amount'].fillna(0)
df.sort_values('created_at')
df.rename(columns={'old_name': 'new_name'})
"""


def test_extract_all_columns():
    results = extract(SAMPLE)
    cols = {a["column"] for a in results}
    assert "user_id" in cols
    assert "region" in cols
    assert "price" in cols
    assert "order_id" in cols
    assert "email" in cols
    assert "amount" in cols
    assert "created_at" in cols
    assert "old_name" in cols


def test_type_and_constraint_inference():
    results = extract(SAMPLE)
    schema = build_schema(results)
    assert "int" in schema["user_id"]["types"]
    assert "numeric" in schema["price"]["types"]
    assert any(">" in c for c in schema["price"]["constraints"])
    assert schema["email"]["nullable"] is True
    assert schema["amount"]["nullable"] is True
    assert schema["region"]["nullable"] is None


def test_drift_detection_missing_and_type_mismatch():
    results = extract(SAMPLE)
    schema = build_schema(results)
    actual = {
        "region": {"type": "string"},
        "price": {"type": "string"},
        "email": {"type": "string"}
    }
    drifts = diff_schema(schema, actual)
    drift_cols = [d["column"] for d in drifts]
    assert "user_id" in drift_cols, "user_id missing from actual should be drift"
    assert "price" in drift_cols, "price expected numeric but got string"
    assert "order_id" in drift_cols, "order_id missing from actual should be drift"
    price_drift = next(d for d in drifts if d["column"] == "price")
    assert "string" in price_drift["issue"]


def test_sarif_output_format():
    results = extract(SAMPLE)
    schema = build_schema(results)
    actual = {"price": {"type": "string"}}
    drifts = diff_schema(schema, actual)
    sarif = to_sarif(results, drifts, "pipeline.py")
    assert sarif["version"] == "2.1.0"
    assert len(sarif["runs"]) == 1
    assert sarif["runs"][0]["tool"]["driver"]["name"] == "SchemaShadow"
    assert len(sarif["runs"][0]["results"]) > 0
    r = sarif["runs"][0]["results"][0]
    assert r["level"] == "error"
    assert r["locations"][0]["physicalLocation"]["region"]["startLine"] > 0


def test_empty_code_produces_empty_schema():
    results = extract("x = 1 + 2\nprint(x)\n")
    assert results == []
    assert build_schema(results) == {}
    assert diff_schema({}, {"col": {"type": "int"}}) == []


def test_list_columns_in_groupby():
    code = "df.groupby(['a', 'b'])\n"
    results = extract(code)
    cols = {a["column"] for a in results}
    assert "a" in cols
    assert "b" in cols


def test_cli_summary(tmp_path):
    import subprocess
    pipeline = tmp_path / "pipe.py"
    pipeline.write_text("df['col_x'].astype(float)\n")
    result = subprocess.run(["python", "schemashadow.py", str(pipeline)], capture_output=True, text=True)
    assert result.returncode == 0
    assert "col_x" in result.stdout
    assert "1 assumptions" in result.stdout


def test_cli_drift_exits_nonzero(tmp_path):
    import subprocess
    pipeline = tmp_path / "pipe.py"
    pipeline.write_text("df['id'].astype(int)\n")
    schema_file = tmp_path / "actual.json"
    schema_file.write_text(json.dumps({"id": {"type": "string"}}))
    result = subprocess.run(
        ["python", "schemashadow.py", str(pipeline), "--actual-schema", str(schema_file)],
        capture_output=True, text=True)
    assert result.returncode == 1
