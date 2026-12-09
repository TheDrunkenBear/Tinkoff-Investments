# Tinkoff-Investments

Python-библиотека для получения текущего состояния инвестиционного портфеля через API Т-Инвестиций. DAG может вызывать библиотеку по расписанию, сохранять снимки портфеля и обновлять данные для дашборда.

## Установка

Требуется Python 3.10 или новее. В корне репозитория выполните:

```bash
python -m pip install -e .
```

## Получение портфеля

Выпустите [токен Т-Инвестиций с правами на чтение](https://developer.tbank.ru/invest/intro/intro/token) и передайте его в окружение DAG через хранилище секретов как `T_INVEST_TOKEN`. Если идентификатор счёта неизвестен, получите доступные открытые счета с помощью `client.get_accounts()` и выберите нужный по полю `id`. Сохраните этот идентификатор в настройках DAG как `T_INVEST_ACCOUNT_ID`.

```python
import json
import os

from tinkoff_investments import InvestClient

client = InvestClient(os.environ["T_INVEST_TOKEN"])
snapshot = client.get_portfolio(os.environ["T_INVEST_ACCOUNT_ID"], currency="RUB")

portfolio = snapshot["portfolio"]
total = portfolio["totalAmountPortfolio"]
total_amount = total["amount"]
total_currency = total["currency"]
positions = portfolio["positions"]

snapshot_json = json.dumps(snapshot, default=str)
```

Снимок содержит `account_id`, `fetched_at` (время получения ответа в UTC) и `portfolio`. Денежные поля, включая общую стоимость и цены позиций, содержат `amount` типа `Decimal` и валюту из ответа банка в `currency`. Количество, относительная доходность и другие поля типа `Quotation` возвращаются сразу как `Decimal`. Для пустого портфеля `positions` будет пустым списком.

Для сохранения снимка в JSON передайте `default=str` в `json.dumps`. Суммы запишутся строками и сохранят точность.

Валюта оценки портфеля по умолчанию — `RUB`. Также можно указать `USD` или `EUR`. При сетевой ошибке или ошибке API клиент выбрасывает `InvestAPIError`. Для HTTP-ошибок код ответа доступен в `exc.status`, поэтому повторы можно настроить на уровне DAG.

Для TLS установите сертификаты НУЦ Минцифры РФ в доверенное хранилище Python или передайте официальный PEM-файл через `InvestClient(token, ca_file=...)`. Проверка сертификата сервера остаётся включённой. [Инструкция Т-Банка](https://developer.tbank.ru/invest/intro/developer/network)

Клиент использует методы [GetAccounts](https://developer.tbank.ru/invest/api/users-service-get-accounts) и [GetPortfolio](https://developer.tbank.ru/invest/api/operations-service-get-portfolio) в рабочем контуре Т-Инвестиций. Расчёт дополнительных метрик, например долей позиций, запланирован на следующий этап.

## Структура проекта

- `src/tinkoff_investments/` — исходный код импортируемого Python-пакета.
- `pyproject.toml` — метаданные пакета и настройки сборки.
- `LICENSE` — текст лицензии.

## Лицензия

[MIT](LICENSE), © 2026 Aleksandr Shilov.
