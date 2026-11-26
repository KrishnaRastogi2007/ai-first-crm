# Run from a Python environment containing backend/requirements.txt.
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
$name = 'crm-test-' + [guid]::NewGuid().ToString('N')
$env:POSTGRES_PASSWORD = [guid]::NewGuid().ToString('N')
Push-Location (Join-Path $PSScriptRoot '..')
try {
    docker run --rm -d --name $name -e POSTGRES_PASSWORD -p '127.0.0.1::5432' postgres:17-alpine
    $port = (docker port $name 5432/tcp).Split(':')[-1]
    $env:DATABASE_URL = "postgresql+asyncpg://postgres:${env:POSTGRES_PASSWORD}@127.0.0.1:${port}/postgres"
    $env:CRM_TEST_DATABASE_URL = $env:DATABASE_URL
    $env:APP_ENV = 'testing'
    for ($attempt = 0; $attempt -lt 30; $attempt++) {
        try { docker exec $name pg_isready -h localhost -U postgres; break }
        catch { Start-Sleep -Seconds 1 }
    }
    python -B -m alembic upgrade 9395c3a13965
    docker exec $name psql -U postgres -v ON_ERROR_STOP=1 -c "INSERT INTO users (name,email,password_hash,role,is_active) VALUES ('Migration test','Mixed@Example.org','unused','field_representative',true)"
    python -B -m alembic upgrade head
    python -B -m alembic check
    python -B -m pytest -q -p no:cacheprovider
    docker exec $name pg_dump -U postgres -Fc -f /tmp/backup postgres
    docker exec $name createdb -U postgres restored
    docker exec $name pg_restore --exit-on-error -U postgres -d restored /tmp/backup
    docker exec $name psql -U postgres -d restored -Atc "SELECT email FROM users WHERE email='Mixed@Example.org'"
} finally {
    docker stop $name | Out-Null
    Pop-Location
}
