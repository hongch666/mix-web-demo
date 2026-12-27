import importlib.util
import json
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).parents[1] / "apifox-schema-refs.py"
SPEC = importlib.util.spec_from_file_location("apifox_schema_refs", SCRIPT)
apifox_schema_refs = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(apifox_schema_refs)


class FindDanglingRefsTests(unittest.TestCase):
    def setUp(self):
        self.snapshot = {
            "apiCollection": [
                {
                    "name": "GetTables",
                    "api": {
                        "method": "GET",
                        "path": "/sql-tools/internal/tables",
                        "requestBody": {"schema": {"$ref": "#/definitions/obsolete"}},
                        "responseDefinition": {"schema": {"$ref": "#/definitions/missing"}},
                    },
                }
            ]
        }

    def test_ignores_stale_request_body_absent_from_source_openapi(self):
        contracts = {("GET", "/sql-tools/internal/tables"): False}

        dangling, total = apifox_schema_refs.find_dangling_refs(self.snapshot, set(), contracts)

        self.assertEqual(total, 1)
        self.assertEqual(
            dangling,
            [
                "/GetTables | GET /sql-tools/internal/tables | "
                "responseDefinition -> #/definitions/missing"
            ],
        )

    def test_loads_request_body_contract_from_openapi(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            openapi = Path(temp_dir) / "openapi.json"
            openapi.write_text(
                json.dumps(
                    {
                        "paths": {
                            "/sql-tools/internal/tables": {
                                "get": {"parameters": [{"name": "table", "in": "query"}]}
                            }
                        }
                    }
                ),
                encoding="utf-8",
            )

            contracts = apifox_schema_refs.load_request_body_contracts([str(openapi)])

        self.assertIs(contracts[("GET", "/sql-tools/internal/tables")], False)

    def test_request_body_contracts_preserve_any_declared_body(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with_request_body = Path(temp_dir) / "with-body.json"
            without_request_body = Path(temp_dir) / "without-body.json"
            operation = {"requestBody": {"content": {"application/json": {"schema": {"type": "object"}}}}}
            paths = {
                "/sql-tools/internal/tables": {"get": operation},
            }
            with_request_body.write_text(json.dumps({"paths": paths}), encoding="utf-8")
            without_request_body.write_text(
                json.dumps(
                    {
                        "paths": {
                            "/sql-tools/internal/tables": {
                                "get": {"parameters": [{"name": "table", "in": "query"}]}
                            }
                        }
                    }
                ),
                encoding="utf-8",
            )

            contracts = apifox_schema_refs.load_request_body_contracts(
                [str(with_request_body), str(without_request_body)]
            )

        self.assertIs(contracts[("GET", "/sql-tools/internal/tables")], True)

    def test_reports_request_body_reference_declared_by_source_openapi(self):
        contracts = {("GET", "/sql-tools/internal/tables"): True}

        dangling, _ = apifox_schema_refs.find_dangling_refs(self.snapshot, set(), contracts)

        self.assertEqual(len(dangling), 2)
        self.assertIn("requestBody -> #/definitions/obsolete", dangling[0])

    def test_reports_request_body_reference_without_source_contract(self):
        dangling, _ = apifox_schema_refs.find_dangling_refs(self.snapshot, set())

        self.assertEqual(len(dangling), 2)
        self.assertIn("requestBody -> #/definitions/obsolete", dangling[0])


if __name__ == "__main__":
    unittest.main()
