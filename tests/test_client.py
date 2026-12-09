import json
import ssl
import unittest
from datetime import datetime, timedelta
from decimal import Decimal, localcontext
from unittest.mock import ANY, patch

from tinkoff_investments import InvestAPIError, InvestClient, decimal_value


class InvestClientTest(unittest.TestCase):
    def setUp(self):
        connection_patch = patch("tinkoff_investments.client.HTTPSConnection")
        self.connection_class = connection_patch.start()
        self.addCleanup(connection_patch.stop)

        self.connection = self.connection_class.return_value
        self.response = self.connection.getresponse.return_value.__enter__.return_value
        self.response.status = 200
        self.client = InvestClient("test-token", timeout=5.0)

    def assert_post(self, method, payload):
        self.connection_class.assert_called_once_with(
            "invest-public-api.tbank.ru", timeout=5.0, context=ANY
        )
        self.connection.request.assert_called_once()
        verb, path, body, headers = self.connection.request.call_args.args
        self.assertEqual(verb, "POST")
        self.assertEqual(path, "/rest/tinkoff.public.invest.api.contract.v1." + method)
        self.assertEqual(json.loads(body), payload)
        self.assertEqual(headers["Authorization"], "Bearer test-token")
        self.assertEqual(headers["Content-Type"], "application/json")
        self.connection.close.assert_called_once()

    def test_additional_ca_keeps_default_tls_verification(self):
        context = ssl.create_default_context()
        self.assertTrue(context.check_hostname)
        self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
        with (
            patch("tinkoff_investments.client.ssl.create_default_context", return_value=context),
            patch.object(context, "load_verify_locations") as load_ca,
        ):
            client = InvestClient("test-token", ca_file="test-ca.pem")

        load_ca.assert_called_once_with(cafile="test-ca.pem")
        self.response.read.return_value = b"{}"
        self.assertEqual(client.get_accounts(), [])
        self.assertIs(self.connection_class.call_args.kwargs["context"], context)

    def test_get_accounts_requests_open_accounts(self):
        accounts = [{"id": "123", "name": "Brokerage"}]
        self.response.read.return_value = json.dumps({"accounts": accounts}).encode()

        self.assertEqual(self.client.get_accounts(), accounts)
        self.assert_post("UsersService/GetAccounts", {"status": "ACCOUNT_STATUS_OPEN"})

    def test_get_portfolio_normalizes_money_and_quotations(self):
        portfolio = {
            "accountId": "123",
            "totalAmountPortfolio": {"currency": "usd", "units": "120", "nano": 500_000_000},
            "expectedYield": {"nano": -1},
            "positions": [
                {
                    "ticker": "TEST",
                    "quantity": {"units": "10"},
                    "currentPrice": {"currency": "eur", "nano": 100_000_001},
                }
            ],
            "virtualPositions": [{"quantity": {}}],
        }
        self.response.read.return_value = json.dumps(portfolio).encode()

        snapshot = self.client.get_portfolio("123", currency="USD")

        self.assert_post("OperationsService/GetPortfolio", {"accountId": "123", "currency": "USD"})
        self.assertEqual(snapshot["account_id"], "123")
        normalized = snapshot["portfolio"]
        self.assertEqual(normalized["accountId"], "123")
        self.assertEqual(
            normalized["totalAmountPortfolio"], {"amount": Decimal("120.5"), "currency": "usd"}
        )
        self.assertEqual(normalized["expectedYield"], Decimal("-0.000000001"))
        self.assertEqual(
            normalized["positions"],
            [
                {
                    "ticker": "TEST",
                    "quantity": Decimal("10"),
                    "currentPrice": {"amount": Decimal("0.100000001"), "currency": "eur"},
                }
            ],
        )
        self.assertEqual(normalized["virtualPositions"], [{"quantity": Decimal("0")}])
        self.assertEqual(datetime.fromisoformat(snapshot["fetched_at"]).utcoffset(), timedelta(0))
        serialized = json.loads(json.dumps(snapshot, default=str))
        self.assertEqual(
            serialized["portfolio"]["positions"][0]["currentPrice"]["amount"], "0.100000001"
        )

    def test_empty_portfolio_can_omit_positions_and_zero_amount_components(self):
        self.response.read.return_value = b'{"totalAmountPortfolio":{"currency":"rub"}}'

        portfolio = self.client.get_portfolio("123")["portfolio"]

        self.assertEqual(portfolio["positions"], [])
        self.assertEqual(portfolio["totalAmountPortfolio"], {"amount": Decimal("0"), "currency": "rub"})
        self.assert_post("OperationsService/GetPortfolio", {"accountId": "123", "currency": "RUB"})

    def test_http_error_exposes_status(self):
        self.response.status = 429

        with self.assertRaises(InvestAPIError) as error:
            self.client.get_portfolio("123")

        self.assertEqual(error.exception.status, 429)
        self.connection.close.assert_called_once()

    def test_timeout_raises_api_error(self):
        self.connection.getresponse.side_effect = TimeoutError

        with self.assertRaises(InvestAPIError):
            self.client.get_portfolio("123")

        self.connection.close.assert_called_once()

    def test_missing_total_or_invalid_json_raises_api_error(self):
        for body in (b'{"positions":[]}', b"invalid JSON"):
            with self.subTest(body=body):
                self.response.read.return_value = body
                with self.assertRaises(InvestAPIError):
                    self.client.get_portfolio("123")

    def test_signed_decimal_conversion_does_not_round(self):
        with localcontext() as context:
            context.prec = 2
            self.assertEqual(
                decimal_value({"units": "-123", "nano": -1}), Decimal("-123.000000001")
            )
