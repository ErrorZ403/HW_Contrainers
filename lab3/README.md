# Лабораторная работа 3. Kubernetes

## Задача

Установка minikube и развёртывание в нём Nextcloud с базой PostgreSQL. Затем доработка манифестов: перенос пользователя и пароля Postgres в Secret, вынос переменных Nextcloud в ConfigMap и добавление Nextcloud liveness и readiness проб.

Структура репозитория:
```
.
├── lab_images/          # скриншоты работы
├── nextcloud.yml        # Secret, ConfigMap и Deployment для Nextcloud
├── pg_configmap.yml     # ConfigMap для Postgres
├── pg_deployment.yml    # Deployment для Postgres
├── pg_secret.yml        # Secret для Postgres
├── pg_service.yml       # Service для Postgres
└── README.md
```

## Установка minikube

```bash
brew install minikube
minikube version
minikube start
```

![alt text](lab_images/minikube_start.png)

Проверка, что кластер поднялся:
```bash
docker ps
kubectl config view
```

![alt text](lab_images/docker_up.png)

## Postgres

В разделах до «Задания» используются исходные манифесты из методички, итоговые версии файлов описаны в разделе «Задание».

```bash
kubectl create -f pg_configmap.yml
kubectl create -f pg_service.yml
kubectl create -f pg_deployment.yml
```

![alt text](lab_images/pg_create.png)

Проверка созданных объектов:
```bash
kubectl get configmap
kubectl get service
kubectl describe service/postgres-service
```

![alt text](lab_images/pg_get.png)

## Nextcloud

```bash
kubectl create -f nextcloud.yml
kubectl describe secret/nextcloud-secret
```

Содержимое секрета не показывается, виден только размер:

![alt text](lab_images/nextcloud_create.png)

Ожидание установки Nextcloud:
```bash
kubectl get pods
kubectl logs -f deployment/nextcloud
```

![alt text](lab_images/nextcloud_logs.png)

## Подключение извне

```bash
kubectl expose deployment nextcloud --type=NodePort --port=80
kubectl describe service/nextcloud
```

![alt text](lab_images/nextcloud_expose.png)

```bash
minikube service nextcloud
```

![alt text](lab_images/nextcloud_dashboard.png)

## Ответы на вопросы

### Важен ли порядок применения манифестов?

Почти нет. При создании Deployment раньше ConfigMap под находится в статусе `CreateContainerConfigError` до появления ConfigMap, а после запускается сам. Service находит поды по меткам, поэтому время его создания не важно. Но удобнее порядок ConfigMap, Service, Deployment.

### Что будет, если отскейлить postgres в 0, потом в 1 и зайти в Nextcloud?

```bash
kubectl scale deployment postgres --replicas=0
kubectl scale deployment postgres --replicas=1
kubectl get pods
```

![alt text](lab_images/scale.png)

У Postgres нет volume, поэтому вместе со старым подом пропадает и база. Новый под стартует с пустой базой. Ожидаемый результат: поломка Nextcloud, так как в его конфиге записано, что он уже установлен, а таблиц в базе больше нет.

На практике картина сложнее. Лимита памяти 256Mi из манифеста Nextcloud не хватает, поэтому под несколько раз перезапускается с `OOMKilled`:

```bash
kubectl get pods
kubectl describe pod -l app=nextcloud | grep -A3 "Last State"
```

![alt text](lab_images/oomkilled.png)

У Nextcloud тоже нет volume, поэтому после каждого перезапуска информация об установке теряется, и начинается повторная установка. В пустой базе после скейла остаются таблицы от первой попытки, и следующая попытка падает на них:

```bash
kubectl logs deployment/nextcloud
```

Итог: Nextcloud перестаёт открываться. Без volume перезапуск пода приводит к потере всех данных, причём и у базы, и у самого приложения. Решение: PersistentVolume для обоих и больше памяти для Nextcloud.

## Задание

Изменения в манифестах:

1. Перенос `POSTGRES_USER` и `POSTGRES_PASSWORD` из ConfigMap в отдельный Secret [pg_secret.yml](pg_secret.yml). В [pg_configmap.yml](pg_configmap.yml) остался только `POSTGRES_DB`. Подключение ConfigMap и Secret в Deployment Postgres через `envFrom`.

2. Отдельный ConfigMap `nextcloud-configmap` для Nextcloud с переменными `NEXTCLOUD_UPDATE`, `ALLOW_EMPTY_PASSWORD`, `NEXTCLOUD_TRUSTED_DOMAINS`, `NEXTCLOUD_ADMIN_USER`, `POSTGRES_HOST` и `POSTGRES_DB`. Логин и пароль от базы вместе с паролем администратора хранятся в собственном Secret `nextcloud-secret`. В Deployment нет явного перечисления переменных, всё подключение через `envFrom`. Ссылок на ConfigMap и Secret Postgres у Nextcloud нет.

3. Пробы для Nextcloud, все на `/status.php`:
   - `startupProbe`: до 5 минут на первую установку. До её прохождения остальные пробы не запускаются, поэтому перезапуска пода посреди установки нет
   - `livenessProbe`: перезапуск контейнера при отсутствии ответа от Nextcloud
   - `readinessProbe`: отсутствие трафика на под до готовности Nextcloud

   У всех проб заголовок `Host: 127.0.0.1`. Без него запрос идёт с IP пода в качестве хоста, а этого адреса нет в trusted domains, поэтому Nextcloud отвечает `400`, и под не становится готовым.

4. Увеличение лимита памяти Nextcloud с 256Mi до 1Gi, иначе во время установки срабатывает `OOMKilled`.

Удаление старых объектов и создание новых:
```bash
kubectl delete deployment nextcloud postgres --ignore-not-found
kubectl delete service nextcloud postgres-service --ignore-not-found
kubectl delete configmap postgres-configmap nextcloud-configmap --ignore-not-found
kubectl delete secret postgres-secret nextcloud-secret --ignore-not-found

kubectl create -f pg_configmap.yml -f pg_secret.yml -f pg_service.yml -f pg_deployment.yml
kubectl create -f nextcloud.yml
```

![alt text](lab_images/task_create.png)

Секреты и ConfigMap Nextcloud:
```bash
kubectl describe secret postgres-secret nextcloud-secret
kubectl describe configmap nextcloud-configmap
```

![alt text](lab_images/task_config.png)

Работающий Nextcloud:
```bash
kubectl expose deployment nextcloud --type=NodePort --port=80
minikube service nextcloud
```

![alt text](lab_images/task_nextcloud.png)
