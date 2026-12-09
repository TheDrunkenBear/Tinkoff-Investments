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

snapshot_json = json.dumps(snapshot, default=str, ensure_ascii=False, indent=2)
```

## Примеры JSON

### `get_accounts()`

`json.dumps(client.get_accounts(), ensure_ascii=False, indent=2)` сериализует список открытых счетов в JSON-массив. Сокращённый пример:

```json
[
  {
    "id": "123",
    "name": "Брокерский счёт"
  }
]
```

### `get_portfolio(account_id)`

`json.dumps(snapshot, default=str, ensure_ascii=False, indent=2)` преобразует снимок портфеля в JSON. Сокращённый пример:

```json
{
  "account_id": "123",
  "fetched_at": "2026-12-09T15:30:00+00:00",
  "portfolio": {
    "totalAmountPortfolio": {
      "amount": "12500.500000000",
      "currency": "rub"
    },
    "expectedYield": "3.250000000",
    "positions": [
      {
        "ticker": "SBER",
        "quantity": "10.000000000",
        "currentPrice": {
          "amount": "290.150000000",
          "currency": "rub"
        }
      }
    ]
  }
}
```

Для записи в файл передайте результат сериализации в `Path("portfolio.json").write_text(snapshot_json, encoding="utf-8")` из `pathlib`. Параметр `default=str` сохраняет значения `Decimal` в JSON строками с полной точностью.

| Поле | Тип в Python | Значение |
| --- | --- | --- |
| `account_id` | `str` | Идентификатор запрошенного счёта |
| `fetched_at` | `str` | Время получения ответа в UTC, в формате ISO 8601 |
| `portfolio` | `dict` | Данные банка с исходными именами полей |
| `portfolio.totalAmountPortfolio` | `dict` | Общая стоимость портфеля. `amount` — точный `Decimal`, `currency` — код валюты из ответа банка или `None`, если банк его не передал |
| `portfolio.expectedYield` | `Decimal` | Относительная доходность всего портфеля в процентах, если банк её передал. `3.25` означает 3,25 % |
| `portfolio.positions` | `list[dict]` | Список позиций. Если банк не передал позиции, библиотека возвращает `[]` |
| `positions[].quantity` | `Decimal` | Количество единиц инструмента |
| `positions[].currentPrice` | `dict` | Цена за единицу инструмента с полями `amount` и `currency` |

Поля позиции, включая `ticker`, `quantity` и `currentPrice`, присутствуют, если их вернул банк. В ответе могут быть дополнительные поля, например суммы по классам активов или `virtualPositions`.

## Настройки подключения

Валюта оценки портфеля по умолчанию — `RUB`. Также можно указать `USD` или `EUR`. При сетевой ошибке или ошибке API клиент выбрасывает `InvestAPIError`. Для HTTP-ошибок код ответа доступен в `exc.status`, поэтому повторы можно настроить на уровне DAG.

Для TLS установите сертификаты НУЦ Минцифры РФ в доверенное хранилище Python или передайте официальный PEM-файл через `InvestClient(token, ca_file=...)`. Проверка сертификата сервера остаётся включённой. [Инструкция Т-Банка](https://developer.tbank.ru/invest/intro/developer/network)

Клиент использует методы [GetAccounts](https://developer.tbank.ru/invest/api/users-service-get-accounts) и [GetPortfolio](https://developer.tbank.ru/invest/api/operations-service-get-portfolio) в рабочем контуре Т-Инвестиций. Расчёт дополнительных метрик, например долей позиций, запланирован на следующий этап.

## Создание базы данных

В [`config.yaml`](config.yaml) есть отдельные разделы `database.sqlite` и `database.postgresql`. Каждый способ запуска использует свой раздел.

### SQLite

Для SQLite достаточно указать `database.sqlite.path`. Относительный путь считается от каталога YAML-файла. Путь по умолчанию — `data/tinkoff_investments.sqlite3`.

```bash
python -m pip install -e '.[storage]'
python -m tinkoff_investments.init_db sqlite --config config.yaml
```

### PostgreSQL

Заполните параметры подключения в `database.postgresql`.

| Параметр | Значение |
| --- | --- |
| `host`, `port` | Хост и порт сервера, например `localhost` и `5432` |
| `dbname`, `user` | Имя целевой базы и роль подключения |
| `password_env` | Имя переменной окружения с паролем. В примере используется `T_INVEST_DB_PASSWORD` |
| `sslmode`, `sslrootcert` | Режим TLS и при необходимости путь к доверенному сертификату |
| `connect_timeout` | Тайм-аут подключения в секундах |
| `create_database` | При `true` скрипт создаёт отсутствующую базу. Для существующей базы можно установить `false` |
| `maintenance_database` | Служебная база для создания целевой, по умолчанию `postgres` |

Задайте пароль через окружение или хранилище секретов. Если в окружении уже есть строка подключения PostgreSQL с именем целевой базы, укажите её переменную в `dsn_env`. Строка подключения заменяет остальные реквизиты, включая `password_env`.

```bash
python -m pip install -e '.[storage,postgres]'
python -m tinkoff_investments.init_db postgresql --config config.yaml
```

Для создания новой базы роль должна иметь доступ к служебной базе и право `CREATEDB`. Для создания таблиц нужны права на создание объектов в целевой схеме.

### Вызов из Python

Импортируйте нужную функцию из `tinkoff_investments.init_db`. Например, для SQLite:

```python
from pathlib import Path

from tinkoff_investments.init_db import initialize_sqlite

path = initialize_sqlite(Path("config.yaml"))
```

Для PostgreSQL функция `initialize_postgres(Path("config.yaml"))` возвращает имя базы.

### Таблицы

Оба движка создают одну и ту же структуру таблиц. Повторный запуск сохраняет существующие данные.

| Таблица | Что хранит |
| --- | --- |
| `accounts` | Идентификатор, название и JSON счёта из `get_accounts()` |
| `portfolio_snapshots` | Историю по счетам, время получения в UTC, общую стоимость и валюту, относительную доходность и полный JSON снимка |
| `portfolio_positions` | Обычные и виртуальные позиции снимка, идентификаторы инструментов, количества и текущие цены |

PostgreSQL хранит суммы, количества и доходность в `NUMERIC`, JSON в `JSONB`, а время получения в `TIMESTAMPTZ`. SQLite хранит эти значения в `TEXT`, чтобы десятичные строки можно было точно восстановить в `Decimal`. Для записи в SQLite включайте `PRAGMA foreign_keys = ON` на каждом соединении. Счёт, снимок и его позиции сохраняйте в одной транзакции. Скрипт подготавливает схему. Заполнение таблиц данными API выполняется отдельно.

## Структура проекта

- `src/tinkoff_investments/` — исходный код импортируемого Python-пакета.
- `config.yaml` — параметры SQLite и PostgreSQL.
- `pyproject.toml` — метаданные пакета и настройки сборки.
- `LICENSE` — текст лицензии.

## Лицензия

[MIT](LICENSE), © 2026 Aleksandr Shilov.
