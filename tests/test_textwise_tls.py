"""Check the scope of the Textwise TLS exception."""
import unittest
from unittest.mock import patch

from src.utils.outbound import async_client, textwise_client


class TextwiseTlsTest(unittest.TestCase):
    @patch("src.utils.outbound.httpx.AsyncClient")
    def test_production_only(self, client):
        url = "https://xingyun.rnd.huawei.com/gateway/text-wise/"
        textwise_client(url, 2)
        self.assertIs(client.call_args.kwargs["verify"], False)
        for factory, target in [(async_client, url), (textwise_client, url.replace("xingyun", "beta.xingyun"))]:
            factory(target, 2)
            self.assertIsNot(client.call_args.kwargs["verify"], False)
