import pathlib
import unittest
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]


class MonitoringConfiguration(unittest.TestCase):
    def test_prometheus_scrape_profile_is_dns_based(self):
        config = yaml.safe_load((ROOT / "monitoring" / "prometheus.example.yml").read_text())
        jobs = {job["job_name"]: job for job in config["scrape_configs"]}
        self.assertIn("ibmmq", jobs)
        self.assertEqual(len(jobs["ibmmq"]["http_sd_configs"]), 3)
        self.assertTrue(all(x["url"].startswith("http://") and x["url"].endswith(":9160/discovery") for x in jobs["ibmmq"]["http_sd_configs"]))
        self.assertEqual(jobs["ibmmq"]["scrape_interval"], "30s")
        self.assertIn("ibmmq-discovery-health", jobs)
        self.assertIn("ibmmq-node", jobs)
        self.assertIn("nginx-exporter", jobs)

    def test_missing_dynamic_targets_have_discovery_fallback(self):
        rules = yaml.safe_load((ROOT / "monitoring" / "alerts.example.yml").read_text())
        by_name = {r["alert"]: r["expr"] for g in rules["groups"] for r in g["rules"]}
        self.assertIn("or on(cluster,qmgr)", by_name["MQNoExporterReachable"])
        self.assertIn("mq_http_sd_qmgr_active", by_name["MQNoExporterReachable"])
        self.assertIn("mq_http_sd_up", by_name["MQDiscoveryEndpointDown"])

    def test_alert_cardinality_is_per_queue_manager(self):
        rules = yaml.safe_load((ROOT / "monitoring" / "alerts.example.yml").read_text())
        for name in ("MQNativeHAActiveCardinality", "MQNoExporterReachable", "MQMultipleExportersReachable"):
            rule = next(rule for group in rules["groups"] for rule in group["rules"] if rule["alert"] == name)
            self.assertIn("qmgr", rule["expr"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
