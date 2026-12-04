import subprocess
import unittest


DATABASE = "healthtech_reporting_test"


def query(sql):
    result = subprocess.run(
        [
            "docker", "compose", "exec", "-T",
            "db", "psql",
            "-X", "-qAt",
            "-U", "healthtech",
            "-d", DATABASE,
            "-c", sql,
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout.strip()


class TestProviderHistory(unittest.TestCase):

    def test_provider_count(self):
        self.assertEqual(
            query("SELECT COUNT(DISTINCT provider_id) "
                  "FROM clinical.providers"),
            "318",
        )

    def test_no_overlapping_versions(self):
        self.assertEqual(
            query("""
                SELECT COUNT(*)
                FROM reporting.dim_provider a
                JOIN reporting.dim_provider b
                  ON a.provider_id = b.provider_id
                 AND a.provider_version_id < b.provider_version_id
                 AND daterange(a.valid_from, a.valid_to, '[)')
                     && daterange(b.valid_from, b.valid_to, '[)');
            """),
            "0",
        )

    def test_no_pre_hire_versions(self):
        self.assertEqual(
            query("""
                SELECT COUNT(*)
                FROM reporting.dim_provider v
                JOIN clinical.providers p USING (provider_id)
                WHERE v.valid_from < p.hired_at;
            """),
            "0",
        )

    def test_no_inferred_specialty(self):
        self.assertEqual(
            query("""
                SELECT COUNT(*)
                FROM reporting.dim_provider
                WHERE specialty_id IS NOT NULL;
            """),
            "0",
        )

    def test_version_count(self):
        self.assertEqual(
            query("SELECT COUNT(*) FROM reporting.dim_provider"),
            "293",
        )

    def test_evidence_coverage(self):
        self.assertEqual(
            query("""
                SELECT COUNT(DISTINCT provider_id)
                FROM reporting.provider_department_evidence;
            """),
            "318",
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)