# Лабораторная работа 2. Docker Compose

## Задача

На основе Dockerfile из ЛР 1 собрать compose-проект минимум из трёх сервисов: одноразовый init и два сервиса приложения, которые работают в связке.

## Приложение

Тот же сервис поездок на FastAPI из ЛР 1 (`GET /health`, `POST /trips`, `GET /trips`), только вместо SQLite в файле теперь Postgres - чтобы была отдельная БД, с которой приложение работает по сети. Таблицу создаёт не само приложение при старте, а отдельный init-сервис.

Структура:
```
.
├── app/
│   ├── db.py            # подключение к Postgres из env
│   ├── main.py          # сервис
│   └── migrate.py       # создание таблицы, запускается init-сервисом
├── lab_images/          # скриншоты
├── .dockerignore
├── .env                 # все переменные окружения
├── docker-compose.yml
├── Dockerfile           # Dockerfile.good из ЛР 1, без VOLUME /data
├── README.md
└── requirements.txt
```

Dockerfile почти не изменился по сравнению с `Dockerfile.good` из ЛР 1: добавился только `psycopg` в зависимостях, а `VOLUME /data` убран, потому что данные теперь лежат в Postgres.

## docker-compose.yml

Три сервиса, все в одной сети `travel_net`:

* `postgres` - БД, публичный образ `postgres:17-alpine`. Данные лежат в именованном volume `travel_pg_data`, поэтому переживают `docker compose down`. Healthcheck - `pg_isready`.
* `migrate` - init-сервис. Собирается из Dockerfile рядом, запускается с `command: python -m app.migrate`, создаёт таблицу `trips` и завершается. `restart: "no"`, чтобы compose не перезапускал его после выхода. Перед `CREATE TABLE` берётся `pg_advisory_xact_lock`, чтобы две миграции, запущенные одновременно, не мешали друг другу (в ЛР 4 так и будет - там два пода приложения).
* `app` - само приложение, тот же образ `travel:lab2`. Порт 8000 проброшен наружу, есть свой healthcheck на `/health` и лимиты ресурсов.

Порядок запуска задаётся через `depends_on` с условиями: `migrate` ждёт `service_healthy` у `postgres`, а `app` ждёт ещё и `service_completed_successfully` у `migrate`. Если миграция упадёт, приложение не запустится.

Как закрыты требования:

| Требование | Где |
| --- | --- |
| 1 init + 2 app сервиса | `migrate` + `postgres`, `app` |
| сборка образа из Dockerfile и имя образа | `build: .` + `image: travel:lab2` у `migrate` и `app` |
| жёсткие имена контейнеров | `container_name: travel-postgres`, `travel-migrate`, `travel-app` |
| `depends_on` | `migrate` и `app` |
| volume | `pg_data` у `postgres` |
| порт наружу | `${APP_PORT}:8000` у `app` |
| `command` / `entrypoint` | `command` у `migrate`, `entrypoint` у `app` (тот же запуск uvicorn, что в Dockerfile) |
| healthcheck | `postgres` и `app` |
| env в `.env` | у всех сервисов `env_file: .env`, порт тоже берётся оттуда |
| одна явная network | `travel_net` |

Ключ `version` не указан: в Compose v2 он устарел и игнорируется.

Одна вещь всплыла при проверке на чистом volume. Сначала healthcheck был просто `pg_isready -U ... -d ...`, и `migrate` падал с `Connection refused`. При первой инициализации entrypoint postgres поднимает временный сервер только на unix-сокете, `pg_isready` через сокет отвечает "ready", контейнер становится healthy, а настоящий сервер по TCP ещё не слушает. Помогло `pg_isready -h 127.0.0.1` - так проверка идёт по TCP, как и у приложения.

## Запуск

```bash
docker compose up -d --build --wait
```

`--wait` ждёт, пока все сервисы станут healthy. `migrate` отработал и вышел с кодом 0, `app` и `postgres` healthy:

![up](lab_images/up.png)

Проверка API и логи init-сервиса:
```bash
curl -X POST localhost:8000/trips -H "Content-Type: application/json" -d '{"country": "Japan", "city": "Tokyo"}'
curl localhost:8000/trips
docker compose logs migrate
```

![run](lab_images/run.png)

Сеть и volume:

![network](lab_images/network.png)

`migrate` в сети не видно, потому что он уже завершился.

### Проверка volume

Удаляем контейнеры и сеть и поднимаем заново. Поездка на месте, а `migrate` второй раз отработал без ошибок за счёт `CREATE TABLE IF NOT EXISTS`:
```bash
docker compose down
docker compose up -d --wait
curl localhost:8000/trips
```

![volume](lab_images/volume.png)

Чтобы удалить и данные, нужно `docker compose down -v`.

## Ответы на вопросы

### Можно ли ограничивать ресурсы (например, память или CPU) для сервисов в docker-compose.yml?

Можно. Для этого есть `deploy.resources`: в `limits` указывается потолок (`cpus`, `memory`, `pids`), в `reservations` - сколько ресурсов гарантировать. Раньше `deploy` работал только в Swarm, а для обычного compose были отдельные ключи `mem_limit` и `cpus`. Сейчас Compose v2 понимает `deploy.resources` и без Swarm. Под капотом это те же cgroups, что и у `docker run --memory --cpus`.

В этой лабе `app` ограничен 0.5 CPU и 256 МБ:
```yaml
deploy:
  resources:
    limits:
      cpus: "0.5"
      memory: 256M
```

В `docker stats` у `travel-app` лимит 256 МБ, а у `travel-postgres` без лимита - вся память хоста:

![limits](lab_images/limits.png)

Если контейнер выйдет за лимит памяти, его убьёт OOM killer, а по CPU его просто будут притормаживать.

### Как можно запустить только определенный сервис из docker-compose.yml, не запуская остальные?

Указать имя сервиса: `docker compose up -d postgres`. Compose поднимет только его и то, от чего он зависит через `depends_on`. У `postgres` зависимостей нет, поэтому запустится только он:

![only](lab_images/only.png)

Если поднять `app`, вместе с ним запустятся `postgres` и `migrate`. Чтобы зависимости не трогать, есть `--no-deps`: `docker compose up -d --no-deps app`. Ещё варианты:
* `docker compose run --rm migrate` - разово запустить сервис, например повторить миграцию;
* `profiles` - сервисы с профилем не запускаются при обычном `docker compose up`, только с `--profile <имя>`.
