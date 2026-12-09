"""Клиент REST API Т-Инвестиций для чтения портфеля."""

import json
import math
import ssl
from collections.abc import Mapping
from contextlib import closing
from datetime import datetime, timezone
from decimal import Decimal
from http.client import HTTPException, HTTPSConnection
from os import PathLike
from typing import Any, Literal, TypedDict

_API_HOST = "invest-public-api.tbank.ru"
_API_PATH = "/rest/tinkoff.public.invest.api.contract.v1."

_MONEY_FIELDS = {
    "totalAmountPortfolio",
    "totalAmountShares",
    "totalAmountBonds",
    "totalAmountEtf",
    "totalAmountCurrencies",
    "totalAmountFutures",
    "totalAmountOptions",
    "totalAmountSp",
    "totalAmountDfa",
    "totalVarMargin",
    "totalVarMarginSettled",
    "dailyYield",
    "averagePositionPrice",
    "averagePositionPriceFifo",
    "currentPrice",
    "currentNkd",
    "varMargin",
    "varMarginSettled",
}
_QUOTATION_FIELDS = {
    "expectedYield",
    "expectedYieldFifo",
    "dailyYieldRelative",
    "quantity",
    "quantityLots",
    "blockedLots",
    "averagePositionPricePt",
}

PortfolioCurrency = Literal["RUB", "USD", "EUR"]


class PortfolioSnapshot(TypedDict):
    account_id: str
    fetched_at: str
    portfolio: dict[str, Any]


class InvestAPIError(RuntimeError):
    """Ошибка запроса к API или некорректный ответ."""

    def __init__(self, message: str, *, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


def decimal_value(value: Mapping[str, str | int]) -> Decimal:
    """Преобразует MoneyValue или Quotation из REST API в точное число."""
    nanos = int(value.get("units", 0)) * 1_000_000_000 + int(value.get("nano", 0))
    return Decimal(f"{nanos}e-9")


def _normalize_amounts(values: dict[str, Any]) -> dict[str, Any]:
    normalized = values.copy()
    for field in values.keys() & (_MONEY_FIELDS | _QUOTATION_FIELDS):
        value = values[field]
        if not isinstance(value, dict):
            raise InvestAPIError(f"GetPortfolio: ожидался объект {field}")
        try:
            amount = decimal_value(value)
        except (TypeError, ValueError, OverflowError) as exc:
            raise InvestAPIError(f"GetPortfolio: некорректное число в поле {field}") from exc

        if field in _MONEY_FIELDS:
            normalized[field] = {"amount": amount, "currency": value.get("currency")}
        else:
            normalized[field] = amount
    return normalized


class InvestClient:
    """Синхронный клиент для получения данных о брокерских счетах."""

    def __init__(
        self, token: str, *, timeout: float = 10.0, ca_file: str | PathLike[str] | None = None
    ) -> None:
        token = token.strip()
        if not token:
            raise ValueError("Требуется токен API Т-Инвестиций")
        if not math.isfinite(timeout) or timeout <= 0:
            raise ValueError("timeout должен быть положительным конечным числом")
        self._token = token
        self._timeout = timeout
        self._ssl_context = ssl.create_default_context()
        if ca_file is not None:
            self._ssl_context.load_verify_locations(cafile=ca_file)

    def get_accounts(self) -> list[dict[str, Any]]:
        """Возвращает открытые счета, доступные токену."""
        result = self._post("UsersService/GetAccounts", {"status": "ACCOUNT_STATUS_OPEN"})
        accounts = result.get("accounts", [])
        if not isinstance(accounts, list):
            raise InvestAPIError("GetAccounts: ожидался список accounts")
        return accounts

    def get_portfolio(
        self, account_id: str, *, currency: PortfolioCurrency = "RUB"
    ) -> PortfolioSnapshot:
        """Возвращает снимок с account_id, fetched_at (ISO 8601, UTC) и portfolio.

        Денежные поля portfolio содержат amount (Decimal) и currency.
        Количества и относительная доходность возвращаются как Decimal.
        """
        account_id = account_id.strip()
        if not account_id:
            raise ValueError("Требуется идентификатор счёта")
        if currency not in ("RUB", "USD", "EUR"):
            raise ValueError("Допустимые валюты портфеля — RUB, USD, EUR")

        portfolio = self._post(
            "OperationsService/GetPortfolio", {"accountId": account_id, "currency": currency}
        )
        fetched_at = datetime.now(timezone.utc).isoformat()

        if portfolio.get("accountId", account_id) != account_id:
            raise InvestAPIError("GetPortfolio: получен ответ для другого счёта")
        if not isinstance(portfolio.get("totalAmountPortfolio"), dict):
            raise InvestAPIError("GetPortfolio: нет объекта totalAmountPortfolio")
        normalized = _normalize_amounts(portfolio)
        normalized.setdefault("positions", [])
        for field in ("positions", "virtualPositions"):
            if field not in normalized:
                continue
            positions = normalized[field]
            if not isinstance(positions, list) or any(
                not isinstance(position, dict) for position in positions
            ):
                raise InvestAPIError(f"GetPortfolio: ожидался список объектов {field}")
            normalized[field] = [_normalize_amounts(position) for position in positions]

        return {"account_id": account_id, "fetched_at": fetched_at, "portfolio": normalized}

    def _post(self, method: str, payload: dict[str, str]) -> dict[str, Any]:
        headers = {
            "Authorization": f"Bearer {self._token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        try:
            connection = HTTPSConnection(
                _API_HOST, timeout=self._timeout, context=self._ssl_context
            )
            with closing(connection):
                connection.request("POST", _API_PATH + method, json.dumps(payload), headers)
                with connection.getresponse() as response:
                    if response.status != 200:
                        raise InvestAPIError(
                            f"{method}: HTTP {response.status}", status=response.status
                        )
                    body = response.read()
        except (OSError, HTTPException) as exc:
            raise InvestAPIError(f"{method}: не удалось получить ответ API") from exc

        try:
            result = json.loads(body)
        except (json.JSONDecodeError, UnicodeDecodeError):
            raise InvestAPIError(f"{method}: API вернул некорректный JSON") from None

        if not isinstance(result, dict):
            raise InvestAPIError(f"{method}: ожидался объект JSON")
        return result
