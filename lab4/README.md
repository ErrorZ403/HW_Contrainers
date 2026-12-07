# Лабораторная работа 4. More Kubernetes

## Задача

Развернуть свой сервис в Kubernetes по аналогии с ЛР 3: минимум 2 контейнера + 1 init, как в ЛР 2.

## Что разворачиваю

Ту же связку, что в ЛР 2: сервис поездок на FastAPI + Postgres + миграция, которая создаёт таблицу. В compose миграция была отдельным одноразовым сервисом, здесь она стала init-контейнером в поде приложения.

Структура:
```
.
├── lab_images/          # скриншоты
├── postgres.yml         # Secret, ConfigMap, PVC, Deployment и Service для Postgres
├── travel.yml           # ConfigMap, Deployment и Service для приложения
└── README.md
```

Образ приложения не публичный: он собирается из [Dockerfile ЛР 2](../lab2/Dockerfile), отдельного Dockerfile здесь нет.

### postgres.yml

* `Secret postgres-secret` - логин и пароль от базы. Им пользуется и Postgres, и приложение.
* `ConfigMap postgres-configmap` - имя базы и `PGDATA`. `PGDATA` указывает на подпапку volume: если в корне смонтированного диска что-то лежит (например, `lost+found`), `initdb` отказывается работать.
* `PersistentVolumeClaim postgres-pvc` на 1Gi - в minikube его сразу забирает `storage-provisioner` со `standard` StorageClass.
* `Deployment postgres` - одна реплика, стратегия `Recreate`: PVC в режиме `ReadWriteOnce`, и при обновлении старый под должен освободить диск до старта нового. Readiness и liveness - `pg_isready -h 127.0.0.1` (почему именно по TCP - см. ЛР 2).
* `Service postgres` - `ClusterIP`, наружу база не нужна.

### travel.yml

* `ConfigMap travel-configmap` - куда подключаться: `POSTGRES_HOST=postgres` (имя Service), порт и имя базы.
* `Deployment travel` - 2 реплики, образ `travel:lab4`. В поде два init-контейнера, они идут по очереди:
  1. `wait-postgres` - в цикле дёргает `pg_isready`, пока Postgres не начнёт отвечать. Образ - тот же `postgres:17-alpine`, там уже есть `pg_isready`;
  2. `migrate` - `python -m app.migrate` из образа приложения, создаёт таблицу.

  Основной контейнер стартует только после того, как оба init завершились с кодом 0. Readiness и liveness - `GET /health`. Логин и пароль берутся из того же `postgres-secret`, переменные подключаются через `envFrom`.
* `Service travel` - `NodePort` 30080, балансирует запросы на обе реплики.

Подов приложения два, и миграцию они запускают одновременно. Поэтому в [migrate.py](../lab2/app/migrate.py) перед `CREATE TABLE` берётся `pg_advisory_xact_lock`: без него два параллельных `CREATE TABLE IF NOT EXISTS` могут упасть на уникальном индексе системного каталога.

Лейблы: помимо `app`, на котором держатся селекторы, у всех объектов есть `app.kubernetes.io/part-of: travel` и `app.kubernetes.io/component` (`database` или `backend`). По ним удобно выбирать все объекты сервиса разом.

Как закрыты требования:

| Требование | Где |
| --- | --- |
| минимум два Deployment | `postgres`, `travel` |
| кастомный образ | `travel:lab4` из Dockerfile ЛР 2 |
| контейнер + init-контейнер | `travel`: init `wait-postgres` и `migrate` + контейнер `travel` |
| volume | PVC `postgres-pvc` у `postgres` |
| ConfigMap и Secret | `postgres-configmap`, `travel-configmap`, `postgres-secret` |
| Service | `postgres` (ClusterIP), `travel` (NodePort) |
| liveness / readiness | у обоих Deployment |
| лейблы | `app.kubernetes.io/part-of`, `app.kubernetes.io/component` |

## Ход работы

### Кластер

Использую minikube из ЛР 3:
```bash
minikube start --driver=docker
minikube status
kubectl get nodes -o wide
```

![start](lab_images/start.png)

### Образы

`imagePullPolicy: Never` у образа приложения: его нет ни в одном registry, и kubelet не должен пытаться его скачать. Собираю образ на хосте и загружаю в minikube. `postgres:17-alpine` загружаю туда же, потому что у меня из minikube нет доступа к Docker Hub (не работает DNS).
```bash
docker build -t travel:lab4 ../lab2
minikube image load travel:lab4
minikube image load postgres:17-alpine
```

![image](lab_images/image.png)

### Применение манифестов

```bash
kubectl apply -f postgres.yml -f travel.yml
kubectl get pods
```

Сразу после применения поды приложения стоят в `Init:0/2` - ждут Postgres:

![apply](lab_images/apply.png)

```bash
kubectl wait --for=condition=Available deployment/postgres deployment/travel --timeout=180s
kubectl get pods -o wide
```

![wait](lab_images/wait.png)

Логи init-контейнеров одного из подов: `wait-postgres` ждал, пока Postgres инициализируется, потом `migrate` создал таблицу. Оба завершились с кодом 0:
```bash
kubectl logs <pod> -c wait-postgres
kubectl logs <pod> -c migrate
```

![init](lab_images/init.png)

### Объекты и лейблы

Все объекты сервиса выбираются по лейблу `app.kubernetes.io/part-of=travel`, компонент выведен отдельной колонкой:
```bash
kubectl get deploy,svc,pvc,cm,secret -l app.kubernetes.io/part-of=travel -L app.kubernetes.io/component
```

![objects](lab_images/objects.png)

ConfigMap и Secret - у Secret значения не показываются, только размер:
```bash
kubectl describe configmap travel-configmap
kubectl describe secret postgres-secret
```

![config](lab_images/config.png)

Init-контейнеры, пробы и volume в Deployment:
```bash
kubectl describe deployment travel
kubectl describe deployment postgres
```

![probes](lab_images/probes.png)

### Подключение извне

В EndpointSlice сервиса `travel` два адреса - оба пода прошли readiness. С docker-драйвером на Linux IP ноды доступен с хоста, поэтому `minikube service --url` просто возвращает `http://<ip ноды>:30080`:
```bash
kubectl get svc travel
kubectl get endpointslices -l kubernetes.io/service-name=travel
minikube service travel --url
curl -X POST $(minikube service travel --url)/trips -H "Content-Type: application/json" -d '{"country": "Japan", "city": "Tokyo"}'
curl $(minikube service travel --url)/trips
```

![service](lab_images/service.png)

### Проверка volume

В ЛР 3 после пересоздания пода Postgres база пропадала. Здесь данные на PVC, так что удаляю под базы, Deployment поднимает новый, и поездки остаются на месте:
```bash
kubectl delete pod -l app=postgres
kubectl wait --for=condition=Ready pod -l app=postgres --timeout=120s
curl $(minikube service travel --url)/trips
```

![pvc](lab_images/pvc.png)
