import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import providers

class ProviderTests(unittest.TestCase):
    def test_first_run_does_not_use_any_credentials(self):
        with tempfile.TemporaryDirectory() as d:
            cfg=Path(d)/"pelican.local.json"
            self.assertEqual(providers.read_config(cfg),{"mode":"demo"})
            cfg.write_text(json.dumps({"mode":"custom","api_key":"bad"}),encoding="utf8")
            self.assertEqual(providers.read_config(cfg),{"mode":"invalid"})
        with patch.object(providers,"MODE","demo"),patch.object(providers.magpie,"discover") as called:
            self.assertEqual(providers.discover()["source"],"demo")
            called.assert_not_called()
            with self.assertRaises(ValueError):providers.run()

    def test_custom_needs_key(self):
        settings={"mode":"custom","protocol":"openai","base_url":"https://example.org/v1",
                  "models":[dict(id="m1",name="Model",vision=True)]}
        with patch.object(providers,"MODE","custom"),patch.object(providers,"SETTINGS",settings),patch.dict(os.environ,{},clear=True):
            d=providers.discover()
            self.assertEqual(d["source"],"blocked")
            self.assertIn("PELICAN_API_KEY",d["issue"])
            os.environ["PELICAN_API_KEY"]="mock-for-local-checks"
            data=providers.discover()
            self.assertEqual(data["source"],"configured")
            self.assertNotIn(os.environ["PELICAN_API_KEY"],str(data))
            self.assertNotIn("example.org",str(data))
