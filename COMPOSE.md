# Smile Journey 課堂展示

在與 `manage.py` 同層的目錄執行以下指令。既有單容器教學仍可使用 Dockerfile 的預設啟動指令。

## 首次設定

```sh
.venv/bin/python scripts/compose-env.py
docker compose --env-file .env.compose config --quiet
docker compose --env-file .env.compose build web
```

設定工具會從現有 `.env` 讀取 Tunnel、R2 和 Resend 設定，並為這套 Compose 建立獨立的 Django、PostgreSQL 和 Redis 憑證。`.env.compose` 由 Git 忽略，首次建立時權限為 `0600`。保留這份檔案以便繼續使用原有 volume；工具遇到既有設定會原樣保留。

## 確認後執行一次的資料匯入

請先停止會寫入來源 SQLite 的舊站，以便快照包含最後一筆變更。執行以下 Bash 區塊會建立唯讀來源快照、初始化 PostgreSQL schema、備份目標 PostgreSQL，再匯入。兩份備份都含私有資料，保存在 Git 忽略的 `.compose-backups/`。

```bash
set -e
dc() { docker compose --env-file .env.compose "$@"; }

snapshot=$(python3 scripts/backup-sqlite.py)
dc up -d --wait postgres redis
dc run --rm --no-deps web python manage.py migrate --noinput

(
  umask 077
  set -C
  dc exec -T postgres sh -ec 'exec pg_dump -Fc -U "$POSTGRES_USER" -d "$POSTGRES_DB"' \
    > ".compose-backups/postgres-before-import-$(date +%Y%m%d-%H%M%S).dump"
)

dc run --rm --no-deps -T web sh -ec '
  umask 077
  snapshot=$(mktemp)
  trap "rm -f \"$snapshot\"" EXIT
  cat > "$snapshot"
  python manage.py import_demo_sqlite "$snapshot"
' < "$snapshot"
```

匯入工具要求目標只有 Django 初始產生的內容。它會在交易內複製資料、核對表格筆數和外鍵，並留下匯入標記。再次執行會拒絕匯入。SQLite 原檔保留。匯入包含資料庫中的帳號、回診紀錄、Site、Google OAuth 和 Celery Beat 設定。實體圖片仍由現有 R2 bucket 提供；本機圖片和其他實體檔案不會跟著資料庫搬移。

可在啟動網站前確認資料筆數和 OAuth 關聯。這段只輸出筆數。

```sh
docker compose --env-file .env.compose run --rm --no-deps -T web python manage.py shell <<'PY'
from django.contrib.auth import get_user_model
from allauth.socialaccount.models import SocialApp
from django.contrib.sites.models import Site
from apps.teeth.models import Game, Room

print("使用者", get_user_model().objects.count())
print("日誌", Room.objects.count(), "回診紀錄", Game.objects.count())
print("Sites", Site.objects.count())
print("Site 1 的 Google OAuth 關聯", SocialApp.objects.filter(provider="google", sites__id=1).count())
PY
```

Compose 有獨立的 Django SECRET_KEY，既有使用者可用原帳號重新登入。

## 啟動與檢查

```sh
docker compose --env-file .env.compose up -d --wait
docker compose --env-file .env.compose ps
docker compose --env-file .env.compose exec web python manage.py check
docker compose --env-file .env.compose exec worker celery -A config inspect ping
docker compose --env-file .env.compose logs --tail=30 web worker beat
```

Web 每次啟動依序執行 `migrate` 和 `collectstatic`，兩者成功後才執行 Gunicorn。新啟動的 Worker、Beat 與 Tunnel 都會等待 Web 健康檢查。Beat 預設為一個實例。若要驗證失敗情況，請在獨立測試專案中令 `migrate` 或 `collectstatic` 回傳非零，再以 `docker compose ps -a` 確認 Web 結束而依賴容器未啟動。

可在容器內檢查首頁與登入頁，不需要公開連接埠：

```sh
docker compose --env-file .env.compose exec -T web python - <<'PY'
from urllib.request import Request, urlopen

headers = {"Host": "smile.nabii.stream", "X-Forwarded-Proto": "https"}
for path in ("/", "/accounts/login/"):
    with urlopen(Request("http://127.0.0.1:8000" + path, headers=headers)) as response:
        print(path, response.status)
PY
```

## 確認後公開展示

在 Cloudflare 後台的 **Networking → Tunnels** 開啟 `test` tunnel。在 **Routes → Add route → Published application** 設定主機名 `smile.nabii.stream`，Service URL 為 `http://web:8000`。若已存在同名路由，先確認它是否供其他服務使用。Compose 設定了該主機名的 ALLOWED_HOSTS、HTTPS CSRF 信任來源，以及對 Tunnel 轉送的 `X-Forwarded-Proto` 支援。PostgreSQL、Redis 和 Web 都沒有主機端口映射。［[Cloudflare Tunnel 設定](https://developers.cloudflare.com/tunnel/get-started/)］

目前 Site ID 1 使用 `smile.nabii.stream`，名稱為 `Smile Journey`。Compose 從 `.env.compose` 的 `DJANGO_PUBLIC_HOST` 讀取公開主機名稱。Google OAuth 應用程式的授權重新導向 URI 要包含 `https://smile.nabii.stream/accounts/google/login/callback/`。

```sh
docker compose --env-file .env.compose --profile public up -d --wait
docker compose --env-file .env.compose --profile public ps
curl -fsS -o /dev/null -w '%{http_code}\n' https://smile.nabii.stream/
curl -fsS -o /dev/null -w '%{http_code}\n' https://smile.nabii.stream/accounts/login/
```

## 停止與保留資料

```sh
docker compose --env-file .env.compose --profile public down
```

一般 `down` 會保留 PostgreSQL 和 Redis 的具名 volume。隨後重新執行 `up` 會沿用資料。`down -v` 會刪除這些 volume，包含 PostgreSQL 資料與 Redis 狀態。
